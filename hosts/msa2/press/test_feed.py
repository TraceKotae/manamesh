#!/usr/bin/env python3
"""The suite of press-feed (feed.py, beside this file): the press's one lock, each part's
answer and every picture the entry on the hub's feed can hold, each fired once. It runs where
msa2's system is built (hosts/msa2/press.nix), so an entry broken by an edit fails the gate and
not the wall. By hand: `python3 hosts/msa2/press/test_feed.py`.

The locks are the kernel's own, taken here through a second open of the same file — which is
what another process's hold is to this one. What no test here shows — a run of part 1 writing
the entry at its start and at its end, and the reporter writing it after a run that was
killed — is in test_prepare.py and test_report.py.
"""
import contextlib
import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import feed  # noqa: E402

FEED = os.path.join(HERE, "feed.py")


def run_of(run_id, outcome, ended=None, why=()):
    started = "%s-%s-%sT%s:%s:%sZ" % (run_id[0:4], run_id[4:6], run_id[6:8],
                                      run_id[9:11], run_id[11:13], run_id[13:15])
    return {"id": run_id, "started": started, "ended": ended, "outcome": outcome, "why": list(why)}


MORNING = run_of("20261115T064500Z", "prepared", ended="2026-11-15T06:45:32Z")
NOON = run_of("20261115T120000Z", "not prepared", ended="2026-11-15T12:00:26Z",
              why=["wallbee: its repo was not read — HTTP 401"])
FLYING = run_of("20261115T130000Z", "running")


class Suite(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp(prefix="press-feed-")
        self.addCleanup(shutil.rmtree, self.state, ignore_errors=True)

    def leave(self, newest, finished=None, prepared=None, **change):
        """A status as part 1 writes it."""
        if finished is None and newest is not None and newest["outcome"] != "running":
            finished = newest
        status = {"schema": "press-status/v1", "written": "2026-11-15T13:00:01Z", "newest": newest,
                  "finished": finished, "prepared": prepared, "process": None}
        status.update(change)
        with open(os.path.join(self.state, "status.json"), "w") as f:
            json.dump(status, f)

    def hold(self, how=fcntl.LOCK_EX, text=b"run 20261115T130000Z, pid 4242\n"):
        """The press's lock, held as another process holds it, until the test ends."""
        fd = os.open(os.path.join(self.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, how)
        if text:
            os.pwrite(fd, text, 0)
        return fd

    def entry(self):
        with open(os.path.join(self.state, "feed.json")) as f:
            return json.load(f)

    def cli(self, *args):
        return subprocess.run([sys.executable, FEED] + list(args), capture_output=True, text=True,
                              timeout=60)

    # -- the press's one lock ------------------------------------------------------------

    def test_a_folder_no_part_has_started_in_holds_no_lock(self):
        self.assertEqual(feed.held(self.state), (False, ""))
        self.assertFalse(os.path.exists(os.path.join(self.state, "lock")))

    def test_a_lock_another_holds_is_held_and_names_its_holder(self):
        self.hold()
        self.assertEqual(feed.held(self.state), (True, "run 20261115T130000Z, pid 4242"))
        # Asked twice: the question keeps nothing, so it is still the other's alone.
        self.assertEqual(feed.held(self.state)[0], True)

    def test_a_lock_nobody_holds_is_free_and_the_question_leaves_it_free(self):
        fd = self.hold()
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual(feed.held(self.state), (False, ""))
        mine, holder = feed.claim(self.state)
        self.addCleanup(os.close, mine)
        self.assertIsNone(holder)

    def test_a_start_takes_the_lock_and_a_second_is_told_who_holds_it(self):
        fd, holder = feed.claim(self.state)
        self.addCleanup(os.close, fd)
        self.assertIsNone(holder)
        os.pwrite(fd, b"run 20261115T130000Z, pid 4242\n", 0)
        began = time.monotonic()
        again, holder = feed.claim(self.state)
        self.assertIsNone(again)
        self.assertEqual(holder, "run 20261115T130000Z, pid 4242")
        # It tried for its whole second before it said so.
        self.assertGreaterEqual(time.monotonic() - began,
                                (feed.CLAIM_TRIES - 1) * feed.CLAIM_WAIT_S)

    def test_a_question_asked_at_the_instant_of_a_start_does_not_turn_it_away(self):
        # `held` keeps a shared lock for an instant. Here one is kept for a third of the
        # start's patience: the start waits it out and is not refused.
        asking = self.hold(fcntl.LOCK_SH, text=None)
        threading.Timer(feed.CLAIM_TRIES * feed.CLAIM_WAIT_S / 3,
                        lambda: fcntl.flock(asking, fcntl.LOCK_UN)).start()
        fd, holder = feed.claim(self.state)
        self.assertIsNotNone(fd, holder)
        os.close(fd)

    def test_two_questions_at_once_do_not_read_each_other_as_a_part(self):
        self.hold(fcntl.LOCK_SH, text=None)
        self.assertEqual(feed.held(self.state), (False, ""))

    # -- each part's answer --------------------------------------------------------------

    def test_part_1_would_start_when_no_part_is_running(self):
        self.assertEqual(feed.answer(1, feed.ask(self.state)),
                         {"part": 1, "live": True, "why": None, "does": feed.DOES[1],
                          "acts_on": feed.ACTS_ON[1]})

    def test_part_1_would_not_start_while_a_part_is_running_and_says_so(self):
        self.hold()
        self.assertEqual(feed.answer(1, feed.ask(self.state)),
                         {"part": 1, "live": False, "why": "part 1 is running",
                          "does": feed.DOES[1], "acts_on": None})

    def test_parts_2_and_3_are_not_built_whatever_the_lock_says(self):
        for running in (False, True, OSError("no")):
            for part in (2, 3):
                with self.subTest(part=part, running=running):
                    got = feed.answer(part, running)
                    self.assertEqual((got["live"], got["why"], got["acts_on"]),
                                     (False, "not built yet", None))
                    self.assertEqual(got["does"], feed.DOES[part])

    def test_a_lock_that_could_not_be_asked_is_never_a_part_that_would_start(self):
        with mock.patch.object(feed, "held", side_effect=PermissionError(13, "Permission denied")):
            running = feed.ask(self.state)
        got = feed.answer(1, running)
        self.assertFalse(got["live"])
        self.assertIn("the press's lock was not read", got["why"])
        self.assertIn("Permission denied", got["why"])
        self.assertIsNone(got["acts_on"])

    def test_a_part_the_press_does_not_have_is_refused(self):
        for part in (0, 4, "1", None):
            with self.subTest(part=part), self.assertRaises(feed.Refusal):
                feed.answer(part, False)

    # -- the entry -----------------------------------------------------------------------

    def test_at_rest_the_entry_says_what_is_prepared_and_that_part_1_would_start(self):
        self.leave(MORNING, prepared=MORNING)
        got = feed.compose(self.state)
        self.assertEqual(sorted(got), ["parts", "run", "schema", "stands", "unread", "written"])
        self.assertEqual(got["schema"], "press-feed/v1")
        self.assertIsNone(got["unread"])
        self.assertEqual(got["stands"], {"prepared": {"run": "20261115T064500Z",
                                                     "at": "2026-11-15T06:45:32Z"},
                                         "staged": None, "live": None, "main": "open", "hold": None})
        self.assertEqual(got["run"], {"part": 1, "id": "20261115T064500Z",
                                      "started": "2026-11-15T06:45:00Z",
                                      "ended": "2026-11-15T06:45:32Z", "outcome": "prepared",
                                      "why": []})
        self.assertEqual([p["part"] for p in got["parts"]], [1, 2, 3])
        self.assertEqual(got["parts"][0], {"part": 1, "live": True, "why": None,
                                           "does": feed.DOES[1], "acts_on": feed.ACTS_ON[1],
                                           "last": {"at": "2026-11-15T06:45:32Z",
                                                    "outcome": "prepared"}})
        for part in got["parts"][1:]:
            self.assertEqual((part["live"], part["why"], part["last"]), (False, "not built yet", None))

    def test_a_run_that_did_not_end_prepared_is_the_last_run_and_the_older_update_still_stands(self):
        self.leave(NOON, prepared=MORNING)
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["id"], got["run"]["outcome"], got["run"]["why"]),
                         ("20261115T120000Z", "not prepared", NOON["why"]))
        self.assertEqual(got["parts"][0]["last"], {"at": "2026-11-15T12:00:26Z",
                                                   "outcome": "not prepared"})
        self.assertTrue(got["parts"][0]["live"])
        self.assertEqual(got["stands"]["prepared"]["run"], "20261115T064500Z")

    def test_while_a_run_is_in_flight_the_entry_says_so_and_keeps_what_ended_before_it(self):
        self.leave(FLYING, finished=NOON, prepared=MORNING)
        self.hold()
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["id"], got["run"]["outcome"], got["run"]["ended"]),
                         ("20261115T130000Z", "running", None))
        self.assertEqual((got["parts"][0]["live"], got["parts"][0]["why"]),
                         (False, "part 1 is running"))
        self.assertEqual(got["parts"][0]["last"], {"at": "2026-11-15T12:00:26Z",
                                                   "outcome": "not prepared"})
        self.assertEqual(got["stands"]["prepared"]["run"], "20261115T064500Z")

    def test_a_run_tells_of_the_lock_it_holds_itself_which_it_cannot_ask(self):
        # At its start: the status says running, and the run says so of its own lock.
        self.leave(FLYING, finished=MORNING, prepared=MORNING)
        with mock.patch.object(feed, "held", side_effect=AssertionError("asked the lock")):
            got = feed.compose(self.state, mine="running")
            self.assertEqual((got["run"]["outcome"], got["parts"][0]["live"]), ("running", False))
            # At its end: the status says how it ended, and part 1 would start again although
            # this process still holds the lock.
            self.leave(dict(FLYING, outcome="prepared", ended="2026-11-15T13:00:20Z"))
            got = feed.compose(self.state, mine="ended")
            self.assertEqual((got["run"]["outcome"], got["parts"][0]["live"]), ("prepared", True))
        with self.assertRaises(ValueError):
            feed.compose(self.state, mine="flying")

    def test_a_run_that_ended_without_a_word_is_told_to_the_wall_as_died(self):
        # The status still says running, and nothing holds the lock.
        self.leave(FLYING, finished=MORNING, prepared=MORNING)
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["id"], got["run"]["outcome"]), ("20261115T130000Z", "died"))
        self.assertEqual(got["run"]["why"], [feed.DIED])
        self.assertTrue(got["parts"][0]["live"])
        # It is the run that ran last, and it has no end: its start is when.
        self.assertEqual(got["parts"][0]["last"], {"at": "2026-11-15T13:00:00Z", "outcome": "died"})

    def test_a_lock_that_could_not_be_asked_leaves_the_run_as_the_status_has_it(self):
        self.leave(FLYING, finished=MORNING, prepared=MORNING)
        with mock.patch.object(feed, "held", side_effect=OSError(5, "Input/output error")):
            got = feed.compose(self.state)
        self.assertEqual(got["run"]["outcome"], "running")
        self.assertFalse(got["parts"][0]["live"])
        self.assertIn("the press's lock was not read", got["parts"][0]["why"])

    def test_a_status_that_cannot_be_read_is_unread_by_name_and_never_nothing_prepared(self):
        whole = {"schema": "press-status/v1", "newest": MORNING, "finished": MORNING,
                 "prepared": MORNING, "process": None}
        cases = [
            ("no file", None, "the press's status was not read"),
            ("half a file", "{half a stat", "the press's status was not read"),
            ("another schema", dict(whole, schema="press-prepared/v2"), "is not a press-status/v1"),
            ("no run", dict(whole, newest=None, finished=None, prepared=None), "names no run"),
            ("a run with no outcome", dict(whole, newest={"id": "20261115T064500Z", "why": []}),
             "names no run under `newest`"),
            ("a prepared update that is no run", dict(whole, prepared={"id": 7}),
             "names no run under `prepared`"),
        ]
        path = os.path.join(self.state, "status.json")
        for label, status, word in cases:
            with self.subTest(label):
                if status is None:
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(path)
                else:
                    with open(path, "w") as f:
                        f.write(status if isinstance(status, str) else json.dumps(status))
                got = feed.compose(self.state)
                self.assertIn(word, got["unread"])
                self.assertIsNone(got["run"])
                self.assertIsNone(got["stands"]["prepared"])
                self.assertIsNone(got["parts"][0]["last"])
                # The lock was still asked: part 1's answer does not rest on the status.
                self.assertTrue(got["parts"][0]["live"])

    # -- writing it ----------------------------------------------------------------------

    def test_a_write_leaves_one_whole_file_and_no_other(self):
        self.leave(MORNING, prepared=MORNING)
        got = feed.write(self.state)
        self.assertEqual(self.entry(), got)
        self.assertEqual(sorted(os.listdir(self.state)),
                         ["feed.json", "feed.lock", "status.json"])

    def test_every_write_reads_what_is_true_only_once_it_holds_the_entry(self):
        self.leave(MORNING, prepared=MORNING)
        seen = []

        def composed(state, mine=None, when=None):
            other = os.open(os.path.join(state, "feed.lock"), os.O_RDWR)
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                seen.append("free")
            except BlockingIOError:
                seen.append("held")
            finally:
                os.close(other)
            return {"schema": "press-feed/v1"}

        with mock.patch.object(feed, "compose", composed):
            feed.write(self.state)
        self.assertEqual(seen, ["held"])

    def test_a_writer_waits_for_the_other_and_gives_up_by_name(self):
        self.leave(MORNING, prepared=MORNING)
        other = os.open(os.path.join(self.state, "feed.lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, other)
        fcntl.flock(other, fcntl.LOCK_EX)
        with mock.patch.object(feed, "WRITE_TRIES", 4), mock.patch.object(feed, "WRITE_WAIT_S", 0.01):
            with self.assertRaises(feed.Busy) as caught:
                feed.write(self.state)
        self.assertIn("another writer held the entry", str(caught.exception))
        self.assertFalse(os.path.exists(os.path.join(self.state, "feed.json")))
        # Once the other is done, the wait is all it costs.
        threading.Timer(0.2, lambda: fcntl.flock(other, fcntl.LOCK_UN)).start()
        self.assertEqual(feed.write(self.state)["run"]["id"], "20261115T064500Z")

    def test_a_folder_that_will_not_take_the_entry_is_an_error_and_never_half_a_file(self):
        self.leave(MORNING, prepared=MORNING)
        os.makedirs(os.path.join(self.state, "feed.json", "in-the-way"))
        with self.assertRaises(OSError):
            feed.write(self.state)

    # -- by hand, and for the button -----------------------------------------------------

    def test_an_answer_is_one_line_of_json_asked_of_the_lock_alone(self):
        p = self.cli("--state", self.state, "--answer", "1")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(json.loads(p.stdout), feed.answer(1, False))
        self.assertEqual(p.stdout.count("\n"), 1)
        self.hold()
        p = self.cli("--state", self.state, "--answer", "1")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["why"], "part 1 is running")
        p = self.cli("--state", self.state, "--answer", "3")
        self.assertEqual(json.loads(p.stdout)["why"], "not built yet")
        # No status was read for any of them, and nothing was written.
        self.assertEqual(os.listdir(self.state), ["lock"])

    def test_an_answer_that_could_not_be_had_is_exit_1_and_nothing_on_stdout(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(feed, "held", side_effect=PermissionError(13, "Permission denied")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = feed.main(["--state", self.state, "--answer", "1"])
        self.assertEqual((code, out.getvalue()), (1, ""))
        self.assertIn("the press's lock was not read", err.getvalue())

    def test_a_write_by_hand_says_what_it_wrote(self):
        self.leave(MORNING, prepared=MORNING)
        p = self.cli("--state", self.state, "--write")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("written: run 20261115T064500Z prepared; part 1 would start", p.stdout)
        self.assertEqual(self.entry()["run"]["id"], "20261115T064500Z")
        os.remove(os.path.join(self.state, "feed.json"))
        os.makedirs(os.path.join(self.state, "feed.json", "in-the-way"))
        p = self.cli("--state", self.state, "--write")
        self.assertEqual(p.returncode, 1)
        self.assertIn("the entry was not written", p.stderr)

    def test_what_it_does_not_understand_is_refused_before_anything_is_read(self):
        cases = [
            ("no argument", []),
            ("no mode", ["--state", self.state]),
            ("both modes", ["--state", self.state, "--write", "--answer", "1"]),
            ("an unknown argument", ["--state", self.state, "--write", "--now"]),
            ("a part the press does not have", ["--state", self.state, "--answer", "4"]),
            ("a part that is no number", ["--state", self.state, "--answer", "one"]),
            ("a state folder that is no path", ["--state", "state", "--write"]),
            ("the modes the other way round", ["--write", "--state", self.state]),
        ]
        for label, argv in cases:
            with self.subTest(label):
                p = self.cli(*argv)
                self.assertEqual(p.returncode, 2, label)
                self.assertIn("refused:", p.stderr)
                self.assertIn(feed.USAGE, p.stderr)
                self.assertEqual(p.stdout, "")
                self.assertEqual(os.listdir(self.state), [], label)


if __name__ == "__main__":
    unittest.main(verbosity=2)
