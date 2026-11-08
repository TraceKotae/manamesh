"""The startup sweep's per-type policy (ADR-0095 §7;
[[obsidianai-landing-reruns-boxed-answer]]).

A boxed chat answer (ask_claude) caught by a landing is FAILED at once, never
requeued: since the cutover the run is in a box the worker's death does not kill,
so re-running it would spend the subscription twice on an answer Daniel resends
himself. A spoken answer and the headless lanes keep their auto-retry budget.

A real temp sqlite Database — in-process, no network, no subprocess — so the
reaper runs the SQL that ships. Every Database is closed (its aiosqlite thread
would otherwise linger and hang interpreter shutdown when another test leaves a
session open).
"""
import asyncio
import os
import tempfile

from db.database import Database


def _run(coro):
    return asyncio.run(coro)


async def _fresh_db() -> Database:
    path = os.path.join(tempfile.mkdtemp(), "t.db")
    db = Database(path)
    await db.init()
    return db


async def _processing_job(db: Database, job_type: str, *, vault_id="daily", retry_count=0):
    conv = await db.create_conversation(vault_id=vault_id)
    job = await db.create_job(conv.id, job_type, {"x": 1}, vault_id=vault_id)
    assert await db.claim_job(job.id)  # pending -> processing
    if retry_count:
        await db.db.execute(
            "UPDATE jobs SET retry_count=? WHERE id=?", (retry_count, job.id)
        )
        await db.db.commit()
    return job


ASK = frozenset({"ask_claude"})


def test_ask_claude_is_failed_not_requeued():
    async def go():
        db = await _fresh_db()
        try:
            job = await _processing_job(db, "ask_claude")
            requeued, failed = await db.reap_stale_processing_jobs(2, no_retry_types=ASK)
            assert [j.id for j in requeued] == []
            assert [j.id for j in failed] == [job.id]
            row = await db.get_job(job.id)
            assert row.status == "failed"
            assert "not run again" in (row.error or "")
        finally:
            await db.close()
    _run(go())


def test_ask_claude_failed_even_with_retry_budget_left():
    """retry_count is well below the cap, yet it still fails — the no-retry policy
    overrides the budget, so a caught answer never re-runs even once."""
    async def go():
        db = await _fresh_db()
        try:
            job = await _processing_job(db, "ask_claude", retry_count=0)
            requeued, failed = await db.reap_stale_processing_jobs(5, no_retry_types=ASK)
            assert requeued == []
            assert [j.id for j in failed] == [job.id]
        finally:
            await db.close()
    _run(go())


def test_speak_reply_keeps_its_retry_budget():
    async def go():
        db = await _fresh_db()
        try:
            job = await _processing_job(db, "speak_reply")
            requeued, failed = await db.reap_stale_processing_jobs(2, no_retry_types=ASK)
            assert [j.id for j in requeued] == [job.id]
            assert failed == []
            row = await db.get_job(job.id)
            assert row.status == "pending" and row.retry_count == 1
        finally:
            await db.close()
    _run(go())


def test_speak_reply_still_fails_at_the_cap():
    async def go():
        db = await _fresh_db()
        try:
            job = await _processing_job(db, "speak_reply", retry_count=2)
            requeued, failed = await db.reap_stale_processing_jobs(2, no_retry_types=ASK)
            assert requeued == []
            assert [j.id for j in failed] == [job.id]
        finally:
            await db.close()
    _run(go())


def test_default_no_retry_types_is_empty_old_behavior():
    """Without the argument the reaper is exactly as it was: ask_claude requeues."""
    async def go():
        db = await _fresh_db()
        try:
            job = await _processing_job(db, "ask_claude")
            requeued, failed = await db.reap_stale_processing_jobs(2)
            assert [j.id for j in requeued] == [job.id]
            assert failed == []
        finally:
            await db.close()
    _run(go())
