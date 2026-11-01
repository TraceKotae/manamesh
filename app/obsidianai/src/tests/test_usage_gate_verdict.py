"""The gate's verdict file — the wall reads what the gate DECIDED, never a
re-derivation ([[obsidianai-wall-card]]). Pinned lies: a gated verdict without
its binding reset epoch, fail-open written as gated, an override written as a
pause, and a telemetry write failure breaking the gate itself. And the empty
window ([[obsidianai-usage-empty-window]]): a plan with no five-hour limit reports
none, so the gate lets jobs through on it, keeps its other pause, and picks the
limit up again when the plan brings it back.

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


@pytest.mark.parametrize("usage", [
    {"five_hour": None, "seven_day": {"utilization": 35.0, "resets_at": _resets(3000)}},
    {"seven_day": {"utilization": 35.0, "resets_at": _resets(3000)}},
], ids=["null", "absent"])
def test_a_plan_without_the_five_hour_limit_lets_jobs_through(tmp_path, monkeypatch, usage):
    gate = _gate(tmp_path, monkeypatch, usage)
    assert gate.allows_processing() is True
    v = _verdict(tmp_path)
    assert v["gated"] is False
    assert v["tripped"] == []
    assert v["fail_open"] is False      # the meter answered: this is no blind gate
    assert v["u5h"] is None             # unread, never a 0 that reads as an idle window
    assert v["u7d"] == 35.0


def test_a_reply_with_no_window_at_all_lets_jobs_through(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, {"five_hour": None, "seven_day": None})
    assert gate.allows_processing() is True
    v = _verdict(tmp_path)
    assert v["gated"] is False
    assert v["u5h"] is None and v["u7d"] is None


def test_the_weekly_pause_holds_without_the_five_hour_window(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, {
        "five_hour": None,
        "seven_day": {"utilization": 96.0, "resets_at": _resets(600)},
    })
    assert gate.allows_processing() is False
    v = _verdict(tmp_path)
    assert v["gated"] is True
    assert v["tripped"] == ["seven_day"]
    now = datetime.now(timezone.utc).timestamp()
    assert 0 < v["resets_at"] - now < 601 * 60
    assert v["u5h"] is None


def test_a_plan_switch_takes_the_limit_away_and_brings_it_back(tmp_path, monkeypatch):
    # Daniel moves between a plan with the five-hour limit and one without: one worker sees both.
    monkeypatch.setattr(ug, "CACHE_TTL", 0)
    week = {"utilization": 35.0, "resets_at": _resets(3000)}
    reply = [{"five_hour": None, "seven_day": week}]
    gate = _gate(tmp_path, monkeypatch, None)
    monkeypatch.setattr(gate, "_fetch_usage", lambda: reply[0])
    assert gate.allows_processing() is True
    reply[0] = {"five_hour": {"utilization": 91.0, "resets_at": _resets(30)}, "seven_day": week}
    assert gate.allows_processing() is False
    assert _verdict(tmp_path)["tripped"] == ["five_hour"]
    reply[0] = {"five_hour": None, "seven_day": week}
    assert gate.allows_processing() is True
    assert _verdict(tmp_path)["gated"] is False


@pytest.mark.parametrize("window,allowed", [(91.0, False), (10.0, True)], ids=["gated", "clear"])
def test_any_telemetry_fault_leaves_the_decision_as_it_was(tmp_path, monkeypatch, window, allowed):
    gate = _gate(tmp_path, monkeypatch, {
        "five_hour": {"utilization": window, "resets_at": _resets(30)},
        "seven_day": {"utilization": 10.0, "resets_at": _resets(3000)},
    })

    def broken(*_a, **_k):
        raise TypeError("not the kind of failure a full disk gives")
    monkeypatch.setattr(ug.json, "dump", broken)
    assert gate.allows_processing() is allowed


def test_a_gate_that_goes_wrong_fails_open_and_says_so(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, None)

    def broken():
        raise AttributeError("'NoneType' object has no attribute 'get'")
    monkeypatch.setattr(gate, "_get_usage", broken)
    assert gate.allows_processing() is True
    assert _verdict(tmp_path)["fail_open"] is True


def test_a_reply_the_gate_cannot_read_fails_open(tmp_path, monkeypatch):
    gate = _gate(tmp_path, monkeypatch, {"five_hour": {"utilization": "soon"}})
    assert gate.allows_processing() is True
    assert _verdict(tmp_path)["fail_open"] is True
