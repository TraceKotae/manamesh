"""Self-bootstrap of the orchestrator rooms + Spaces.

Daniel's requirement: ZERO manual room creation. On startup `@obsidianai`
CREATES AND OWNS each profile's orchestrator room and its Space and invites the
human owner — idempotently, through the client API alone: a room's creator
needs no server admin right, and the bot holds none (ADR-0030, amended
2026-12-04). The rest of
the codebase still routes by `profile.matrix_room_id`; the only change is that
this module is the *source* of that id (resolved from a stable alias) rather
than a value pinned in the profiles YAML.

For each profile we:

  1. Ensure the **Space** first (so the room can be nested under it):
     resolve `#obsidianai-{id}-space:{server}`; reuse if it resolves, else
     create it with `space=True`.
  2. Ensure the **orchestrator room**: resolve `#obsidianai-{id}:{server}`;
     reuse or create likewise.
  3. **Nest** the room under the Space (`m.space.child` on the Space keyed by
     room_id + `m.space.parent` on the room keyed by space_id) — best effort.
  4. Mutate `profile.matrix_room_id` / `profile.matrix_space_id` in memory so
     event routing and ephemeral-room nesting work for the rest of the process.

Idempotency: a second boot resolves the existing aliases and creates nothing.
The create path also tolerates the alias/room-exists race (another boot, or a
slow first boot) by falling back to a re-resolve.

UNENCRYPTED GUARANTEE: the bot is matrix-nio WITHOUT olm — an encrypted room
would make it blind. We NEVER request encryption: no `m.room.encryption` state
event is ever sent, and none of the nio room presets enable it. This module
must never add one.

matrix-nio (0.25.2) API used here:
  - client.room_resolve_alias(room_alias) -> RoomResolveAliasResponse
        (.room_id) | RoomResolveAliasError
  - client.room_create(visibility, alias=<localpart>, name, preset, invite,
        power_level_override, space=<bool>) -> RoomCreateResponse(.room_id)
        | RoomCreateError(.message)
        (space=True sets creation_content.type = "m.space"; `alias` is the
         localpart only — nio assembles '#localpart:server'.)
  - client.room_put_state(room_id, event_type, content, state_key)
        -> RoomPutStateResponse | RoomPutStateError(.message)
"""
from __future__ import annotations

import logging

import nio

logger = logging.getLogger(__name__)

# Owner power level in the bot-provisioned rooms. 100 = full admin, so Daniel
# co-owns the room alongside the bot (which is room creator and also PL 100).
_OWNER_POWER_LEVEL = 100


def _server_name(mxid: str) -> str:
    """Domain part of a Matrix user id ('@u:server' -> 'server'). Mirrors how
    MatrixBot.create_ephemeral_room derives the `via` server."""
    return mxid.split(":", 1)[1]


async def _resolve_alias(client, full_alias: str) -> str | None:
    """Return the room_id an alias resolves to, or None if it does not exist.

    A RoomResolveAliasError is the normal "alias not found" signal (M_NOT_FOUND)
    and means "create it"; we log at debug and return None. Any other resolve
    failure also returns None (treated as not-found → attempt create, which is
    itself idempotent), but is logged at warning so it is visible.
    """
    resp = await client.room_resolve_alias(full_alias)
    if isinstance(resp, nio.RoomResolveAliasResponse):
        return resp.room_id
    # RoomResolveAliasError (or any non-success): not resolvable right now.
    message = getattr(resp, "message", repr(resp))
    logger.debug("Alias %s did not resolve (%s)", full_alias, message)
    return None


async def ensure_room(
    client,
    *,
    full_alias: str,
    alias_localpart: str,
    name: str,
    owner_mxid: str,
    is_space: bool,
) -> str | None:
    """Resolve-or-create a single room/Space by its alias. Returns the
    room_id, or None on hard failure.

    DECISION LOGIC (the bit the unit test pins):
      - alias resolves          -> reuse that room_id, create NOTHING
      - alias does not resolve   -> room_create(...) with:
            * the alias localpart (so a second boot resolves + reuses)
            * invite=[owner], power_level_override giving owner PL 100
            * preset=trusted_private_chat, visibility=private
            * space=is_space
            * NO encryption (never passes m.room.encryption)
      - create reports the alias/room already exists (a race) -> re-resolve
        and reuse.

    This is the ONLY place rooms are provisioned, and it is safe to call on
    every boot.
    """
    existing = await _resolve_alias(client, full_alias)
    if existing is not None:
        logger.info(
            "Reusing existing %s %s (alias %s)",
            "space" if is_space else "room", existing, full_alias,
        )
        return existing

    logger.info(
        "Creating %s for alias %s (owner=%s)",
        "space" if is_space else "room", full_alias, owner_mxid,
    )
    # power_level_override: hand BOTH the creator (the bot) and the owner PL 100.
    # A power_level_content_override REPLACES the default power levels, so synapse
    # REJECTS it ("not a valid power_level_content_override: 'users' did not
    # contain <creator>") unless the creator is listed explicitly — the default
    # "creator is PL 100" does NOT survive an override. We intentionally do NOT
    # pass initial_state with m.room.encryption — the room stays unencrypted
    # (load-bearing: the bot has no olm).
    pl_users = {owner_mxid: _OWNER_POWER_LEVEL}
    if client.user_id:
        pl_users[client.user_id] = _OWNER_POWER_LEVEL
    resp = await client.room_create(
        visibility=nio.RoomVisibility.private,
        alias=alias_localpart,
        name=name,
        preset=nio.RoomPreset.trusted_private_chat,
        invite=[owner_mxid],
        power_level_override={"users": pl_users},
        space=is_space,
    )
    if isinstance(resp, nio.RoomCreateResponse):
        logger.info(
            "Created %s %s (alias %s)",
            "space" if is_space else "room", resp.room_id, full_alias,
        )
        return resp.room_id

    # Create failed. The common benign cause is a race: the alias/room got
    # created concurrently (another boot) between our resolve and our create.
    # Re-resolve and reuse if so; otherwise it is a real failure.
    message = getattr(resp, "message", repr(resp))
    reresolved = await _resolve_alias(client, full_alias)
    if reresolved is not None:
        logger.info(
            "Create of %s raced (%s); reusing concurrently-created %s",
            full_alias, message, reresolved,
        )
        return reresolved
    logger.error(
        "Failed to create %s for alias %s: %s",
        "space" if is_space else "room", full_alias, message,
    )
    return None


async def _nest_room_in_space(
    client, *, room_id: str, space_id: str, via_server: str
) -> None:
    """Best-effort two-sided nesting: m.space.child on the Space (state_key =
    room_id) and m.space.parent on the room (state_key = space_id). Logs and
    swallows failures — a missing parent/child link is cosmetic, not fatal."""
    via = [via_server]
    try:
        child = await client.room_put_state(
            room_id=space_id,
            event_type="m.space.child",
            content={"via": via},
            state_key=room_id,
        )
        if isinstance(child, nio.RoomPutStateError):
            logger.warning(
                "Failed to set m.space.child on space %s for room %s: %s",
                space_id, room_id, child.message,
            )
    except Exception:
        logger.exception(
            "Error setting m.space.child on space %s for room %s",
            space_id, room_id,
        )
    try:
        parent = await client.room_put_state(
            room_id=room_id,
            event_type="m.space.parent",
            content={"via": via, "canonical": True},
            state_key=space_id,
        )
        if isinstance(parent, nio.RoomPutStateError):
            logger.warning(
                "Failed to set m.space.parent on room %s for space %s: %s",
                room_id, space_id, parent.message,
            )
    except Exception:
        logger.exception(
            "Error setting m.space.parent on room %s for space %s",
            room_id, space_id,
        )


async def ensure_orchestrator_rooms(
    client,
    profiles,
    server_name: str,
    owner_mxid: str,
) -> None:
    """For EACH profile, ensure its Space + orchestrator room exist (creating
    and owning them if absent), invite the owner, nest the room under the
    Space, and write the resolved IDs back onto the in-memory profile so the
    rest of the process routes correctly.

    Idempotent: re-running resolves the existing aliases and changes nothing.
    Per-profile failures are logged and skipped so one bad profile can't block
    the others (and the bot then simply won't route that profile's room until a
    later boot succeeds).
    """
    for profile in profiles:
        # Headless vaults (matrix_presence=False — the agentic recording-notes
        # content vaults, ADR-0038) get NO orchestrator room/Space: they're
        # driven by the git-as-queue scanner, never by chat.
        if not profile.matrix_presence:
            logger.info(
                "Skipping orchestrator room for headless profile %s "
                "(matrix_presence=False)", profile.id,
            )
            continue
        try:
            space_alias = profile.space_alias(server_name)
            room_alias = profile.room_alias(server_name)

            # 1. Space first (so the room can be nested under it).
            space_id = await ensure_room(
                client,
                full_alias=space_alias,
                alias_localpart=profile.space_alias_localpart(),
                name=f"{profile.display_name} (obsidianai)",
                owner_mxid=owner_mxid,
                is_space=True,
            )

            # 2. Orchestrator room.
            room_id = await ensure_room(
                client,
                full_alias=room_alias,
                alias_localpart=profile.room_alias_localpart(),
                name=profile.display_name,
                owner_mxid=owner_mxid,
                is_space=False,
            )

            # 3. Nest the room under the Space (best effort).
            if room_id is not None and space_id is not None:
                await _nest_room_in_space(
                    client,
                    room_id=room_id,
                    space_id=space_id,
                    via_server=server_name,
                )

            # 4. Mutate the in-memory profile so routing + ephemeral-room
            #    nesting work for the rest of the process. Only overwrite on a
            #    successful resolve so a transient failure doesn't blank a
            #    value that was pinned in the YAML.
            if room_id is not None:
                profile.matrix_room_id = room_id
            if space_id is not None:
                profile.matrix_space_id = space_id

            logger.info(
                "Bootstrapped profile %s: room=%s space=%s",
                profile.id, profile.matrix_room_id, profile.matrix_space_id,
            )
        except Exception:
            logger.exception(
                "Failed to bootstrap orchestrator room/space for profile %s "
                "(continuing with other profiles)",
                profile.id,
            )
