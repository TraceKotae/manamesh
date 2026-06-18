"""Hermetic tests for OAuth-token resolution, the !usage command, and the
worker usage gate.

NO network: ``resolve_oauth_token`` reads env/file only; the gate's
``requests`` call and the command's ``httpx`` call are monkeypatched.

Regression cover for the bug where both ``!usage`` and the worker usage
gate read only the (absent, in-pod) ``~/.claude/.credentials.json`` and
ignored ``CLAUDE_CODE_OAUTH_TOKEN`` — the env var that actually carries
the estate's long-lived ``claude setup-token``. The command reported
"credentials not found" and the gate fail-opened, so the 95%/98%
queueing threshold never engaged.
"""
import asyncio
import json
import time
from datetime import datetime, timedelta, timezone

import claude_oauth
import usage_gate
from bot import commands

ENV = claude_oauth.ENV_TOKEN_VAR  # "CLAUDE_CODE_OAUTH_TOKEN"


def _run(coro):
    """Drive a coroutine to completion (house style — no pytest-asyncio)."""
    return asyncio.run(coro)


def _future_iso() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()


def _write_creds(path, access_token="sk-file", expires_at=None):
    if expires_at is None:
        expires_at = int((time.time() + 3600) * 1000)  # 1h ahead
    path.write_text(json.dumps(
        {"claudeAiOauth": {"accessToken": access_token, "expiresAt": expires_at}}
    ))
    return path


class TestResolveOAuthToken:
    def test_env_var_wins_over_file(self, monkeypatch, tmp_path):
        creds = _write_creds(tmp_path / "c.json", access_token="sk-file")
        monkeypatch.setattr(claude_oauth, "CREDENTIALS_PATH", creds)
        monkeypatch.setenv(ENV, "sk-env-token")
        assert claude_oauth.resolve_oauth_token() == "sk-env-token"

    def test_blank_env_var_falls_through_to_file(self, monkeypatch, tmp_path):
        creds = _write_creds(tmp_path / "c.json", access_token="sk-file")
        monkeypatch.setattr(claude_oauth, "CREDENTIALS_PATH", creds)
        monkeypatch.setenv(ENV, "   ")  # whitespace == absent
        assert claude_oauth.resolve_oauth_token() == "sk-file"

    def test_file_fallback_when_env_absent(self, monkeypatch, tmp_path):
        creds = _write_creds(tmp_path / "c.json", access_token="sk-file")
        monkeypatch.setattr(claude_oauth, "CREDENTIALS_PATH", creds)
        monkeypatch.delenv(ENV, raising=False)
        assert claude_oauth.resolve_oauth_token() == "sk-file"

    def test_expired_file_token_ignored(self, monkeypatch, tmp_path):
        creds = _write_creds(
            tmp_path / "c.json", access_token="sk-old",
            expires_at=int((time.time() - 60) * 1000),  # 1m in the past
        )
        monkeypatch.setattr(claude_oauth, "CREDENTIALS_PATH", creds)
        monkeypatch.delenv(ENV, raising=False)
        assert claude_oauth.resolve_oauth_token() is None

    def test_missing_everything_returns_none(self, monkeypatch, tmp_path):
        monkeypatch.setattr(
            claude_oauth, "CREDENTIALS_PATH", tmp_path / "nope.json",
        )
        monkeypatch.delenv(ENV, raising=False)
        assert claude_oauth.resolve_oauth_token() is None

    def test_headers_shape(self):
        h = claude_oauth.usage_request_headers("sk-xyz")
        assert h["Authorization"] == "Bearer sk-xyz"
        assert h["anthropic-beta"] == "oauth-2025-04-20"
        assert h["User-Agent"].startswith("claude-code/")


class _FakeClient:
    """Captures usage-gate notifications."""

    def __init__(self):
        self.notifications = []

    def send_notification(self, msg):
        self.notifications.append(msg)


class TestUsageGate:
    def _gate(self, monkeypatch, data):
        gate = usage_gate.UsageGate(_FakeClient())
        monkeypatch.setattr(gate, "_fetch_usage", lambda: data)
        monkeypatch.setattr(gate, "_is_override_active", lambda: False)
        return gate

    def test_pauses_above_5h_threshold(self, monkeypatch):
        gate = self._gate(
            monkeypatch,
            {"five_hour": {"utilization": 96, "resets_at": _future_iso()}},
        )
        assert gate.allows_processing() is False
        assert gate._paused is True
        assert gate._client.notifications  # user was told it paused

    def test_pauses_above_7d_threshold(self, monkeypatch):
        gate = self._gate(
            monkeypatch,
            {"seven_day": {"utilization": 99, "resets_at": _future_iso()}},
        )
        assert gate.allows_processing() is False

    def test_allows_below_threshold(self, monkeypatch):
        gate = self._gate(
            monkeypatch,
            {"five_hour": {"utilization": 40, "resets_at": _future_iso()}},
        )
        assert gate.allows_processing() is True
        assert gate._paused is False

    def test_fails_open_when_no_usage_data(self, monkeypatch):
        # Documents fail-open: if usage truly can't be fetched, jobs run.
        gate = self._gate(monkeypatch, None)
        assert gate.allows_processing() is True

    def test_override_forces_allow_despite_high_usage(self, monkeypatch):
        gate = usage_gate.UsageGate(_FakeClient())
        monkeypatch.setattr(gate, "_is_override_active", lambda: True)
        monkeypatch.setattr(
            gate, "_fetch_usage",
            lambda: {"five_hour": {"utilization": 100, "resets_at": _future_iso()}},
        )
        assert gate.allows_processing() is True


class _Resp:
    def __init__(self, status_code, data):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


class TestFetchUsageWiring:
    def test_no_token_skips_the_request(self, monkeypatch):
        gate = usage_gate.UsageGate(_FakeClient())
        monkeypatch.setattr(usage_gate, "resolve_oauth_token", lambda: None)
        called = []
        monkeypatch.setattr(
            usage_gate.requests, "get",
            lambda *a, **k: called.append(1) or _Resp(200, {}),
        )
        assert gate._fetch_usage() is None
        assert not called  # never hit the network without a token

    def test_token_drives_authorized_request(self, monkeypatch):
        gate = usage_gate.UsageGate(_FakeClient())
        monkeypatch.setattr(usage_gate, "resolve_oauth_token", lambda: "sk-env")
        captured = {}

        def _fake_get(url, headers=None, timeout=None):
            captured["url"] = url
            captured["headers"] = headers
            return _Resp(200, {"five_hour": {"utilization": 10}})

        monkeypatch.setattr(usage_gate.requests, "get", _fake_get)
        out = gate._fetch_usage()
        assert out == {"five_hour": {"utilization": 10}}
        assert captured["url"] == claude_oauth.USAGE_API_URL
        assert captured["headers"]["Authorization"] == "Bearer sk-env"


class _FakeAsyncClient:
    def __init__(self, *a, **k):
        # data/status injected by the test via class attributes
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, headers=None):
        return _Resp(type(self).status, type(self).data)


class TestHandleUsage:
    def test_no_token_message(self, monkeypatch):
        # Regression: must NOT say "credentials not found" — the token
        # normally comes from the env var, not the file.
        monkeypatch.setattr(commands, "resolve_oauth_token", lambda: None)
        msg = _run(commands.handle_usage())
        assert "CLAUDE_CODE_OAUTH_TOKEN" in msg
        assert msg != "Claude Code credentials not found."

    def test_happy_path_formats_report(self, monkeypatch):
        monkeypatch.setattr(commands, "resolve_oauth_token", lambda: "sk-env")
        sample = {
            "five_hour": {"utilization": 42.0, "resets_at": _future_iso()},
            "seven_day": {"utilization": 12.0, "resets_at": _future_iso()},
        }
        client_cls = type(
            "_C", (_FakeAsyncClient,), {"status": 200, "data": sample},
        )
        monkeypatch.setattr(commands.httpx, "AsyncClient", client_cls)
        msg = _run(commands.handle_usage())
        assert "Claude Code usage" in msg
        assert "5-hour" in msg
        assert "42%" in msg

    def test_http_error_surfaced(self, monkeypatch):
        monkeypatch.setattr(commands, "resolve_oauth_token", lambda: "sk-env")
        client_cls = type(
            "_C", (_FakeAsyncClient,), {"status": 401, "data": {}},
        )
        monkeypatch.setattr(commands.httpx, "AsyncClient", client_cls)
        msg = _run(commands.handle_usage())
        assert "HTTP 401" in msg
