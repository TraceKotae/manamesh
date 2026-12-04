"""Unit tests for hub-demand — no nginx, no systemd, no network.

This gate decides whether the estate's collectors run at all, so the behaviours pinned
here are the ways it could go wrong QUIETLY:

  * gating something nobody asked to gate (a machine consumer starved of its data)
  * a demand file that stops updating because it was deleted rather than truncated
  * "skip" leaking out as a FAILURE, which would page the health publisher every tick
  * an error leaking out as a SKIP — any exit but 255 — which rests its collector for good
  * a feed name reaching the filesystem as a path
  * an answer that says something filed at a level the collectors' units drop, or a
    routine one at a level they keep — the 26,000 lines a day it wrote until 2026-12-02
  * root, through the gate, emptying, stamping or making whatever a link in a log's
    place leads to — the folder is the hub container's nginx's to write in
"""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hub_demand as hd  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def touch(self, feed, age_s=0.0):
        path = hd.demand_path(self.dir, feed)
        with open(path, "a"):
            pass
        when = time.time() - age_s
        os.utime(path, (when, when))
        return path


class TestDue(Base):
    def test_never_asked_for_means_do_not_run(self):
        ok, why, _ = hd.is_due(self.dir, "omada", 90)
        self.assertFalse(ok)
        self.assertIn("ever asked", why)

    def test_recently_asked_for_means_run(self):
        self.touch("omada", 5)
        ok, _, _ = hd.is_due(self.dir, "omada", 90)
        self.assertTrue(ok)

    def test_stale_demand_means_do_not_run(self):
        self.touch("omada", 600)
        ok, why, _ = hd.is_due(self.dir, "omada", 90)
        self.assertFalse(ok)
        self.assertIn("ttl", why)

    def test_one_dropped_poll_does_not_stall_the_collector(self):
        # The wall polls /api/omada every 30 s; a single lost request must not read as
        # "nobody is looking" (its wifi is known to wobble).
        self.touch("omada", 35)
        ok, _, _ = hd.is_due(self.dir, "omada", hd.DEFAULT_TTL)
        self.assertTrue(ok)

    def test_wanted_but_already_fresh_is_skipped(self):
        self.touch("agenda", 1)
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        ok, why, _ = hd.is_due(self.dir, "agenda", 90, out, min_interval=300)
        self.assertFalse(ok)
        self.assertIn("old", why)

    def test_wanted_and_stale_data_runs(self):
        self.touch("agenda", 1)
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        old = time.time() - 600
        os.utime(out, (old, old))
        ok, _, _ = hd.is_due(self.dir, "agenda", 90, out, min_interval=300)
        self.assertTrue(ok)

    def test_missing_payload_always_runs(self):
        # First run after a deploy: wanted, and there is nothing on disk yet.
        self.touch("agenda", 1)
        ok, _, _ = hd.is_due(self.dir, "agenda", 90,
                          os.path.join(self.dir, "nope.json"), min_interval=300)
        self.assertTrue(ok)

    def test_floor_outranks_absent_demand(self):
        # [[train-landing-evidence]] 2026-08-12, caught live: the update train reads
        # the `host` payload from a sandbox that cannot poke, and its landing bar
        # starved the moment nobody watched the wall. Old payload + zero demand must
        # still run.
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        old = time.time() - 300
        os.utime(out, (old, old))
        ok, why, _ = hd.is_due(self.dir, "host", 45, out, stale_floor=120)
        self.assertTrue(ok)
        self.assertIn("floor", why)

    def test_floor_missing_payload_runs_without_demand(self):
        ok, why, _ = hd.is_due(self.dir, "host", 45,
                            os.path.join(self.dir, "nope.json"), stale_floor=120)
        self.assertTrue(ok)
        self.assertIn("missing", why)

    def test_fresh_payload_without_demand_still_skips(self):
        # The floor buys a bounded idle cadence, not an always-on collector: under
        # the floor age with nobody watching, the demand gate still says skip.
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        ok, why, _ = hd.is_due(self.dir, "host", 45, out, stale_floor=120)
        self.assertFalse(ok)
        self.assertIn("ever asked", why)

    def test_floor_zero_changes_nothing(self):
        # Feeds without the flag keep pure demand gating (kestra-stats etc.).
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        old = time.time() - 3600
        os.utime(out, (old, old))
        ok, _, _ = hd.is_due(self.dir, "host", 45, out, stale_floor=0.0)
        self.assertFalse(ok)

    def test_a_clock_that_jumps_forward_does_not_lock_the_gate_open(self):
        # utime in the future -> age clamps to 0, i.e. "just asked". Wrong direction is
        # the safe one: a collector that runs is never a lie, only a cost.
        path = self.touch("omada", 0)
        future = time.time() + 3600
        os.utime(path, (future, future))
        ok, _, _ = hd.is_due(self.dir, "omada", 90)
        self.assertTrue(ok)


class TestSource(Base):
    """`--source`: a payload read before its source last changed is out of date however young
    it is ([[board-fresh-on-open]]) — and demand still decides whether anything runs at all."""

    def aged(self, name, age_s, text="{}"):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        when = time.time() - age_s
        os.utime(path, (when, when))
        return path

    def due(self, payload_age, **kw):
        return hd.is_due(self.dir, "board", 180, self.aged("latest.json", payload_age),
                         min_interval=280, **kw)

    def test_a_source_moved_after_the_payload_runs_inside_the_minimum(self):
        self.touch("board", 0)
        ok, why, _ = self.due(100, source=self.aged("HEAD", 30, "67c8ee3\n"))
        self.assertTrue(ok)
        self.assertIn("source moved", why)

    def test_a_source_not_moved_since_the_payload_keeps_the_minimum(self):
        self.touch("board", 0)
        ok, why, _ = self.due(100, source=self.aged("HEAD", 500, "67c8ee3\n"))
        self.assertFalse(ok)
        self.assertIn("(< 280s), its source not moved since", why)

    def test_a_source_that_cannot_be_read_runs_and_says_so(self):
        # Could not look is not "not moved": the collector reads the checkout itself and names
        # what it cannot read, which a skip here would hide behind a young payload.
        self.touch("board", 0)
        ok, why, _ = self.due(100, source=os.path.join(self.dir, "gone", "HEAD"))
        self.assertTrue(ok)
        self.assertIn("could not be read", why)

    def test_a_moved_source_runs_nothing_with_nobody_looking(self):
        # A landing nobody looks at reads nothing; the next tap does.
        self.touch("board", 999)
        ok, why, _ = self.due(100, source=self.aged("HEAD", 30, "67c8ee3\n"))
        self.assertFalse(ok)
        self.assertIn("last wanted", why)

    def test_an_old_payload_runs_whatever_the_source(self):
        self.touch("board", 0)
        ok, _, _ = self.due(400, source=self.aged("HEAD", 9999, "67c8ee3\n"))
        self.assertTrue(ok)

    def test_the_flag_reaches_the_gate(self):
        # Through main(), as the unit calls it: 0 on a moved source, 1 on one that has not moved.
        self.touch("board", 0)
        argv = ["--dir", self.dir, "due", "board", "--demand-ttl", "180",
                "--output", self.aged("latest.json", 100), "--min-interval", "280", "--source"]
        self.assertEqual(hd.main(argv + [self.aged("HEAD", 30, "67c8ee3\n")]), 0)
        self.assertEqual(hd.main(argv + [self.aged("HEAD", 500, "67c8ee3\n")]), 1)


class TestExitCodes(Base):
    """ExecCondition treats 0 as go, 1-254 as a clean SKIP and 255 alone as a failure
    (systemd.service(5)). A skip must never look like a failure — a gated-off collector in
    `systemctl --failed` would page the health publisher on msa2 every single tick — and an
    error must never look like a skip: as one it rests its collector for good, nothing failed
    and nothing paged ([[hub-demand-error-reads-as-skip]]). Every error is 255."""

    def said(self, *argv):
        """main() with stderr caught: (its exit — returned, or raised by the parser — and
        what it said)."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                code = hd.main(["--dir", self.dir, *argv])
            except SystemExit as exc:
                code = exc.code
        return code, err.getvalue()

    def test_due_returns_zero_when_wanted(self):
        self.touch("host", 2)
        self.assertEqual(hd.main(["--dir", self.dir, "due", "host"]), 0)

    def test_due_returns_one_when_not_wanted(self):
        # No log at all is an answer too: nobody has asked (`is_due`).
        self.assertEqual(hd.main(["--dir", self.dir, "due", "host"]), 1)

    def test_a_bad_feed_name_cannot_be_answered(self):
        code, err = self.said("due", "../etc/passwd")
        self.assertEqual(code, hd.CANNOT_ANSWER)
        self.assertIn("ERROR: bad feed name", err)

    def test_an_argument_it_refuses_cannot_be_answered(self):
        # argparse's own refusal exits 2, a skip to systemd.
        for argv in (["due", "host", "--demand-ttl", "abc"], ["due", "host", "--no-such"],
                     ["due"], ["nonsense"], []):
            with self.subTest(argv=argv):
                code, err = self.said(*argv)
                self.assertEqual(code, hd.CANNOT_ANSWER)
                self.assertIn("ERROR: ", err)

    def test_a_demand_log_it_cannot_read_cannot_be_answered(self):
        # Unread is not absent: only a log that is not there reads as nobody asking.
        not_a_dir = os.path.join(self.dir, "file")
        with open(not_a_dir, "w"):
            pass
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = hd.main(["--dir", not_a_dir, "due", "host"])
        self.assertEqual(code, hd.CANNOT_ANSWER)
        self.assertIn("Not a directory", err.getvalue())
        self.touch("host", 2)
        refused = PermissionError(13, "Permission denied", hd.demand_path(self.dir, "host"))
        with mock.patch.object(hd.os, "lstat", side_effect=refused):
            code, err = self.said("due", "host")
        self.assertEqual(code, hd.CANNOT_ANSWER)
        self.assertIn("Permission denied", err)

    def test_a_crash_cannot_be_answered(self):
        with mock.patch.object(hd, "is_due", side_effect=RuntimeError("boom")):
            code, err = self.said("due", "host")
        self.assertEqual(code, hd.CANNOT_ANSWER)
        self.assertIn("ERROR: the gate failed", err)
        self.assertIn("RuntimeError: boom", err)

    def test_the_script_exits_as_main_answers(self):
        # What systemd runs is the file, not main(): through its own entry point.
        def run(*argv):
            return subprocess.run([sys.executable, hd.__file__, "--dir", self.dir, *argv],
                                  capture_output=True, text=True, timeout=20).returncode
        self.assertEqual(run("due", "host"), 1)
        self.touch("host", 2)
        self.assertEqual(run("due", "host"), 0)
        self.assertEqual(run("due", "../etc/passwd"), hd.CANNOT_ANSWER)
        self.assertEqual(run("due", "host", "--demand-ttl", "abc"), hd.CANNOT_ANSWER)


class TestLevels(Base):
    """Each answer's level ([[hub-demand-gate-lines]]): INFO for one that follows from demand
    and the payload's age alone, which the collectors' units drop, and NOTICE for one another
    input decided or that finds something missing, which stays."""

    def aged(self, name, age_s, text="{}"):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        when = time.time() - age_s
        os.utime(path, (when, when))
        return path

    def assertLevels(self, level, cases):
        for name, (feed, ttl, kw) in cases.items():
            with self.subTest(name):
                self.assertEqual(hd.is_due(self.dir, feed, ttl, **kw)[2], level)

    def test_the_routine_answers_are_info(self):
        missing = os.path.join(self.dir, "none.json")
        self.touch("host", 2)
        self.touch("omada", 600)
        self.touch("agenda", 1)
        self.touch("board", 0)
        self.assertLevels(hd.INFO, {
            "wanted": ("host", 45, {}),
            "not wanted": ("omada", 120, {}),
            "young enough": ("agenda", 180, dict(output=self.aged("agenda.json", 10),
                                                 min_interval=280)),
            "wanted, no payload yet": ("agenda", 180, dict(output=missing, min_interval=280)),
            "the floor": ("host", 45, dict(output=self.aged("host.json", 300), stale_floor=120)),
            "the floor, no payload yet": ("host", 45, dict(output=missing, stale_floor=120)),
            "young enough, its source not moved": (
                "board", 180, dict(output=self.aged("board.json", 100), min_interval=280,
                                   source=self.aged("HEAD", 500))),
        })

    def test_the_answers_that_say_something_are_notice(self):
        self.touch("board", 0)
        self.assertLevels(hd.NOTICE, {
            "no demand log": ("omada", 120, {}),
            "its source moved": (
                "board", 180, dict(output=self.aged("board.json", 100), min_interval=280,
                                   source=self.aged("HEAD", 30))),
            "its source cannot be read": (
                "board", 180, dict(output=self.aged("board.json", 100), min_interval=280,
                                   source=os.path.join(self.dir, "gone", "HEAD"))),
        })


class TestJournalLines(Base):
    """What `due` prints. In the journal each line carries its level as sd-daemon(3)'s prefix,
    which journald files it at — fired on msa2's systemd 260.5 on 2026-12-02: under the
    collectors' LogLevelMax=notice a `<6>` line never reached the journal and a `<5>` one did
    — and anywhere else it prints as it reads, so `due` run by hand answers in plain words."""

    def due(self, *argv, journal="stdout"):
        """main() with stdout and stderr each a file of its own, $JOURNAL_STREAM naming the
        one `journal` says, or none. (exit, what stdout got, what stderr got)."""
        out, err = tempfile.TemporaryFile("w+"), tempfile.TemporaryFile("w+")
        self.addCleanup(out.close)
        self.addCleanup(err.close)
        env = {k: v for k, v in os.environ.items() if k != "JOURNAL_STREAM"}
        named = {"stdout": out, "stderr": err}.get(journal)
        if named is not None:
            st = os.fstat(named.fileno())
            env["JOURNAL_STREAM"] = f"{st.st_dev}:{st.st_ino}"
        with mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = hd.main(["--dir", self.dir, "due", *argv])
        out.seek(0)
        err.seek(0)
        return code, out.read(), err.read()

    def test_a_routine_answer_in_the_journal_is_info(self):
        self.touch("host", 2)
        code, out, _ = self.due("host", "--demand-ttl", "45")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("<6>running: host wanted "), out)
        self.touch("omada", 600)
        code, out, _ = self.due("omada", "--demand-ttl", "120")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("<6>skipping: omada last wanted "), out)

    def test_an_answer_that_says_something_in_the_journal_is_notice(self):
        code, out, _ = self.due("omada", "--demand-ttl", "120")
        self.assertEqual(code, 1)
        self.assertEqual(out, "<5>skipping: nobody has ever asked for omada\n")

    def test_off_the_journal_every_answer_prints_as_it_reads(self):
        self.touch("host", 2)
        _, out, _ = self.due("host", "--demand-ttl", "45", journal=None)
        self.assertTrue(out.startswith("running: host wanted "), out)
        _, out, _ = self.due("omada", "--demand-ttl", "120", journal=None)
        self.assertEqual(out, "skipping: nobody has ever asked for omada\n")

    def test_a_stream_the_journal_does_not_name_prints_as_it_reads(self):
        # $JOURNAL_STREAM names the stream systemd connected; another one is not the journal.
        _, out, _ = self.due("omada", "--demand-ttl", "120", journal="stderr")
        self.assertEqual(out, "skipping: nobody has ever asked for omada\n")

    def test_an_error_in_the_journal_is_err(self):
        code, out, err = self.due("../etc/passwd", journal="stderr")
        self.assertEqual(code, hd.CANNOT_ANSWER)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("<3>ERROR: bad feed name"), err)


class TestPoke(Base):
    def test_poke_makes_a_feed_wanted(self):
        self.assertEqual(hd.main(["--dir", self.dir, "poke", "omada"]), 0)
        ok, _, _ = hd.is_due(self.dir, "omada", 90)
        self.assertTrue(ok)

    def test_poke_creates_the_directory(self):
        deep = os.path.join(self.dir, "fresh")
        self.assertEqual(hd.main(["--dir", deep, "poke", "omada"]), 0)
        self.assertTrue(os.path.exists(hd.demand_path(deep, "omada")))

    def test_poke_refreshes_an_existing_file(self):
        self.touch("omada", 9999)
        hd.main(["--dir", self.dir, "poke", "omada"])
        ok, _, _ = hd.is_due(self.dir, "omada", 90)
        self.assertTrue(ok)


class TestTruncation(Base):
    def test_a_large_log_is_truncated_in_place_not_deleted(self):
        """⭐ nginx holds this file open. Truncation is safe (it appends at the new
        end); DELETING it would leave nginx writing to an unlinked inode, the mtime
        would freeze, and every collector would conclude nobody is looking — forever."""
        path = self.touch("host", 0)
        with open(path, "w") as fh:
            fh.write("x" * (hd.MAX_LOG_BYTES + 10))
        before = os.stat(path).st_ino
        hd.truncate_if_large(path)
        self.assertEqual(os.stat(path).st_size, 0)
        self.assertEqual(os.stat(path).st_ino, before)   # same inode: nginx is fine
        self.assertTrue(os.path.exists(path))

    def test_a_small_log_is_left_alone(self):
        path = self.touch("host", 0)
        with open(path, "w") as fh:
            fh.write("hello")
        hd.truncate_if_large(path)
        self.assertEqual(os.stat(path).st_size, 5)

    def test_truncation_does_not_reset_the_demand_clock(self):
        # Truncating must not look like a fresh request, or a busy log would keep a
        # collector awake with nobody watching.
        path = self.touch("host", 600)
        with open(path, "r+") as fh:
            fh.write("x" * (hd.MAX_LOG_BYTES + 10))
        old = time.time() - 600
        os.utime(path, (old, old))
        hd.truncate_if_large(path)
        ok, _, _ = hd.is_due(self.dir, "host", 90)
        self.assertFalse(ok)


class TestLinks(Base):
    """The logs' folder is the hub container's nginx's to write in, and seven collectors run
    this gate as root: whatever stands in a log's place, the gate touches that log itself or
    nothing ([[hub-demand-root-follows-links]])."""

    def setUp(self):
        super().setUp()
        self.elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(self.elsewhere.cleanup)

    def big_file(self, age_s=600.0):
        """A file outside the folder, past the log's limit, its clock where we put it."""
        path = os.path.join(self.elsewhere.name, "precious")
        with open(path, "w") as fh:
            fh.write("x" * (hd.MAX_LOG_BYTES + 10))
        when = time.time() - age_s
        os.utime(path, (when, when))
        return path

    def plant(self, feed, target):
        link = hd.demand_path(self.dir, feed)
        os.symlink(target, link)
        return link

    def unchanged(self, path, before):
        after = os.stat(path)
        self.assertEqual((after.st_size, after.st_mtime_ns), (before.st_size, before.st_mtime_ns),
                         f"{path} was touched through the link")

    def test_the_truncate_never_empties_what_a_link_leads_to(self):
        target = self.big_file()
        before = os.stat(target)
        hd.truncate_if_large(self.plant("host", target))
        self.unchanged(target, before)

    def test_a_due_over_a_link_skips_says_so_at_warning_and_touches_nothing(self):
        target = self.big_file(age_s=0)   # fresh: followed, it would read as demand
        before = os.stat(target)
        self.plant("host", target)
        ok, why, level = hd.is_due(self.dir, "host", 90)
        self.assertFalse(ok, why)
        self.assertEqual(level, hd.WARNING, why)
        self.assertIn("is a link", why)
        self.assertEqual(hd.main(["--dir", self.dir, "due", "host"]), 1)
        self.unchanged(target, before)

    def test_poke_makes_nothing_through_a_dangling_link(self):
        target = os.path.join(self.elsewhere.name, "made-by-root")
        self.plant("omada", target)
        self.assertEqual(hd.main(["--dir", self.dir, "poke", "omada"]), 1)
        self.assertFalse(os.path.lexists(target), "poke created the link's target")

    def test_poke_stamps_nothing_through_a_link(self):
        target = self.big_file()
        before = os.stat(target)
        self.plant("omada", target)
        self.assertEqual(hd.main(["--dir", self.dir, "poke", "omada"]), 1)
        self.unchanged(target, before)

    def test_a_pipe_in_a_logs_place_hangs_no_poke(self):
        # A poke that hung would hang its unit; so it runs in a child, under a deadline.
        os.mkfifo(hd.demand_path(self.dir, "omada"))
        done = subprocess.run(
            [sys.executable, hd.__file__, "--dir", self.dir, "poke", "omada"],
            capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 1, done.stderr)

    def test_status_names_a_link_and_follows_none(self):
        self.plant("host", self.big_file(age_s=0))
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(hd.main(["--dir", self.dir, "status"]), 0)
        self.assertIn("is a link: not followed", said.getvalue())

    def test_status_names_a_log_it_cannot_read_and_goes_on(self):
        self.touch("host", 5)
        self.touch("omada", 5)
        real, host = os.lstat, hd.demand_path(self.dir, "host")

        def lstat(path, *a, **kw):
            if path == host:
                raise PermissionError(13, "Permission denied", path)
            return real(path, *a, **kw)

        said = io.StringIO()
        with mock.patch.object(hd.os, "lstat", side_effect=lstat), \
                contextlib.redirect_stdout(said):
            self.assertEqual(hd.main(["--dir", self.dir, "status"]), 0)
        self.assertIn("host       could not be read: Permission denied", said.getvalue())
        self.assertIn("omada      last wanted ", said.getvalue())


if __name__ == "__main__":
    unittest.main()
