"""Hermetic tests for app.claudeclient — requests is mocked, no network.

The status-code contract mirrors app/claude's generate endpoint: 200 result,
400 policy violation (permanent), 503 usage window (fail with the reset-time
message, NEVER retried), anything else transient.
"""

import pytest

from app import claudeclient
from app.claudeclient import (
    PermanentGenerationError,
    RetriesExhaustedError,
    UsageWindowError,
    generate,
)


class FakeResponse:
    def __init__(self, status_code: int, body: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._body = body
        self.text = text or (str(body) if body else "")

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def _ok_body(text="hello", model="claude-fable-5-20260120", duration=4.2):
    return {"text": text, "model": model, "duration_s": duration, "session_id": "s", "usage": {}}


def test_success_returns_result(monkeypatch):
    calls = []

    def fake_post(url, json=None, timeout=None):
        calls.append((url, json, timeout))
        return FakeResponse(200, _ok_body())

    monkeypatch.setattr(claudeclient.requests, "post", fake_post)
    result = generate(
        "a prompt", url="http://claude:8200/v1/generate",
        model="fable", effort="max", gen_timeout=1234, read_timeout=99,
    )
    assert result.text == "hello"
    assert result.model.startswith("claude-fable-5")
    assert result.duration_s == 4.2
    # The payload carries the server-side wall clock; the socket timeout is local.
    url, payload, timeout = calls[0]
    assert payload == {"prompt": "a prompt", "model": "fable", "effort": "max", "timeout": 1234}
    assert timeout == 99


def test_400_is_permanent_no_retry(monkeypatch):
    calls = []

    def fake_post(url, json=None, timeout=None):
        calls.append(1)
        return FakeResponse(400, {"error": "below the floor"})

    monkeypatch.setattr(claudeclient.requests, "post", fake_post)
    with pytest.raises(PermanentGenerationError, match="below the floor"):
        generate("p", url="u", model="sonnet", effort="low", retries=3, backoff=0)
    assert len(calls) == 1


def test_503_usage_window_no_retry_carries_message(monkeypatch):
    calls = []

    def fake_post(url, json=None, timeout=None):
        calls.append(1)
        return FakeResponse(503, {"error": "claude usage window: resets 4pm"})

    monkeypatch.setattr(claudeclient.requests, "post", fake_post)
    with pytest.raises(UsageWindowError, match="resets 4pm"):
        generate("p", url="u", model="fable", effort="max", retries=3, backoff=0)
    assert len(calls) == 1


def test_5xx_retries_then_succeeds(monkeypatch):
    responses = [FakeResponse(502, {"error": "cli flake"}), FakeResponse(200, _ok_body("ok"))]

    monkeypatch.setattr(
        claudeclient.requests, "post", lambda url, json=None, timeout=None: responses.pop(0)
    )
    monkeypatch.setattr(claudeclient.time, "sleep", lambda s: None)
    result = generate("p", url="u", model="fable", effort="max", retries=3, backoff=120)
    assert result.text == "ok"


def test_connection_errors_exhaust_retries(monkeypatch):
    calls = []

    def fake_post(url, json=None, timeout=None):
        calls.append(1)
        raise claudeclient.requests.ConnectionError("pod restarting")

    monkeypatch.setattr(claudeclient.requests, "post", fake_post)
    monkeypatch.setattr(claudeclient.time, "sleep", lambda s: None)
    with pytest.raises(RetriesExhaustedError):
        generate("p", url="u", model="fable", effort="max", retries=3, backoff=120)
    assert len(calls) == 3


def test_non_json_error_body_falls_back_to_text(monkeypatch):
    monkeypatch.setattr(
        claudeclient.requests, "post",
        lambda url, json=None, timeout=None: FakeResponse(400, None, text="plain failure"),
    )
    with pytest.raises(PermanentGenerationError, match="plain failure"):
        generate("p", url="u", model="fable", effort="max", retries=1, backoff=0)
