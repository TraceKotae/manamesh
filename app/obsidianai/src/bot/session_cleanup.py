"""Delete Claude Code session transcript files from disk.

When a conversation is deleted (via !end or auto-cleanup), the DB rows
are cascade-deleted but the session .jsonl transcripts and subagent
directories under ~/.claude/projects/<path-hash>/ remain on disk.

This module deletes those files, keyed by the conversation's
claude_session_id and the vault profile's worker_vault_path.
There is no memory/ subdirectory to keep: auto-memory is off for every run
(claude/runner.py), and the container removes any it finds at start.
"""
import logging
import shutil
from pathlib import Path

import box_ends
from db.models import Conversation
from vault_profiles import VaultProfile, get_profile_by_id

logger = logging.getLogger(__name__)

CLAUDE_PROJECTS_DIR = Path.home() / ".claude" / "projects"


def _vault_path_to_project_dir(vault_path: str) -> str:
    """Convert a vault CWD to Claude Code's project directory name.

    Claude Code replaces every ``/`` with ``-``:
    ``/data/worker-vault`` → ``-data-worker-vault``
    """
    return vault_path.replace("/", "-")


def delete_session_files(session_id: str | None, vault_path: str) -> None:
    """Delete the .jsonl transcript and subagent directory for one session."""
    if not session_id:
        return

    project_dir = CLAUDE_PROJECTS_DIR / _vault_path_to_project_dir(vault_path)
    jsonl = project_dir / f"{session_id}.jsonl"
    subagent_dir = project_dir / session_id

    for target in (jsonl, subagent_dir):
        try:
            if target.is_file():
                target.unlink()
                logger.info("Deleted session file %s", target)
            elif target.is_dir():
                shutil.rmtree(target)
                logger.info("Deleted session dir %s", target)
        except OSError:
            logger.warning("Failed to delete %s", target, exc_info=True)


def cleanup_sessions_for_conversations(
    conversations: list[Conversation],
    profiles: list[VaultProfile],
) -> None:
    """Delete session files for a batch of conversations about to be removed. A conversation of
    a profile that runs in the agent's box keeps everything in its own storage on msa2, the
    transcript with it: the bot leaves a mark for the worker, which asks the box to delete that
    storage whole (box_ends.py; ADR-0095 §2)."""
    cleaned = 0
    for conv in conversations:
        profile = get_profile_by_id(profiles, conv.vault_id)
        if not profile:
            logger.warning(
                "Cannot clean session files: unknown vault_id %s", conv.vault_id,
            )
            continue
        if profile.box_paths:
            try:
                box_ends.mark_end(conv.id, profile.id)
                cleaned += 1
            except (OSError, ValueError):
                logger.exception("Could not mark conversation %s's box storage for deletion", conv.id)
            continue
        if not conv.claude_session_id:
            continue
        delete_session_files(conv.claude_session_id, str(profile.worker_vault_path))
        cleaned += 1

    if cleaned:
        logger.info(
            "Cleaned up session files for %d of %d conversations",
            cleaned, len(conversations),
        )
