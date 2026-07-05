"""Unit tests for the tts portal — the generic job-queue core + the thin TTS edge.

Deterministic and engine-free: the SQLite queue runs on a temp DB, the handler's engine call
is faked with httpx.MockTransport, and the worker's single-job step (process_one) is driven
directly — no real Chatterbox engine and no background threads. The API surface is checked
with FastAPI's TestClient. Matches the whisper suite's unittest + asyncio.run convention
(CI provides only `pytest httpx` on top of requirements.txt)."""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

# Point the module-level Settings (read at import time) at writable temp locations BEFORE
# app.main is imported, so the TestClient lifespan inits the queue under tmp, not /data.
_TMP = tempfile.mkdtemp(prefix="tts-test-")
os.environ.setdefault("TTS_DB_PATH", os.path.join(_TMP, "db", "tts.db"))
os.environ.setdefault("TTS_AUDIO_DIR", os.path.join(_TMP, "audio"))
os.environ.setdefault("TTS_AUDIOBOOKS_DIR", os.path.join(_TMP, "audiobooks"))
os.environ.setdefault("TTS_BRIEFINGS_DIR", os.path.join(_TMP, "briefings"))
os.environ.setdefault("TTS_POLL_INTERVAL", "0.05")

import httpx  # CI test dep (also the engine client)

from app import handler
from app.config import Settings
from app.db import Database
from app.targets import build_registry
from app.worker import process_one


def _settings(**over):
    base = dict(
        db_path=os.path.join(tempfile.mkdtemp(prefix="tts-db-"), "tts.db"),
        audio_dir=tempfile.mkdtemp(prefix="tts-audio-"),
        audiobooks_dir=tempfile.mkdtemp(prefix="tts-books-"),
        briefings_dir=tempfile.mkdtemp(prefix="tts-briefs-"),
    )
    base.update(over)
    return Settings(**base)


class TestQueue(unittest.TestCase):
    def test_lifecycle_and_guarded_claim(self):
        async def scenario():
            db = Database(_settings().db_path)
            await db.init()
            j1 = await db.create_job(text="one", voice=None, target="ephemeral", fmt=None, model=None)
            j2 = await db.create_job(text="two", voice=None, target="ephemeral", fmt=None, model=None)
            # FIFO: the first-created job is pending-next.
            self.assertEqual((await db.get_pending_job())["id"], j1)
            # Guarded claim: the first claim wins, a second is a no-op.
            self.assertTrue(await db.claim_job(j1))
            self.assertFalse(await db.claim_job(j1))
            self.assertTrue(await db.complete_job(j1, "/tmp/out.opus"))
            done = await db.get_job(j1)
            self.assertEqual(done["status"], "done")
            self.assertEqual(done["artifact_path"], "/tmp/out.opus")
            # j2 still queued.
            self.assertEqual(await db.count_pending(), 1)
            self.assertEqual((await db.get_pending_job())["id"], j2)
            await db.close()

        asyncio.run(scenario())

    def test_reap_requeues_then_fails(self):
        async def scenario():
            db = Database(_settings().db_path)
            await db.init()
            jid = await db.create_job(text="x", voice=None, target="ephemeral", fmt=None, model=None)
            await db.claim_job(jid)  # left 'processing' — simulates a crash mid-job
            self.assertEqual(await db.reap_stale_processing_jobs(max_retries=1), (1, 0))
            self.assertEqual((await db.get_job(jid))["status"], "pending")
            # A second interruption: retry_count is now 1 == max -> failed.
            await db.claim_job(jid)
            self.assertEqual(await db.reap_stale_processing_jobs(max_retries=1), (0, 1))
            self.assertEqual((await db.get_job(jid))["status"], "failed")
            await db.close()

        asyncio.run(scenario())


class TestHandler(unittest.TestCase):
    def test_synthesise_posts_openai_and_writes_wav(self):
        captured = {}

        def engine(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, content=b"WAVBYTES")

        async def scenario():
            st = _settings(default_voice="lessac")
            reg = build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hello world", voice=None, target="ephemeral", fmt=None, model=None)
            job = await db.get_job(jid)
            path = await handler.synthesise(
                job, reg["ephemeral"], st, transport=httpx.MockTransport(engine)
            )
            self.assertTrue(path.endswith(".wav"))
            self.assertEqual(Path(path).read_bytes(), b"WAVBYTES")
            self.assertTrue(captured["url"].endswith("/v1/audio/speech"))
            self.assertEqual(captured["body"]["input"], "hello world")
            self.assertEqual(captured["body"]["voice"], "lessac")         # target default applied
            self.assertEqual(captured["body"]["response_format"], "wav")  # native wav, the default
            await db.close()

        asyncio.run(scenario())


class TestBriefingTargetAndFilename(unittest.TestCase):
    def test_registry_has_briefing_target(self):
        st = _settings()
        reg = build_registry(st)
        self.assertIn("briefing", reg)
        self.assertEqual(reg["briefing"].dir, st.briefings_dir)
        self.assertEqual(reg["briefing"].retention_days, 30)

    def test_filename_names_artifact_and_overwrites(self):
        def engine(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=json.loads(request.content)["input"].encode())

        async def scenario():
            st = _settings()
            reg = build_registry(st)
            db = Database(st.db_path)
            await db.init()
            # Two jobs, same filename: the second run overwrites (idempotent daily re-submit).
            paths = []
            for text in ("take one", "take two"):
                jid = await db.create_job(
                    text=text, voice=None, target="briefing", fmt=None, model=None,
                    filename="2026-07-06_morning-briefing",
                )
                job = await db.get_job(jid)
                paths.append(await handler.synthesise(
                    job, reg["briefing"], st, transport=httpx.MockTransport(engine)
                ))
            self.assertEqual(paths[0], paths[1])
            self.assertTrue(paths[0].endswith("2026-07-06_morning-briefing.wav"))
            self.assertEqual(Path(paths[1]).read_bytes(), b"take two")
            self.assertEqual(len(list(Path(st.briefings_dir).iterdir())), 1)
            # No filename -> the job id stays the stem (the ephemeral fetch-back case).
            jid = await db.create_job(text="x", voice=None, target="briefing", fmt=None, model=None)
            job = await db.get_job(jid)
            path = await handler.synthesise(
                job, reg["briefing"], st, transport=httpx.MockTransport(engine)
            )
            self.assertTrue(path.endswith(f"{jid}.wav"))
            await db.close()

        asyncio.run(scenario())


class TestProcessOne(unittest.TestCase):
    def test_processes_job_with_faked_engine(self):
        async def fake_synth(job, target, settings, **kw):
            out = Path(target.dir) / f"{job['id']}.opus"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"AUDIO")
            return str(out)

        async def scenario():
            st = _settings()
            reg = build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hi", voice=None, target="ephemeral", fmt=None, model=None)
            saved, handler.synthesise = handler.synthesise, fake_synth
            try:
                self.assertTrue(await process_one(db, reg, st))   # processed one
                self.assertFalse(await process_one(db, reg, st))  # queue now empty
            finally:
                handler.synthesise = saved
            done = await db.get_job(jid)
            self.assertEqual(done["status"], "done")
            self.assertTrue(Path(done["artifact_path"]).exists())
            await db.close()

        asyncio.run(scenario())

    def test_unknown_target_fails_the_job(self):
        async def scenario():
            st = _settings()
            reg = build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hi", voice=None, target="nope", fmt=None, model=None)
            self.assertTrue(await process_one(db, reg, st))
            self.assertEqual((await db.get_job(jid))["status"], "failed")
            await db.close()

        asyncio.run(scenario())


class TestApi(unittest.TestCase):
    """Endpoint behaviour via TestClient (runs the lifespan: temp DB + a real idle worker).
    No valid job is enqueued here, so the worker never reaches for the engine."""

    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app.main import app

        cls._cm = TestClient(app)
        cls.client = cls._cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls._cm.__exit__(None, None, None)

    def test_health_ok(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertIn("queue_depth", r.json())
        self.assertTrue(r.json()["worker_alive"])

    def test_unknown_target_400(self):
        r = self.client.post("/jobs", json={"text": "hi", "target": "nope"})
        self.assertEqual(r.status_code, 400)

    def test_empty_text_400(self):
        r = self.client.post("/jobs", json={"text": "   ", "target": "ephemeral"})
        self.assertEqual(r.status_code, 400)

    def test_bad_filename_400(self):
        for bad in ("../evil", "a/b", ".hidden", "x" * 101, ""):
            r = self.client.post(
                "/jobs", json={"text": "hi", "target": "briefing", "filename": bad}
            )
            self.assertEqual(r.status_code, 400, f"filename {bad!r} should be rejected")

    def test_filename_regex_accepts_the_briefing_shape(self):
        # The accept path stays a pure regex check here — POSTing a valid job would hand
        # it to this suite's live worker (no engine), breaking the class invariant above.
        from app.main import _FILENAME_RE

        for good in ("2026-07-06_morning-briefing", "My Book. Chapter 1", "a"):
            self.assertTrue(_FILENAME_RE.match(good), good)

    def test_missing_job_404(self):
        r = self.client.get("/jobs/does-not-exist")
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
