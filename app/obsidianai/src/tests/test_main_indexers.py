"""build_indexers makes one FTS indexer per profile (main.build_indexers),
and startup indexing is DEFERRED until the bot's first successful sync
(main.index_vaults_after_first_sync) — the vault-index sibling of the
orchestrator-room race fix.

The backend module pulls in fastapi/uvicorn/nio; importorskip keeps this test
from erroring in a venv without the full backend deps (the CI gate has them).
"""
import asyncio
import types

import pytest

from vault_profiles import VaultProfile

main = pytest.importorskip("main")  # backend entrypoint; needs fastapi/uvicorn/nio


def _profile(**overrides):
    base = dict(
        id="daily", display_name="D",
        git_url="https://gitlab.manamesh.org/campaigns/x.git",
        worker_vault_path="/w", index_path="/i", system_prompt_file="daily.md",
    )
    base.update(overrides)
    return VaultProfile(**base)


def test_build_indexers_one_per_profile():
    profiles = [_profile(id="daily", content_subdir="vault"), _profile(id="dnd"), _profile(id="infra")]
    indexers = main.build_indexers(profiles)
    assert set(indexers) == {"daily", "dnd", "infra"}   # every chat profile gets an indexer
    assert indexers["infra"].vault_id == "infra"
    assert indexers["daily"].content_subdir == "vault"  # the index covers the vault, not the clone
    assert indexers["dnd"].content_subdir == ""


def test_build_indexers_skips_headless_recording_profiles():
    # headless recording vaults (matrix_presence=False) need no FTS index
    profiles = [
        _profile(id="daily"),
        _profile(id="avernus", matrix_presence=False, scan_recording_jobs=True),
    ]
    indexers = main.build_indexers(profiles)
    assert set(indexers) == {"daily"}                   # avernus skipped


# ---- deferred startup indexing (index_vaults_after_first_sync) --------------

class _FakeIndexer:
    """Records the call sequence; fails clone_or_pull the first `fail_times`
    attempts (models gitlab still coming up behind its sidecar)."""

    def __init__(self, vault_id, fail_times=0):
        self.vault_id = vault_id
        self.calls = []
        self._fail_left = fail_times

    async def clone_or_pull(self):
        if self._fail_left > 0:
            self._fail_left -= 1
            self.calls.append("clone-fail")
            raise RuntimeError("could not connect (sidecar/gitlab not up)")
        self.calls.append("clone")

    async def reindex(self, db):
        self.calls.append("reindex")


def _bot_stub(first_sync_set=False):
    bot = types.SimpleNamespace(first_sync=asyncio.Event())
    if first_sync_set:
        bot.first_sync.set()
    return bot


def test_deferred_index_waits_for_first_sync():
    # The race fix itself: nothing may touch git before the first successful
    # sync proves the sidecar has peered.
    async def scenario():
        bot = _bot_stub()
        idx = _FakeIndexer("daily")
        task = asyncio.create_task(
            main.index_vaults_after_first_sync(
                bot, {"daily": idx}, db=None, retry_delay=0
            )
        )
        await asyncio.sleep(0)          # let the task start and block on wait()
        await asyncio.sleep(0)
        assert idx.calls == []          # still nothing — sync not proven yet
        bot.first_sync.set()
        await task
        assert idx.calls == ["clone", "reindex"]
    asyncio.run(scenario())


def test_deferred_index_retries_then_gives_up_and_continues():
    # A profile that never succeeds gets exactly `retries` attempts, then the
    # NEXT profile still indexes (per-profile isolation, no raise).
    async def scenario():
        bot = _bot_stub(first_sync_set=True)
        bad = _FakeIndexer("daily", fail_times=99)
        good = _FakeIndexer("dnd")
        await main.index_vaults_after_first_sync(
            bot, {"daily": bad, "dnd": good}, db=None, retries=3, retry_delay=0
        )
        assert bad.calls == ["clone-fail"] * 3
        assert good.calls == ["clone", "reindex"]
    asyncio.run(scenario())


def test_deferred_index_recovers_on_retry():
    # First attempt loses (gitlab still starting), second wins — the index is
    # rebuilt this boot, which is the whole point of deferring.
    async def scenario():
        bot = _bot_stub(first_sync_set=True)
        idx = _FakeIndexer("daily", fail_times=1)
        await main.index_vaults_after_first_sync(
            bot, {"daily": idx}, db=None, retries=3, retry_delay=0
        )
        assert idx.calls == ["clone-fail", "clone", "reindex"]
    asyncio.run(scenario())
