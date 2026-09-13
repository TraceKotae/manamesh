"""The door's refusal branches — the statuses, not the render.

WHY THIS FILE EXISTS. Every refusal this engine makes reaches the portal as an HTTP
status, and a refusal with the wrong status is worse than no refusal at all: it was a
bare 500 twice already, once because a header could not carry an em dash and once
because `Turn.take()` was unwrapped. Both are branches, so both are fired here rather
than reasoned about.

The model is never loaded. `_engine` is a stub whose `speak` raises, `_cfg` is a
namespace, and the queue's `Turn` is replaced by one that cannot take a ticket — so what
runs is the door and nothing else. Requests go through httpx.ASGITransport on one event
loop, the production shape (uvicorn --workers 1), and `_lock` is replaced per test
because an asyncio.Lock binds to the loop that first uses it.
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import types
import unittest

from engine import gpuqueue
from engine import main as m
from engine import supervisor as sup


def _post(body: dict):
    """One POST /v1/audio/speech against the ASGI app, on its own loop."""
    import httpx

    async def scenario():
        transport = httpx.ASGITransport(app=m.app)     # no lifespan -> the stubs stand
        async with httpx.AsyncClient(transport=transport, base_url="http://tts") as client:
            return await client.post("/v1/audio/speech", json=body)

    return asyncio.run(scenario())


class _DoorTest(unittest.TestCase):
    """The module globals the door reads, saved and restored around each test."""

    queue_dir = "/var/lib/gpu-queue"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._saved = (m._engine, m._cfg, m._lock, m._inflight, m._job, m._last,
                       gpuqueue.Turn)
        # state_file empty -> _publish_state returns before touching the disk.
        m._cfg = types.SimpleNamespace(queue_dir=self.queue_dir, out_dir=self.tmp,
                                      state_file="")
        m._lock = asyncio.Lock()
        m._inflight = 0
        m._job = None
        m._last = None

    def tearDown(self):
        (m._engine, m._cfg, m._lock, m._inflight, m._job, m._last,
         gpuqueue.Turn) = self._saved


class TestCardQueueUnavailable(_DoorTest):
    """The runtime half of the card queue's guard ([[gpu-job-queue]]).

    `check()` refuses at STARTUP (supervisor.py); a queue that goes away later surfaces
    at `take()`, and the directory is a bind — a bind resolves its source once, so this
    is permanent for the life of the container, not a blip. The caller must be told with
    a status it can act on: unwrapped, take() raised through FastAPI as a bare 500.
    """

    def setUp(self):
        super().setUp()
        m._engine = types.SimpleNamespace(
            speak=lambda *a, **kw: self.fail("the render must not start"))

        class _DeadTurn:
            def __init__(self, *a, **kw):
                pass

            def take(self):
                raise gpuqueue.QueueUnavailable(
                    "/var/lib/gpu-queue/seq: [Errno 2] No such file or directory")

        gpuqueue.Turn = _DeadTurn

    def test_answers_503_and_names_the_queue(self):
        r = _post({"input": "Guten Morgen.", "voice": "pick_de_prose_04"})
        self.assertEqual(r.status_code, 503)
        self.assertIn("card queue unavailable", r.json()["error"])
        self.assertIn("No such file", r.json()["error"])

    def test_the_refusal_header_is_latin_1_safe(self):
        r = _post({"input": "Guten Morgen."})
        self.assertIn("card queue", r.headers["X-TTS-Engine-Refused"])
        r.headers["X-TTS-Engine-Refused"].encode("latin-1")   # what starlette will do

    def test_no_queue_configured_skips_the_ticket_entirely(self):
        """A pod with no GPU_QUEUE_DIR never constructs a Turn — so the dead one above
        cannot be why this reaches the render. Without this, the 503 test would pass for
        an engine that had stopped taking tickets at all."""
        m._cfg.queue_dir = ""
        m._engine = types.SimpleNamespace(
            speak=lambda *a, **kw: (_ for _ in ()).throw(sup.CardRefused("reached")))
        r = _post({"input": "Guten Morgen."})
        self.assertEqual(r.status_code, 503)
        self.assertIn("card refused: reached", r.json()["error"])


class TestCardRefusedCarriesNoFallback(_DoorTest):
    """ADR-0085 §5, amended 2026-09-12 (Daniel): the automatic Kokoro re-run is withdrawn
    and a card refusal FAILS the job — ADR-0083 §3's own default. So this body must not
    advertise `fallback`, because nothing honours it any more; the portal reads the 503
    and the reason, and Kokoro is reached by an explicit `model: kokoro` resubmit."""

    def setUp(self):
        super().setUp()
        m._cfg.queue_dir = ""       # not what this test is about
        m._engine = types.SimpleNamespace(
            speak=lambda *a, **kw: (_ for _ in ()).throw(
                sup.CardRefused("load: hipErrorNoDevice — the card would not open")))

    def test_503_with_the_reason_and_no_fallback_field(self):
        r = _post({"input": "Guten Morgen."})
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("fallback", r.json())
        self.assertIn("hipErrorNoDevice", r.json()["error"])
        # The em-dash lesson: the reason reaches the header as ASCII or not at all.
        r.headers["X-TTS-Engine-Refused"].encode("latin-1")


class TestFormatRefusal(_DoorTest):
    """wav only, by decision (ADR-0085 §5) — the image carries no ffmpeg and the PORTAL
    transcodes. A 400 here is the caller's error and must never look like a card fault:
    after the amendment above, a 503 is what fails a job loudly and a 400 is what tells
    a client it asked wrongly."""

    def setUp(self):
        super().setUp()
        m._cfg.queue_dir = ""
        m._engine = types.SimpleNamespace(
            speak=lambda *a, **kw: self.fail("the render must not start"))

    def test_opus_is_refused_400_before_any_ticket(self):
        r = _post({"input": "Guten Morgen.", "response_format": "opus"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("wav only", r.json()["error"])

    def test_empty_input_is_400(self):
        r = _post({"input": "   "})
        self.assertEqual(r.status_code, 400)


class TestTheProgressFileSaysWhatTheRenderIsDoing(_DoorTest):
    """[[gpu-work-on-the-wall]]: the wall and the lane alarm both read this file, so a wait,
    a model load and a render have to be three different things in it — and a wait has to
    keep moving the file, because its readers call a file that stops for 600 s a dead
    engine."""

    def setUp(self):
        super().setUp()
        self.state = os.path.join(self.tmp, "engine.json")
        m._cfg = types.SimpleNamespace(queue_dir="", out_dir=self.tmp, state_file=self.state)
        m._engine = types.SimpleNamespace(state=lambda: {})
        m._job = {"voice": "boson_mabel", "chars": 1200, "chunk": 0, "chunks": None,
                  "audio_s": 0.0, "started": 1}
        self._written_at = m._state_written_at
        self.addCleanup(setattr, m, "_state_written_at", self._written_at)

    def read(self):
        with open(self.state) as fh:
            return json.load(fh)["job"]

    def test_a_wait_rewrites_the_file_on_every_call_and_logs_only_a_change(self):
        with self.assertLogs("tts-engine", level="INFO") as logs:
            m._on_queue_wait(2)
            first = self.read()
            with open(self.state, "w") as fh:
                fh.write("{}")                     # prove the heartbeat REWRITES the file
            m._on_queue_wait(2)                    # the heartbeat: same depth
            self.assertEqual(self.read()["card_queue_ahead"], 2)
            m._on_queue_wait(1)
        job = self.read()
        self.assertTrue(job["waiting_for_card"])
        self.assertEqual(job["card_queue_ahead"], 1)
        self.assertEqual(job["waiting_since"], first["waiting_since"],
                         "the wait's own start never moves — the lane alarm's bound reads it")
        said = [line for line in logs.output if "card queue" in line]
        self.assertEqual(len(said), 2, said)

    def test_the_load_is_written_the_moment_the_turn_is_ours(self):
        """Before this write the file said `waiting_for_card: true` through the whole model
        load, so a job holding the card was drawn as a job waiting for it."""
        seen = {}

        def speak(text, voice, out_path, turn=None, on_queue_wait=None):
            on_queue_wait(1)
            yield ("start", {"pid": 4242})
            seen["at_start"] = self.read()         # what a reader sees during the load
            yield ("done", {"device": "card"})

        m._engine = types.SimpleNamespace(state=lambda: {}, speak=speak)
        m._do_speak("Guten Morgen.", "boson_mabel", os.path.join(self.tmp, "x.wav"))
        job = seen["at_start"]
        self.assertFalse(job["waiting_for_card"])
        self.assertEqual(job["pid"], 4242)
        self.assertIsInstance(job["running_since"], int)
        self.assertGreaterEqual(job["running_since"], job["waiting_since"])


if __name__ == "__main__":      # pragma: no cover
    unittest.main()
