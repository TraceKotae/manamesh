"""nextcloud-ring-check, every verdict fired against a fixture (the lane-check mold).

  cd hosts/msa2/nextcloud-ring-check && python3 -m unittest discover -v .

The records themselves are the ring's: its build-time test (hosts/msa2/nextcloud-ring-tests.nix) feeds
every record the ring writes back through ring(), so a field renamed on one side fails in the gate
instead of turning the row green for ever. These fixtures pin the bounds and the words.
"""
import contextlib
import io
import json
import os
import tempfile
import unittest

import nextcloud_ring_check as chk

NOW = 1_789_000_000


class _Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def _path(self, name):
        return os.path.join(self.dir, name + ".json")

    def _record(self, name="imagegen", result="ok", at_ago=60, since_ago=None, detail="1-walks", last_ok_ago=60):
        with open(self._path(name), "w") as fh:
            json.dump({"schema": "nextcloud-ring/v1", "at": NOW - at_ago, "result": result, "detail": detail,
                       "folders": 1, "last_ok": None if last_ok_ago is None else NOW - last_ok_ago,
                       "pending_since": None if since_ago is None else NOW - since_ago}, fh)

    def _verdict(self, *names):
        return chk.verdict([(n, self._path(n)) for n in (names or ("imagegen",))], now=NOW)


class TestOneRing(_Fixture):
    def test_a_ring_that_never_ran_is_not_red(self):
        self.assertEqual(self._verdict(), "")

    def test_a_walk_that_told_nextcloud_is_healthy(self):
        self._record()
        self.assertEqual(self._verdict(), "")

    def test_an_unreadable_record(self):
        with open(self._path("imagegen"), "w") as fh:
            fh.write("{not json")
        self.assertEqual(self._verdict(), "imagegen-unread-JSONDecodeError")

    def test_a_record_without_a_stamp(self):
        with open(self._path("imagegen"), "w") as fh:
            json.dump({"result": "ok"}, fh)
        self.assertEqual(self._verdict(), "imagegen-unstamped")

    def test_a_record_that_is_not_an_object(self):
        with open(self._path("imagegen"), "w") as fh:
            json.dump(["ok"], fh)
        self.assertEqual(self._verdict(), "imagegen-unstamped")

    def test_no_run_for_an_hour_is_a_ring_that_is_not_running(self):
        self._record(at_ago=chk.SILENT_S + 60)
        self.assertEqual(self._verdict(), "imagegen-silent-61m")

    def test_just_inside_the_hour_is_not_silent(self):
        self._record(at_ago=59 * 60)
        self.assertEqual(self._verdict(), "")

    def test_one_failed_scan_waits_for_the_backstop_before_it_pages(self):
        # Literal seconds, never the constant: the backstop retries 15 min (+ up to 30 s) after a run
        # ends, so a failure 16 min old may still be cleared — and this row pages on its first red.
        self._record(result="failed", since_ago=16 * 60, detail="Path not found: /daniel/files/Imagegen/work")
        self.assertEqual(self._verdict(), "")

    def test_a_failure_the_backstop_did_not_clear_reds_and_says_why(self):
        self._record(result="failed", since_ago=1500, detail="Path not found: /daniel/files/Imagegen/work", last_ok_ago=1600)
        self.assertEqual(self._verdict(), "imagegen-failed-25m-Path-not-found-daniel-files-Imagegen-work")

    def test_a_nextcloud_that_is_away_is_a_deferral_for_a_while(self):
        self._record(result="deferred", since_ago=3600, detail="nextcloud-not-ready", last_ok_ago=3700)
        self.assertEqual(self._verdict(), "")

    def test_a_deferral_has_a_bound(self):
        self._record(result="deferred", since_ago=chk.DEFERRED_S + 120, detail="nextcloud-app-not-running", last_ok_ago=None)
        self.assertEqual(self._verdict(), "imagegen-deferred-122m-nextcloud-app-not-running")

    def test_a_pending_result_without_its_stamp_is_not_trusted(self):
        self._record(result="failed", since_ago=None)
        self.assertEqual(self._verdict(), "imagegen-failed-unstamped")

    def test_a_result_this_check_does_not_know_is_a_refusal(self):
        self._record(result="partly ok?")
        self.assertEqual(self._verdict(), "imagegen-result-partly-ok")

    def test_an_empty_detail_still_says_something(self):
        self._record(result="failed", since_ago=1500, detail="")
        self.assertEqual(self._verdict(), "imagegen-failed-25m-none")


class TestEveryRingInOneRow(_Fixture):
    def test_all_healthy_is_empty(self):
        self._record("imagegen")
        self._record("media")
        self.assertEqual(self._verdict("imagegen", "media"), "")

    def test_only_the_storage_that_is_not_healthy_is_named(self):
        self._record("imagegen")
        self._record("media", result="failed", since_ago=1500, detail="Path not found: /daniel/files/Media/x")
        self.assertEqual(self._verdict("imagegen", "media"), "media-failed-25m-Path-not-found-daniel-files-Media-x")

    def test_every_storage_that_is_not_healthy_is_carried_and_the_string_is_safe_for_gatus(self):
        self._record("imagegen", at_ago=chk.SILENT_S + 120)
        self._record("edgewalk-ci", result="failed", since_ago=1500, detail="a & b? #c\nd")
        v = self._verdict("imagegen", "edgewalk-ci")
        self.assertEqual(v, "imagegen-silent-62m,edgewalk-ci-failed-25m-a-b-c-d")
        self.assertFalse(any(c in v for c in " &?#\n"), v)

    def test_a_storage_that_never_ran_beside_one_that_did(self):
        self._record("imagegen")
        self.assertEqual(self._verdict("imagegen", "recordings"), "")


class TestTheCommandLine(_Fixture):
    def _main(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = chk.main(argv)
        return code, out.getvalue()

    def test_one_or_more_name_equals_file(self):
        # No records: rings that never ran, so the line is empty whatever the clock says.
        self.assertEqual(self._main(["imagegen=" + self._path("imagegen")]), (0, "\n"))
        self.assertEqual(self._main(["imagegen=" + self._path("imagegen"), "media=" + self._path("media")]), (0, "\n"))

    def test_an_argument_it_does_not_understand_is_a_refusal(self):
        p = self._path("imagegen")
        for argv in ([], [p], ["imagegen="], ["=" + p], ["Image Gen=" + p], ["imagegen=" + p, "oops"]):
            with self.subTest(argv=argv):
                self.assertEqual(self._main(argv), (2, ""))


if __name__ == "__main__":
    unittest.main()
