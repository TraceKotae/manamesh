"""Hermetic tests for the bot's startup orchestrator-room provisioning.

NO network. Regression cover for the mesh-not-ready STARTUP RACE: the
orchestrator rooms used to be provisioned by a single best-effort call in
main.lifespan that ran BEFORE the NetBird sidecar had finished peering. When
that call lost the race, every profile.matrix_room_id stayed None for the
container's whole life and the bot then synced normally while _profile_for()
matched nothing — so every orchestrator-room message (text AND voice) was
silently dropped (the live incident: two voice messages into #obsidianai-daily
went unanswered while the pod reported "healthy").

MatrixBot._provision_orchestrator_rooms now RETRIES until every profile
resolves. These drive that method with a stubbed ensure_orchestrator_rooms
that models the mesh coming up after N attempts — no real matrix/nio calls.
"""
import asyncio
import types

import nio
import pytest

from bot.matrix_bot import MatrixBot
from vault_profiles import VaultProfile

OWNER = "@daniel:matrix.manamesh.org"


def _run(coro):
    """Drive a coroutine to completion without pytest-asyncio (not in the gate
    venv) — mirrors test_bootstrap's helper."""
    return asyncio.run(coro)


def _profile(vid):
    # matrix_room_id intentionally omitted — the bot fills it at runtime.
    return VaultProfile(
        id=vid,
        display_name=vid.capitalize(),
        git_url=f"https://gitlab.manamesh.org/campaigns/{vid}.git",
        worker_vault_path=f"/data/vaults/{vid}/work",
        index_path=f"/data/vaults/{vid}/index",
        system_prompt_file=f"{vid}.md",
    )


def _make_bot(profiles):
    """A MatrixBot with stub settings — constructs a real (inert, network-free)
    nio.AsyncClient but never calls it: ensure_orchestrator_rooms is stubbed."""
    settings = types.SimpleNamespace(
        matrix_homeserver="https://matrix.manamesh.org",
        matrix_user_id="@obsidianai:matrix.manamesh.org",
        matrix_access_token="syt_test_only",
        matrix_owner_id=OWNER,
    )
    return MatrixBot(settings, db=None, vault_profiles=list(profiles))


def _mesh_up_on(attempt_n, profiles, counter):
    """Fake ensure_orchestrator_rooms that 'resolves' every room once
    `attempt_n` attempts have been made (models the sidecar finishing peering
    after a few tries)."""
    async def fake():
        counter["n"] += 1
        if counter["n"] >= attempt_n:
            for p in profiles:
                p.matrix_room_id = f"!{p.id}:matrix.manamesh.org"
    return fake


class TestProvisionOrchestratorRooms:
    def test_retries_until_every_profile_resolves(self):
        # The race: the first two attempts resolve nothing (sidecar still
        # peering); the mesh comes up on the third.
        daily, dnd = _profile("daily"), _profile("dnd")
        assert daily.matrix_room_id is None and dnd.matrix_room_id is None
        bot = _make_bot([daily, dnd])
        counter = {"n": 0}
        bot.ensure_orchestrator_rooms = _mesh_up_on(3, [daily, dnd], counter)

        _run(bot._provision_orchestrator_rooms(retry_delay=0))

        assert counter["n"] == 3  # kept retrying, did not give up after one try
        assert daily.matrix_room_id == "!daily:matrix.manamesh.org"
        assert dnd.matrix_room_id == "!dnd:matrix.manamesh.org"

    def test_warm_boot_resolves_on_first_attempt(self):
        # Matrix reachable from the start (existing aliases): exactly one call,
        # no needless retries.
        p = _profile("daily")
        bot = _make_bot([p])
        counter = {"n": 0}
        bot.ensure_orchestrator_rooms = _mesh_up_on(1, [p], counter)

        _run(bot._provision_orchestrator_rooms(retry_delay=0))

        assert counter["n"] == 1

    def test_partial_resolution_does_not_terminate(self):
        # The original bug entered the live loop with SOME rooms unrouted.
        # Provisioning must keep retrying until the LAST profile resolves, not
        # stop as soon as one does.
        daily, dnd = _profile("daily"), _profile("dnd")
        bot = _make_bot([daily, dnd])
        counter = {"n": 0}

        async def fake():
            counter["n"] += 1
            daily.matrix_room_id = "!daily:matrix.manamesh.org"  # resolves at once
            if counter["n"] >= 4:
                dnd.matrix_room_id = "!dnd:matrix.manamesh.org"  # dnd lags behind
        bot.ensure_orchestrator_rooms = fake

        _run(bot._provision_orchestrator_rooms(retry_delay=0))

        assert counter["n"] == 4
        assert dnd.matrix_room_id == "!dnd:matrix.manamesh.org"


class TestFirstSyncEvent:
    """bot.first_sync — the proven-connectivity milestone OTHER tasks wait on
    (deferred vault indexing, main.index_vaults_after_first_sync)."""

    def test_starts_unset(self):
        bot = _make_bot([_profile("daily")])
        assert not bot.first_sync.is_set()

    def test_set_after_first_successful_sync_before_provisioning(self):
        # sync_forever must set the event as soon as the initial sync proves
        # the mesh, BEFORE the provisioning step (whose own retry loop must
        # not delay waiters).
        bot = _make_bot([_profile("daily")])
        seen = {}

        async def fake_sync(timeout):
            # sync_forever only isinstance-checks the response type
            return nio.SyncResponse.__new__(nio.SyncResponse)

        async def fake_provision():
            seen["event_set_at_provision"] = bot.first_sync.is_set()
            raise asyncio.CancelledError  # stop the loop after step 2 starts

        bot.client.sync = fake_sync
        bot._provision_orchestrator_rooms = fake_provision

        with pytest.raises(asyncio.CancelledError):
            _run(bot.sync_forever())

        assert seen["event_set_at_provision"] is True
        assert bot.first_sync.is_set()
