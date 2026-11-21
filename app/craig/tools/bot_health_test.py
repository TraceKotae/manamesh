#!/usr/bin/env python3
"""checks.craig-bot-health (app/craig/bot-health-check.nix): app/craig/config/bot-health.cjs, the
bot container's health check, run by node against a stand-in for the bot's control API — every
verdict once: connected; a shard disconnected, resuming, or not askable; no shards; fewer spawned
than Discord asked for; the API answering an error, no JSON, no list; nobody listening; an API
that hangs; the API switched off. The stand-in answers `GET /shards` in the shape the pinned
build's control module gives (a5a6de69: apps/bot/src/sharding/modules/control.ts, getShardInfo).

Run: BOT_HEALTH=<the script> NODE=<node binary> python3 bot_health_test.py
"""

import http.server
import json
import os
import socket
import subprocess
import threading
import time
import unittest

SCRIPT = os.environ["BOT_HEALTH"]
NODE = os.environ["NODE"]


def shard(i, ready=True, status="ready"):
    # the manager's fields, then what the shard itself says (getShardInfo's spread)
    return {"id": i, "process": 4000 + i, "managerStatus": "ready", "ready": ready,
            "respawnWhenAvailable": False, "lastActivity": 1763740000000,
            "status": status, "guilds": 3, "latency": 41, "uptime": 812.5, "recordings": 0}


class ControlAPI:
    """The bot's control API, driven per test: answers (code, body-or-raw-bytes), or hangs."""

    def __init__(self):
        self.answer = (200, {"spawned": 1, "total": 1, "shards": [shard(0)]})
        self.hang_s = 0
        self.requests = []
        api = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                api.requests.append({"method": "GET", "path": self.path, "host": self.headers.get("Host"),
                                     "authorization": self.headers.get("Authorization")})
                if api.hang_s:
                    time.sleep(api.hang_s)
                    return
                code, body = api.answer
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class BotHealthTest(unittest.TestCase):
    def setUp(self):
        self.api = ControlAPI()

    def tearDown(self):
        self.api.stop()

    def check(self, port=None, **env_extra):
        env = {"PATH": "/nonexistent", "BOT_HEALTH_TIMEOUT_MS": "500"}
        if port is not False:
            env["BOT_CONTROL_PORT"] = str(port or self.api.port)
        env.update(env_extra)
        t0 = time.monotonic()
        p = subprocess.run([NODE, SCRIPT], env=env, capture_output=True, text=True, timeout=30)
        self.took = time.monotonic() - t0
        return p.returncode, (p.stdout + p.stderr).strip()

    def assert_unhealthy(self, needle, **kw):
        code, out = self.check(**kw)
        self.assertEqual(code, 1, out)
        self.assertIn(needle, out)
        self.assertEqual(len(out.splitlines()), 1, f"one line for docker's log, got: {out!r}")
        return out

    # ---- healthy ----
    def test_one_shard_connected(self):
        code, out = self.check()
        self.assertEqual((code, out), (0, "1 shard(s) connected to Discord"))
        self.assertEqual(self.api.requests, [{"method": "GET", "path": "/shards",
                                              "host": f"127.0.0.1:{self.api.port}", "authorization": None}])

    def test_two_shards_connected(self):
        self.api.answer = (200, {"spawned": 2, "total": 2, "shards": [shard(0), shard(1)]})
        code, out = self.check()
        self.assertEqual((code, out), (0, "2 shard(s) connected to Discord"))

    # ---- a shard that is not there ----
    def test_a_shard_disconnected(self):
        self.api.answer = (200, {"spawned": 2, "total": 2,
                                 "shards": [shard(0), shard(1, ready=False, status="disconnected")]})
        self.assertEqual(self.assert_unhealthy("shard 1: disconnected"), "shard 1: disconnected")

    def test_ready_by_the_manager_but_resuming(self):
        self.api.answer = (200, {"spawned": 1, "total": 1, "shards": [shard(0, ready=True, status="resuming")]})
        self.assert_unhealthy("shard 0: resuming")

    def test_said_ready_but_the_manager_saw_it_drop(self):
        self.api.answer = (200, {"spawned": 1, "total": 1, "shards": [shard(0, ready=False, status="ready")]})
        self.assert_unhealthy("shard 0: ready")

    def test_a_shard_that_cannot_be_asked(self):
        self.api.answer = (200, {"spawned": 1, "total": 1, "shards": [
            {"id": 0, "process": None, "managerStatus": "idle", "ready": False, "respawnWhenAvailable": False,
             "lastActivity": 0, "error": "Shard is not running."}]})
        self.assert_unhealthy("shard 0: Shard is not running.")

    def test_no_shards(self):
        self.api.answer = (200, {"spawned": 0, "total": 1, "shards": []})
        self.assert_unhealthy("no shards")

    def test_fewer_spawned_than_discord_asked_for(self):
        self.api.answer = (200, {"spawned": 1, "total": 2, "shards": [shard(0)]})
        self.assert_unhealthy("1 of 2 shards spawned")

    # ---- an API that does not answer as it should ----
    def test_http_error(self):
        self.api.answer = (500, {"error": "Internal Server Error"})
        self.assert_unhealthy("control API answered HTTP 500")

    def test_refused(self):
        self.api.answer = (403, {"error": "Forbidden"})
        self.assert_unhealthy("control API answered HTTP 403")

    def test_not_json(self):
        self.api.answer = (200, b"<html>no</html>")
        self.assert_unhealthy("not JSON")

    def test_no_shard_list(self):
        self.api.answer = (200, {"ok": True})
        self.assert_unhealthy("without a shard list")

    def test_nobody_listening(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            closed = s.getsockname()[1]
        self.assert_unhealthy("control API unread: ECONNREFUSED", port=closed)

    def test_an_api_that_hangs(self):
        self.api.hang_s = 5
        self.assert_unhealthy("control API unread: TimeoutError")
        self.assertLess(self.took, 3, f"the check took {self.took:.1f}s against a hanging API")

    def test_the_api_switched_off(self):
        self.assert_unhealthy("BOT_CONTROL_PORT is not set", port=False)
        self.assertEqual(self.api.requests, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
