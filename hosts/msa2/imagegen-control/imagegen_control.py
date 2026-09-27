#!/usr/bin/env python3
"""imagegen-control — the wall's button that ends an imagegen session ([[imagegen-wall-release]]).

ONE verb: POST /v1/release asks imagegen's supervisor to end its session, whatever is rendering —
`POST /_session/stop {"force": true}` on the supervisor's unix socket, the end hosts/msa2/dgpu.md
documents (Daniel, 2026-09-27: "button pressed - shutdown imagegen"). The supervisor reaps
ComfyUI, asks the card whether it went back to sleep and gives up the card's turn; the pod and its
page stay up for the next Start. While the session is still waiting for the card, the same call
cancels the wait. The supervisor's answer is relayed as it came — 202, or 409 "no session to end" —
and anything else it says, or its silence, is a 502 that names it.

NO BEARER, BY DESIGN (ADR-0067's amendment of 2026-09-27): the listening socket belongs to systemd
(hosts/msa2/imagegen-control.nix), `root:nginx 0660`, in a directory mounted into the hub container
and nowhere else. Whoever can connect is the hub's nginx or root on msa2, and root could end a
session by hand anyway. There is no port, so nothing on the mesh can reach it whatever a policy
says. The hub's route refuses other sites' requests before they get here (app/hub/container.nix).

Run by systemd with the listening socket as fd 3 (socket activation, Accept=no):
    imagegen_control.py <supervisor.sock>
Self-test: imagegen_control.py --self-test (also run at every start — a control daemon's dangerous
state is a silent wrong answer on its one verb).
"""
import http.client
import json
import os
import socket
import socketserver
import sys
from http.server import BaseHTTPRequestHandler

VERB = "/v1/release"
STOP_PATH = "/_session/stop"
STOP_BODY = b'{"force": true}'
RELAYED = (202, 409)          # the supervisor's two answers to a stop, passed through as they are


class UnixHTTPConnection(http.client.HTTPConnection):
    """http.client over a unix socket — the supervisor has no network, only its socket."""

    def __init__(self, path: str, timeout: float = 20.0):
        super().__init__("imagegen", timeout=timeout)
        self._path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        try:
            s.connect(self._path)
        except OSError:
            s.close()
            raise
        self.sock = s


def release(sup_path: str) -> tuple:
    """Ask the supervisor to end its session -> (status, body). Never raises: a supervisor that
    cannot be reached is an answer too, and the wall must be able to say it."""
    try:
        conn = UnixHTTPConnection(sup_path)
        try:
            # No Origin header: the supervisor lets a non-browser client on an allowed path through,
            # and refuses a browser's cross-site write — this is the former, by construction.
            conn.request("POST", STOP_PATH, body=STOP_BODY,
                         headers={"Content-Type": "application/json", "Host": "imagegen"})
            resp = conn.getresponse()
            status, raw = resp.status, resp.read()
        finally:
            conn.close()
    except OSError as exc:
        return 502, {"error": ("imagegen's supervisor did not answer — %s: %s" % (type(exc).__name__, exc))[:200]}
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    if status in RELAYED and isinstance(body, dict):
        return status, body
    return 502, {"error": ("the supervisor answered %d: %s" % (status, raw[:120].decode("utf-8", "replace"))).strip()}


def route(method: str, path: str, length: int, sup_path: str, releaser=release) -> tuple:
    """Pure (self-tested): the request -> (status, body). The one verb, and a refusal for
    everything else — an argument this daemon does not understand is refused, never dropped."""
    if path != VERB:
        return 404, {"error": "unknown path"}
    if method != "POST":
        return 405, {"error": "POST only"}
    if length:
        return 400, {"error": "the release takes no arguments"}
    return releaser(sup_path)


def make_handler(sup_path: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "imagegen-control"

        def _handle(self, method: str):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if self.headers.get("Transfer-Encoding"):
                n = -1                        # a chunked body is a body too — refused, never read
            code, body = route(method, self.path, n, sup_path)
            if self.path == VERB and method == "POST" and not n:
                # One line per use of the verb — the journal is the audit trail of the wall's taps.
                print("[imagegen-control] release -> %d %s" % (code, json.dumps(body)[:160]), flush=True)
            blob = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(blob)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(blob)

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def log_message(self, fmt, *args):  # per-request noise off; the verb logs itself above
            pass

    return Handler


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def serve(listener: socket.socket, sup_path: str) -> Server:
    """A server on a socket someone else bound — systemd in production, a test in the gate."""
    srv = Server(None, make_handler(sup_path), bind_and_activate=False)
    srv.socket.close()
    srv.socket = listener
    return srv


def listening_socket() -> socket.socket:
    """sd_listen_fds(3): the socket systemd bound for this service. Absent = refused by name."""
    if os.environ.get("LISTEN_PID") != str(os.getpid()) or int(os.environ.get("LISTEN_FDS") or 0) != 1:
        raise SystemExit("REFUSED: no listening socket from systemd (LISTEN_PID/LISTEN_FDS) — "
                         "imagegen-control runs from imagegen-control.socket, never by hand")
    return socket.socket(fileno=3)


def _self_test():
    fails = []

    def check(name, got, want):
        if got != want:
            fails.append("%s: got %r want %r" % (name, got, want))

    calls = []

    def fake(path):
        calls.append(path)
        return 202, {"state": "stopping"}

    check("the verb reaches the supervisor", route("POST", VERB, 0, "/s", fake), (202, {"state": "stopping"}))
    check("…with the path it was given", calls, ["/s"])
    check("GET on the verb is refused", route("GET", VERB, 0, "/s", fake)[0], 405)
    check("an unknown path is refused", route("POST", "/v1/release/x", 0, "/s", fake)[0], 404)
    check("a query string is an unknown path", route("POST", VERB + "?force=0", 0, "/s", fake)[0], 404)
    check("a body is refused, not dropped", route("POST", VERB, 7, "/s", fake)[0], 400)
    check("an unreadable length is refused", route("POST", VERB, -1, "/s", fake)[0], 400)
    check("no refusal reached the supervisor", calls, ["/s"])
    check("a missing supervisor socket is a named 502",
          release("/nonexistent/imagegen-control-self-test.sock")[0], 502)
    if fails:
        print("imagegen-control self-test: FAILED %d of 9\n  " % len(fails) + "\n  ".join(fails), file=sys.stderr)
        sys.exit(1)
    print("imagegen-control self-test: 9/9 — the one verb, its refusals, an absent supervisor", flush=True)


def main():
    _self_test()
    if "--self-test" in sys.argv:
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: imagegen_control.py <supervisor.sock>")
    sup_path = sys.argv[1]
    srv = serve(listening_socket(), sup_path)
    print("[imagegen-control] serving the release verb; supervisor at %s" % sup_path, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
