"""imagegen-control, fired branch by branch against a stand-in supervisor on a real unix socket.

The stand-in records what reaches it, so every refusal is also proven to reach NOTHING — the
property that makes a one-verb daemon safe to put behind a wall button.
"""
import http.client
import json
import os
import socket
import socketserver
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler

import imagegen_control as ic


class FakeSupervisor:
    """imagegen's supervisor, reduced to what the daemon talks to: POST /_session/stop."""

    def __init__(self, path, status=202, body=b'{"state": "stopping"}'):
        self.seen = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                outer.seen.append({"method": "POST", "path": self.path,
                                   "body": self.rfile.read(n), "origin": self.headers.get("Origin")})
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        class S(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True

        self.srv = S(path, H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR", "/tmp"))
        self.sup = os.path.join(self.dir.name, "sup.sock")

    def tearDown(self):
        self.dir.cleanup()


class Release(Base):
    def _with(self, status, body):
        fake = FakeSupervisor(self.sup, status, body)
        try:
            return ic.release(self.sup), fake.seen
        finally:
            fake.close()

    def test_a_stop_is_forced_and_carries_no_origin(self):
        (code, body), seen = self._with(202, b'{"state": "stopping"}')
        self.assertEqual((code, body), (202, {"state": "stopping"}))
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["path"], "/_session/stop")
        self.assertEqual(json.loads(seen[0]["body"]), {"force": True})
        self.assertIsNone(seen[0]["origin"])

    def test_no_session_is_relayed_as_it_came(self):
        (code, body), _ = self._with(409, b'{"error": "no session to end"}')
        self.assertEqual((code, body), (409, {"error": "no session to end"}))

    def test_any_other_answer_is_a_502_that_names_it(self):
        for status in (403, 500, 503):
            os.path.exists(self.sup) and os.unlink(self.sup)
            (code, body), _ = self._with(status, b'{"error": "x"}')
            self.assertEqual(code, 502)
            self.assertIn(str(status), body["error"])

    def test_a_202_that_is_not_json_is_not_believed(self):
        (code, body), _ = self._with(202, b"<html>")
        self.assertEqual(code, 502)

    def test_an_absent_supervisor_is_named(self):
        code, body = ic.release(self.sup)
        self.assertEqual(code, 502)
        self.assertIn("did not answer", body["error"])


class EndToEnd(Base):
    """The daemon on a socket bound the way systemd binds it, spoken to the way nginx speaks."""

    def setUp(self):
        super().setUp()
        self.fake = FakeSupervisor(self.sup)
        self.ctl = os.path.join(self.dir.name, "release.sock")
        lst = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        lst.bind(self.ctl)
        lst.listen(8)
        self.srv = ic.serve(lst, self.sup)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.fake.close()
        super().tearDown()

    def _ask(self, method, path, body=None, headers=None):
        conn = ic.UnixHTTPConnection(self.ctl)
        conn.request(method, path, body=body, headers=headers or {})
        r = conn.getresponse()
        out = (r.status, json.loads(r.read()))
        conn.close()
        return out

    def test_the_verb_ends_the_session(self):
        self.assertEqual(self._ask("POST", "/v1/release"), (202, {"state": "stopping"}))
        self.assertEqual([s["path"] for s in self.fake.seen], ["/_session/stop"])

    def test_refusals_reach_nothing(self):
        self.assertEqual(self._ask("GET", "/v1/release")[0], 405)
        self.assertEqual(self._ask("POST", "/v1/release", body=b'{"force": false}')[0], 400)
        self.assertEqual(self._ask("POST", "/v1/release?x=1")[0], 404)
        self.assertEqual(self._ask("POST", "/_session/stop")[0], 404)
        self.assertEqual(self._ask("POST", "/v1/release", headers={"Transfer-Encoding": "chunked"},
                                   body=iter([b"x"]))[0], 400)
        self.assertEqual(self.fake.seen, [])


class Activation(unittest.TestCase):
    def test_without_systemds_socket_it_refuses_by_name(self):
        env = dict(os.environ)
        try:
            os.environ.pop("LISTEN_FDS", None)
            os.environ.pop("LISTEN_PID", None)
            with self.assertRaises(SystemExit) as cm:
                ic.listening_socket()
            self.assertIn("REFUSED", str(cm.exception))
        finally:
            os.environ.clear()
            os.environ.update(env)


if __name__ == "__main__":
    unittest.main()
