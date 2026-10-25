"""The vault copy a box works on, and what of the copy it hands back the worker takes (ADR-0095 §2, §6).

A run in a box never sees the worker's clone: the worker hands it a copy of the repository as the
clone's `main` holds it — no `.git`, a Research run's other cases left out (the clone's sparse
checkout), the drawn tree page, the run's attachments — and gets the copy back, as the box left
it, as data (the launcher's tar, packed by the box's uid with nothing followed). Then this file
decides, and nothing else does:

  * only the paths the profile declares (`box_paths`: the chat rooms' `vault` and the repository's
    root `CLAUDE.md`) — a file the run made or changed anywhere else is named in the reply, not taken;
  * only regular files — a link, a hard link, a fifo or a device is named, never followed or made;
  * never a nested repository's `.git`, the CLI's `.claude/`, an `.mcp.json`, or anything under
    `.obsidian/` — a plugin's code there is what Obsidian on Daniel's machine runs (Daniel,
    2026-10-24: *"as recommeded"*); nor the tree page, which silverbullet-sync draws and commits;
  * a file the copy held and the run deleted is deleted; a file the copy never held is not, and a
    file the run was not shown — another case's, left out of its copy — is never written over.

What is taken lands as a commit on the main the run was shown, made in git's object store with the
worker's own git dir and put onto main by git's three-way merge (git_ops.land_run) — runs of one vault
happen side by side — and a file goes nowhere but a regular file, through folders that are folders.

A chat room's read-only mounts go in beside the copy and never come back (`export_mounts`): the
launcher shares them read-only and mounts each on an empty folder of the tree, which is all of a
mount the tree it hands back holds ([[obsidianai-box-readonly-mounts]]).
"""
from __future__ import annotations

import hashlib
import io
import os
import stat
import subprocess
import tarfile
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

REFUSED_PARTS = {".git": ".git", ".claude": ".claude/", ".obsidian": ".obsidian/"}
REFUSED_NAMES = {".mcp.json"}
# What of a read-only mount's mirror a box is never shown: its git, and the CLI's own folder and file,
# which the way back refuses as well.
MOUNT_LEFT_OUT_PARTS = {".git", ".claude"}
# The CLI's own bookkeeping in its cwd: a `.claude/` folder it makes by itself in every turn
# (measured on msa2, 2026-10-24) — refused like any `.claude/`, and not worth a line in a reply.
QUIET_PARTS = {".claude"}


@dataclass
class Sent:
    """What went into the box: each path's digest as sent, which were the clone's own files, and
    which of the clone's files it was not shown."""
    digests: dict[str, str] = field(default_factory=dict)
    tracked: set[str] = field(default_factory=set)
    hidden: set[str] = field(default_factory=set)      # tracked, left out by the sparse checkout
    skipped: list[str] = field(default_factory=list)   # the clone's files that were not regular


@dataclass
class Taken:
    writes: dict[str, tuple[bytes, bool]] = field(default_factory=dict)   # path → (bytes, executable)
    deletes: list[str] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)          # (path, why) — for the reply


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _add(tar: tarfile.TarFile, path: str, data: bytes, executable: bool) -> None:
    info = tarfile.TarInfo(path)
    info.size, info.mode = len(data), 0o755 if executable else 0o644
    tar.addfile(info, io.BytesIO(data))


def tracked_by_sight(clone: Path, rules: list[str] | None = None) -> tuple[list[str], set[str]]:
    """The clone's tracked files a run may see, and those it may not: with `rules` — a Research
    run's case isolation (vault/cases.py isolation_patterns) — what git's own matcher keeps of them
    (`sparse-checkout check-rules`), whatever git happened to leave on the disk; without, all of
    them. A file git left on the disk against the rules is not sent
    ([[obsidianai-isolation-left-files]]), and neither is any file git does not track."""
    tracked = subprocess.run(["git", "-C", str(clone), "ls-files", "-z"], capture_output=True,
                             check=True).stdout
    names = [n for n in tracked.split(b"\0") if n]
    if rules is None:
        shown = names
    else:
        with tempfile.NamedTemporaryFile("w", suffix=".rules", encoding="utf-8") as fh:
            fh.write("".join(r + "\n" for r in rules))
            fh.flush()
            kept = subprocess.run(["git", "-C", str(clone), "sparse-checkout", "check-rules", "-z",
                                   "--no-cone", "--rules-file", fh.name],
                                  input=b"\0".join(names) + b"\0", capture_output=True, check=True).stdout
        shown = [n for n in kept.split(b"\0") if n]
    decode = lambda n: n.decode("utf-8", "surrogateescape")  # noqa: E731
    shown_set = set(map(decode, shown))
    return sorted(shown_set), set(map(decode, names)) - shown_set


def export_tree(clone: Path, *, rules: list[str] | None = None,
                extra: dict[str, bytes] | None = None) -> tuple[bytes, Sent]:
    """The copy a box works on, as a tar: every tracked file of the clone the run may see
    (tracked_by_sight), read from the clone's disk — the drawn tree page as drawn — then `extra`,
    the run's attachments, by repository path. Only regular files go in: a tracked link, or a file
    the disk does not hold, is left out and named."""
    sent = Sent()
    extra = dict(extra or {})
    shown, sent.hidden = tracked_by_sight(clone, rules)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for rel in shown:
            if rel in extra:
                continue
            full = clone / rel
            try:
                st = os.lstat(full)
            except FileNotFoundError:
                sent.skipped.append(rel)
                continue
            if not stat.S_ISREG(st.st_mode):
                sent.skipped.append(rel)
                continue
            data = full.read_bytes()
            _add(tar, rel, data, bool(st.st_mode & 0o100))
            sent.digests[rel] = _digest(data)
            sent.tracked.add(rel)
        for rel, data in sorted(extra.items()):
            _add(tar, rel, data, False)
            sent.digests[rel] = _digest(data)
    return buf.getvalue(), sent


def export_mounts(mounts: list[tuple[str, Path, list[str] | None]]) -> tuple[bytes, list[tuple[str, str]]]:
    """The copy of a chat room's read-only mounts its box is handed (ADR-0095 §2), as a tar: for each
    mount — its path in the tree, its mirror's clone, the rules the mirror's sparse checkout keeps
    (None: all) — the mirror's tracked files as git's own matcher keeps them (tracked_by_sight), read
    from its disk, under that path. Never its `.git`, never a file the rules leave out — a secrets file
    left on the disk among them — never `.claude/` or `.mcp.json`, never a file that is not regular.
    Returns the tar and, for each mirror that could not be read, (its path in the tree, why): the box
    then sees that mount's folder empty."""
    missing: list[tuple[str, str]] = []
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for under, mirror, rules in mounts:
            try:
                shown, _hidden = tracked_by_sight(mirror, rules)
            except subprocess.CalledProcessError:
                missing.append((under, "git could not read it"))
                continue
            except OSError as exc:
                missing.append((under, exc.strerror or type(exc).__name__))
                continue
            for rel in shown:
                parts = rel.split("/")
                if any(p in MOUNT_LEFT_OUT_PARTS for p in parts) or parts[-1] in REFUSED_NAMES:
                    continue
                full = mirror / rel
                try:
                    st = os.lstat(full)
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(st.st_mode):
                    _add(tar, f"{under}/{rel}", full.read_bytes(), bool(st.st_mode & 0o100))
    return buf.getvalue(), missing


def mounts_note(missing: list[tuple[str, str]], content_subdir: str = "") -> str | None:
    """The reply's line for a read-only mount whose mirror could not be read; None when none."""
    if not missing:
        return None
    shown = []
    for under, why in missing:
        rel = under[len(content_subdir) + 1:] if content_subdir and under.startswith(content_subdir + "/") else under
        shown.append(f"`{rel}/` ({why})")
    return ("⚠️ Empty in this run, its mirror could not be read: " + "; ".join(shown) + ".")


def _parts(name: str) -> list[str] | None:
    if not name or "\x00" in name or name.startswith("/"):
        return None
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return None
    return parts


def _declared(path: str, declared: list[str]) -> bool:
    return any(path == d or path.startswith(d + "/") for d in declared)


def _why_refused(parts: list[str], keep_out: set[str]) -> tuple[str, bool] | None:
    """Why a path is never taken, and whether the reply should name it; None when it may be."""
    path = "/".join(parts)
    for p in parts:
        if p in REFUSED_PARTS:
            return "under " + REFUSED_PARTS[p], p not in QUIET_PARTS
    if parts[-1] in REFUSED_NAMES:
        return parts[-1], True
    if path in keep_out:
        return "the tree page silverbullet-sync draws", True
    return None


def take(tree: bytes, sent: Sent, declared: list[str], keep_out: set[str] = frozenset()) -> Taken:
    """What of the tree the box handed back is the worker's to commit (this file's header)."""
    taken = Taken()
    declared = [d.strip("/") for d in declared if d.strip("/")]
    seen: dict[str, bool] = {}            # path → whether it came back as a regular file
    with tarfile.open(fileobj=io.BytesIO(tree), mode="r:") as tar:
        for m in tar:
            parts = _parts(m.name)
            if parts is None:
                taken.refused.append((m.name[:200], "a name outside the tree"))
                continue
            path = "/".join(parts)
            if m.isdir():
                continue
            refused = _why_refused(parts, keep_out)
            if not m.isreg():
                seen[path] = False
                kind = ("a link" if m.issym() else "a hard link" if m.islnk() else
                        "a fifo" if m.isfifo() else "not a regular file")
                if refused is None or refused[1]:
                    taken.refused.append((path, kind))
                continue
            data = tar.extractfile(m).read()
            seen[path] = True
            changed = sent.digests.get(path) != _digest(data)
            if refused is not None:
                if changed and refused[1]:
                    taken.refused.append((path, refused[0]))
                continue
            if not _declared(path, declared):
                if changed:
                    taken.refused.append((path, "outside " + " and ".join(declared)))
                continue
            if path in sent.hidden:
                taken.refused.append((path, "a file of the vault this run was not shown"))
                continue
            if changed or path not in sent.tracked:
                taken.writes[path] = (data, bool(m.mode & 0o100))
    for path in sorted(sent.tracked):
        parts = path.split("/")
        if path not in seen and _declared(path, declared) and _why_refused(parts, keep_out) is None:
            taken.deletes.append(path)
    return taken


def not_taken_note(taken: Taken, limit: int = 12) -> str | None:
    """The reply's line for what the run left that was not taken; None when it left nothing."""
    if not taken.refused:
        return None
    shown = [f"`{p}` ({why})" for p, why in taken.refused[:limit]]
    more = len(taken.refused) - len(shown)
    return ("⚠️ Not taken from this run: " + "; ".join(shown)
            + (f"; and {more} more" if more > 0 else "") + ".")
