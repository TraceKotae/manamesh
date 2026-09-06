"""Recording git-as-queue DB layer (ADR-0038): the stable per-vault recording
conversation + the job-file dedup/escalation counter. Real aiosqlite on a tmp
file, driven via asyncio.run (the suite's no-pytest-asyncio convention).

The context manager guarantees close even on a failing assert: aiosqlite ≥0.22
runs a NON-daemon worker thread per connection, and a leaked test connection
can block interpreter exit forever (the 2026-07-22 CI hang — "passed", then
the job sat until server_timeout_running).
"""
import asyncio
from contextlib import asynccontextmanager

from db.database import Database


def _run(coro):
    return asyncio.run(coro)


@asynccontextmanager
async def _fresh_db(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    await db.init()
    try:
        yield db
    finally:
        await db.close()


def test_recording_conversation_is_stable_and_headless(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            c1 = await db.get_or_create_recording_conversation("avernus")
            c2 = await db.get_or_create_recording_conversation("avernus")
            assert c1.id == c2.id == "rec-avernus"      # one row, reused
            assert c1.vault_id == "avernus"
            assert c1.matrix_room_id is None             # headless — no Matrix room
    _run(go())


def test_count_by_file_buckets_active_failed_done(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            conv = await db.get_or_create_recording_conversation("avernus")
            jf = "recording-jobs/pending/s__notes.json"

            # one failed attempt
            j1 = await db.create_job(conv.id, "recording_notes",
                                     {"job_file": jf, "session": "s"}, vault_id="avernus")
            await db.claim_job(j1.id)
            await db.fail_job(j1.id, "boom")
            # one currently pending (a re-enqueue)
            await db.create_job(conv.id, "recording_notes",
                                {"job_file": jf}, vault_id="avernus")

            counts = await db.count_recording_jobs_by_file("avernus", "recording_notes", jf)
            assert counts == {"active": 1, "failed": 1, "done": 0}

            # a different job-file shares nothing
            other = await db.count_recording_jobs_by_file(
                "avernus", "recording_notes", "recording-jobs/pending/other__notes.json")
            assert other == {"active": 0, "failed": 0, "done": 0}
    _run(go())


def test_count_scopes_by_vault_and_type(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            ca = await db.get_or_create_recording_conversation("avernus")
            cp = await db.get_or_create_recording_conversation("pirates")
            jf = "recording-jobs/pending/s__notes.json"   # same string in both repos

            await db.create_job(ca.id, "recording_notes", {"job_file": jf}, vault_id="avernus")
            await db.create_job(cp.id, "recording_notes", {"job_file": jf}, vault_id="pirates")

            # the avernus query must not see the pirates job (and vice-versa)
            assert (await db.count_recording_jobs_by_file(
                "avernus", "recording_notes", jf))["active"] == 1
            # a different type for the same file/vault is also independent
            assert (await db.count_recording_jobs_by_file(
                "avernus", "recording_analysis", jf))["active"] == 0
    _run(go())


def test_done_counts_separately_from_active(tmp_path):
    async def go():
        async with _fresh_db(tmp_path) as db:
            conv = await db.get_or_create_recording_conversation("avernus")
            jf = "recording-jobs/pending/s__notes.json"
            j = await db.create_job(conv.id, "recording_notes",
                                    {"job_file": jf}, vault_id="avernus")
            await db.claim_job(j.id)
            await db.complete_job(j.id, {"status": "ok"})
            counts = await db.count_recording_jobs_by_file("avernus", "recording_notes", jf)
            assert counts == {"active": 0, "failed": 0, "done": 1}
    _run(go())


def test_count_since_scopes_failures_to_the_current_landing(tmp_path):
    # 2026-09-06: three failures that were a wedged clone's, not the agent's, refused two
    # re-runs forever under an all-time count. A re-landed job-file starts a fresh budget.
    async def go():
        async with _fresh_db(tmp_path) as db:
            conv = await db.get_or_create_recording_conversation("meetings")
            jf = "recording-jobs/pending/2026-09-06_bPH4__meeting.json"
            for _ in range(3):
                j = await db.create_job(conv.id, "recording_meeting", {"job_file": jf},
                                        vault_id="meetings")
                await db.claim_job(j.id)                 # the lifecycle: claimed, then failed
                await db.fail_job(j.id, "wrote outside")
            all_time = await db.count_recording_jobs_by_file("meetings", "recording_meeting", jf)
            assert all_time["failed"] == 3
            later = await db.count_recording_jobs_by_file(
                "meetings", "recording_meeting", jf, since="2999-01-01T00:00:00+00:00")
            assert later == {"active": 0, "failed": 0, "done": 0}
            earlier = await db.count_recording_jobs_by_file(
                "meetings", "recording_meeting", jf, since="2000-01-01T00:00:00+00:00")
            assert earlier["failed"] == 3
    _run(go())
