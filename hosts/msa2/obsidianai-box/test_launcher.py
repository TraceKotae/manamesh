"""The launcher, every way a request can go, with stand-ins for its programs (checks.obsidianai-box).

No root and no KVM here: the launcher drops nothing when it is not root, and ./fake_box.py plays the
share daemons, the relays and the guest. The gateway is a stand-in on loopback that lists the
stand-ins the test says. What only msa2 shows — the box's uid, setpriv, the unit's fences, a real
guest — is the self-test's there (./box_check.py), fired after every landing that changes the box.
"""

import http.server
import json
import os
import shutil
import socket
import socketserver
import sys
import tempfile
import threading
import time
import unittest

import doors_files
import launcher

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILES = {"daily": {"way_out": True}, "briefing": {"way_out": False}}


class Gateway(http.server.BaseHTTPRequestHandler):
    """403 for a listed stand-in's GET, 401 for any other — the gateway's two answers that ask
    nothing of the API (app/obsidianai-gateway/config/forward.conf)."""
    listed = set()
    list_all = False

    def do_GET(self):  # noqa: N802
        auth = self.headers.get("Authorization", "")
        token = auth[len("Bearer "):] if auth.startswith("Bearer ") else ""
        ok = Gateway.list_all and token or token in Gateway.listed
        self.send_response(403 if ok else 401)
        self.send_header("Server", "nginx")
        self.send_header("Content-Length", "0")
        self.end_headers()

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
        self.tmp = tempfile.mkdtemp(prefix="box-")
        t = self.tmp
        for d in ("runs", "instances", "locks", "conversations", "doors", "bin", "guest"):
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
                            "standins": os.path.join(t, "doors", "standins.map")},
            },
            "profiles": os.path.join(t, "profiles.json"),
            "runs": os.path.join(t, "runs"), "instances": os.path.join(t, "instances"),
            "locks": os.path.join(t, "locks"), "conversations": os.path.join(t, "conversations"),
            "kinds": {"selftest": {"ceiling": 20}}, "start_limit": 5, "listed_limit": 5, "tools": tools,
        }
        os.environ["FAKE_STREAM_PORT"] = str(self.stream_port)
        os.environ["FAKE_SCENARIO"] = "ok"
        launcher.POWEROFF_GRACE_S = 2
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ask(self, request, scenario="ok", instance=None):
        """One request through serve(): (exit code, every line of the answer)."""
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
        a.sendall(line)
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
        self.assertIn("no kind", self.refused(self.req(kind="turn")))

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
                run in doors_files.standins(self.cfg["doors"]["gateway"]["standins"]))

    def test_a_chat_room_s_box_runs_and_is_gone_after_cleanup(self):
        r = self.req()
        rc, lines, inst = self.ask(r)
        self.assertEqual(rc, 0, lines)
        events = [x.get("event") for x in lines if "event" in x]
        self.assertEqual(events, ["booting", "started"])
        self.assertEqual(lines[0]["doors"], ["squid", "gateway"])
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
        self.assertFalse(os.path.exists(os.path.join(self.cfg["conversations"], r["conversation"])))
        self.assertEqual(os.listdir(self.cfg["instances"]), [])
        self.assertEqual(os.listdir(self.cfg["locks"]), [])
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)   # twice is fine

    def test_a_headless_box_gets_the_gateway_alone(self):
        r = self.req(profile="briefing")
        rc, lines, inst = self.ask(r)
        self.assertEqual(lines[0]["doors"], ["gateway"])
        self.assertEqual(lines[-1]["end"], "itself")
        self.assertNotIn(r["run"], doors_files.logins(self.cfg["doors"]["squid"]["logins"]))
        run = os.path.join(self.cfg["runs"], r["run"])
        self.assertFalse(os.path.exists(os.path.join(run, "run", "vsock.sock_3128")))
        with open(os.path.join(run, "work", "doors.json")) as fh:
            self.assertIsNone(json.load(fh)["squid"])
        self.assertEqual(launcher.cleanup(self.cfg, inst), 0)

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
        a.close()           # the asker hangs up
        th.join(30)
        self.assertFalse(th.is_alive())
        self.assertEqual(result["rc"], 0)
        launcher.cleanup(self.cfg, "77-1-1")
        b.close()


if __name__ == "__main__":
    unittest.main()
