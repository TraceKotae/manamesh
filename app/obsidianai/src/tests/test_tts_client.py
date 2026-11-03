"""The speech portal's client (worker/tts_client.py) against a stand-in portal on loopback: a status
poll or an audio fetch whose connection closes with no answer is asked again, a portal that stays
unreachable still fails the job, and the submit is never sent twice.

On 2026-11-03 one poll for an answer being read aloud found its connection closed with no answer; the
client had no second try, and the job failed nine minutes before the portal finished the audio
([[obsidianai-tts-poll-drop]]). The stand-in closes a connection that way — the request read, nothing
sent back — and keeps its connections open between calls, as uvicorn does.

Hermetic: loopback only, and the client's waits (its 2 s between polls, urllib3's backoff) are
recorded instead of slept.
"""
import http.server
import json
import logging
import socketserver
import threading
import time
from types import SimpleNamespace

import pytest
import requests

from tts_client import TtsClient


class Portal(http.server.BaseHTTPRequestHandler):
    """Answers each call with the next step of `script` and keeps each call's method and path."""
    protocol_version = "HTTP/1.1"   # a connection stays open between calls, as uvicorn keeps it
    script = []
    seen = []

    def _step(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        Portal.seen.append((self.command, self.path))
        step = Portal.script.pop(0)
        if step == "drop":   # closed with no answer: the client reads RemoteDisconnected
            self.close_connection = True
            return
        body = b"OPUS" if step == "audio" else json.dumps(step).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        self._step()

    def do_POST(self):  # noqa: N802
        self._step()

    def log_message(self, *_):
        pass


@pytest.fixture()
def portal(monkeypatch):
    waits = []
    monkeypatch.setattr(time, "sleep", waits.append)
    Portal.script, Portal.seen = [], []
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Portal)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{srv.server_address[1]}", waits=waits)
    srv.shutdown()
    srv.server_close()


def test_a_poll_and_a_fetch_that_lose_their_connection_are_asked_again(portal, caplog):
    Portal.script = [{"job_id": "j1"}, {"status": "processing"}, "drop", {"status": "done"},
                     "drop", "audio"]
    with caplog.at_level(logging.WARNING, logger="urllib3.connectionpool"):
        audio = TtsClient(portal.url).synthesise("Hallo.", target="ephemeral")

    assert audio == b"OPUS"
    assert Portal.seen == [("POST", "/jobs")] + [("GET", "/jobs/j1")] * 3 + [("GET", "/jobs/j1/audio")] * 2
    # The worker's journal is the one place a second try shows: urllib3's own WARNING, once per try.
    retries = [r.getMessage() for r in caplog.records if r.name == "urllib3.connectionpool"]
    assert len(retries) == 2 and all(m.startswith("Retrying (") for m in retries)


def test_a_portal_that_stays_unreachable_still_fails_the_job(portal):
    Portal.script = [{"job_id": "j1"}] + ["drop"] * 6
    with pytest.raises(requests.ConnectionError, match="Max retries exceeded"):
        TtsClient(portal.url).synthesise("Hallo.", target="ephemeral")

    assert Portal.seen == [("POST", "/jobs")] + [("GET", "/jobs/j1")] * 6   # the poll and five more
    assert portal.waits == [2, 4, 8, 16]                                      # 30 s between them in all


def test_a_submit_that_loses_its_connection_is_never_sent_twice(portal):
    Portal.script = ["drop", {"job_id": "j1"}]
    with pytest.raises(requests.ConnectionError):
        TtsClient(portal.url).synthesise("Hallo.", target="ephemeral")

    assert Portal.seen == [("POST", "/jobs")]   # a submit sent twice renders twice
