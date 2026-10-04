"""A vault's cases as the worker handles them: kept apart on the agent's disk, and its tree
drawn for the run.

Two things only obsidianai does, both for a profile that asks for them (research_de only —
Daniel, 2026-09-25):

  * `construction_tree` — before a run the worker draws the tree page into its clone, so the
    agent, whose CLAUDE.md imports the page, reads one that matches the notes it was handed.
    The drawing is vault/tree.py, the same file silverbullet-sync draws with; that worker
    commits the page after every change to `main`, and this one never does (ADR-0092
    decision 12; handlers/ask_claude.py `_put_tree_back`).
  * `isolate_cases` — the clone is a sparse checkout that holds every case's main note and
    the focused case whole, and leaves every other case's files in git only.

This module is what reads the clone for both: the vault as a folder, or — under isolation —
through the clone's git, so the page still draws the cases the disk does not hold.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import yaml

from vault.tree import FRONTMATTER, render


class TreeNotDrawn(Exception):
    """There is no vault to draw from. str() is the reason."""


def _git(repo: Path, *args: str, text: bool = True):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          text=text, check=True).stdout


# --- reading the vault -----------------------------------------------------------------

def _on_disk(root: Path):
    """The vault as a folder: its files, and a note read from the disk."""
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in filenames:
            files.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/"))

    def read(rel: str) -> str | None:
        try:
            return (root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None
    return files, read


def _in_clone(root: Path, git_repo: Path):
    """The vault as `git_repo` holds it: a clone whose other cases are left off disk
    (isolation_patterns below) still draws every case — a file git keeps out of the worktree
    (skip-worktree) is read from the index, a file on disk from the disk, and a tracked file
    the run deleted from the disk is gone."""
    sub = os.path.relpath(root, git_repo).replace(os.sep, "/")
    prefix = "" if sub == "." else sub + "/"
    hidden: dict[str, str] = {}                       # vault-rel → repo-rel, read from the index
    files: list[str] = []
    out = _git(git_repo, "ls-files", "-z", "-t", "--cached", "--others",
               "--exclude-standard", "--", sub)
    for entry in filter(None, out.split("\0")):
        tag, repo_rel = entry[:1], entry[2:]
        rel = repo_rel[len(prefix):]
        if tag == "S":
            hidden[rel] = repo_rel
        elif not (root / rel).is_file():
            continue                                  # deleted on disk by this run
        files.append(rel)

    def read(rel: str) -> str | None:
        try:
            if rel in hidden:
                return _git(git_repo, "show", f":{hidden[rel]}", text=False).decode("utf-8")
            return (root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError, subprocess.CalledProcessError):
            return None
    return files, read


def redraw(path: Path, vault_root: Path, git_repo: Path | None = None) -> bool:
    """Write the tree page. Returns whether it changed; raises TreeNotDrawn when there
    is no vault to draw from. `git_repo` set, the vault is read through that clone's git."""
    if not vault_root.is_dir():
        raise TreeNotDrawn(f"the vault {vault_root} is missing")
    rel = os.path.relpath(path, vault_root).replace(os.sep, "/")
    files, read = _in_clone(vault_root, git_repo) if git_repo else _on_disk(vault_root)
    new = render(files, read, skip=rel)
    try:
        if path.read_text(encoding="utf-8") == new:
            return False
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8")
    return True


# --- case isolation -----------------------------------------------------------------

_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def focused_case(root: Path) -> str | None:
    """The one case whose main note says `focus: true` — read from the disk, where every
    case's main note stays under isolation. None when no case, or more than one, says so
    (the tree draws the second as a ⚠)."""
    found = []
    cases = root / "cases"
    for main in sorted(cases.glob("*/case-*.md")) if cases.is_dir() else []:
        if main.name != f"case-{main.parent.name}.md":
            continue
        m = FRONTMATTER.match(main.read_text(encoding="utf-8", errors="replace"))
        try:
            meta = yaml.safe_load(m[1]) if m else None
        except (yaml.YAMLError, RecursionError):   # the tree draws either as a ⚠
            continue
        if isinstance(meta, dict) and meta.get("focus") is True:
            found.append(main.parent.name)
    return found[0] if len(found) == 1 else None


def isolation_patterns(content_subdir: str, focus: str | None) -> list[str]:
    """Non-cone sparse-checkout patterns that keep every case's main note and the focused
    case whole, and leave every other case's files off disk (Daniel: "The entire point of
    having the cases is keeping their contexts fully seperate"). Measured on git 2.54: a
    plain `/cases/<slug>/` loses to the negation before it; `/**` re-includes it."""
    base = "/" + content_subdir.strip("/") if content_subdir.strip("/") else ""
    patterns = ["/*",
                f"!{base}/cases/*/*", f"{base}/cases/*/case-*.md",
                f"!{base}/archive/*/*", f"{base}/archive/*/case-*.md"]
    if focus:
        if not _SLUG.match(focus):
            raise ValueError(f"case folder {focus!r} is not a plain slug")
        patterns.append(f"{base}/cases/{focus}/**")
    return patterns
