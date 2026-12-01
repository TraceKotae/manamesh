"""Hermetic tests for the claude-usage meter — NO network, NO CLI, NO real creds.

``usage.fetch_raw`` / ``cli_refresh`` / ``read_access_token`` / ``requests.get`` are
monkeypatched, and ``subprocess.run`` where ``cli_refresh`` itself is tested. SAMPLE is the real ``/api/oauth/usage`` shape captured live
2026-07-21 (post-Fable): the flat per-model keys are null and Fable reports only
as the ``weekly_scoped`` entry in ``limits`` (ADR-0050).

Where a read that cannot reach Anthropic is tested, the read is real: its host is
``UNRESOLVABLE``, a name no resolver answers, and the endpoint that answers once
it can is ``sample_server`` on the loopback — no network either way.
"""
import http.server
import json
import logging
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main as M
from app import usage as U

SAMPLE = {
    "five_hour": {"utilization": 2.0, "resets_at": "2026-06-18T17:50:00+00:00"},
    "seven_day": {"utilization": 8.0, "resets_at": "2026-06-22T17:00:00+00:00"},
    "seven_day_opus": None,
    "seven_day_sonnet": {"utilization": 0.0, "resets_at": "2026-06-22T17:00:00+00:00"},
    "extra_usage": {
        "is_enabled": True, "monthly_limit": 5000, "used_credits": 488.0,
        "utilization": 9.76, "currency": "EUR",
    },
    "limits": [
        {"kind": "session", "group": "session", "percent": 2,
         "resets_at": "2026-06-18T17:50:00+00:00", "scope": None, "is_active": False},
        {"kind": "weekly_all", "group": "weekly", "percent": 8,
         "resets_at": "2026-06-22T17:00:00+00:00", "scope": None, "is_active": False},
        {"kind": "weekly_scoped", "group": "weekly", "percent": 19,
         "resets_at": "2026-06-22T17:00:00+00:00",
         "scope": {"model": {"id": None, "display_name": "Fable"}, "surface": None},
         "is_active": True},
    ],
    "spend": {"percent": 10},
}

# The 2026-11-30 start's own failure, a name lookup that finds nothing, with no network: the
# `.invalid` top-level name is reserved never to resolve (RFC 6761), and the gate's sandbox has no
# resolver to ask anyway.
UNRESOLVABLE = "https://api.anthropic.invalid/api/oauth/usage"
PRESENT = {"refresh_token": "present", "written_at": None}


@pytest.fixture
def sample_server():
    """Anthropic's usage endpoint as it answers once it can be reached: SAMPLE, on the loopback."""
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            body = json.dumps(SAMPLE).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield SimpleNamespace(url=f"http://127.0.0.1:{srv.server_port}/api/oauth/usage", hits=hits)
    finally:
        srv.shutdown()
        srv.server_close()


class TestNormalize:
    def test_flat_windows_and_passthrough(self):
        out = U.normalize(SAMPLE)
        assert out["five_hour"]["utilization"] == 2.0
        assert out["seven_day"]["utilization"] == 8.0
        assert out["seven_day_opus"] is None
        assert out["seven_day_sonnet"]["utilization"] == 0.0
        assert out["extra_usage"]["utilization"] == 9.76
        assert out["raw_limits"] == SAMPLE["limits"]
        assert out["spend"] == SAMPLE["spend"]

    def test_extra_usage_skipped_when_disabled(self):
        assert "extra_usage" not in U.normalize({"extra_usage": {"is_enabled": False}})

    def test_fable_from_scoped_weekly_limit(self):
        # The live 2026-07-21 shape: no flat key, only the limits[] entry.
        out = U.normalize(SAMPLE)
        assert out["seven_day_fable"] == {
            "utilization": 19.0, "resets_at": "2026-06-22T17:00:00+00:00",
        }

    def test_fable_flat_key_takes_precedence(self):
        d = {**SAMPLE, "seven_day_fable": {
            "utilization": 42.0, "resets_at": "2026-06-23T00:00:00+00:00"}}
        assert U.normalize(d)["seven_day_fable"]["utilization"] == 42.0

    def test_fable_matched_by_model_id(self):
        # Today scope.model.id is null; accept it if Anthropic fills it in.
        d = {**SAMPLE, "limits": [
            {"kind": "weekly_scoped", "percent": 33, "resets_at": "r",
             "scope": {"model": {"id": "claude-fable-5", "display_name": None}}},
        ]}
        assert U.normalize(d)["seven_day_fable"]["utilization"] == 33.0

    def test_fable_absent_is_none(self):
        # A scoped weekly for some OTHER model must not be read as Fable.
        d = {**SAMPLE, "limits": [
            {"kind": "weekly_all", "percent": 8},
            {"kind": "weekly_scoped", "percent": 50,
             "scope": {"model": {"id": None, "display_name": "Sonnet"}}},
        ]}
        assert U.normalize(d)["seven_day_fable"] is None
        assert U.normalize({**SAMPLE, "limits": []})["seven_day_fable"] is None


class TestUsageCache:
    def test_ok(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        c = U.UsageCache()
        b = c.refresh()
        assert b["ok"] is True and b["stale"] is False
        assert b["five_hour"]["utilization"] == 2.0
        assert c.healthy() is True

    def test_auth_dead_on_401(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (401, None))
        c = U.UsageCache()
        b = c.refresh()
        assert b["ok"] is False and b["error"] == "reauth_required"
        assert c.healthy() is False

    def test_no_credential(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (U.NO_CREDENTIAL, None))
        c = U.UsageCache()
        assert c.refresh()["error"] == "no_credential"
        assert c.healthy() is False

    def test_transient_serves_last_good(self, monkeypatch):
        c = U.UsageCache()
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        c.refresh()
        c._fetched_at = 0  # force the cache stale so the next refresh actually fetches
        monkeypatch.setattr(U, "fetch_raw", lambda: (500, None))
        b = c.refresh()
        assert b["ok"] is True and b["stale"] is True       # last-good still served
        assert b["five_hour"]["utilization"] == 2.0
        assert b["error"] == "http_500"
        assert c.healthy() is True                          # a transient blip is not dead

    def test_cache_ttl_collapses_bursts(self, monkeypatch):
        calls = {"n": 0}

        def f():
            calls["n"] += 1
            return (200, SAMPLE)

        monkeypatch.setattr(U, "fetch_raw", f)
        c = U.UsageCache()
        c.get()
        c.get()
        assert calls["n"] == 1   # second call within TTL is served from cache


class TestCredentialState:
    """`credential_state` reports the on-disk fingerprint, never the secret."""

    def _write(self, tmp_path, monkeypatch, oauth):
        p = tmp_path / ".credentials.json"
        p.write_text(json.dumps({"claudeAiOauth": oauth}))
        monkeypatch.setattr(U, "CREDENTIALS_PATH", p)
        return p

    def test_present(self, tmp_path, monkeypatch):
        self._write(tmp_path, monkeypatch, {"refreshToken": "x" * 108})
        s = U.credential_state()
        assert s["refresh_token"] == "present" and s["written_at"].endswith("Z")

    def test_blank_is_the_2026_07_18_signature(self, tmp_path, monkeypatch):
        # The real failure: the CLI rewrote the credential with an EMPTY refresh
        # token, so no refresh could ever succeed again.
        self._write(tmp_path, monkeypatch, {"refreshToken": "", "accessToken": "a"})
        assert U.credential_state()["refresh_token"] == "blank"

    def test_unreadable_when_absent(self, tmp_path, monkeypatch):
        monkeypatch.setattr(U, "CREDENTIALS_PATH", tmp_path / "nope.json")
        s = U.credential_state()
        assert s["refresh_token"] == "unreadable" and s["written_at"] is None

    def test_never_returns_the_token(self, tmp_path, monkeypatch):
        secret = "super-secret-refresh-token"
        self._write(tmp_path, monkeypatch, {"refreshToken": secret})
        assert secret not in json.dumps(U.credential_state())


class TestHealthVerdict:
    def test_ok(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        monkeypatch.setattr(U, "credential_state", lambda: {"refresh_token": "present", "written_at": None})
        c = U.UsageCache()
        c.refresh()
        h = c.health()
        assert h["status"] == "ok" and h["since"] is None and h["for_s"] is None

    def test_dead_reports_when_and_how_long(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (401, None))
        monkeypatch.setattr(U, "credential_state", lambda: {"refresh_token": "present", "written_at": None})
        c = U.UsageCache()
        monkeypatch.setattr(U.time, "time", lambda: 1000.0)
        c.refresh()
        monkeypatch.setattr(U.time, "time", lambda: 1600.0)
        h = c.health()
        assert h["status"] == "reauth_required"
        assert h["since"] == "1970-01-01T00:16:40Z"   # stamped at the FIRST failure
        assert h["for_s"] == 600

    def test_repeated_failures_do_not_reset_the_clock(self, monkeypatch):
        """The regression this whole change exists to prevent: re-stamping on
        every failed poll would make `since` always ~now, hiding the age."""
        monkeypatch.setattr(U, "fetch_raw", lambda: (401, None))
        monkeypatch.setattr(U, "credential_state", lambda: {"refresh_token": "present", "written_at": None})
        c = U.UsageCache()
        monkeypatch.setattr(U.time, "time", lambda: 1000.0)
        c.refresh()
        for t in (2000.0, 3000.0, 4000.0):                 # three more failed polls
            monkeypatch.setattr(U.time, "time", lambda t=t: t)
            c.refresh()
        assert c.health()["since"] == "1970-01-01T00:16:40Z"   # still the first
        assert c.health()["for_s"] == 3000

    def test_recovery_clears_the_stamp(self, monkeypatch):
        monkeypatch.setattr(U, "credential_state", lambda: {"refresh_token": "present", "written_at": None})
        c = U.UsageCache()
        monkeypatch.setattr(U, "fetch_raw", lambda: (401, None))
        c.refresh()
        assert c.health()["since"] is not None
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        c.refresh()
        assert c.health()["status"] == "ok" and c.health()["since"] is None

    def test_blank_refresh_token_says_it_cannot_self_heal(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (401, None))
        monkeypatch.setattr(U, "credential_state", lambda: {"refresh_token": "blank", "written_at": "2026-07-18T15:59:58Z"})
        c = U.UsageCache()
        c.refresh()
        h = c.health()
        assert "BLANK" in h["detail"] and "re-seed" in h["detail"]
        assert h["credential"]["written_at"] == "2026-07-18T15:59:58Z"

    def test_detail_always_says_claude_itself_is_fine(self, monkeypatch):
        """The alert's whole job: never let a meter failure read as 'Claude died'."""
        monkeypatch.setattr(U, "fetch_raw", lambda: (U.NO_CREDENTIAL, None))
        monkeypatch.setattr(U, "credential_state", lambda: {"refresh_token": "unreadable", "written_at": None})
        c = U.UsageCache()
        c.refresh()
        h = c.health()
        assert h["status"] == "no_credential"
        assert "claude-api" in h["detail"] and "not an outage" in h["detail"]


class TestUnreachable:
    """A read that gets no answer from Anthropic is `unreachable`, never a verdict on the login.

    2026-11-30: a start whose name lookup failed held /healthz at `reauth_required` and paged that
    the login had expired, with nothing wrong with it ([[claude-usage-startup-misread]]).
    """

    @pytest.fixture(autouse=True)
    def _a_real_read_that_finds_no_host(self, monkeypatch):
        monkeypatch.setattr(U, "USAGE_API_URL", UNRESOLVABLE)
        monkeypatch.setattr(U, "read_access_token", lambda: "tok")
        monkeypatch.setattr(U, "credential_state", lambda: PRESENT)

    def test_no_answer_is_unreachable_and_says_nothing_to_reseed(self, caplog):
        caplog.set_level(logging.WARNING, logger="app.usage")
        c = U.UsageCache()
        b = c.refresh()
        assert b["ok"] is False and b["error"] == "unreachable"
        h = c.health()
        assert h["status"] == "unreachable"
        assert "not known to be bad" in h["detail"] and "nothing to re-seed" in h["detail"]
        assert "Re-seed:" not in h["detail"]                  # the dead login's instruction
        assert "claude-api" in h["detail"] and "not an outage" in h["detail"]
        # The journal says which failure it was, in one line.
        assert len(caplog.messages) == 1
        assert caplog.messages[0].startswith("usage read could not reach Anthropic: ConnectionError")

    def test_since_is_the_first_failure_and_holds(self, monkeypatch):
        c = U.UsageCache()
        monkeypatch.setattr(U.time, "time", lambda: 1000.0)
        c.refresh()
        monkeypatch.setattr(U.time, "time", lambda: 1600.0)
        c.refresh()
        h = c.health()
        assert h["status"] == "unreachable"
        assert h["since"] == "1970-01-01T00:16:40Z" and h["for_s"] == 600

    def test_a_reading_in_hand_is_served_stale(self, monkeypatch):
        """The README's promise for a transient error, kept for this one too: no 500."""
        real = U.fetch_raw
        c = U.UsageCache()
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        c.refresh()
        c._fetched_at = 0                                   # lapse the cache so the next read fetches
        monkeypatch.setattr(U, "fetch_raw", real)
        b = c.refresh()
        assert b["ok"] is True and b["stale"] is True and b["error"] == "unreachable"
        assert b["five_hour"]["utilization"] == 2.0
        assert c.health()["status"] == "ok"                 # a reading in hand: a blip, not blind

    @pytest.mark.parametrize("later", ["no answer", "http 500"])
    def test_a_dead_login_stays_dead_whatever_a_later_read_meets(self, monkeypatch, later):
        """Only a reading clears a login verdict: a read that met no answer, or an error, says
        nothing new about the login, so /healthz keeps sending Daniel to re-seed it."""
        real = U.fetch_raw
        c = U.UsageCache()
        monkeypatch.setattr(U, "fetch_raw", lambda: (401, None))
        c.refresh()
        monkeypatch.setattr(U, "fetch_raw", real if later == "no answer" else (lambda: (500, None)))
        assert c.refresh()["error"] == "reauth_required"
        h = c.health()
        assert h["status"] == "reauth_required" and "Re-seed:" in h["detail"]

    def test_an_http_error_before_any_reading_says_nothing_to_reseed(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (500, None))
        c = U.UsageCache()
        c.refresh()
        h = c.health()
        assert h["status"] == "http_500"
        assert "nothing to re-seed" in h["detail"] and "Re-seed:" not in h["detail"]

    def test_a_read_that_fails_unnamed_claims_no_login_verdict(self, monkeypatch):
        def unreadable():
            raise PermissionError("the credential file cannot be read")

        monkeypatch.setattr(U, "read_access_token", unreadable)
        c = U.UsageCache()
        with pytest.raises(PermissionError):
            c.refresh()
        h = c.health()
        assert h["status"] == "unread" and "Re-seed:" not in h["detail"]


class TestFetchRawRefresh:
    def test_refresh_retry_on_401(self, monkeypatch):
        monkeypatch.setattr(U, "read_access_token", lambda: "tok")
        seq = [401, 200]

        class _R:
            def __init__(self, code):
                self.status_code = code

            def json(self):
                return SAMPLE

        monkeypatch.setattr(U.requests, "get", lambda *a, **k: _R(seq.pop(0)))
        refreshed = {"n": 0}
        monkeypatch.setattr(U, "cli_refresh", lambda: bool(refreshed.update(n=1)) or True)
        status, data = U.fetch_raw()
        assert status == 200 and data == SAMPLE and refreshed["n"] == 1

    def test_missing_credential_short_circuits(self, monkeypatch):
        def boom():
            raise FileNotFoundError()

        monkeypatch.setattr(U, "read_access_token", boom)
        status, data = U.fetch_raw()
        assert status == U.NO_CREDENTIAL and data is None


# The CLI's result object for a dead login, from the 2.1.318 the meter ran on 2026-11-25,
# in a throwaway config dir (counters trimmed) — the same with the deadline passed and with
# the refresh token revoked; stderr was empty both times.
DEAD_LOGIN_RESULT = {
    "type": "result", "subtype": "success", "is_error": True,
    "terminal_reason": "api_error", "api_error_status": None,
    "result": "Failed to authenticate: OAuth session expired and could not be refreshed",
}
# What that CLI printed to stderr on the meter's refresh — on its successful runs too.
CLI_STDERR_NOISE = '[claude-code:unrecognized_model] {"model":"claude-fable-5-2","query_source":"sdk"}'


class TestCliRefresh:
    @staticmethod
    def _run(monkeypatch, returncode, stdout, stderr):
        seen = {}

        def fake_run(argv, **kw):
            seen.update(argv=argv, env=kw["env"])
            return subprocess.CompletedProcess(argv, returncode, stdout, stderr)

        monkeypatch.setattr(U.subprocess, "run", fake_run)
        return U.cli_refresh(), seen

    def test_a_dead_login_is_logged_in_the_clis_own_words(self, monkeypatch, caplog):
        # 2026-11-25: the journal said `claude refresh exited 1: [claude-code:unrecognized_model]`,
        # a diagnostic, and the reason was in the result object the meter threw away.
        caplog.set_level(logging.WARNING, logger="app.usage")
        ok, _ = self._run(monkeypatch, 1, json.dumps(DEAD_LOGIN_RESULT), CLI_STDERR_NOISE)
        assert ok is False
        assert caplog.messages == [
            "claude refresh exited 1: Failed to authenticate: OAuth session expired and could not be refreshed"
        ]

    @pytest.mark.parametrize("stdout, stderr, said", [
        (json.dumps({"is_error": True, "result": "API Error: 529", "api_error_status": 529}), "",
         "API Error: 529 (API status 529)"),
        (json.dumps({"is_error": True, "subtype": "error_during_execution"}), CLI_STDERR_NOISE,
         "error_during_execution"),
        # not an error by its own account: the answer is no reason, how the run ended is
        (json.dumps({"is_error": False, "result": "pong", "terminal_reason": "completed"}), "",
         "completed"),
        ("", "node: out of memory\n", "node: out of memory"),
        ("not json", "", "not json"),
        ("", "", "no output"),
        (json.dumps({"is_error": True, "result": "x" * 500}), "", "x" * 200),
    ])
    def test_the_reason_when_the_result_does_not_give_one(self, monkeypatch, caplog, stdout, stderr, said):
        caplog.set_level(logging.WARNING, logger="app.usage")
        ok, _ = self._run(monkeypatch, 1, stdout, stderr)
        assert ok is False and caplog.messages == [f"claude refresh exited 1: {said}"]

    def test_success_logs_nothing_and_the_login_is_the_meters_own(self, monkeypatch, caplog):
        caplog.set_level(logging.WARNING, logger="app.usage")
        monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "the-estate-setup-token")
        ok, seen = self._run(
            monkeypatch, 0, json.dumps({"is_error": False, "subtype": "success", "result": "pong"}),
            CLI_STDERR_NOISE,
        )
        assert ok is True and caplog.messages == []
        # The reason is read from the json result: the argv and the parser change together.
        assert seen["argv"] == [U.CLAUDE_BIN, "-p", "ping", "--output-format", "json"]
        assert "CLAUDE_CODE_OAUTH_TOKEN" not in seen["env"]
        assert seen["env"]["CLAUDE_CONFIG_DIR"] == U.CLAUDE_CONFIG_DIR


class TestEndpoints:
    def test_livez_always_ok(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        M.cache = U.UsageCache()
        with TestClient(M.app) as c:
            assert c.get("/livez").status_code == 200

    def test_healthz_and_usage_ok(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        monkeypatch.setattr(U, "credential_state", lambda: {"refresh_token": "present", "written_at": None})
        M.cache = U.UsageCache()
        with TestClient(M.app) as c:
            r = c.get("/healthz")
            assert r.status_code == 200 and r.json()["status"] == "ok"
            u = c.get("/usage").json()
            assert u["ok"] is True and u["five_hour"]["utilization"] == 2.0
            assert u["seven_day_fable"]["utilization"] == 19.0

    def test_healthz_503_when_auth_dead(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (401, None))
        monkeypatch.setattr(U, "credential_state", lambda: {"refresh_token": "blank", "written_at": "2026-07-18T15:59:58Z"})
        M.cache = U.UsageCache()
        with TestClient(M.app) as c:
            r = c.get("/healthz")
            # Status code UNCHANGED (the probe + runbook key on it); body is new.
            assert r.status_code == 503
            b = r.json()
            assert b["status"] == "reauth_required"
            assert b["since"] is not None and b["for_s"] is not None
            assert b["credential"]["refresh_token"] == "blank"


class TestStartWithoutAnthropic:
    """The start of 2026-11-30, run whole: the app's own start, its own background loop, real reads."""

    @pytest.fixture(autouse=True)
    def _start_without_a_name(self, monkeypatch):
        monkeypatch.setattr(U, "USAGE_API_URL", UNRESOLVABLE)
        monkeypatch.setattr(U, "read_access_token", lambda: "tok")
        monkeypatch.setattr(U, "credential_state", lambda: PRESENT)
        M.cache = U.UsageCache()

    def test_a_start_that_cannot_reach_anthropic_says_so(self):
        with TestClient(M.app) as c:
            r = c.get("/healthz")
            assert r.status_code == 503 and r.json()["status"] == "unreachable"
            u = c.get("/usage")
            assert u.status_code == 200
            assert u.json()["ok"] is False and u.json()["error"] == "unreachable"

    def test_it_reads_usage_by_itself_once_anthropic_answers(self, monkeypatch, sample_server):
        monkeypatch.setattr(M, "REFRESH_RETRY", 0.05)
        with TestClient(M.app) as c:
            assert c.get("/healthz").json()["status"] == "unreachable"
            monkeypatch.setattr(U, "USAGE_API_URL", sample_server.url)   # the name answers again
            deadline = time.monotonic() + 10
            while c.get("/healthz").json()["status"] != "ok":
                assert time.monotonic() < deadline, "the meter did not read usage by itself"
                time.sleep(0.05)
        # Read by the meter's own loop: this test asks for no /usage at all.
        assert sample_server.hits and set(sample_server.hits) == {"/api/oauth/usage"}

    @pytest.mark.parametrize("answer, asks", [
        ((503, None), "again and again"),    # an answer with no reading: no verdict yet
        ((401, None), "once"),               # a login verdict: the CLI is not run every minute
        ((200, SAMPLE), "once"),             # a reading
    ])
    def test_only_a_meter_without_a_verdict_asks_every_retry(self, monkeypatch, answer, asks):
        monkeypatch.setattr(M, "REFRESH_RETRY", 0.02)
        monkeypatch.setattr(U, "CACHE_TTL", 0)              # a fresh reading must not hide a re-ask
        calls = []
        monkeypatch.setattr(U, "fetch_raw", lambda: calls.append(1) or answer)
        with TestClient(M.app):
            time.sleep(0.3)
        if asks == "again and again":
            assert len(calls) >= 3
        else:
            assert len(calls) == 1
