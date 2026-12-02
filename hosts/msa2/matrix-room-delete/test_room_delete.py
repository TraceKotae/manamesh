"""Every way a room-delete request can go, against a stand-in Synapse (checks.matrix-room-delete).

The driver runs against a stand-in for Synapse's client listener: a login that can be refused, a
token that can be stale, rooms of every kind, a delete whose status can end, fail or never end, the
helper's own older devices among another of @svc-admin's. The handler runs as msa2 runs it, with a
stand-in `docker` that runs the real driver from its stdin against the same stand-in and writes down
the command line it was given — on which the password must never be.
"""
import io
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import driver        # noqa: E402
import room_delete   # noqa: E402

BOT = "@obsidianai:matrix.manamesh.org"
SVC = "@svc-admin:matrix.manamesh.org"
V12 = "!" + "A" * 21 + "b_-" + "9" * 19          # room version 12's shape: 43 characters
OLD = "!abcDEFghiJKLmnopQR:matrix.manamesh.org"   # an older room's


class Synapse:
    """What the stand-in answers, and what it was asked."""

    def __init__(self):
        self.password = "pw"
        self.tokens = {"good"}
        self.login_status = None             # None: logins work; an int: the status each login gets
        self.rooms = {}                      # room id -> details; absent -> 404
        self.status_plan = {}                # room id -> statuses the delete's status walks through
        self.delete_status = 200
        self.devices = [
            {"device_id": "ROOMDELETEOLD1", "display_name": driver.DEVICE_NAME},
            {"device_id": "ROOMDELETEOLD2", "display_name": driver.DEVICE_NAME},
            {"device_id": "MATRIXUSERS", "display_name": None},
        ]
        self.calls = []
        self.deletes = {}                    # delete id -> room id
        self.purged = []

    def workspace(self, room):
        self.rooms[room] = {"room_id": room, "creator": BOT, "room_type": None, "canonical_alias": None}
        return room


class Handler(BaseHTTPRequestHandler):
    synapse: Synapse = None

    def log_message(self, *args):
        pass

    def _send(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def _authed(self):
        token = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        if token not in self.synapse.tokens:
            self._send(401, {"errcode": "M_UNKNOWN_TOKEN", "error": "Invalid access token passed."})
            return False
        return True

    def _route(self, method):
        s = self.synapse
        path = urllib.parse.unquote(self.path)
        body = self._body() if method in ("POST", "DELETE") else None
        s.calls.append((method, path, body))
        if method == "POST" and path == "/_matrix/client/v3/login":
            if s.login_status:
                return self._send(s.login_status, {"errcode": "M_LIMIT_EXCEEDED", "error": "Too Many Requests",
                                                   "retry_after_ms": 300000})
            if body.get("password") != s.password:
                return self._send(403, {"errcode": "M_FORBIDDEN", "error": "Invalid username or password"})
            token = f"tok-{len(s.tokens)}"
            s.tokens.add(token)
            s.devices.append({"device_id": body["device_id"], "display_name": body.get("initial_device_display_name")})
            return self._send(200, {"access_token": token, "user_id": SVC, "device_id": body["device_id"]})
        if not self._authed():
            return
        if method == "GET" and path == f"/_synapse/admin/v2/users/{SVC}/devices":
            return self._send(200, {"devices": s.devices, "total": len(s.devices)})
        if method == "POST" and path == f"/_synapse/admin/v2/users/{SVC}/delete_devices":
            s.devices = [d for d in s.devices if d["device_id"] not in body["devices"]]
            return self._send(200, {})
        if method == "GET" and path.startswith("/_synapse/admin/v2/rooms/delete_status/"):
            room = s.deletes[path.rsplit("/", 1)[1]]
            plan = s.status_plan.setdefault(room, ["purging", "complete"])
            state = plan.pop(0) if len(plan) > 1 else plan[0]
            if state == "complete" and room not in s.purged:
                s.purged.append(room)
                s.rooms.pop(room, None)
            return self._send(200, {"status": state, "error": "boom" if state == "failed" else None})
        if path.startswith("/_synapse/admin/v1/rooms/") and method == "GET":
            room = path.removeprefix("/_synapse/admin/v1/rooms/")
            if room not in s.rooms:
                return self._send(404, {"errcode": "M_NOT_FOUND", "error": "Room not found"})
            return self._send(200, s.rooms[room])
        if path.startswith("/_synapse/admin/v2/rooms/") and method == "DELETE":
            room = path.removeprefix("/_synapse/admin/v2/rooms/")
            if s.delete_status != 200:
                return self._send(s.delete_status, {"errcode": "M_UNKNOWN", "error": "it broke"})
            did = f"d{len(s.deletes)}"
            s.deletes[did] = room
            return self._send(200, {"delete_id": did})
        return self._send(400, {"errcode": "M_UNRECOGNIZED", "error": path})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")


class StandIn(unittest.TestCase):
    def setUp(self):
        self.synapse = Synapse()
        handler = type("H", (Handler,), {"synapse": self.synapse})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        for name, value in (("BASE", self.base), ("POLL_EVERY", 0.01), ("POLL_FOR", 0.5)):
            patcher = mock.patch.object(driver, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_driver(self, rooms, token="", password="pw"):
        env = {"ROOMS": json.dumps(rooms), "CREATOR": BOT, "TOKEN": token, "PASSWORD": password}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), redirect_stdout(out):
            driver.main()
        answer = json.loads(out.getvalue())
        return {r["room"]: (r["outcome"], r["why"]) for r in answer["results"]}, answer

    def logins(self):
        return [c for c in self.synapse.calls if c[1] == "/_matrix/client/v3/login"]

    def deletes(self):
        return [c for c in self.synapse.calls if c[0] == "DELETE"]


class TestDriver(StandIn):
    def test_a_workspace_is_deleted_with_a_purge_and_its_status_read_to_the_end(self):
        room = self.synapse.workspace(V12)
        got, answer = self.run_driver([room], token="good")
        self.assertEqual(got, {room: ("deleted", "")})
        self.assertEqual(self.deletes(), [("DELETE", f"/_synapse/admin/v2/rooms/{room}", {"purge": True})])
        self.assertEqual(self.synapse.purged, [room])
        self.assertEqual(self.logins(), [])                      # the kept token served
        self.assertEqual(answer["token"], "good")

    def test_an_older_rooms_id_is_asked_for_encoded(self):
        room = self.synapse.workspace(OLD)
        got, _ = self.run_driver([room], token="good")
        self.assertEqual(got[room][0], "deleted")

    def test_a_room_synapse_does_not_know_is_gone(self):
        got, _ = self.run_driver([V12], token="good")
        self.assertEqual(got, {V12: ("gone", "Synapse does not know the room")})
        self.assertEqual(self.deletes(), [])

    def test_what_is_no_workspace_of_obsidianais_is_refused_untouched(self):
        s = self.synapse
        other = s.workspace("!" + "o" * 43)
        s.rooms[other]["creator"] = "@daniel:matrix.manamesh.org"
        space = s.workspace("!" + "s" * 43)
        s.rooms[space]["room_type"] = "m.space"
        main = s.workspace("!" + "m" * 43)
        s.rooms[main]["canonical_alias"] = "#obsidianai-daily:matrix.manamesh.org"
        got, _ = self.run_driver([other, space, main], token="good")
        self.assertEqual(got[other][0], "refused")
        self.assertIn("not by " + BOT, got[other][1])
        self.assertEqual(got[space], ("refused", "a Space"))
        self.assertEqual(got[main][0], "refused")
        self.assertIn("#obsidianai-daily", got[main][1])
        self.assertEqual(self.deletes(), [])

    def test_a_delete_that_fails_or_never_ends_or_is_refused_fails(self):
        s = self.synapse
        a, b = s.workspace("!" + "a" * 43), s.workspace("!" + "b" * 43)
        s.status_plan[a] = ["shutting_down", "failed"]
        s.status_plan[b] = ["purging"]                            # never ends
        got, _ = self.run_driver([a, b], token="good")
        self.assertEqual(got[a], ("failed", "Synapse's delete failed: boom"))
        self.assertEqual(got[b][0], "failed")
        self.assertIn("still 'purging' after", got[b][1])
        s.delete_status = 500
        c = s.workspace("!" + "c" * 43)
        got, _ = self.run_driver([c], token="good")
        self.assertEqual(got[c][0], "failed")
        self.assertIn("the delete: HTTP 500", got[c][1])

    def test_without_a_token_it_logs_in_once_on_a_device_of_its_own_and_drops_its_older_ones(self):
        rooms = [self.synapse.workspace("!" + c * 43) for c in "xy"]
        got, answer = self.run_driver(rooms)
        self.assertEqual({o for o, _ in got.values()}, {"deleted"})
        [(_, _, body)] = self.logins()
        self.assertTrue(body["device_id"].startswith("ROOMDELETE"))
        self.assertEqual(body["initial_device_display_name"], driver.DEVICE_NAME)
        self.assertNotIn(answer["token"], ("", "good"))
        left = [d["device_id"] for d in self.synapse.devices]
        self.assertEqual(left, ["MATRIXUSERS", body["device_id"]])  # matrix-users' own device untouched
        self.assertTrue(any("deleted 2 older device(s)" in n for n in answer["notes"]))

    def test_a_refused_token_is_replaced_by_one_login(self):
        room = self.synapse.workspace(V12)
        got, answer = self.run_driver([room], token="stale")
        self.assertEqual(got[room][0], "deleted")
        self.assertEqual(len(self.logins()), 1)
        self.assertIn(answer["token"], self.synapse.tokens)
        self.assertIn("the kept token was refused", answer["notes"])

    def test_a_refused_login_fails_every_room_with_synapses_words(self):
        rooms = [self.synapse.workspace("!" + c * 43) for c in "pq"]
        for status, words in ((429, "M_LIMIT_EXCEEDED"), (None, "M_FORBIDDEN")):
            if status is None:
                self.synapse.password = "rotated"                 # Synapse's, while sops still holds "pw"
            self.synapse.login_status = status
            got, _ = self.run_driver(rooms)
            self.assertEqual({o for o, _ in got.values()}, {"failed"})
            self.assertIn("refused @svc-admin's login", got[rooms[0]][1])
            self.assertIn(words, got[rooms[1]][1])
        self.assertEqual(self.deletes(), [])

    def test_no_answer_from_synapse_fails_what_is_left(self):
        done = self.synapse.workspace("!" + "d" * 43)
        got, _ = self.run_driver([done], token="good")
        self.assertEqual(got[done][0], "deleted")
        with mock.patch.object(driver, "BASE", "http://127.0.0.1:9"):   # nothing listens on discard's port
            got, _ = self.run_driver(["!" + "e" * 43, "!" + "f" * 43], token="good")
        self.assertEqual({o for o, _ in got.values()}, {"failed"})
        self.assertIn("Synapse gave no answer", got["!" + "f" * 43][1])


class TestHandler(StandIn):
    """room_delete.serve as msa2 runs it, the driver run through a stand-in docker."""

    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.argv_log = os.path.join(self.dir, "docker-argv")
        self.docker = os.path.join(self.dir, "docker")
        self.write_docker(f'export SYNAPSE={self.base} POLL_EVERY=0.01 POLL_FOR=0.5; exec "{sys.executable}" -I -')
        password = os.path.join(self.dir, "password")
        with open(password, "w") as fh:
            fh.write(self.synapse.password + "\n")
        self.cfg = {
            "docker": self.docker, "container": "matrix-synapse", "driver": os.path.join(HERE, "driver.py"),
            "password_file": password, "token_file": os.path.join(self.dir, "token"),
            "lock_file": os.path.join(self.dir, "lock"), "docker_config": os.path.join(self.dir, "dc"),
            "server": "matrix.manamesh.org", "creator": BOT, "max_rooms": 3,
            "per_room_seconds": 5, "start_seconds": 5,
        }

    def write_docker(self, last_line):
        with open(self.docker, "w") as fh:
            fh.write(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.argv_log}"\n{last_line}\n')
        os.chmod(self.docker, 0o755)

    def serve(self, request: bytes):
        out = io.BytesIO()
        code = room_delete.serve(self.cfg, io.BytesIO(request), out)
        return code, json.loads(out.getvalue())

    def ask(self, rooms):
        return self.serve((json.dumps({"rooms": rooms}) + "\n").encode())

    def test_a_request_is_answered_and_the_token_kept_root_only_for_the_next(self):
        a, b = self.synapse.workspace(V12), self.synapse.workspace(OLD)
        code, answer = self.ask([a, b, a])
        self.assertEqual(code, 0)
        self.assertEqual(answer, {"results": [{"room": a, "outcome": "deleted", "why": ""},
                                              {"room": b, "outcome": "deleted", "why": ""}]})
        token = pathlib.Path(self.cfg["token_file"]).read_text()
        self.assertIn(token, self.synapse.tokens)
        self.assertEqual(stat.S_IMODE(os.stat(self.cfg["token_file"]).st_mode), 0o600)
        argv = pathlib.Path(self.argv_log).read_text()
        self.assertIn("exec -i -e ROOMS -e CREATOR -e TOKEN -e PASSWORD matrix-synapse python3 -", argv)
        self.assertNotIn(self.synapse.password, argv)            # never on a command line
        self.assertNotIn(token, argv)
        c = self.synapse.workspace("!" + "c" * 43)
        self.assertEqual(self.ask([c])[0], 0)
        self.assertEqual(len(self.logins()), 1)                   # the second request used the kept token

    def test_a_refused_room_alone_is_no_failure_and_a_failed_one_is(self):
        s = self.synapse
        space = s.workspace("!" + "s" * 43)
        s.rooms[space]["room_type"] = "m.space"
        code, answer = self.ask([space, V12])
        self.assertEqual(code, 0)
        self.assertEqual([r["outcome"] for r in answer["results"]], ["refused", "gone"])
        bad = s.workspace("!" + "b" * 43)
        s.status_plan[bad] = ["failed"]
        code, answer = self.ask([bad])
        self.assertEqual(code, 1)
        self.assertEqual(answer["results"][0]["outcome"], "failed")

    def test_a_request_of_any_other_shape_is_refused_whole_and_runs_nothing(self):
        cases = {
            b"not json\n": "not JSON",
            b'{"rooms": []}\n': "names no rooms",
            b'["!a"]\n': "names no rooms",
            json.dumps({"rooms": ["!" + c * 43 for c in "abcd"]}).encode() + b"\n": "at most 3",
            json.dumps({"rooms": ["../../etc/passwd"]}).encode() + b"\n": "not a room id",
            json.dumps({"rooms": ["!abc:evil.example"]}).encode() + b"\n": "not a room id",
            json.dumps({"rooms": ["!" + "a" * 42]}).encode() + b"\n": "not a room id",
            json.dumps({"rooms": ["!" + "a" * 43 + "\n"]}).encode() + b"\n": "not a room id",
            json.dumps({"rooms": [7]}).encode() + b"\n": "not a room id",
            json.dumps({"rooms": [V12]}).encode(): "no request line",           # no newline: cut short
            b"{" + b" " * room_delete.MAX_LINE + b"}\n": "no request line",
        }
        for request, said in cases.items():
            code, answer = self.serve(request)
            self.assertEqual(code, 0, request[:40])
            self.assertIn(said, answer["error"], request[:40])
        self.assertFalse(os.path.exists(self.argv_log))           # docker never ran

    def test_a_driver_that_gives_no_answer_fails_every_room(self):
        rooms = ["!" + c * 43 for c in "gh"]
        sleep = shutil.which("sleep")
        for last_line, said in (("echo oops >&2; exit 3", "the driver ended 3 without an answer"),
                                ('echo \'{"results": "no"}\'', "the driver ended 0 without an answer"),
                                (f'exec "{sleep}" 30', "the driver gave no answer in 3 s"),
                                ('echo \'{"results": []}\'', "the driver said nothing of it")):
            self.cfg.update(per_room_seconds=1, start_seconds=1)
            self.write_docker(last_line)
            code, answer = self.ask(rooms)
            self.assertEqual(code, 1, last_line)
            self.assertEqual({r["outcome"] for r in answer["results"]}, {"failed"})
            self.assertEqual(answer["results"][1]["why"], said)

    def test_a_driver_that_cannot_start_fails_every_room(self):
        self.cfg["docker"] = os.path.join(self.dir, "no-such-docker")
        code, answer = self.ask([V12])
        self.assertEqual(code, 1)
        self.assertIn("could not be started", answer["results"][0]["why"])

    def test_both_room_shapes_are_room_ids_and_nothing_near_them_is(self):
        shape = room_delete.room_shape("matrix.manamesh.org")
        for good in (V12, OLD):
            self.assertTrue(shape.match(good), good)
        for bad in ("!" + "a" * 44, "!abc:matrix.manamesh.org.evil", "!ab/c:matrix.manamesh.org", "#alias:x",
                    "! " + "a" * 42, "!" + "a" * 43 + "\n"):
            self.assertIsNone(shape.match(bad), bad)


class TestShellless(unittest.TestCase):
    def test_the_driver_runs_as_docker_would_run_it_from_stdin(self):
        """`python3 -` with the file on stdin: no import of anything beside it, a usage error with no input."""
        done = subprocess.run([sys.executable, "-I", "-"], input=pathlib.Path(HERE, "driver.py").read_bytes(),
                              env={"PATH": "/var/empty"}, capture_output=True, timeout=30)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(b"KeyError: 'ROOMS'", done.stderr)


if __name__ == "__main__":
    unittest.main()
