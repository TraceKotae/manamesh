"""Hermetic tests for the claude-usage meter — NO network, NO CLI, NO real creds.

``usage.fetch_raw`` / ``cli_refresh`` / ``read_access_token`` / ``requests.get`` are
monkeypatched. SAMPLE is the real ``/api/oauth/usage`` shape captured live
2026-07-21 (post-Fable): the flat per-model keys are null and Fable reports only
as the ``weekly_scoped`` entry in ``limits`` (ADR-0050).
"""
import json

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
