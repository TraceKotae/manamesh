import asyncio
import json
import logging
import os
import re
import struct
import uuid as uuid_mod
import wave

import aiohttp
import nio

from bot.bootstrap import ensure_orchestrator_rooms
from bot.commands import (
    handle_end,
    handle_end_all,
    handle_model,
    handle_new,
    handle_new_ephemeral,
    handle_status,
    handle_tts,
    handle_tts_model,
    handle_unpause,
    handle_usage,
    parse_model_command,
    parse_tts_command,
    parse_tts_model_command,
)
from bot.help import render_help
from db.database import Database
from db.models import Job
from vault_profiles import (
    VaultProfile,
    get_profile_by_id,
    get_profile_by_room,
)

logger = logging.getLogger(__name__)

# MSC1767 voice-message waveform: a cosmetic placeholder (0–1024 ints; clients
# only draw it). A gentle repeating swell reads better than a flat bar.
_VOICE_WAVEFORM = [300, 480, 660, 820, 660, 480] * 10


def _audio_meta(file_path: str) -> tuple[str, int | None]:
    """(mimetype, duration_ms|None) for the audio formats the briefing uses.

    ogg/opus (the tts portal's voice-message format): the last OggS page's
    granule position is the total sample count at opus's fixed 48 kHz — a
    whole-file scan is fine at briefing sizes. wav: the stdlib header read.
    Duration is cosmetic-but-wanted (the voice-message UI shows it); None on
    any parse trouble."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext in (".ogg", ".opus", ".oga"):
        try:
            with open(file_path, "rb") as f:
                data = f.read()
            idx = data.rfind(b"OggS")
            if idx >= 0 and idx + 14 <= len(data):
                granule = struct.unpack_from("<q", data, idx + 6)[0]
                if granule > 0:
                    return "audio/ogg", int(granule * 1000 / 48000)
        except OSError:
            pass
        return "audio/ogg", None
    try:
        with wave.open(file_path, "rb") as w:
            return "audio/wav", int(w.getnframes() / w.getframerate() * 1000)
    except Exception:  # noqa: BLE001 — duration is cosmetic
        return "audio/wav", None

# Backoff between orchestrator-room provisioning attempts at startup — the
# same cadence sync_forever uses for its own reconnects.
_ORCHESTRATOR_BOOTSTRAP_RETRY_SECONDS = 5


class MatrixBot:
    """The single Matrix bot instance, joined to N profile rooms.

    Multi-vault routing: every event handler looks up the active profile
    by `room.room_id` via `_profile_for(room)`. Events from rooms not bound
    to any profile are silently dropped (same behavior as before; the room
    filter just becomes a profile lookup).

    All db calls (create_conversation, get_active_conversation,
    create_message, create_job) plumb the profile's id as `vault_id` so
    each room's conversation history is fully isolated.

    `send_message` and `redact_message` take an explicit `room_id` so the
    bot can reply in the correct room — both for event-handler call sites
    (which derive room_id from the incoming event) and for the API router
    call sites in `complete_job`/`fail_job` (which derive room_id from the
    job's vault profile).
    """

    def __init__(
        self,
        settings,
        db: Database,
        vault_profiles: list[VaultProfile],
        startup_reaped_failures: list[Job] | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.vault_profiles = vault_profiles
        # Failed-job notifications drained once after initial sync. The
        # caller (main.lifespan) passes the same list it stashed on
        # app.state.startup_reaped_failures so the bot mutates the same
        # object — clear-after-drain semantics work either way.
        self._startup_reaped_failures: list[Job] = (
            startup_reaped_failures if startup_reaped_failures is not None else []
        )
        self.client = nio.AsyncClient(
            settings.matrix_homeserver,
            settings.matrix_user_id,
        )
        self.client.access_token = settings.matrix_access_token
        self.client.user_id = settings.matrix_user_id
        self.client.device_id = "OBSIDIANAI_BOT"
        # Track whether we've done initial sync (to skip old messages)
        self._initial_sync_done = False
        # Event form of the same milestone, for tasks OUTSIDE the bot that must
        # wait for proven mesh connectivity before touching other mesh services
        # (deferred vault indexing — main.index_vaults_after_first_sync). Set
        # once by sync_forever after the first successful sync; never cleared
        # on reconnects.
        self.first_sync = asyncio.Event()
        # Whether the orchestrator rooms have been provisioned (resolved/created
        # and written back onto the profiles). Set once, by sync_forever, AFTER
        # the first successful sync — never in lifespan, so a NetBird sidecar
        # still peering at container start can't permanently strand the bot
        # with matrix_room_id == None (see _provision_orchestrator_rooms).
        self._orchestrator_rooms_ready = False
        # Ephemeral room cache: room_id -> vault_id.
        # Loaded from DB at startup, updated on room creation/deletion.
        self._ephemeral_rooms: dict[str, str] = {}

    def _profile_for(self, room: nio.MatrixRoom) -> VaultProfile | None:
        """Resolve the active profile for an incoming event's room.
        Returns None if the room is not bound to any profile (drop event)."""
        return get_profile_by_room(self.vault_profiles, room.room_id)

    def _from_owner(self, room: nio.MatrixRoom, event: nio.Event) -> bool:
        """Every inbound handler's first question: the bot acts for one account, its owner's
        (MATRIX_OWNER_ID — the account its rooms invite at PL 100), and a message, a voice note,
        a file or a `!` command from any other does nothing ([[obsidianai-api-door-closed]],
        ADR-0030 amended 2026-10-25). Its own events come back through sync and stop here
        silently; anyone else's leaves a line."""
        if event.sender == self.settings.matrix_user_id:
            return False
        if event.sender == self.settings.matrix_owner_id:
            return True
        logger.warning(
            "Dropped an event from %s in %s: the bot acts for %s alone",
            event.sender, room.room_id, self.settings.matrix_owner_id,
        )
        return False

    async def start(self) -> None:
        """Set up callbacks. The bot also auto-accepts invitations to
        any room that matches a configured profile's matrix_room_id —
        this is how new vaults light up: the user creates a room,
        invites @obsidianbuddy, and on the next sync the bot accepts.
        Invites to rooms NOT in the profile list are silently ignored,
        so the bot never joins random rooms it gets invited to."""
        self.client.add_event_callback(self._on_room_message, nio.RoomMessageText)
        self.client.add_event_callback(self._on_room_message_audio, nio.RoomMessageAudio)
        self.client.add_event_callback(self._on_room_message_file, nio.RoomMessageImage)
        self.client.add_event_callback(self._on_room_message_file, nio.RoomMessageFile)
        # After each sync response, check for pending invites and accept
        # the ones that correspond to a configured profile.
        self.client.add_response_callback(
            self._on_sync_response, nio.SyncResponse
        )
        room_ids = [p.matrix_room_id for p in self.vault_profiles]
        logger.info(
            "Matrix bot ready as %s (homeserver=%s, rooms=%s)",
            self.settings.matrix_user_id,
            self.settings.matrix_homeserver,
            room_ids,
        )

    async def ensure_orchestrator_rooms(self) -> None:
        """Self-provision (create + own) each profile's orchestrator room and
        Space, invite the owner, and write the resolved IDs back onto the
        in-memory profiles. Idempotent — see bot/bootstrap.

        Called once from main.lifespan AFTER start() (the bot uses a static
        access token, so it is already "logged in") and BEFORE sync_forever,
        so every profile has its matrix_room_id / matrix_space_id populated
        before any event routing or invite auto-accept runs."""
        server_name = self.settings.matrix_user_id.split(":", 1)[1]
        await ensure_orchestrator_rooms(
            self.client,
            self.vault_profiles,
            server_name,
            self.settings.matrix_owner_id,
        )

    async def _provision_orchestrator_rooms(
        self, *, retry_delay: float = _ORCHESTRATOR_BOOTSTRAP_RETRY_SECONDS
    ) -> None:
        """Resolve-or-create every profile's orchestrator room + Space,
        RETRYING until each profile has a matrix_room_id.

        Call only after a successful sync (matrix proven reachable). This
        provisioning used to be a single best-effort call in main.lifespan
        that ran BEFORE the NetBird sidecar had finished peering: when it lost
        that race it left every profile.matrix_room_id == None for the whole
        container lifetime, and the bot then synced normally while
        _profile_for() matched nothing — so every orchestrator-room message
        (text AND voice) was silently dropped. Resolving an existing alias is
        a plain read that succeeds whenever matrix is reachable, so the only
        way to stay unresolved is matrix being unreachable, in which case the
        bot can do nothing useful anyway and retrying is correct. Idempotent:
        ensure_orchestrator_rooms() reuses existing rooms, creating nothing on
        a warm boot.
        """
        attempt = 0
        while True:
            attempt += 1
            await self.ensure_orchestrator_rooms()
            # Only chat profiles get a room; headless recording vaults
            # (matrix_presence=False) are excluded so they never block this gate.
            chat_profiles = [p for p in self.vault_profiles if p.matrix_presence]
            if all(p.matrix_room_id for p in chat_profiles):
                logger.info(
                    "Orchestrator rooms provisioned for all %d chat profile(s) "
                    "(attempt %d)",
                    len(chat_profiles), attempt,
                )
                return
            unresolved = [
                p.id for p in chat_profiles if not p.matrix_room_id
            ]
            logger.warning(
                "Orchestrator rooms still unprovisioned for %s after attempt "
                "%d (matrix not reachable over the mesh yet?); retrying in %.0fs",
                unresolved, attempt, retry_delay,
            )
            await asyncio.sleep(retry_delay)

    async def _on_sync_response(self, response: nio.SyncResponse) -> None:
        """Safety-net handler: after each sync response, check for any
        new pending invites to configured profile rooms and accept
        them. The primary path for accepting pending invites is the
        explicit call from `sync_forever` after initial sync; this
        callback catches invites that arrive while the bot is already
        running (e.g. user adds a new profile + room without
        restarting the container)."""
        if self.client.invited_rooms:
            await self._accept_configured_invites()

    def _profile_for_room_id(self, room_id: str) -> VaultProfile | None:
        """Lookup variant that takes a room_id string directly (not a
        nio.MatrixRoom). Used by the invite auto-accept handler."""
        return get_profile_by_room(self.vault_profiles, room_id)

    async def sync_forever(self) -> None:
        """Run the sync loop with auto-restart on errors.

        Startup ordering is load-bearing for the mesh-not-ready race (the
        NetBird sidecar may still be peering when this task first runs):

          1. Initial sync — retried until it succeeds. A SyncResponse is our
             proof that matrix is actually reachable over the mesh.
          2. Orchestrator-room provisioning + one-time post-sync setup that
             needs the resolved room IDs. Provisioning is retried until every
             profile resolves (see _provision_orchestrator_rooms) — this used
             to be a one-shot best-effort call in main.lifespan that ran
             BEFORE any connectivity, so a single failure left every
             matrix_room_id == None for the container's whole life and the bot
             silently dropped every orchestrator-room message (text AND voice).

        Each step is gated by its own flag so a sync reconnect (the outer
        except) re-runs whichever step has not completed, never the ones that
        have. Handlers gate on _initial_sync_done, so the events replayed by
        the initial sync are ignored (no history re-processing).
        """
        while True:
            try:
                # 1. Initial sync — proves matrix reachability.
                if not self._initial_sync_done:
                    resp = await self.client.sync(timeout=10000)
                    if not isinstance(resp, nio.SyncResponse):
                        logger.error("Initial sync failed: %s", resp)
                        await asyncio.sleep(5)
                        continue
                    self._initial_sync_done = True
                    self.first_sync.set()

                # 2. Provision orchestrator rooms (now reachable) + post-sync
                #    setup. If anything here raises, the flag stays False and
                #    the outer loop retries the whole block on reconnect.
                if not self._orchestrator_rooms_ready:
                    await self._provision_orchestrator_rooms()
                    # Accept any invites that were already pending when the bot
                    # started — the configured profile rooms might have been
                    # invited before the bot was running.
                    await self._accept_configured_invites()
                    await self._load_ephemeral_room_cache()
                    # Drain any "please resend" notifications for jobs that the
                    # startup sweep failed at the retry cap.
                    await self._drain_startup_reaped_failures()
                    self._orchestrator_rooms_ready = True
                    logger.info("Initial sync complete, now listening for messages")

                # 3. Live loop.
                await self.client.sync_forever(timeout=30000)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Matrix sync error, restarting in 5s")
                await asyncio.sleep(5)

    def _configured_space_ids(self) -> set[str]:
        """Collect all matrix_space_id values from profiles."""
        return {
            p.matrix_space_id
            for p in self.vault_profiles
            if p.matrix_space_id
        }

    async def _accept_configured_invites(self) -> None:
        """Walk client.invited_rooms and join any room that matches a
        configured profile or a configured matrix_space_id.

        Called once after initial sync (catches invites that were
        pending when the bot started). Also called from
        _on_sync_response after each subsequent sync (catches new
        invites while the bot is running)."""
        invited_room_ids = list(self.client.invited_rooms.keys())
        if not invited_room_ids:
            return
        logger.info(
            "Checking %d pending invite(s): %s",
            len(invited_room_ids), invited_room_ids,
        )
        space_ids = self._configured_space_ids()
        for room_id in invited_room_ids:
            profile = self._profile_for_room_id(room_id)
            is_space = room_id in space_ids
            if profile is None and not is_space:
                logger.info(
                    "Skipping invite to %s (no matching profile or space)",
                    room_id,
                )
                continue
            label = f"profile={profile.id}" if profile else "space"
            logger.info(
                "Accepting invite to %s (%s)", room_id, label,
            )
            try:
                resp = await self.client.join(room_id)
                if isinstance(resp, nio.JoinError):
                    logger.error(
                        "Failed to join %s: %s",
                        room_id, resp.message,
                    )
                else:
                    logger.info("Joined %s", room_id)
            except Exception:
                logger.exception(
                    "Exception while joining %s", room_id
                )

    async def _drain_startup_reaped_failures(self) -> None:
        """Post a Matrix notification for each job that the bee1 startup
        sweep marked as failed — a boxed chat answer caught by a landing (failed
        at once, never re-run; ADR-0095 §7) or a job that exhausted its auto-retries.

        Called once, immediately after the initial sync completes and
        configured invites have been accepted — i.e. the moment the bot
        is actually able to send messages. Each send is fire-and-forget:
        a Matrix error must not block further startup. The list is
        cleared after draining so a second call (e.g. after a sync
        reconnect, although the call site is gated by _initial_sync_done)
        is a no-op.
        """
        if not self._startup_reaped_failures:
            return
        logger.info(
            "Draining %d startup-reaped failure notification(s)",
            len(self._startup_reaped_failures),
        )
        for job in self._startup_reaped_failures:
            profile = get_profile_by_id(self.vault_profiles, job.vault_id)
            if profile is None:
                logger.warning(
                    "Reaped failure for job %s references unknown vault_id=%r; "
                    "no profile found, skipping notification",
                    job.id, job.vault_id,
                )
                continue
            if job.type == "speak_reply":
                # The answer's text is already in its room, and "resend" would ask
                # for the wrong thing; the job row keeps the reason.
                logger.warning(
                    "Reaped speak_reply job %s at the retry cap: an answer was not "
                    "read aloud", job.id,
                )
                continue
            # The job's OWN room — an ephemeral chat room for a chat answer, the
            # profile's orchestrator room otherwise — the same resolution the live
            # fail path uses (api/router.py _room_for_job), so a caught answer's
            # resend notice reaches the room it was asked in, not the main room.
            room_id = await self._room_for_reaped_job(job, profile)
            if not room_id:
                logger.warning(
                    "Reaped failure for job %s resolved no room; skipping notification",
                    job.id,
                )
                continue
            # Redact the ⏳ waiting line and the ack, as the live fail path does, so a
            # caught answer's room is not left with a stale "working on it" above the notice.
            payload = json.loads(job.payload) if job.payload else {}
            await self._safe_redact(payload.get("wait_event_id"), room_id)
            await self._safe_redact(payload.get("ack_event_id"), room_id)
            if job.type == "transcribe":
                body = (
                    "Your previous voice message couldn't be processed because "
                    "I was restarted before it finished. Please resend it."
                )
            else:
                body = (
                    "Your previous message couldn't be processed because "
                    "I was restarted before it finished. Please resend it."
                )
            try:
                await self.send_message(body, room_id)
            except Exception:
                logger.exception(
                    "Failed to send reaped-failure notification for job %s",
                    job.id,
                )
        self._startup_reaped_failures.clear()

    async def _room_for_reaped_job(self, job, profile) -> str | None:
        """The room a reaped job's notice belongs in: its conversation's ephemeral room
        when it has one, the profile's orchestrator room otherwise — mirrors
        api/router.py `_room_for_job`, which the live fail path uses."""
        conv = await self.db.get_conversation(job.conversation_id)
        if conv and conv.matrix_room_id:
            return conv.matrix_room_id
        return profile.matrix_room_id

    async def _safe_redact(self, event_id: str | None, room_id: str | None) -> None:
        """Redact a message, swallowing errors; a no-op if either arg is missing
        (mirrors api/router.py `_safe_redact`)."""
        if not event_id or not room_id:
            return
        try:
            await self.redact_message(event_id, room_id)
        except Exception:
            logger.warning("Failed to redact message %s in %s", event_id, room_id)

    def register_ephemeral_room(self, room_id: str, vault_id: str) -> None:
        """Register a newly created ephemeral room in the in-memory cache."""
        self._ephemeral_rooms[room_id] = vault_id

    async def _load_ephemeral_room_cache(self) -> None:
        """Populate the in-memory ephemeral room cache from DB."""
        for profile in self.vault_profiles:
            rooms = await self.db.get_active_rooms_for_vault(profile.id)
            for conv in rooms:
                if conv.matrix_room_id:
                    self._ephemeral_rooms[conv.matrix_room_id] = profile.id
        logger.info(
            "Loaded ephemeral room cache: %d rooms",
            len(self._ephemeral_rooms),
        )

    async def create_ephemeral_room(
        self, profile: VaultProfile, room_name: str, user_id: str
    ) -> str | None:
        """Create a private Matrix room and invite the user.
        If the profile has a matrix_space_id, add the room to that Space.
        Returns the room_id or None on failure."""
        resp = await self.client.room_create(
            visibility=nio.RoomVisibility.private,
            name=room_name,
            preset=nio.RoomPreset.private_chat,
            invite=[user_id],
            is_direct=False,
        )
        if isinstance(resp, nio.RoomCreateError):
            logger.error("Failed to create room: %s", resp.message)
            return None

        room_id = resp.room_id
        logger.info(
            "Created ephemeral room %s (%s) for %s",
            room_id, room_name, profile.id,
        )

        # Add to Space if configured
        if profile.matrix_space_id:
            try:
                space_resp = await self.client.room_put_state(
                    room_id=profile.matrix_space_id,
                    event_type="m.space.child",
                    content={"via": [self.settings.matrix_user_id.split(":")[1]]},
                    state_key=room_id,
                )
                if isinstance(space_resp, nio.RoomPutStateError):
                    logger.warning(
                        "Failed to add room %s to space: %s",
                        room_id, space_resp.message,
                    )
                else:
                    logger.info(
                        "Added room %s to space %s",
                        room_id, profile.matrix_space_id,
                    )
            except Exception:
                logger.exception(
                    "Error adding room %s to space", room_id,
                )

        return room_id

    async def delete_ephemeral_room(self, room_id: str) -> bool:
        """Delete a Matrix room via the Synapse admin API.
        Requires the bot to be a Synapse server admin."""
        url = (
            f"{self.settings.matrix_homeserver}"
            f"/_synapse/admin/v2/rooms/{room_id}"
        )
        headers = {
            "Authorization": f"Bearer {self.settings.matrix_access_token}",
            "Content-Type": "application/json",
        }
        body = {"purge": True, "force_purge": True}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.delete(
                    url, headers=headers, json=body
                ) as resp:
                    if resp.status == 200:
                        logger.info("Deleted room %s", room_id)
                        return True
                    text = await resp.text()
                    logger.error(
                        "Failed to delete room %s: %d %s",
                        room_id, resp.status, text,
                    )
                    return False
        except Exception:
            logger.exception("Error deleting room %s", room_id)
            return False

    async def close(self) -> None:
        await self.client.close()

    async def send_message(self, text: str, room_id: str) -> str | None:
        """Send a text message to the given room. Returns the event ID."""
        resp = await self.client.room_send(
            room_id=room_id,
            message_type="m.room.message",
            content={
                "msgtype": "m.text",
                "body": text,
                "format": "org.matrix.custom.html",
                "formatted_body": _markdown_to_html(text),
            },
        )
        if isinstance(resp, nio.RoomSendError):
            logger.error("Failed to send message: %s", resp.message)
            return None
        return resp.event_id

    async def redact_message(self, event_id: str, room_id: str) -> None:
        """Redact (delete) a message from the given room."""
        resp = await self.client.room_redact(
            room_id=room_id,
            event_id=event_id,
        )
        if isinstance(resp, nio.RoomRedactError):
            logger.error("Failed to redact message: %s", resp.message)

    async def send_audio(
        self, file_path: str, room_id: str, description: str = ""
    ) -> bool:
        """Upload a local audio file and post it as a VOICE MESSAGE (MSC3245) —
        the spoken morning briefing (ADR-0046). A plain m.audio renders as a
        file attachment, whose playback dies when the app backgrounds or the
        screen locks; the msc3245/msc1767 fields make Element use its voice-
        message player instead. Voice messages want ogg/opus (the briefing job
        requests format=opus from the tts portal); wav still works as a
        fallback. Rooms are unencrypted (no olm), so the plain mxc url is
        correct. Returns False on any failure; callers treat audio as
        best-effort."""
        size = os.path.getsize(file_path)
        name = os.path.basename(file_path)
        mime, duration = _audio_meta(file_path)
        info: dict = {"mimetype": mime, "size": size}
        if duration:
            info["duration"] = duration
        with open(file_path, "rb") as f:
            resp, _ = await self.client.upload(
                f, content_type=mime, filename=name, filesize=size
            )
        if isinstance(resp, nio.UploadError):
            logger.error("Failed to upload audio %s: %s", name, resp.message)
            return False
        send = await self.client.room_send(
            room_id=room_id,
            message_type="m.room.message",
            content={
                "msgtype": "m.audio",
                "body": description or name,
                "url": resp.content_uri,
                "info": info,
                # MSC3245 voice message + its MSC1767 audio block: the waveform
                # is a cosmetic placeholder (clients only render it), duration
                # is what the voice-message UI actually uses.
                "org.matrix.msc3245.voice": {},
                "org.matrix.msc1767.audio": {
                    "duration": duration or 0,
                    "waveform": _VOICE_WAVEFORM,
                },
            },
        )
        if isinstance(send, nio.RoomSendError):
            logger.error("Failed to send audio message: %s", send.message)
            return False
        return True

    # --- Event handlers ---

    async def _on_room_message(
        self, room: nio.MatrixRoom, event: nio.RoomMessageText
    ) -> None:
        if not self._initial_sync_done:
            return
        if not self._from_owner(room, event):
            return

        text = event.body.strip()
        room_id = room.room_id

        # 1. Is this an orchestrator room?
        profile = self._profile_for(room)
        if profile is not None:
            logger.info(
                "Orchestrator message in %s from %s: %s",
                profile.id, event.sender, text[:100],
            )
            command_reply = await self._compose_command_replies(
                text, profile, is_orchestrator=True, room_id=room_id,
                sender=event.sender,
            )
            if command_reply is not None:
                if command_reply != "__HANDLED__":
                    await self.send_message(command_reply, room_id)
                return
            # Regular message in orchestrator -> create new room
            await self._handle_orchestrator_message(
                text, event.event_id, event.sender, profile,
            )
            return

        # 2. Is this an ephemeral room?
        vault_id = self._ephemeral_rooms.get(room_id)
        if vault_id is None:
            # DB fallback
            conv = await self.db.get_conversation_by_room(room_id)
            if conv:
                vault_id = conv.vault_id
                self._ephemeral_rooms[room_id] = vault_id
        if vault_id is not None:
            profile = get_profile_by_id(self.vault_profiles, vault_id)
            if profile is None:
                return
            logger.info(
                "Ephemeral message in %s (vault=%s) from %s: %s",
                room_id, vault_id, event.sender, text[:100],
            )
            command_reply = await self._compose_command_replies(
                text, profile, is_orchestrator=False, room_id=room_id,
                sender=event.sender,
            )
            if command_reply is not None:
                if command_reply != "__HANDLED__":
                    await self.send_message(command_reply, room_id)
                return
            # Regular message in ephemeral room -> resume conversation
            await self._handle_ephemeral_message(
                text, event.event_id, profile, room_id,
            )
            return

        # 3. Unknown room — drop

    async def _compose_command_replies(
        self,
        text: str,
        profile: VaultProfile,
        *,
        is_orchestrator: bool = True,
        room_id: str | None = None,
        sender: str | None = None,
    ) -> str | None:
        """Dispatch text as one or more bot commands.

        Returns None if text is not a command (caller treats as regular
        message). Returns "__HANDLED__" if the command handled its own
        messaging (e.g. !end deletes the room).
        """
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        if not lines:
            return None

        replies: list[str] = []
        for line in lines:
            reply = await self._try_dispatch_command(
                line, profile,
                is_orchestrator=is_orchestrator, room_id=room_id,
                sender=sender,
            )
            if reply is None:
                return None
            if reply == "__HANDLED__":
                return "__HANDLED__"
            replies.append(reply)

        return "\n\n".join(replies)

    async def _try_dispatch_command(
        self,
        text: str,
        profile: VaultProfile,
        *,
        is_orchestrator: bool = True,
        room_id: str | None = None,
        sender: str | None = None,
    ) -> str | None:
        """If text is a recognized bot command, dispatch and return the reply.
        Returns None if not a command. Returns "__HANDLED__" for commands
        that manage their own messaging (e.g. !end)."""
        text_lower = text.lower()

        if text_lower == "!help":
            return render_help(is_orchestrator=is_orchestrator)

        if text_lower == "!end":
            if is_orchestrator:
                return None  # not a command in orchestrator
            await handle_end(self.db, self, room_id, sender)
            return "__HANDLED__"

        if text_lower == "!endall" or text_lower.startswith("!endall "):
            if not is_orchestrator:
                return None  # not a command in a workspace
            return await handle_end_all(self.db, self, profile, text[len("!endall"):], sender)

        if text_lower in ("!new", "new conversation"):
            if is_orchestrator:
                return None  # not a command in orchestrator
            return await handle_new_ephemeral(self.db, room_id)

        if text_lower == "!status":
            if not is_orchestrator:
                return None  # no-op in ephemeral rooms
            return await handle_status(
                self.db,
                self.settings.worker_heartbeat_timeout,
                vault_id=profile.id,
            )

        if text_lower == "!usage":
            return await handle_usage(self.settings.claude_usage_url)

        if text_lower == "!unpause":
            if not is_orchestrator:
                return None
            return await handle_unpause()

        # !model family (ADR-0051): orchestrator = sticky spawn default,
        # ephemeral = switch this room in place.
        is_model, choice, err = parse_model_command(text)
        if is_model:
            if err:
                return err
            return await handle_model(
                self.db, profile,
                is_orchestrator=is_orchestrator, room_id=room_id, choice=choice,
            )

        # !tts-eng / !tts-ger (ADR-0087 as amended 2026-11-06): the model that reads each
        # language's answers aloud, scoped like !model.
        is_tts_model, language, model, err = parse_tts_model_command(text)
        if is_tts_model:
            if err:
                return err
            return await handle_tts_model(
                self.db, profile, is_orchestrator=is_orchestrator, room_id=room_id,
                language=language, choice=model,
            )

        # !tts (ADR-0087): answers read aloud, scoped like !model.
        is_tts, on, err = parse_tts_command(text)
        if is_tts:
            if err:
                return err
            return await handle_tts(
                self.db, profile,
                is_orchestrator=is_orchestrator, room_id=room_id, choice=on,
            )

        return None

    async def _on_room_message_audio(
        self, room: nio.MatrixRoom, event: nio.RoomMessageAudio
    ) -> None:
        """Handle voice messages — download audio and create a job."""
        if not self._initial_sync_done:
            return
        if not self._from_owner(room, event):
            return

        # Resolve room type
        profile = self._profile_for(room)
        is_orchestrator = profile is not None
        if not is_orchestrator:
            vault_id = self._ephemeral_rooms.get(room.room_id)
            if vault_id is None:
                conv = await self.db.get_conversation_by_room(room.room_id)
                if conv:
                    vault_id = conv.vault_id
                    self._ephemeral_rooms[room.room_id] = vault_id
            if vault_id is None:
                return
            profile = get_profile_by_id(self.vault_profiles, vault_id)
            if profile is None:
                return

        reply_room = (
            profile.matrix_room_id if is_orchestrator else room.room_id
        )
        logger.info(
            "Voice message in %s (%s) from %s",
            "orchestrator" if is_orchestrator else "ephemeral",
            profile.id, event.sender,
        )

        # Download the audio file
        try:
            resp = await self.client.download(event.url)
            if isinstance(resp, nio.DownloadError):
                logger.error("Failed to download audio: %s", resp.message)
                await self.send_message(
                    "Sorry, I couldn't download that voice message.",
                    reply_room,
                )
                return

            filename = f"{uuid_mod.uuid4()}.ogg"
            filepath = os.path.join(self.settings.audio_path, filename)
            os.makedirs(self.settings.audio_path, exist_ok=True)
            with open(filepath, "wb") as f:
                f.write(resp.body)
            logger.info("Saved audio to %s", filepath)
        except Exception:
            logger.exception("Failed to handle voice message")
            await self.send_message(
                "Sorry, I couldn't process that voice message.",
                reply_room,
            )
            return

        if is_orchestrator:
            # Orchestrator: create conversation + create_room job
            conv = await self._new_workspace_conversation(profile)
            msg = await self.db.create_message(
                conversation_id=conv.id, role="user",
                audio_path=filename, matrix_event_id=event.event_id,
                vault_id=profile.id,
            )
            worker_online = await self.db.is_worker_online(
                self.settings.worker_heartbeat_timeout
            )
            ack_text = (
                "\U0001f3a4 Creating workspace..."
                if worker_online
                else "\U0001f3a4 Got it \u2014 I've queued your voice message. "
                "I'll create a workspace when I'm back online."
            )
            ack_event_id = await self.send_message(
                ack_text, profile.matrix_room_id,
            )
            await self.db.create_job(
                conversation_id=conv.id, job_type="create_room",
                payload={
                    "audio_filename": filename,
                    "ack_event_id": ack_event_id,
                    "sender": event.sender,
                },
                message_id=msg.id, vault_id=profile.id,
            )
        else:
            # Ephemeral: existing transcribe flow
            conv = await self.db.get_conversation_by_room(room.room_id)
            if conv is None:
                await self.send_message(
                    "This room has no active conversation.", room.room_id,
                )
                return
            msg = await self.db.create_message(
                conversation_id=conv.id, role="user",
                audio_path=filename, matrix_event_id=event.event_id,
                vault_id=profile.id,
            )
            await self.db.touch_conversation(conv.id)
            worker_online = await self.db.is_worker_online(
                self.settings.worker_heartbeat_timeout
            )
            ack_text = (
                "\U0001f3a4 \u23f3"
                if worker_online
                else "\U0001f3a4 Got it \u2014 I've queued your voice message. "
                "I'll respond when I'm back online."
            )
            ack_event_id = await self.send_message(ack_text, room.room_id)
            await self.db.create_job(
                conversation_id=conv.id, job_type="transcribe",
                payload={
                    "audio_filename": filename,
                    "ack_event_id": ack_event_id,
                },
                message_id=msg.id, vault_id=profile.id,
            )

    async def _on_room_message_file(
        self, room: nio.MatrixRoom, event: nio.RoomMessageMedia
    ) -> None:
        """Handle file attachments — download and create a job."""
        if not self._initial_sync_done:
            return
        if not self._from_owner(room, event):
            return

        # Resolve room type
        profile = self._profile_for(room)
        is_orchestrator = profile is not None
        if not is_orchestrator:
            vault_id = self._ephemeral_rooms.get(room.room_id)
            if vault_id is None:
                conv = await self.db.get_conversation_by_room(room.room_id)
                if conv:
                    vault_id = conv.vault_id
                    self._ephemeral_rooms[room.room_id] = vault_id
            if vault_id is None:
                return
            profile = get_profile_by_id(self.vault_profiles, vault_id)
            if profile is None:
                return

        reply_room = (
            profile.matrix_room_id if is_orchestrator else room.room_id
        )
        original_name = event.body or "attachment"
        logger.info(
            "File in %s (%s) from %s: %s",
            "orchestrator" if is_orchestrator else "ephemeral",
            profile.id, event.sender, original_name,
        )

        # Download the file
        try:
            resp = await self.client.download(event.url)
            if isinstance(resp, nio.DownloadError):
                logger.error("Failed to download file: %s", resp.message)
                await self.send_message(
                    "Sorry, I couldn't download that file.", reply_room,
                )
                return

            safe_name = re.sub(r"[^\w.\-]", "_", original_name)
            staging_filename = f"{uuid_mod.uuid4().hex[:8]}_{safe_name}"
            filepath = os.path.join(
                self.settings.attachments_path, staging_filename,
            )
            os.makedirs(self.settings.attachments_path, exist_ok=True)
            with open(filepath, "wb") as f:
                f.write(resp.body)
            logger.info(
                "Saved attachment to %s (%d bytes)", filepath, len(resp.body),
            )
        except Exception:
            logger.exception("Failed to handle file attachment")
            await self.send_message(
                "Sorry, I couldn't process that file.", reply_room,
            )
            return

        content_type = getattr(resp, "content_type", "application/octet-stream")
        attachment_info = {
            "staging_filename": staging_filename,
            "original_name": original_name,
            "content_type": content_type,
        }

        if is_orchestrator:
            # Orchestrator: create conversation + create_room job with attachment
            conv = await self._new_workspace_conversation(profile)
            msg = await self.db.create_message(
                conversation_id=conv.id, role="user",
                content_text=f"[Attached: {original_name}]",
                matrix_event_id=event.event_id, vault_id=profile.id,
            )
            worker_online = await self.db.is_worker_online(
                self.settings.worker_heartbeat_timeout
            )
            ack_text = (
                "\U0001f4ce Creating workspace..."
                if worker_online
                else "\U0001f4ce Got it \u2014 I've queued your file. "
                "I'll create a workspace when I'm back online."
            )
            ack_event_id = await self.send_message(
                ack_text, profile.matrix_room_id,
            )
            await self.db.create_job(
                conversation_id=conv.id, job_type="create_room",
                payload={
                    "text": f"[Attached: {original_name}]",
                    "ack_event_id": ack_event_id,
                    "sender": event.sender,
                    "attachments": [attachment_info],
                },
                message_id=msg.id, vault_id=profile.id,
            )
        else:
            # Ephemeral: existing ask_claude flow with attachment
            conv = await self.db.get_conversation_by_room(room.room_id)
            if conv is None:
                await self.send_message(
                    "This room has no active conversation.", room.room_id,
                )
                return
            msg = await self.db.create_message(
                conversation_id=conv.id, role="user",
                content_text=f"[Attached: {original_name}]",
                matrix_event_id=event.event_id, vault_id=profile.id,
            )
            await self.db.touch_conversation(conv.id)
            worker_online = await self.db.is_worker_online(
                self.settings.worker_heartbeat_timeout
            )
            ack_text = (
                "\U0001f4ce \u23f3"
                if worker_online
                else "\U0001f4ce Got it \u2014 I've queued your file. "
                "I'll respond when I'm back online."
            )
            ack_event_id = await self.send_message(ack_text, room.room_id)
            await self.db.create_job(
                conversation_id=conv.id, job_type="ask_claude",
                payload={
                    "text": "",
                    "ack_event_id": ack_event_id,
                    "attachments": [attachment_info],
                },
                message_id=msg.id, vault_id=profile.id,
            )

    # Phrases that approve a pending plan for execution. Matched
    # case-insensitively against the full stripped message (with trailing
    # punctuation removed). Keep this tight — false positives would
    # execute a plan the user didn't intend to approve.
    _PLAN_APPROVAL_PHRASES = frozenset({
        "do it", "go ahead", "execute", "approved", "yes", "proceed",
        "looks good", "lgtm", "go for it", "ship it",
    })

    async def _get_last_assistant_message(self, conv):
        """Return the most recent assistant message in a conversation, or None."""
        if conv is None:
            return None
        messages = await self.db.get_conversation_messages(conv.id, limit=5)
        for msg in reversed(messages):
            if msg.role == "assistant":
                return msg
        return None

    async def _new_workspace_conversation(self, profile: VaultProfile):
        """The conversation for a workspace about to be spawned from `profile`'s
        orchestrator room, stamped with that room's sticky defaults — the model
        (ADR-0051), whether answers are read aloud and the models that read each
        language (ADR-0087). Later !model, !tts, !tts-eng or !tts-ger switches in the
        orchestrator never touch rooms already opened."""
        return await self.db.create_conversation(
            vault_id=profile.id,
            model=await self.db.get_spawn_model(profile.id),
            tts=await self.db.get_spawn_tts(profile.id),
            tts_model_en=await self.db.get_spawn_tts_model(profile.id, "en"),
            tts_model_de=await self.db.get_spawn_tts_model(profile.id, "de"),
        )

    async def _handle_orchestrator_message(
        self, text: str, event_id: str, sender: str, profile: VaultProfile
    ) -> None:
        """Every message in orchestrator room creates a new room."""
        mode = None
        if text.lower().startswith("!plan "):
            mode = "plan"
            text = text[6:].strip()

        conv = await self._new_workspace_conversation(profile)
        msg = await self.db.create_message(
            conversation_id=conv.id, role="user",
            content_text=text, matrix_event_id=event_id,
            vault_id=profile.id,
        )

        worker_online = await self.db.is_worker_online(
            self.settings.worker_heartbeat_timeout
        )
        ack_text = (
            "Creating workspace..."
            if worker_online
            else "Got it \u2014 I've queued your message. "
            "I'll create a workspace when I'm back online."
        )
        ack_event_id = await self.send_message(
            ack_text, profile.matrix_room_id,
        )

        payload = {
            "text": text,
            "ack_event_id": ack_event_id,
            "sender": sender,
        }
        if mode:
            payload["mode"] = mode
        job = await self.db.create_job(
            conversation_id=conv.id, job_type="create_room",
            payload=payload, message_id=msg.id, vault_id=profile.id,
        )
        logger.info(
            "Created create_room job %s for vault %s", job.id, profile.id,
        )

    async def _handle_ephemeral_message(
        self, text: str, event_id: str, profile: VaultProfile, room_id: str
    ) -> None:
        """Resume conversation in an ephemeral room."""
        conv = await self.db.get_conversation_by_room(room_id)
        if conv is None:
            await self.send_message(
                "This room has no active conversation. "
                "Use the main room to start a new one.",
                room_id,
            )
            return

        mode = None
        if text.lower().startswith("!plan "):
            mode = "plan"
            text = text[6:].strip()

        # Plan approval detection
        if mode is None:
            last_assistant = await self._get_last_assistant_message(conv)
            if last_assistant and last_assistant.content_text:
                in_planning = last_assistant.content_text.startswith(
                    "\U0001f5fa\ufe0f **Planning:**"
                )
                has_plan = last_assistant.content_text.startswith(
                    "\U0001f4cb **Plan:**"
                )
                if has_plan:
                    normalized = text.lower().strip().rstrip(".!")
                    if normalized in self._PLAN_APPROVAL_PHRASES:
                        mode = "execute"
                    else:
                        mode = "plan"
                elif in_planning:
                    mode = "plan"

        msg = await self.db.create_message(
            conversation_id=conv.id, role="user",
            content_text=text, matrix_event_id=event_id,
            vault_id=profile.id,
        )
        await self.db.touch_conversation(conv.id)

        worker_online = await self.db.is_worker_online(
            self.settings.worker_heartbeat_timeout
        )
        ack_text = "\U0001f5fa\ufe0f \u23f3" if mode == "plan" else "\u23f3"
        if worker_online:
            ack_event_id = await self.send_message(ack_text, room_id)
        else:
            ack_event_id = await self.send_message(
                "Got it \u2014 I've queued your message. "
                "I'll respond when I'm back online.",
                room_id,
            )

        payload = {"text": text, "ack_event_id": ack_event_id}
        if mode:
            payload["mode"] = mode
        job = await self.db.create_job(
            conversation_id=conv.id, job_type="ask_claude",
            payload=payload, message_id=msg.id, vault_id=profile.id,
        )
        logger.info(
            "Created job %s (mode=%s) in ephemeral room for vault %s",
            job.id, mode, profile.id,
        )


def _markdown_to_html(text: str) -> str:
    """Convert markdown to HTML for Matrix formatted_body.

    Uses mistune for spec-compliant rendering. hard_wrap preserves
    single-newline line breaks (matches old behaviour and keeps
    router-constructed multi-line messages readable).
    """
    import mistune

    md = mistune.create_markdown(hard_wrap=True, plugins=['table', 'strikethrough'])
    html = md(text)

    # Strip wrapping <p>...</p> for single-paragraph messages so short
    # bot messages ("⏳", status lines) don't get block spacing.
    stripped = html.strip()
    if stripped.startswith("<p>") and stripped.endswith("</p>") and stripped.count("<p>") == 1:
        stripped = stripped[3:-4]

    return stripped
