"""tts-lane-check's verdicts, every one fired against a fixture.

There is no safe way to manufacture a wedged render, an unreachable card or an hours-long
queue wait on the live estate, and the one branch that used to exist was never fired at
all — so every rule is driven here, including the sad paths of the reads themselves.

THE FIXTURE DB IS BUILT FROM THE PORTAL'S OWN MIGRATION, handed in as $TTS_MIGRATION_SQL
by the flake check, and the suite FAILS rather than skips if it is not there. That is the
point of doing it this way: this checker names four columns of a table another tree owns
(`status`, `id`, `picked_up_at`, `created_at`), and a rename over there has to red HERE,
not at 05:00 on the estate. A hand-written CREATE TABLE in this file would have tested
the checker against a copy of a schema instead of against the schema.
"""

import json
import os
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
        sql = os.environ.get("TTS_MIGRATION_SQL", "")
        self.assertTrue(
            sql and os.path.exists(sql),
            "TTS_MIGRATION_SQL must point at app/tts/app/migrations/001_initial.sql — "
            "this suite tests the checker against the PORTAL'S schema, not a copy of it")
        with open(sql) as fh:
            schema = fh.read()
        conn = sqlite3.connect(self.db)
        conn.executescript(schema)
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

    def _state(self, job=None, updated_ago=0):
        with open(self.state, "w") as fh:
            json.dump({"schema": "tts-engine/v1", "updated": int(NOW - updated_ago),
                       "job": job, "last": None, "engine": {}}, fh)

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

    def test_waiting_is_never_judged_by_the_chunk_rule(self):
        """The two rules share one clock and would contradict each other if the flag were
        ignored: a 30-minute wait has published nothing for 30 minutes."""
        self._job("cafe0003-x", "processing", created_ago=1900, picked_ago=1850)
        self._state(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                         "card_queue_ahead": 1}, updated_ago=1800)
        self.assertEqual(self._verdict(), "")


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


if __name__ == "__main__":      # pragma: no cover
    unittest.main()
