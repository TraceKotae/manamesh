"""Hermetic tests for the orchestrator-room self-bootstrap.

NO network. Two halves:

  1. The PURE alias-localpart derivation on VaultProfile — valid + stable per
     id, room vs Space distinct, full-alias assembly, and that the derived
     localpart is a legal Matrix alias localpart.

  2. The resolve-or-create DECISION logic (bot.bootstrap) driven by a FAKE nio
     client that returns real nio response/error objects:
       - alias resolves          -> reuse, room_create NOT called
       - alias not found          -> room_create called once, UNENCRYPTED, with
                                      the alias localpart + owner invite at PL100
       - create races (errors but re-resolves) -> reuse
     plus ensure_orchestrator_rooms end-to-end: mutates the profile IDs, nests
     the room under the Space, and is idempotent on a second run.
"""
import asyncio

import nio

from bot.bootstrap import ensure_orchestrator_rooms, ensure_room
from vault_profiles import ALIAS_LOCALPART_RE, VaultProfile

SERVER = "matrix.manamesh.org"
OWNER = "@daniel:matrix.manamesh.org"


def _run(coro):
    """Drive a coroutine to completion without pytest-asyncio (not installed
    in the gate venv). pytest tests are synchronous, so a fresh event loop per
    call via asyncio.run is safe and keeps these hermetic."""
    return asyncio.run(coro)


def _profile(**overrides):
    base = dict(
        id="daily",
        display_name="Daily",
        # matrix_room_id intentionally omitted — the bot fills it.
        git_url="https://gitlab.manamesh.org/campaigns/obsidianbuddy.git",
        worker_vault_path="/data/vaults/daily/work",
        index_path="/data/vaults/daily/index",
        system_prompt_file="daily.md",
    )
    base.update(overrides)
    return VaultProfile(**base)


# --- 1. Pure alias derivation -------------------------------------------------


class TestAliasDerivation:
    def test_room_id_optional_default_none(self):
        # The whole point: a profile is valid WITHOUT a pinned room id.
        assert _profile().matrix_room_id is None

    def test_localparts_are_expected_and_distinct(self):
        p = _profile(id="daily")
        assert p.room_alias_localpart() == "obsidianai-daily"
        assert p.space_alias_localpart() == "obsidianai-daily-space"
        assert p.room_alias_localpart() != p.space_alias_localpart()

    def test_full_aliases_assemble_with_server(self):
        p = _profile(id="dnd")
        assert p.room_alias(SERVER) == "#obsidianai-dnd:matrix.manamesh.org"
        assert p.space_alias(SERVER) == "#obsidianai-dnd-space:matrix.manamesh.org"

    def test_stable_per_id(self):
        # Same id -> same alias every call (idempotency depends on this).
        p1 = _profile(id="dm_avernus")
        p2 = _profile(id="dm_avernus", display_name="Other Name")
        assert p1.room_alias_localpart() == p2.room_alias_localpart()
        assert p1.space_alias(SERVER) == p2.space_alias(SERVER)

    def test_distinct_per_id(self):
        a = _profile(id="daily").room_alias_localpart()
        b = _profile(id="dnd").room_alias_localpart()
        assert a != b

    def test_derived_localparts_are_legal(self):
        # Including a snake_case id with underscores (a legal alias char).
        for vid in ("daily", "dnd", "dm_avernus", "x9_y"):
            p = _profile(id=vid)
            assert ALIAS_LOCALPART_RE.match(p.room_alias_localpart())
            assert ALIAS_LOCALPART_RE.match(p.space_alias_localpart())


# --- Fake nio client ----------------------------------------------------------


class FakeClient:
    """Records room_create / room_put_state calls and answers
    room_resolve_alias from a configurable map.

    `resolved` maps full_alias -> room_id for aliases that already exist. A
    successful room_create adds its alias to `resolved` so a *subsequent*
    resolve of the same alias hits (models real-server idempotency and lets the
    end-to-end test assert a second boot creates nothing).
    """

    def __init__(self, resolved=None, create_results=None):
        # The bot's own mxid: ensure_room must put the CREATOR in the
        # power_level_content_override (synapse rejects an override without it).
        self.user_id = "@obsidianai:matrix.manamesh.org"
        self.resolved = dict(resolved or {})
        # Optional override: full_alias -> RoomCreateError to force the race
        # path. Default is a fresh successful create with a synthetic room id.
        self._create_results = dict(create_results or {})
        self.create_calls = []          # list of kwargs dicts
        self.put_state_calls = []       # list of kwargs dicts
        self.resolve_calls = []         # list of aliases
        self._next_room_seq = 0

    async def room_resolve_alias(self, room_alias):
        self.resolve_calls.append(room_alias)
        rid = self.resolved.get(room_alias)
        if rid is not None:
            return nio.RoomResolveAliasResponse(
                room_alias=room_alias, room_id=rid, servers=[SERVER],
            )
        return nio.RoomResolveAliasError.from_dict(
            {"errcode": "M_NOT_FOUND", "error": "Room alias not found."}
        )

    async def room_create(self, **kwargs):
        self.create_calls.append(kwargs)
        alias_localpart = kwargs.get("alias")
        full_alias = f"#{alias_localpart}:{SERVER}"
        forced = self._create_results.get(full_alias)
        if isinstance(forced, nio.RoomCreateError):
            return forced
        self._next_room_seq += 1
        room_id = f"!created{self._next_room_seq}:{SERVER}"
        # Model server-side alias binding so a later resolve finds it.
        self.resolved[full_alias] = room_id
        return nio.RoomCreateResponse(room_id=room_id)

    async def room_put_state(self, **kwargs):
        self.put_state_calls.append(kwargs)
        return nio.RoomPutStateResponse(
            event_id="$evt", room_id=kwargs["room_id"],
        )


def _create_error(errcode="M_UNKNOWN", msg="boom"):
    return nio.RoomCreateError.from_dict({"errcode": errcode, "error": msg})


# --- 2a. ensure_room decision logic ------------------------------------------


class TestEnsureRoomDecision:
    def test_resolves_so_no_create(self):
        alias = "#obsidianai-daily:matrix.manamesh.org"
        client = FakeClient(resolved={alias: "!existing:matrix.manamesh.org"})
        room_id = _run(ensure_room(
            client,
            full_alias=alias,
            alias_localpart="obsidianai-daily",
            name="Daily",
            owner_mxid=OWNER,
            is_space=False,
        ))
        assert room_id == "!existing:matrix.manamesh.org"
        assert client.create_calls == []  # the key assertion: no create

    def test_not_found_creates_unencrypted_with_invite_and_alias(self):
        alias = "#obsidianai-daily:matrix.manamesh.org"
        client = FakeClient(resolved={})  # nothing resolves -> must create
        room_id = _run(ensure_room(
            client,
            full_alias=alias,
            alias_localpart="obsidianai-daily",
            name="Daily",
            owner_mxid=OWNER,
            is_space=False,
        ))
        assert room_id.startswith("!created")
        assert len(client.create_calls) == 1
        call = client.create_calls[0]

        # alias localpart passed (so a second boot resolves + reuses)
        assert call["alias"] == "obsidianai-daily"
        # owner invited
        assert call["invite"] == [OWNER]
        # owner AND the creator (the bot) both at PL 100 — synapse rejects a
        # power_level_content_override that omits the creator (the live bug #156
        # hit: "'users' did not contain @obsidianai").
        assert call["power_level_override"]["users"][OWNER] == 100
        assert call["power_level_override"]["users"]["@obsidianai:matrix.manamesh.org"] == 100
        # private
        assert call["visibility"] == nio.RoomVisibility.private
        # a plain room, not a space
        assert call.get("space") is False
        # UNENCRYPTED GUARANTEE: no encryption requested anywhere.
        assert "m.room.encryption" not in _initial_state_event_types(call)
        # preset must not be a public/encryption-implying one
        assert call["preset"] == nio.RoomPreset.trusted_private_chat

    def test_space_create_sets_space_true(self):
        alias = "#obsidianai-daily-space:matrix.manamesh.org"
        client = FakeClient(resolved={})
        room_id = _run(ensure_room(
            client,
            full_alias=alias,
            alias_localpart="obsidianai-daily-space",
            name="Daily (obsidianai)",
            owner_mxid=OWNER,
            is_space=True,
        ))
        assert room_id.startswith("!created")
        assert client.create_calls[0]["space"] is True
        assert "m.room.encryption" not in _initial_state_event_types(
            client.create_calls[0]
        )

    def test_create_race_falls_back_to_reresolve(self):
        # First resolve misses -> we attempt create -> create ERRORS (someone
        # else won the race) -> we re-resolve and now it hits.
        alias = "#obsidianai-daily:matrix.manamesh.org"

        class RacingClient(FakeClient):
            async def room_create(self, **kwargs):
                self.create_calls.append(kwargs)
                # Simulate the concurrent winner binding the alias, then we
                # fail with M_ROOM_IN_USE.
                self.resolved[alias] = "!raced:matrix.manamesh.org"
                return _create_error("M_ROOM_IN_USE", "Room alias in use.")

        client = RacingClient(resolved={})
        room_id = _run(ensure_room(
            client,
            full_alias=alias,
            alias_localpart="obsidianai-daily",
            name="Daily",
            owner_mxid=OWNER,
            is_space=False,
        ))
        assert room_id == "!raced:matrix.manamesh.org"
        assert len(client.create_calls) == 1
        # one miss before create, one hit after
        assert client.resolve_calls.count(alias) == 2

    def test_create_hard_failure_returns_none(self):
        alias = "#obsidianai-daily:matrix.manamesh.org"

        class FailingClient(FakeClient):
            async def room_create(self, **kwargs):
                self.create_calls.append(kwargs)
                return _create_error("M_FORBIDDEN", "nope")  # alias never binds

        client = FailingClient(resolved={})
        room_id = _run(ensure_room(
            client,
            full_alias=alias,
            alias_localpart="obsidianai-daily",
            name="Daily",
            owner_mxid=OWNER,
            is_space=False,
        ))
        assert room_id is None


def _initial_state_event_types(create_kwargs):
    """Event types in the room_create initial_state, if any. The bootstrap
    passes no initial_state at all, so this is empty — which is exactly the
    unencrypted guarantee (no m.room.encryption event)."""
    return {
        ev.get("type")
        for ev in create_kwargs.get("initial_state", []) or []
    }


# --- 2b. ensure_orchestrator_rooms end-to-end --------------------------------


class TestEnsureOrchestratorRooms:
    def test_fresh_boot_creates_nests_and_mutates_profile(self):
        profile = _profile(id="daily")
        assert profile.matrix_room_id is None
        assert profile.matrix_space_id is None

        client = FakeClient(resolved={})
        _run(ensure_orchestrator_rooms(client, [profile], SERVER, OWNER))

        # Space + room both created (2 creates), space first.
        assert len(client.create_calls) == 2
        assert client.create_calls[0]["space"] is True   # space first
        assert client.create_calls[1]["space"] is False  # then room

        # Profile mutated in place to the created IDs.
        assert profile.matrix_room_id is not None
        assert profile.matrix_space_id is not None
        assert profile.matrix_room_id != profile.matrix_space_id

        # Nesting: m.space.child on the Space (state_key = room_id) and
        # m.space.parent on the room (state_key = space_id).
        child = [c for c in client.put_state_calls
                 if c["event_type"] == "m.space.child"]
        parent = [c for c in client.put_state_calls
                  if c["event_type"] == "m.space.parent"]
        assert len(child) == 1
        assert len(parent) == 1
        assert child[0]["room_id"] == profile.matrix_space_id
        assert child[0]["state_key"] == profile.matrix_room_id
        assert parent[0]["room_id"] == profile.matrix_room_id
        assert parent[0]["state_key"] == profile.matrix_space_id

    def test_second_boot_is_idempotent_no_creates(self):
        profile = _profile(id="daily")
        # Pre-seed the resolver as if a previous boot already created both.
        client = FakeClient(resolved={
            profile.space_alias(SERVER): "!space:matrix.manamesh.org",
            profile.room_alias(SERVER): "!room:matrix.manamesh.org",
        })
        _run(ensure_orchestrator_rooms(client, [profile], SERVER, OWNER))

        assert client.create_calls == []  # nothing created on a warm boot
        assert profile.matrix_space_id == "!space:matrix.manamesh.org"
        assert profile.matrix_room_id == "!room:matrix.manamesh.org"

    def test_two_profiles_get_distinct_rooms(self):
        p_daily = _profile(id="daily", display_name="Daily")
        p_dnd = _profile(id="dnd", display_name="DnD")
        client = FakeClient(resolved={})
        _run(ensure_orchestrator_rooms(
            client, [p_daily, p_dnd], SERVER, OWNER,
        ))
        assert p_daily.matrix_room_id != p_dnd.matrix_room_id
        assert p_daily.matrix_space_id != p_dnd.matrix_space_id
        # Each profile's room routes back to itself (the invariant the rest of
        # the bot relies on once matrix_room_id is set at runtime).
        from vault_profiles import get_profile_by_room
        profiles = [p_daily, p_dnd]
        assert get_profile_by_room(
            profiles, p_dnd.matrix_room_id) is p_dnd
        assert get_profile_by_room(
            profiles, p_daily.matrix_room_id) is p_daily


def test_read_only_profile_bootstraps_like_others():
    # A read_only profile (infra) self-provisions its room + Space exactly like
    # a writable one — read-only changes nothing about bootstrap.
    profile = _profile(
        id="infra",
        read_only=True,
        git_token_env="OBSIDIANAI_INFRA_GITLAB_TOKEN",
        sparse_exclude=["secrets/"],
    )
    client = FakeClient(resolved={})
    _run(ensure_orchestrator_rooms(client, [profile], SERVER, OWNER))
    assert len(client.create_calls) == 2              # space + room
    assert profile.matrix_room_id is not None
    assert profile.matrix_space_id is not None
    assert client.create_calls[1]["alias"] == "obsidianai-infra"
