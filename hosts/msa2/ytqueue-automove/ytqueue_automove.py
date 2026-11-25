#!/usr/bin/env python3
"""ytqueue-automove — a video YTPTube wrote to the media tree's root goes to its one target.

YTPTube writes a job to <download root>/<folder>. A job that brings no folder, under a preset that
has none, lands in the root itself, where no Jellyfin library looks and the age-prune never reaches
(app/ytqueue/README.md, «A download that lands in the root»). This moves each such video, with the
thumbnail and sidecars named after it, into the target folder.

It touches only what YTPTube's own history says it wrote there — a finished download whose
directory is the download root, a video by its extension — so a file Nextcloud or a hand put in the
root is never moved into the folder the prune empties. It never overwrites: a name the target
already holds stays where it is, and the run fails. Each file it moves is chmod-ed to the mode it
has, which marks its ctime, so its 60 days in the target count from the move; POSIX leaves a
rename's ctime to the filesystem.

Its settings come from its unit (hosts/msa2/ytqueue-automove.nix), with no defaults here:
  YTQ_DB              YTPTube's SQLite database, opened read-only
  YTQ_CONTAINER_ROOT  YTP_DOWNLOAD_PATH as the pod sees it
  YTQ_HOST_ROOT       that folder on this host
  YTQ_DEST            the target folder under it

Prints one line per file it moved on stdout, and nothing when there was nothing to move. A history
it cannot read as YTPTube's: a line on stderr, nothing moved, exit 1. A target that is not a folder:
the same. A name the target already holds, a move that fails, or a moved file whose ctime stayed
behind: a line on stderr each, the rest still moved, exit 1. A missing setting: exit 2.
"""
import json
import os
import re
import sqlite3
import stat
import sys
import time

VIDEO = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi"}
# What yt-dlp writes beside a video as <stem>.<suffix>: its thumbnail, its metadata, its subtitles.
SIDECAR = re.compile(r"jpg|jpeg|png|webp|nfo|description|info\.json|(?:[\w-]+\.)?(?:vtt|srt|ass|lrc)")
# How far a moved file's ctime, stamped by nas's clock, may trail this run's start on msa2's.
SLACK = 60


def setting(name):
    value = os.environ.get(name, "")
    if not value:
        print(f"ytqueue-automove: {name} is not set", file=sys.stderr)
        sys.exit(2)
    return value


def root_videos(db, container_root):
    """The filenames of the finished downloads YTPTube wrote to the download root itself."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT type, data FROM history").fetchall()
    finally:
        con.close()
    names = []
    for kind, data in rows:
        if kind not in ("done", "queue"):
            raise ValueError(f"a history row of type {kind!r}")
        if kind != "done":
            continue
        item = json.loads(data)
        status = item.get("status")
        if not isinstance(status, str):
            raise ValueError("a done row without a status")
        if status != "finished":
            continue
        folder, name = item.get("download_dir"), item.get("filename")
        if not (isinstance(folder, str) and folder and isinstance(name, str) and name):
            raise ValueError("a finished download without its download_dir or filename")
        if os.path.normpath(folder) != os.path.normpath(container_root):
            continue
        if "/" in name or name in (".", ".."):
            continue
        if os.path.splitext(name)[1].lower() in VIDEO and name not in names:
            names.append(name)
    return names


def is_file(path):
    """A regular file, never a link to one."""
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except FileNotFoundError:
        return False


def move(src, dst, start, errors):
    """Rename src to dst unless dst exists, then mark its ctime. True when the file moved."""
    if os.path.lexists(dst):
        errors.append(f"{dst} exists already, so {src} stays where it is")
        return False
    try:
        os.rename(src, dst)
    except OSError as e:
        errors.append(f"could not move {src}: {e}")
        return False
    try:
        os.chmod(dst, stat.S_IMODE(os.lstat(dst).st_mode))
        if os.lstat(dst).st_ctime < start - SLACK:
            errors.append(f"{dst} moved, but its ctime stayed behind: the prune counts its 60 days from before the move")
    except OSError as e:
        errors.append(f"{dst} moved, but its ctime could not be marked: {e}")
    return True


def main():
    db = setting("YTQ_DB")
    container_root = setting("YTQ_CONTAINER_ROOT")
    host_root = setting("YTQ_HOST_ROOT")
    dest = setting("YTQ_DEST")
    start = float(os.environ.get("YTQ_NOW") or time.time())  # YTQ_NOW: the tests' clock
    target = os.path.join(host_root, dest)

    try:
        names = root_videos(db, container_root)
    except (sqlite3.Error, ValueError) as e:
        print(f"ytqueue-automove: YTPTube's history unread: {e}", file=sys.stderr)
        return 1
    if not os.path.isdir(target):
        print(f"ytqueue-automove: {target} is not a folder, so nothing moved", file=sys.stderr)
        return 1

    pending = [n for n in names if is_file(os.path.join(host_root, n))]
    entries = sorted(os.listdir(host_root)) if pending else []
    moved, errors = [], []
    for name in pending:
        if not move(os.path.join(host_root, name), os.path.join(target, name), start, errors):
            continue
        moved.append(name)
        stem = os.path.splitext(name)[0] + "."
        for entry in entries:
            if (entry != name and entry.startswith(stem) and SIDECAR.fullmatch(entry[len(stem):])
                    and is_file(os.path.join(host_root, entry))):
                if move(os.path.join(host_root, entry), os.path.join(target, entry), start, errors):
                    moved.append(entry)

    for name in moved:
        print(f"moved {name} -> {dest}/")
    for error in errors:
        print(f"ytqueue-automove: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
