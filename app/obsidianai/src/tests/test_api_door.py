"""The mesh reaches the api's health and nothing else ([[obsidianai-api-door-closed]], ADR-0030
amended 2026-10-25). One server listens on two sockets (main.bind_sockets): the backend's, every
route, on loopback; the probe's, on the port the mesh policy opens. A connection reaches the
backend only when the kernel accepted it on the backend's socket; every other one reaches the
probe app, which has one route.

The walks read the routes the backend actually registers, so a route added later is refused at the
probe without an edit here. The last test runs the real server on two real loopback sockets — the
address a connection was accepted on is uvicorn's to report, not the test's to fake.

Hermetic: stub state (no Matrix, no lifespan), loopback sockets only.
"""
import asyncio
import re
import socket
import threading
import time
import types
import urllib.error
import urllib.request

import httpx
import pytest

main = pytest.importorskip("main")  # backend entrypoint; needs fastapi/uvicorn/nio
# Since FastAPI 0.137 an app's `routes` is a tree that holds an included router as one node, and
# FastAPI calls it internal; `iter_route_contexts` (0.137.2) is its public walk of every route the
# app serves, each at its full path, prefix included. A walk of `app.routes` itself sees the docs'
# and the schema's routes alone.
from fastapi.routing import iter_route_contexts

BACKEND = ("127.0.0.1", 8101)
PROBE = ("100.94.253.88", 8100)   # the peer's mesh address, as a connection there reports it


class _Db:
    async def is_worker_online(self, timeout):
        return True

    async def count_pending_jobs(self):
        return 0


def _settings(**overrides):
    base = dict(log_level="WARNING", worker_heartbeat_timeout=60,
                api_host="127.0.0.1", api_port=8101, probe_host="0.0.0.0", probe_port=8100)
    base.update(overrides)
    return types.SimpleNamespace(**base)


def _backend():
    app = main.create_app(_settings())
    app.state.db = _Db()
    return app


class _Spy:
    """The backend, counting every request that reaches it."""

    def __init__(self, app):
        self.app, self.state, self.paths = app, app.state, []

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            self.paths.append(scope["path"])
        await self.app(scope, receive, send)


def _every_route(app):
    """(method, path) for every route the backend registers, its parameters filled in."""
    for route in iter_route_contexts(app.routes):
        for method in sorted(route.methods or ()):
            yield method, re.sub(r"\{[^}]+\}", "x", route.path)


def _ask(asgi, address, method, path):
    async def go():
        transport = httpx.ASGITransport(app=asgi, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport,
                                     base_url=f"http://{address[0]}:{address[1]}") as client:
            return await client.request(method, path)
    return asyncio.run(go())


def test_the_probe_has_one_route():
    probe = main.create_probe_app(_backend())
    assert [(r.path, r.methods) for r in iter_route_contexts(probe.routes)] == [("/api/health", {"GET"})]


def test_the_probe_answers_the_backends_health():
    backend = _backend()
    reply = _ask(main.by_socket(backend, BACKEND), PROBE, "GET", "/api/health")
    assert reply.status_code == 200
    assert reply.json() == {"status": "ok", "worker_online": True, "pending_jobs": 0}


def test_every_other_route_is_refused_at_the_probe():
    spy = _Spy(_backend())
    asgi = main.by_socket(spy, BACKEND)
    routes = [r for r in _every_route(spy.app) if r != ("GET", "/api/health")]
    assert len(routes) > 16, routes   # the router's, the docs' and the schema's, at the least
    for method, path in routes:
        reply = _ask(asgi, PROBE, method, path)
        assert reply.status_code in (404, 405), (method, path, reply.status_code)
    assert spy.paths == [], "a request at the probe reached the backend"


def test_the_same_routes_reach_the_backend_on_its_socket():
    # The control: without it, a door that refused everything would pass the test above.
    spy = _Spy(_backend())
    asgi = main.by_socket(spy, BACKEND)
    routes = list(_every_route(spy.app))
    for method, path in routes:
        _ask(asgi, BACKEND, method, path)
    assert len(spy.paths) == len(routes)
    assert _ask(asgi, BACKEND, "GET", "/openapi.json").status_code == 200


def test_a_connection_with_no_address_reaches_the_probe():
    spy = _Spy(_backend())
    sent = []

    async def go():
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                 "method": "GET", "path": "/openapi.json", "raw_path": b"/openapi.json",
                 "query_string": b"", "headers": [], "server": None, "client": None,
                 "scheme": "http", "root_path": ""}

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)
        await main.by_socket(spy, BACKEND)(scope, receive, send)
    asyncio.run(go())
    assert sent[0]["status"] == 404 and spy.paths == []


@pytest.mark.parametrize("host", ["0.0.0.0", "100.94.253.88", "172.31.250.2", "localhost", ""])
def test_a_backend_off_loopback_is_refused_before_anything_binds(host, monkeypatch):
    monkeypatch.setattr(main, "listen", lambda *a: pytest.fail("bound before the refusal"))
    with pytest.raises(SystemExit, match="not a loopback address"):
        main.bind_sockets(_settings(api_host=host))


def test_one_port_for_both_is_refused(monkeypatch):
    monkeypatch.setattr(main, "listen", lambda *a: pytest.fail("bound before the refusal"))
    with pytest.raises(SystemExit, match="a socket of its own"):
        main.bind_sockets(_settings(api_port=8100, probe_port=8100))


def _free_ports():
    with socket.socket() as a, socket.socket() as b:
        a.bind(("127.0.0.1", 0))
        b.bind(("127.0.0.1", 0))
        return a.getsockname()[1], b.getsockname()[1]


_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # no proxy from the env


def _get(port, path):
    try:
        with _DIRECT.open(f"http://127.0.0.1:{port}{path}", timeout=5) as reply:
            return reply.status
    except urllib.error.HTTPError as refused:
        return refused.code


def test_the_real_server_on_its_two_sockets():
    import uvicorn

    backend_port, probe_port = _free_ports()
    settings = _settings(api_port=backend_port, probe_host="127.0.0.1", probe_port=probe_port)
    backend_sock, probe_sock = main.bind_sockets(settings)
    app = _backend()
    server = uvicorn.Server(uvicorn.Config(main.by_socket(app, backend_sock.getsockname()),
                                           lifespan="off", log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [backend_sock, probe_sock]})
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline and thread.is_alive(), "the server did not start"
            time.sleep(0.05)
        assert (_get(probe_port, "/api/health"), _get(backend_port, "/api/health")) == (200, 200)
        for path in ("/openapi.json", "/docs", "/api/jobs/pending", "/api/conversations/x"):
            assert _get(probe_port, path) == 404, path
        assert _get(backend_port, "/openapi.json") == 200
    finally:
        server.should_exit = True
        thread.join(10)
    assert not thread.is_alive()
