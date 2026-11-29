"""The api's access log keeps the requests that failed ([[obsidianai-api-access-log]]).

uvicorn writes a line for every request it answers, and the worker's six loops each ask the api for
a pending job every 2 s, so those lines were nearly all the container's journal. A request that went
well now leaves none; one that failed still does. The last test runs the real server, built by the
function main runs it with, on a loopback socket: the record is uvicorn's to shape, not the test's.

Hermetic: stub state (no Matrix, no lifespan), a loopback socket only.
"""
import logging
import threading
import time
import types
import urllib.error
import urllib.request

import pytest

main = pytest.importorskip("main")  # backend entrypoint; needs fastapi/uvicorn/nio


def _record(*args):
    return logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                             '%s - "%s %s HTTP/%s" %d', args, None)


@pytest.mark.parametrize("status,kept", [(200, False), (204, False), (304, False), (399, False),
                                         (400, True), (404, True), (409, True), (500, True)])
def test_a_request_keeps_its_line_when_it_failed(status, kept):
    record = _record("127.0.0.1:40000", "GET", "/api/jobs/pending", "1.1", status)
    assert main.failed_requests_only(record) is kept


def test_a_line_of_another_shape_keeps_it():
    """uvicorn's websocket line, and any call whose shape changed: noise rather than silence."""
    websocket = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                                  '%s - "WebSocket %s" [accepted]', ("127.0.0.1:40000", "/ws"), None)
    assert main.failed_requests_only(websocket) is True
    assert main.failed_requests_only(_record("127.0.0.1:40000", "GET", "/", "1.1", "204")) is True


class _Db:
    async def is_worker_online(self, timeout):
        return True

    async def count_pending_jobs(self):
        return 0


class _Lines(logging.Handler):
    """Every line uvicorn's access logger passes on to its handlers."""

    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # no proxy from the env


def _get(port, path):
    try:
        with _DIRECT.open(f"http://127.0.0.1:{port}{path}", timeout=5) as reply:
            return reply.status
    except urllib.error.HTTPError as refused:
        return refused.code


def test_the_real_server_logs_the_request_that_failed_and_no_other():
    sock = main.listen("127.0.0.1", 0)
    port = sock.getsockname()[1]
    app = main.create_app(types.SimpleNamespace(log_level="WARNING", worker_heartbeat_timeout=60))
    app.state.db = _Db()
    server = main.api_server(main.by_socket(app, sock.getsockname()), lifespan="off")
    access = logging.getLogger("uvicorn.access")
    lines = _Lines()
    access.addHandler(lines)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline and thread.is_alive(), "the server did not start"
            time.sleep(0.05)
        assert _get(port, "/api/health") == 200
        assert _get(port, "/api/nowhere") == 404
    finally:
        server.should_exit = True
        thread.join(10)
        access.removeHandler(lines)
        access.removeFilter(main.failed_requests_only)
    assert not thread.is_alive()
    # uvicorn logs a request as its answer's head goes out, so both lines were written by now.
    assert len(lines.lines) == 1, lines.lines
    assert lines.lines[0].endswith('"GET /api/nowhere HTTP/1.1" 404'), lines.lines
