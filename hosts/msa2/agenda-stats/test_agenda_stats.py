"""Unit tests for agenda-stats — no network, no tokens.

Run:  python3 -m unittest discover -s hosts/msa2/agenda-stats -v
Also gated by `nix flake check` (flake.nix), the games-control precedent.

Pinned behaviours — each one is a way the wall could lie:
  * an all-day event is FLAGGED, never a block (a birthday is not 8 h of busy;
    drawn as a block it would show a fully-booked day that is actually empty)
  * `cancelled` occurrences of a recurring series never reach the wall
  * closed / deleted Todoist tasks never reach a page that exists to show what is left
  * `due` ships VERBATIM and priority is NOT normalized (ADR-0044: the scales are
    inverted against ClickUp and Todoist's own docs contradict themselves)
  * per-source failure is isolated — a dead Google token still ships task counts
  * the snapshot never contains a token, even when a source fails loudly
"""

import json
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import agenda_stats as ag  # noqa: E402


class TestParseEvents(unittest.TestCase):
    def test_timed_event_becomes_epoch_range(self):
        out = ag.parse_events({"items": [{
            "summary": "Standup",
            "start": {"dateTime": "2026-08-02T09:00:00+02:00"},
            "end": {"dateTime": "2026-08-02T09:30:00+02:00"}}]})
        self.assertEqual(len(out), 1)
        self.assertFalse(out[0]["all_day"])
        self.assertEqual(out[0]["end"] - out[0]["start"], 1800)
        self.assertEqual(out[0]["title"], "Standup")

    def test_all_day_is_flagged_not_a_block(self):
        out = ag.parse_events({"items": [{
            "summary": "Anniversary",
            "start": {"date": "2026-08-02"}, "end": {"date": "2026-08-03"}}]})
        self.assertTrue(out[0]["all_day"])

    def test_cancelled_occurrence_is_dropped(self):
        out = ag.parse_events({"items": [
            {"status": "cancelled", "summary": "Gone",
             "start": {"dateTime": "2026-08-02T09:00:00+02:00"},
             "end": {"dateTime": "2026-08-02T10:00:00+02:00"}},
            {"summary": "Kept",
             "start": {"dateTime": "2026-08-02T11:00:00+02:00"},
             "end": {"dateTime": "2026-08-02T12:00:00+02:00"}}]})
        self.assertEqual([e["title"] for e in out], ["Kept"])

    def test_malformed_parts_do_not_crash_the_poll(self):
        # A whole collector run must not die on one junk row.
        out = ag.parse_events({"items": [
            {"summary": "No start at all", "end": {"dateTime": "2026-08-02T10:00:00Z"}},
            {"summary": "All-day missing date", "start": {"date": None}},
            {"summary": "Good", "start": {"dateTime": "2026-08-02T11:00:00Z"},
             "end": {"dateTime": "2026-08-02T12:00:00Z"}}]})
        self.assertEqual([e["title"] for e in out], ["Good"])

    def test_missing_end_falls_back_to_start(self):
        out = ag.parse_events({"items": [{
            "summary": "Point in time",
            "start": {"dateTime": "2026-08-02T09:00:00Z"}, "end": {}}]})
        self.assertEqual(out[0]["end"], out[0]["start"])

    def test_output_is_start_sorted(self):
        out = ag.parse_events({"items": [
            {"summary": "later", "start": {"dateTime": "2026-08-02T15:00:00Z"},
             "end": {"dateTime": "2026-08-02T16:00:00Z"}},
            {"summary": "earlier", "start": {"dateTime": "2026-08-02T08:00:00Z"},
             "end": {"dateTime": "2026-08-02T09:00:00Z"}}]})
        self.assertEqual([e["title"] for e in out], ["earlier", "later"])

    def test_untitled_event_still_renders(self):
        out = ag.parse_events({"items": [{
            "start": {"dateTime": "2026-08-02T09:00:00Z"},
            "end": {"dateTime": "2026-08-02T10:00:00Z"}}]})
        self.assertEqual(out[0]["title"], "Untitled")


class TestParseTasks(unittest.TestCase):
    SAMPLE = {"results": [
        {"id": "1", "content": "Overdue thing", "checked": False,
         "due": {"date": "2026-07-30", "is_recurring": False}, "priority": 1},
        {"id": "2", "content": "Timed thing", "checked": False,
         "due": {"date": "2026-08-02T14:00:00", "is_recurring": True}, "priority": 4},
        {"id": "3", "content": "Already done", "checked": True,
         "due": {"date": "2026-08-02"}, "priority": 1},
        {"id": "4", "content": "Tombstoned", "is_deleted": True,
         "due": {"date": "2026-08-02"}, "priority": 1},
        {"id": "5", "content": "No due at all", "checked": False, "priority": 2},
    ]}

    def test_closed_and_deleted_are_dropped(self):
        ids = [t["id"] for t in ag.parse_tasks(self.SAMPLE)]
        self.assertEqual(ids, ["1", "2", "5"])

    def test_due_ships_verbatim_and_due_at_only_for_datetimes(self):
        by_id = {t["id"]: t for t in ag.parse_tasks(self.SAMPLE)}
        # A date-only task must NOT gain an invented time — the page decides what
        # "today" means, in Berlin, and a fake midnight would misplace it.
        self.assertEqual(by_id["1"]["due"], "2026-07-30")
        self.assertIsNone(by_id["1"]["due_at"])
        self.assertEqual(by_id["2"]["due"], "2026-08-02T14:00:00")
        self.assertIsNotNone(by_id["2"]["due_at"])
        self.assertIsNone(by_id["5"]["due"])

    def test_priority_is_not_normalized(self):
        # ADR-0044: Todoist 4 == ClickUp 1 == urgent, and the docs self-contradict.
        # Normalizing here would bake that confusion into the file contract.
        by_id = {t["id"]: t for t in ag.parse_tasks(self.SAMPLE)}
        self.assertEqual(by_id["2"]["priority"], 4)

    def test_recurrence_is_carried(self):
        by_id = {t["id"]: t for t in ag.parse_tasks(self.SAMPLE)}
        self.assertTrue(by_id["2"]["recurring"])
        self.assertFalse(by_id["1"]["recurring"])


class TestSnapshotIsolation(unittest.TestCase):
    # _B64 because these sops keys are shared with Kestra and hold base64 (see env_b64).
    ENV = {
        "AGENDA_GOOGLE_CLIENT_ID_B64": "Y2lk",
        "AGENDA_GOOGLE_CLIENT_SECRET_B64": "Y3NlYw==",
        "AGENDA_CALENDAR_REFRESH_TOKEN_B64": "cnRvay1TRUNSRVQ=",
        "AGENDA_TODOIST_TOKEN_B64": "dHRvay1TRUNSRVQ=",
    }

    def test_dead_calendar_still_ships_tasks(self):
        with mock.patch.dict(os.environ, self.ENV, clear=False), \
             mock.patch.object(ag, "access_token", side_effect=ag.SourceError("HTTP 400: invalid_grant")), \
             mock.patch.object(ag, "fetch_tasks", return_value=[{"id": "1", "title": "t"}]):
            snap = ag.snapshot(datetime(2026, 8, 2, 12, tzinfo=timezone.utc))
        self.assertEqual(snap["events"], [])
        self.assertEqual(len(snap["tasks"]), 1)
        self.assertEqual(len(snap["degraded"]), 1)
        self.assertIn("calendar:", snap["degraded"][0])

    def test_dead_todoist_still_ships_the_day(self):
        with mock.patch.dict(os.environ, self.ENV, clear=False), \
             mock.patch.object(ag, "access_token", return_value="at"), \
             mock.patch.object(ag, "fetch_events", return_value=[{"title": "e"}]), \
             mock.patch.object(ag, "fetch_tasks", side_effect=ag.SourceError("HTTP 403")):
            snap = ag.snapshot(datetime(2026, 8, 2, 12, tzinfo=timezone.utc))
        self.assertEqual(len(snap["events"]), 1)
        self.assertEqual(snap["tasks"], [])
        self.assertIn("todoist:", snap["degraded"][0])

    def test_missing_secret_degrades_rather_than_crashes(self):
        # A half-rendered env file must not take the timer down in a crash loop.
        with mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch.object(ag, "fetch_tasks", return_value=[]):
            snap = ag.snapshot(datetime(2026, 8, 2, 12, tzinfo=timezone.utc))
        self.assertTrue(any("calendar:" in d for d in snap["degraded"]))

    def test_no_token_ever_reaches_the_snapshot(self):
        # The degraded strings are rendered on the wall; a token in an error body
        # would be published to every acc_hub viewer.
        with mock.patch.dict(os.environ, self.ENV, clear=False), \
             mock.patch.object(ag, "access_token", side_effect=ag.SourceError("boom")), \
             mock.patch.object(ag, "fetch_tasks", side_effect=ag.SourceError("boom")):
            snap = ag.snapshot(datetime(2026, 8, 2, 12, tzinfo=timezone.utc))
        blob = json.dumps(snap)
        self.assertNotIn("rtok-SECRET", blob)
        self.assertNotIn("ttok-SECRET", blob)

    def test_window_brackets_now(self):
        now = datetime(2026, 8, 2, 12, tzinfo=timezone.utc)
        with mock.patch.dict(os.environ, self.ENV, clear=False), \
             mock.patch.object(ag, "access_token", return_value="at"), \
             mock.patch.object(ag, "fetch_events", return_value=[]), \
             mock.patch.object(ag, "fetch_tasks", return_value=[]):
            snap = ag.snapshot(now)
        self.assertEqual(now.timestamp() - snap["window"]["from"], ag.WINDOW_BACK_H * 3600)
        self.assertEqual(snap["window"]["to"] - now.timestamp(), ag.WINDOW_FWD_H * 3600)
        self.assertEqual(snap["schema"], ag.SCHEMA)


class TestEmit(unittest.TestCase):
    def test_atomic_replace_leaves_no_partial_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "latest.json")
            ag.emit({"schema": ag.SCHEMA, "events": []}, out)
            with open(out) as fh:
                self.assertEqual(json.load(fh)["schema"], ag.SCHEMA)
            self.assertFalse(os.path.exists(out + ".tmp"))


if __name__ == "__main__":
    unittest.main()


class TestBase64Secrets(unittest.TestCase):
    """The reused sops keys are SHARED WITH KESTRA, which mandates base64-encoded secret
    values — so they hold base64, not raw credentials. v1 shipped them verbatim and both
    APIs answered 401 on the wall. Pinned so it cannot regress silently."""

    def test_decodes_a_base64_secret(self):
        import base64 as b
        val = b.b64encode(b"123.apps.googleusercontent.com").decode()
        with mock.patch.dict(os.environ, {"X_B64": val}):
            self.assertEqual(ag.env_b64("X_B64"), "123.apps.googleusercontent.com")

    def test_non_base64_fails_with_a_message_that_explains_why(self):
        # A raw credential pasted into a _B64 key must not be silently used.
        with mock.patch.dict(os.environ, {"X_B64": "not base64!!"}):
            with self.assertRaises(ag.SourceError) as cm:
                ag.env_b64("X_B64")
        self.assertIn("base64", str(cm.exception))
        self.assertIn("Kestra", str(cm.exception))

    def test_a_bad_secret_degrades_that_source_only(self):
        env = {"AGENDA_GOOGLE_CLIENT_ID_B64": "not base64!!",
               "AGENDA_GOOGLE_CLIENT_SECRET_B64": "x",
               "AGENDA_CALENDAR_REFRESH_TOKEN_B64": "x",
               "AGENDA_TODOIST_TOKEN_B64": "dHRvaw=="}
        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(ag, "fetch_tasks", return_value=[{"id": "1"}]):
            snap = ag.snapshot(datetime(2026, 8, 2, 12, tzinfo=timezone.utc))
        self.assertEqual(snap["events"], [])
        self.assertEqual(len(snap["tasks"]), 1)
        self.assertTrue(any("calendar:" in d for d in snap["degraded"]))
