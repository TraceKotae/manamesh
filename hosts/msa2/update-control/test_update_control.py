"""The suite of update-control: the wall's start of a part of the press.

Run:  python3 -m unittest discover -s hosts/msa2/update-control -v
Gated by `nix flake check` as `checks.update-control-tests` (flake.nix), agenda-control's mold.

The daemon answers on a real loopback socket here, and the check it asks is the REAL one —
the press's own feed.py, on a state folder made here, so the daemon and the check it trusts
are tested together: a lock held is a 409 in the press's words, a lock free is a start. The
suite FAILS without that file (PRESS_FEED_PY, or the checkout's own copy), never skips.
`systemctl` is a stand-in ahead of the real one on PATH: it records what it was asked and
answers as the test's plan says.

What is pinned is every way the one verb could do the wrong thing or hide that it failed:
  * a part that would not start starts NOTHING, and the wall is told the part's own reason
  * a check that could not be had — failed, hung, said something else — is never a start
  * nothing is asked and nothing is started for a caller with no bearer
  * the retired /v1/press and every other path reach nothing
  * a start systemd turned down is said, not swallowed
"""

import fcntl
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import update_control as uc  # noqa: E402

FEED_PY = os.environ.get("PRESS_FEED_PY") or os.path.join(HERE, "..", "press", "feed.py")
TOKEN = "the-update-token"
UNIT = "manamesh-press-prepare.service"

SYSTEMCTL = """#!%s
import json, os, sys
with open(os.environ["FAKE_SYSTEMCTL_CALLS"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
plan = os.environ.get("FAKE_SYSTEMCTL_FAILS", "")
if plan:
    print(plan, file=sys.stderr)
    sys.exit(1)
""" % sys.executable


class Suite(unittest.TestCase):
    def setUp(self):
        self.assertTrue(os.path.isfile(FEED_PY),
                        "PRESS_FEED_PY must point at hosts/msa2/press/feed.py: %s" % FEED_PY)
        self.tmp = tempfile.mkdtemp(prefix="update-control-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.state)
        bindir = os.path.join(self.tmp, "bin")
        os.makedirs(bindir)
        fake = os.path.join(bindir, "systemctl")
        with open(fake, "w") as f:
            f.write(SYSTEMCTL)
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
        self.calls = os.path.join(self.tmp, "systemctl.calls")
        env = mock.patch.dict(os.environ, {"PATH": bindir + os.pathsep + os.environ.get("PATH", ""),
                                           "FAKE_SYSTEMCTL_CALLS": self.calls})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("FAKE_SYSTEMCTL_FAILS", None)
        cfg = mock.patch.object(uc, "CFG", {
            "token": TOKEN, "units": {"1": UNIT},
            "answer_cmd": [sys.executable, FEED_PY, "--state", self.state, "--answer"]})
        cfg.start()
        self.addCleanup(cfg.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), uc.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, path, method="POST", token=TOKEN, body=b""):
        headers = {"Authorization": "Bearer " + token} if token else {}
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (self.server.server_address[1], path),
                                         data=body if method == "POST" else None, method=method,
                                         headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def started(self):
        if not os.path.exists(self.calls):
            return []
        with open(self.calls) as f:
            return [json.loads(line) for line in f]

    def hold_the_press(self):
        """The press's lock, held as a run of part 1 holds it."""
        fd = os.open(os.path.join(self.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.pwrite(fd, b"run 20261115T190000Z, pid 4242\n", 0)

    def answering(self, script):
        """A check that is not the press's: a script whose stdout and exit are the test's."""
        return mock.patch.dict(uc.CFG, {"answer_cmd": [sys.executable, "-c", script]})

    # -- it starts ------------------------------------------------------------------------

    def test_a_part_that_would_start_is_started_once_by_its_unit(self):
        self.assertEqual(self.ask("/v1/parts/1/start"), (202, {"ok": True, "detail": "part 1 started"}))
        self.assertEqual(self.started(), [["start", "--no-block", UNIT]])

    def test_a_body_is_not_read_and_changes_nothing(self):
        code, _ = self.ask("/v1/parts/1/start", body=b'{"part": 3, "unit": "poweroff.target"}')
        self.assertEqual(code, 202)
        self.assertEqual(self.started(), [["start", "--no-block", UNIT]])

    # -- it does not start, in the part's own words --------------------------------------

    def test_a_part_that_is_running_is_a_409_in_the_presss_own_words_and_starts_nothing(self):
        self.hold_the_press()
        self.assertEqual(self.ask("/v1/parts/1/start"), (409, {"error": "part 1 is running"}))
        self.assertEqual(self.started(), [])

    def test_parts_that_are_not_built_say_so_and_start_nothing(self):
        for part in ("2", "3"):
            with self.subTest(part=part):
                self.assertEqual(self.ask("/v1/parts/%s/start" % part),
                                 (409, {"error": "not built yet"}))
        self.assertEqual(self.started(), [])

    def test_the_words_are_the_parts_and_none_of_this_daemons(self):
        script = 'print(\'{"part": 1, "live": false, "why": "an update is being lifted by hand"}\')'
        with self.answering(script):
            self.assertEqual(self.ask("/v1/parts/1/start"),
                             (409, {"error": "an update is being lifted by hand"}))
        self.assertEqual(self.started(), [])

    # -- a check that could not be had is never a start ----------------------------------

    def test_a_check_that_fails_is_a_500_that_says_what_it_said(self):
        with self.answering('import sys; print("the press\'s lock was not read: EIO", file=sys.stderr); sys.exit(1)'):
            code, body = self.ask("/v1/parts/1/start")
        self.assertEqual(code, 500)
        self.assertEqual(body["error"], "part 1's check did not answer — it exited 1: the press's "
                                        "lock was not read: EIO")
        self.assertEqual(self.started(), [])

    def test_a_check_that_says_something_else_is_a_500_and_never_a_yes(self):
        cases = [
            ("nothing", "pass"),
            ("words", 'print("would start")'),
            ("an empty object", 'print("{}")'),
            ("another part's answer", 'print(\'{"part": 2, "live": true, "why": null}\')'),
            ("a live that is no boolean", 'print(\'{"part": 1, "live": "true"}\')'),
            ("a refusal with no reason", 'print(\'{"part": 1, "live": false, "why": null}\')'),
            ("a list", 'print(\'[{"part": 1, "live": true}]\')'),
        ]
        for label, script in cases:
            with self.subTest(label), self.answering(script):
                code, body = self.ask("/v1/parts/1/start")
                self.assertEqual(code, 500, body)
                self.assertIn("part 1's check did not answer", body["error"])
        self.assertEqual(self.started(), [])

    def test_a_check_that_hangs_is_given_up_on_and_starts_nothing(self):
        with self.answering("import time; time.sleep(30)"), mock.patch.object(uc, "ANSWER_TIMEOUT_S", 1):
            code, body = self.ask("/v1/parts/1/start")
        self.assertEqual(code, 500)
        self.assertIn("it did not answer within 1 s", body["error"])
        self.assertEqual(self.started(), [])

    def test_a_check_that_is_not_there_is_a_500(self):
        with mock.patch.dict(uc.CFG, {"answer_cmd": [os.path.join(self.tmp, "no-such-program")]}):
            code, body = self.ask("/v1/parts/1/start")
        self.assertEqual(code, 500)
        self.assertIn("it did not run", body["error"])
        self.assertEqual(self.started(), [])

    def test_a_part_that_would_start_with_no_unit_handed_over_is_a_500_by_name(self):
        with mock.patch.dict(uc.CFG, {"units": {}}):
            code, body = self.ask("/v1/parts/1/start")
        self.assertEqual(code, 500)
        self.assertEqual(body["error"], "part 1 says it would start, and this daemon is handed no "
                                        "unit for it")
        self.assertEqual(self.started(), [])

    def test_a_start_systemd_turns_down_is_said(self):
        with mock.patch.dict(os.environ, {"FAKE_SYSTEMCTL_FAILS": "Failed to start: Unit is masked."}):
            code, body = self.ask("/v1/parts/1/start")
        self.assertEqual(code, 500)
        self.assertEqual(body["error"], "systemctl start failed: Failed to start: Unit is masked.")
        self.assertEqual(len(self.started()), 1)

    # -- who may ask, and what ------------------------------------------------------------

    def test_no_bearer_or_a_wrong_one_is_a_401_before_anything_is_asked(self):
        asked = os.path.join(self.tmp, "asked")
        with self.answering("open(%r, 'a').write('asked\\n'); print('{}')" % asked):
            for token in (None, "", "another-token", TOKEN + "x"):
                with self.subTest(token=token):
                    code, body = self.ask("/v1/parts/1/start", token=token)
                    self.assertEqual((code, body), (401, {"error": "bad or missing bearer"}))
        self.assertFalse(os.path.exists(asked))
        self.assertEqual(self.started(), [])

    def test_every_other_path_is_a_404_that_reaches_nothing(self):
        asked = os.path.join(self.tmp, "asked")
        paths = ["/v1/press", "/v1/parts/4/start", "/v1/parts/0/start", "/v1/parts/01/start",
                 "/v1/parts/1/start/", "/v1/parts/1/start?part=2", "/v1/parts/1/stop",
                 "/v1/parts//start", "/v1/parts/1", "/healthz", "/"]
        with self.answering("open(%r, 'a').write('asked\\n'); print('{}')" % asked):
            for path in paths:
                with self.subTest(path=path):
                    self.assertEqual(self.ask(path), (404, {"error": "unknown path"}))
            # The verb takes a POST and nothing else.
            self.assertEqual(self.ask("/v1/parts/1/start", method="GET"),
                             (404, {"error": "unknown path"}))
        self.assertFalse(os.path.exists(asked))
        self.assertEqual(self.started(), [])

    def test_healthz_answers_without_a_bearer(self):
        self.assertEqual(self.ask("/healthz", method="GET", token=None), (200, {"ok": True}))

    # -- its own teeth --------------------------------------------------------------------

    def test_the_self_test_it_runs_at_every_start_passes(self):
        p = subprocess.run([sys.executable, os.path.join(HERE, "update_control.py"), "--self-test"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("self-test: 10/10", p.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
