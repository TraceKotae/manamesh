"""Hermetic tests for the claude-usage meter — NO network, NO CLI, NO real creds.

``usage.fetch_raw`` / ``cli_refresh`` / ``read_access_token`` / ``requests.get`` are
monkeypatched. SAMPLE is the real ``/api/oauth/usage`` shape captured in Phase 0.
"""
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
    "limits": [{"kind": "session", "percent": 2}, {"kind": "weekly_all", "percent": 8}],
    "spend": {"percent": 10},
}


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


class TestEndpoints:
    def test_livez_always_ok(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        M.cache = U.UsageCache()
        with TestClient(M.app) as c:
            assert c.get("/livez").status_code == 200

    def test_healthz_and_usage_ok(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (200, SAMPLE))
        M.cache = U.UsageCache()
        with TestClient(M.app) as c:
            assert c.get("/healthz").status_code == 200
            u = c.get("/usage").json()
            assert u["ok"] is True and u["five_hour"]["utilization"] == 2.0

    def test_healthz_503_when_auth_dead(self, monkeypatch):
        monkeypatch.setattr(U, "fetch_raw", lambda: (401, None))
        M.cache = U.UsageCache()
        with TestClient(M.app) as c:
            assert c.get("/healthz").status_code == 503
