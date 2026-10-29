"""A room's message that waits behind another conversation's run says so in its room (ADR-0095 §7;
[[obsidianai-one-run-per-repo]]).

Runs happen one at a time per repository: the queue offers a job only while no other job of its
repository runs (db/database.py `get_pending_job`), whichever profile writes it — daily's rooms and
the morning briefing share obsidianbuddy, dnd's and the DM analysis share avernus-dm-vault. A room's
message held that way gets one line in its room naming the run it waits behind: a room's by its
title, a headless lane's by its name (Daniel, 2026-10-28: "yes"). It is told once — the line's event
is kept in the job's payload beside its ⏳ (Database.mark_waiting_told), which a restart of the
backend keeps too — and the line goes with the ⏳ when the answer comes (api/router.py; Daniel,
2026-10-29, having seen it: "I actually think we can remove them however once we get an answer?
similar how the ack emojis are handled."). It names the run open when the message was held, not
the queue ahead ("no i dont think i need the entire queue."). A message waiting behind its own
conversation's run, or for a free box, gets none, as before.

One loop in the backend looks every few seconds (main.py), so every way a room's job is made — a
message, a file, a voice message's transcript, a new room's first message — is covered in one place.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from vault_profiles import get_profile_by_id
from worker.lanes import SPEECH_LANE_TYPES, TRANSCRIBE_LANE_TYPES

logger = logging.getLogger(__name__)

# How often the backend looks for a message the queue holds behind another conversation's run.
WAITING_EVERY_S = 5


def _when(stamp: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp) if stamp else None
    except ValueError:
        return None


async def held_behind(db, profiles) -> list[tuple]:
    """Each room message the queue holds behind another conversation's run of its repository and
    whose room was not told yet, with the run that started first."""
    lanes_of_their_own = set(TRANSCRIBE_LANE_TYPES) | set(SPEECH_LANE_TYPES)
    running = [j for j in await db.get_jobs("processing") if j.type not in lanes_of_their_own]
    waiting = await db.get_jobs("pending", ["ask_claude"])
    repository = {p.id: p.repository for p in profiles}

    def repo(vault_id: str) -> str:
        return repository.get(vault_id, f"vault:{vault_id}")

    held = []
    for job in waiting:
        if "wait_event_id" in json.loads(job.payload or "{}"):
            continue                                        # told already
        ahead = [r for r in running
                 if repo(r.vault_id) == repo(job.vault_id) and r.conversation_id != job.conversation_id]
        if ahead:
            held.append((job, min(ahead, key=lambda r: r.picked_up_at or "")))
    return held


async def waiting_line(db, profiles, run, now: datetime | None = None) -> str:
    """The line a held message's room gets: the run it waits behind, how long that has been going,
    and whether it has answered already — then it is finishing a command it left running."""
    now = now or datetime.now(timezone.utc)
    started = _when(run.picked_up_at)
    minutes = int((now - started).total_seconds() // 60) if started else None
    since = ("" if minutes is None else
             ", started just now" if minutes < 1 else f", started {minutes} min ago")
    if run.type == "ask_claude":
        conv = await db.get_conversation(run.conversation_id)
        title = (conv.room_title if conv else None) or "another room of this vault"
        room = conv.matrix_room_id if conv else None
        who = f"the run in [{title}](https://matrix.to/#/{room})" if room else f"the run in “{title}”"
        answers = [_when(m.timestamp) for m in await db.get_conversation_messages(run.conversation_id)
                   if m.role == "assistant"]
        if started and any(at is not None and at >= started for at in answers):
            return (f"⏳ Waiting behind {who}{since}: it has answered and is finishing a command "
                    "it left running (an hour at most) — one run at a time per repository.")
    else:
        profile = get_profile_by_id(profiles, run.vault_id)
        who = f"the {profile.display_name}" if profile else f"a run of {run.vault_id}"
    return f"⏳ Waiting behind {who}{since} — one run at a time per repository."


async def tell_waiting(db, bot, profiles) -> None:
    """One line into the room of each message newly held behind another conversation's run, its
    event kept in the job's payload: a message is told once, and its answer takes the line away."""
    for job, run in await held_behind(db, profiles):
        conv = await db.get_conversation(job.conversation_id)
        room = conv.matrix_room_id if conv else None
        event = await bot.send_message(await waiting_line(db, profiles, run), room) if room else None
        await db.mark_waiting_told(job.id, event)
        if event:
            logger.info("Job %s waits behind job %s of its repository; its room is told", job.id, run.id)
        else:
            logger.warning("Job %s waits behind job %s, and its room could not be told", job.id, run.id)


async def waiting_loop(db, bot, profiles, every: float = WAITING_EVERY_S) -> None:
    """The backend's look (main.py): from the bot's first sync on, every `every` seconds. A look
    that fails is named in the journal and the next one comes as usual."""
    await bot.first_sync.wait()
    while True:
        try:
            await tell_waiting(db, bot, profiles)
        except Exception:
            logger.exception("Telling held messages' rooms failed; next time")
        await asyncio.sleep(every)
