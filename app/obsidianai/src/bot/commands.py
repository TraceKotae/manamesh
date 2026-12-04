import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from bot.session_cleanup import cleanup_sessions_for_conversations
from db.database import Database
from tts_models import VOICES

logger = logging.getLogger(__name__)


async def handle_new(db: Database, vault_id: str = "daily") -> str:
    """Archive the current conversation in this vault and start a new one.
    Legacy: used by the orchestrator room (no-op there now) and kept for
    backward compat. See handle_new_ephemeral for the ephemeral room version.
    """
    active = await db.get_active_conversation(vault_id=vault_id)
    if active:
        await db.archive_conversation(active.id)
        logger.info("Archived conversation %s in vault %s", active.id, vault_id)

    conv = await db.create_conversation(vault_id=vault_id)
    logger.info("Created new conversation %s in vault %s", conv.id, vault_id)
    return "Started a new conversation. What's on your mind?"


async def handle_new_ephemeral(db: Database, room_id: str) -> str:
    """Reset the session in an ephemeral room. Archives current conversation,
    creates a new one with the same matrix_room_id but no claude_session_id.
    The room's model choice (ADR-0051), its read-aloud setting and the models
    that read it aloud (ADR-0087) survive the reset."""
    conv = await db.get_conversation_by_room(room_id)
    vault_id = conv.vault_id if conv else "daily"
    if conv:
        await db.archive_conversation(conv.id)
        logger.info("Archived conversation %s in room %s", conv.id, room_id)
    new_conv = await db.create_conversation(
        vault_id=vault_id, matrix_room_id=room_id,
        model=conv.model if conv else None,
        tts=conv.tts if conv else False,
        tts_model_en=conv.tts_model_en if conv else None,
        tts_model_de=conv.tts_model_de if conv else None,
    )
    logger.info(
        "Created new conversation %s in room %s", new_conv.id, room_id,
    )
    return "Context cleared. Starting fresh in this room."


# --- Model selection (ADR-0051) ---

_MODEL_LABEL = {"fable": "Fable", "opus": "Opus"}


def parse_model_command(text: str) -> tuple[bool, str | None, str | None]:
    """Parse the !model command family.

    Returns (is_model_command, choice, error): choice is "fable"/"opus",
    None = show the current state; error is a user-facing complaint for an
    unknown argument. Accepted forms: `!model fable`, `!model opus`,
    `!model-fable`, `!model-opus`, bare `!fable` / `!opus`, bare `!model`.
    """
    t = " ".join(text.lower().split())
    if t in ("!fable", "!model-fable", "!model fable"):
        return True, "fable", None
    if t in ("!opus", "!model-opus", "!model opus"):
        return True, "opus", None
    if t == "!model":
        return True, None, None
    if t.startswith("!model ") or t.startswith("!model-"):
        return True, None, (
            "Only `fable` and `opus` here — use `!model fable` or `!model opus`."
        )
    return False, None, None


async def handle_model(
    db: Database,
    profile,
    *,
    is_orchestrator: bool,
    room_id: str | None,
    choice: str | None,
) -> str:
    """!model / !fable / !opus (ADR-0051).

    In an ORCHESTRATOR room this flips the sticky spawn default: every
    workspace spawned AFTER the command opens on that model; existing rooms
    keep the model they were stamped with. In an EPHEMERAL room it switches
    just that room, in place. Bare !model shows the state. The >95%
    fable-week guard still force-runs opus regardless of the choice.
    """
    if is_orchestrator:
        if choice is None:
            current = await db.get_spawn_model(profile.id)
            return (
                f"New {profile.display_name} workspaces open on "
                f"**{_MODEL_LABEL[current]}**. "
                "`!model fable` / `!model opus` switches."
            )
        await db.set_spawn_model(profile.id, choice)
        logger.info("Spawn model for vault %s -> %s", profile.id, choice)
        return (
            f"New {profile.display_name} workspaces will open on "
            f"**{_MODEL_LABEL[choice]}** (existing rooms keep their model)."
        )

    conv = await db.get_conversation_by_room(room_id)
    if conv is None:
        return "This room has no active conversation."
    if choice is None:
        current = conv.model or "fable"
        return f"This workspace runs on **{_MODEL_LABEL[current]}**."
    await db.set_conversation_model(conv.id, choice)
    logger.info("Room %s model -> %s", room_id, choice)
    return f"This workspace now runs on **{_MODEL_LABEL[choice]}**."


# --- Answers read aloud (ADR-0087) ---


def parse_tts_command(text: str) -> tuple[bool, bool | None, str | None]:
    """Parse the !tts command.

    Returns (is_tts_command, choice, error): choice is True (on) / False (off),
    None = show the current state; error is a user-facing complaint for an
    unknown argument. Accepted forms: `!tts on`, `!tts off`, bare `!tts`.
    """
    t = " ".join(text.lower().split())
    if t.partition(" ")[0] in _TTS_MODEL_COMMANDS:
        return False, None, None   # parse_tts_model_command's, whichever is asked first
    if t == "!tts on":
        return True, True, None
    if t == "!tts off":
        return True, False, None
    if t == "!tts":
        return True, None, None
    if t.startswith("!tts ") or t.startswith("!tts-"):
        return True, None, (
            "Only `on` and `off` here — use `!tts on` or `!tts off`. "
            "`!tts-eng` and `!tts-ger` choose the model that reads each language."
        )
    return False, None, None


def _on_off(on: bool) -> str:
    return "**on**" if on else "**off**"


async def handle_tts(
    db: Database,
    profile,
    *,
    is_orchestrator: bool,
    room_id: str | None,
    choice: bool | None,
) -> str:
    """!tts (ADR-0087), scoped exactly like !model.

    In an ORCHESTRATOR room it flips the sticky spawn default: every workspace
    spawned AFTER the command opens with its answers read aloud, or not;
    existing rooms keep theirs. In an EPHEMERAL room it switches just that
    room, in place. Bare !tts shows the state.
    """
    if is_orchestrator:
        if choice is None:
            current = await db.get_spawn_tts(profile.id)
            return (
                f"New {profile.display_name} workspaces read their answers aloud: "
                f"{_on_off(current)}. `!tts on` / `!tts off` switches."
            )
        await db.set_spawn_tts(profile.id, choice)
        logger.info("Spawn tts for vault %s -> %s", profile.id, choice)
        return (
            f"New {profile.display_name} workspaces will read their answers aloud: "
            f"{_on_off(choice)} (existing rooms keep their setting)."
        )

    conv = await db.get_conversation_by_room(room_id)
    if conv is None:
        return "This room has no active conversation."
    if choice is None:
        return f"Answers in this workspace are read aloud: {_on_off(conv.tts)}."
    await db.set_conversation_tts(conv.id, choice)
    logger.info("Room %s tts -> %s", room_id, choice)
    if choice:
        return (
            "Answers in this workspace will be read aloud: each one follows its text "
            "as a voice message."
        )
    return "Answers in this workspace are text only now."


# --- The model that reads answers aloud, per language (ADR-0087 as amended 2026-11-06) ---

# One command for each language speech.detect_language tells apart (Daniel, 2026-11-06: "!tts-eng
# and !tts-ger can set the model"); the models they take are tts_models.VOICES's keys.
_TTS_MODEL_COMMANDS = {"!tts-eng": "en", "!tts-ger": "de"}
_LANGUAGE_LABEL = {"en": "English", "de": "German"}


def parse_tts_model_command(text: str) -> tuple[bool, str | None, str | None, str | None]:
    """Parse `!tts-eng <model>` / `!tts-ger <model>`.

    Returns (is_command, language, choice, error): language is "en" or "de"; choice is a
    tts_models.VOICES key, None = show the current one; error is a user-facing complaint for a
    model obsidianai does not know. Bare `!tts-eng` / `!tts-ger` shows the state.
    """
    word, _, arg = " ".join(text.lower().split()).partition(" ")
    language = _TTS_MODEL_COMMANDS.get(word)
    if language is None:
        return False, None, None, None
    if not arg:
        return True, language, None, None
    if arg in VOICES:
        return True, language, arg, None
    names = [f"`{model}`" for model in VOICES]
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    return True, language, None, (
        f"Only {listed} here — use " + " or ".join(f"`{word} {model}`" for model in VOICES) + "."
    )


async def handle_tts_model(
    db: Database,
    profile,
    *,
    is_orchestrator: bool,
    room_id: str | None,
    language: str,
    choice: str | None,
) -> str:
    """!tts-eng / !tts-ger (ADR-0087 as amended 2026-11-06), scoped exactly like !model and !tts.

    In an ORCHESTRATOR room it sets the model new workspaces read that language with; existing
    rooms keep theirs. In an EPHEMERAL room it switches just that room, in place. Bare shows the
    state. Whether answers are read aloud at all stays !tts's alone (Daniel: "!tts on / !tts off
    (untouched)"), so a room that is not read aloud is told so when its model changes.
    """
    label = _LANGUAGE_LABEL[language]
    if is_orchestrator:
        if choice is None:
            current = await db.get_spawn_tts_model(profile.id, language)
            return f"New {profile.display_name} workspaces read {label} answers with **{current}**."
        await db.set_spawn_tts_model(profile.id, language, choice)
        logger.info("Spawn tts model (%s) for vault %s -> %s", language, profile.id, choice)
        return (
            f"New {profile.display_name} workspaces will read {label} answers with "
            f"**{choice}** (existing rooms keep theirs)."
        )

    conv = await db.get_conversation_by_room(room_id)
    if conv is None:
        return "This room has no active conversation."
    if choice is None:
        return f"This workspace reads {label} answers with **{conv.tts_models()[language]}**."
    await db.set_conversation_tts_model(conv.id, language, choice)
    logger.info("Room %s tts model (%s) -> %s", room_id, language, choice)
    reply = f"This workspace now reads {label} answers with **{choice}**."
    if not conv.tts:
        reply += " Its answers are read aloud once `!tts on` is set."
    return reply


async def handle_end(db: Database, bot, room_id: str, sender: str) -> None:
    """Close an ephemeral room: msa2 closes its Matrix room, then its conversations and their
    storage go (`_close_workspace`).

    The caller sends nothing further: the room is closed, or `_close_workspace` has said in it why
    it stays.
    """
    await _close_workspace(db, bot, room_id, sender, "Closing workspace. Goodbye.")


async def handle_end_all(db: Database, bot, profile, arg: str, sender: str) -> str:
    """`!endall` in a main room: every open workspace of its vault closed the way `!end` closes
    one — a cutover's way of ending the rooms a change of how the agent runs cannot carry on
    (ADR-0095 §10; Daniel, 2026-10-24: research_de's, at its move into the agent's box). It acts
    only when it is given the number of workspaces it would close: `!endall` alone says the number."""
    convs = await db.get_active_rooms_for_vault(profile.id)
    rooms = list(dict.fromkeys(c.matrix_room_id for c in convs if c.matrix_room_id))
    if not rooms:
        return f"{profile.display_name} has no open workspace."
    if arg.strip() != str(len(rooms)):
        return (f"This closes **{len(rooms)}** workspace{'s' if len(rooms) != 1 else ''} of "
                f"{profile.display_name} — their chats go; their notes stay in the vault. "
                f"To do it, send `!endall {len(rooms)}`.")
    closed = 0
    for room_id in rooms:
        try:
            if await _close_workspace(db, bot, room_id, sender,
                                      "Closing workspace: all of this vault's workspaces were ended from its main room."):
                closed += 1
        except Exception:
            logger.exception("!endall: closing workspace %s failed", room_id)
    logger.info("!endall in %s: %d of %d workspaces closed", profile.id, closed, len(rooms))
    return (f"Closed **{closed}** of {len(rooms)} workspaces of {profile.display_name}."
            + ("" if closed == len(rooms) else
               " The rest stay open: their rooms could not be closed — each says why in its room."))


async def _close_workspace(db: Database, bot, room_id: str, member: str, farewell: str) -> bool:
    """A workspace ends when its room is closed: msa2 closes the room inside Synapse's pod, which makes
    every member leave at once and wipes the room a day later (bot/room_delete.py), and only then its
    conversations and their storage in the agent's box go. A room that stands keeps its workspace open —
    the conversation goes on, `!end` can be sent again — and the room says why. Until 2026-12-02 the
    conversations went first and the delete met nginx's 404 every time: each ended workspace left its room
    on the server, and one the 30-day cleanup closed still had its member in it
    ([[obsidianai-room-delete-refused]]); until 2026-12-04 the wipe came in the same call, before Daniel's
    devices could hear him leave ([[obsidianai-ended-room-in-client]]). True when it ended."""
    convs = await db.get_all_conversations_for_room(room_id)
    await bot.send_message(farewell, room_id)
    deleted = await bot.delete_ephemeral_room(room_id)
    if not deleted.done:
        await bot.send_message(
            f"This workspace's room could not be closed, so the workspace stays open: {deleted.why}. "
            "Send `!end` again later.", room_id)
        return False
    cleanup_sessions_for_conversations(convs, bot.vault_profiles)
    for conv in convs:
        await db.delete_conversation_cascade(conv.id)
    logger.info("Deleted %d conversations for room %s", len(convs), room_id)
    bot._ephemeral_rooms.pop(room_id, None)
    return True


async def handle_status(
    db: Database, heartbeat_timeout: int = 60, vault_id: str = "daily"
) -> str:
    """Report worker status and list active ephemeral rooms for this vault."""
    worker_online = await db.is_worker_online(heartbeat_timeout)
    pending = await db.count_pending_jobs(vault_id=vault_id)
    rooms = await db.get_active_rooms_for_vault(vault_id)

    status = "online" if worker_online else "offline"
    parts = [f"Worker: **{status}**"]
    if pending > 0:
        parts.append(f"Pending jobs: **{pending}**")

    if rooms:
        parts.append(f"\n**Active workspaces ({len(rooms)}):**")
        now = datetime.now(timezone.utc)
        for conv in rooms:
            title = conv.room_title or "Untitled"
            try:
                updated = datetime.fromisoformat(conv.updated_at)
                delta = now - updated
                if delta.days > 0:
                    ago = f"{delta.days}d ago"
                elif delta.seconds > 3600:
                    ago = f"{delta.seconds // 3600}h ago"
                else:
                    ago = f"{delta.seconds // 60}m ago"
            except (ValueError, TypeError):
                ago = "unknown"
            parts.append(f"- {title} (last active {ago})")
    else:
        parts.append("No active workspaces")

    return "\n".join(parts)


def _format_reset_delta(resets_at: str) -> str:
    """Convert an ISO reset timestamp to a human-readable 'resets in Xh Ym'."""
    try:
        reset_dt = datetime.fromisoformat(resets_at)
        delta = reset_dt - datetime.now(timezone.utc)
        total_seconds = max(0, int(delta.total_seconds()))
        hours, remainder = divmod(total_seconds, 3600)
        minutes = remainder // 60
        if hours > 0:
            return f"resets in {hours}h {minutes}m"
        return f"resets in {minutes}m"
    except (ValueError, TypeError):
        return ""


async def handle_usage(claude_usage_url: str) -> str:
    """Fetch Claude subscription usage from the estate claude-usage mesh service."""
    if not claude_usage_url:
        return "Usage unavailable: CLAUDE_USAGE_URL is not configured."
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(f"{claude_usage_url.rstrip('/')}/usage")
        if resp.status_code != 200:
            return f"Could not fetch usage: claude-usage HTTP {resp.status_code}"
        data = resp.json()
    except httpx.TimeoutException:
        return "Could not reach the claude-usage service (timeout)."
    except Exception as exc:
        logger.exception("claude-usage request failed")
        return f"Could not fetch usage: {exc}"

    if not data.get("ok"):
        error = data.get("error")
        # Only a dead login asks for a re-seed; the meter's other statuses are a read it could
        # not make yet, which it retries by itself (app/claude-usage/README.md, «How you'll know»).
        if error in ("reauth_required", "no_credential"):
            return (
                "Usage unavailable — the claude-usage login needs re-auth "
                f"({error}); see app/claude-usage/README.md."
            )
        return (
            f"Usage unavailable — claude-usage could not read it just now ({error}); "
            "its login is not known to be bad, and it retries by itself."
        )

    parts = ["**Claude Code usage**\n"]
    if data.get("stale"):
        parts.append("_(cached — claude-usage couldn't refresh just now)_\n")

    # Standard rate-limit windows. Fable is the scoped week the fable-first
    # model picker gates on (>60% -> floating jobs fall back to opus, ADR-0050).
    windows = [
        ("five_hour", "5-hour"),
        ("seven_day", "7-day"),
        ("seven_day_fable", "7-day Fable"),
        ("seven_day_sonnet", "7-day Sonnet"),
        ("seven_day_opus", "7-day Opus"),
    ]
    for key, label in windows:
        window = data.get(key)
        if window is None:
            continue
        util = window.get("utilization")
        if util is None:
            continue
        reset_str = ""
        if window.get("resets_at"):
            reset_str = _format_reset_delta(window["resets_at"])
            if reset_str:
                reset_str = f" ({reset_str})"
        parts.append(f"{label}: **{util:.0f}%**{reset_str}")

    # Extra usage (overage credits)
    extra = data.get("extra_usage")
    if extra and extra.get("is_enabled"):
        used = extra.get("used_credits", 0)
        limit = extra.get("monthly_limit")
        currency = (extra.get("currency") or "USD").upper()
        util = extra.get("utilization", 0)
        if limit:
            parts.append(
                f"\nExtra usage: **{used:,.0f} / {limit:,.0f} {currency}** "
                f"({util:.1f}%)"
            )
        else:
            parts.append(f"\nExtra usage: **unlimited** ({used:,.0f} {currency} used)")

    return "\n".join(parts)


UNPAUSE_FILE = Path("/data/usage-unpause")
UNPAUSE_DURATION_HOURS = 6


async def handle_unpause() -> str:
    """Set a 6-hour override that bypasses usage gating."""
    expires = datetime.now(timezone.utc) + timedelta(hours=UNPAUSE_DURATION_HOURS)
    try:
        UNPAUSE_FILE.write_text(expires.isoformat())
    except OSError as exc:
        return f"Failed to write override file: {exc}"
    return (
        f"Usage override active until **{expires.strftime('%H:%M UTC')}** (6h). "
        "Queued jobs will resume immediately using extra credits."
    )
