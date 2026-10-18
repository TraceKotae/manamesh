"""imagegen-lane-check, every verdict fired against a fixture (the tts-lane-check mold).

  cd hosts/msa2/imagegen-lane-check && python3 -m unittest discover -v .

The state file's shape is the supervisor's own: SUPERVISOR_DIR (set by the flake check) points at
app/imagegen/supervisor, and TestTheContract reads the names this checker depends on out of that
code — a renamed state or end reason over there fails HERE, in the gate, instead of turning this
row green for ever.
"""
import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import imagegen_lane_check as chk

NOW = 1_789_000_000
MAX_S = 12 * 3600
WHO = "imagegen"


def _iso(seconds_ago):
    return (datetime.fromtimestamp(NOW, timezone.utc) - timedelta(seconds=seconds_ago)).isoformat()


class _Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.state = os.path.join(self.dir, "session.json")
        self.snap = os.path.join(self.dir, "latest.json")
        self._snapshot([])

    def _snapshot(self, queue, collected_ago=5):
        with open(self.snap, "w") as fh:
            json.dump({"schema": "hoststats/v6", "collected_at": _iso(collected_ago), "gpu": {"state": "asleep", "queue": queue}}, fh)

    def _state(self, state="asleep", session=None, updated_ago=10, since_ago=60, last_end=None, selftest=None):
        with open(self.state, "w") as fh:
            json.dump({"schema": "imagegen-session/v1", "updated": NOW - updated_ago, "state": state, "since": NOW - since_ago,
                       "session": session, "last_end": last_end, "selftest": selftest}, fh)

    def _session(self, held_ago=600, **over):
        s = {"id": "abcdef012345", "purpose": "work", "held_since": NOW - held_ago, "last_activity": NOW - 60, "tabs": 1,
             "busy": False, "prompts": 3, "deadlines": {"idle": NOW + 1740, "tab": None, "max": NOW - held_ago + MAX_S}}
        s.update(over)
        return s

    def _mine(self, at_ago=600):
        return [{"ticket": 9, "who": WHO, "at": NOW - at_ago}]

    def _verdict(self):
        return chk.verdict(self.state, self.snap, WHO, MAX_S, now=NOW)


class TestNothingToJudge(_Fixture):
    def test_no_state_file_at_all_is_not_this_alarms_business(self):
        self.assertEqual(self._verdict(), "")

    def test_asleep_with_the_card_free_is_healthy(self):
        self._state()
        self.assertEqual(self._verdict(), "")

    def test_a_working_session_is_healthy(self):
        self._state("up", self._session(), since_ago=590)
        self._snapshot(self._mine())
        self.assertEqual(self._verdict(), "")

    def test_a_session_waiting_for_hours_behind_a_transcribe_is_healthy(self):
        self._state("waiting", self._session(held_since=None, deadlines={"idle": None, "tab": None, "max": None}), since_ago=5 * 3600)
        self._snapshot([{"ticket": 8, "who": "whisper", "at": NOW - 6 * 3600}] + self._mine(5 * 3600))
        self.assertEqual(self._verdict(), "")


class TestTheStateFile(_Fixture):
    def test_unparseable(self):
        with open(self.state, "w") as fh:
            fh.write("{not json")
        self.assertEqual(self._verdict(), "state-unread-JSONDecodeError")

    def test_not_an_object(self):
        with open(self.state, "w") as fh:
            fh.write("[]")
        self.assertEqual(self._verdict(), "state-unread-NotAnObject")

    def test_without_a_usable_stamp(self):
        with open(self.state, "w") as fh:
            json.dump({"state": "asleep", "updated": "yesterday"}, fh)
        self.assertEqual(self._verdict(), "state-unstamped")

    def test_a_supervisor_that_stopped_writing_is_dead_or_wedged(self):
        self._state(updated_ago=chk.STALE_S + 30)
        self.assertEqual(self._verdict(), "state-stale-630s")

    def test_just_inside_the_heartbeat_bound_is_healthy(self):
        self._state(updated_ago=chk.STALE_S - 30)
        self.assertEqual(self._verdict(), "")


class TestTheSessionsOwnLimits(_Fixture):
    def test_a_session_inside_its_backstop_plus_slack_is_healthy(self):
        self._state("draining", self._session(held_ago=MAX_S + 3600, busy=True), since_ago=3600)
        self._snapshot(self._mine(MAX_S + 3700))
        self.assertEqual(self._verdict(), "")

    def test_a_session_that_outlived_its_backstop_reds_by_name(self):
        self._state("draining", self._session(held_ago=MAX_S + chk.BACKSTOP_SLACK_S + 3700, busy=True), since_ago=3600)
        self._snapshot(self._mine(MAX_S + 12000))
        self.assertEqual(self._verdict(), "session-abcdef01-held-3h-past-its-backstop")

    def test_a_published_clock_that_passed_with_the_session_still_up(self):
        self._state("up", self._session(deadlines={"idle": NOW - chk.OVERDUE_S - 120, "tab": None, "max": NOW + 9999}))
        self._snapshot(self._mine())
        self.assertEqual(self._verdict(), "overdue-idle-7m-abcdef01")

    def test_a_clock_that_only_just_passed_is_the_ticks_business_not_ours(self):
        self._state("up", self._session(deadlines={"idle": NOW - 20, "tab": NOW - 5, "max": NOW + 9999}))
        self._snapshot(self._mine())
        self.assertEqual(self._verdict(), "")

    def test_the_backstop_passing_is_not_overdue_a_running_render_finishes_first(self):
        self._state("up", self._session(held_ago=MAX_S + 900, busy=True, deadlines={"idle": None, "tab": None, "max": NOW - 900}))
        self._snapshot(self._mine(MAX_S + 1000))
        self.assertEqual(self._verdict(), "")


class TestTransitions(_Fixture):
    def test_a_start_that_takes_minutes(self):
        self._state("starting", self._session(held_ago=1000), since_ago=chk.TRANSITION_S + 60)
        self._snapshot(self._mine(1100))
        self.assertEqual(self._verdict(), "starting-16m-abcdef01")

    def test_a_stop_that_takes_minutes(self):
        self._state("stopping", self._session(), since_ago=chk.TRANSITION_S + 60)
        self._snapshot(self._mine())
        self.assertEqual(self._verdict(), "stopping-16m-abcdef01")

    def test_a_selftest_that_never_ends(self):
        self._state("selftest", self._session(purpose="selftest"), since_ago=chk.SELFTEST_S + 60)
        self._snapshot(self._mine())
        self.assertEqual(self._verdict(), "selftest-41m-abcdef01")

    def test_a_selftest_inside_its_budget_is_healthy(self):
        self._state("selftest", self._session(purpose="selftest"), since_ago=600)
        self._snapshot(self._mine())
        self.assertEqual(self._verdict(), "")


class TestTheQueueAgrees(_Fixture):
    def test_a_ticket_with_no_session_behind_it(self):
        self._state("asleep", since_ago=chk.AGREE_GRACE_S + 60)
        self._snapshot(self._mine(at_ago=3000))
        self.assertEqual(self._verdict(), "card-held-but-state-asleep")

    def test_a_session_that_ended_a_moment_ago_is_not_a_disagreement(self):
        self._state("asleep", since_ago=30)
        self._snapshot(self._mine(at_ago=3000))
        self.assertEqual(self._verdict(), "")

    def test_a_snapshot_taken_before_the_session_ended_is_not_evidence_about_after_it(self):
        # hoststats hiccupped: its snapshot is 10 minutes old (still inside its own bound) and shows the ticket
        # of a session that ended 8 minutes ago. Judged by now it would read as a leaked turn.
        self._state("asleep", since_ago=480)
        self._snapshot(self._mine(at_ago=3000), collected_ago=600)
        self.assertEqual(self._verdict(), "")

    def test_a_snapshot_taken_before_the_session_began_cannot_miss_its_ticket(self):
        self._state("up", self._session(held_ago=480), since_ago=470)
        self._snapshot([], collected_ago=600)
        self.assertEqual(self._verdict(), "")

    def test_a_session_on_the_card_outside_the_queue(self):
        self._state("up", self._session(held_ago=chk.AGREE_GRACE_S + 60))
        self._snapshot([{"ticket": 3, "who": "whisper", "at": NOW - 50}])
        self.assertEqual(self._verdict(), "session-up-without-a-ticket")

    def test_a_queue_that_could_not_be_asked_is_unread_never_fine(self):
        self._state("asleep")
        os.unlink(self.snap)
        self.assertEqual(self._verdict(), "holder-unread-hoststats-FileNotFoundError")

    def test_a_stale_snapshot_is_unread(self):
        self._state("asleep")
        self._snapshot([], collected_ago=chk.SNAPSHOT_STALE_S + 100)
        self.assertEqual(self._verdict(), "holder-unread-hoststats-stale-1000s")

    def test_a_collector_that_was_handed_no_queue_is_unread(self):
        self._state("asleep")
        self._snapshot(None)
        self.assertEqual(self._verdict(), "holder-unread-no-queue-in-hoststats")


class TestEngineFaults(_Fixture):
    def _end(self, reason, ago):
        return {"at": NOW - ago, "session": "fedcba987654", "purpose": "work", "reason": reason, "detail": "x", "card_after": "suspended"}

    def test_a_recent_crash_reds_and_names_the_session(self):
        self._state(last_end=self._end("crashed", 300))
        self.assertEqual(self._verdict(), "session-crashed-5m-fedcba98")

    def test_a_recent_refusal_reds(self):
        self._state(last_end=self._end("refused", 60))
        self.assertEqual(self._verdict(), "session-refused-1m-fedcba98")

    def test_it_clears_itself_once_the_failure_is_old(self):
        self._state(last_end=self._end("crashed", chk.FAILED_WINDOW_S + 60))
        self.assertEqual(self._verdict(), "")

    def test_the_ends_that_are_daniels_own_are_silent(self):
        for reason in ("idle", "tab-closed", "backstop", "released", "cancelled", "shutdown", "selftest"):
            self._state(last_end=self._end(reason, 30))
            self.assertEqual(self._verdict(), "", reason)


class TestTheSelfTest(_Fixture):
    def test_two_pictures_for_one_seed_stay_red_for_ever(self):
        self._state(selftest={"at": NOW - 30 * 3600, "verdict": "DIFFERENT", "runs": []})
        self.assertEqual(self._verdict(), "selftest-DIFFERENT-30h")

    def test_a_selftest_that_could_not_look_is_loud_for_a_while(self):
        self._state(selftest={"at": NOW - 600, "verdict": "unread", "why": "model files missing"})
        self.assertEqual(self._verdict(), "selftest-unread-10m")
        self._state(selftest={"at": NOW - chk.FAILED_WINDOW_S - 60, "verdict": "unread", "why": "model files missing"})
        self.assertEqual(self._verdict(), "")

    def test_identical_is_healthy_whether_or_not_it_is_the_rigs_picture(self):
        for ref in (True, False):
            self._state(selftest={"at": NOW - 60, "verdict": "identical", "matches_reference": ref})
            self.assertEqual(self._verdict(), "")


class TestSeveralAtOnce(_Fixture):
    def test_every_verdict_is_carried_and_the_string_is_safe_for_gatus(self):
        self._state("up", self._session(held_ago=MAX_S + chk.BACKSTOP_SLACK_S + 3700, deadlines={"idle": NOW - 4000, "tab": None, "max": 0}),
                    last_end={"at": NOW - 60, "session": "fedcba987654", "reason": "crashed"},
                    selftest={"at": NOW - 7200, "verdict": "DIFFERENT"})
        os.unlink(self.snap)
        v = self._verdict()
        for part in ("held-3h-past-its-backstop", "overdue-idle-66m", "holder-unread-", "session-crashed-1m", "selftest-DIFFERENT-2h"):
            self.assertIn(part, v)
        self.assertFalse(any(c in v for c in " &?#\n"), v)

    def test_the_command_line(self):
        ring = os.path.join(self.dir, "ring.json")
        self.assertEqual(chk.main([self.state, self.snap, WHO, str(MAX_S)]), 2)   # the ring's record is not optional
        self.assertEqual(chk.main([self.state, self.snap, WHO, str(MAX_S), ring]), 0)


class TestTheNextcloudRing(_Fixture):
    """The ring's own record (ADR-0094). The records themselves are the ring's: its build-time test
    (hosts/msa2/imagegen-nextcloud-ring-tests.nix) feeds every one it writes back through _ring."""

    def setUp(self):
        super().setUp()
        self.ring = os.path.join(self.dir, "ring.json")

    def _record(self, result="ok", at_ago=60, since_ago=None, detail="1-walks", last_ok_ago=60):
        with open(self.ring, "w") as fh:
            json.dump({"schema": "imagegen-nextcloud-ring/v1", "at": NOW - at_ago, "result": result, "detail": detail,
                       "folders": 1, "last_ok": None if last_ok_ago is None else NOW - last_ok_ago,
                       "pending_since": None if since_ago is None else NOW - since_ago}, fh)

    def _verdict(self):
        return chk.verdict(self.state, self.snap, WHO, MAX_S, now=NOW, ring_path=self.ring)

    def test_a_ring_that_never_ran_is_not_red(self):
        self.assertEqual(self._verdict(), "")

    def test_a_walk_that_told_nextcloud_is_healthy(self):
        self._record()
        self.assertEqual(self._verdict(), "")

    def test_an_unreadable_record(self):
        with open(self.ring, "w") as fh:
            fh.write("{not json")
        self.assertEqual(self._verdict(), "ring-unread-JSONDecodeError")

    def test_a_record_without_a_stamp(self):
        with open(self.ring, "w") as fh:
            json.dump({"result": "ok"}, fh)
        self.assertEqual(self._verdict(), "ring-unstamped")

    def test_no_run_for_an_hour_is_a_ring_that_is_not_running(self):
        self._record(at_ago=chk.RING_SILENT_S + 60)
        self.assertEqual(self._verdict(), "ring-silent-61m")

    def test_one_failed_scan_waits_for_the_backstop_before_it_pages(self):
        # Literal seconds, never the constant: the backstop retries 15 min (+ up to 30 s) after a run
        # ends, so a failure 16 min old may still be cleared — and this row pages on its first red.
        self._record("failed", since_ago=16 * 60, detail="Path not found: /daniel/files/Imagegen/work")
        self.assertEqual(self._verdict(), "")

    def test_a_failure_the_backstop_did_not_clear_reds_and_says_why(self):
        self._record("failed", since_ago=1500, detail="Path not found: /daniel/files/Imagegen/work", last_ok_ago=1600)
        self.assertEqual(self._verdict(), "ring-failed-25m-Path-not-found-daniel-files-Imagegen-work")

    def test_a_nextcloud_that_is_away_is_a_deferral_for_a_while(self):
        self._record("deferred", since_ago=3600, detail="nextcloud-not-ready", last_ok_ago=3700)
        self.assertEqual(self._verdict(), "")

    def test_a_deferral_has_a_bound(self):
        self._record("deferred", since_ago=chk.RING_DEFERRED_S + 120, detail="nextcloud-app-not-running", last_ok_ago=None)
        self.assertEqual(self._verdict(), "ring-deferred-122m-nextcloud-app-not-running")

    def test_a_pending_result_without_its_stamp_is_not_trusted(self):
        self._record("failed", since_ago=None)
        self.assertEqual(self._verdict(), "ring-failed-unstamped")

    def test_a_result_this_check_does_not_know_is_a_refusal(self):
        self._record("partly ok?")
        self.assertEqual(self._verdict(), "ring-result-partly-ok")

    def test_it_is_carried_beside_the_session_and_stays_safe_for_gatus(self):
        self._state("asleep", last_end={"at": NOW - 60, "session": "fedcba987654", "reason": "crashed"})
        self._record("failed", since_ago=1500, detail="a & b? #c\nd")
        v = self._verdict()
        self.assertEqual(v, "session-crashed-1m-fedcba98,ring-failed-25m-a-b-c-d")
        self.assertFalse(any(c in v for c in " &?#\n"), v)


class TestTheContract(unittest.TestCase):
    """The names this checker keys on, read out of the supervisor's own code."""

    def setUp(self):
        self.dir = os.environ.get("SUPERVISOR_DIR", "")
        self.assertTrue(self.dir and os.path.isdir(self.dir),
                        "SUPERVISOR_DIR must point at app/imagegen/supervisor — this suite tests the checker against "
                        "the SUPERVISOR'S names, not a copy of them")

    def _constants(self, name):
        with open(os.path.join(self.dir, name)) as fh:
            return dict(re.findall(r'^([A-Z_]+) = "([^"]+)"', fh.read(), re.M))

    def test_the_engine_faults_are_the_supervisors(self):
        c = self._constants("session.py")
        self.assertEqual(set(chk.ENGINE_FAULTS), {c["END_CRASHED"], c["END_REFUSED"]})

    def test_the_holding_states_are_the_supervisors(self):
        c = self._constants("session.py")
        self.assertEqual(set(chk.HOLDING), {c[k] for k in ("STARTING", "UP", "DRAINING", "STOPPING", "SELFTEST")})

    def test_the_schema_is_the_supervisors(self):
        self.assertEqual(self._constants("records.py")["SCHEMA"], "imagegen-session/v1")


if __name__ == "__main__":
    unittest.main()
