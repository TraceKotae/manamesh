"""Hermetic tests for the obsidianai usage gate + the !usage command, now sourced
from the `claude-usage` mesh service (GET ${CLAUDE_USAGE_URL}/usage) instead of the
Anthropic OAuth endpoint. NO network: the gate's `requests.get` and the command's
`httpx` client are monkeypatched. SAMPLE is the real service body shape.
"""
import asyncio

import usage_gate as G
from bot import commands

CU = "http://claude-usage.mesh:8080"

SAMPLE = {
    "ok": True,
    "stale": False,
    "error": None,
    "five_hour": {"utilization": 5.0, "resets_at": "2026-06-18T17:50:00+00:00"},
    "seven_day": {"utilization": 9.0, "resets_at": "2026-06-22T17:00:00+00:00"},
    "seven_day_opus": None,
    "seven_day_sonnet": {"utilization": 0.0, "resets_at": "2026-06-22T17:00:00+00:00"},
    "extra_usage": {
        "utilization": 9.76, "used_credits": 488.0, "monthly_limit": 5000,
        "currency": "EUR", "is_enabled": True,
    },
}


def _run(coro):
    return asyncio.run(coro)


class _FakeClient:
    def __init__(self):
        self.notifications = []

    def send_notification(self, msg):
        self.notifications.append(msg)


class _Resp:
    def __init__(self, status_code, data):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


class TestFetchUsage:
    def test_ok_returns_body_from_mesh(self, monkeypatch):
        g = G.UsageGate(_FakeClient(), CU)
        cap = {}

        def _get(url, timeout=None):
            cap["url"] = url
            return _Resp(200, SAMPLE)

        monkeypatch.setattr(G.requests, "get", _get)
        assert g._fetch_usage() == SAMPLE
        assert cap["url"] == "http://claude-usage.mesh:8080/usage"

    def test_no_url_fails_open_without_calling(self, monkeypatch):
        g = G.UsageGate(_FakeClient(), "")
        called = []
        monkeypatch.setattr(G.requests, "get", lambda *a, **k: called.append(1))
        assert g._fetch_usage() is None and not called

    def test_ok_false_returns_none(self, monkeypatch):
        g = G.UsageGate(_FakeClient(), CU)
        monkeypatch.setattr(
            G.requests, "get",
            lambda *a, **k: _Resp(200, {"ok": False, "error": "reauth_required"}),
        )
        assert g._fetch_usage() is None

    def test_http_error_returns_none(self, monkeypatch):
        g = G.UsageGate(_FakeClient(), CU)
        monkeypatch.setattr(G.requests, "get", lambda *a, **k: _Resp(503, None))
        assert g._fetch_usage() is None


class TestAllowsProcessing:
    def _gate(self, monkeypatch, data):
        g = G.UsageGate(_FakeClient(), CU)
        monkeypatch.setattr(g, "_fetch_usage", lambda: data)
        monkeypatch.setattr(g, "_is_override_active", lambda: False)
        return g

    def test_pauses_above_5h_threshold(self, monkeypatch):
        g = self._gate(monkeypatch, {**SAMPLE, "five_hour": {"utilization": 96, "resets_at": SAMPLE["five_hour"]["resets_at"]}})
        assert g.allows_processing() is False
        assert g._paused is True and g._client.notifications

    def test_pauses_above_7d_threshold(self, monkeypatch):
        g = self._gate(monkeypatch, {**SAMPLE, "seven_day": {"utilization": 99, "resets_at": SAMPLE["seven_day"]["resets_at"]}})
        assert g.allows_processing() is False

    def test_allows_below_thresholds(self, monkeypatch):
        g = self._gate(monkeypatch, SAMPLE)  # 5h=5%, 7d=9%
        assert g.allows_processing() is True and g._paused is False

    def test_thresholds_lowered_for_recording_jobs(self):
        # ADR-0038 yields top headroom to interactive chat + the estate.
        assert G.THRESHOLD_5H == 80 and G.THRESHOLD_7D == 95

    def test_pauses_at_new_5h_boundary(self, monkeypatch):
        # 85% 5h: under the OLD 95 cap this ran; under the new 80 cap it pauses.
        g = self._gate(monkeypatch, {**SAMPLE, "five_hour": {
            "utilization": 85, "resets_at": SAMPLE["five_hour"]["resets_at"]}})
        assert g.allows_processing() is False

    def test_fails_open_when_no_data(self, monkeypatch):
        g = self._gate(monkeypatch, None)
        assert g.allows_processing() is True

    def test_override_forces_allow(self, monkeypatch):
        g = G.UsageGate(_FakeClient(), CU)
        monkeypatch.setattr(g, "_is_override_active", lambda: True)
        monkeypatch.setattr(g, "_fetch_usage", lambda: {**SAMPLE, "five_hour": {"utilization": 100, "resets_at": SAMPLE["five_hour"]["resets_at"]}})
        assert g.allows_processing() is True


class _FakeAsyncClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url):
        return _Resp(type(self).status, type(self).data)


class TestHandleUsage:
    def test_no_url_message(self):
        msg = _run(commands.handle_usage(""))
        assert "not configured" in msg

    def test_ok_formats_report(self, monkeypatch):
        cls = type("_C", (_FakeAsyncClient,), {"status": 200, "data": SAMPLE})
        monkeypatch.setattr(commands.httpx, "AsyncClient", cls)
        msg = _run(commands.handle_usage(CU))
        assert "Claude Code usage" in msg
        assert "5%" in msg and "9%" in msg          # five_hour / seven_day
        assert "488" in msg                          # extra-usage credits

    def test_reauth_message(self, monkeypatch):
        cls = type("_C", (_FakeAsyncClient,), {"status": 200, "data": {"ok": False, "error": "reauth_required"}})
        monkeypatch.setattr(commands.httpx, "AsyncClient", cls)
        msg = _run(commands.handle_usage(CU))
        assert "re-auth" in msg.lower()

    def test_http_error_surfaced(self, monkeypatch):
        cls = type("_C", (_FakeAsyncClient,), {"status": 503, "data": None})
        monkeypatch.setattr(commands.httpx, "AsyncClient", cls)
        msg = _run(commands.handle_usage(CU))
        assert "HTTP 503" in msg
