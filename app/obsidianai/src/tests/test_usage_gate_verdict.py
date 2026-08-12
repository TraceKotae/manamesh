"""The gate's verdict file — the wall reads what the gate DECIDED, never a
re-derivation ([[obsidianai-wall-card]]). Pinned lies: a gated verdict without
its binding reset epoch, fail-open written as gated, an override written as a
pause, and a telemetry write failure breaking the gate itself.

Hermetic: no network (fetch is stubbed), no real /data (paths patched).
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

import usage_gate as ug
from usage_gate import UsageGate


class _Client:
    def send_notification(self, *_a, **_k):
        pass


def _gate(tmp_path, monkeypatch, usage):
    monkeypatch.setattr(ug, "VERDICT_FILE", tmp_path / "usage-gate.json")
    monkeypatch.setattr(ug, "UNPAUSE_FILE", tmp_path / "usage-unpause")
    gate = UsageGate(_Client(), "http://unused")
    monkeypatch.setattr(gate, "_fetch_usage", lambda: usage)
    return gate


def _verdict(tmp_path):
    return json.loads((tmp_path / "usage-gate.json").read_text())


def _resets(minutes):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def test_gated_verdict_carries_binding_reset(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, {
        "five_hour": {"utilization": 91.0, "resets_at": _resets(30)},
        "seven_day": {"utilization": 50.0, "resets_at": _resets(3000)},
    })
    assert gate.allows_processing() is False
    v = _verdict(tmp_path)
    assert v["gated"] is True
    assert v["tripped"] == ["five_hour"]
    assert v["u5h"] == 91.0
    # binding reset = the tripped window's epoch, ~30 min out
    now = datetime.now(timezone.utc).timestamp()
    assert 0 < v["resets_at"] - now < 31 * 60


def test_clear_verdict_is_not_gated(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, {
        "five_hour": {"utilization": 10.0, "resets_at": _resets(30)},
        "seven_day": {"utilization": 10.0, "resets_at": _resets(3000)},
    })
    assert gate.allows_processing() is True
    v = _verdict(tmp_path)
    assert v["gated"] is False
    assert v["tripped"] == []
    assert v["resets_at"] is None


def test_fail_open_says_so(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, None)
    assert gate.allows_processing() is True
    v = _verdict(tmp_path)
    assert v["gated"] is False
    assert v["fail_open"] is True


def test_override_says_so(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, None)
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    (tmp_path / "usage-unpause").write_text(expires)
    assert gate.allows_processing() is True
    v = _verdict(tmp_path)
    assert v["gated"] is False
    assert v["override"] is True


def test_write_failure_never_breaks_the_gate(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, {
        "five_hour": {"utilization": 91.0, "resets_at": _resets(30)},
        "seven_day": {"utilization": 10.0, "resets_at": _resets(3000)},
    })
    monkeypatch.setattr(ug, "VERDICT_FILE", tmp_path / "no-such-dir" / "v.json")
    gate._last_verdict = None
    assert gate.allows_processing() is False  # decision unaffected


def test_unchanged_verdict_not_rewritten_within_a_minute(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, {
        "five_hour": {"utilization": 91.0, "resets_at": _resets(30)},
        "seven_day": {"utilization": 10.0, "resets_at": _resets(3000)},
    })
    gate.allows_processing()
    first = (tmp_path / "usage-gate.json").stat().st_mtime_ns
    gate.allows_processing()
    assert (tmp_path / "usage-gate.json").stat().st_mtime_ns == first
