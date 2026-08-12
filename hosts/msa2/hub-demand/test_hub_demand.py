"""Unit tests for hub-demand — no nginx, no systemd, no network.

This gate decides whether the estate's collectors run at all, so the behaviours pinned
here are the ways it could go wrong QUIETLY:

  * gating something nobody asked to gate (a machine consumer starved of its data)
  * a demand file that stops updating because it was deleted rather than truncated
  * "skip" leaking out as a FAILURE, which would page the health publisher every tick
  * a feed name reaching the filesystem as a path
"""

import os
import sys
import tempfile
import time
import unittest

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
        ok, why = hd.is_due(self.dir, "omada", 90)
        self.assertFalse(ok)
        self.assertIn("ever asked", why)

    def test_recently_asked_for_means_run(self):
        self.touch("omada", 5)
        ok, _ = hd.is_due(self.dir, "omada", 90)
        self.assertTrue(ok)

    def test_stale_demand_means_do_not_run(self):
        self.touch("omada", 600)
        ok, why = hd.is_due(self.dir, "omada", 90)
        self.assertFalse(ok)
        self.assertIn("ttl", why)

    def test_one_dropped_poll_does_not_stall_the_collector(self):
        # The wall polls /api/omada every 30 s; a single lost request must not read as
        # "nobody is looking" (its wifi is known to wobble).
        self.touch("omada", 35)
        ok, _ = hd.is_due(self.dir, "omada", hd.DEFAULT_TTL)
        self.assertTrue(ok)

    def test_wanted_but_already_fresh_is_skipped(self):
        self.touch("agenda", 1)
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        ok, why = hd.is_due(self.dir, "agenda", 90, out, min_interval=300)
        self.assertFalse(ok)
        self.assertIn("old", why)

    def test_wanted_and_stale_data_runs(self):
        self.touch("agenda", 1)
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        old = time.time() - 600
        os.utime(out, (old, old))
        ok, _ = hd.is_due(self.dir, "agenda", 90, out, min_interval=300)
        self.assertTrue(ok)

    def test_missing_payload_always_runs(self):
        # First run after a deploy: wanted, and there is nothing on disk yet.
        self.touch("agenda", 1)
        ok, _ = hd.is_due(self.dir, "agenda", 90,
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
        ok, why = hd.is_due(self.dir, "host", 45, out, stale_floor=120)
        self.assertTrue(ok)
        self.assertIn("floor", why)

    def test_floor_missing_payload_runs_without_demand(self):
        ok, why = hd.is_due(self.dir, "host", 45,
                            os.path.join(self.dir, "nope.json"), stale_floor=120)
        self.assertTrue(ok)
        self.assertIn("missing", why)

    def test_fresh_payload_without_demand_still_skips(self):
        # The floor buys a bounded idle cadence, not an always-on collector: under
        # the floor age with nobody watching, the demand gate still says skip.
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        ok, why = hd.is_due(self.dir, "host", 45, out, stale_floor=120)
        self.assertFalse(ok)
        self.assertIn("ever asked", why)

    def test_floor_zero_changes_nothing(self):
        # Feeds without the flag keep pure demand gating (kestra-stats etc.).
        out = os.path.join(self.dir, "latest.json")
        with open(out, "w") as fh:
            fh.write("{}")
        old = time.time() - 3600
        os.utime(out, (old, old))
        ok, _ = hd.is_due(self.dir, "host", 45, out, stale_floor=0.0)
        self.assertFalse(ok)

    def test_a_clock_that_jumps_forward_does_not_lock_the_gate_open(self):
        # utime in the future -> age clamps to 0, i.e. "just asked". Wrong direction is
        # the safe one: a collector that runs is never a lie, only a cost.
        path = self.touch("omada", 0)
        future = time.time() + 3600
        os.utime(path, (future, future))
        ok, _ = hd.is_due(self.dir, "omada", 90)
        self.assertTrue(ok)


class TestExitCodes(Base):
    """ExecCondition treats 1-254 as a clean SKIP and 0 as go. A skip must never look
    like a failure — a gated-off collector in `systemctl --failed` would page the
    health publisher on msa2 every single tick."""

    def test_due_returns_zero_when_wanted(self):
        self.touch("host", 2)
        self.assertEqual(hd.main(["--dir", self.dir, "due", "host"]), 0)

    def test_due_returns_one_when_not_wanted(self):
        self.assertEqual(hd.main(["--dir", self.dir, "due", "host"]), 1)

    def test_a_bad_feed_name_is_an_error_not_a_skip(self):
        # 2 is neither "run" nor "skip": a typo'd feed must be loud, because as a skip
        # it would silently gate a collector off forever.
        self.assertEqual(hd.main(["--dir", self.dir, "due", "../etc/passwd"]), 2)


class TestPoke(Base):
    def test_poke_makes_a_feed_wanted(self):
        self.assertEqual(hd.main(["--dir", self.dir, "poke", "omada"]), 0)
        ok, _ = hd.is_due(self.dir, "omada", 90)
        self.assertTrue(ok)

    def test_poke_creates_the_directory(self):
        deep = os.path.join(self.dir, "fresh")
        self.assertEqual(hd.main(["--dir", deep, "poke", "omada"]), 0)
        self.assertTrue(os.path.exists(hd.demand_path(deep, "omada")))

    def test_poke_refreshes_an_existing_file(self):
        self.touch("omada", 9999)
        hd.main(["--dir", self.dir, "poke", "omada"])
        ok, _ = hd.is_due(self.dir, "omada", 90)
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
        ok, _ = hd.is_due(self.dir, "host", 90)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
