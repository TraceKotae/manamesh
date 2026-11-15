"""The enqueue POKE subscription ([[recording-pipeline-pokes]], ADR-0038 amendment
2026-08-27): pure-function tests over a fake HTTP stream — no network, no threads
left running.

Every pinned behaviour is a way the fast path could fail QUIETLY behind the hourly
fallback that covers for it:
  * a message must end the wait (True) and the grid deadline must end it too (False)
  * a replayed message (same id across a reconnect) must never trigger twice
  * only MESSAGE ids advance `since` — a keepalive id is not in ntfy's cache
  * a dead topic/server marks the state file `connected: false` with the error,
    keeps retrying, and never raises out of wait()
  * the loop scans again on a poke (the whole point) and still scans on the grid
"""
import json
import sys
import threading
import time
import types
from pathlib import Path

import pytest
import requests

sys.modules.setdefault("api_client", types.SimpleNamespace(Bee1Client=object))
sys.modules.setdefault("vault.git_ops", types.SimpleNamespace(
    TOKEN_ENV="OBSIDIANAI_GITLAB_TOKEN",
    commit_and_push=lambda *a, **k: None,
    ensure_scan_clone=lambda *a, **k: None,
    file_landed_at=lambda *a, **k: None,
))

import recording_scan  # noqa: E402


# --- a fake requests: one scripted stream per connect ---------------------------

class _Resp:
    """A scripted stream. `delay` models the wire: a real stream BLOCKS between
    events, a list does not — without it the client would reconnect a thousand
    times inside a 0.3 s deadline and run the script dry."""

    def __init__(self, lines, status=200, raise_after=None, delay=0.0):
        self._lines = lines
        self.status_code = status
        self._raise_after = raise_after
        self._delay = delay

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_lines(self):
        for i, line in enumerate(self._lines):
            if self._delay:
                time.sleep(self._delay)
            if self._raise_after is not None and i == self._raise_after:
                raise self._raise_after_exc
            yield line

    _raise_after_exc = requests.exceptions.ReadTimeout("silent")


class _Http:
    """`get()` pops the next scripted response; records every `since` it was asked."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, stream=False, timeout=None):
        self.calls.append({"url": url, "params": dict(params or {}), "timeout": timeout})
        if not self.responses:
            raise requests.ConnectionError("no more scripted responses")
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _ev(event, mid, t=1787810000):
    return json.dumps({"id": mid, "time": t, "event": event, "topic": "obsidianai-scan"}).encode()


def _sub(tmp_path, http, clock=None):
    return recording_scan.PokeSubscription(
        "https://ntfy.test/obsidianai-scan", str(tmp_path / "poke.json"),
        http=http, clock=clock or (lambda: 1787810000.0))


def _state(tmp_path):
    return json.loads((tmp_path / "poke.json").read_text())


# --- wait(): message vs deadline ------------------------------------------------

def test_message_ends_the_wait_and_publishes_state(tmp_path):
    http = _Http([_Resp([_ev("open", "o1"), b"", _ev("keepalive", "k1"), _ev("message", "m1")])])
    sub = _sub(tmp_path, http)
    assert sub.wait(30, threading.Event()) is True
    st = _state(tmp_path)
    assert st["schema"] == "scan-poke/v1"
    assert st["connected"] is True and st["connected_since"] == 1787810000
    assert st["pokes"] == 1 and st["last_poke"] == 1787810000
    assert st["failures"] == 0 and st["last_error"] is None
    # the first connect asks for messages since NOW (a unix stamp), not `all`
    assert http.calls[0]["params"] == {"since": "1787810000"}
    assert http.calls[0]["url"].endswith("/obsidianai-scan/json")


def test_deadline_ends_the_wait_without_a_message(tmp_path):
    # keepalives only; the stream closes; the deadline (0.3 s) is reached on the reconnect
    http = _Http([_Resp([_ev("open", "o1"), _ev("keepalive", "k1")], delay=0.08),
                  _Resp([_ev("open", "o2"), _ev("keepalive", "k2")], delay=0.08)] * 5)
    sub = _sub(tmp_path, http)
    t0 = time.monotonic()
    assert sub.wait(0.3, threading.Event()) is False
    assert 0.25 <= time.monotonic() - t0 < 2.0
    st = _state(tmp_path)
    assert st["connected"] is True and st["pokes"] == 0 and st["last_poke"] is None


def test_read_timeout_at_the_deadline_is_not_a_failure(tmp_path):
    # the stream goes silent right after `open`; requests raises ReadTimeout at the
    # read deadline, which the client sized to land just past the wait's own deadline
    http = _Http([_Resp([_ev("open", "o1"), _ev("keepalive", "k1")], raise_after=1, delay=0.15)])
    sub = _sub(tmp_path, http)
    assert sub.wait(0.2, threading.Event()) is False
    assert _state(tmp_path)["failures"] == 0


# --- replay + since discipline -----------------------------------------------------

def test_replayed_message_never_triggers_twice_and_since_tracks_message_ids(tmp_path):
    http = _Http([
        _Resp([_ev("open", "o1"), _ev("message", "m1")]),
        # the reconnect replays m1 (ntfy's `since` is inclusive of cached history),
        # then a keepalive, then a genuinely new message
        _Resp([_ev("open", "o2"), _ev("message", "m1"), _ev("keepalive", "k9"),
               _ev("message", "m2")]),
    ])
    sub = _sub(tmp_path, http)
    assert sub.wait(30, threading.Event()) is True
    assert sub.wait(30, threading.Event()) is True
    assert _state(tmp_path)["pokes"] == 2
    # the second connect asked since the MESSAGE id, never a keepalive/open id
    assert http.calls[1]["params"] == {"since": "m1"}
    assert sub._since == "m2"


# --- failure posture ---------------------------------------------------------------

def test_dead_server_marks_disconnected_keeps_retrying_and_never_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_scan, "_POKE_RETRY", 0.05)
    http = _Http([requests.ConnectionError("refused"), _Resp([], status=403),
                  requests.ConnectionError("refused")] * 3)
    sub = _sub(tmp_path, http)
    assert sub.wait(0.4, threading.Event()) is False
    st = _state(tmp_path)
    assert st["connected"] is False
    assert st["failures"] >= 2
    assert "refused" in st["last_error"] or "HTTP 403" in st["last_error"]
    assert len(http.calls) >= 3          # it kept trying inside the wait


def test_recovery_after_an_outage_stamps_a_new_connected_since(tmp_path, monkeypatch):
    monkeypatch.setattr(recording_scan, "_POKE_RETRY", 0.01)
    clock = {"t": 1000.0}
    http = _Http([requests.ConnectionError("down"),
                  _Resp([_ev("open", "o1"), _ev("message", "m1")])])
    sub = _sub(tmp_path, http, clock=lambda: clock["t"])
    clock["t"] = 1005.0
    assert sub.wait(30, threading.Event()) is True
    st = _state(tmp_path)
    assert st["connected"] is True and st["connected_since"] == 1005
    assert st["failures"] == 1


def test_unwritable_state_path_is_logged_not_fatal(tmp_path):
    http = _Http([_Resp([_ev("message", "m1")])])
    sub = recording_scan.PokeSubscription(
        "https://ntfy.test/obsidianai-scan", str(tmp_path / "nope" / "deep" / "x" / "poke.json"),
        http=http)
    # makedirs succeeds here; force a failure by pointing at a FILE as the directory
    (tmp_path / "f").write_text("x")
    sub.state_path = str(tmp_path / "f" / "poke.json")
    assert sub.wait(30, threading.Event()) is True   # the poke still counts


# --- the loop uses it ----------------------------------------------------------------

def test_loop_scans_on_a_poke_and_on_the_grid(monkeypatch):
    scans = []
    monkeypatch.setattr(recording_scan, "_STARTUP_DELAY", 0)
    monkeypatch.setattr(recording_scan, "_scan_profile",
                        lambda client, config, profile, *rest: scans.append(profile.id))
    monkeypatch.setattr(recording_scan, "_seconds_to_next_grid", lambda interval: 0.05)

    shutdown = threading.Event()
    waits = []

    class FakePoke:
        def __init__(self, url, state_path):
            self.url, self.state_path = url, state_path

        def wait(self, timeout, ev):
            waits.append(timeout)
            if len(waits) == 1:
                return True            # poked
            if len(waits) == 2:
                return False           # the grid tick
            shutdown.set()
            return False

    monkeypatch.setattr(recording_scan, "PokeSubscription", FakePoke)
    config = types.SimpleNamespace(
        recording_scan_interval=3600, recording_scan_root="/unused",
        recording_scan_poke_url="https://ntfy.test/obsidianai-scan",
        recording_scan_poke_state="")
    profile = types.SimpleNamespace(id="avernus", scan_recording_jobs=True)
    recording_scan.recording_scan_loop(object(), config, [profile], shutdown)
    # initial scan + one after the poke + one after the grid tick
    assert scans == ["avernus", "avernus", "avernus"]
    assert waits == [0.05, 0.05, 0.05]


def test_loop_without_a_poke_url_sleeps_on_the_grid_only(monkeypatch):
    scans = []
    monkeypatch.setattr(recording_scan, "_STARTUP_DELAY", 0)
    monkeypatch.setattr(recording_scan, "_scan_profile",
                        lambda client, config, profile, *rest: scans.append(profile.id))
    monkeypatch.setattr(recording_scan, "_seconds_to_next_grid", lambda interval: 0.01)
    monkeypatch.setattr(recording_scan, "PokeSubscription",
                        lambda *a, **k: pytest.fail("no subscription without a URL"))
    shutdown = threading.Event()
    orig_wait = shutdown.wait

    def counting_wait(t):
        if len(scans) >= 2:
            shutdown.set()
        return orig_wait(t)
    shutdown.wait = counting_wait
    config = types.SimpleNamespace(recording_scan_interval=3600, recording_scan_root="/unused",
                                   recording_scan_poke_url="", recording_scan_poke_state="")
    profile = types.SimpleNamespace(id="meetings", scan_recording_jobs=True)
    recording_scan.recording_scan_loop(object(), config, [profile], shutdown)
    assert scans == ["meetings", "meetings"]
