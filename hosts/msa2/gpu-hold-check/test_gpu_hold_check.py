"""Unit tests for gpu-hold-check — no card, no network; every branch fired against a fixture.

Run:  python3 -m unittest discover -s hosts/msa2/gpu-hold-check -v
Also gated by `nix flake check` (flake.nix, checks.gpu-hold-check-tests).

Pinned behaviours — each one is a way the alarm could lie:
  * a RELEASE is not a hold: the first sighting of `loaded` + no holders passes and is
    remembered; only a sighting that has persisted NOBODY_S is a verdict (the 2026-09-09
    17:11Z red — a 45-minute residence's normal release read as a 45-minute stuck hold)
  * a held or asleep card FORGETS the sighting, so a job between two unheld ticks resets
    the clock instead of paging on the next release
  * the memory failing is a verdict, never a pass — a checker that cannot remember would
    see a first sighting for ever
  * every collector failure (unread, stale, unstamped, no block, unread card) and a failed
    wake keep their own names, unchanged since 2026-09-06
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gpu_hold_check as ghc  # noqa: E402

NOW = 1_800_000_000  # an injected clock; the stamp is this checker's own wall clock


def iso(epoch):
    import datetime
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "state")
        os.mkdir(self.state)
        self.snap = os.path.join(self.tmp.name, "latest.json")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, gpu, collected_at=None, raw=None):
        with open(self.snap, "w") as fh:
            if raw is not None:
                fh.write(raw)
            else:
                json.dump({"collected_at": collected_at or iso(NOW - 3), "gpu": gpu}, fh)

    def stamp(self, epoch):
        with open(os.path.join(self.state, ghc.STAMP), "w") as fh:
            fh.write("%d\n" % epoch)

    def stamp_value(self):
        p = os.path.join(self.state, ghc.STAMP)
        if not os.path.exists(p):
            return None
        with open(p) as fh:
            return int(fh.read())

    def check(self, now=NOW):
        return ghc.verdict(self.snap, self.state, now=now)


LOADED_HELD = {"state": "loaded", "holders": [{"pid": 950, "comm": "python3.13"}], "awake_s": 2700}
LOADED_UNHELD = {"state": "loaded", "holders": [], "awake_s": 2700}
ASLEEP = {"state": "asleep", "holders": [], "awake_s": 0}


class Collector(Fixture):
    def test_missing_snapshot_is_unread(self):
        self.assertEqual(self.check(), "hoststats-unread-FileNotFoundError")

    def test_garbage_is_unread(self):
        self.write(None, raw="{not json")
        self.assertEqual(self.check(), "hoststats-unread-JSONDecodeError")

    def test_not_an_object(self):
        self.write(None, raw="[1, 2]")
        self.assertEqual(self.check(), "hoststats-not-an-object")

    def test_unstamped(self):
        with open(self.snap, "w") as fh:
            json.dump({"gpu": ASLEEP}, fh)
        self.assertEqual(self.check(), "hoststats-unstamped")

    def test_stale(self):
        self.write(ASLEEP, collected_at=iso(NOW - 901))
        self.assertEqual(self.check(), "hoststats-stale-901s")

    def test_stale_floor_is_not_stale(self):
        self.write(ASLEEP, collected_at=iso(NOW - 120))
        self.assertEqual(self.check(), "")

    def test_no_gpu_block(self):
        with open(self.snap, "w") as fh:
            json.dump({"collected_at": iso(NOW)}, fh)
        self.assertEqual(self.check(), "no-gpu-block")

    def test_card_unread(self):
        self.write({"state": "unread"})
        self.assertEqual(self.check(), "gpu-unread")

    def test_wake_error(self):
        self.write({"state": "error"})
        self.assertEqual(self.check(), "wake-error-see-dgpu-md-rules-3-4")


class Hold(Fixture):
    def test_asleep_is_healthy_and_forgets(self):
        self.stamp(NOW - 1000)
        self.write(ASLEEP)
        self.assertEqual(self.check(), "")
        self.assertIsNone(self.stamp_value())

    def test_held_is_healthy_and_forgets(self):
        self.stamp(NOW - 1000)
        self.write(LOADED_HELD)
        self.assertEqual(self.check(), "")
        self.assertIsNone(self.stamp_value())

    def test_release_window_is_not_a_hold(self):
        # 2026-09-09 17:11:47Z: the child had closed the card ten seconds earlier, the
        # snapshot still read `loaded`, awake 45 min, nobody holding. Not a verdict.
        self.write(LOADED_UNHELD)
        self.assertEqual(self.check(), "")
        self.assertEqual(self.stamp_value(), NOW)

    def test_unheld_inside_the_window_passes(self):
        self.stamp(NOW - ghc.NOBODY_S + 1)
        self.write(LOADED_UNHELD)
        self.assertEqual(self.check(), "")
        self.assertEqual(self.stamp_value(), NOW - ghc.NOBODY_S + 1, "the stamp is kept, not renewed")

    def test_unheld_past_the_window_is_a_verdict(self):
        self.stamp(NOW - ghc.NOBODY_S)
        self.write(LOADED_UNHELD)
        self.assertEqual(self.check(), "awake-45m-nobody-holding-5m")

    def test_two_ticks_five_minutes_apart(self):
        # The reporter's own cadence: the first tick remembers, the second reds.
        self.write(LOADED_UNHELD)
        self.assertEqual(self.check(now=NOW), "")
        self.assertEqual(self.check(now=NOW + 300), "awake-45m-nobody-holding-5m")

    def test_a_job_between_two_unheld_ticks_resets_the_clock(self):
        self.write(LOADED_UNHELD)
        self.assertEqual(self.check(now=NOW), "")
        self.write(LOADED_HELD)
        self.assertEqual(self.check(now=NOW + 300), "")
        self.write(LOADED_UNHELD)
        self.assertEqual(self.check(now=NOW + 600), "", "a fresh release, a fresh clock")
        self.assertEqual(self.stamp_value(), NOW + 600)

    def test_awake_missing_still_reds(self):
        self.stamp(NOW - 600)
        self.write({"state": "loaded", "holders": []})
        self.assertEqual(self.check(), "awake-0m-nobody-holding-10m")


class Memory(Fixture):
    def test_corrupt_stamp_is_a_verdict(self):
        with open(os.path.join(self.state, ghc.STAMP), "w") as fh:
            fh.write("yesterday\n")
        self.write(LOADED_UNHELD)
        self.assertEqual(self.check(), "hold-memory-corrupt")

    def test_unwritable_state_dir_is_a_verdict(self):
        self.write(LOADED_UNHELD)
        missing = os.path.join(self.tmp.name, "no-such-dir")
        self.assertEqual(ghc.verdict(self.snap, missing, now=NOW), "hold-memory-unwritable-FileNotFoundError")

    def test_stamp_is_written_atomically(self):
        self.write(LOADED_UNHELD)
        self.check()
        self.assertEqual(sorted(os.listdir(self.state)), [ghc.STAMP], "no temp file left behind")


class Cli(Fixture):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, ghc.__file__, *args], capture_output=True, text=True)

    def test_healthy_prints_an_empty_line_and_exits_zero(self):
        self.write(ASLEEP, collected_at=iso(int(__import__("time").time())))
        r = self.run_cli(self.snap, self.state)
        self.assertEqual((r.returncode, r.stdout), (0, "\n"))

    def test_verdict_prints_the_string_and_exits_zero(self):
        r = self.run_cli(os.path.join(self.tmp.name, "absent.json"), self.state)
        self.assertEqual((r.returncode, r.stdout), (0, "hoststats-unread-FileNotFoundError\n"))

    def test_bad_usage_is_a_crash(self):
        r = self.run_cli(self.snap)
        self.assertEqual(r.returncode, 2, "the reporter reads a non-zero exit as checker-crashed")


if __name__ == "__main__":
    unittest.main()
