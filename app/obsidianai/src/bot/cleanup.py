"""Periodic cleanup of stale ephemeral rooms.

Rooms with no message activity for 30 days are auto-deleted.
A warning is posted in the orchestrator room 7 days before deletion.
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

    for conv in to_delete:
        if not conv.matrix_room_id:
            continue
        profile = get_profile_by_id(profiles, conv.vault_id)
        if not profile:
            continue
        title = conv.room_title or "Untitled"

        # Delete all conversations for this room
        all_convs = await db.get_all_conversations_for_room(conv.matrix_room_id)
        cleanup_sessions_for_conversations(all_convs, profiles)
        for c in all_convs:
            await db.delete_conversation_cascade(c.id)

        bot._ephemeral_rooms.pop(conv.matrix_room_id, None)
        await bot.delete_ephemeral_room(conv.matrix_room_id)
        await bot.send_message(
            f"Workspace **{title}** was automatically closed after "
            f"{stale_days} days of inactivity.",
            profile.matrix_room_id,
        )
        logger.info(
            "Auto-deleted room %s (%s) after %d days",
            conv.matrix_room_id, title, stale_days,
        )
