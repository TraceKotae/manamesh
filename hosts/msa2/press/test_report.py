#!/usr/bin/env python3
"""The suite of press-report (report.py): every verdict the row can be handed, fired once.

It asks the real `systemd-analyze` about every schedule — the lateness is systemd's own
reading of the timer's line, so a stand-in would prove nothing — and it pushes to a real
HTTP server on this box's loopback. It runs where msa2's system is built
(hosts/msa2/press.nix), on the unit's own PATH, so a verdict broken by an edit fails the gate.
"""
import contextlib
import datetime
import http.server
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
UTC = datetime.timezone.utc
DAILY = "*-*-* 06:45:00 UTC"
# 2026-11-15, the day the suite's runs are of, is a Sunday.
WEEKLY = "Sun *-*-* 06:45:00 UTC"


def load(name):
    spec = importlib.util.spec_from_file_location("press_" + name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


report = load("report")
prepare = report.prepare


def at(text):
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def run_of(run_id, outcome, ended=None, why=()):
    started = datetime.datetime.strptime(run_id, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": run_id, "started": started, "ended": ended, "outcome": outcome, "why": list(why)}


def status_of(newest, finished=None, prepared=None, process=None):
    if finished is None and newest["outcome"] != "running":
        finished = newest
    return {"schema": "press-status/v1", "written": "2026-11-15T06:45:40Z", "newest": newest,
            "finished": finished, "prepared": prepared, "process": process}


MORNING = run_of("20261115T064500Z", "prepared", ended="2026-11-15T06:45:32Z")
SOON_AFTER = at("2026-11-15T06:46:00Z")


class Gatus(http.server.BaseHTTPRequestHandler):
    """A row that takes pushes: every request is kept, and answered as the test says."""
    def do_POST(self):
        self.server.seen.append((self.command, self.path, self.headers.get("Authorization")))
        self.send_response(self.server.answer)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_POST

    def log_message(self, *_args):
        pass


class Suite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="press-report-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gatus)
        self.server.seen, self.server.answer = [], 200
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.status_file = os.path.join(self.tmp, "status.json")
        self.token_file = os.path.join(self.tmp, "token")
        with open(self.token_file, "w") as f:
            f.write("the-push-token\n")

    def config(self, **change):
        config = {"schema": "press-report/v2", "state_dir": self.tmp, "schedule": DAILY,
                  "grace_s": 3600, "token_file": self.token_file,
                  "push_url": "http://127.0.0.1:%d/api/v1/endpoints/services_press-prepare/external"
                              % self.server.server_address[1]}
        for key, value in change.items():
            if value is None:
                del config[key]
            else:
                config[key] = value
        return config

    def config_file(self, **change):
        path = os.path.join(self.tmp, "config.json")
        with open(path, "w") as f:
            json.dump(self.config(**change), f)
        return path

    def leave(self, status):
        with open(self.status_file, "w") as f:
            f.write(status if isinstance(status, str) else json.dumps(status))

    def run_report(self, when=SOON_AFTER, **change):
        """One report as the unit makes it; returns (what it said, the pushes Gatus saw)."""
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            report.report(self.config(**change), when)
        seen, self.server.seen = self.server.seen, []
        return said.getvalue(), [(method, urllib.parse.urlsplit(path).path,
                                  dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(path).query,
                                                              keep_blank_values=True)), auth)
                                 for method, path, auth in seen]

    def judged(self, status, when=SOON_AFTER, schedule=DAILY, grace_s=3600, **how):
        return report.judge(status, when, schedule, grace_s, **how)

    # -- green ---------------------------------------------------------------------------

    def test_a_prepared_run_with_none_overdue_is_green(self):
        self.assertEqual(self.judged(status_of(MORNING)), (True, ""))

    # -- red: how the newest run ended ---------------------------------------------------

    def test_a_run_that_did_not_end_prepared_is_red_in_its_own_words(self):
        cases = [
            ("not prepared", ["wallbee: its view is unread — nix said something beside its two lists"]),
            ("crashed", ["RuntimeError: the store is gone"]),
            ("stopped", ["stopped by SIGTERM"]),
            ("died", ["the run ended without writing its outcome"]),
            ("unread", ["its record was not read: Expecting value"]),
        ]
        for outcome, why in cases:
            with self.subTest(outcome):
                run = run_of("20261115T064500Z", outcome, ended="2026-11-15T06:45:32Z", why=why)
                success, error = self.judged(status_of(run))
                self.assertFalse(success)
                self.assertEqual(error, "run 20261115T064500Z %s: %s" % (outcome, why[0]))

    def test_every_reason_of_a_run_is_in_the_error_and_the_error_is_sized_for_a_sentence(self):
        why = ["nas: will not build — error: Cannot build", "wallbee: unread — HTTP Basic: Access denied"]
        run = run_of("20261115T064500Z", "not prepared", ended="2026-11-15T06:45:32Z", why=why)
        self.assertEqual(self.judged(status_of(run))[1],
                         "run 20261115T064500Z not prepared: %s; %s" % tuple(why))
        long = run_of("20261115T064500Z", "not prepared", ended="2026-11-15T06:45:32Z",
                      why=["box%d: will not build — %s" % (n, "x" * 80) for n in range(9)])
        error = self.judged(status_of(long))[1]
        self.assertEqual(len(error), report.ERROR_MAX)
        self.assertTrue(error.endswith("…"))
        silent = run_of("20261115T064500Z", "crashed", ended="2026-11-15T06:45:32Z")
        self.assertEqual(self.judged(status_of(silent))[1],
                         "run 20261115T064500Z crashed: it says no more")

    # -- a run in flight, and one that died ----------------------------------------------

    def test_while_a_run_is_in_flight_the_row_keeps_what_the_last_ended_run_left(self):
        me = prepare.process_of(os.getpid())
        flying = run_of("20261116T064500Z", "running")
        # Long past the schedule's next time: a run in flight is never overdue.
        late = at("2026-11-18T12:00:00Z")
        self.assertEqual(self.judged(status_of(flying, finished=MORNING, process=me), when=late),
                         (True, ""))
        failed = run_of("20261115T064500Z", "not prepared", ended="2026-11-15T06:45:32Z",
                        why=["nas: will not build"])
        self.assertEqual(self.judged(status_of(flying, finished=failed, process=me), when=late),
                         (False, "run 20261115T064500Z not prepared: nas: will not build"))

    def test_before_any_run_has_ended_nothing_is_pushed(self):
        me = prepare.process_of(os.getpid())
        first = status_of(run_of("20261115T064500Z", "running"), process=me)
        self.assertIsNone(self.judged(first))
        self.leave(first)
        said, pushes = self.run_report()
        self.assertEqual(pushes, [])
        self.assertIn("nothing pushed: the first run is in flight", said)

    def test_a_run_that_ended_without_a_word_is_red_although_its_record_says_running(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        name = prepare.process_of(child.pid)
        self.assertTrue(prepare.alive(name))
        child.kill()
        child.wait()
        dead = status_of(run_of("20261115T064500Z", "running"), finished=MORNING, process=name)
        success, error = self.judged(dead)
        self.assertFalse(success)
        self.assertIn("run 20261115T064500Z ended without a word", error)
        # The run before it was prepared, and that does not make this one fine.
        self.assertNotIn("prepared", error)
        # A status that names no process at all is not a run in flight either.
        nameless = status_of(run_of("20261115T064500Z", "running"), finished=MORNING)
        self.assertIn("ended without a word", self.judged(nameless)[1])

    # -- the entry on the hub's feed -----------------------------------------------------

    def entry(self):
        with open(os.path.join(self.tmp, "feed.json")) as f:
            return json.load(f)

    def block_the_entry(self):
        """A folder that will not take the entry: something else sits where it goes."""
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(self.tmp, "feed.json"))
        os.makedirs(os.path.join(self.tmp, "feed.json", "in-the-way"))

    def test_every_pass_writes_the_entry_anew_from_what_is_true_then(self):
        self.leave(status_of(MORNING, prepared=MORNING))
        said, pushes = self.run_report()
        self.assertEqual(pushes[0][2], {"success": "true", "error": ""})
        entry = self.entry()
        self.assertEqual((entry["schema"], entry["run"]["id"], entry["run"]["outcome"]),
                         ("press-feed/v1", "20261115T064500Z", "prepared"))
        self.assertTrue(entry["parts"][0]["live"])
        # A run that was killed wrote no ending. The pass its unit's ExecStopPost starts finds
        # the status still saying running and nothing holding the lock, and tells the wall.
        self.leave(status_of(run_of("20261115T130213Z", "running"), finished=MORNING,
                             prepared=MORNING))
        said, pushes = self.run_report()
        self.assertIn("run 20261115T130213Z ended without a word", pushes[0][2]["error"])
        entry = self.entry()
        self.assertEqual((entry["run"]["id"], entry["run"]["outcome"]), ("20261115T130213Z", "died"))
        self.assertTrue(entry["parts"][0]["live"])

    def test_an_entry_that_could_not_be_written_reds_the_row_by_name(self):
        self.leave(status_of(MORNING))
        self.block_the_entry()
        said, pushes = self.run_report()
        self.assertEqual(len(pushes), 1, said)
        self.assertEqual(pushes[0][2]["success"], "false")
        self.assertIn("the press's entry on the hub's feed was not written", pushes[0][2]["error"])
        self.assertIn("IsADirectoryError", pushes[0][2]["error"])
        self.assertIn("RED", said)

    def test_an_unwritten_entry_is_said_beside_what_the_run_left_never_in_its_place(self):
        self.leave(status_of(run_of("20261115T064500Z", "not prepared", ended="2026-11-15T06:45:32Z",
                                    why=["nas: will not build"])))
        self.block_the_entry()
        said, pushes = self.run_report()
        error = pushes[0][2]["error"]
        self.assertIn("run 20261115T064500Z not prepared: nas: will not build", error)
        self.assertIn(" — and the press's entry on the hub's feed was not written", error)
        self.assertLessEqual(len(error), report.ERROR_MAX)
        # Beside a status that could not be read, too.
        os.remove(self.status_file)
        said, pushes = self.run_report()
        error = pushes[0][2]["error"]
        self.assertIn("the press's status was not read", error)
        self.assertIn(" — and the press's entry on the hub's feed was not written", error)

    def test_before_any_run_has_ended_an_unwritten_entry_is_still_pushed(self):
        me = prepare.process_of(os.getpid())
        self.leave(status_of(run_of("20261115T064500Z", "running"), process=me))
        self.block_the_entry()
        said, pushes = self.run_report()
        self.assertEqual(len(pushes), 1, said)
        self.assertEqual(pushes[0][2]["success"], "false")
        self.assertIn("the press's entry on the hub's feed was not written", pushes[0][2]["error"])

    # -- overdue: the schedule's own line, read by systemd ---------------------------------

    def test_a_run_overdue_by_more_than_the_grace_is_red_and_one_within_it_is_not(self):
        # Daily at 06:45 UTC; the newest run ended on the 15th at 06:45:32, so the next was
        # due on the 16th at 06:45:00 and the grace ends an hour after that.
        self.assertEqual(self.judged(status_of(MORNING), when=at("2026-11-16T07:45:00Z")), (True, ""))
        success, error = self.judged(status_of(MORNING), when=at("2026-11-16T07:45:01Z"))
        self.assertFalse(success)
        self.assertEqual(error, "no run started at its time — one was due 2026-11-16T06:45:00Z by the "
                                "schedule '*-*-* 06:45:00 UTC', and the newest, 20261115T064500Z, is of "
                                "2026-11-15T06:45:32Z")
        self.assertEqual(self.judged(status_of(MORNING), when=at("2026-11-16T07:45:01Z"),
                                     grace_s=7200), (True, ""))

    def test_the_schedule_line_alone_moves_the_lateness(self):
        # The same run, three days on: overdue under a daily schedule, in time under a weekly
        # one — nothing else was changed.
        when = at("2026-11-18T12:00:00Z")
        self.assertFalse(self.judged(status_of(MORNING), when=when, schedule=DAILY)[0])
        self.assertEqual(self.judged(status_of(MORNING), when=when, schedule=WEEKLY), (True, ""))
        success, error = self.judged(status_of(MORNING), when=at("2026-11-22T07:45:01Z"),
                                     schedule=WEEKLY)
        self.assertFalse(success)
        self.assertIn("one was due 2026-11-22T06:45:00Z", error)

    def test_a_run_in_flight_when_the_schedules_time_came_was_that_times_run(self):
        # Started by hand a minute before the timer's time and still running at it: the timer's
        # start joined it, and no second run came. It is not overdue that day.
        by_hand = run_of("20261115T064400Z", "prepared", ended="2026-11-15T06:46:10Z")
        self.assertEqual(self.judged(status_of(by_hand), when=at("2026-11-15T12:00:00Z")), (True, ""))
        # One that had ended before the time was not that time's run.
        earlier = run_of("20261115T064000Z", "prepared", ended="2026-11-15T06:41:00Z")
        self.assertIn("one was due 2026-11-15T06:45:00Z",
                      self.judged(status_of(earlier), when=at("2026-11-15T12:00:00Z"))[1])

    def test_a_run_that_is_red_and_overdue_says_both(self):
        died = run_of("20261115T064500Z", "died", why=["the run ended without writing its outcome"])
        success, error = self.judged(status_of(died), when=at("2026-11-16T09:00:00Z"))
        self.assertFalse(success)
        self.assertIn("run 20261115T064500Z died: the run ended without writing its outcome — and "
                      "no run started at its time", error)
        # It has no end, so the next one was due after its start.
        self.assertIn("is of 2026-11-15T06:45:00Z", error)

    def test_a_long_reason_never_pushes_a_second_fault_out_of_the_error(self):
        # Read on the live row, 2026-11-15: the forge's own words for a wrong token filled the
        # whole line, and "no run started at its time" behind them was cut away.
        forge = ("wallbee: unread — the fetch of main failed 2 times, 5 s waited — remote: HTTP "
                 "Basic: Access denied. If a password was provided for Git authentication, the "
                 "password was incorrect or you're required to use a token instead of a password. "
                 "If a token was provided, it was either incorrect, expired, or improperly scoped.")
        failed = run_of("20261115T064500Z", "not prepared", ended="2026-11-15T06:45:32Z", why=[forge])
        success, error = self.judged(status_of(failed), when=at("2026-11-16T09:00:00Z"))
        self.assertFalse(success)
        self.assertLessEqual(len(error), report.ERROR_MAX)
        self.assertTrue(error.startswith("run 20261115T064500Z not prepared: wallbee: unread — the "
                                         "fetch of main failed 2 times"), error)
        self.assertIn("… — and no run started at its time — one was due 2026-11-16T06:45:00Z by the "
                      "schedule '*-*-* 06:45:00 UTC', and the newest, 20261115T064500Z, is of "
                      "2026-11-15T06:45:32Z", error)
        # Two reasons in someone else's words share what the fixed ones leave: a run's and systemd's.
        success, error = self.judged(status_of(failed), schedule="every other tuesday")
        self.assertLessEqual(len(error), report.ERROR_MAX)
        self.assertIn("run 20261115T064500Z not prepared: wallbee: unread", error)
        self.assertIn(" — and the schedule 'every other tuesday' was not read", error)
        # Alone, a long reason has the whole line.
        self.assertEqual(len(self.judged(status_of(failed))[1]), report.ERROR_MAX)

    def test_a_schedule_that_cannot_be_read_is_red_and_keeps_what_the_run_left(self):
        success, error = self.judged(status_of(MORNING), schedule="every other tuesday")
        self.assertFalse(success)
        self.assertIn("the schedule 'every other tuesday' was not read", error)
        self.assertIn("Failed to parse calendar specification", error)
        failed = run_of("20261115T064500Z", "crashed", ended="2026-11-15T06:45:32Z", why=["boom"])
        error = self.judged(status_of(failed), schedule="every other tuesday")[1]
        self.assertIn("run 20261115T064500Z crashed: boom — and the schedule", error)

    def test_systemd_is_asked_in_utc_for_the_first_time_strictly_after(self):
        self.assertEqual(report.next_due(DAILY, at("2026-11-15T06:44:59Z")), at("2026-11-15T06:45:00Z"))
        self.assertEqual(report.next_due(DAILY, at("2026-11-15T06:45:00Z")), at("2026-11-16T06:45:00Z"))
        self.assertEqual(report.next_due(WEEKLY, at("2026-11-15T06:45:32Z")), at("2026-11-22T06:45:00Z"))

    # -- unread --------------------------------------------------------------------------

    def test_a_status_that_cannot_be_read_is_red_and_never_fine(self):
        whole = status_of(MORNING)
        cases = [
            ("no file", None, "the press's status was not read"),
            ("half a file", "{half a stat", "the press's status was not read"),
            ("another schema", dict(whole, schema="press-prepared/v2"), "is not a press-status/v1"),
            ("no run", dict(whole, newest=None, finished=None), "names no run"),
            ("a run with no outcome", dict(whole, newest={"id": "20261115T064500Z", "why": []}),
             "names no run under `newest`"),
            ("a time that is no time", status_of(dict(MORNING, ended="yesterday")),
             "names a time this reporter cannot read"),
        ]
        for label, status, word in cases:
            with self.subTest(label):
                if status is None:
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(self.status_file)
                else:
                    self.leave(status)
                said, pushes = self.run_report()
                self.assertEqual(len(pushes), 1, said)
                self.assertEqual(pushes[0][2]["success"], "false")
                self.assertIn(word, pushes[0][2]["error"])
                self.assertIn("RED", said)

    # -- the push ------------------------------------------------------------------------

    def test_the_push_is_one_post_with_the_token_and_the_verdict(self):
        self.leave(status_of(MORNING))
        said, pushes = self.run_report()
        self.assertEqual(pushes, [("POST", "/api/v1/endpoints/services_press-prepare/external",
                                   {"success": "true", "error": ""}, "Bearer the-push-token")])
        self.assertIn("green — pushed", said)
        failed = run_of("20261115T064500Z", "not prepared", ended="2026-11-15T06:45:32Z",
                        why=["nas: will not build — error: Cannot build '/nix/store/x.drv' & more"])
        self.leave(status_of(failed))
        said, pushes = self.run_report()
        self.assertEqual(pushes, [("POST", "/api/v1/endpoints/services_press-prepare/external",
                                   {"success": "false",
                                    "error": "run 20261115T064500Z not prepared: nas: will not build — "
                                             "error: Cannot build '/nix/store/x.drv' & more"},
                                   "Bearer the-push-token")])
        self.assertIn("RED: run 20261115T064500Z not prepared", said)

    def test_a_push_gatus_does_not_take_is_said_and_fails_no_unit(self):
        self.leave(status_of(MORNING))
        self.server.answer = 401
        self.assertEqual(report.main(["--config", self.config_file()]), 0)
        self.server.seen = []
        said, pushes = self.run_report()
        self.assertEqual(len(pushes), 1)
        self.assertIn("not pushed: Gatus answered 401", said)
        self.server.answer = 200
        said, pushes = self.run_report(token_file=os.path.join(self.tmp, "no-token"))
        self.assertEqual(pushes, [])
        self.assertIn("not pushed: the push token was not read", said)
        with open(self.token_file, "w") as f:
            f.write("\n")
        said, pushes = self.run_report()
        self.assertEqual(pushes, [])
        self.assertIn("not pushed: the push token's file is empty", said)
        with open(self.token_file, "w") as f:
            f.write("the-push-token\n")
        # An address nothing listens on: the loopback's discard port.
        said, pushes = self.run_report(push_url="http://127.0.0.1:9/external")
        self.assertEqual(pushes, [])
        self.assertIn("not pushed: Gatus was not reached", said)

    def test_a_reporter_that_breaks_says_so_on_its_own_row(self):
        self.leave(status_of(MORNING))
        real = report.judge

        def boom(*_args, **_kw):
            raise RuntimeError("the calendar fell over")
        report.judge = boom
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                said, pushes = self.run_report()
        finally:
            report.judge = real
        self.assertEqual(pushes[0][2], {"success": "false",
                                        "error": "the reporter met something it has no name for — "
                                                 "RuntimeError: the calendar fell over"})

    # -- refused -------------------------------------------------------------------------

    def test_what_it_does_not_understand_is_refused_before_anything_is_read(self):
        cases = [
            ("no argument", []),
            ("an unknown argument", ["--config", self.config_file(), "--dry-run"]),
            ("a config that is not there", ["--config", os.path.join(self.tmp, "none.json")]),
            ("a key the program does not read", ["--config", self.config_file(dry_run=True)]),
            ("a key that is missing", ["--config", self.config_file(grace_s=None)]),
            ("a grace that is no number", ["--config", self.config_file(grace_s="3600")]),
            ("no schedule", ["--config", self.config_file(schedule=" ")]),
            # Read in the box's own zone by the timer and in UTC by this program: an hour apart.
            ("a schedule in no zone", ["--config", self.config_file(schedule="*-*-* 06:45:00")]),
            ("a schedule in another zone",
             ["--config", self.config_file(schedule="*-*-* 07:45:00 Europe/Berlin")]),
            ("a state folder that is no path", ["--config", self.config_file(state_dir="state")]),
            ("the config of before the entry", ["--config", self.config_file(
                schema="press-report/v1", state_dir=None, status_file=self.status_file)]),
            ("an address with a query on it",
             ["--config", self.config_file(push_url="http://127.0.0.1/external?success=true")]),
        ]
        for label, argv in cases:
            with self.subTest(label):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = report.main(argv)
                self.assertEqual(code, 2, label)
                self.assertIn("refused:", err.getvalue())
                self.assertIn("usage: press-report --config FILE", err.getvalue())
                self.assertEqual(self.server.seen, [], label)


if __name__ == "__main__":
    unittest.main(verbosity=2)
