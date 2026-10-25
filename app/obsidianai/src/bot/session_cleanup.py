"""Delete an ended conversation's storage in the agent's box.

When a conversation is deleted (via !end, !endall or the 30-day cleanup), the DB rows are
cascade-deleted. Everything its runs kept outside the vault — the CLI's home with its session
transcript, and its /tmp — lives in that conversation's own storage on msa2 (ADR-0095 §2): the
bot leaves a mark for the worker, which asks the box to delete that storage whole (box_ends.py,
claude/box.py `drain_ends`) — the api unit may not open the box's socket. Every profile runs in
the box since the cutover (2026-10-25); the container keeps no transcript of an agent run.
"""
import logging

import box_ends
from db.models import Conversation
from vault_profiles import VaultProfile, get_profile_by_id

logger = logging.getLogger(__name__)


def cleanup_sessions_for_conversations(
    conversations: list[Conversation],
    profiles: list[VaultProfile],
) -> None:
    """Mark the box storage of a batch of conversations about to be removed for deletion."""
    cleaned = 0
    for conv in conversations:
        profile = get_profile_by_id(profiles, conv.vault_id)
        if not profile:
            logger.warning(
                "Cannot clean session files: unknown vault_id %s", conv.vault_id,
            )
            continue
        try:
            box_ends.mark_end(conv.id, profile.id)
            cleaned += 1
        except (OSError, ValueError):
            logger.exception("Could not mark conversation %s's box storage for deletion", conv.id)

    if cleaned:
        logger.info(
            "Cleaned up session files for %d of %d conversations",
            cleaned, len(conversations),
        )
