"""tts-lane-check's verdicts, every one fired against a fixture.

There is no safe way to manufacture a wedged render, an unreachable card or an hours-long
queue wait on the live estate, and the one branch that used to exist was never fired at
all — so every rule is driven here, including the sad paths of the reads themselves.

THE FIXTURE DB IS BUILT FROM THE PORTAL'S OWN MIGRATIONS, handed in as $TTS_MIGRATIONS_DIR
by the flake check and applied in name order exactly as db.py applies them — and the suite
FAILS rather than skips if they are not there. That is the point of doing it this way: this
checker names six columns of a table another tree owns (`status`, `id`, `picked_up_at`,
`created_at`, `completed_at`, `fault`), and a rename over there has to red HERE, not at 05:00
on the estate. A hand-written CREATE TABLE in this file would have tested the checker against
a copy of a schema instead of against the schema.

THE FAULT CLASSES ARE SCANNED OUT OF THE HANDLER for the same reason ($TTS_HANDLER_PY): the
alarm reds on `engine` and stays quiet about `caller`, which is a contract between two trees
that would otherwise live in two places and drift in one.
"""

import contextlib
import io
import json
import os
import re
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import tts_lane_check as chk

NOW = 1_789_000_000.0                  # a fixed "now"; every age below is relative to it


def _stamp(seconds_ago):
    return (datetime.fromtimestamp(NOW, timezone.utc)
            - timedelta(seconds=seconds_ago)).isoformat()


class _Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.db = os.path.join(self.dir, "tts.db")
        self.state = os.path.join(self.dir, "engine.json")
        self._migrate()

    def _migrate(self, upto=None):
        """Build the fixture DB by applying the portal's own migrations in name order — the
        db.py mechanic. `upto` stops early, which is how the pre-migration window is tested:
        the reporter can fire between a deploy and the portal applying 002."""
        d = os.environ.get("TTS_MIGRATIONS_DIR", "")
        self.assertTrue(
            d and os.path.isdir(d),
            "TTS_MIGRATIONS_DIR must point at app/tts/app/migrations — this suite tests the "
            "checker against the PORTAL'S schema, not a copy of it")
        files = sorted(f for f in os.listdir(d) if f.endswith(".sql"))
        self.assertTrue(files, f"no migrations found in {d}")
        conn = sqlite3.connect(self.db)
        for name in files:
            with open(os.path.join(d, name)) as fh:
                conn.executescript(fh.read())
            if upto and name.startswith(upto):
                break
        conn.commit()
        conn.close()

    # ---- fixture writers -------------------------------------------------------------

    def _job(self, job_id, status, created_ago, picked_ago=None):
        conn = sqlite3.connect(self.db)
        conn.execute(
            "INSERT INTO jobs (id, status, target, payload, created_at, picked_up_at) "
            "VALUES (?, ?, 'briefing', '{}', ?, ?)",
            (job_id, status, _stamp(created_ago),
             None if picked_ago is None else _stamp(picked_ago)))
        conn.commit()
        conn.close()

    def _failed(self, job_id, completed_ago, fault, with_column=True):
        """A failed job, optionally carrying the handler's fault class. `with_column=False`
        writes the row on a schema that has no `fault` column — the deploy window."""
        conn = sqlite3.connect(self.db)
        if with_column:
            conn.execute(
                "INSERT INTO jobs (id, status, target, payload, created_at, completed_at, "
                "fault) VALUES (?, 'failed', 'briefing', '{}', ?, ?, ?)",
                (job_id, _stamp(completed_ago + 60), _stamp(completed_ago), fault))
        else:
            conn.execute(
                "INSERT INTO jobs (id, status, target, payload, created_at, completed_at) "
                "VALUES (?, 'failed', 'briefing', '{}', ?, ?)",
                (job_id, _stamp(completed_ago + 60), _stamp(completed_ago)))
        conn.commit()
        conn.close()

    def _state(self, job=None, updated_ago=0, last=None):
        with open(self.state, "w") as fh:
            json.dump({"schema": "tts-engine/v1", "updated": int(NOW - updated_ago),
                       "job": job, "last": last, "engine": {}}, fh)

    def _verdict(self):
        return chk.verdict(self.db, self.state, now=NOW)


class TestNothingToJudge(_Fixture):
    def test_no_db_at_all_is_not_this_alarms_business(self):
        """Absent is not failed: a portal that has never run (fresh box, first deploy)."""
        self.assertEqual(chk.verdict(os.path.join(self.dir, "nope.db"), self.state, now=NOW), "")

    def test_empty_queue_is_healthy(self):
        self._state()
        self.assertEqual(self._verdict(), "")

    def test_a_db_that_refuses_to_be_read_is_loud(self):
        """...and this is the half `os.path.exists` alone cannot tell apart."""
        with open(self.db, "w") as fh:
            fh.write("this is not a database")
        self._state()
        self.assertEqual(self._verdict(), "db-read-error")

    def test_a_processing_row_with_no_pickup_stamp_does_not_crash(self):
        self._job("a1b2c3d4-x", "processing", created_ago=10, picked_ago=None)
        self._state()
        self.assertEqual(self._verdict(), "")


class TestCardRender(_Fixture):
    """The rules that read the engine's own progress file."""

    def test_a_long_render_with_pieces_landing_is_healthy(self):
        """THE REGRESSION THIS RE-KEY EXISTS FOR. Ninety minutes of honest work: at ~1x
        realtime that is a 90-minute text, which the old wall-clock rule (45 min on
        `picked_up_at`) called wedged while every piece was arriving on time."""
        self._job("deadbeef-1", "processing", created_ago=5500, picked_ago=5400)
        self._state(job={"chunk": 240, "chunks": 300, "waiting_for_card": False},
                    updated_ago=18)
        self.assertEqual(self._verdict(), "")

    def test_no_piece_in_ten_minutes_is_wedged(self):
        self._job("deadbeef-2", "processing", created_ago=900, picked_ago=880)
        self._state(job={"chunk": 3, "chunks": 9, "waiting_for_card": False},
                    updated_ago=chk.NO_CHUNK_S + 60)
        v = self._verdict()
        self.assertTrue(v.startswith("no-progress-deadbeef-"), v)
        self.assertIn("chunk-3-of-9", v)

    def test_just_inside_the_no_chunk_bound_is_healthy(self):
        self._job("deadbeef-3", "processing", created_ago=900, picked_ago=880)
        self._state(job={"chunk": 3, "chunks": 9, "waiting_for_card": False},
                    updated_ago=chk.NO_CHUNK_S)
        self.assertEqual(self._verdict(), "")

    def test_a_render_that_has_never_published_a_chunk_still_gets_the_clock(self):
        """The first piece pays model load plus the port's warmup — generous, but not
        exempt: a child that died before its first chunk must still red."""
        self._job("deadbeef-4", "processing", created_ago=900, picked_ago=880)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": False},
                    updated_ago=chk.NO_CHUNK_S + 1)
        self.assertIn("chunk-0-of-None", self._verdict())

    def test_a_state_file_with_no_usable_updated_is_loud(self):
        self._job("deadbeef-5", "processing", created_ago=900, picked_ago=880)
        with open(self.state, "w") as fh:
            json.dump({"schema": "tts-engine/v1", "updated": "half past four",
                       "job": {"chunk": 1, "chunks": 9}}, fh)
        self.assertEqual(self._verdict(), "state-unstamped")


class TestWaitingForTheCard(_Fixture):
    """Waiting is healthy by decision (Daniel: *"even hours long, wait behind another job
    is explicitly accepted"*) — and bounded, because accepted is not invisible."""

    def test_ninety_minutes_behind_a_transcribe_is_healthy(self):
        self._job("cafe0001-x", "processing", created_ago=5500, picked_ago=5450)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                         "card_queue_ahead": 1}, updated_ago=5400)
        self.assertEqual(self._verdict(), "")

    def test_past_the_bound_it_reds_and_says_how_many_are_ahead(self):
        self._job("cafe0002-x", "processing", created_ago=chk.WAITING_S + 500,
                  picked_ago=chk.WAITING_S + 400)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                         "card_queue_ahead": 2}, updated_ago=chk.WAITING_S + 300)
        v = self._verdict()
        self.assertTrue(v.startswith("waiting-cafe0002-"), v)
        self.assertIn("-2-ahead", v)

    def test_a_heartbeating_wait_past_the_bound_still_reds(self):
        """The engine re-announces a wait on the queue's heartbeat ([[gpu-work-on-the-wall]]),
        so `updated` is always young while it waits — the bound must read the wait's own
        start, or no wait would ever red again."""
        self._job("cafe0004-x", "processing", created_ago=chk.WAITING_S + 500,
                  picked_ago=chk.WAITING_S + 400)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                         "card_queue_ahead": 1,
                         "waiting_since": int(NOW - chk.WAITING_S - 300)}, updated_ago=20)
        v = self._verdict()
        self.assertTrue(v.startswith("waiting-cafe0004-"), v)
        self.assertIn("-%dm-" % ((chk.WAITING_S + 300) // 60), v)

    def test_a_heartbeating_wait_inside_the_bound_is_healthy(self):
        self._job("cafe0005-x", "processing", created_ago=5500, picked_ago=5450)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                         "card_queue_ahead": 1, "waiting_since": int(NOW - 5400)},
                    updated_ago=20)
        self.assertEqual(self._verdict(), "")

    def test_a_garbage_waiting_since_is_loud(self):
        self._job("cafe0006-x", "processing", created_ago=600, picked_ago=590)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                         "card_queue_ahead": 1, "waiting_since": "soon"}, updated_ago=20)
        self.assertEqual(self._verdict(), "state-unstamped")

    def test_waiting_is_never_judged_by_the_chunk_rule(self):
        """The two rules share one clock and would contradict each other if the flag were
        ignored: a 30-minute wait has published nothing for 30 minutes."""
        self._job("cafe0003-x", "processing", created_ago=1900, picked_ago=1850)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                         "card_queue_ahead": 1}, updated_ago=1800)
        self.assertEqual(self._verdict(), "")


class TestWaitingBehindASession(_Fixture):
    """Since imagegen (ADR-0088) a session can hold the card for hours BY DECISION, so past the
    plain bound the check asks who holds it — and only a session inside its own backstop makes
    a long wait healthy. Everything it cannot read stays red."""

    SESSION_MAX_S = 12 * 3600

    def setUp(self):
        super().setUp()
        self.snap = os.path.join(self.dir, "latest.json")

    def _snapshot(self, queue, collected_ago=5):
        with open(self.snap, "w") as fh:
            json.dump({"schema": "hoststats/v6", "collected_at": _stamp(collected_ago),
                       "gpu": {"state": "loaded", "queue": queue}}, fh)

    def _waiting(self, job_id, waited):
        self._job(job_id, "processing", created_ago=waited + 200, picked_ago=waited + 100)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True, "card_queue_ahead": 1,
                         "waiting_since": int(NOW - waited)}, updated_ago=20)

    def _verdict(self):
        return chk.verdict(self.db, self.state, now=NOW, session=(self.snap, "imagegen", self.SESSION_MAX_S))

    def test_three_hours_behind_a_session_inside_its_limit_is_healthy(self):
        self._waiting("beef0001-x", 3 * 3600)
        self._snapshot([{"ticket": 7, "who": "imagegen", "at": int(NOW - 4 * 3600)},
                        {"ticket": 8, "who": "tts-higgs", "at": int(NOW - 3 * 3600)}])
        self.assertEqual(self._verdict(), "")

    def test_a_session_up_to_its_backstop_plus_the_plain_bound_is_still_healthy(self):
        self._waiting("beef0002-x", 13 * 3600)
        self._snapshot([{"ticket": 7, "who": "imagegen", "at": int(NOW - self.SESSION_MAX_S - chk.WAITING_S + 60)},
                        {"ticket": 8, "who": "tts-higgs", "at": int(NOW - 13 * 3600)}])
        self.assertEqual(self._verdict(), "")

    def test_a_session_that_outlived_its_own_backstop_reds_by_name(self):
        self._waiting("beef0003-x", 15 * 3600)
        self._snapshot([{"ticket": 7, "who": "imagegen", "at": int(NOW - self.SESSION_MAX_S - chk.WAITING_S - 2 * 3600 - 60)},
                        {"ticket": 8, "who": "tts-higgs", "at": int(NOW - 15 * 3600)}])
        self.assertEqual(self._verdict(), "waiting-beef0003-900m-behind-imagegen-session-2h-past-its-limit")

    def test_behind_a_JOB_a_long_wait_reds_the_way_it_always_did(self):
        self._waiting("beef0004-x", 3 * 3600)
        self._snapshot([{"ticket": 7, "who": "whisper", "at": int(NOW - 4 * 3600)},
                        {"ticket": 8, "who": "tts-higgs", "at": int(NOW - 3 * 3600)}])
        self.assertEqual(self._verdict(), "waiting-beef0004-180m-1-ahead")

    def test_inside_the_plain_bound_nobody_asks_who_holds_the_card(self):
        self._waiting("beef0005-x", 3000)                  # and there is no snapshot at all
        self.assertEqual(self._verdict(), "")

    def test_an_absent_snapshot_is_unread_never_healthy(self):
        self._waiting("beef0006-x", 3 * 3600)
        self.assertEqual(self._verdict(), "waiting-beef0006-180m-holder-unread-hoststats-FileNotFoundError")

    def test_a_stale_snapshot_is_unread_never_healthy(self):
        self._waiting("beef0007-x", 3 * 3600)
        self._snapshot([{"ticket": 7, "who": "imagegen", "at": int(NOW - 4 * 3600)}], collected_ago=chk.SNAPSHOT_STALE_S + 60)
        self.assertEqual(self._verdict(), "waiting-beef0007-180m-holder-unread-hoststats-stale-960s")

    def test_a_collector_that_was_handed_no_queue_is_unread(self):
        self._waiting("beef0008-x", 3 * 3600)
        self._snapshot(None)
        self.assertEqual(self._verdict(), "waiting-beef0008-180m-holder-unread-no-queue-in-hoststats")

    def test_a_holder_entry_that_cannot_be_parsed_is_unread(self):
        self._waiting("beef0009-x", 3 * 3600)
        self._snapshot([{"ticket": 7, "who": None, "at": None}])
        self.assertEqual(self._verdict(), "waiting-beef0009-180m-holder-unread-holder-unparsed")

    def test_a_host_with_no_session_consumer_judges_every_wait_the_old_way(self):
        self._waiting("beef0010-x", 3 * 3600)
        self._snapshot([{"ticket": 7, "who": "imagegen", "at": int(NOW - 4 * 3600)}])
        self.assertEqual(chk.verdict(self.db, self.state, now=NOW), "waiting-beef0010-180m-1-ahead")

    def test_the_new_verdicts_are_safe_for_gatus(self):
        self._waiting("beef0011-x", 3 * 3600)
        for queue in (None, [{"ticket": 7, "who": "imagegen", "at": int(NOW - 40 * 3600)}]):
            self._snapshot(queue)
            v = self._verdict()
            self.assertTrue(v and not any(c in v for c in " &?#\n"), v)

    def test_the_command_line_takes_the_session_or_nothing(self):
        memo = os.path.join(self.dir, "card-job.json")
        self.assertEqual(chk.main([self.db, self.state, memo, self.snap]), 2)
        self.assertEqual(chk.main([self.db, self.state, memo]), 0)
        self.assertEqual(chk.main([self.db, self.state, memo, self.snap, "imagegen", "43200"]), 0)


class TestNoCardRenderInFlight(_Fixture):
    """`job: null` — the wall clock is the honest rule: a Kokoro synthesis at ~10x
    realtime, or a portal stuck before or after its POST."""

    def test_a_young_row_is_healthy(self):
        self._job("beef0001-x", "processing", created_ago=120, picked_ago=100)
        self._state(job=None)
        self.assertEqual(self._verdict(), "")

    def test_past_the_wall_clock_it_is_wedged(self):
        self._job("beef0002-x", "processing", created_ago=chk.WEDGED_S + 200,
                  picked_ago=chk.WEDGED_S + 100)
        self._state(job=None)
        v = self._verdict()
        self.assertTrue(v.startswith("wedged-beef0002-"), v)
        self.assertTrue(v.endswith("s"), v)

    def test_a_garbage_pickup_stamp_is_loud(self):
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO jobs (id, status, target, payload, created_at, "
                     "picked_up_at) VALUES ('bad', 'processing', 'x', '{}', ?, 'soon')",
                     (_stamp(10),))
        conn.commit()
        conn.close()
        self._state(job=None)
        self.assertEqual(self._verdict(), "db-unstamped")


class TestStateUnread(_Fixture):
    """A job in flight and no way to choose a rule. Unread, never fine."""

    def test_absent_progress_file_with_a_job_processing(self):
        self._job("f00d0001-x", "processing", created_ago=300, picked_ago=280)
        self.assertEqual(self._verdict(), "state-unread-FileNotFoundError")

    def test_unparseable_progress_file(self):
        self._job("f00d0002-x", "processing", created_ago=300, picked_ago=280)
        with open(self.state, "w") as fh:
            fh.write("{half a json")
        self.assertEqual(self._verdict(), "state-unread-JSONDecodeError")

    def test_progress_file_that_is_not_an_object(self):
        self._job("f00d0003-x", "processing", created_ago=300, picked_ago=280)
        with open(self.state, "w") as fh:
            fh.write("[1, 2, 3]")
        self.assertEqual(self._verdict(), "state-unread-NotAnObject")

    def test_an_absent_progress_file_with_NOTHING_processing_is_healthy(self):
        """The boundary: the file only has to exist while a job is in flight, or every
        box that has never rendered would red."""
        self._job("f00d0004-x", "done", created_ago=300, picked_ago=280)
        self.assertEqual(self._verdict(), "")


class TestWorkerStalled(_Fixture):
    def test_pending_with_nothing_processing_past_the_bound(self):
        self._job("0bad0001-x", "pending", created_ago=chk.WEDGED_S + 60)
        self._state(job=None)
        v = self._verdict()
        self.assertTrue(v.startswith("worker-stalled-"), v)

    def test_pending_behind_a_running_job_is_not_stalled(self):
        """One serial lane: a queued job behind a live render is the design working."""
        self._job("0bad0002-x", "processing", created_ago=300, picked_ago=280)
        self._job("0bad0003-x", "pending", created_ago=chk.WEDGED_S + 60)
        self._state(job={"chunk": 2, "chunks": 9, "waiting_for_card": False},
                    updated_ago=5)
        self.assertEqual(self._verdict(), "")

    def test_young_pending_is_healthy(self):
        self._job("0bad0004-x", "pending", created_ago=30)
        self._state(job=None)
        self.assertEqual(self._verdict(), "")


class TestTwoProblemsAtOnce(_Fixture):
    def test_both_verdicts_are_carried(self):
        """The reporter puts this whole string in Gatus's error field, so a second
        problem must not hide behind the first."""
        self._job("1111aaaa-x", "processing", created_ago=chk.WEDGED_S + 400,
                  picked_ago=chk.WEDGED_S + 300)
        self._state(job=None)
        v = self._verdict()
        self.assertIn("wedged-1111aaaa-", v)
        # ...and a stalled worker cannot be seen at the same time by construction
        # (worker-stalled requires NOTHING processing), which is why this asserts the
        # join on the shape the checker can actually produce:
        self.assertNotIn(" ", v)          # the string is a URL query value


class TestTheVerdictStringIsSafeForGatus(_Fixture):
    def test_no_spaces_or_ampersands_in_any_verdict(self):
        """It is interpolated into a query string by the reporter (`&error=$err`), so a
        space or an `&` would truncate or corrupt what Daniel reads."""
        cases = []
        self._job("2222bbbb-x", "processing", created_ago=900, picked_ago=880)
        self._state(job={"chunk": 3, "chunks": 9, "waiting_for_card": False},
                    updated_ago=chk.NO_CHUNK_S + 60)
        cases.append(self._verdict())
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                         "card_queue_ahead": 2}, updated_ago=chk.WAITING_S + 60)
        cases.append(self._verdict())
        os.unlink(self.state)
        cases.append(self._verdict())
        for v in cases:
            self.assertTrue(v, "expected a verdict, got healthy")
            for bad in (" ", "&", "?", "#", "\n"):
                self.assertNotIn(bad, v)


class TestEngineFaultFailures(_Fixture):
    """A FAILED job reds this row only when the fault was the ENGINE's (Daniel's scope,
    2026-09-12). That is what keeps "failing jobs are accepted" from meaning "failing jobs are
    silent" — now that a card refusal fails the job instead of quietly re-running it on
    Kokoro (ADR-0085 §5 as amended)."""

    def test_a_recent_engine_fault_reds_and_names_the_job(self):
        self._state()
        self._failed("1234abcd-x", completed_ago=300, fault="engine")
        v = self._verdict()
        self.assertTrue(v.startswith("failed-1234abcd-engine-"), v)
        self.assertIn("-5m", v)

    def test_a_callers_own_mistake_is_silent(self):
        """A bad voice name or an undeclared format is a client bug. It fails the job loudly in
        the row and must never page anyone."""
        self._state()
        self._failed("1234abcd-x", completed_ago=300, fault="caller")
        self.assertEqual(self._verdict(), "")

    def test_our_own_transcode_failing_is_also_silent(self):
        self._state()
        self._failed("1234abcd-x", completed_ago=300, fault="portal")
        self.assertEqual(self._verdict(), "")

    def test_it_clears_itself_once_the_failure_is_old(self):
        self._state()
        self._failed("1234abcd-x", completed_ago=chk.FAILED_WINDOW_S + 120, fault="engine")
        self.assertEqual(self._verdict(), "")

    def test_only_the_NEWEST_failure_is_judged(self):
        """The row is a current-state light, not a history: yesterday's engine fault must not
        keep it red after today's job failed for the caller's own reasons."""
        self._state()
        self._failed("old00001-x", completed_ago=600, fault="engine")
        self._failed("new00002-x", completed_ago=60, fault="caller")
        self.assertEqual(self._verdict(), "")

    def test_a_recent_failure_nobody_classified_is_LOUD(self):
        """Unread, never fine: a failure this checker cannot attribute is exactly the case the
        verdict exists for, so it says so rather than assuming it was benign."""
        self._state()
        self._failed("1234abcd-x", completed_ago=120, fault=None)
        v = self._verdict()
        self.assertTrue(v.startswith("failed-1234abcd-unclassified-"), v)

    def test_an_engine_fault_and_a_wedged_render_are_BOTH_carried(self):
        self._job("beef0001-x", "processing", created_ago=900, picked_ago=880)
        self._state(job={"chunk": 2, "chunks": 9, "waiting_for_card": False},
                    updated_ago=chk.NO_CHUNK_S + 60)
        self._failed("1234abcd-x", completed_ago=120, fault="engine")
        v = self._verdict()
        self.assertIn("no-progress-beef0001-", v)
        self.assertIn("failed-1234abcd-engine-", v)
        self.assertNotIn(" ", v)


class TestTheDeployWindow(_Fixture):
    """`fault` arrives with the portal's migration 002, which runs when the portal starts. The
    reporter fires every ~5 min and can land between the converge and that startup — so the
    column is PROBED, never assumed, and its absence is only a verdict when there is
    something it would have classified."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.db = os.path.join(self.dir, "tts.db")
        self.state = os.path.join(self.dir, "engine.json")
        self._migrate(upto="001")      # the schema as it was before this change

    def test_no_fault_column_and_nothing_recent_is_healthy(self):
        """The converge window must not red on every tick — this is the false alarm that a
        naive `SELECT fault` would have produced for the whole window."""
        self._state()
        self.assertEqual(self._verdict(), "")

    def test_no_fault_column_and_an_old_failure_is_healthy(self):
        self._state()
        self._failed("1234abcd-x", completed_ago=chk.FAILED_WINDOW_S + 60, fault=None,
                     with_column=False)
        self.assertEqual(self._verdict(), "")

    def test_no_fault_column_but_a_RECENT_failure_is_loud(self):
        self._state()
        self._failed("1234abcd-x", completed_ago=120, fault=None, with_column=False)
        self.assertIn("unclassified", self._verdict())

    def test_the_pre_002_schema_really_has_no_fault_column(self):
        """Otherwise the three tests above would be testing nothing."""
        conn = sqlite3.connect(self.db)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
        conn.close()
        self.assertNotIn("fault", cols)
        self.assertIn("status", cols)


class TestCardJobSpeed(_Fixture):
    """Every job finished and the row stayed green while a kernel bug took Higgs's load from
    7 s to 500 s. The October numbers are the ones fired here."""

    def setUp(self):
        super().setUp()
        self.memo = os.path.join(self.dir, "card-job.json")

    @staticmethod
    def _finished(**over):
        receipt = {"ok": True, "device": "card", "finished": int(NOW) - 60, "elapsed_s": 190.0,
                   "engine_s": 170.0, "load_s": 7.2, "audio_s": 152.0, "rtf": 0.894}
        receipt.update(over)
        return receipt

    def _judge(self):
        return chk.verdict(self.db, self.state, now=NOW, memo_path=self.memo)

    def test_a_healthy_job_is_quiet(self):
        self._state(last=self._finished())
        self.assertEqual(self._judge(), "")

    def test_the_bug_of_october_reds_on_both_counts(self):
        self._state(last=self._finished(load_s=507.1, rtf=0.299))
        self.assertEqual(self._judge(), "card-load-slow-507s,card-render-slow-rtf-0.30")

    def test_a_slow_load_alone_reds(self):
        self._state(last=self._finished(load_s=chk.LOAD_SLOW_S + 1))
        self.assertEqual(self._judge(), "card-load-slow-121s")

    def test_a_slow_render_alone_reds(self):
        self._state(last=self._finished(rtf=chk.RTF_SLOW - 0.01))
        self.assertEqual(self._judge(), "card-render-slow-rtf-0.59")

    def test_the_bounds_themselves_are_healthy(self):
        self._state(last=self._finished(load_s=chk.LOAD_SLOW_S, rtf=chk.RTF_SLOW))
        self.assertEqual(self._judge(), "")

    def test_a_short_texts_rate_is_not_judged_but_its_load_is(self):
        self._state(last=self._finished(audio_s=chk.RTF_MIN_AUDIO_S - 1, rtf=0.2))
        self.assertEqual(self._judge(), "")
        self._state(last=self._finished(audio_s=chk.RTF_MIN_AUDIO_S - 1, rtf=0.2, load_s=500))
        self.assertEqual(self._judge(), "card-load-slow-500s")

    def test_no_job_yet_has_nothing_to_judge(self):
        self._state()
        self.assertEqual(self._judge(), "")
        self.assertFalse(os.path.exists(self.memo))

    def test_the_pods_nightly_restart_does_not_read_as_the_slowness_ending(self):
        self._state(last=self._finished(load_s=507.1))
        self.assertEqual(self._judge(), "card-load-slow-507s")
        self._state(last=None)
        self.assertEqual(self._judge(), "card-load-slow-507s")

    def test_the_next_healthy_job_clears_it_and_stays_cleared(self):
        self._state(last=self._finished(load_s=507.1))
        self._judge()
        self._state(last=self._finished())
        self.assertEqual(self._judge(), "")
        self._state(last=None)
        self.assertEqual(self._judge(), "")

    def test_a_failed_job_neither_sets_nor_clears_it(self):
        self._state(last=self._finished(ok=False, load_s=900))
        self.assertEqual(self._judge(), "")
        self.assertFalse(os.path.exists(self.memo))
        self._state(last=self._finished(load_s=507.1))
        self._judge()
        self._state(last=self._finished(ok=False, load_s=7.0))
        self.assertEqual(self._judge(), "card-load-slow-507s")

    def test_a_progress_file_that_is_gone_leaves_the_kept_numbers_judged(self):
        self._state(last=self._finished(load_s=507.1))
        self._judge()
        os.unlink(self.state)
        self.assertEqual(self._judge(), "card-load-slow-507s")

    def test_kept_numbers_that_cannot_be_read_are_unread_never_fine(self):
        self._state()
        with open(self.memo, "w") as fh:
            fh.write("not json")
        self.assertEqual(self._judge(), "card-job-unread-JSONDecodeError")
        with open(self.memo, "w") as fh:
            fh.write("[1]")
        self.assertEqual(self._judge(), "card-job-unread-NotAnObject")

    def test_numbers_that_cannot_be_kept_are_loud_and_still_judged(self):
        self.memo = os.path.join(self.dir, "no-such-dir", "card-job.json")
        self._state(last=self._finished(load_s=507.1))
        self.assertEqual(self._judge(),
                         "card-job-unwritten-FileNotFoundError,card-load-slow-507s")

    def test_a_field_that_is_not_a_number_is_not_judged_and_does_not_crash(self):
        self._state(last=self._finished(load_s="unread", rtf=None, audio_s=None))
        self.assertEqual(self._judge(), "")

    def test_it_is_carried_beside_a_wedged_render(self):
        self._job("2222bbbb-x", "processing", created_ago=900, picked_ago=880)
        self._state(job={"chunk": 3, "chunks": 9, "waiting_for_card": False},
                    updated_ago=chk.NO_CHUNK_S + 60, last=self._finished(load_s=507.1))
        self.assertEqual(self._judge(),
                         "no-progress-2222bbbb-11m-chunk-3-of-9,card-load-slow-507s")

    def test_the_verdicts_are_safe_for_gatus(self):
        self._state(last=self._finished(load_s=507.1, rtf=0.299))
        verdict = self._judge()
        self.assertTrue(verdict)
        for bad in (" ", "&", "?", "#", "\n"):
            self.assertNotIn(bad, verdict)

    def test_the_reporters_command_line_reaches_the_verdict(self):
        self._state(last=self._finished(load_s=507.1))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(chk.main([self.db, self.state, self.memo]), 0)
        self.assertEqual(out.getvalue().strip(), "card-load-slow-507s")

    def test_a_command_line_it_does_not_take_is_refused(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(chk.main([self.db, self.state]), 2)
        self.assertIn("usage:", err.getvalue())


class TestTheEngineContract(unittest.TestCase):
    """The fields judged above are written by app/tts/engine, so the suite scans the producer:
    a rename over there reds this gate instead of turning the alarm off in silence. Fails
    rather than skips without the source."""

    def _read(self, variable):
        src = os.environ.get(variable, "")
        self.assertTrue(src and os.path.exists(src),
                        "%s must point at the speech engine's source" % variable)
        with open(src) as fh:
            return fh.read()

    def test_the_engines_receipt_still_carries_the_fields_this_judges(self):
        text = self._read("TTS_ENGINE_SUPERVISOR_PY")
        for field in ('"device": "card"', '"load_s": r.load_s', '"audio_s":', '"rtf":'):
            self.assertIn(field, text)

    def test_the_engines_last_job_still_says_whether_it_finished(self):
        text = self._read("TTS_ENGINE_MAIN_PY")
        for field in ('"finished":', '"ok": ok', '"last":'):
            self.assertIn(field, text)


class TestTheFaultContract(unittest.TestCase):
    """The fault classes are a contract with app/tts/app/handler.py, and it is ENFORCED here
    rather than remembered: the guard scans the producer instead of a hand-kept list, so a
    fourth class added over there reds this gate instead of silently falling outside the rule
    (the hoststats/update-press precedent). Fails rather than skips without the source."""

    def test_the_checker_knows_exactly_the_classes_the_handler_can_assign(self):
        src = os.environ.get("TTS_HANDLER_PY", "")
        self.assertTrue(
            src and os.path.exists(src),
            "TTS_HANDLER_PY must point at app/tts/app/handler.py — this assertion is the "
            "whole reason the two trees cannot drift")
        with open(src) as fh:
            text = fh.read()
        declared = set(re.findall(r'FAULT_[A-Z]+\s*=\s*"([a-z]+)"', text))
        self.assertTrue(declared, "found no FAULT_* literals in the handler — did it move?")
        self.assertEqual(declared, set(chk.FAULT_CLASSES),
                         "the handler and hosts/msa2/tts-lane-check disagree about the fault "
                         "classes; the alarm would silently ignore a new one")
        self.assertIn(chk.FAULT_RED, declared)


if __name__ == "__main__":      # pragma: no cover
    unittest.main()
