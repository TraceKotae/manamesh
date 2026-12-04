"""Periodic cleanup of stale ephemeral rooms.

Rooms with no message activity for 30 days are closed, and msa2 wipes them a day later.
A warning is posted in the orchestrator room 7 days before deletion.

A workspace closes when its room is closed, as `!end`'s does (bot/commands.py `_close_workspace`): msa2
closes the room inside Synapse's pod, which makes every member leave at once, and wipes it a day later
(bot/room_delete.py); only then do its conversations and their storage go. A room that stands keeps its
conversations, so the next day's run asks again, and the main room is told why. Until 2026-12-02 the
conversations went first and the delete never reached Synapse, and the journal said "Auto-deleted" all
the same; until 2026-12-04 the room was wiped in the same call, and the line said "Auto-deleted".
"""
import logging

from bot.session_cleanup import cleanup_sessions_for_conversations
from db.database import Database
from vault_profiles import VaultProfile, get_profile_by_id

logger = logging.getLogger(__name__)


async def run_cleanup(
    db: Database,
    bot,
    profiles: list[VaultProfile],
    stale_days: int = 30,
    warn_days: int = 23,
) -> None:
    """Check for stale rooms and handle warnings/deletions."""
    to_warn, to_delete = await db.get_stale_rooms(stale_days, warn_days)

    delete_ids = {c.id for c in to_delete}

    for conv in to_warn:
        if conv.id in delete_ids:
            continue  # will be deleted, skip warning
        profile = get_profile_by_id(profiles, conv.vault_id)
        if not profile:
            continue
        title = conv.room_title or "Untitled"
        await bot.send_message(
            f"Workspace **{title}** will be automatically closed in "
            f"{stale_days - warn_days} days due to inactivity. "
            f"Send a message in the room to keep it alive.",
            profile.matrix_room_id,
        )
        await db.mark_cleanup_warned(conv.id)
        logger.info(
            "Sent cleanup warning for room %s (%s)",
            conv.matrix_room_id, title,
        )

    asked: set[str] = set()
    for conv in to_delete:
        if not conv.matrix_room_id or conv.matrix_room_id in asked:
            continue                     # a room of several stale conversations is closed once
        profile = get_profile_by_id(profiles, conv.vault_id)
        if not profile:
            continue
        asked.add(conv.matrix_room_id)
        title = conv.room_title or "Untitled"

        deleted = await bot.delete_ephemeral_room(conv.matrix_room_id)
        if not deleted.done:
            await bot.send_message(
                f"Workspace **{title}** could not be closed: msa2 could not close its room "
                f"({deleted.why}). The cleanup tries again tomorrow.",
                profile.matrix_room_id,
            )
            logger.error(
                "Room %s (%s) not closed after %d days, its workspace kept: %s",
                conv.matrix_room_id, title, stale_days, deleted.why,
            )
            continue

        # The room is closed: all conversations for it go, and their storage
        all_convs = await db.get_all_conversations_for_room(conv.matrix_room_id)
        cleanup_sessions_for_conversations(all_convs, profiles)
        for c in all_convs:
            await db.delete_conversation_cascade(c.id)

        bot._ephemeral_rooms.pop(conv.matrix_room_id, None)
        await bot.send_message(
            f"Workspace **{title}** was automatically closed after "
            f"{stale_days} days of inactivity.",
            profile.matrix_room_id,
        )
        logger.info(
            "Auto-closed room %s (%s) after %d days",
            conv.matrix_room_id, title, stale_days,
        )
