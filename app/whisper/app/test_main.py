"""Unit tests for the custom Whisper API wrapper.

Tests parameter parsing, response formatting, and endpoint behavior.
Does NOT require a loaded model — mocks WhisperModel where needed.

The pre-Phase-7 tests are kept verbatim as the byte-compatibility oracle for
the two existing workers (D&D pipeline parses verbose_json, obsidianai parses
plain json); the Phase-7 additions cover the new queue semantics and params.
"""

import json
import threading
import time
import types
import unittest

from app.main import (
    format_json_response,
    format_response,
    format_srt,
    format_verbose_json_response,
    format_vtt,
    parse_bool_form,
    parse_temperature,
    parse_vad_parameters,
    _segments_to_text,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

class _FakeInfo:
    """Mimics faster-whisper's TranscriptionInfo for response formatting."""
    def __init__(self, language="en", duration=12.5):
        self.language = language
        self.duration = duration


SAMPLE_SEGMENTS = [
    {
        "id": 0,
        "start": 0.0,
        "end": 3.5,
        "text": " Hello, this is a test.",
        "temperature": 0.0,
        "avg_logprob": -0.25,
        "compression_ratio": 1.1,
        "no_speech_prob": 0.01,
    },
    {
        "id": 1,
        "start": 3.5,
        "end": 7.2,
        "text": " Second segment here.",
        "temperature": 0.0,
        "avg_logprob": -0.30,
        "compression_ratio": 1.2,
        "no_speech_prob": 0.02,
    },
]


# ---------------------------------------------------------------------------
# Temperature parsing
# ---------------------------------------------------------------------------

class TestParseTemperature(unittest.TestCase):
    def test_single_value(self):
        self.assertEqual(parse_temperature("0.0"), [0.0])

    def test_comma_list(self):
        self.assertEqual(
            parse_temperature("0.0,0.2,0.4"),
            [0.0, 0.2, 0.4],
        )

    def test_default_fallback_list(self):
        result = parse_temperature("0.0,0.2,0.4,0.6,0.8,1.0")
        self.assertEqual(result, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0])

    def test_spaces_around_values(self):
        self.assertEqual(parse_temperature(" 0.0 , 0.5 "), [0.0, 0.5])

    def test_single_nonzero(self):
        self.assertEqual(parse_temperature("0.7"), [0.7])

    def test_empty_parts_ignored(self):
        self.assertEqual(parse_temperature("0.0,,0.5"), [0.0, 0.5])


# ---------------------------------------------------------------------------
# Boolean form parsing
# ---------------------------------------------------------------------------

class TestParseBoolForm(unittest.TestCase):
    def test_true_lowercase(self):
        self.assertTrue(parse_bool_form("true"))

    def test_true_mixed_case(self):
        self.assertTrue(parse_bool_form("True"))

    def test_true_one(self):
        self.assertTrue(parse_bool_form("1"))

    def test_true_yes(self):
        self.assertTrue(parse_bool_form("yes"))

    def test_false_lowercase(self):
        self.assertFalse(parse_bool_form("false"))

    def test_false_zero(self):
        self.assertFalse(parse_bool_form("0"))

    def test_false_empty_string(self):
        self.assertFalse(parse_bool_form(""))

    def test_false_no(self):
        self.assertFalse(parse_bool_form("no"))


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------

class TestSegmentsToText(unittest.TestCase):
    def test_joins_stripped(self):
        text = _segments_to_text(SAMPLE_SEGMENTS)
        self.assertEqual(text, "Hello, this is a test. Second segment here.")

    def test_empty_segments(self):
        self.assertEqual(_segments_to_text([]), "")

    def test_single_segment(self):
        text = _segments_to_text([SAMPLE_SEGMENTS[0]])
        self.assertEqual(text, "Hello, this is a test.")


# ---------------------------------------------------------------------------
# JSON response format
# ---------------------------------------------------------------------------

class TestFormatJsonResponse(unittest.TestCase):
    def test_has_text_key(self):
        result = format_json_response(SAMPLE_SEGMENTS, _FakeInfo())
        self.assertIn("text", result)
        self.assertEqual(result["text"], "Hello, this is a test. Second segment here.")

    def test_no_segments_key(self):
        result = format_json_response(SAMPLE_SEGMENTS, _FakeInfo())
        self.assertNotIn("segments", result)

    def test_empty(self):
        result = format_json_response([], _FakeInfo())
        self.assertEqual(result["text"], "")


# ---------------------------------------------------------------------------
# Verbose JSON response format
# ---------------------------------------------------------------------------

class TestFormatVerboseJsonResponse(unittest.TestCase):
    def test_has_all_fields(self):
        result = format_verbose_json_response(SAMPLE_SEGMENTS, _FakeInfo("de", 42.0))
        self.assertEqual(result["text"], "Hello, this is a test. Second segment here.")
        self.assertEqual(result["language"], "de")
        self.assertEqual(result["duration"], 42.0)
        self.assertEqual(len(result["segments"]), 2)

    def test_segments_structure(self):
        result = format_verbose_json_response(SAMPLE_SEGMENTS, _FakeInfo())
        seg = result["segments"][0]
        self.assertEqual(seg["start"], 0.0)
        self.assertEqual(seg["end"], 3.5)
        self.assertIn("text", seg)

    def test_none_info_fallback(self):
        result = format_verbose_json_response(SAMPLE_SEGMENTS, None)
        self.assertEqual(result["language"], "unknown")
        self.assertEqual(result["duration"], 0.0)


# ---------------------------------------------------------------------------
# SRT format
# ---------------------------------------------------------------------------

class TestFormatSrt(unittest.TestCase):
    def test_basic_format(self):
        srt = format_srt(SAMPLE_SEGMENTS)
        self.assertIn("1\n00:00:00,000 --> 00:00:03,500", srt)
        self.assertIn("2\n00:00:03,500 --> 00:00:07,200", srt)
        self.assertIn("Hello, this is a test.", srt)

    def test_empty(self):
        self.assertEqual(format_srt([]), "")

    def test_long_timestamp(self):
        seg = [{"start": 3661.5, "end": 3665.0, "text": " Hour mark."}]
        srt = format_srt(seg)
        self.assertIn("01:01:01,500 --> 01:01:05,000", srt)


# ---------------------------------------------------------------------------
# VTT format
# ---------------------------------------------------------------------------

class TestFormatVtt(unittest.TestCase):
    def test_starts_with_webvtt(self):
        vtt = format_vtt(SAMPLE_SEGMENTS)
        self.assertTrue(vtt.startswith("WEBVTT"))

    def test_dot_separator(self):
        vtt = format_vtt(SAMPLE_SEGMENTS)
        # VTT uses dot, not comma, for milliseconds
        self.assertIn("00:00:00.000 --> 00:00:03.500", vtt)

    def test_empty(self):
        vtt = format_vtt([])
        self.assertEqual(vtt, "WEBVTT\n")


# ---------------------------------------------------------------------------
# format_response dispatch
# ---------------------------------------------------------------------------

class TestFormatResponse(unittest.TestCase):
    def test_json_default(self):
        resp = format_response(SAMPLE_SEGMENTS, _FakeInfo(), "json")
        body = json.loads(resp.body)
        self.assertIn("text", body)
        self.assertNotIn("segments", body)

    def test_verbose_json(self):
        resp = format_response(SAMPLE_SEGMENTS, _FakeInfo(), "verbose_json")
        body = json.loads(resp.body)
        self.assertIn("segments", body)
        self.assertIn("language", body)
        self.assertIn("duration", body)

    def test_text_format(self):
        resp = format_response(SAMPLE_SEGMENTS, _FakeInfo(), "text")
        self.assertEqual(resp.media_type, "text/plain")
        self.assertIn(b"Hello", resp.body)

    def test_srt_format(self):
        resp = format_response(SAMPLE_SEGMENTS, _FakeInfo(), "srt")
        self.assertIn(b"-->", resp.body)

    def test_vtt_format(self):
        resp = format_response(SAMPLE_SEGMENTS, _FakeInfo(), "vtt")
        self.assertIn(b"WEBVTT", resp.body)

    def test_unknown_format_defaults_to_json(self):
        resp = format_response(SAMPLE_SEGMENTS, _FakeInfo(), "unknown")
        body = json.loads(resp.body)
        self.assertIn("text", body)


# ---------------------------------------------------------------------------
# vad_parameters parsing (Phase 7 addition)
# ---------------------------------------------------------------------------

class TestParseVadParameters(unittest.TestCase):
    def test_none_passthrough(self):
        self.assertIsNone(parse_vad_parameters(None))

    def test_blank_is_none(self):
        self.assertIsNone(parse_vad_parameters("   "))

    def test_valid_object(self):
        self.assertEqual(
            parse_vad_parameters('{"min_silence_duration_ms": 500, "speech_pad_ms": 400}'),
            {"min_silence_duration_ms": 500, "speech_pad_ms": 400},
        )

    def test_malformed_json_raises(self):
        with self.assertRaises(ValueError):
            parse_vad_parameters("{not json")

    def test_non_object_raises(self):
        with self.assertRaises(ValueError):
            parse_vad_parameters("[1, 2]")


# ---------------------------------------------------------------------------
# Queue semantics (Phase 7 addition): one job at a time, FIFO, /health live
# ---------------------------------------------------------------------------

class _FakeEngine:
    """What the endpoints and the job file read off the engine when the blocking call is
    faked away: a state() dict, and — since [[gpu-job-queue]] — the two things the door asks
    before taking a card-queue ticket. `queue_dir` empty means "no queue configured", so
    these tests exercise the CPU-shaped door and take no tickets, which is what they are
    about; the queue itself has its own suite (test_gpuqueue.py) and the engine's use of it
    is covered in test_engine.py."""

    cfg = types.SimpleNamespace(queue_dir="")

    def state(self):
        return {"mode": "cpu", "hold_min": 0, "card_refused": None, "child": None}

    def wants_card(self):
        return False


class TestQueueSerialization(unittest.TestCase):
    """Endpoint-level test with the model + blocking call faked: two
    concurrent requests must execute strictly one-after-another while
    /health stays responsive and reports busy/queue_depth. This is the
    regression test for the original event-loop bug (a transcription used
    to freeze /health for its whole duration).

    All requests are driven on ONE event loop (httpx.ASGITransport), exactly
    like the single-worker uvicorn in production — asyncio.Lock is loop-bound,
    so a thread-per-request TestClient would test the wrong thing entirely.
    The faked blocking call still runs on the real single-thread executor."""

    def setUp(self):
        import asyncio
        import app.main as m
        self._m = m
        self._saved = (m._engine, m._do_transcribe, m._transcribe_lock, m._inflight)
        self.events = []
        self.started = threading.Event()
        self.release = threading.Event()

        def fake_do_transcribe(tmp_path, transcribe_kwargs, use_word_ts, turn=None):
            self.events.append("start")
            self.started.set()
            self.release.wait(timeout=10)
            self.events.append("end")
            return [], _FakeInfo(), {}

        m._engine = _FakeEngine()  # the door is open; _do_transcribe never touches it
        m._do_transcribe = fake_do_transcribe
        m._transcribe_lock = asyncio.Lock()  # fresh lock, unbound to any prior loop
        m._inflight = 0

    def tearDown(self):
        (self._m._engine, self._m._do_transcribe,
         self._m._transcribe_lock, self._m._inflight) = self._saved

    def test_serialized_with_live_health(self):
        import asyncio
        import httpx  # CI test dep

        m = self._m

        async def scenario():
            transport = httpx.ASGITransport(app=m.app)  # no lifespan -> model stays faked
            async with httpx.AsyncClient(transport=transport, base_url="http://whisper") as client:
                files = {"file": ("a.wav", b"RIFFxxxx")}

                job1 = asyncio.create_task(
                    client.post("/v1/audio/transcriptions", files=files)
                )
                ok = await asyncio.to_thread(self.started.wait, 10)
                self.assertTrue(ok, "job 1 never started")

                # While job 1 blocks in the executor, the loop must serve /health.
                h = await client.get("/health")
                self.assertEqual(h.status_code, 200)
                self.assertTrue(h.json()["busy"])

                # Queue a second request; it must show up in queue_depth and
                # must NOT start while job 1 holds the lock.
                self.started.clear()
                job2 = asyncio.create_task(
                    client.post("/v1/audio/transcriptions", files=files)
                )
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    h = await client.get("/health")
                    if h.json().get("queue_depth") == 1:
                        break
                    await asyncio.sleep(0.05)
                else:
                    self.fail("second request never showed up in queue_depth")
                self.assertEqual(self.events, ["start"])

                # Let job 1 finish; job 2 runs straight through the set gate.
                self.release.set()
                r1 = await job1
                ok = await asyncio.to_thread(self.started.wait, 10)
                self.assertTrue(ok, "job 2 never started")
                r2 = await job2

                self.assertEqual(self.events, ["start", "end", "start", "end"])
                for r in (r1, r2):
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual(r.json(), {"text": ""})

                # Drained: idle again.
                h = (await client.get("/health")).json()
                self.assertFalse(h["busy"])
                self.assertEqual(h["queue_depth"], 0)

        asyncio.run(scenario())


# ---------------------------------------------------------------------------
# Job progress ([[whisper-progress-marker]]): the running job's own facts on
# /health and in the job file — seconds of audio reached against the duration.
# ---------------------------------------------------------------------------

class _FakeSeg:
    def __init__(self, i, start, end):
        self.id, self.start, self.end, self.text = i, start, end, f" seg {i}"
        self.temperature = 0.0
        self.avg_logprob, self.compression_ratio, self.no_speech_prob = -0.2, 1.1, 0.01
        self.words = None


class TestJobProgress(unittest.TestCase):
    def setUp(self):
        import asyncio
        import app.main as m
        self._m = m
        self._saved = (m._engine, m._do_transcribe, m._transcribe_lock, m._inflight,
                       m._job, m._last, m.WHISPER_STATE_FILE, m._state_written_at)
        m._transcribe_lock = asyncio.Lock()
        m._inflight = 0
        m._job = None
        m._last = None
        m.WHISPER_STATE_FILE = ""
        m._state_written_at = 0.0

    def tearDown(self):
        m = self._m
        (m._engine, m._do_transcribe, m._transcribe_lock, m._inflight,
         m._job, m._last, m.WHISPER_STATE_FILE, m._state_written_at) = self._saved

    def test_real_loop_advances_the_job_per_segment(self):
        """The REAL _do_transcribe over the engine's events: ("start") names the device,
        ("info") lands the duration before the first segment, `processed_s` follows each
        segment's end, `segments` is a plain count, ("done") hands back the receipt."""
        m = self._m
        seen = []

        class FakeEngine:
            def state(self):
                return {}

            # `turn`/`on_queue_wait` since [[gpu-job-queue]]: this stub is the events, not
            # the queue — the card queue has its own suite and its own engine tests.
            def transcribe(self, path, kwargs, want_words, turn=None, on_queue_wait=None):
                yield ("start", {"device": "cuda", "compute_type": "float16", "fallback": None})
                yield ("info", {"duration": 12.5, "language": "de"})
                for i, (a, b) in enumerate(((0.0, 3.5), (3.5, 7.2))):
                    seen.append((m._job["duration_s"], m._job["processed_s"], m._job["segments"]))
                    yield ("segment", {"id": i, "start": a, "end": b, "text": f" seg {i}",
                                       "temperature": 0.0, "avg_logprob": -0.2,
                                       "compression_ratio": 1.1, "no_speech_prob": 0.01})
                yield ("done", {"device": "cuda", "vram_kb": 5056460, "aer_delta": 0})

        m._engine = FakeEngine()
        m._job = {"file": "1-dan_0.flac", "size_b": 1, "started": 0, "queued_s": 0.0,
                  "duration_s": None, "processed_s": 0.0, "segments": 0, "language": None,
                  "device": None, "compute_type": None, "fallback": None}
        segments, info, receipt = m._do_transcribe("/nonexistent", {}, False)
        self.assertEqual(len(segments), 2)
        # Before segment 1: duration known, nothing processed. Before segment 2: 3.5 s.
        self.assertEqual(seen, [(12.5, 0.0, 0), (12.5, 3.5, 1)])
        self.assertEqual(m._job["processed_s"], 7.2)
        self.assertEqual(m._job["segments"], 2)
        self.assertEqual(m._job["language"], "de")
        self.assertEqual((m._job["device"], m._job["compute_type"]), ("cuda", "float16"))
        self.assertEqual((info.duration, info.language), (12.5, "de"))
        self.assertEqual(receipt["vram_kb"], 5056460)

    def test_fallback_restart_resets_the_counters(self):
        """A card child dying mid-job re-runs on the CPU: the second ("start") resets
        processed_s/segments so the wall's bar restarts honestly, and names the reason."""
        m = self._m

        class FakeEngine:
            def state(self):
                return {}

            # `turn`/`on_queue_wait` since [[gpu-job-queue]]: this stub is the events, not
            # the queue — the card queue has its own suite and its own engine tests.
            def transcribe(self, path, kwargs, want_words, turn=None, on_queue_wait=None):
                yield ("start", {"device": "cuda", "compute_type": "float16", "fallback": None})
                yield ("info", {"duration": 10.0, "language": "de"})
                yield ("segment", {"id": 0, "start": 0.0, "end": 4.0, "text": " a"})
                yield ("start", {"device": "cpu", "compute_type": "float32",
                                 "fallback": "card refused at 1: job: died"})
                yield ("info", {"duration": 10.0, "language": "de"})
                yield ("segment", {"id": 0, "start": 0.0, "end": 4.0, "text": " a"})
                yield ("segment", {"id": 1, "start": 4.0, "end": 9.0, "text": " b"})
                yield ("done", {"device": "cpu", "fallback": "card refused at 1: job: died"})

        m._engine = FakeEngine()
        m._job = {"file": "x.flac", "processed_s": 0.0, "segments": 0}
        segments, info, receipt = m._do_transcribe("/nonexistent", {}, False)
        self.assertEqual(len(segments), 2)
        self.assertEqual(m._job["device"], "cpu")
        self.assertIn("card refused", m._job["fallback"])
        self.assertEqual(receipt["fallback"], m._job["fallback"])

    def test_finish_job_merges_the_receipt_and_rtf(self):
        m = self._m
        m._job = {"file": "x.flac", "duration_s": 120.0, "processed_s": 120.0}
        m._finish_job(True, 4.0, {"device": "cuda", "vram_kb": "unread", "aer_delta": 2})
        self.assertEqual(m._last["device"], "cuda")
        self.assertEqual(m._last["vram_kb"], "unread")
        self.assertEqual(m._last["rtf"], 30.0)

    def test_health_carries_job_then_last(self):
        """Endpoint-level: /health shows the job mid-run with the caller's filename,
        then `job: null` and a `last` with ok/elapsed once it returns."""
        import asyncio
        import httpx

        m = self._m
        started, release = threading.Event(), threading.Event()

        def fake_do_transcribe(tmp_path, transcribe_kwargs, use_word_ts, turn=None):
            m._job["duration_s"] = 100.0
            m._job["processed_s"] = 25.0
            m._job["segments"] = 3
            started.set()
            release.wait(timeout=10)
            return [], _FakeInfo(), {}

        m._engine = _FakeEngine()
        m._do_transcribe = fake_do_transcribe

        async def scenario():
            transport = httpx.ASGITransport(app=m.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://whisper") as c:
                idle = (await c.get("/health")).json()
                self.assertIsNone(idle["job"])
                self.assertIsNone(idle["last"])

                job = asyncio.create_task(c.post(
                    "/v1/audio/transcriptions",
                    files={"file": ("3-player6_0.flac", b"fLaCxxxx")}))
                self.assertTrue(await asyncio.to_thread(started.wait, 10))
                h = (await c.get("/health")).json()
                self.assertTrue(h["busy"])
                j = h["job"]
                self.assertEqual(j["file"], "3-player6_0.flac")
                self.assertEqual(j["size_b"], 8)
                self.assertEqual((j["duration_s"], j["processed_s"], j["segments"]),
                                 (100.0, 25.0, 3))
                self.assertIsInstance(j["started"], int)

                release.set()
                r = await job
                self.assertEqual(r.status_code, 200)
                h = (await c.get("/health")).json()
                self.assertIsNone(h["job"])
                self.assertEqual(h["last"]["file"], "3-player6_0.flac")
                self.assertTrue(h["last"]["ok"])
                self.assertIn("elapsed_s", h["last"])
                self.assertIn("finished", h["last"])

        asyncio.run(scenario())

    def test_failed_job_still_clears_and_marks_last_not_ok(self):
        m = self._m
        m._job = {"file": "x.wav", "processed_s": 0.0}
        m._finish_job(False, 1.25)
        self.assertIsNone(m._job)
        self.assertFalse(m._last["ok"])
        self.assertEqual(m._last["elapsed_s"], 1.2)

    def test_job_file_is_atomic_throttled_and_idle_on_publish(self):
        import os
        import tempfile

        m = self._m
        with tempfile.TemporaryDirectory() as d:
            m.WHISPER_STATE_FILE = os.path.join(d, "state", "job.json")
            m._publish_state(force=True)
            with open(m.WHISPER_STATE_FILE) as fh:
                data = json.load(fh)
            self.assertEqual(data["schema"], "whisper-job/v1")
            self.assertIsNone(data["job"])
            self.assertIsInstance(data["updated"], int)

            m._job = {"file": "1-dan_0.flac", "processed_s": 3.5, "duration_s": 12.5}
            m._publish_state()                     # throttled: too soon after the forced write
            with open(m.WHISPER_STATE_FILE) as fh:
                self.assertIsNone(json.load(fh)["job"])
            m._state_written_at = 0.0
            m._publish_state()                     # window open: the job lands
            with open(m.WHISPER_STATE_FILE) as fh:
                self.assertEqual(json.load(fh)["job"]["processed_s"], 3.5)
            # tmp + rename: no stray temp files remain beside the state file.
            self.assertEqual(sorted(os.listdir(os.path.dirname(m.WHISPER_STATE_FILE))),
                             ["job.json"])

    def test_unset_state_file_writes_nothing(self):
        m = self._m
        m.WHISPER_STATE_FILE = ""
        m._job = {"file": "a"}
        m._publish_state(force=True)               # must simply not raise

    def test_a_wait_rewrites_the_job_file_on_every_call_and_logs_only_a_change(self):
        """[[gpu-work-on-the-wall]]: the queue re-announces a wait on its heartbeat, and the
        job file has to move with it — the wall's readers call a file that stops moving for
        600 s a whisper that died mid-job. `waiting_since` is the wait's start and is set
        once; the log hears the depth only when it changes."""
        import os
        import tempfile

        m = self._m
        with tempfile.TemporaryDirectory() as d:
            m.WHISPER_STATE_FILE = os.path.join(d, "job.json")
            m._engine = types.SimpleNamespace(state=lambda: {})
            m._job = {"file": "1-dan_0.flac", "processed_s": 0.0}

            def read():
                with open(m.WHISPER_STATE_FILE) as fh:
                    return json.load(fh)["job"]

            with self.assertLogs("whisper-api", level="INFO") as logs:
                m._on_queue_wait(2)
                first = read()
                with open(m.WHISPER_STATE_FILE, "w") as fh:
                    fh.write("{}")                 # prove the heartbeat REWRITES the file
                m._on_queue_wait(2)                # the heartbeat: same depth
                self.assertEqual(read()["card_queue_ahead"], 2)
                m._on_queue_wait(1)                # the job ahead finished
            job = read()
            self.assertTrue(job["waiting_for_card"])
            self.assertEqual(job["card_queue_ahead"], 1)
            self.assertIsInstance(first["waiting_since"], int)
            self.assertEqual(job["waiting_since"], first["waiting_since"],
                             "the wait's own start never moves")
            said = [line for line in logs.output if "card queue" in line]
            self.assertEqual(len(said), 2, said)

    def test_the_work_start_is_written_when_the_wait_ends(self):
        """`started` is when the job reached the pod — before any wait for the card — so a
        wall drawing elapsed decoding time needs the work's own start."""
        m = self._m

        class FakeEngine:
            def state(self):
                return {}

            def transcribe(self, path, kwargs, want_words, turn=None, on_queue_wait=None):
                on_queue_wait(1)
                yield ("start", {"device": "cuda", "compute_type": "float16", "fallback": None})
                yield ("info", {"duration": 5.0, "language": "de"})   # the engine always sends it
                yield ("done", {"device": "cuda"})

        m._engine = FakeEngine()
        m._job = {"file": "x.flac", "processed_s": 0.0, "segments": 0}
        m._do_transcribe("/nonexistent", {}, False)
        self.assertFalse(m._job["waiting_for_card"])
        self.assertIsInstance(m._job["running_since"], int)
        self.assertGreaterEqual(m._job["running_since"], m._job["waiting_since"])


# ---------------------------------------------------------------------------
# The card queue's runtime half ([[gpu-job-queue]])
# ---------------------------------------------------------------------------

class TestCardQueueUnavailableAtTheDoor(unittest.TestCase):
    """A card queue that cannot be reached when a job ARRIVES.

    `gpuqueue.check()` refuses at startup (engine.py), so this is the other half: the
    directory is a bind mount and a bind resolves its source once, so a queue that goes
    away is gone until the container restarts. Unwrapped, `take()` raised through FastAPI
    as a bare 500.

    What must happen is whisper's declared fallback (ADR-0083 §3): the refusal is latched,
    every job from here runs on the CPU, and NO turn reaches the engine — a card job with
    no turn is the single thing the queue exists to prevent. It degrades where the speech
    engine answers 503, and the reason is Daniel's (2026-09-12): *"whisper's output is
    identical"* — the CPU returns the same transcript, Kokoro would return a different
    voice.

    Read back from the consumer: what the engine was handed, not what the door logged.
    """

    def setUp(self):
        import asyncio

        import app.main as m
        self._m = m
        self._saved = (m._engine, m._do_transcribe, m._transcribe_lock, m._inflight,
                       m.gpuqueue.Turn)
        self.refusals = []
        self.turns = []
        recorder = self

        class _CardEngine(_FakeEngine):
            """A card-mode engine as the DOOR sees it: it wants the card, so a ticket is
            taken — which is the precondition for this branch existing at all."""

            cfg = types.SimpleNamespace(queue_dir="/var/lib/gpu-queue")

            def wants_card(self):
                return True

            def refuse_card(self, reason):
                recorder.refusals.append(reason)

        class _DeadTurn:
            def __init__(self, *a, **kw):
                pass

            def take(self):
                raise m.gpuqueue.QueueUnavailable(
                    "/var/lib/gpu-queue/seq: [Errno 2] No such file or directory")

        def fake_do_transcribe(tmp_path, transcribe_kwargs, use_word_ts, turn=None):
            recorder.turns.append(turn)
            return [], _FakeInfo(), {}

        m._engine = _CardEngine()
        m._do_transcribe = fake_do_transcribe
        m._transcribe_lock = asyncio.Lock()        # fresh: a Lock binds to the loop
        m._inflight = 0
        m.gpuqueue.Turn = _DeadTurn

    def tearDown(self):
        (self._m._engine, self._m._do_transcribe, self._m._transcribe_lock,
         self._m._inflight, self._m.gpuqueue.Turn) = self._saved

    def test_the_job_runs_and_the_engine_gets_no_turn(self):
        import asyncio

        import httpx  # CI test dep

        m = self._m

        async def scenario():
            transport = httpx.ASGITransport(app=m.app)   # no lifespan -> stubs stand
            async with httpx.AsyncClient(transport=transport,
                                         base_url="http://whisper") as client:
                return await client.post("/v1/audio/transcriptions",
                                         files={"file": ("a.wav", b"RIFFxxxx")})

        r = asyncio.run(scenario())
        self.assertEqual(r.status_code, 200)         # the transcript still happens
        self.assertEqual(r.json(), {"text": ""})
        self.assertEqual(len(self.refusals), 1)      # latched exactly once, by name
        self.assertIn("card queue unavailable", self.refusals[0])
        self.assertIn("No such file", self.refusals[0])
        self.assertEqual(self.turns, [None])         # never a card job without a turn


if __name__ == "__main__":
    unittest.main()
