"""A conversation's end, on its way to the agent's box (ADR-0095 §2, §5).

`!end`, `!endall` and the 30-day cleanup run in the bot, inside the api's unit, which may not open
the box's socket — its group is the worker unit's alone (hosts/msa2/obsidianai-box.nix). So the bot
leaves a mark here, a file named for the conversation and holding its profile, and the worker's
claude lane asks the box to delete that conversation's storage between runs
(worker/claude/box.py `drain_ends`). The folder is the container's /data, shared by both units.
A headless job marks its own storage before its run and takes the mark away once the box has
ended it (worker/handlers/recording.py), so a worker that dies mid-job leaves the mark, not the
storage.
"""
from __future__ import annotations

import os
import re

ENDS_DIR = os.environ.get("OBSIDIANAI_BOX_ENDS", "/data/box-ends")
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\Z")      # the box's id shape (doors_files.NAME)


def mark_end(conversation: str, profile: str, ends_dir: str | None = None) -> str:
    """Leave the mark, and return its path. A conversation id of another shape is refused: it names
    a file here and goes to the box as an id."""
    if not _ID.match(conversation) or not _ID.match(profile.replace("_", "-")):
        raise ValueError(f"conversation {conversation!r} or profile {profile!r} is not of the box's id shape")
    folder = ends_dir or ENDS_DIR
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, conversation)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(profile)
    os.replace(tmp, path)
    return path


def pending(ends_dir: str | None = None) -> list[tuple[str, str, str]]:
    """The marks left: (conversation, profile, the mark's path), oldest name first."""
    folder = ends_dir or ENDS_DIR
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        return []
    out = []
    for name in names:
        if not _ID.match(name):
            continue
        path = os.path.join(folder, name)
        try:
            with open(path, encoding="utf-8") as fh:
                out.append((name, fh.read().strip(), path))
        except OSError:
            continue
    return out


def done(path: str) -> None:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
