"""Hermetic tests for the obsidianai usage gate + the fable-first model picker
(ADR-0050) + the !usage command, sourced from the `claude-usage` mesh service
(GET ${CLAUDE_USAGE_URL}/usage). NO network: the gate's `requests.get` and the
command's `httpx` client are monkeypatched. SAMPLE is the real service body
shape (2026-07-21, incl. the meter's seven_day_fable window).
"""
import asyncio

import pytest

import usage_gate as G
from bot import commands
from claude import runner as R
from vault_profiles import VaultProfile

CU = "http://claude-usage.mesh:8080"

SAMPLE = {
    "ok": True,
    "stale": False,
    "error": None,
    "five_hour": {"utilization": 5.0, "resets_at": "2026-06-18T17:50:00+00:00"},
    "seven_day": {"utilization": 9.0, "resets_at": "2026-06-22T17:00:00+00:00"},
    "seven_day_opus": None,
    "seven_day_sonnet": {"utilization": 0.0, "resets_at": "2026-06-22T17:00:00+00:00"},
    "seven_day_fable": {"utilization": 19.0, "resets_at": "2026-06-22T17:00:00+00:00"},
    "extra_usage": {
        "utilization": 9.76, "used_credits": 488.0, "monthly_limit": 5000,
        "currency": "EUR", "is_enabled": True,
    },
}


def _fable(util):
    return {**SAMPLE, "seven_day_fable": {
        "utilization": util, "resets_at": SAMPLE["seven_day_fable"]["resets_at"]}}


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


class TestPickModel:
    """The fable-first floating-model picker (ADR-0050)."""

    def _gate(self, monkeypatch, data):
        g = G.UsageGate(_FakeClient(), CU)
        monkeypatch.setattr(g, "_fetch_usage", lambda: data)
        return g

    def test_constants(self):
        assert G.FABLE_MODEL == "claude-fable-5"
        assert G.FALLBACK_MODEL == "opus"
        # 95 since ADR-0051 (was 60): the room commands make Fable deliberate,
        # so the auto-fallback is only the last-5% interactive-headroom guard.
        assert G.FABLE_7D_THRESHOLD == 95

    def test_fable_under_threshold(self, monkeypatch):
        g = self._gate(monkeypatch, SAMPLE)  # fable week at 19%
        assert g.pick_model() == G.FABLE_MODEL
        assert not g._client.notifications

    def test_exactly_95_stays_fable(self, monkeypatch):
        # Daniel's rule is STRICTLY >95%.
        g = self._gate(monkeypatch, _fable(95.0))
        assert g.pick_model() == G.FABLE_MODEL

    def test_old_60_bar_no_longer_trips(self, monkeypatch):
        # The ADR-0050 bar was 60; ADR-0051 raised it — 75% must run Fable now.
        g = self._gate(monkeypatch, _fable(75.0))
        assert g.pick_model() == G.FABLE_MODEL
        assert not g._client.notifications

    def test_over_threshold_falls_back_and_notifies_once(self, monkeypatch):
        g = self._gate(monkeypatch, _fable(96.0))
        assert g.pick_model() == G.FALLBACK_MODEL
        assert g.pick_model() == G.FALLBACK_MODEL
        assert len(g._client.notifications) == 1          # not re-sent per job
        assert "96%" in g._client.notifications[0]
        assert G.FALLBACK_MODEL in g._client.notifications[0]

    def test_recovery_resumes_fable_and_notifies(self, monkeypatch):
        g = self._gate(monkeypatch, _fable(97.0))
        g.pick_model()                                     # -> opus, notify #1
        monkeypatch.setattr(g, "_fetch_usage", lambda: _fable(3.0))
        g._cached_at = 0                                   # expire the 5-min cache
        assert g.pick_model() == G.FABLE_MODEL
        assert len(g._client.notifications) == 2
        assert "resume" in g._client.notifications[1].lower()

    def test_no_data_is_opus_without_notification(self, monkeypatch):
        g = self._gate(monkeypatch, None)
        assert g.pick_model() == G.FALLBACK_MODEL
        assert not g._client.notifications

    def test_meter_without_fable_window_is_opus(self, monkeypatch):
        # An old meter image (predates seven_day_fable) or a vanished window.
        old = {k: v for k, v in SAMPLE.items() if k != "seven_day_fable"}
        g = self._gate(monkeypatch, old)
        assert g.pick_model() == G.FALLBACK_MODEL
        assert not g._client.notifications

    def test_gate_pause_independent_of_picker(self, monkeypatch):
        # >95% fable forces the model switch but must NOT pause the queue.
        g = self._gate(monkeypatch, _fable(96.0))
        monkeypatch.setattr(g, "_is_override_active", lambda: False)
        assert g.pick_model() == G.FALLBACK_MODEL
        assert g.allows_processing() is True               # 5h=5%, 7d=9%

    def test_fable_utilization_reads_window(self, monkeypatch):
        g = self._gate(monkeypatch, SAMPLE)
        assert g.fable_utilization() == 19.0
        g2 = self._gate(monkeypatch, None)
        assert g2.fable_utilization() is None


def _profile(**kw):
    return VaultProfile(
        id="t", display_name="T", git_url="u", worker_vault_path="/tmp/w",
        index_path="/tmp/i", system_prompt_file="p.md", **kw,
    )


class _GateStub:
    """Stands in for the worker's UsageGate at the runner seam."""

    def __init__(self, picked="claude-fable-5", pct=19.0):
        self.picked = picked
        self.pct = pct

    def pick_model(self):
        return self.picked

    def fable_utilization(self):
        return self.pct


class TestResolveModel:
    """runner.resolve_model (ADR-0051): room request beats pin beats float;
    a fable request is still gated (>95% forces opus inside pick_model)."""

    def _with_gate(self, gate):
        R.set_usage_gate(gate)

    def teardown_method(self):
        R.set_usage_gate(None)

    def test_requested_opus_is_ungated(self):
        self._with_gate(_GateStub(picked="claude-fable-5"))
        assert R.resolve_model(_profile(model="x"), "opus") == "opus"

    def test_requested_fable_goes_through_the_gate(self):
        # The gate says opus (>95% forced) — the room's fable choice must obey.
        self._with_gate(_GateStub(picked="opus"))
        assert R.resolve_model(_profile(), "fable") == "opus"
        self._with_gate(_GateStub(picked="claude-fable-5"))
        assert R.resolve_model(_profile(), "fable") == "claude-fable-5"

    def test_pinned_profile_without_request(self):
        self._with_gate(_GateStub(picked="claude-fable-5"))
        assert R.resolve_model(_profile(model="opus")) == "opus"

    def test_floating_profile_without_request_uses_gate(self):
        self._with_gate(_GateStub(picked="claude-fable-5"))
        assert R.resolve_model(_profile()) == "claude-fable-5"

    def test_no_gate_degrades_ungated(self):
        assert R.resolve_model(_profile(), "fable") == "claude-fable-5"
        assert R.resolve_model(_profile(), "opus") == "opus"
        assert R.resolve_model(_profile()) == R.DEFAULT_MODEL

    def test_fable_week_accessor(self):
        self._with_gate(_GateStub(pct=42.0))
        assert R.fable_week() == 42.0
        R.set_usage_gate(None)
        assert R.fable_week() is None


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
        assert "7-day Fable" in msg and "19%" in msg  # the picker's window
        assert "488" in msg                          # extra-usage credits

    def test_fable_line_skipped_on_old_meter(self, monkeypatch):
        old = {k: v for k, v in SAMPLE.items() if k != "seven_day_fable"}
        cls = type("_C", (_FakeAsyncClient,), {"status": 200, "data": old})
        monkeypatch.setattr(commands.httpx, "AsyncClient", cls)
        assert "Fable" not in _run(commands.handle_usage(CU))

    @pytest.mark.parametrize("error", ["reauth_required", "no_credential"])
    def test_reauth_message(self, monkeypatch, error):
        cls = type("_C", (_FakeAsyncClient,), {"status": 200, "data": {"ok": False, "error": error}})
        monkeypatch.setattr(commands.httpx, "AsyncClient", cls)
        msg = _run(commands.handle_usage(CU))
        assert "re-auth" in msg.lower() and error in msg
        assert "app/claude-usage/README.md" in msg          # where the re-seed steps are

    @pytest.mark.parametrize("error", ["unreachable", "http_503", "unread"])
    def test_a_read_the_meter_could_not_make_asks_for_no_reauth(self, monkeypatch, error):
        """Only a dead login asks for a re-seed: a meter that could not read Anthropic says so,
        and that it retries by itself ([[claude-usage-startup-misread]])."""
        cls = type("_C", (_FakeAsyncClient,), {"status": 200, "data": {"ok": False, "error": error}})
        monkeypatch.setattr(commands.httpx, "AsyncClient", cls)
        msg = _run(commands.handle_usage(CU))
        assert "re-auth" not in msg.lower()
        assert error in msg and "retries by itself" in msg

    def test_http_error_surfaced(self, monkeypatch):
        cls = type("_C", (_FakeAsyncClient,), {"status": 503, "data": None})
        monkeypatch.setattr(commands.httpx, "AsyncClient", cls)
        msg = _run(commands.handle_usage(CU))
        assert "HTTP 503" in msg
