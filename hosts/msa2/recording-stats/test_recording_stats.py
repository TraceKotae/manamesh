"""Unit tests for recording-stats — no network.

Run:  python3 -m unittest discover -s hosts/msa2/recording-stats -v

Every pinned behaviour is a way this collector could lie to a wall panel:
  * the token reaching the snapshot or a `degraded` string (every acc_hub viewer)
  * a missing token/repo list reading as a quiet estate instead of a fault
  * a skipped checkpoint pipeline (`-o ci.skip` leaves records) drawn as live work
  * the act walk breaking monotonicity — a session transcribing while its ingest
    act still pulses, or `done` acts to the right of the live one
  * a dead GitLab taking the local (share/db) acts down with it
"""

import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import recording_stats as rs  # noqa: E402

NOW = 1785690400

REPO_ROWS = [
    {"id": "campaigns/descent-into-avernus-recordings", "label": "avernus",
     "match": ["avernus"]},
    {"id": "campaigns/meeting-minutes", "label": "meetings", "default": True},
]


def acts(row):
    return {a["name"]: a["st"] for a in row["acts"]}


class TestAssemble(unittest.TestCase):
    def test_share_session_settles_toward_quiescence(self):
        share = [{"session": "2026-08-11_abc", "channel": "Trace", "cooking": False,
                  "since": NOW - 120, "quiesce_at": NOW + 480}]
        rows = rs.assemble(share, {}, [], REPO_ROWS, NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(acts(rows[0]),
                         {"cook": "done", "ingest": "on", "transcribe": "wait",
                          "notes": "wait", "publish": "wait"})
        self.assertEqual(rows[0]["repo"], "meetings")  # no match -> the default row
        ingest = rows[0]["acts"][1]
        self.assertEqual(ingest["eta"], NOW + 480)

    def test_channel_routing_matches_substring(self):
        share = [{"session": "2026-08-11_abc", "channel": "Descent-Avernus-Voice",
                  "cooking": False, "since": NOW, "quiesce_at": NOW + 600}]
        rows = rs.assemble(share, {}, [], REPO_ROWS, NOW)
        self.assertEqual(rows[0]["repo"], "avernus")

    def test_live_transcribe_carries_track_progress(self):
        repos = {"meetings": {"pipelines": [
            {"ref": "session/2026-08-11_abc", "status": "running", "id": 1,
             "since": NOW - 300, "k": 4, "n": 9}], "pending": [], "failed": []}}
        rows = rs.assemble([], repos, [], REPO_ROWS, NOW)
        a = acts(rows[0])
        self.assertEqual(a["transcribe"], "on")
        # monotonic: everything left of the live act is done, right is wait
        self.assertEqual(a["cook"], "done")
        self.assertEqual(a["ingest"], "done")
        self.assertEqual(a["notes"], "wait")
        tr = rows[0]["acts"][2]
        self.assertEqual((tr["k"], tr["n"]), (4, 9))

    def test_pending_file_is_notes_wait_and_processing_wins(self):
        repos = {"meetings": {"pipelines": [], "failed": [],
                              "pending": ["2026-08-11_abc__meeting.json"]}}
        rows = rs.assemble([], repos, [], REPO_ROWS, NOW)
        self.assertEqual(acts(rows[0])["notes"], "wait")
        jobs = [{"session": "2026-08-11_abc", "type": "recording_meeting",
                 "status": "processing", "since": NOW - 60}]
        rows = rs.assemble([], repos, jobs, REPO_ROWS, NOW)
        self.assertEqual(acts(rows[0])["notes"], "on")

    def test_failed_job_file_is_bad(self):
        repos = {"meetings": {"pipelines": [], "pending": [],
                              "failed": ["2026-08-11_abc__meeting.json"]}}
        rows = rs.assemble([], repos, [], REPO_ROWS, NOW)
        self.assertEqual(acts(rows[0])["notes"], "bad")

    def test_publish_without_session_match_is_its_own_row(self):
        repos = {"meetings": {"pipelines": [
            {"ref": "main", "status": "running", "id": 2, "since": NOW}],
            "pending": [], "failed": []}}
        rows = rs.assemble([], repos, [], REPO_ROWS, NOW)
        self.assertEqual(rows[0]["session"], "meetings publish")
        self.assertEqual(acts(rows[0])["publish"], "on")


class TestSources(unittest.TestCase):
    def test_skipped_pipelines_never_live(self):
        # `-o ci.skip` checkpoint pushes can leave skipped records; LIVE_PIPELINE
        # must exclude every finished status, skipped included.
        self.assertNotIn("skipped", rs.LIVE_PIPELINE)
        self.assertNotIn("success", rs.LIVE_PIPELINE)
        self.assertNotIn("failed", rs.LIVE_PIPELINE)

    def test_share_walk_reads_tmp_and_sessions(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".tmp", "rawid123"))
            sdir = os.path.join(d, "Guild", "Trace", "2026-08-11_abc")
            os.makedirs(sdir)
            with open(os.path.join(sdir, "1-alice.flac"), "w") as fh:
                fh.write("x")
            degraded = []
            rows = rs.share_sessions(d, int(time.time()), degraded)
            self.assertEqual(degraded, [])
            by = {r["session"]: r for r in rows}
            self.assertTrue(by["rawid123"]["cooking"])
            self.assertFalse(by["2026-08-11_abc"]["cooking"])
            self.assertEqual(by["2026-08-11_abc"]["channel"], "Trace")

    def test_obsidianai_db_read(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "assistant.db")
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE jobs (id TEXT, type TEXT, status TEXT, "
                        "payload TEXT, created_at TEXT, picked_up_at TEXT)")
            con.execute("INSERT INTO jobs VALUES ('j1', 'recording_meeting', "
                        "'processing', ?, '2026-08-11T22:21:00+00:00', "
                        "'2026-08-11T22:40:00+00:00')",
                        (json.dumps({"job_file":
                                     "recording-jobs/pending/2026-08-11_abc__meeting.json"}),))
            con.execute("INSERT INTO jobs VALUES ('j2', 'ask_claude', 'processing', "
                        "'{}', '2026-08-11T22:21:00+00:00', NULL)")
            con.commit()
            con.close()
            degraded = []
            jobs = rs.obsidianai_jobs(db, degraded)
            self.assertEqual(degraded, [])
            self.assertEqual(len(jobs), 1)  # ask_claude is not a recording job
            self.assertEqual(jobs[0]["session"], "2026-08-11_abc")


class TestSnapshot(unittest.TestCase):
    def test_missing_config_degrades_but_still_emits(self):
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict(os.environ, {"RECORDING_REPOS": "", "SHARE_DIR": d,
                                          "OBSIDIANAI_DB": os.path.join(d, "none.db"),
                                          "GL_TOKEN_CAMPAIGNS": ""}, clear=False):
            snap = rs.snapshot()
            self.assertEqual(snap["schema"], rs.SCHEMA)
            self.assertTrue(any("RECORDING_REPOS" in n for n in snap["degraded"]))

    def test_token_never_reaches_snapshot(self):
        token = "glpat-SUPERSECRETVALUE12345"
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict(os.environ, {
                 "RECORDING_REPOS": json.dumps(REPO_ROWS), "SHARE_DIR": d,
                 "OBSIDIANAI_DB": os.path.join(d, "none.db"),
                 "GL_TOKEN_CAMPAIGNS": token}, clear=False), \
             mock.patch.object(rs, "_get_json",
                               side_effect=rs.SourceError("HTTP 500: boom")):
            snap = rs.snapshot()
            self.assertNotIn(token, json.dumps(snap))

    def test_dead_gitlab_still_ships_local_acts(self):
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict(os.environ, {
                 "RECORDING_REPOS": json.dumps(REPO_ROWS), "SHARE_DIR": d,
                 "OBSIDIANAI_DB": os.path.join(d, "none.db"),
                 "GL_TOKEN_CAMPAIGNS": "tok"}, clear=False), \
             mock.patch.object(rs, "_get_json",
                               side_effect=rs.SourceError("HTTP 500: boom")):
            sdir = os.path.join(d, "Guild", "Trace", "2026-08-11_abc")
            os.makedirs(sdir)
            snap = rs.snapshot()
            self.assertEqual(len(snap["sessions"]), 1)
            self.assertTrue(any("pipelines" in n for n in snap["degraded"]))


if __name__ == "__main__":
    unittest.main()
