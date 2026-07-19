"""Unit tests for the claude-api service.

Hermetic: the claude CLI subprocess and the usage endpoint are faked — no
network, no token, no real model. Covers the floor policy (the P0 gate's
below-floor rejection), the CLI invocation shape (prompt on stdin, never
argv), result parsing, the whisper-pattern FIFO queue, and the usage gate's
hold/fail-open behavior.
"""

import asyncio
import json
import threading
import time
import unittest

import app.main as m
import app.usage as usage
from app.main import (
    ClaudeError,
    _build_cmd,
    check_policy,
    model_used,
    resolve_model,
)


def cli_result(text="hello", model="claude-opus-4-8", **extra):
    """A result dict shaped like `claude -p --output-format json` output."""
    out = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": text,
        "session_id": "00000000-0000-0000-0000-000000000000",
        "usage": {"input_tokens": 10, "output_tokens": 5},
        "modelUsage": {model: {"inputTokens": 10, "outputTokens": 5}},
        "_elapsed_s": 0.1,
    }
    out.update(extra)
    return out


# ---------------------------------------------------------------------------
# Model aliases + the floor policy
# ---------------------------------------------------------------------------

class TestResolveModel(unittest.TestCase):
    def test_alias_opus(self):
        self.assertEqual(resolve_model("opus"), "claude-opus-4-8")

    def test_alias_sonnet(self):
        self.assertEqual(resolve_model("sonnet"), "claude-sonnet-4-6")

    def test_alias_case_insensitive(self):
        self.assertEqual(resolve_model("Opus"), "claude-opus-4-8")

    def test_canonical_passthrough(self):
        self.assertEqual(resolve_model("claude-opus-4-8"), "claude-opus-4-8")

    def test_unknown_passthrough(self):
        self.assertEqual(resolve_model("gpt-4"), "gpt-4")


class TestCheckPolicy(unittest.TestCase):
    def test_opus_any_effort(self):
        for effort in ("low", "medium", "high", "max"):
            self.assertIsNone(check_policy("claude-opus-4-8", effort))

    def test_sonnet_high_and_max_ok(self):
        self.assertIsNone(check_policy("claude-sonnet-4-6", "high"))
        self.assertIsNone(check_policy("claude-sonnet-4-6", "max"))

    def test_sonnet_below_floor_rejected(self):
        self.assertIsNotNone(check_policy("claude-sonnet-4-6", "low"))
        self.assertIsNotNone(check_policy("claude-sonnet-4-6", "medium"))

    def test_unknown_model_rejected(self):
        self.assertIsNotNone(check_policy("claude-haiku-4-5", "max"))
        self.assertIsNotNone(check_policy("gpt-4", "high"))

    def test_unknown_effort_rejected(self):
        self.assertIsNotNone(check_policy("claude-opus-4-8", "ultra"))


# ---------------------------------------------------------------------------
# CLI invocation shape
# ---------------------------------------------------------------------------

class TestBuildCmd(unittest.TestCase):
    def test_flags_present(self):
        cmd = _build_cmd("claude-opus-4-8", "max")
        self.assertIn("-p", cmd)
        self.assertIn("--output-format", cmd)
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "json")
        self.assertEqual(cmd[cmd.index("--model") + 1], "claude-opus-4-8")
        self.assertEqual(cmd[cmd.index("--effort") + 1], "max")
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "bypassPermissions")

    def test_prompt_never_in_argv(self):
        # The prompt travels on STDIN — transcripts exceed ARG_MAX as an arg.
        cmd = _build_cmd("claude-sonnet-4-6", "high")
        joined = " ".join(cmd)
        self.assertNotIn("Reply", joined)
        self.assertEqual(len(cmd), 10)  # fixed flag set, nothing variable but model/effort


# ---------------------------------------------------------------------------
# Result metadata parsing
# ---------------------------------------------------------------------------

class TestModelUsed(unittest.TestCase):
    def test_requested_model_preferred(self):
        result = cli_result(model="claude-opus-4-8")
        result["modelUsage"]["claude-haiku-4-5"] = {"outputTokens": 999}
        self.assertEqual(model_used(result, "claude-opus-4-8"), "claude-opus-4-8")

    def test_dated_id_matches_prefix(self):
        result = cli_result(model="claude-opus-4-8-20260101")
        self.assertEqual(model_used(result, "claude-opus-4-8"), "claude-opus-4-8-20260101")

    def test_heaviest_fallback(self):
        result = cli_result(model="claude-x")
        result["modelUsage"]["claude-y"] = {"outputTokens": 999}
        self.assertEqual(model_used(result, "claude-z"), "claude-y")

    def test_model_field_fallback(self):
        self.assertEqual(
            model_used({"model": "claude-q", "modelUsage": {}}, "claude-z"),
            "claude-q",
        )


# ---------------------------------------------------------------------------
# Endpoint behavior (CLI faked; one event loop via httpx.ASGITransport — the
# asyncio.Lock is loop-bound, exactly like single-worker uvicorn in prod)
# ---------------------------------------------------------------------------

class EndpointBase(unittest.TestCase):
    def setUp(self):
        self._saved = (m._run_claude, m._generate_lock, m._inflight, usage._fetch)
        m._generate_lock = asyncio.Lock()
        m._inflight = 0

        async def no_window(*a, **k):
            return None  # usage gate fail-open in tests

        usage._fetch = no_window

    def tearDown(self):
        (m._run_claude, m._generate_lock, m._inflight, usage._fetch) = self._saved

    def post(self, payload, fake=None):
        import httpx

        if fake is not None:
            m._run_claude = fake

        async def scenario():
            transport = httpx.ASGITransport(app=m.app)  # no lifespan -> no selftest
            async with httpx.AsyncClient(transport=transport, base_url="http://claude") as client:
                return await client.post("/v1/generate", json=payload)

        return asyncio.run(scenario())


class TestGenerateEndpoint(EndpointBase):
    def test_success_path(self):
        def fake(prompt, model, effort, timeout):
            self.assertEqual(prompt, "Reply with exactly: ok")
            self.assertEqual(model, "claude-opus-4-8")
            self.assertEqual(effort, "max")
            return cli_result(text="ok")

        r = self.post({"prompt": "Reply with exactly: ok", "model": "opus", "effort": "max"}, fake)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["text"], "ok")
        self.assertEqual(body["model"], "claude-opus-4-8")
        self.assertIn("session_id", body)

    def test_below_floor_400(self):
        r = self.post({"prompt": "x", "model": "sonnet", "effort": "low"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("floor", r.json()["error"])

    def test_unknown_model_400(self):
        r = self.post({"prompt": "x", "model": "claude-haiku-4-5", "effort": "max"})
        self.assertEqual(r.status_code, 400)

    def test_empty_prompt_400(self):
        r = self.post({"prompt": "   "})
        self.assertEqual(r.status_code, 400)

    def test_limit_error_503_with_detail(self):
        def fake(prompt, model, effort, timeout):
            raise ClaudeError(503, "claude usage window: 5-hour limit reached, resets 3pm")

        r = self.post({"prompt": "x"}, fake)
        self.assertEqual(r.status_code, 503)
        self.assertIn("resets 3pm", r.json()["error"])

    def test_cli_failure_502(self):
        def fake(prompt, model, effort, timeout):
            raise ClaudeError(502, "claude CLI exit 1: boom")

        r = self.post({"prompt": "x"}, fake)
        self.assertEqual(r.status_code, 502)

    def test_default_model_and_effort(self):
        seen = {}

        def fake(prompt, model, effort, timeout):
            seen.update(model=model, effort=effort)
            return cli_result()

        r = self.post({"prompt": "x"}, fake)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(seen["model"], "claude-opus-4-8")
        self.assertEqual(seen["effort"], "max")


# ---------------------------------------------------------------------------
# Queue semantics: one job at a time, FIFO, /health live (the whisper oracle)
# ---------------------------------------------------------------------------

class TestQueueSerialization(EndpointBase):
    def test_serialized_with_live_health(self):
        import httpx

        events = []
        started = threading.Event()
        release = threading.Event()

        def fake(prompt, model, effort, timeout):
            events.append("start")
            started.set()
            release.wait(timeout=10)
            events.append("end")
            return cli_result()

        m._run_claude = fake

        async def scenario():
            transport = httpx.ASGITransport(app=m.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://claude") as client:
                payload = {"prompt": "x"}
                job1 = asyncio.create_task(client.post("/v1/generate", json=payload))
                ok = await asyncio.to_thread(started.wait, 10)
                self.assertTrue(ok, "job 1 never started")

                h = await client.get("/health")
                self.assertEqual(h.status_code, 200)
                self.assertTrue(h.json()["busy"])

                started.clear()
                job2 = asyncio.create_task(client.post("/v1/generate", json=payload))
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    h = await client.get("/health")
                    if h.json().get("queue_depth") == 1:
                        break
                    await asyncio.sleep(0.05)
                else:
                    self.fail("second request never showed up in queue_depth")
                self.assertEqual(events, ["start"])

                release.set()
                r1 = await job1
                ok = await asyncio.to_thread(started.wait, 10)
                self.assertTrue(ok, "job 2 never started")
                r2 = await job2

                self.assertEqual(events, ["start", "end", "start", "end"])
                for r in (r1, r2):
                    self.assertEqual(r.status_code, 200)

                h = (await client.get("/health")).json()
                self.assertFalse(h["busy"])
                self.assertEqual(h["queue_depth"], 0)
                self.assertIn("window", h)
                self.assertIn("selftest", h)

        asyncio.run(scenario())


# ---------------------------------------------------------------------------
# The periodic selftest — /health.selftest must be a CURRENT verdict
# ---------------------------------------------------------------------------

class TestSelftest(unittest.TestCase):
    def setUp(self):
        self._saved = (m._run_claude, m._generate_lock, dict(m._selftest))
        m._generate_lock = asyncio.Lock()

    def tearDown(self):
        m._run_claude, m._generate_lock, saved = self._saved
        m._selftest.clear()
        m._selftest.update(saved)

    def _run(self, fake):
        m._run_claude = fake
        asyncio.run(m._run_selftest())
        return m._selftest

    def test_pass_records_model_and_timestamp(self):
        st = self._run(lambda *a: cli_result(text="ok"))
        self.assertEqual(st["status"], "pass")
        self.assertTrue(st["model"].startswith("claude-opus-4-8"))
        self.assertIsNotNone(st["checked_at"])

    def test_window_exhaustion_is_limited_not_fail(self):
        """A 503 limit error PROVES the credential authenticated — paging
        "Claude is down" for it would recreate the confusion this work fixes."""
        def fake(*a):
            raise m.ClaudeError(503, "claude usage window: 5-hour limit reached, resets 18:00")

        st = self._run(fake)
        self.assertEqual(st["status"], "limited")
        self.assertIn("resets", st["detail"])

    def test_real_failure_is_fail(self):
        def fake(*a):
            raise m.ClaudeError(502, "claude CLI exit 1: invalid API key")

        self.assertEqual(self._run(fake)["status"], "fail")

    def test_wrong_model_is_fail(self):
        st = self._run(lambda *a: cli_result(model="claude-sonnet-4-6"))
        self.assertEqual(st["status"], "fail")

    def test_unexpected_exception_never_escapes(self):
        def fake(*a):
            raise RuntimeError("boom")

        self.assertEqual(self._run(fake)["status"], "fail")   # recorded, not raised

    def test_timestamp_is_stamped_on_every_outcome(self):
        """Without this the age check silently breaks on the failure paths."""
        for fake in (lambda *a: cli_result(text="ok"),
                     lambda *a: (_ for _ in ()).throw(m.ClaudeError(502, "x")),
                     lambda *a: (_ for _ in ()).throw(RuntimeError("x"))):
            m._selftest.clear()
            self.assertIsNotNone(self._run(fake).get("checked_at"))

    def test_report_exposes_age_so_a_stale_verdict_is_detectable(self):
        """The whole point: a frozen loop must not keep reading `pass`."""
        m._selftest.clear()
        m._selftest.update({"status": "pass", "checked_at": time.time() - 3600})
        report = m._selftest_report()
        self.assertEqual(report["status"], "pass")
        self.assertGreaterEqual(report["age_s"], 3600)

    def test_report_age_is_none_before_the_first_run(self):
        m._selftest.clear()
        m._selftest.update({"status": "pending"})
        self.assertIsNone(m._selftest_report()["age_s"])

    def test_loop_reruns_the_verdict(self):
        """THE change: startup-only left /health.selftest a fossil. Assert the
        loop actually comes back around instead of running once."""
        runs = []

        async def scenario():
            saved = (m._run_selftest, m.SELFTEST_INTERVAL)

            async def counting():
                runs.append(1)
                if len(runs) == 3:
                    raise asyncio.CancelledError   # stop the otherwise-infinite loop

            m._run_selftest, m.SELFTEST_INTERVAL = counting, 0
            try:
                with self.assertRaises(asyncio.CancelledError):
                    await m._selftest_loop()
            finally:
                m._run_selftest, m.SELFTEST_INTERVAL = saved

        asyncio.run(scenario())
        self.assertEqual(len(runs), 3)


# ---------------------------------------------------------------------------
# The usage gate
# ---------------------------------------------------------------------------

class TestUsageGate(unittest.TestCase):
    def setUp(self):
        self._saved = (usage._fetch, usage.HOLD_POLL, usage.MAX_WAIT, dict(usage._state))

    def tearDown(self):
        usage._fetch, usage.HOLD_POLL, usage.MAX_WAIT, state = self._saved
        usage._state.clear()
        usage._state.update(state)

    def test_fail_open_when_unreadable(self):
        async def fetch_none():
            return None

        usage._fetch = fetch_none
        asyncio.run(usage.hold_until_clear())  # returns immediately
        self.assertEqual(usage.snapshot()["gate"], "fail-open")

    def test_proceeds_below_threshold(self):
        async def fetch_ok():
            return {"utilization": 10.0, "resets_at": "soon"}

        usage._fetch = fetch_ok
        asyncio.run(usage.hold_until_clear())
        snap = usage.snapshot()
        self.assertEqual(snap["gate"], "ok")
        self.assertEqual(snap["utilization"], 10.0)

    def test_holds_until_window_clears(self):
        readings = [95.0, 95.0, 10.0]

        async def fetch_seq():
            return {"utilization": readings.pop(0), "resets_at": "later"}

        usage._fetch = fetch_seq
        usage.HOLD_POLL = 0.01
        t0 = time.monotonic()
        asyncio.run(usage.hold_until_clear())
        self.assertEqual(readings, [])  # consumed all three reads
        self.assertLess(time.monotonic() - t0, 5)
        self.assertEqual(usage.snapshot()["gate"], "ok")

    def test_max_wait_proceeds(self):
        async def fetch_full():
            return {"utilization": 100.0, "resets_at": "later"}

        usage._fetch = fetch_full
        usage.HOLD_POLL = 0.01
        usage.MAX_WAIT = 0.0  # exceed immediately
        asyncio.run(usage.hold_until_clear())  # must return, not hang
        self.assertEqual(usage.snapshot()["gate"], "exhausted")

    def test_no_token_is_fail_open(self):
        import os
        saved = os.environ.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
        try:
            result = asyncio.run(usage._fetch())
            self.assertIsNone(result)
        finally:
            if saved is not None:
                os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = saved


# ---------------------------------------------------------------------------
# _run_claude parsing (subprocess faked at the subprocess.run boundary)
# ---------------------------------------------------------------------------

class TestRunClaude(unittest.TestCase):
    class FakeProc:
        def __init__(self, returncode=0, stdout="", stderr=""):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def setUp(self):
        import subprocess
        self._saved_run = subprocess.run
        self._subprocess = subprocess

    def tearDown(self):
        self._subprocess.run = self._saved_run

    def test_parses_json_and_stdin(self):
        seen = {}

        def fake_run(cmd, **kwargs):
            seen["input"] = kwargs.get("input")
            seen["cmd"] = cmd
            return self.FakeProc(stdout=json.dumps(cli_result(text="hi")))

        self._subprocess.run = fake_run
        result = m._run_claude("the prompt", "claude-opus-4-8", "max", 60)
        self.assertEqual(result["result"], "hi")
        self.assertEqual(seen["input"], "the prompt")
        self.assertNotIn("the prompt", seen["cmd"])

    def test_limit_error_maps_503(self):
        def fake_run(cmd, **kwargs):
            return self.FakeProc(returncode=1, stderr="Claude AI usage limit reached|1750000000")

        self._subprocess.run = fake_run
        with self.assertRaises(ClaudeError) as ctx:
            m._run_claude("x", "claude-opus-4-8", "max", 60)
        self.assertEqual(ctx.exception.status, 503)
        self.assertIn("limit", ctx.exception.message)

    def test_nonjson_output_502(self):
        def fake_run(cmd, **kwargs):
            return self.FakeProc(stdout="not json at all")

        self._subprocess.run = fake_run
        with self.assertRaises(ClaudeError) as ctx:
            m._run_claude("x", "claude-opus-4-8", "max", 60)
        self.assertEqual(ctx.exception.status, 502)

    def test_is_error_result_502(self):
        def fake_run(cmd, **kwargs):
            return self.FakeProc(stdout=json.dumps(cli_result(is_error=True)))

        self._subprocess.run = fake_run
        with self.assertRaises(ClaudeError) as ctx:
            m._run_claude("x", "claude-opus-4-8", "max", 60)
        self.assertEqual(ctx.exception.status, 502)


if __name__ == "__main__":
    unittest.main()
