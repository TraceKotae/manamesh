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

from app import engines, handler, transcode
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
            st = _settings()
            reg = build_registry(st)
            ereg = engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hello world", voice=None, target="ephemeral", fmt=None, model=None)
            job = await db.get_job(jid)
            r = await handler.synthesise(
                job, reg["ephemeral"], ereg["higgs"], st,
                transport=httpx.MockTransport(engine)
            )
            self.assertTrue(r.artifact.endswith(".wav"))
            self.assertEqual(r.engine, "higgs")
            self.assertEqual(Path(r.artifact).read_bytes(), b"WAVBYTES")
            self.assertTrue(captured["url"].startswith(st.higgs_url))     # routed to the card
            self.assertTrue(captured["url"].endswith("/v1/audio/speech"))
            self.assertEqual(captured["body"]["input"], "hello world")
            self.assertEqual(captured["body"]["voice"], "boson_mabel")    # the ENGINE's own
            self.assertEqual(captured["body"]["response_format"], "wav")  # native wav, the default
            # Nothing half-written is left behind for Jellyfin/Nextcloud to find.
            self.assertEqual([f.name for f in Path(st.audio_dir).iterdir()],
                             [Path(r.artifact).name])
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
            ereg = engines.build_registry(st)
            paths = []
            for text in ("take one", "take two"):
                jid = await db.create_job(
                    text=text, voice=None, target="briefing", fmt=None, model=None,
                    filename="2026-07-06_morning-briefing",
                )
                job = await db.get_job(jid)
                paths.append((await handler.synthesise(
                    job, reg["briefing"], ereg["higgs"], st,
                    transport=httpx.MockTransport(engine)
                )).artifact)
            self.assertEqual(paths[0], paths[1])
            self.assertTrue(paths[0].endswith("2026-07-06_morning-briefing.wav"))
            self.assertEqual(Path(paths[1]).read_bytes(), b"take two")
            self.assertEqual(len(list(Path(st.briefings_dir).iterdir())), 1)
            # No filename -> the job id stays the stem (the ephemeral fetch-back case).
            jid = await db.create_job(text="x", voice=None, target="briefing", fmt=None, model=None)
            job = await db.get_job(jid)
            r = await handler.synthesise(
                job, reg["briefing"], ereg["higgs"], st,
                transport=httpx.MockTransport(engine)
            )
            self.assertTrue(r.artifact.endswith(f"{jid}.wav"))
            await db.close()

        asyncio.run(scenario())


class TestProcessOne(unittest.TestCase):
    def test_processes_job_with_faked_engine(self):
        async def fake_synth(job, target, engine, settings, **kw):
            out = Path(target.dir) / f"{job['id']}.opus"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"AUDIO")
            return handler.Rendered(artifact=str(out), engine=engine.name)

        async def scenario():
            st = _settings()
            reg, ereg = build_registry(st), engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hi", voice=None, target="ephemeral", fmt=None, model=None)
            saved, handler.synthesise = handler.synthesise, fake_synth
            try:
                self.assertTrue(await process_one(db, reg, ereg, st))   # processed one
                self.assertFalse(await process_one(db, reg, ereg, st))  # queue now empty
            finally:
                handler.synthesise = saved
            done = await db.get_job(jid)
            self.assertEqual(done["status"], "done")
            self.assertEqual(done["engine"], "higgs")     # the row says who rendered it
            self.assertIsNone(done["fault"])
            self.assertTrue(Path(done["artifact_path"]).exists())
            await db.close()

        asyncio.run(scenario())

    def test_the_engine_is_in_the_row_while_the_job_is_STILL_PROCESSING(self):
        """Written at the claim, not at completion — the lane alarm and the wall need it while
        the job is in flight, which is the whole reason for the column."""
        seen = {}

        async def slow_synth(job, target, engine, settings, **kw):
            row = await seen["db"].get_job(job["id"])
            seen["status"], seen["engine"] = row["status"], row["engine"]
            out = Path(target.dir) / f"{job['id']}.wav"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"A")
            return handler.Rendered(artifact=str(out), engine=engine.name)

        async def scenario():
            st = _settings()
            reg, ereg = build_registry(st), engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            seen["db"] = db
            await db.create_job(text="hi", voice=None, target="ephemeral", fmt=None,
                                model="kokoro")
            saved, handler.synthesise = handler.synthesise, slow_synth
            try:
                await process_one(db, reg, ereg, st)
            finally:
                handler.synthesise = saved
            self.assertEqual((seen["status"], seen["engine"]), ("processing", "kokoro"))
            await db.close()

        asyncio.run(scenario())

    def test_unknown_target_fails_the_job_as_the_CALLERS_fault(self):
        async def scenario():
            st = _settings()
            reg, ereg = build_registry(st), engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hi", voice=None, target="nope", fmt=None, model=None)
            self.assertTrue(await process_one(db, reg, ereg, st))
            row = await db.get_job(jid)
            self.assertEqual(row["status"], "failed")
            self.assertEqual(row["fault"], "caller")      # never reds the lane alarm
            await db.close()

        asyncio.run(scenario())

    def test_a_model_that_vanished_between_submit_and_claim_fails_by_name(self):
        """Submit refuses an unknown model (TestApi), so this is the other door: a job that
        outlived an engine being removed must fail rather than render in the wrong voice."""
        async def scenario():
            st = _settings()
            reg, ereg = build_registry(st), engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hi", voice=None, target="ephemeral", fmt=None,
                                      model="retired-engine")
            self.assertTrue(await process_one(db, reg, ereg, st))
            row = await db.get_job(jid)
            self.assertEqual(row["status"], "failed")
            self.assertEqual(row["fault"], "caller")
            self.assertIn("retired-engine", row["error"])
            self.assertIsNone(row["engine"])              # nothing claimed to have rendered it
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

    def test_unknown_model_400_and_it_names_what_exists(self):
        """Refused at SUBMIT rather than redirected to the default: the two engines answer in
        different voices, so a typo rendered elsewhere would hide a client bug behind audio
        that merely sounds wrong (ADR-0085 §5)."""
        r = self.client.post("/jobs", json={"text": "hi", "target": "ephemeral",
                                            "model": "orpheus"})
        self.assertEqual(r.status_code, 400)
        detail = r.json()["detail"]
        self.assertIn("orpheus", detail)
        self.assertIn("higgs", detail)     # the caller cannot see the registry; tell them
        self.assertIn("kokoro", detail)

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


# ---------------------------------------------------------------------------
# Routing, the per-engine voice, the fault classes and the transcode
# ([[tts-card-lane]]'s second change, ADR-0085 §5)
# ---------------------------------------------------------------------------

def _wav(path: str, seconds: float = 0.25, rate: int = 24000) -> bytes:
    """A real WAV, the shape the card engine emits (24 kHz mono 16-bit, stdlib `wave`).
    Silence is enough: what is under test is the container and codec, not the audio."""
    import wave
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return Path(path).read_bytes()


class TestRouting(unittest.TestCase):
    """The job's `model` picks the engine (ADR-0085 §5). Asserted on the URL the request went
    to, because that is the only thing that distinguishes them from the portal's side."""

    def _capture(self):
        seen = {}

        def engine(request: httpx.Request) -> httpx.Response:
            seen.setdefault("urls", []).append(str(request.url))
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, content=b"WAV")

        return seen, engine

    def _render(self, st, model):
        seen, engine = self._capture()

        async def scenario():
            reg, ereg = build_registry(st), engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hi", voice=None, target="ephemeral", fmt=None,
                                      model=model)
            job = await db.get_job(jid)
            e = engines.resolve(ereg, model, st.default_model)
            r = await handler.synthesise(job, reg["ephemeral"], e, st,
                                         transport=httpx.MockTransport(engine))
            await db.close()
            return r

        return asyncio.run(scenario()), seen

    def test_the_default_is_the_card(self):
        st = _settings()
        self.assertEqual(st.default_model, "higgs")
        r, seen = self._render(st, None)
        self.assertEqual(r.engine, "higgs")
        self.assertTrue(seen["urls"][0].startswith(st.higgs_url), seen["urls"])

    def test_kokoro_by_name_is_the_manual_lane(self):
        st = _settings()
        r, seen = self._render(st, "kokoro")
        self.assertEqual(r.engine, "kokoro")
        self.assertTrue(seen["urls"][0].startswith(st.kokoro_url), seen["urls"])
        self.assertEqual(seen["body"]["voice"], "af_heart")   # and KOKORO's voice with it

    def test_the_model_name_is_case_and_space_insensitive(self):
        st = _settings()
        ereg = engines.build_registry(st)
        self.assertEqual(engines.resolve(ereg, " KOKORO ", "higgs").name, "kokoro")

    def test_an_unknown_model_resolves_to_nothing_rather_than_the_default(self):
        """The whole point: a typo must not be rendered in some other engine's voice."""
        st = _settings()
        ereg = engines.build_registry(st)
        self.assertIsNone(engines.resolve(ereg, "orpheus", "higgs"))


class TestPerEngineVoice(unittest.TestCase):
    """One deploy-wide default voice cannot serve two engines: `boson_mabel` means nothing to
    Kokoro and `af_heart` means nothing to Higgs (ADR-0085 §8)."""

    def _voice_sent(self, st, engine_name, job_voice=None, target_voice=None):
        seen = {}

        def engine(request: httpx.Request) -> httpx.Response:
            seen["voice"] = json.loads(request.content)["voice"]
            return httpx.Response(200, content=b"WAV")

        async def scenario():
            reg, ereg = build_registry(st), engines.build_registry(st)
            target = reg["ephemeral"]
            if target_voice is not None:
                from dataclasses import replace
                target = replace(target, default_voice=target_voice)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hi", voice=job_voice, target="ephemeral",
                                      fmt=None, model=engine_name)
            job = await db.get_job(jid)
            await handler.synthesise(job, target, ereg[engine_name], st,
                                     transport=httpx.MockTransport(engine))
            await db.close()

        asyncio.run(scenario())
        return seen["voice"]

    def test_each_engine_brings_its_own(self):
        st = _settings()
        self.assertEqual(self._voice_sent(st, "higgs"), "boson_mabel")
        self.assertEqual(self._voice_sent(st, "kokoro"), "af_heart")

    def test_the_job_wins_over_the_engine(self):
        st = _settings()
        self.assertEqual(self._voice_sent(st, "higgs", job_voice="pick_de_prose_04"),
                         "pick_de_prose_04")

    def test_a_target_that_pins_one_wins_over_the_engine_but_not_the_job(self):
        st = _settings()
        self.assertEqual(self._voice_sent(st, "higgs", target_voice="daniel_de"), "daniel_de")
        self.assertEqual(self._voice_sent(st, "higgs", target_voice="daniel_de",
                                          job_voice="pick_de_prose_04"), "pick_de_prose_04")

    def test_no_target_pins_one_today(self):
        st = _settings()
        reg = build_registry(st)
        self.assertEqual({t.default_voice for t in reg.values()}, {None})


class TestFaultClassification(unittest.TestCase):
    """A refusal FAILS the job (ADR-0085 §5 as amended — no automatic fallback), and WHOSE
    fault it was decides whether the lane alarm reds (hosts/msa2/tts-lane-check)."""

    def _fail(self, responder):
        async def scenario():
            st = _settings()
            reg, ereg = build_registry(st), engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="hi", voice=None, target="ephemeral", fmt=None,
                                      model=None)
            saved = handler.synthesise

            async def routed(job, target, engine, settings, **kw):
                return await saved(job, target, engine, settings,
                                   transport=httpx.MockTransport(responder))

            handler.synthesise = routed
            try:
                await process_one(db, reg, ereg, st)
            finally:
                handler.synthesise = saved
            row = await db.get_job(jid)
            await db.close()
            return row

        return asyncio.run(scenario())

    def test_a_card_refusal_is_an_ENGINE_fault_and_the_reason_survives(self):
        def responder(request):
            return httpx.Response(503, json={"error": "card refused: load: hipErrorNoDevice"},
                                  headers={"X-TTS-Engine-Refused": "card refused"})

        row = self._fail(responder)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["fault"], "engine")
        self.assertIn("hipErrorNoDevice", row["error"])
        self.assertIn("503", row["error"])
        self.assertEqual(row["engine"], "higgs")       # and which engine refused

    def test_an_unreachable_engine_is_an_ENGINE_fault(self):
        def responder(request):
            raise httpx.ConnectError("connection refused")

        row = self._fail(responder)
        self.assertEqual(row["fault"], "engine")
        self.assertIn("unreachable", row["error"])

    def test_a_bad_voice_name_is_the_CALLERS_fault(self):
        """The engine answers 400 for a voice outside its registry — a client bug, and it must
        never page anyone."""
        def responder(request):
            return httpx.Response(400, json={"error": "voice 'nope' is not in /voices"})

        row = self._fail(responder)
        self.assertEqual(row["fault"], "caller")
        self.assertIn("nope", row["error"])

    def test_no_fallback_engine_is_ever_tried(self):
        """The heart of the amendment: one refusal, one failed job, no second request."""
        tried = []

        def responder(request):
            tried.append(str(request.url))
            return httpx.Response(503, json={"error": "card refused"})

        row = self._fail(responder)
        self.assertEqual(row["status"], "failed")
        self.assertEqual(len(tried), 1, f"the portal tried more than once: {tried}")

    def test_a_non_json_body_still_yields_a_reason(self):
        def responder(request):
            return httpx.Response(502, content=b"<html>nginx</html>")

        row = self._fail(responder)
        self.assertEqual(row["fault"], "engine")
        self.assertIn("502", row["error"])


class TestTranscode(unittest.TestCase):
    """The portal converts what the engine cannot emit (ADR-0085 §5). Run against the REAL
    ffmpeg the image ships, so a nixpkgs pin that ever loses libopus reds in the gate rather
    than at 07:00 on a briefing."""

    def test_wav_to_opus_is_ogg_opus_and_ffprobe_agrees(self):
        import shutil
        import subprocess
        ffmpeg = shutil.which("ffmpeg")
        self.assertTrue(ffmpeg, "ffmpeg must be in the check env — it is in the IMAGE")
        d = tempfile.mkdtemp(prefix="tts-tc-")
        src = os.path.join(d, "in.wav")
        dest = os.path.join(d, "out.opus")
        _wav(src)
        asyncio.run(transcode.to_format(ffmpeg, src, dest, "opus"))
        head = Path(dest).read_bytes()[:4]
        self.assertEqual(head, b"OggS", "opus must land in an Ogg container (Matrix, Jellyfin)")
        probe = subprocess.run(
            [shutil.which("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "a:0",
             "-show_entries", "stream=codec_name", "-of", "csv=p=0", dest],
            capture_output=True, text=True, check=True)
        self.assertEqual(probe.stdout.strip(), "opus")
        # And nothing is left half-written beside it.
        self.assertEqual(sorted(os.listdir(d)), ["in.wav", "out.opus"])

    def test_mp3_too(self):
        import shutil
        d = tempfile.mkdtemp(prefix="tts-tc-")
        src, dest = os.path.join(d, "in.wav"), os.path.join(d, "out.mp3")
        _wav(src)
        asyncio.run(transcode.to_format(shutil.which("ffmpeg"), src, dest, "mp3"))
        self.assertGreater(os.path.getsize(dest), 0)

    def test_an_undeclared_format_refuses_rather_than_guessing(self):
        with self.assertRaises(transcode.TranscodeError):
            asyncio.run(transcode.to_format("ffmpeg", "x.wav", "y.wma", "wma"))
        self.assertFalse(transcode.supported("wma"))

    def test_ffmpeg_failing_is_a_TranscodeError_carrying_its_last_words(self):
        import shutil
        d = tempfile.mkdtemp(prefix="tts-tc-")
        src = os.path.join(d, "not-audio.wav")
        Path(src).write_bytes(b"this is not a wav")
        with self.assertRaises(transcode.TranscodeError) as cm:
            asyncio.run(transcode.to_format(shutil.which("ffmpeg"), src,
                                            os.path.join(d, "o.opus"), "opus"))
        self.assertIn("ffmpeg exit", str(cm.exception))
        # The half-written output is cleaned up, so the next attempt is not confused by it.
        self.assertEqual(os.listdir(d), ["not-audio.wav"])


class TestBriefingShapeEndToEnd(unittest.TestCase):
    """The one production client's exact shape: target `briefing`, `format: opus`, a dated
    filename, no voice, no model — through the card engine, which emits WAV only."""

    def test_the_engine_is_asked_for_wav_and_the_artifact_is_opus(self):
        import shutil
        seen = {}

        def engine(request: httpx.Request) -> httpx.Response:
            seen["body"] = json.loads(request.content)
            d = tempfile.mkdtemp(prefix="tts-eng-")
            return httpx.Response(200, content=_wav(os.path.join(d, "r.wav")))

        async def scenario():
            st = _settings(ffmpeg_bin=shutil.which("ffmpeg"))
            reg, ereg = build_registry(st), engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="Guten Morgen.", voice=None, target="briefing",
                                      fmt="opus", model=None,
                                      filename="2026-09-12_morning-briefing")
            job = await db.get_job(jid)
            r = await handler.synthesise(job, reg["briefing"], ereg["higgs"], st,
                                         transport=httpx.MockTransport(engine))
            await db.close()
            return st, r

        st, r = asyncio.run(scenario())
        self.assertEqual(seen["body"]["response_format"], "wav")   # what Higgs can answer
        self.assertEqual(seen["body"]["voice"], "boson_mabel")
        self.assertTrue(r.artifact.endswith("2026-09-12_morning-briefing.opus"))
        self.assertEqual(Path(r.artifact).read_bytes()[:4], b"OggS")
        # Exactly one file in the target dir: no `.part`, no stray wav for Jellyfin to index.
        self.assertEqual([f.name for f in Path(st.briefings_dir).iterdir()],
                         ["2026-09-12_morning-briefing.opus"])


class TestBigAnswerIsStreamed(unittest.TestCase):
    """`resp.content` buffered the whole render in a 1 GiB container; a three-hour audiobook
    WAV is ~520 MB. This does not prove the memory ceiling — it proves the streamed path
    writes the bytes correctly and leaves nothing behind."""

    def test_a_multi_megabyte_answer_arrives_intact(self):
        payload = os.urandom(3 * 1024 * 1024)

        def engine(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=payload)

        async def scenario():
            st = _settings()
            reg, ereg = build_registry(st), engines.build_registry(st)
            db = Database(st.db_path)
            await db.init()
            jid = await db.create_job(text="long", voice=None, target="ephemeral", fmt=None,
                                      model=None)
            job = await db.get_job(jid)
            r = await handler.synthesise(job, reg["ephemeral"], ereg["higgs"], st,
                                         transport=httpx.MockTransport(engine))
            await db.close()
            return st, r

        st, r = asyncio.run(scenario())
        self.assertEqual(Path(r.artifact).read_bytes(), payload)
        self.assertEqual(len(list(Path(st.audio_dir).iterdir())), 1)


class TestEngineTimeouts(unittest.TestCase):
    """A flat 3600 s across all four httpx timeouts FAILED any job whose card-queue wait plus
    render passed an hour (ADR-0085 §7). Per-operation now, and the read is the long one."""

    def test_read_is_hours_and_connect_is_seconds(self):
        st = _settings()
        t = handler._timeout(st)
        self.assertEqual(t.read, 21600.0)
        self.assertEqual(t.connect, 10.0)
        self.assertLess(t.connect, t.read / 100)
