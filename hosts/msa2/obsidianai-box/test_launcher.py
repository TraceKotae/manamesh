"""The launcher, every way a request can go, with stand-ins for its programs (checks.obsidianai-box).

No root and no KVM here: the launcher drops nothing when it is not root, and ./fake_box.py plays the
share daemons, the relays and the guest. The gateway is a stand-in on loopback that lists the
stand-ins the test says. What only msa2 shows — the box's uid, setpriv, the unit's fences, a real
guest — is the self-test's there (./box_check.py), fired after every landing that changes the box.
"""

import base64
import hashlib
import http.server
import io
import json
import os
import shutil
import socket
import socketserver
import sys
import tarfile
import tempfile
import threading
import time
import unittest

import doors_files
import launcher

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILES = {"daily": {"way_out": True, "tools": ["Bash", "Read", "WebFetch"], "todoist": True},
            "briefing": {"way_out": False, "tools": ["Read"]},
            # a chat room that reads a second repository beside its notes (ADR-0095 §2)
            "infra": {"way_out": True, "tools": ["Read"], "mounts": ["vault/_config"]}}
SESSION = "123e4567-e89b-12d3-a456-426614174000"


def tar_of(files, extra=()):
    """A tree as the worker hands it in: {path: bytes}, and any TarInfo besides."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path, data in files.items():
            info = tarfile.TarInfo(path)
            info.size, info.mode = len(data), 0o644
            tar.addfile(info, io.BytesIO(data))
        for info in extra:
            tar.addfile(info)
    return buf.getvalue()


class Gateway(http.server.BaseHTTPRequestHandler):
    """403 for a listed stand-in's GET, 401 for any other — the gateway's two answers that ask
    nothing of the API (app/obsidianai-gateway/config/forward.conf); and the same for a Todoist
    stand-in's DELETE on the Todoist path (nginx.conf), unless `todoist_lists` is off."""
    listed = set()
    list_all = False
    todoist_lists = True

    def answer(self, listed):
        auth = self.headers.get("Authorization", "")
        token = auth[len("Bearer "):] if auth.startswith("Bearer ") else ""
        ok = listed and (Gateway.list_all and token or token in Gateway.listed)
        self.send_response(403 if ok else 401)
        self.send_header("Server", "nginx")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):  # noqa: N802
        self.answer(self.path == "/v1/messages")

    def do_DELETE(self):  # noqa: N802
        self.answer(self.path == "/todoist/api/v1/tasks" and Gateway.todoist_lists)

    def log_message(self, *_):
        pass


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gw = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Gateway)
        cls.gw.daemon_threads = True
        threading.Thread(target=cls.gw.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.gw.shutdown()
        cls.gw.server_close()

    def setUp(self):
        Gateway.list_all = True
        Gateway.todoist_lists = True
        self.tmp = tempfile.mkdtemp(prefix="box-")
        t = self.tmp
        for d in ("runs", "instances", "locks", "conversations", "trees", "parked", "doors", "bin", "guest"):
            os.mkdir(os.path.join(t, d))
        for f in ("kernel", "initrd", "store.erofs"):
            open(os.path.join(t, "guest", f), "w").close()
        with open(os.path.join(t, "guest", "cmdline"), "w") as fh:
            fh.write("init=/x panic=0\n")
        tools = {}
        for role in ("virtiofsd", "socat", "monitor"):
            path = os.path.join(t, "bin", role)
            with open(path, "w") as fh:
                fh.write("#!/bin/sh\nexec %s %s %s \"$@\"\n" % (sys.executable, os.path.join(HERE, "fake_box.py"), role))
            os.chmod(path, 0o755)
            tools[role] = path
        tools["openssl"] = os.path.join(t, "bin", "openssl")
        with open(tools["openssl"], "w") as fh:
            fh.write("#!/bin/sh\ncat >/dev/null\necho '$apr1$fake$0123456789abcdefghijkl'\n")
        os.chmod(tools["openssl"], 0o755)
        tools.update(setpriv="/nonexistent/setpriv", find=shutil.which("find"), mkdir=shutil.which("mkdir"))
        with open(os.path.join(t, "profiles.json"), "w") as fh:
            json.dump(PROFILES, fh)
        self.stream_port = 9100
        self.cfg = {
            "guest": os.path.join(t, "guest"), "box_uid": 2100, "cpus": 4, "memory": "8192M",
            "stream_port": self.stream_port, "door_ports": {"squid": 3128, "gateway": 8081},
            "doors": {
                "squid": {"address": "127.0.0.1", "port": 1, "uid": 1900,
                          "logins": os.path.join(t, "doors", "logins.htpasswd")},
                "gateway": {"address": "127.0.0.1", "port": self.gw.server_address[1], "uid": 2000,
                            "standins": os.path.join(t, "doors", "standins.map"),
                            "todoist_standins": os.path.join(t, "doors", "todoist.map"),
                            "reload_flag": os.path.join(t, "doors", ".reload")},
            },
            "profiles": os.path.join(t, "profiles.json"),
            "runs": os.path.join(t, "runs"), "instances": os.path.join(t, "instances"),
            "locks": os.path.join(t, "locks"), "conversations": os.path.join(t, "conversations"),
            "trees": os.path.join(t, "trees"), "parked": os.path.join(t, "parked"),
            "squid_log": os.path.join(t, "squid-access.log"),
            "kinds": {"selftest": {"ceiling": 20}, "turn": {"ceiling": 20}, "end": {}},
            "prompt_max": 4096, "tree_max": 1 << 20, "mounts_max": 1 << 20,
            "start_limit": 5, "listed_limit": 5, "tools": tools,
        }
        open(self.cfg["squid_log"], "w").close()
        os.environ["FAKE_SQUID_LOG"] = self.cfg["squid_log"]
        os.environ["FAKE_STREAM_PORT"] = str(self.stream_port)
        os.environ["FAKE_SCENARIO"] = "ok"
        launcher.POWEROFF_GRACE_S = 2
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ask(self, request, scenario="ok", instance=None, body=b""):
        """One request, and what it hands in after its line, through serve(): (exit code, every line
        of the answer). The asker shuts its sending half once it has sent, as a worker may."""
        os.environ["FAKE_SCENARIO"] = scenario
        self.n += 1
        instance = instance or "%d-1234-1000" % self.n
        a, b = socket.socketpair()
        line = request if isinstance(request, bytes) else (json.dumps(request) + "\n").encode()
        got = []

        def read():   # an asker reads as the answer comes, as the worker will
            a.settimeout(60)
            while True:
                try:
                    chunk = a.recv(1 << 20)
                except OSError:
                    break
                if not chunk:
                    break
                got.append(chunk)
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        a.sendall(line + body)
        a.shutdown(socket.SHUT_WR)
        rin, wout = b.makefile("rb"), b.makefile("wb")
        rc = launcher.serve(self.cfg, instance, rin, wout)
        wout.close()
        rin.close()
        b.shutdown(socket.SHUT_RDWR)
        b.close()
        reader.join(10)
        a.close()
        return rc, [json.loads(x) for x in b"".join(got).decode().splitlines()], instance

    def req(self, **kw):
        r = {"kind": "selftest", "profile": "daily", "conversation": "selftest-c%d" % self.n,
             "run": "selftest-r%d" % self.n}
        r.update(kw)
        return r


class Requests(Base):
    def refused(self, request):
        rc, lines, _ = self.ask(request)
        self.assertEqual(rc, 0)
        self.assertEqual(lines[-1]["end"], "refused", lines)
        return lines[-1]["why"]

    def test_not_json(self):
        self.assertIn("JSON", self.refused(b"hello\n"))

    def test_not_an_object(self):
        self.assertIn("object", self.refused(b"[1,2]\n"))

    def test_a_key_it_does_not_know_is_refused_not_dropped(self):
        self.assertIn("does not know: path", self.refused(self.req(path="/etc")))

    def test_a_missing_key(self):
        r = self.req()
        del r["run"]
        self.assertIn("lacks run", self.refused(r))

    def test_not_a_string(self):
        self.assertIn("not a string", self.refused(self.req(run=7)))

    def test_no_such_kind(self):
        self.assertIn("no kind", self.refused(self.req(kind="other")))

    def test_no_such_profile(self):
        self.assertIn("no profile", self.refused(self.req(profile="../daily")))

    def test_ids_of_the_fixed_shape(self):
        for bad in ("../x", "X", "a b", "a/b", "-a", "", "a" * 64):
            with self.subTest(bad):
                self.assertIn("fixed shape", self.refused(self.req(conversation=bad)))
                self.assertIn("fixed shape", self.refused(self.req(run=bad)))

    def test_no_request_in_time(self):
        a, b = socket.socketpair()
        rin, wout = b.makefile("rb"), b.makefile("wb")
        old = launcher.REQUEST_WAIT_S
        launcher.REQUEST_WAIT_S = 0.3
        try:
            rc = launcher.serve(self.cfg, "1-1-1", rin, wout)
        finally:
            launcher.REQUEST_WAIT_S = old
        wout.close()
        a.settimeout(2)
        self.assertEqual(rc, 0)
        self.assertIn(b'"refused"', a.recv(4096))
        a.close()
        b.close()

    def test_a_request_too_long(self):
        self.assertIn("longer", self.refused(b"x" * (launcher.REQUEST_MAX + 10) + b"\n"))


class Runs(Base):
    def files_hold(self, run):
        return (run in doors_files.logins(self.cfg["doors"]["squid"]["logins"]) or
                run in doors_files.standins(self.cfg["doors"]["gateway"]["standins"]) or
                run in doors_files.standins(self.cfg["doors"]["gateway"]["todoist_standins"]))

    def doors_json(self, run):
        with open(os.path.join(self.cfg["runs"], run, "work", "doors.json")) as fh:
            return json.load(fh)

    def test_a_chat_room_s_box_runs_and_is_gone_after_cleanup(self):
        r = self.req()
        rc, lines, inst = self.ask(r)
        self.assertEqual(rc, 0, lines)
        events = [x.get("event") for x in lines if "event" in x]
        self.assertEqual(events, ["booting", "started"])
        self.assertEqual(lines[0]["doors"], ["squid", "gateway", "todoist"])
        # the daily room's profile names Todoist: its box holds a Todoist stand-in of its own, written
        # to the gateway's Todoist list and to nothing else, and none of its model stand-in's shape
        doors = self.doors_json(r["run"])
        self.assertTrue(doors["todoist"].startswith("todoist-BOX-%s-" % r["run"]))
        self.assertNotEqual(doors["todoist"], doors["standin"])
        self.assertIn(r["run"], doors_files.standins(self.cfg["doors"]["gateway"]["todoist_standins"]))
        # and the writes left the flag that reloads the gateway (no reload unit runs here to take it)
        self.assertTrue(os.path.exists(self.cfg["doors"]["gateway"]["reload_flag"]))
        outs = [x["out"] for x in lines if "out" in x]
        self.assertEqual(len(outs), 3)
        end = lines[-1]
        self.assertEqual((end["end"], end["job"]), ("itself", "success exited 0"), end)
        # while it ran, the run held both credentials; cleanup takes them and every folder away
        self.assertTrue(self.files_hold(r["run"]))
        self.assertTrue(os.path.isdir(os.path.join(self.cfg["runs"], r["run"])))
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertFalse(self.files_hold(r["run"]))
        self.assertFalse(os.path.exists(os.path.join(self.cfg["runs"], r["run"])))
        self.assertFalse(os.path.exists(os.path.join(self.cfg["trees"], r["run"])))
        self.assertFalse(os.path.exists(os.path.join(self.cfg["conversations"], r["conversation"])))
        self.assertEqual(os.listdir(self.cfg["parked"]), [])
        self.assertEqual(os.listdir(self.cfg["instances"]), [])
        self.assertEqual(os.listdir(self.cfg["locks"]), [])
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)   # twice is fine

    def test_a_headless_box_gets_the_gateway_alone(self):
        r = self.req(profile="briefing")
        rc, lines, inst = self.ask(r)
        self.assertEqual(lines[0]["doors"], ["gateway"])
        self.assertEqual(lines[-1]["end"], "itself")
        self.assertNotIn(r["run"], doors_files.logins(self.cfg["doors"]["squid"]["logins"]))
        self.assertNotIn(r["run"], doors_files.standins(self.cfg["doors"]["gateway"]["todoist_standins"]))
        run = os.path.join(self.cfg["runs"], r["run"])
        self.assertFalse(os.path.exists(os.path.join(run, "run", "vsock.sock_3128")))
        doors = self.doors_json(r["run"])
        self.assertIsNone(doors["squid"])
        self.assertIsNone(doors["todoist"])         # a profile that does not name Todoist gets no stand-in
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)

    def test_a_todoist_stand_in_the_gateway_never_lists(self):
        Gateway.todoist_lists = False
        self.cfg["listed_limit"] = 2
        rc, lines, inst = self.ask(self.req())
        self.assertEqual((rc, lines[-1]["end"]), (1, "failed"))
        self.assertIn("never listed", lines[-1]["why"])
        run = lines[0]["run"]
        self.assertIn(run, doors_files.standins(self.cfg["doors"]["gateway"]["todoist_standins"]))
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertFalse(self.files_hold(run))      # cleanup drops the Todoist stand-in with the rest

    def test_the_box_s_lines_are_data(self):
        rc, lines, inst = self.ask(self.req(), scenario="forged-end")
        self.assertEqual([x for x in lines if "end" in x and "out" not in x][-1]["end"], "itself")
        self.assertIn('"end":"itself"', [x["out"] for x in lines if "out" in x][0])
        self.assertEqual(sum(1 for x in lines if "end" in x), 1)
        launcher.cleanup(self.cfg, inst)

    def test_a_long_line_is_cut(self):
        rc, lines, inst = self.ask(self.req(), scenario="long-line")
        self.assertTrue([x for x in lines if "out" in x][0]["out"].endswith("[cut at 1048576 bytes]"))
        launcher.cleanup(self.cfg, inst)

    def test_a_job_that_fails_is_served(self):
        rc, lines, inst = self.ask(self.req(), scenario="fails")
        self.assertEqual(rc, 0)
        self.assertEqual((lines[-1]["end"], lines[-1]["job"]), ("itself", "failed exited 1"))
        launcher.cleanup(self.cfg, inst)

    def test_no_start_fails_the_unit(self):
        rc, lines, inst = self.ask(self.req(), scenario="no-start")
        self.assertEqual((rc, lines[-1]["end"]), (1, "no-start"))
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)

    def test_a_monitor_that_leaves_before_its_job(self):
        rc, lines, inst = self.ask(self.req(), scenario="leaves")
        self.assertEqual((rc, lines[-1]["end"]), (1, "no-start"))
        self.assertIn("monitor left", lines[-1]["why"])
        launcher.cleanup(self.cfg, inst)

    def test_a_job_that_never_says_it_started(self):
        rc, lines, inst = self.ask(self.req(), scenario="mute")
        self.assertEqual((rc, lines[-1]["end"]), (1, "no-start"))
        launcher.cleanup(self.cfg, inst)

    def test_the_ceiling(self):
        self.cfg["kinds"]["selftest"]["ceiling"] = 3
        rc, lines, inst = self.ask(self.req(), scenario="hangs")
        self.assertEqual((rc, lines[-1]["end"]), (0, "outside"))
        self.assertIn("ceiling", lines[-1]["why"])
        launcher.cleanup(self.cfg, inst)

    def test_a_guest_that_does_not_power_off(self):
        rc, lines, inst = self.ask(self.req(), scenario="no-poweroff")
        self.assertEqual(lines[-1]["end"], "outside")
        self.assertIn("did not power off", lines[-1]["why"])
        launcher.cleanup(self.cfg, inst)

    def test_a_stand_in_the_gateway_never_lists(self):
        Gateway.list_all = False
        self.cfg["listed_limit"] = 2
        rc, lines, inst = self.ask(self.req())
        self.assertEqual((rc, lines[-1]["end"]), (1, "failed"))
        self.assertIn("never listed", lines[-1]["why"])
        self.assertTrue(self.files_hold(lines[0]["run"]))
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertFalse(self.files_hold(lines[0]["run"]))

    def test_a_run_name_is_never_used_twice(self):
        r = self.req()
        _, lines, inst = self.ask(r)
        self.assertEqual(lines[-1]["end"], "itself")
        rc, lines2, inst2 = self.ask(dict(r, conversation="selftest-other"))
        self.assertEqual(lines2[-1]["end"], "refused")
        self.assertIn("used before", lines2[-1]["why"])
        # the refused run's cleanup must not take the first run's credentials or folder
        self.assertEqual(launcher.cleanup(self.cfg, inst2), 0)
        self.assertTrue(os.path.isdir(os.path.join(self.cfg["runs"], r["run"])))
        launcher.cleanup(self.cfg, inst)

    def test_a_self_test_never_uses_a_storage_that_exists(self):
        conv = os.path.join(self.cfg["conversations"], "real-room")
        os.mkdir(conv)
        rc, lines, inst = self.ask(self.req(conversation="real-room"))
        self.assertEqual(lines[-1]["end"], "refused")
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertTrue(os.path.isdir(conv), "a refused self-test deleted a conversation's storage")

    def test_one_run_at_a_time_in_a_conversation(self):
        fd = launcher.lock_conversation(os.path.join(self.cfg["locks"], "selftest-busy.lock"))
        try:
            rc, lines, inst = self.ask(self.req(conversation="selftest-busy"))
        finally:
            os.close(fd)
        self.assertEqual(lines[-1]["end"], "refused")
        self.assertIn("run open", lines[-1]["why"])
        launcher.cleanup(self.cfg, inst)
        # the lock was the other run's: cleanup of the refused one leaves it
        self.assertTrue(os.path.exists(os.path.join(self.cfg["locks"], "selftest-busy.lock")))

    def test_a_link_in_place_of_a_storage_is_not_followed(self):
        target = os.path.join(self.tmp, "elsewhere")
        os.mkdir(target)
        os.symlink(target, os.path.join(self.cfg["conversations"], "linked"))
        cfg = self.cfg
        # a kind that keeps its storage would use an existing one: refused there for being a link
        self.assertRaises(launcher.Failed, launcher.make_storage, cfg,
                          os.path.join(cfg["conversations"], "linked"), "turn")
        self.assertEqual(os.listdir(target), [])

    def test_an_instance_name_systemd_would_not_give(self):
        self.assertRaises(launcher.Failed, launcher.instance_file, self.cfg, "../x")

    def test_cleanup_of_nothing(self):
        self.assertEqual(launcher.cleanup(self.cfg, "9-9-9"), 0)

    def test_the_asker_gone_ends_the_run(self):
        os.environ["FAKE_SCENARIO"] = "hangs"
        a, b = socket.socketpair()
        a.sendall((json.dumps(self.req()) + "\n").encode())
        rin, wout = b.makefile("rb"), b.makefile("wb")
        result = {}

        def go():
            result["rc"] = launcher.serve(self.cfg, "77-1-1", rin, wout)
        th = threading.Thread(target=go)
        th.start()
        a.settimeout(10)
        got = b""
        while b'"started"' not in got:
            got += a.recv(4096)
        a.shutdown(socket.SHUT_WR)          # as box.ask does once its request is sent: not a hangup
        time.sleep(2)
        self.assertTrue(th.is_alive(), "a half-closed asker was taken for gone")
        hung_up = time.monotonic()
        a.close()           # the asker hangs up while the box writes nothing
        th.join(30)
        self.assertFalse(th.is_alive())
        self.assertEqual(result["rc"], 0)
        # seen within the loop's half second, not at the run's ceiling of 20 s (the test until
        # 2026-10-24 passed at the ceiling: 20.9 s, so it could not tell)
        self.assertLess(time.monotonic() - hung_up, 5)
        launcher.cleanup(self.cfg, "77-1-1")
        b.close()

    def test_a_reader_gone_from_a_pipe_ends_the_run(self):
        # the shape a launcher change is fired in before its merge (systemd-run --pipe): its answer
        # goes to a pipe, and a reader that has gone shows as POLLERR there
        os.environ["FAKE_SCENARIO"] = "hangs"
        in_r, in_w = os.pipe()
        os.write(in_w, (json.dumps(self.req()) + "\n").encode())
        os.close(in_w)
        rfd, wfd = os.pipe()
        rin, wout = os.fdopen(in_r, "rb"), os.fdopen(wfd, "wb")
        result = {}

        def go():
            try:
                result["rc"] = launcher.serve(self.cfg, "77-1-2", rin, wout)
            finally:
                result.setdefault("rc", None)
        th = threading.Thread(target=go)
        th.start()
        got = b""
        with os.fdopen(rfd, "rb", buffering=0) as reader:
            while b'"started"' not in got and "rc" not in result:
                got += reader.read(4096)
        gone = time.monotonic()             # the reader has closed its end
        th.join(30)
        self.assertFalse(th.is_alive())
        self.assertEqual(result["rc"], 0)
        self.assertLess(time.monotonic() - gone, 5)
        rin.close()
        wout.close()
        launcher.cleanup(self.cfg, "77-1-2")



class Turns(Base):
    def turn_req(self, prompt=None, tree=None, **turn):
        prompt = ("Hallo – a prompt %d\n" % self.n).encode() if prompt is None else prompt
        tree = tar_of({"vault/a.md": b"a\n", "CLAUDE.md": b"c\n"}) if tree is None else tree
        t = {"model": "opus", "effort": "max", "max_turns": 500, "tools": ["Bash", "Read"],
             "session": SESSION, "resume": False, "cwd": "vault"}
        t.update(turn)
        r = {"kind": "turn", "profile": "daily", "conversation": "conv-%d" % self.n, "run": "run-%d" % self.n,
             "turn": t, "prompt_bytes": len(prompt), "tree_bytes": len(tree)}
        return r, prompt + tree

    def tree_back(self, lines):
        pieces = [x["tree"] for x in lines if "tree" in x and "end" not in x]
        tail = [x["tree_end"] for x in lines if "tree_end" in x]
        self.assertEqual(len(tail), 1, lines)
        data = b"".join(base64.b64decode(p) for p in pieces)
        self.assertEqual((len(data), hashlib.sha256(data).hexdigest()), (tail[0]["bytes"], tail[0]["sha256"]))
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            return {m.name: (tar.extractfile(m).read() if m.isreg() else m) for m in tar}, tail[0]

    def refused(self, request, body=b""):
        rc, lines, inst = self.ask(request, body=body)
        self.assertEqual((rc, lines[-1]["end"]), (0, "refused"), lines)
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertEqual(os.listdir(self.cfg["trees"]), [])
        self.assertEqual(os.listdir(self.cfg["parked"]), [])
        return lines[-1]["why"]

    def test_a_turn_runs_and_its_tree_comes_back(self):
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="turn", body=body)
        self.assertEqual(rc, 0, lines)
        end = lines[-1]
        self.assertEqual((end["end"], end["job"], end["tree"]), ("itself", "success exited 0", "handed-back"))
        outs = [json.loads(x["out"]) for x in lines if "out" in x]
        self.assertEqual(outs[0]["tools"], ["Bash", "Read"])          # the turn.json the box read
        self.assertEqual(outs[-1]["type"], "result")
        fetched = [x for x in lines if "fetched" in x]
        self.assertEqual(len(fetched), 1)
        self.assertEqual([f["url"] for f in fetched[0]["fetched"]], ["example.org:443"])   # its own alone
        self.assertEqual(fetched[0]["fetched"][0]["verdict"], "TCP_TUNNEL/HIER_DIRECT")
        files, tail = self.tree_back(lines)
        self.assertEqual(files["vault/a.md"], b"a\n")
        self.assertEqual(files["CLAUDE.md"], b"c\n")
        self.assertEqual(files["vault/written.md"], body[:r["prompt_bytes"]])   # the prompt reached the box
        self.assertEqual(tail["skipped"], [])
        # the lines come in order: the box's, what squid saw, the tree, the end
        kinds = [next(k for k in ("out", "fetched", "tree_end", "tree", "end", "event") if k in x) for x in lines]
        self.assertLess(kinds.index("fetched"), kinds.index("tree"))
        self.assertLess(kinds.index("tree_end"), len(kinds) - 1)
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertEqual(os.listdir(self.cfg["trees"]), [])
        self.assertEqual(os.listdir(self.cfg["parked"]), [])
        self.assertTrue(os.path.isdir(os.path.join(self.cfg["conversations"], r["conversation"])),
                        "a turn's storage outlives it")

    def test_a_headless_turn_says_nothing_of_squid(self):
        r, body = self.turn_req(tools=["Read"], cwd="")
        r["profile"] = "briefing"
        rc, lines, inst = self.ask(r, scenario="turn", body=body)
        self.assertEqual(lines[-1]["tree"], "handed-back")
        self.assertEqual([x for x in lines if "fetched" in x], [])
        files, _ = self.tree_back(lines)
        self.assertIn("written.md", files)        # it stood in the tree's root
        launcher.cleanup(self.cfg, inst)

    def test_a_turn_that_does_not_finish_is_parked_until_its_end(self):
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="turn-fails", body=body)
        self.assertEqual((lines[-1]["end"], lines[-1]["tree"]), ("itself", "parked"))
        self.assertEqual([x for x in lines if "tree" in x and "end" not in x], [])     # nothing handed back
        parked = os.path.join(self.cfg["parked"], r["conversation"], r["run"])
        self.assertTrue(os.path.isfile(os.path.join(parked, "vault", "written.md")))
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertTrue(os.path.isdir(parked), "cleanup took a parked tree")
        rc, lines, _ = self.ask({"kind": "end", "profile": "daily", "conversation": r["conversation"],
                                 "run": "end-%d" % self.n})
        self.assertEqual(lines[-1]["deleted"], ["storage", "parked"])
        self.assertFalse(os.path.exists(os.path.join(self.cfg["parked"], r["conversation"])))

    def test_a_turn_at_its_ceiling_is_parked(self):
        self.cfg["kinds"]["turn"]["ceiling"] = 3
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="hangs", body=body)
        self.assertEqual((lines[-1]["end"], lines[-1]["tree"], lines[-1]["clock"]), ("outside", "parked", "ceiling"))
        launcher.cleanup(self.cfg, inst)

    def test_a_turn_held_after_its_answer_ends_at_its_backstop(self):
        self.cfg["kinds"]["turn"]["backstop"] = 2
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="turn-held", body=body)
        end = lines[-1]
        self.assertEqual((rc, end["end"], end["clock"], end["backstop"]), (0, "outside", "backstop", 2), lines)
        self.assertIn("backstop", end["why"])
        self.assertLess(end["seconds"], 15)                       # long before the ceiling's 20
        outs = [json.loads(x["out"]) for x in lines if "out" in x]
        self.assertEqual(outs[-1], {"type": "result", "subtype": "success", "result": "done"})   # handed on
        # it did not finish, so nothing of it comes back: parked with its conversation (Daniel: keep nothing)
        self.assertEqual(end["tree"], "parked")
        self.assertEqual([x for x in lines if "tree" in x and "end" not in x], [])
        parked = os.path.join(self.cfg["parked"], r["conversation"], r["run"])
        self.assertTrue(os.path.isfile(os.path.join(parked, "vault", "written.md")))
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)

    def test_an_empty_result_starts_no_backstop(self):
        self.cfg["kinds"]["turn"].update(ceiling=4, backstop=1)
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="turn-held-empty", body=body)
        self.assertEqual((lines[-1]["end"], lines[-1]["clock"]), ("outside", "ceiling"), lines)
        self.assertNotIn("backstop", lines[-1])
        launcher.cleanup(self.cfg, inst)

    def test_a_kind_without_a_backstop_has_its_ceiling_alone(self):
        self.cfg["kinds"]["turn"]["ceiling"] = 3
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="turn-held", body=body)
        self.assertEqual((lines[-1]["end"], lines[-1]["clock"]), ("outside", "ceiling"), lines)
        launcher.cleanup(self.cfg, inst)

    def test_what_counts_as_an_answer(self):
        self.assertTrue(launcher.is_answer('{"type":"result","subtype":"success","result":"done"}'))
        self.assertTrue(launcher.is_answer('{"type": "result", "is_error": true, "result": "no"}'))
        for line in ('{"type":"result","num_turns":0,"result":""}',      # a resumed conversation's opening
                     '{"type":"result","result":"  \\n"}',
                     '{"type":"result"}',
                     '{"type":"assistant","message":{"content":[{"type":"text","text":"result"}]}}',
                     '{"type":"result","result":"done"',                    # cut, or not JSON at all
                     '"result"', '["result"]', 'result', ''):
            self.assertFalse(launcher.is_answer(line), line)

    def test_a_turn_that_never_started_keeps_nothing(self):
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="no-start", body=body)
        self.assertEqual((rc, lines[-1]["end"], lines[-1]["tree"]), (1, "no-start", "dropped"))
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertEqual(os.listdir(self.cfg["trees"]), [])
        self.assertEqual(os.listdir(self.cfg["parked"]), [])

    def test_a_turn_whose_launcher_died_is_parked_by_cleanup(self):
        r, body = self.turn_req()
        tree = os.path.join(self.cfg["trees"], r["run"])
        os.makedirs(os.path.join(tree, "vault"))
        launcher.write_json(launcher.instance_file(self.cfg, "5-5-5"),
                            {"run": r["run"], "conversation": r["conversation"], "kind": "turn", "tree": "made"}, 0o600)
        self.assertEqual(launcher.cleanup(self.cfg, "5-5-5"), 0)
        self.assertTrue(os.path.isdir(os.path.join(self.cfg["parked"], r["conversation"], r["run"], "vault")))

    def test_what_the_box_leaves_comes_back_as_what_it_is(self):
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="turn-odd", body=body)
        files, tail = self.tree_back(lines)
        self.assertTrue(files["vault/link"].issym())
        self.assertEqual(files["vault/link"].linkname, "/etc/passwd")      # named, never followed
        pair = [files["vault/hard.md"], files["vault/written.md"]]      # one the file, one a link to it
        self.assertEqual(sorted(type(x).__name__ for x in pair), ["TarInfo", "bytes"])
        self.assertTrue(next(x for x in pair if not isinstance(x, bytes)).islnk())
        self.assertTrue(files["vault/fifo"].isfifo())
        if os.geteuid() != 0:
            self.assertEqual([x["path"] for x in tail["skipped"]], ["vault/unreadable.md"])
        os.chmod(os.path.join(self.cfg["trees"], r["run"], "vault", "unreadable.md"), 0o600)
        launcher.cleanup(self.cfg, inst)

    def test_refusals(self):
        r, body = self.turn_req(tools=["Bash", "Agent"])
        self.assertIn("does not name the tool Agent", self.refused(r, body))
        r, body = self.turn_req(tools=["Bash"])
        r["profile"] = "briefing"
        self.assertIn("does not name the tool Bash", self.refused(r, body))
        for kw, why in (({"session": "x"}, "not a uuid"), ({"cwd": "../x"}, "cwd"), ({"cwd": "/etc"}, "cwd"),
                        ({"effort": "huge"}, "effort"), ({"max_turns": True}, "max_turns"),
                        ({"model": "a b"}, "model"), ({"resume": "yes"}, "resume"),
                        ({"tools": ["Read", "Read"]}, "each once"), ({"path": "/x"}, "does not know: path")):
            with self.subTest(kw):
                r, body = self.turn_req(**kw)
                self.assertIn(why, self.refused(r, body))
        r, body = self.turn_req()
        del r["turn"]["cwd"]
        self.assertIn("lacks cwd", self.refused(r, body))
        r, body = self.turn_req()
        del r["prompt_bytes"]
        self.assertIn("lacks prompt_bytes", self.refused(r, body))
        r, body = self.turn_req(prompt=b"p" * 5000)
        self.assertIn("prompt_bytes is not a size", self.refused(r, body))
        self.assertIn("does not know: turn", self.refused(dict(self.req(), turn={})))
        self.assertIn("does not know: tree_bytes",
                      self.refused({"kind": "end", "profile": "daily", "conversation": "c", "run": "e", "tree_bytes": 5}))

    def test_a_body_shorter_than_it_said(self):
        r, body = self.turn_req()
        self.assertIn("closed before the body", self.refused(r, body[:-10]))

    def test_a_prompt_that_is_not_utf8(self):
        r, body = self.turn_req(prompt=b"\xff\xfe")
        self.assertIn("not UTF-8", self.refused(r, body))

    def test_a_tree_that_is_not_a_tree(self):
        r, body = self.turn_req(tree=b"x" * 600)
        self.assertIn("not a tar", self.refused(r, body))
        link = tarfile.TarInfo("vault/link")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc"
        r, body = self.turn_req(tree=tar_of({"vault/a.md": b"a"}, [link]))
        self.assertIn("holds a link at vault/link", self.refused(r, body))
        r, body = self.turn_req(tree=tar_of({"../escape.md": b"a"}))
        self.assertIn("member named", self.refused(r, body))
        r, body = self.turn_req(tree=tar_of({"/abs.md": b"a"}))
        self.assertIn("member named", self.refused(r, body))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "escape.md")))

    def test_a_self_test_s_tree_comes_back_and_goes(self):
        tree = tar_of({"vault/x.md": b"x"})
        rc, lines, inst = self.ask(self.req(tree_bytes=len(tree)), body=tree)
        self.assertEqual(lines[-1]["tree"], "handed-back")
        files, _ = self.tree_back(lines)
        self.assertEqual(files["selftest-out.txt"], (lines[0]["run"] + "\n").encode())
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertEqual(os.listdir(self.cfg["trees"]), [])


class Mounts(Base):
    """A chat room's read-only mounts (ADR-0095 §2): their copy, the last of what the asker sends, into
    the run's folder for a share no box can write, the empty folder of the tree each goes on, and none
    of it on the way back."""

    COPY = {"vault/_config/README.md": b"r\n", "vault/_config/app/x/default.nix": b"{ }\n"}

    def turn_req(self, mounts=None, tree=None, profile="infra"):
        prompt = b"read the config\n"
        tree = tar_of({"vault/a.md": b"a\n"}) if tree is None else tree
        mounts = tar_of(self.COPY) if mounts is None else mounts
        r = {"kind": "turn", "profile": profile, "conversation": "conv-%d" % self.n, "run": "run-%d" % self.n,
             "turn": {"model": "opus", "effort": None, "max_turns": 5, "tools": ["Read"], "session": SESSION,
                      "resume": False, "cwd": "vault"},
             "prompt_bytes": len(prompt), "tree_bytes": len(tree), "mounts_bytes": len(mounts)}
        return r, prompt + tree + mounts

    def run_file(self, run, rel):
        with open(os.path.join(self.cfg["runs"], run, rel), encoding="utf-8") as fh:
            return json.load(fh) if rel.endswith((".json", ".argv")) else fh.read()

    def refused(self, request, body=b""):
        rc, lines, inst = self.ask(request, body=body)
        self.assertEqual((rc, lines[-1]["end"]), (0, "refused"), lines)
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertEqual(os.listdir(self.cfg["trees"]), [])
        self.assertEqual(os.listdir(self.cfg["runs"]), [])
        return lines[-1]["why"]

    def test_a_turn_reads_its_mounts_and_hands_back_none_of_them(self):
        r, body = self.turn_req()
        rc, lines, inst = self.ask(r, scenario="turn", body=body)
        end = lines[-1]
        self.assertEqual((rc, end["end"], end["tree"]), (0, "itself", "handed-back"), lines)
        run = r["run"]
        # the copy in the run's folder, for the share the guest mounts each from — and that share's daemon
        # refuses every write, the others' none of theirs
        with open(os.path.join(self.cfg["runs"], run, "ro", "vault/_config/app/x/default.nix"), "rb") as fh:
            self.assertEqual(fh.read(), b"{ }\n")
        ro = self.run_file(run, "run/virtiofs-ro.sock.argv")
        self.assertIn("--readonly", ro)
        self.assertEqual(ro[ro.index("--shared-dir") + 1], "ro")
        for tag in ("work", "conv", "tree"):
            self.assertNotIn("--readonly", self.run_file(run, "run/virtiofs-%s.sock.argv" % tag), tag)
        self.assertIn("tag=ro,socket=run/virtiofs-ro.sock", self.run_file(run, "run/monitor.argv"))
        self.assertEqual(self.run_file(run, "work/request.json")["mounts"], ["vault/_config"])
        # the tree's way back holds the folder the mount went on, empty, and nothing of the mount
        files, tail = Turns.tree_back(self, lines)
        self.assertTrue(files["vault/_config"].isdir())
        self.assertFalse([n for n in files if n.startswith("vault/_config/")], sorted(files))
        self.assertEqual(files["vault/a.md"], b"a\n")
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        self.assertEqual(os.listdir(self.cfg["runs"]), [])        # the copy went with the run's folder

    def test_a_self_test_without_a_tree_still_gets_its_mount(self):
        copy = tar_of(self.COPY)
        rc, lines, inst = self.ask(self.req(profile="infra", mounts_bytes=len(copy)), body=copy)
        self.assertEqual(lines[-1]["end"], "itself", lines)
        run = lines[0]["run"]
        self.assertTrue(os.path.isdir(os.path.join(self.cfg["trees"], run, "vault", "_config")))
        self.assertTrue(os.path.isfile(os.path.join(self.cfg["runs"], run, "ro", "vault/_config/README.md")))
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)

    def test_a_profile_without_mounts_gets_an_empty_share_no_box_can_write(self):
        rc, lines, inst = self.ask(self.req())
        run = lines[0]["run"]
        self.assertEqual(os.listdir(os.path.join(self.cfg["runs"], run, "ro")), [])
        self.assertIn("--readonly", self.run_file(run, "run/virtiofs-ro.sock.argv"))
        self.assertEqual(self.run_file(run, "work/request.json")["mounts"], [])
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)

    def test_refusals(self):
        r, body = self.turn_req()
        del r["mounts_bytes"]
        self.assertIn("reads vault/_config", self.refused(r, body[:-len(tar_of(self.COPY))]))
        copy = tar_of(self.COPY)
        self.assertIn("reads vault/_config", self.refused(self.req(profile="infra")))
        self.assertIn("names no read-only mount", self.refused(self.req(mounts_bytes=len(copy)), copy))
        self.assertIn("does not know: mounts_bytes",
                      self.refused({"kind": "end", "profile": "infra", "conversation": "c", "run": "e",
                                    "mounts_bytes": 5}))
        self.cfg["mounts_max"] = 100
        r, body = self.turn_req()
        self.assertIn("mounts_bytes is not a size", self.refused(r, body))
        self.cfg["mounts_max"] = 1 << 20
        link = tarfile.TarInfo("vault/_config/link")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc"
        for copy, why in ((tar_of({"vault/a.md": b"outside"}), "holds vault/a.md, outside the profile's mounts"),
                          (tar_of({"vault/_configx/a": b"x"}), "outside the profile's mounts"),
                          (tar_of({"vault/_config/a": b"x"}, [link]), "the mounts' copy holds a link at"),
                          (tar_of({"vault/_config/../../x": b"x"}), "member named"),
                          (b"x" * 600, "the mounts' copy is not a tar")):
            with self.subTest(why):
                r, body = self.turn_req(mounts=copy)
                self.assertIn(why, self.refused(r, body))
        r, body = self.turn_req(tree=tar_of({"vault/a.md": b"a", "vault/_config/kept.md": b"in the tree"}))
        self.assertIn("where the profile's read-only mount goes", self.refused(r, body))
        r, body = self.turn_req(tree=tar_of({"vault/_config": b"a file"}))
        self.assertIn("no place for the mount vault/_config", self.refused(r, body))
        r, body = self.turn_req()
        self.assertIn("closed before the body", self.refused(r, body[:-10]))


class Ends(Base):
    def end(self, conv="conv-x"):
        return {"kind": "end", "profile": "daily", "conversation": conv, "run": "end-%d" % self.n}

    def test_end_deletes_the_storage_and_the_parked_trees(self):
        for d in (os.path.join(self.cfg["conversations"], "conv-x", "home"),
                  os.path.join(self.cfg["parked"], "conv-x", "r1", "vault")):
            os.makedirs(d)
            with open(os.path.join(d, "f"), "w") as fh:
                fh.write("x")
        rc, lines, inst = self.ask(self.end())
        self.assertEqual((rc, lines[-1]["end"], lines[-1]["deleted"]), (0, "ended", ["storage", "parked"]))
        self.assertEqual(os.listdir(self.cfg["conversations"]), [])
        self.assertEqual(os.listdir(self.cfg["parked"]), [])
        self.assertEqual(os.listdir(self.cfg["locks"]), [])
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)
        # an end writes no credentials, so its cleanup rewrites no door's file
        self.assertFalse(os.path.exists(self.cfg["doors"]["gateway"]["standins"]))
        self.assertFalse(os.path.exists(self.cfg["doors"]["squid"]["logins"]))

    def test_end_of_nothing(self):
        rc, lines, inst = self.ask(self.end("never-was"))
        self.assertEqual((lines[-1]["end"], lines[-1]["deleted"]), ("ended", []))
        launcher.cleanup(self.cfg, inst)

    def test_end_while_a_run_is_open_is_refused(self):
        os.makedirs(os.path.join(self.cfg["conversations"], "busy"))
        fd = launcher.lock_conversation(os.path.join(self.cfg["locks"], "busy.lock"))
        try:
            rc, lines, inst = self.ask(self.end("busy"))
        finally:
            os.close(fd)
        self.assertEqual(lines[-1]["end"], "refused")
        self.assertIn("run open", lines[-1]["why"])
        self.assertTrue(os.path.isdir(os.path.join(self.cfg["conversations"], "busy")))
        launcher.cleanup(self.cfg, inst)

    def test_end_never_follows_a_link(self):
        target = os.path.join(self.tmp, "elsewhere")
        os.mkdir(target)
        open(os.path.join(target, "keep"), "w").close()
        os.symlink(target, os.path.join(self.cfg["conversations"], "linked"))
        rc, lines, inst = self.ask(self.end("linked"))
        self.assertEqual((rc, lines[-1]["end"]), (1, "failed"))
        self.assertEqual(os.listdir(target), ["keep"])
        launcher.cleanup(self.cfg, inst)


class Hands(unittest.TestCase):
    """The two hands as_box runs as the box's uid: unpack takes regular files and folders alone,
    pack names everything and follows nothing."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for root, dirs, _files in os.walk(self.tmp):
            for d in dirs:
                os.chmod(os.path.join(root, d), 0o700)
        shutil.rmtree(self.tmp)

    def unpack(self, data):
        dest = tempfile.mkdtemp(dir=self.tmp)
        return dest, launcher.unpack(dest, io.BytesIO(data))

    def test_files_folders_and_the_exec_bit(self):
        run = tarfile.TarInfo("vault/run.sh")
        run.size, run.mode = 3, 0o755
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            d = tarfile.TarInfo("vault/empty")
            d.type = tarfile.DIRTYPE
            tar.addfile(d)
            tar.addfile(run, io.BytesIO(b"x\n\n"[:3]))
        dest, why = self.unpack(buf.getvalue())
        self.assertIsNone(why)
        self.assertTrue(os.path.isdir(os.path.join(dest, "vault", "empty")))
        self.assertTrue(os.access(os.path.join(dest, "vault", "run.sh"), os.X_OK))

    def test_refusals(self):
        dev = tarfile.TarInfo("vault/dev")
        dev.type = tarfile.CHRTYPE
        fifo = tarfile.TarInfo("vault/fifo")
        fifo.type = tarfile.FIFOTYPE
        hard = tarfile.TarInfo("vault/hard")
        hard.type, hard.linkname = tarfile.LNKTYPE, "vault/a"
        for data, why in ((tar_of({"vault/a": b"1"}, [dev]), "device"), (tar_of({}, [fifo]), "fifo"),
                          (tar_of({"vault/a": b"1"}, [hard]), "hard link"),
                          (tar_of({"vault/a": b"1", "vault/a/b": b"2"}), "in the way"),
                          (tar_of({"./vault/../../x": b"1"}), "member named")):
            with self.subTest(why):
                _dest, got = self.unpack(data)
                self.assertIn(why, got or "")

    def test_a_name_twice_is_refused(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            for _ in range(2):
                info = tarfile.TarInfo("vault/a")
                info.size = 1
                tar.addfile(info, io.BytesIO(b"1"))
        self.assertIn("FileExistsError", self.unpack(buf.getvalue())[1])

    def test_the_mounts_copy_lies_under_its_mounts_and_each_is_made(self):
        dest = tempfile.mkdtemp(dir=self.tmp)
        up = tarfile.TarInfo("vault")       # a folder above a mount is let be
        up.type = tarfile.DIRTYPE
        data = tar_of({"vault/_config/a.md": b"a"}, [up])
        self.assertIsNone(launcher.unpack(dest, io.BytesIO(data), ["vault/_config", "vault/_player"], "the copy"))
        self.assertTrue(os.path.isfile(os.path.join(dest, "vault/_config/a.md")))
        self.assertEqual(os.listdir(os.path.join(dest, "vault/_player")), [])   # nothing of it: made empty
        why = launcher.unpack(tempfile.mkdtemp(dir=self.tmp), io.BytesIO(tar_of({"other/a.md": b"a"})),
                              ["vault/_config"], "the copy")
        self.assertIn("the copy holds other/a.md, outside the profile's mounts", why)

    def test_mount_points(self):
        tree = tempfile.mkdtemp(dir=self.tmp)
        self.assertIsNone(launcher.mount_points(tree, ["vault/_config"]))
        self.assertEqual(os.listdir(os.path.join(tree, "vault/_config")), [])
        self.assertIsNone(launcher.mount_points(tree, ["vault/_config"]))       # an empty one is taken as it is
        open(os.path.join(tree, "vault/_config/x"), "w").close()
        self.assertIn("holds files at vault/_config", launcher.mount_points(tree, ["vault/_config"]))
        open(os.path.join(tree, "vault/_file"), "w").close()
        self.assertIn("no place for the mount vault/_file", launcher.mount_points(tree, ["vault/_file"]))
        self.assertIn("not a plain path", launcher.mount_points(tree, ["../x"]))

    def test_pack_names_and_never_follows(self):
        src = tempfile.mkdtemp(dir=self.tmp)
        os.makedirs(os.path.join(src, "vault", "sub"))
        with open(os.path.join(src, "vault", "a.md"), "w") as fh:
            fh.write("a")
        os.symlink(os.path.join(self.tmp), os.path.join(src, "vault", "out"))   # a folder outside
        out = io.BytesIO()
        summary, rc = launcher.pack(src, 1 << 20, out)
        self.assertEqual((rc, summary["skipped"]), (0, []))
        with tarfile.open(fileobj=io.BytesIO(out.getvalue())) as tar:
            names = {m.name: m for m in tar}
        self.assertEqual(sorted(names), ["vault", "vault/a.md", "vault/out", "vault/sub"])
        self.assertTrue(names["vault/out"].issym())

    def test_pack_stops_at_its_cap(self):
        src = tempfile.mkdtemp(dir=self.tmp)
        with open(os.path.join(src, "big"), "wb") as fh:
            fh.write(os.urandom(200000))
        summary, rc = launcher.pack(src, 100000, io.BytesIO())
        self.assertEqual((rc, summary["error"]), (4, "too-large"))

    def test_an_unreadable_folder_is_named(self):
        if os.geteuid() == 0:
            self.skipTest("root reads every folder")
        src = tempfile.mkdtemp(dir=self.tmp)
        os.makedirs(os.path.join(src, "closed", "inner"))
        os.chmod(os.path.join(src, "closed"), 0)
        summary, rc = launcher.pack(src, 1 << 20, io.BytesIO())
        self.assertEqual(rc, 0)
        self.assertEqual([x["path"] for x in summary["skipped"]], ["closed"])


class SquidLines(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.log = os.path.join(self.tmp, "access.log")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def line(self, user, url):
        return ("2026-10-24T09:00:00.000Z %s 172.30.0.1 CONNECT %s 200 TCP_TUNNEL/HIER_DIRECT 1.2.3.4:443 1 2\n"
                % (user, url))

    def write(self, *lines, path=None):
        with open(path or self.log, "a") as fh:
            fh.write("".join(lines))

    def test_since_the_mark(self):
        self.write(self.line("r1", "before.example:443"))
        mark = launcher.squid_mark(self.log)
        self.write(self.line("r1", "after.example:443"), self.line("r2", "other.example:443"))
        got = launcher.fetched(self.log, mark, "r1", sleep=lambda s: None)
        self.assertEqual([g["url"] for g in got], ["after.example:443"])

    def test_across_a_rotation(self):
        self.write(self.line("r1", "before.example:443"))
        mark = launcher.squid_mark(self.log)
        self.write(self.line("r1", "old-file.example:443"))
        os.rename(self.log, self.log + "-20261024")          # logrotate's dateext
        self.write(self.line("r1", "new-file.example:443"))
        got = launcher.fetched(self.log, mark, "r1", sleep=lambda s: None)
        self.assertEqual([g["url"] for g in got], ["old-file.example:443", "new-file.example:443"])

    def test_unread_is_none_never_nothing(self):
        self.assertIsNone(launcher.fetched(self.log, None, "r1"))
        self.assertIsNone(launcher.squid_lines_since(os.path.join(self.tmp, "gone.log"), [1, 0]))


if __name__ == "__main__":
    unittest.main()
