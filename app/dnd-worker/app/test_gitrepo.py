"""gitrepo unit tests — the LFS post-condition ([[dnd-worker-lfs-filter]]).

git-lfs is not in the test env (and could fetch nothing in the sandbox anyway), so
`run_git` is faked at the module seam: the fake answers `lfs pull` with a given
stderr and `lfs ls-files` with a given file list, while the working tree holds real
files — pointer text or content — for `is_lfs_pointer` to read.
"""
import subprocess
from pathlib import Path

import pytest

from app import gitrepo

# A pointer as git-lfs writes it (the live meeting-minutes info.txt of 2026-09-06).
POINTER = (
    "version https://git-lfs.github.com/spec/v1\n"
    "oid sha256:349dd771684294e59edc714b629557f6f7295efe2fed9921904385800f126a39\n"
    "size 308\n"
)
SESSION = "2026-09-06_P3J0B9EBFS5I"


def _fake_run_git(listed: list[str], pull_stderr: str = "", calls: list | None = None):
    def run_git(args, cwd, check=True):
        if calls is not None:
            calls.append(list(args))
        if args[:2] == ["lfs", "pull"]:
            return subprocess.CompletedProcess(["git", *args], 0, stdout="", stderr=pull_stderr)
        if args[:2] == ["lfs", "ls-files"]:
            return subprocess.CompletedProcess(
                ["git", *args], 0, stdout="".join(f"{n}\n" for n in listed), stderr="",
            )
        raise AssertionError(f"unexpected git call {args}")
    return run_git


def test_is_lfs_pointer_reads_the_header(tmp_path):
    (tmp_path / "p.flac").write_text(POINTER)
    (tmp_path / "a.flac").write_bytes(b"fLaC\x00\x00\x00\x22" + b"\x00" * 64)
    assert gitrepo.is_lfs_pointer(tmp_path / "p.flac")
    assert not gitrepo.is_lfs_pointer(tmp_path / "a.flac")
    assert not gitrepo.is_lfs_pointer(tmp_path / "missing.flac")  # absent: the caller's question


def test_lfs_pull_refuses_pointers_left_in_place(tmp_path, monkeypatch):
    """The 2026-09-03 → 09-06 shape: git-lfs declines with exit 0, the tracks stay pointers."""
    rec = tmp_path / "recordings" / SESSION
    rec.mkdir(parents=True)
    (rec / "1-player2_0.flac").write_text(POINTER)
    (rec / "2-player1_0.flac").write_text(POINTER)
    calls: list = []
    monkeypatch.setattr(gitrepo, "run_git", _fake_run_git(
        [f"recordings/{SESSION}/1-player2_0.flac", f"recordings/{SESSION}/2-player1_0.flac"],
        pull_stderr="Skipping object checkout, Git LFS is not installed for this repository.\n",
        calls=calls,
    ))
    with pytest.raises(gitrepo.GitError, match=r"left 2 of 2 .* as pointers"):
        gitrepo.lfs_pull(
            tmp_path, include=f"recordings/{SESSION}/*", exclude=f"recordings/{SESSION}/raw.dat",
        )
    # The audit carries the pull's own include/exclude pair (raw.dat excluded on both).
    assert calls == [
        ["lfs", "pull", "--include", f"recordings/{SESSION}/*",
         "--exclude", f"recordings/{SESSION}/raw.dat"],
        ["lfs", "ls-files", "--name-only", "--include", f"recordings/{SESSION}/*",
         "--exclude", f"recordings/{SESSION}/raw.dat"],
    ]


def test_lfs_pull_passes_when_content_arrived(tmp_path, monkeypatch):
    rec = tmp_path / "recordings" / "s"
    rec.mkdir(parents=True)
    (rec / "1-a.flac").write_bytes(b"fLaC" + b"\x00" * 200)
    (rec / "info.txt").write_text("Channel:\t\tTrace (1)\n")
    monkeypatch.setattr(gitrepo, "run_git", _fake_run_git(
        ["recordings/s/1-a.flac", "recordings/s/info.txt"],
    ))
    gitrepo.lfs_pull(tmp_path, include="recordings/s/*")  # no raise


def test_lfs_pull_one_pointer_among_content_is_still_a_refusal(tmp_path, monkeypatch):
    rec = tmp_path / "recordings" / "s"
    rec.mkdir(parents=True)
    (rec / "1-a.flac").write_bytes(b"fLaC" + b"\x00" * 200)
    (rec / "2-b.flac").write_text(POINTER)
    monkeypatch.setattr(gitrepo, "run_git", _fake_run_git(
        ["recordings/s/1-a.flac", "recordings/s/2-b.flac"],
    ))
    with pytest.raises(gitrepo.GitError, match=r"1 of 2 .*2-b\.flac"):
        gitrepo.lfs_pull(tmp_path, include="recordings/s/*")


def test_lfs_pull_pointer_reported_by_name_matches_the_working_tree(tmp_path, monkeypatch):
    """A pull that touched the tree is judged on the tree, never on git-lfs's exit code."""
    (tmp_path / "recordings" / "s").mkdir(parents=True)
    (tmp_path / "recordings" / "s" / "info.txt").write_text(POINTER)
    monkeypatch.setattr(gitrepo, "run_git", _fake_run_git(["recordings/s/info.txt"]))
    with pytest.raises(gitrepo.GitError, match=r"recordings/s/info\.txt"):
        gitrepo.lfs_pull(tmp_path, include="recordings/s/info.txt")
