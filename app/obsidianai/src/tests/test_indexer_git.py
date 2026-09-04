"""VaultIndexer git hygiene (the 2026-07-21 daily index wedge): every git call
runs with LFS smudge OFF (the FTS index reads only *.md, and LFS's separate
credential request has no token — the worker's #327 trap), and a pull an
ff-only can't take (untracked files a checkout would overwrite, divergence)
self-heals by hard-resetting the DISPOSABLE index clone to fresh origin
(worker git_ops.pull's proven recovery, ported). Hermetic — subprocess faked.
"""
import asyncio

import pytest

from vault import indexer as I


def _idx(tmp_path):
    return I.VaultIndexer(
        "daily", "https://gitlab.manamesh.org/campaigns/x.git", str(tmp_path)
    )


class _Proc:
    def __init__(self, rc=0, err=b""):
        self.returncode = rc
        self._err = err

    async def communicate(self):
        return b"", self._err


def test_git_env_skips_lfs_smudge():
    assert I._git_env()["GIT_LFS_SKIP_SMUDGE"] == "1"


def test_run_git_passes_skip_smudge_env(tmp_path, monkeypatch):
    cap = {}

    async def fake_exec(*args, **kw):
        cap["env"] = kw.get("env")
        return _Proc()

    monkeypatch.setattr(I.asyncio, "create_subprocess_exec", fake_exec)
    asyncio.run(_idx(tmp_path)._run_git("status"))
    assert cap["env"]["GIT_LFS_SKIP_SMUDGE"] == "1"


def test_wedged_pull_resets_to_fresh_origin(tmp_path, monkeypatch):
    idx = _idx(tmp_path)
    (tmp_path / ".git").mkdir()          # existing clone -> the pull branch
    calls = []

    async def fake_run_git(*args):
        calls.append(args)
        if args[0] == "pull":
            raise RuntimeError(
                "git pull --ff-only failed: error: The following untracked "
                "working tree files would be overwritten by merge:"
            )
        return ""

    monkeypatch.setattr(idx, "_run_git", fake_run_git)
    asyncio.run(idx.clone_or_pull())     # must NOT raise
    assert calls[1][0] == "fetch"
    assert calls[2] == ("reset", "--hard", "FETCH_HEAD")


def test_divergent_pull_also_recovers(tmp_path, monkeypatch):
    idx = _idx(tmp_path)
    (tmp_path / ".git").mkdir()
    calls = []

    async def fake_run_git(*args):
        calls.append(args)
        if args[0] == "pull":
            raise RuntimeError("fatal: Need to specify how to reconcile divergent branches.")
        return ""

    monkeypatch.setattr(idx, "_run_git", fake_run_git)
    asyncio.run(idx.clone_or_pull())
    assert [c[0] for c in calls] == ["pull", "fetch", "reset"]


def test_unrecoverable_pull_still_raises(tmp_path, monkeypatch):
    # Auth/network failures must surface, never trigger a blind reset.
    idx = _idx(tmp_path)
    (tmp_path / ".git").mkdir()

    async def fake_run_git(*args):
        if args[0] == "pull":
            raise RuntimeError("fatal: could not read Username for 'https://…'")
        raise AssertionError(f"unexpected recovery call: {args}")

    monkeypatch.setattr(idx, "_run_git", fake_run_git)
    with pytest.raises(RuntimeError, match="could not read Username"):
        asyncio.run(idx.clone_or_pull())


def test_notes_root_is_the_vault_inside_the_clone(tmp_path):
    # content_subdir (2026-09-04): only the vault inside the repo is indexed, and
    # paths are stored relative to it — the root the agent stands in.
    idx = I.VaultIndexer("daily", "https://gitlab.manamesh.org/campaigns/x.git",
                         str(tmp_path), content_subdir="/vault/")
    assert idx.content_subdir == "vault"
    assert idx.notes_root == str(tmp_path / "vault")
    assert _idx(tmp_path).notes_root == str(tmp_path)        # unset -> the clone root
