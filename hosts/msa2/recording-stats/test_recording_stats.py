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
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import recording_stats as rs  # noqa: E402

NOW = 1785690400

REPO_ROWS = [
    {"id": "campaigns/descent-into-avernus-recordings", "label": "avernus",
     "match": ["avernus"], "queue": "campaigns/descent-into-avernus"},
    {"id": "campaigns/meeting-minutes", "label": "meetings", "default": True},
]


def acts(row):
    return {a["name"]: a["st"] for a in row["acts"]}


class TestAssemble(unittest.TestCase):
    def test_ingest_glides_to_the_tick_that_collects_it(self):
        """The quiet point is when nothing happens; the timer's next fire at/after
        it is the deadline. A fire BEFORE the gate cannot collect: ship the gate and
        re-anchor once systemd schedules the following one (measured 2026-08-26:
        gate 20:53:44Z, tick 20:52:19Z, next 20:57:32Z — 'almost full' for 5 min)."""
        gate = NOW + 300
        self.assertEqual(rs.ingest_eta(gate, gate + 120), gate + 120)   # after: the tick
        self.assertEqual(rs.ingest_eta(gate, gate), gate)               # at: the tick
        self.assertEqual(rs.ingest_eta(gate, gate - 85), gate)          # before: the gate
        self.assertEqual(rs.ingest_eta(gate, None), gate)               # unknown: the gate
        share = [{"session": "2026-08-11_abc", "channel": "Trace", "cooking": False,
                  "since": NOW - 60, "complete": False, "quiesce_at": NOW + 540}]
        rows = rs.assemble(share, {}, [], REPO_ROWS, NOW, timer_next=NOW + 700)
        act = next(a for a in rows[0]["acts"] if a["name"] == "ingest")
        self.assertEqual((act["settle_at"], act["eta"]), (NOW + 540, NOW + 700))
        rows = rs.assemble(share, {}, [], REPO_ROWS, NOW, timer_next=NOW + 100)
        act = next(a for a in rows[0]["acts"] if a["name"] == "ingest")
        self.assertEqual(act["eta"], NOW + 540)
        marked = [dict(share[0], complete=True, quiesce_at=NOW - 60)]
        rows = rs.assemble(marked, {}, [], REPO_ROWS, NOW, timer_next=NOW + 700)
        act = next(a for a in rows[0]["acts"] if a["name"] == "ingest")
        self.assertEqual((act["settle_at"], act["eta"]), (NOW - 60, NOW - 60))
        # a marked cook the poke evidently missed (no ingest start since it landed,
        # grace elapsed) aims at the timer tick like any settler — the 2026-08-27
        # drill read `->13:19:01` while the 13:20:58 tick was the real collector
        old = [dict(share[0], complete=True, since=NOW - 120, quiesce_at=NOW - 120)]
        rows = rs.assemble(old, {}, [], REPO_ROWS, NOW, timer_next=NOW + 700,
                           ingest_last_start=NOW - 3600)
        act = next(a for a in rows[0]["acts"] if a["name"] == "ingest")
        self.assertEqual(act["eta"], NOW + 700)
        rows = rs.assemble(old, {}, [], REPO_ROWS, NOW, timer_next=NOW + 700,
                           ingest_last_start=NOW - 30)     # a run followed: poked
        act = next(a for a in rows[0]["acts"] if a["name"] == "ingest")
        self.assertEqual(act["eta"], NOW - 120)

    def test_ingest_timer_next_reads_list_timers_json(self):
        fake = mock.Mock(stdout='[{"next":1787810485813034,"left":1,"last":1,'
                                '"passed":1,"unit":"recording-ingest.timer",'
                                '"activates":"recording-ingest.service"}]')
        with mock.patch.object(rs.subprocess, "run", return_value=fake):
            self.assertEqual(rs.ingest_timer_next(), 1787810485)
        with mock.patch.object(rs.subprocess, "run", return_value=mock.Mock(stdout="")):
            self.assertIsNone(rs.ingest_timer_next())
        with mock.patch.object(rs.subprocess, "run", side_effect=FileNotFoundError):
            self.assertIsNone(rs.ingest_timer_next())

    def test_notes_wait_deadline_is_the_grid_only_while_the_poke_is_not_live(self):
        self.assertEqual(rs.next_grid(1787812676), 1787814000)      # 06:37Z -> 07:00Z
        self.assertEqual(rs.next_grid(1787814000), 1787817600)      # on the hour -> next
        repos = {"meetings": {"pipelines": [], "failed": [], "pending": [
            {"name": "2026-08-11_abc__meeting.json", "since": NOW - 120}]}}
        def notes(**kw):
            rows = rs.assemble([], repos, kw.pop("jobs", []), REPO_ROWS, NOW, **kw)
            return next(a for a in rows[0]["acts"] if a["name"] == "notes")
        self.assertEqual(notes(poke=None)["eta"], rs.next_grid(NOW))              # absent/stale
        self.assertEqual(notes(poke={"connected": False})["eta"], rs.next_grid(NOW))
        # live and heard: seconds away, no deadline (the file is 120 s old, inside grace)
        self.assertNotIn("eta", notes(poke={"connected": True}))
        # live but THIS poke was missed (grace elapsed, nothing heard since the landing):
        # the grid hour — the 2026-08-27 drill (muted hook) showed no deadline here
        repos["meetings"]["pending"][0]["since"] = NOW - 400
        self.assertEqual(notes(poke={"connected": True, "last_poke": NOW - 900})["eta"],
                         rs.next_grid(NOW))
        self.assertNotIn("eta", notes(poke={"connected": True, "last_poke": NOW - 300}))
        repos["meetings"]["pending"][0]["since"] = NOW - 120
        # obsidianai already holds the job: the grid is not what it waits for
        jobs = [{"session": "2026-08-11_abc", "type": "recording_meeting",
                 "status": "pending", "since": NOW - 60}]
        self.assertNotIn("eta", notes(poke=None, jobs=jobs))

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

    # -- within-track progress from whisper's job file ([[whisper-progress-marker]])

    TRACKS = ["1-dan_0.flac", "2-robin_0.flac", "3-player6_0.flac"]

    def _live(self, sess="2026-08-11_abc", k=None, n=None, tracks=None):
        p = {"ref": f"session/{sess}", "status": "running", "id": 1, "since": NOW - 300,
             "tracks": self.TRACKS if tracks is None else tracks}
        if k is not None:
            p["k"], p["n"] = k, n
        return p

    def test_whisper_job_fills_within_the_running_track(self):
        repos = {"meetings": {"pipelines": [self._live(k=1, n=3)], "pending": [],
                              "failed": []}}
        job = {"file": "2-robin_0.flac", "processed_s": 300.0, "duration_s": 1200.0,
               "started": NOW - 400}
        rows = rs.assemble([], repos, [], REPO_ROWS, NOW, job)
        tr = rows[0]["acts"][2]
        self.assertEqual((tr["k"], tr["n"], tr["p"]), (1, 3, 0.25))   # k stays an int
        self.assertEqual(tr["cur"]["file"], "2-robin_0.flac")
        self.assertEqual(tr["cur"]["since"], NOW - 400)
        self.assertNotIn("tracks", rows[0])                            # internal only

    def test_transcribe_act_walks_the_tracks_as_stations(self):
        """One station per track, named by speaker: the first k done, the (k+1)th
        lit with whisper's fraction when attributed, the rest waiting."""
        repos = {"meetings": {"pipelines": [self._live(k=1, n=3)], "pending": [],
                              "failed": []}}
        job = {"file": "2-robin_0.flac", "processed_s": 300.0, "duration_s": 1200.0}
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW, job)[0]["acts"][2]
        self.assertEqual([(t["name"], t["st"]) for t in tr["tracks"]],
                         [("dan", "done"), ("robin", "on"), ("player6", "wait")])
        self.assertEqual(tr["tracks"][1]["p"], 0.25)
        self.assertNotIn("p", tr["tracks"][0])
        # Unattributed (whisper busy with someone else's file): the lit station
        # stays lit by POSITION and simply carries no fraction.
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW,
                         {"file": "audio.wav", "processed_s": 1.0,
                          "duration_s": 9.0})[0]["acts"][2]
        self.assertEqual([t["st"] for t in tr["tracks"]], ["done", "on", "wait"])
        self.assertNotIn("p", tr["tracks"][1])
        # No checkpoint yet: the first track is the lit one. All checkpointed: none lit.
        repos["meetings"]["pipelines"] = [self._live()]
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW)[0]["acts"][2]
        self.assertEqual([t["st"] for t in tr["tracks"]], ["on", "wait", "wait"])
        repos["meetings"]["pipelines"] = [self._live(k=3, n=3)]
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW)[0]["acts"][2]
        self.assertEqual([t["st"] for t in tr["tracks"]], ["done", "done", "done"])

    def test_a_track_whisper_holds_while_waiting_for_the_card_waits(self):
        """[[gpu-work-on-the-wall]]: one job on the card at a time, and whisper may hold this
        session's track while a long render has the card. The act carries the wait's own start
        and the depth, and the lit station WAITS instead of pulsing "decoding"."""
        repos = {"meetings": {"pipelines": [self._live(k=1, n=3)], "pending": [],
                              "failed": []}}
        job = {"file": "2-robin_0.flac", "processed_s": 0.0, "duration_s": None,
               "started": NOW - 700, "waiting_for_card": True, "card_queue_ahead": 1,
               "waiting_since": NOW - 690}
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW, job)[0]["acts"][2]
        self.assertEqual((tr["cur"]["waiting_since"], tr["cur"]["ahead"]), (NOW - 690, 1))
        self.assertEqual([t["st"] for t in tr["tracks"]], ["done", "wait", "wait"])
        self.assertNotIn("p", tr)
        # The moment the turn comes, the same track lights again.
        job.update({"waiting_for_card": False, "duration_s": 1200.0, "processed_s": 60.0})
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW, job)[0]["acts"][2]
        self.assertNotIn("waiting_since", tr["cur"])
        self.assertEqual([t["st"] for t in tr["tracks"]], ["done", "on", "wait"])

    def test_speaker_parse_mirrors_dnd_worker(self):
        for f, want in (("1-player1_0.flac", "player1"),
                        ("4-player6_0.flac", "player6"),
                        ("1-player3_0.flac", "player3"),
                        ("1-player4_0.flac", "player4"),
                        ("odd.wav", "odd")):
            self.assertEqual(rs._speaker(f), want)

    def test_whisper_job_gives_n_before_the_first_checkpoint(self):
        """A single-track session never commits a checkpoint before it is done —
        the case that used to pulse "progress unknown" for its whole runtime."""
        repos = {"meetings": {"pipelines": [self._live(tracks=["1-dan_0.flac"])],
                              "pending": [], "failed": []}}
        job = {"file": "1-dan_0.flac", "processed_s": 600.0, "duration_s": 1200.0}
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW, job)[0]["acts"][2]
        self.assertEqual((tr["k"], tr["n"], tr["p"]), (0, 1, 0.5))

    def test_whisper_job_without_duration_yet_has_no_fraction(self):
        repos = {"meetings": {"pipelines": [self._live(k=1, n=3)], "pending": [],
                              "failed": []}}
        job = {"file": "2-robin_0.flac", "processed_s": 0.0, "duration_s": None}
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW, job)[0]["acts"][2]
        self.assertNotIn("p", tr)
        self.assertEqual(tr["cur"]["file"], "2-robin_0.flac")

    def test_whisper_job_ambiguous_across_sessions_is_not_attributed(self):
        """Same player names recur across campaigns: two live sessions holding the
        running filename means a guess, and a guess moves the wrong bar."""
        repos = {"meetings": {"pipelines": [self._live("2026-08-11_abc", 1, 3)],
                              "pending": [], "failed": []},
                 "avernus": {"pipelines": [self._live("2026-08-12_def", 0, 3)],
                             "pending": [], "failed": []}}
        job = {"file": "2-robin_0.flac", "processed_s": 300.0, "duration_s": 1200.0}
        rows = rs.assemble([], repos, [], REPO_ROWS, NOW, job)
        for r in rows:
            self.assertNotIn("p", r["acts"][2])
            self.assertNotIn("cur", r["acts"][2])

    def test_whisper_voice_message_never_matches_a_session(self):
        repos = {"meetings": {"pipelines": [self._live(k=1, n=3)], "pending": [],
                              "failed": []}}
        job = {"file": "audio.wav", "processed_s": 3.0, "duration_s": 9.0}
        tr = rs.assemble([], repos, [], REPO_ROWS, NOW, job)[0]["acts"][2]
        self.assertEqual((tr["k"], tr["n"]), (1, 3))
        self.assertNotIn("p", tr)

    def test_whisper_job_file_absent_stale_or_idle(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "job.json")
            deg: list[str] = []
            self.assertIsNone(rs.whisper_job(path, NOW, deg))       # absent: silent
            self.assertEqual(deg, [])
            with open(path, "w") as fh:
                json.dump({"schema": "whisper-job/v1", "updated": NOW - 5,
                           "job": None, "last": {"file": "x"}}, fh)
            self.assertIsNone(rs.whisper_job(path, NOW, deg))       # idle: silent
            self.assertEqual(deg, [])
            with open(path, "w") as fh:
                json.dump({"schema": "whisper-job/v1", "updated": NOW - 5,
                           "job": {"file": "1-dan_0.flac", "processed_s": 1.0,
                                   "duration_s": 2.0}}, fh)
            self.assertEqual(rs.whisper_job(path, NOW, deg)["file"], "1-dan_0.flac")
            with open(path, "w") as fh:
                json.dump({"schema": "whisper-job/v1",
                           "updated": NOW - rs.WHISPER_STALE_S - 1,
                           "job": {"file": "1-dan_0.flac"}}, fh)
            self.assertIsNone(rs.whisper_job(path, NOW, deg))       # stale: a note, no job
            self.assertTrue(any("stale" in n for n in deg))
            with open(path, "w") as fh:
                fh.write("{not json")
            self.assertIsNone(rs.whisper_job(path, NOW, deg))
            self.assertTrue(any("unparseable" in n for n in deg))

    def test_collect_repo_lists_a_live_session_tracks(self):
        """The tree read: audio blobs only, name-sorted (find_audio_tracks order),
        raw.dat and the checkpoint dir excluded; k/n still from the commit title."""
        def fake_get(url, headers, cond=None):
            if "/pipelines?" in url:
                return [{"ref": "session/2026-08-11_abc", "status": "running", "id": 7,
                         "sha": "s", "web_url": "u", "created_at": "2026-08-11T10:00:00Z"}]
            if "/repository/commits?" in url:
                return [{"title": "transcribe(2026-08-11_abc): track 2-robin_0 [2/3]"}]
            if "/repository/tree?" in url and "recordings" in url:
                return [{"name": "raw.dat", "type": "blob"},
                        {"name": "3-player6_0.flac", "type": "blob"},
                        {"name": "1-dan_0.FLAC", "type": "blob"},
                        {"name": "2-robin_0.flac", "type": "blob"},
                        {"name": "notes.txt", "type": "blob"},
                        {"name": "tracks", "type": "tree"}]
            raise rs.SourceError("HTTP 404: none")
        deg: list[str] = []
        with mock.patch.object(rs, "_get_json", side_effect=fake_get):
            out = rs.collect_repo("https://g", REPO_ROWS[1], "tok",
                                  rs.Conditional(None), None, deg)
        p = out["pipelines"][0]
        self.assertEqual((p["k"], p["n"]), (2, 3))
        self.assertEqual(p["tracks"], ["1-dan_0.FLAC", "2-robin_0.flac",
                                       "3-player6_0.flac"])

    def test_pending_file_is_notes_wait_and_processing_wins(self):
        repos = {"meetings": {"pipelines": [], "failed": [],
                              "pending": ["2026-08-11_abc__meeting.json"]}}
        rows = rs.assemble([], repos, [], REPO_ROWS, NOW)
        self.assertEqual(acts(rows[0])["notes"], "wait")
        # a bare name (a pre-2026-08-27 cache) has no landing time: no `since`,
        # never `now` — that restarted the wall's counter every tick
        notes = next(a for a in rows[0]["acts"] if a["name"] == "notes")
        self.assertNotIn("since", notes)
        repos["meetings"]["pending"] = [{"name": "2026-08-11_abc__meeting.json",
                                        "since": NOW - 900}]
        rows = rs.assemble([], repos, [], REPO_ROWS, NOW)
        notes = next(a for a in rows[0]["acts"] if a["name"] == "notes")
        self.assertEqual(notes["since"], NOW - 900)
        jobs = [{"session": "2026-08-11_abc", "type": "recording_meeting",
                 "status": "processing", "since": NOW - 60}]
        rows = rs.assemble([], repos, jobs, REPO_ROWS, NOW)
        self.assertEqual(acts(rows[0])["notes"], "on")

    def test_pending_queue_is_read_on_the_content_repo_with_its_landing_commit(self):
        """The split campaigns keep recording-jobs/ on the CONTENT repo (the
        -recordings twin has none — 404, measured 2026-08-27); `since` is the
        commit that landed the file, carried forward on 304."""
        seen = []

        def fake_get(url, headers, cond=None):
            seen.append(url)
            if "/pipelines?" in url:
                return []
            if "/repository/tree?" in url and "pending" in url:
                self.assertIn("campaigns%2Fdescent-into-avernus/", url)
                return [{"name": "2026-08-11_abc__notes.json", "type": "blob"}]
            if "/repository/commits?path=" in url:
                self.assertIn("campaigns%2Fdescent-into-avernus/", url)
                self.assertIn("recording-jobs%2Fpending%2F2026-08-11_abc__notes.json", url)
                return [{"committed_date": "2026-08-11T10:00:00Z"}]
            raise rs.SourceError("HTTP 404: none")
        deg: list[str] = []
        with mock.patch.object(rs, "_get_json", side_effect=fake_get):
            out = rs.collect_repo("https://g", REPO_ROWS[0], "tok",
                                  rs.Conditional(None), None, deg)
        self.assertEqual(out["pending"], [{"name": "2026-08-11_abc__notes.json",
                                           "since": rs._epoch("2026-08-11T10:00:00Z")}])
        self.assertFalse(any("descent-into-avernus-recordings/repository/tree" in u
                             and "recording-jobs" in u for u in seen))
        # 304 on the commits read carries the known landing time forward
        def fake_304(url, headers, cond=None):
            if "/pipelines?" in url:
                return []
            if "/repository/tree?" in url and "pending" in url:
                return [{"name": "2026-08-11_abc__notes.json", "type": "blob"}]
            raise rs.NotModified(url)
        with mock.patch.object(rs, "_get_json", side_effect=fake_304):
            out2 = rs.collect_repo("https://g", REPO_ROWS[0], "tok",
                                   rs.Conditional(None), out, deg)
        self.assertEqual(out2["pending"][0]["since"], rs._epoch("2026-08-11T10:00:00Z"))
        self.assertEqual(deg, [])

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


class TestPokeDeadMan(unittest.TestCase):
    """The enqueue poke chain ([[recording-pipeline-pokes]]) has three legs that fail
    quietly behind the hourly fallback; every state the collector can read must
    become a named note, and every state it cannot read must become NO verdict."""

    def _state(self, d, **kw):
        body = {"schema": "scan-poke/v1", "updated": NOW - 30, "connected": True,
                "connected_since": NOW - 3600, "last_poke": None, "pokes": 0,
                "failures": 0, "last_error": None}
        body.update(kw)
        p = os.path.join(d, "poke.json")
        with open(p, "w") as fh:
            json.dump(body, fh)
        return p

    def test_poke_state_absent_stale_down_connected(self):
        with tempfile.TemporaryDirectory() as d:
            deg: list[str] = []
            self.assertIsNone(rs.scan_poke(os.path.join(d, "none.json"), NOW, deg))
            self.assertEqual(deg, [])                       # not deployed: silent
            p = self._state(d, updated=NOW - 700)
            self.assertIsNone(rs.scan_poke(p, NOW, deg))
            self.assertTrue(any("stale" in n for n in deg))  # thread dead: a note, no dict
            deg.clear()
            p = self._state(d, connected=False, last_error="ConnectionError: refused")
            st = rs.scan_poke(p, NOW, deg)
            self.assertFalse(st["connected"])
            self.assertTrue(any("subscriber down" in n and "refused" in n for n in deg))
            deg.clear()
            p = self._state(d)
            self.assertTrue(rs.scan_poke(p, NOW, deg)["connected"])
            self.assertEqual(deg, [])
            with open(p, "w") as fh:
                fh.write("{nope")
            rs.scan_poke(p, NOW, deg)
            self.assertTrue(any("unparseable" in n for n in deg))

    def test_miss_is_named_only_after_grace_only_when_uncollected(self):
        pend = lambda since: {"avernus": {"pipelines": [], "failed": [], "pending": [
            {"name": "2026-08-11_abc__notes.json", "since": since}]}}
        connected = {"connected": True, "last_poke": None}
        # fresh: inside the grace window, nothing to say yet
        self.assertEqual(rs.poke_misses(pend(NOW - 60), [], connected, NOW), [])
        # old and nothing heard: the hook -> ntfy -> subscriber leg dropped it
        notes = rs.poke_misses(pend(NOW - 600), [], connected, NOW)
        self.assertEqual(len(notes), 1)
        self.assertIn("MISSED", notes[0])
        self.assertIn("2026-08-11_abc__notes.json", notes[0])
        self.assertIn("hourly scan", notes[0])
        # old, a poke arrived AFTER the landing, still no job: the scan itself failed
        heard = {"connected": True, "last_poke": NOW - 500}
        notes = rs.poke_misses(pend(NOW - 600), [], heard, NOW)
        self.assertIn("still not enqueued", notes[0])
        self.assertNotIn("MISSED", notes[0])
        # a poke that predates the landing is not this file's poke
        stale_poke = {"connected": True, "last_poke": NOW - 700}
        self.assertIn("MISSED", rs.poke_misses(pend(NOW - 600), [], stale_poke, NOW)[0])
        # collected: a queue job exists for the session -> no verdict, whoever noticed
        jobs = [{"session": "2026-08-11_abc", "type": "recording_notes",
                 "status": "pending", "since": NOW - 550}]
        self.assertEqual(rs.poke_misses(pend(NOW - 600), jobs, connected, NOW), [])
        # landing time unknown (a bare name / a failed commits read): no verdict
        self.assertEqual(rs.poke_misses(pend(None), [], connected, NOW), [])
        # subscriber down or absent: scan_poke already said so; no second accusation
        self.assertEqual(rs.poke_misses(pend(NOW - 600), [], {"connected": False}, NOW), [])
        self.assertEqual(rs.poke_misses(pend(NOW - 600), [], None, NOW), [])

    def test_complete_marker_makes_the_deadline_the_landing(self):
        with tempfile.TemporaryDirectory() as d:
            a = os.path.join(d, "Guild", "Trace", "2026-08-11_cooked")
            b = os.path.join(d, "Guild", "Trace", "2026-08-11_manual")
            os.makedirs(a); os.makedirs(b)
            open(os.path.join(a, ".complete"), "w").close()
            deg: list[str] = []
            rows = {r["session"]: r for r in rs.share_sessions(d, NOW, deg)}
            self.assertTrue(rows["2026-08-11_cooked"]["complete"])
            self.assertEqual(rows["2026-08-11_cooked"]["quiesce_at"],
                             rows["2026-08-11_cooked"]["since"])
            self.assertFalse(rows["2026-08-11_manual"]["complete"])
            self.assertEqual(rows["2026-08-11_manual"]["quiesce_at"],
                             rows["2026-08-11_manual"]["since"] + rs.QUIESCE_S)

    def test_ingest_miss_only_for_marked_old_folders_no_run_followed(self):
        cooked = {"session": "2026-08-11_abc", "channel": "Trace", "cooking": False,
                  "since": NOW - 600, "complete": True, "quiesce_at": NOW - 600}
        manual = dict(cooked, session="2026-08-11_man", complete=False)
        fresh = dict(cooked, session="2026-08-11_new", since=NOW - 30)
        share = [cooked, manual, fresh]
        # no run since the cook: the watch never fired
        notes = rs.ingest_misses(share, NOW - 3600, False, NOW)
        self.assertEqual(len(notes), 1)
        self.assertIn("MISSED for 2026-08-11_abc", notes[0])
        # a run AFTER the cook: not a poke miss (the lingering folder is the
        # stuck-state alarm the ingest already has)
        self.assertEqual(rs.ingest_misses(share, NOW - 300, False, NOW), [])
        # running now, or could not ask systemd: no verdict
        self.assertEqual(rs.ingest_misses(share, NOW - 3600, True, NOW), [])
        self.assertEqual(rs.ingest_misses(share, None, False, NOW), [])

    def test_ingest_unit_state_parses_unix_stamps_and_survives_no_systemctl(self):
        fake = mock.Mock(stdout="ExecMainStartTimestamp=@1787812680\nActiveState=inactive\n")
        with mock.patch.object(rs.subprocess, "run", return_value=fake):
            self.assertEqual(rs.ingest_unit_state(), (1787812680, False))
        fake = mock.Mock(stdout="ExecMainStartTimestamp=\nActiveState=active\n")
        with mock.patch.object(rs.subprocess, "run", return_value=fake):
            self.assertEqual(rs.ingest_unit_state(), (None, True))
        with mock.patch.object(rs.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(rs.ingest_unit_state(), (None, False))

    def test_snapshot_carries_the_dead_man_note(self):
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict(os.environ, {
                 "RECORDING_REPOS": json.dumps(REPO_ROWS), "SHARE_DIR": d,
                 "OBSIDIANAI_DB": os.path.join(d, "none.db"),
                 "SCAN_POKE_STATE": self._state(d, updated=int(time.time())),
                 "GL_TOKEN_CAMPAIGNS": "tok"}, clear=False):
            def fake_get(url, headers, cond=None):
                if "/pipelines?" in url:
                    return []
                if "/repository/tree?" in url and "pending" in url \
                        and "descent-into-avernus/" in url:
                    return [{"name": "2026-08-11_abc__notes.json", "type": "blob"}]
                if "/repository/commits?path=" in url:
                    return [{"committed_date": datetime.fromtimestamp(
                        time.time() - 900, timezone.utc).isoformat()}]
                raise rs.SourceError("HTTP 404: none")
            with mock.patch.object(rs, "_get_json", side_effect=fake_get):
                snap = rs.snapshot()
            self.assertTrue(any("enqueue poke MISSED" in n for n in snap["degraded"]),
                            snap["degraded"])
            self.assertEqual(acts(snap["sessions"][0])["notes"], "wait")


if __name__ == "__main__":
    unittest.main()


class TestJobVerdicts(unittest.TestCase):
    """[[recording-stats-job-errors]]: a pending job-file whose last job FAILED or
    no-op'd is named as such — on the strip (`last`) and in the degraded note — never
    "still not enqueued — scan failing?" (2026-09-06: four sessions, an hour, the
    errors thirty seconds old in obsidianai's jobs table)."""

    def _db(self, d):
        db = os.path.join(d, "assistant.db")
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE jobs (id TEXT, type TEXT, status TEXT, payload TEXT, "
                    "error TEXT, result TEXT, created_at TEXT, picked_up_at TEXT, "
                    "completed_at TEXT)")
        pf = json.dumps({"job_file": "recording-jobs/pending/2026-09-06_bPH4__meeting.json"})
        nf = json.dumps({"job_file": "recording-jobs/pending/2026-09-06_oaR4__meeting.json"})
        rows = [
            ("f1", "recording_meeting", "failed", pf,
             "Traceback...\nRuntimeError: recording agent for session 2026-09-06_bPH4 wrote outside",
             None, "2026-09-06T21:07:25+00:00", None, "2026-09-06T21:07:50+00:00"),
            ("f2", "recording_meeting", "failed", pf,
             "RuntimeError: recording agent for session 2026-09-06_bPH4 wrote outside ('vault',)",
             None, "2026-09-06T21:09:37+00:00", None, "2026-09-06T21:10:03+00:00"),
            ("n1", "recording_meeting", "done", nf, None,
             json.dumps({"status": "already_done", "session": "2026-09-06_oaR4"}),
             "2026-09-06T21:09:37+00:00", None, "2026-09-06T21:10:36+00:00"),
            ("old", "recording_meeting", "failed", pf, "ancient", None,
             "2026-08-01T00:00:00+00:00", None, "2026-08-01T00:00:30+00:00"),
            ("x", "ask_claude", "failed", "{}", "not a recording job", None,
             "2026-09-06T21:00:00+00:00", None, "2026-09-06T21:00:01+00:00"),
        ]
        con.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)", rows)
        con.commit()
        con.close()
        return db

    def test_verdicts_newest_per_file_with_failure_count(self):
        now = int(datetime(2026, 9, 6, 21, 20, tzinfo=timezone.utc).timestamp())
        with tempfile.TemporaryDirectory() as d:
            degraded = []
            v = rs.obsidianai_verdicts(self._db(d), now, degraded)
        self.assertEqual(degraded, [])
        self.assertEqual(set(v), {"2026-09-06_bPH4__meeting.json", "2026-09-06_oaR4__meeting.json"})
        f = v["2026-09-06_bPH4__meeting.json"]
        self.assertEqual((f["st"], f["n"]), ("failed", 2))       # the old one is outside the window
        self.assertEqual(f["at"], rs._epoch("2026-09-06T21:10:03+00:00"))
        self.assertIn("wrote outside", f["error"])
        self.assertNotIn("Traceback", f["error"])                 # the last line, not the dump
        n = v["2026-09-06_oaR4__meeting.json"]
        self.assertEqual((n["st"], n["n"]), ("noop", 0))

    def test_absent_db_is_silent_and_unreadable_is_degraded(self):
        degraded = []
        self.assertEqual(rs.obsidianai_verdicts("/nonexistent/x.db", NOW, degraded), {})
        self.assertEqual(degraded, [])
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "assistant.db")
            with open(bad, "w") as fh:
                fh.write("not a database")
            self.assertEqual(rs.obsidianai_verdicts(bad, NOW, degraded), {})
        self.assertTrue(any("verdicts unreadable" in x for x in degraded))

    def _repos(self, since):
        return {"meetings": {"pipelines": [], "failed": [],
                             "pending": [{"name": "2026-09-06_bPH4__meeting.json", "since": since}]}}

    def test_notes_act_carries_the_last_verdict(self):
        landed = NOW - 3600
        verdicts = {"2026-09-06_bPH4__meeting.json":
                    {"st": "failed", "at": landed + 30, "n": 3, "error": "wrote outside ('vault',)"}}
        poke = {"connected": True, "last_poke": landed + 1}
        rows = rs.assemble([], self._repos(landed), [], REPO_ROWS, NOW, None, poke, None, None,
                           verdicts=verdicts)
        act = next(a for a in rows[0]["acts"] if a["name"] == "notes")
        self.assertEqual(act["st"], "wait")                       # parked, the strip's shape
        self.assertEqual(act["last"], {"st": "failed", "at": landed + 30, "n": 3,
                                       "error": "wrote outside ('vault',)"})

    def test_a_verdict_older_than_the_landing_is_not_this_files(self):
        landed = NOW - 600
        verdicts = {"2026-09-06_bPH4__meeting.json":
                    {"st": "failed", "at": landed - 30, "n": 1, "error": "old"}}
        rows = rs.assemble([], self._repos(landed), [], REPO_ROWS, NOW, None,
                           {"connected": True, "last_poke": landed + 1}, None, None,
                           verdicts=verdicts)
        act = next(a for a in rows[0]["acts"] if a["name"] == "notes")
        self.assertNotIn("last", act)

    def test_poke_note_names_the_job_not_the_scanner(self):
        landed = NOW - 3600
        poke = {"connected": True, "last_poke": landed + 1}
        failed = {"2026-09-06_bPH4__meeting.json":
                  {"st": "failed", "at": landed + 30, "n": 3, "error": "wrote outside ('vault',)"}}
        notes = rs.poke_misses(self._repos(landed), [], poke, NOW, failed)
        self.assertEqual(len(notes), 1)
        self.assertIn("job failed x3", notes[0])
        self.assertIn("wrote outside", notes[0])
        self.assertNotIn("scan failing", notes[0])
        noop = {"2026-09-06_bPH4__meeting.json": {"st": "noop", "at": landed + 30, "n": 0, "error": ""}}
        notes = rs.poke_misses(self._repos(landed), [], poke, NOW, noop)
        self.assertIn("no-op", notes[0])
        # no verdict at all: the old wording stands (the scanner really is the suspect)
        notes = rs.poke_misses(self._repos(landed), [], poke, NOW, {})
        self.assertIn("scan failing", notes[0])
