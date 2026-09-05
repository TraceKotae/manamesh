"""Unit tests for safe-stop's body — no systemd, no real flush.

Run:  python3 -m unittest discover -s modules/safe-stop -v

Every pinned behaviour is a way this could be silently wrong at the one moment it matters
— while a box is going down and nobody will read anything after it:

  * a stop nobody could READ reported as a stop that went CLEAN
  * a receipt from an EARLIER run read as this one's verdict (stop_pods.py writes no file
    at all on its refusal path, so a stale one is exactly what a refused stop leaves)
  * survivors counted but not NAMED, on the one line a poweroff leaves behind
  * `unread` folded into `survivors`, which is a failed CHECK reported as a failed SUBJECT
  * the flush skipped because something above it raised
  * a subprocess with no bound, where the only backstop left is a SIGKILL that costs the
    receipt
  * a service unit name spelled in the source, which is how two press runs were lost

The verb is NOT tested here, because it is not this file's: it lives in the unit's
`ExecStopPost` and is proven in tests/safe-stop.nix, on a machine that may be destroyed.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_stop as ss  # noqa: E402


def receipt(**over):
    d = {
        "schema": "stop-pods/v1", "started": "2026-09-05T21:09:08Z",
        "updated": "2026-09-05T21:09:48Z", "total": 23, "stopped": 23,
        "absent": [], "already_down": [], "done": True, "verdict": "green",
        "units": {}, "survivors": [], "failed": [], "forced": [], "unread": [],
        "keep_up_down": [], "wall_s": 39.9,
    }
    d.update(over)
    return d


def write(d):
    fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(d, fh)
    fh.close()
    return fh.name


class FakeRun:
    """subprocess.run, recording argv and honouring a per-command verdict."""

    def __init__(self, verdicts=None):
        self.verdicts = verdicts or {}
        self.calls = []

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        key = " ".join(argv[:3])
        v = self.verdicts.get(key, 0)
        if v == "timeout":
            raise subprocess.TimeoutExpired(argv, kw.get("timeout", 0))
        return subprocess.CompletedProcess(argv, v, "", "")


class TestTheReceiptIsReadHonestly(unittest.TestCase):

    def test_an_unreadable_receipt_is_not_clean(self):
        d, why = ss.read_receipt("/nonexistent/receipt.json", "2026-09-05T00:00:00Z")
        self.assertIsNone(d)
        self.assertIn("could not read", why)

    def test_a_receipt_from_an_earlier_run_is_refused(self):
        """stop_pods.py's refusal path writes NO file, so what is on disk then is the
        PREVIOUS run's — and reading it would report that run's green as this one's."""
        path = write(receipt(started="2026-09-05T20:00:00Z"))
        d, why = ss.read_receipt(path, "2026-09-05T21:09:00Z")
        self.assertIsNone(d)
        self.assertIn("EARLIER run", why)

    def test_a_receipt_from_this_run_is_accepted(self):
        path = write(receipt(started="2026-09-05T21:09:08Z"))
        d, why = ss.read_receipt(path, "2026-09-05T21:09:08Z")
        self.assertIsNotNone(d)
        self.assertIsNone(why)

    def test_an_unknown_schema_is_refused_not_guessed_at(self):
        path = write(receipt(schema="stop-pods/v2"))
        d, why = ss.read_receipt(path, "2026-09-05T00:00:00Z")
        self.assertIsNone(d)
        self.assertIn("schema", why)

    def test_a_run_still_in_flight_is_refused(self):
        path = write(receipt(done=False))
        d, why = ss.read_receipt(path, "2026-09-05T00:00:00Z")
        self.assertIsNone(d)
        self.assertIn("in flight", why)

    def test_no_configured_path_is_a_reason_not_a_crash(self):
        d, why = ss.read_receipt("", "2026-09-05T00:00:00Z")
        self.assertIsNone(d)
        self.assertIn("no receipt path", why)


class TestTheOneLineNamesThings(unittest.TestCase):

    def test_a_green_receipt_is_clean(self):
        clean, lines = ss.describe(receipt())
        self.assertTrue(clean)
        self.assertIn("verdict=green", lines[0])
        self.assertIn("39.9", lines[0])

    def test_survivors_are_named_not_only_counted(self):
        clean, lines = ss.describe(
            receipt(verdict="red", survivors=["manamesh-pod-gitlab.service"]))
        self.assertFalse(clean)
        self.assertTrue(any("manamesh-pod-gitlab.service" in l for l in lines),
                        "a survivor was counted but not named")

    def test_unread_gets_its_own_sentence_not_survivors(self):
        """A failed CHECK is not a failed SUBJECT — the buildpi `all_ok` shape."""
        _, lines = ss.describe(receipt(verdict="red", unread=["container@kestra.service"]))
        joined = "\n".join(lines)
        self.assertIn("container@kestra.service", joined)
        self.assertIn("UNKNOWN", joined)
        self.assertNotIn("would NOT stop", joined)

    def test_force_kills_are_named_with_the_grace_they_blew(self):
        _, lines = ss.describe(receipt(
            verdict="red", forced=[{"container": "nextcloud-cron", "id": "b50c4c4b",
                                    "grace": "10s", "signal": "15"}]))
        joined = "\n".join(lines)
        self.assertIn("nextcloud-cron", joined)
        self.assertIn("10s", joined)


class TestPrepare(unittest.TestCase):

    def _prepare(self, fake, path, keep_up=("container@hub.service",)):
        with mock.patch.object(ss.subprocess, "run", fake), mock.patch.object(ss, "log"):
            return ss.prepare("manamesh-stop-pods.service", list(keep_up), path, 300, 120)

    def test_a_clean_stop_with_the_pair_dropped_is_clean(self):
        path = write(receipt(started="2000-01-01T00:00:00Z"))
        with mock.patch.object(ss, "now_iso", return_value="2000-01-01T00:00:00Z"):
            self.assertTrue(self._prepare(FakeRun(), path))

    def test_an_unusable_receipt_is_not_clean_even_when_the_stop_exited_zero(self):
        with mock.patch.object(ss, "now_iso", return_value="2000-01-01T00:00:00Z"):
            self.assertFalse(self._prepare(FakeRun(), "/nonexistent/x.json"))

    def test_a_stop_that_timed_out_is_not_clean(self):
        path = write(receipt(started="2000-01-01T00:00:00Z"))
        fake = FakeRun({"systemctl start --wait": "timeout"})
        with mock.patch.object(ss, "now_iso", return_value="2000-01-01T00:00:00Z"):
            self.assertFalse(self._prepare(fake, path))

    def test_a_pair_that_would_not_stop_is_not_clean(self):
        path = write(receipt(started="2000-01-01T00:00:00Z"))
        fake = FakeRun({"systemctl stop container@hub.service": 1})
        with mock.patch.object(ss, "now_iso", return_value="2000-01-01T00:00:00Z"):
            self.assertFalse(self._prepare(fake, path))

    def test_a_host_with_no_pair_still_reaches_a_verdict(self):
        """nas and kopia: an empty stop list and no keep-up pair. That green run is what
        lets manamesh-safe-stop be ONE shape on three boxes."""
        path = write(receipt(started="2000-01-01T00:00:00Z", total=0, stopped=0))
        with mock.patch.object(ss, "now_iso", return_value="2000-01-01T00:00:00Z"):
            self.assertTrue(self._prepare(FakeRun(), path, keep_up=()))

    def test_an_unconfigured_stop_unit_refuses_and_claims_nothing(self):
        with mock.patch.object(ss, "log") as lg:
            self.assertFalse(ss.prepare("", [], "/x.json", 300, 120))
        said = " ".join(str(c) for c in lg.call_args_list)
        self.assertIn("NOTHING has been stopped", said)


class TestTheFlushAlwaysHappens(unittest.TestCase):

    def test_a_raise_above_the_flush_does_not_skip_it(self):
        """The flush is the whole point of the exercise; a bug anywhere above it must
        not cost the box its only unhurried sync."""
        with mock.patch.object(ss, "prepare", side_effect=RuntimeError("boom")), \
             mock.patch.object(ss, "flush", return_value=True) as fl, \
             mock.patch.object(ss, "log"):
            rc = ss.main()
        fl.assert_called_once()
        self.assertNotEqual(rc, 0)

    def test_a_sync_killed_at_its_budget_is_reported_not_green(self):
        fake = FakeRun({"sync": "timeout"})
        with mock.patch.object(ss.subprocess, "run", fake), \
             mock.patch.object(ss, "log") as lg:
            self.assertFalse(ss.flush(60))
        self.assertIn("did NOT finish", " ".join(str(c) for c in lg.call_args_list))

    def test_a_clean_sync_is_timed(self):
        with mock.patch.object(ss.subprocess, "run", FakeRun()), \
             mock.patch.object(ss, "log") as lg:
            self.assertTrue(ss.flush(60))
        self.assertIn("sync:", " ".join(str(c) for c in lg.call_args_list))


class TestEveryCallIsBounded(unittest.TestCase):

    def test_no_subprocess_on_the_shutdown_path_is_unbounded(self):
        path = write(receipt(started="2000-01-01T00:00:00Z"))
        fake = FakeRun()
        with mock.patch.object(ss.subprocess, "run", fake), \
             mock.patch.object(ss, "now_iso", return_value="2000-01-01T00:00:00Z"), \
             mock.patch.object(ss, "log"):
            ss.prepare("manamesh-stop-pods.service", ["container@hub.service"],
                       path, 300, 120)
            ss.flush(60)
        self.assertTrue(fake.calls)
        for argv, kw in fake.calls:
            self.assertIn("timeout", kw, "unbounded subprocess: %s" % argv)

    def test_a_missing_binary_is_a_reason_not_a_traceback(self):
        with mock.patch.object(ss.subprocess, "run", side_effect=OSError("no sync")), \
             mock.patch.object(ss, "log"):
            self.assertFalse(ss.flush(60))


class TestNoSpelledUnitNames(unittest.TestCase):
    def test_source_quotes_no_service_unit_name(self):
        """hub and ntfy have each changed dialect; three stale literals cost two press
        runs with the estate stopped. Their names reach this file only via the unit's
        environment, baked at eval."""
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "safe_stop.py")) as fh:
            src = fh.read()
        code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
        for lit in ('"manamesh-pod-', "'manamesh-pod-", '"container@', "'container@"):
            self.assertNotIn(lit, code,
                             "a service unit name is spelled in safe_stop.py: %s" % lit)


if __name__ == "__main__":
    unittest.main()
