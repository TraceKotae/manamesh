"""Unit tests for recording-stats — no network.

Run:  python3 -m unittest discover -s hosts/msa2/recording-stats -v

Every pinned behaviour is a way this collector could lie to a wall panel:
  * the token reaching the snapshot or a `degraded` string (every acc_hub viewer)
  * a missing token/repo list reading as a quiet estate instead of a fault
  * a skipped checkpoint pipeline (`-o ci.skip` leaves records) drawn as live work
  * the act walk breaking monotonicity — a session transcribing while its ingest
    act still pulses, or `done` acts to the right of the live one
  * a dead GitLab taking the local (share/db) acts down with it
  * an ending nobody recorded drawn as one — a session still walking shipped as ended,
    GitLab's `failed` pipeline with no job in it read as a failure, a re-run's verdict
    taken from the run before it — or a real one lost behind a ten-row page
    (TestFinishedPipelines, TestEndings; needs $HUB_APP_JS, the page's own lap length)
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


# ---------------------------------------------------------------- how a session ENDED

S = "2026-10-06_abcDEF123456"                    # a session name of Craig's shape
MEET = "campaigns%2Fmeeting-minutes"
REC = "campaigns%2Fdescent-into-avernus-recordings"
CONTENT = "campaigns%2Fdescent-into-avernus"


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat().replace("+00:00", "Z")


def pl(pid, ref, status, at=None, created=None):
    """One row of GitLab's pipelines list — the columns the list really has: no
    `finished_at`, so the end is `updated_at` (ci-stats' `at`)."""
    at = NOW if at is None else at
    return {"id": pid, "ref": ref, "status": status, "sha": f"sha{pid}",
            "web_url": f"https://g/p/{pid}", "updated_at": _iso(at),
            "created_at": _iso(at - 60 if created is None else created)}


class FakeGitLab:
    """GitLab's API as collect_repo asks it, routed by URL — every answer is the shape
    measured on gitlab.manamesh.org on 2026-10-06 (19.4.1-ee)."""

    def __init__(self, pages, jobs=None, titles=None, trees=None, tips=None, fail=()):
        self.pages = pages            # {quoted project id: [list rows, newest first]}
        self.jobs = jobs or {}        # {pipeline id: [jobs]}
        self.titles = titles or {}    # {sha: commit title}
        self.trees = trees or {}      # {ref or sha: [file names in recordings/<s>/]}
        self.tips = tips or {}        # {branch: its newest commit's title}
        self.fail = set(fail)         # URL fragments that answer 500
        self.calls = []

    def count(self, fragment):
        return sum(fragment in u for u in self.calls)

    def __call__(self, url, headers, cond=None):
        import re
        import urllib.parse
        self.calls.append(url)
        if any(f in url for f in self.fail):
            raise rs.SourceError("HTTP 500: boom")
        m = re.search(r"/projects/([^/]+)/pipelines\?", url)
        if m:
            return self.pages.get(m.group(1), [])
        m = re.search(r"/pipelines/(\d+)/jobs", url)
        if m:
            return self.jobs.get(int(m.group(1)), [])
        m = re.search(r"/repository/commits/([^/?]+)$", url)
        if m:
            return {"title": self.titles.get(m.group(1), "an edit by hand")}
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        if "/repository/commits?" in url and "path" not in q:
            ref = q["ref_name"][0]
            if ref not in self.tips:
                raise rs.SourceError("HTTP 404: branch gone")
            return [{"title": self.tips[ref]}]
        if "/repository/tree?" in url and q["path"][0].startswith("recordings/"):
            ref = q["ref"][0]
            if ref not in self.trees:
                raise rs.SourceError("HTTP 404: tree gone")
            return [{"name": n, "type": "blob"} for n in self.trees[ref]]
        raise rs.SourceError("HTTP 404: none")      # the two queue dirs: empty


def collect(fake, repo=REPO_ROWS[1], prev=None, now=NOW, cond=None):
    deg: list[str] = []
    with mock.patch.object(rs, "_get_json", side_effect=fake):
        out = rs.collect_repo("https://g", repo, "tok", cond or rs.Conditional(None),
                              prev, deg, now)
    return out, deg


class TestFinishedPipelines(unittest.TestCase):
    """What collect_repo keeps of a pipeline that has finished ([[recording-finished-work]]).
    Every case is a way the wall could draw an ending that did not happen — or lose one."""

    def test_the_wire_window_outlasts_the_walls_lap(self):
        """ADR-0081's amendment: the wall owns the length (DONE_LAP_S), a producer keeps its
        finished record on the wire at least that long plus a tick. Raised on the page and
        not here, every lap would end early and nothing would red — so the two are compared
        against the page's own file, failing rather than skipping without it. A minute of
        room: this collector ticks every 55 s and hoststats relays it within its own 5."""
        import re
        path = os.environ.get("HUB_APP_JS", "")
        self.assertTrue(path and os.path.isfile(path), "HUB_APP_JS must point at app/hub/site/app.js")
        with open(path) as fh:
            m = re.search(r"^const DONE_LAP_S = (\d+) \* (\d+);", fh.read(), re.M)
        self.assertIsNotNone(m, "app.js no longer declares DONE_LAP_S as `a * b`")
        self.assertGreaterEqual(rs.FINISHED_KEEP_S, int(m.group(1)) * int(m.group(2)) + 60)
        # ...and what says how an act ended is kept at least as long as an end is shipped.
        self.assertGreaterEqual(rs.EVIDENCE_WINDOW_S, rs.FINISHED_KEEP_S)

    def test_a_running_pipeline_is_found_behind_its_own_checkpoint_rows(self):
        """Measured 2026-10-06: every checkpoint push leaves a `skipped` row NEWER than the
        pipeline that pushed it — nine for one meeting. At ten rows a page, a session with
        that many tracks pushed its own running pipeline off it and its strip would have
        left the wall mid-transcription. The page is a hundred, and the request says so."""
        self.assertGreaterEqual(rs.PIPELINES_PER_PAGE, 100)
        rows = [pl(200 + i, f"session/{S}", "skipped") for i in range(40, 0, -1)]
        rows.append(pl(100, f"session/{S}", "running", created=NOW - 900))
        fake = FakeGitLab({MEET: rows}, tips={f"session/{S}": f"transcribe({S}): track 3-c_0 [3/9]"},
                          trees={f"session/{S}": ["1-a_0.flac"]})
        out, deg = collect(fake)
        self.assertEqual([(p["id"], p["k"], p["n"]) for p in out["pipelines"]], [(100, 3, 9)])
        self.assertEqual(out["finished"], [])       # forty skipped rows are no verdict
        self.assertIn(f"per_page={rs.PIPELINES_PER_PAGE}", fake.calls[0])
        self.assertEqual(deg, [])

    def test_only_the_newest_run_of_a_session_is_its_verdict(self):
        """A re-run buries the run before it, whatever either was; a run somebody cancelled
        is a mind changed and says nothing; and a `skipped` row is not a run at all."""
        fake = FakeGitLab({MEET: [
            pl(9, f"session/{S}", "skipped", NOW - 5),
            pl(8, f"session/{S}", "success", NOW - 10),
            pl(7, f"session/{S}", "failed", NOW - 4000),            # the run before: buried
            pl(6, "session/2026-10-05_cancelled", "canceled", NOW - 20),
            pl(5, "session/2026-10-05_cancelled", "success", NOW - 3000),   # buried too
            pl(4, "session/2026-10-04_old", "success", NOW - rs.EVIDENCE_WINDOW_S - 5),
        ]}, trees={"sha8": ["1-a_0.flac"]})
        out, deg = collect(fake)
        self.assertEqual([(f["id"], f["status"]) for f in out["finished"]], [(8, "success")])
        self.assertEqual(fake.count("/jobs"), 0)    # a green needs no second look
        self.assertEqual(deg, [])

    def test_a_failed_pipeline_is_a_failure_only_when_a_job_of_it_failed(self):
        """Measured 2026-10-06: a push that publishes nothing leaves a pipeline GitLab marks
        `failed` with no job in it (#510 in meeting-minutes, `started_at` null, jobs []).
        It must never red a session, so a failed row is asked for its jobs — once."""
        fake = FakeGitLab({MEET: [pl(31, "main", "failed", NOW - 10),
                                  pl(30, "main", "failed", NOW - 20)]},
                          jobs={30: [{"name": "publish", "status": "failed"}]},
                          titles={"sha30": f"meeting: session {S} (agentic, ADR-0038)"})
        out, deg = collect(fake)
        self.assertEqual({f["id"]: f["real"] for f in out["finished"]}, {31: False, 30: True})
        self.assertEqual({f["id"]: f["session"] for f in out["finished"]}, {31: None, 30: S})
        # the next tick, the page having changed: nothing about these two rows is asked again
        again = FakeGitLab({MEET: [pl(32, "main", "skipped", NOW)] + fake.pages[MEET]})
        out2, _ = collect(again, prev=out)
        self.assertEqual({f["id"]: (f["real"], f["session"]) for f in out2["finished"]},
                         {31: (False, None), 30: (True, S)})
        self.assertEqual(again.count("/jobs") + again.count("/repository/commits/"), 0)

    def test_a_row_nobody_could_finish_reading_is_asked_again(self):
        """The jobs read fails: the row ships without a verdict (assemble draws nothing from
        it), the feed says so, and the page's ETag is forgotten — or the next tick would
        answer 304 and the row would stay unread for as long as it is on the page."""
        url = f"https://g/api/v4/projects/{MEET}/pipelines?per_page={rs.PIPELINES_PER_PAGE}"
        cond = rs.Conditional(None)
        cond.tags[url] = "stale"            # as if _get_json had just remembered it
        fake = FakeGitLab({MEET: [pl(40, f"session/{S}", "failed", NOW - 10)]}, fail=["/jobs"])
        out, deg = collect(fake, cond=cond)
        self.assertNotIn("real", out["finished"][0])
        self.assertTrue(any("#40 unread" in n for n in deg), deg)
        self.assertNotIn(url, cond.tags)
        rows = rs.assemble([], {"meetings": out}, [], REPO_ROWS, NOW)
        self.assertEqual(rows, [])          # no verdict, no ending

    def test_the_track_strips_ending_is_read_once_and_only_inside_its_lap(self):
        """The tracks of a transcription that just ended: the ones the collector listed while
        it ran, or — for one that ended while nobody watched — the folder at the pipeline's
        own commit, which outlives the branch. A failed one also says how far it got, from
        the newest commit on its branch."""
        branch = f"session/{S}"
        live = {"pipelines": [{"id": 50, "ref": branch, "tracks": ["1-a_0.flac", "2-b_0.flac"]}]}
        # seen running: nothing is read again
        fake = FakeGitLab({MEET: [pl(50, branch, "success", NOW - 10)]})
        out, _ = collect(fake, prev=live)
        self.assertEqual(out["finished"][0]["tracks"], ["1-a_0.flac", "2-b_0.flac"])
        self.assertEqual(fake.count("tree?path=recordings%2F"), 0)
        # never seen running: read at the commit, not at the branch the landing may have removed
        fake = FakeGitLab({MEET: [pl(50, branch, "success", NOW - 10)]},
                          trees={"sha50": ["raw.dat", "2-b_0.flac", "1-a_0.flac"]})
        out, deg = collect(fake)
        self.assertEqual(out["finished"][0]["tracks"], ["1-a_0.flac", "2-b_0.flac"])
        self.assertNotIn("k", out["finished"][0])
        self.assertEqual(deg, [])
        # ended longer ago than its lap can run: the tracks are nobody's business
        fake = FakeGitLab({MEET: [pl(50, branch, "success", NOW - rs.FINISHED_KEEP_S - 1)]})
        out, _ = collect(fake)
        self.assertNotIn("tracks", out["finished"][0])
        self.assertEqual(fake.count("tree?path=recordings%2F"), 0)
        # failed: how far it got
        for tip, want in ((f"transcribe({S}): track 1-a_0 [1/2]", 1),
                          (f"transcribe({S}): merged transcript (812 chars, 2 tracks)", 2),
                          (f"ingest {S}", 0)):
            fake = FakeGitLab({MEET: [pl(50, branch, "failed", NOW - 10)]},
                              jobs={50: [{"name": "transcribe", "status": "failed"}]},
                              trees={"sha50": ["1-a_0.flac", "2-b_0.flac"]}, tips={branch: tip})
            out, _ = collect(fake)
            self.assertEqual(out["finished"][0]["k"], want, tip)
        # ...and a branch that is gone: where it stopped is unread, never guessed
        fake = FakeGitLab({MEET: [pl(50, branch, "failed", NOW - 10)]},
                          jobs={50: [{"name": "land-enqueue", "status": "failed"}]},
                          trees={"sha50": ["1-a_0.flac"]})
        out, _ = collect(fake)
        self.assertIsNone(out["finished"][0]["k"])

    def test_a_split_campaigns_publish_is_read_on_its_content_repo(self):
        """Measured 2026-10-06: the -recordings twin's `main` only ever gets `skipped` rows
        — the publish of avernus and pirates runs in the CONTENT repo, which this collector
        never asked, so their publish station could not light and their end was unreadable.
        Of the content repo only `main` is read, and of what runs there only a session's
        own publish is a lane: any other push to the vault is not a recording."""
        notes = f"notes: session {S} (agentic, ADR-0038)"
        fake = FakeGitLab({
            REC: [pl(71, "main", "skipped", NOW - 400), pl(70, f"session/{S}", "success", NOW - 400)],
            CONTENT: [pl(83, "main", "running", NOW - 2), pl(82, "main", "running", NOW - 3),
                      pl(81, "main", "success", NOW - 100), pl(80, "main", "canceled", NOW - 110),
                      pl(79, "session/2026-04-12_oldtemplate", "failed", NOW - 120)]},
            titles={"sha83": notes, "sha81": notes, "sha80": notes})
        out, deg = collect(fake, repo=REPO_ROWS[0])
        self.assertEqual([(p["id"], p.get("session")) for p in out["content_pipelines"]], [(83, S)])
        self.assertEqual([(f["id"], f["status"], f["session"]) for f in out["content_finished"]],
                         [(81, "success", S), (80, "canceled", S)])
        self.assertEqual([f["id"] for f in out["finished"]], [70])
        self.assertTrue(out["pipelines_ok"])
        self.assertEqual(deg, [])
        # the two pages are two reads: one unchanged keeps what it had, the other moves on
        def half(url, headers, cond=None):
            if f"/projects/{CONTENT}/pipelines?" in url:
                raise rs.NotModified(url)
            return FakeGitLab({REC: [pl(72, f"session/{S}", "running", NOW)]},
                              tips={}, trees={})(url, headers, cond)
        with mock.patch.object(rs, "_get_json", side_effect=half):
            out2 = rs.collect_repo("https://g", REPO_ROWS[0], "tok", rs.Conditional(None),
                                   out, [], NOW)
        self.assertEqual([p["id"] for p in out2["pipelines"]], [72])
        self.assertEqual(out2["content_finished"], out["content_finished"])

    def test_a_publish_started_by_hand_is_no_sessions_own(self):
        """Measured 2026-10-06 on msa2's GitLab: #1881 on meeting-minutes (2026-10-03, source
        `api` — the site rebuilt by hand) ran on main's tip, and the tip's commit was the
        notes of a session from 2026-09-09. Read by its title it was that session's publish,
        and the session would have ended a second time three weeks late. Only a pipeline a
        PUSH started is a session's own; the other still counts in the line as one that
        published whatever main held, and its commit is not even read."""
        notes = f"meeting: session {S} (agentic, ADR-0038)"
        by_hand = dict(pl(91, "main", "success", NOW - 30), sha="tip", source="api")
        pushed = dict(pl(90, "main", "success", NOW - 5000), sha="tip", source="push")
        fake = FakeGitLab({MEET: [by_hand, pushed]}, titles={"tip": notes})
        out, deg = collect(fake)
        self.assertEqual([(f["id"], f["session"]) for f in out["finished"]], [(91, None), (90, S)])
        self.assertEqual(fake.count("/repository/commits/tip"), 1)
        self.assertEqual(deg, [])
        # ...so the session ended when its own publish did, and not again now
        self.assertEqual(rs._publish_verdict(out["finished"], S), ("done", NOW - 5000))
        self.assertEqual(rs.assemble([], {"meetings": out}, [], REPO_ROWS, NOW), [])
        # running: a hand-started publish is the repo's own row on meetings, never the
        # last session's strip — and on a content repo it is no lane at all
        running = dict(pl(92, "main", "running", NOW), sha="tip", source="web")
        out, _ = collect(FakeGitLab({MEET: [running]}, titles={"tip": notes}))
        self.assertNotIn("session", out["pipelines"][0])
        rows = rs.assemble([], {"meetings": out}, [], REPO_ROWS, NOW)
        self.assertEqual([r["session"] for r in rows], ["meetings publish"])
        out, _ = collect(FakeGitLab({CONTENT: [running]}, titles={"tip": notes}), repo=REPO_ROWS[0])
        self.assertEqual(out["content_pipelines"], [])
        # a push is a push whether the list says so or (an older GitLab) says nothing
        for src in ("push", None):
            row = dict(pl(93, "main", "running", NOW), sha="tip", source=src)
            out, _ = collect(FakeGitLab({MEET: [row]}, titles={"tip": notes}))
            self.assertEqual(out["pipelines"][0]["session"], S, src)

    def test_a_page_that_could_hide_a_running_pipeline_says_so(self):
        """A full page reaches back only so far and a transcription may run three days: when
        a hundred pipelines are younger than that, an older one still running is off the
        page. Said in `degraded` for as long as it is true — 304 ticks included — and not
        at all in an ordinary week, when a hundred rows go back far longer."""
        young = [pl(1000 - i, "main", "skipped", NOW - i, created=NOW - 3600 - i)
                 for i in range(rs.PIPELINES_PER_PAGE)]
        out, deg = collect(FakeGitLab({MEET: young}))
        self.assertEqual(len([n for n in deg if "would be unread" in n]), 1, deg)
        def unchanged(url, headers, cond=None):
            if "/pipelines?" in url:
                raise rs.NotModified(url)
            raise rs.SourceError("HTTP 404: none")
        deg = []
        with mock.patch.object(rs, "_get_json", side_effect=unchanged):
            rs.collect_repo("https://g", REPO_ROWS[1], "tok", rs.Conditional(None), out, deg, NOW)
        self.assertEqual(len([n for n in deg if "would be unread" in n]), 1, deg)
        old = [pl(1000 - i, "main", "skipped", NOW - i, created=NOW - rs.LIVE_HORIZON_S - 60 - i)
               for i in range(rs.PIPELINES_PER_PAGE)]
        self.assertEqual(collect(FakeGitLab({MEET: old}))[1], [])
        self.assertEqual(collect(FakeGitLab({MEET: young[:-1]}))[1], [])    # not full: all of them

    def test_a_snapshot_judged_by_other_code_is_not_reused(self):
        """ci-stats lost the gate's first lap to this on 2026-09-29: the code changed what a
        row means, every ETag was still remembered, every page answered 304, and the old
        code's verdicts rode on. A snapshot is reused only under its own SCHEMA — and the
        snapshot says whether every pipelines page was read, which hoststats asks before it
        calls a finished whisper job nobody's."""
        seen = []
        def fake(url, headers, cond=None):
            seen.append(bool(cond and cond.headers_for(url)))
            if "/pipelines?" in url:
                return []
            raise rs.SourceError("HTTP 404: none")
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "latest.json")
            env = {"RECORDING_REPOS": json.dumps([REPO_ROWS[1]]), "SHARE_DIR": d,
                   "OBSIDIANAI_DB": os.path.join(d, "none.db"), "GITLAB_URL": "https://g",
                   "GL_TOKEN_CAMPAIGNS": "tok", "WHISPER_STATE": os.path.join(d, "none.json"),
                   "SCAN_POKE_STATE": os.path.join(d, "none.poke")}
            for schema, sent in (("recording-stats/v1", False), (rs.SCHEMA, True)):
                with open(out, "w") as fh:
                    json.dump({"schema": schema, "repos": {}}, fh)
                with open(os.path.join(d, "etags.json"), "w") as fh:
                    json.dump({f"https://g/api/v4/projects/{MEET}/pipelines"
                               f"?per_page={rs.PIPELINES_PER_PAGE}": "etag"}, fh)
                seen.clear()
                with mock.patch.dict(os.environ, env, clear=False), \
                     mock.patch.object(rs, "_get_json", side_effect=fake):
                    snap = rs.snapshot(out, d)
                self.assertEqual(seen[0], sent, schema)
                self.assertIs(snap["pipelines_read"], True)
            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(rs, "_get_json", side_effect=rs.SourceError("HTTP 500: boom")):
                self.assertIs(rs.snapshot(out, d)["pipelines_read"], False)
            with mock.patch.dict(os.environ, dict(env, GL_TOKEN_CAMPAIGNS=""), clear=False):
                self.assertIs(rs.snapshot(out, d)["pipelines_read"], False)    # nothing was read


def fin(pid, ref, status, ago, **more):
    """A finished row as collect_repo caches it."""
    return {"id": pid, "ref": ref, "status": status, "at": NOW - ago,
            "url": f"https://g/p/{pid}", **more}


def ended(repos, verdicts=None, jobs=(), now=NOW):
    rows = rs.assemble([], repos, list(jobs), REPO_ROWS, now, verdicts=verdicts or {})
    return {r["session"]: r for r in rows}


def job_done(name, ago, st="done"):
    return {f"{S}__{name}.json": {"st": st, "at": NOW - ago, "n": int(st == "failed"), "error": ""}}


class TestEndings(unittest.TestCase):
    """How assemble says a session ENDED ([[recording-finished-work]]): the row once more,
    with `ended` and the verdict in its acts — or no row at all. Each case is the wall
    drawing an ending nobody recorded, or a failed one green."""

    NOTES = f"meeting: session {S} (agentic, ADR-0038)"

    def _meetings(self, *rows):
        return {"meetings": {"pipelines": [], "pending": [], "failed": [], "finished": list(rows)}}

    def test_a_published_session_ends_at_its_publish_with_every_station_done(self):
        repos = self._meetings(fin(1, f"session/{S}", "success", 900),
                               fin(2, "main", "success", 40, session=S))
        row = ended(repos, job_done("meeting", 50))[S]
        self.assertEqual(row["ended"], NOW - 40)        # the publish's own end, not the job's
        self.assertEqual(acts(row), dict.fromkeys(rs.ACTS, "done"))
        self.assertEqual(row["repo"], "meetings")

    def test_a_session_still_walking_is_never_also_ended(self):
        """One row per key (session 2's rule): the same closing records, and a job-file
        still pending or a job still open — the row is the walking one."""
        repos = self._meetings(fin(1, f"session/{S}", "success", 900),
                               fin(2, "main", "success", 40, session=S))
        repos["meetings"]["pending"] = [{"name": f"{S}__meeting.json", "since": NOW - 20}]
        self.assertNotIn("ended", ended(repos, job_done("meeting", 50))[S])
        repos["meetings"]["pending"] = []
        open_job = [{"session": S, "type": "recording_analysis", "status": "processing",
                     "since": NOW - 5}]
        row = ended(repos, job_done("meeting", 50), jobs=open_job)[S]
        self.assertNotIn("ended", row)
        self.assertEqual(acts(row)["notes"], "on")

    def test_an_end_older_than_the_wire_window_is_not_a_row(self):
        repos = self._meetings(fin(2, "main", "success", rs.FINISHED_KEEP_S + 1, session=S))
        self.assertEqual(ended(repos), {})
        repos = self._meetings(fin(2, "main", "success", rs.FINISHED_KEEP_S - 1, session=S))
        self.assertIn(S, ended(repos))

    def test_a_transcription_that_failed_ends_the_session_red_where_it_stopped(self):
        repos = self._meetings(fin(1, f"session/{S}", "failed", 30, real=True,
                                   tracks=["1-a_0.flac", "2-b_0.flac", "3-c_0.flac"], k=1))
        row = ended(repos)[S]
        self.assertEqual(row["ended"], NOW - 30)
        self.assertEqual(acts(row), {"cook": "done", "ingest": "done", "transcribe": "bad",
                                     "notes": "wait", "publish": "wait"})
        tr = row["acts"][2]
        self.assertEqual(tr["ended"], NOW - 30)
        self.assertEqual([(t["name"], t["st"]) for t in tr["tracks"]],
                         [("a", "done"), ("b", "bad"), ("c", "wait")])

    def test_a_failed_row_that_never_ran_or_was_never_read_ends_nothing(self):
        for more in ({"real": False}, {}):
            self.assertEqual(ended(self._meetings(fin(1, f"session/{S}", "failed", 30, **more))), {})

    def test_a_transcription_that_passed_does_not_end_the_session(self):
        """Its own last job queued the notes: the story goes on, and a tick that cannot see
        the job-file yet must not call the session done."""
        self.assertEqual(ended(self._meetings(fin(1, f"session/{S}", "success", 30))), {})

    def test_a_publish_that_failed_is_red_at_publish_and_one_with_no_job_is_not(self):
        repos = self._meetings(fin(2, "main", "failed", 40, session=S, real=True))
        row = ended(repos, job_done("meeting", 50))[S]
        self.assertEqual((acts(row)["notes"], acts(row)["publish"]), ("done", "bad"))
        self.assertEqual(row["ended"], NOW - 40)
        # GitLab's failed-with-no-job: nothing published and nothing failed — the session
        # ended at its notes, and the station nothing ran at stays unlit
        repos = self._meetings(fin(1, f"session/{S}", "success", 900),
                               fin(2, "main", "failed", 40, session=S, real=False))
        row = ended(repos, job_done("meeting", 50))[S]
        self.assertEqual((acts(row)["notes"], acts(row)["publish"]), ("done", "wait"))
        self.assertEqual(row["ended"], NOW - 50)

    def test_a_publish_the_next_push_overtook_takes_that_pipelines_verdict(self):
        """Measured 2026-09-06: six meeting notes landed in ten minutes, five publishes were
        `canceled` for the next and one ran. `main` only moves forward, so the pipeline that
        ran built all six."""
        other = "2026-10-06_zzzOTHER9999"
        rows = [fin(10, "main", "canceled", 60, session=S),
                fin(11, "main", "success", 20, session=other)]
        self.assertEqual(rs._publish_verdict(rows, S), ("done", NOW - 20))
        self.assertEqual(rs._publish_verdict(rows[:1], S), None)       # nothing ran yet
        # the FIRST that passed, whatever a later push did...
        rows += [fin(12, "main", "failed", 5, session=None, real=True)]
        self.assertEqual(rs._publish_verdict(rows, S), ("done", NOW - 20))
        # ...and with none passed, the newest that failed — never one with no job
        rows = [fin(10, "main", "failed", 60, session=S, real=True),
                fin(11, "main", "failed", 20, session=None, real=False)]
        self.assertEqual(rs._publish_verdict(rows, S), ("bad", NOW - 60))
        self.assertEqual(rs._publish_verdict(rows + [fin(12, "main", "success", 5, session=None)],
                                             S), ("done", NOW - 5))
        # a pipeline from BEFORE the session's own published none of it
        rows = [fin(9, "main", "success", 300, session=None), fin(10, "main", "canceled", 60, session=S)]
        self.assertEqual(rs._publish_verdict(rows, S), None)
        self.assertEqual(rs._publish_verdict(rows, "2026-01-01_nobody"), None)

    def test_a_campaign_ends_when_its_last_part_closes(self):
        """avernus and pirates queue an analysis job in the DM vault, which this collector
        sees only in obsidianai's queue. It often closes last — long after the notes were
        published, by a pipeline that is outside the wire window by then and still has to
        tick the publish station."""
        repos = {"avernus": {"pipelines": [], "pending": [], "failed": [],
                             "finished": [fin(1, f"session/{S}", "success", 3000)],
                             "content_finished": [fin(2, "main", "success", 1500, session=S)]}}
        verdicts = {**job_done("notes", 1510), **job_done("analysis", 25)}
        row = ended(repos, verdicts)[S]
        self.assertEqual(row["ended"], NOW - 25)
        self.assertEqual(acts(row), dict.fromkeys(rs.ACTS, "done"))
        self.assertEqual(row["repo"], "avernus")
        # the analysis FAILED: the worker's own word, red at the station it draws on
        verdicts = {**job_done("notes", 1510), **job_done("analysis", 25, st="failed")}
        row = ended(repos, verdicts)[S]
        self.assertEqual((acts(row)["notes"], acts(row)["publish"]), ("bad", "done"))

    def test_records_of_an_earlier_run_say_nothing_about_this_one(self):
        """A session is re-run under its own name. Its newest transcription failed just
        now; the notes job and the publish from last week's run are not this run's."""
        repos = self._meetings(fin(5, f"session/{S}", "failed", 30, real=True),
                               fin(2, "main", "success", 4000, session=S))
        row = ended(repos, job_done("meeting", 4010))[S]
        self.assertEqual(acts(row), {"cook": "done", "ingest": "done", "transcribe": "bad",
                                     "notes": "wait", "publish": "wait"})

    def test_an_end_with_no_repo_to_draw_it_in_is_not_drawn(self):
        """Only a closed job is left and no pipeline says where the session lived: a lane
        with no home is not drawn, rather than drawn as `rec · ?`."""
        self.assertEqual(ended({}, job_done("analysis", 25)), {})

    def test_the_transcriptions_own_end_rides_the_act_while_the_session_walks_on(self):
        repos = self._meetings(fin(1, f"session/{S}", "success", 60,
                                   tracks=["1-a_0.flac", "2-b_0.flac"]))
        repos["meetings"]["pending"] = [{"name": f"{S}__meeting.json", "since": NOW - 70}]
        row = ended(repos)[S]
        self.assertNotIn("ended", row)                  # the SESSION is still walking
        tr = row["acts"][2]
        self.assertEqual((tr["st"], tr["ended"], tr["url"]), ("done", NOW - 60, "https://g/p/1"))
        self.assertEqual([(t["file"], t["st"]) for t in tr["tracks"]],
                         [("1-a_0.flac", "done"), ("2-b_0.flac", "done")])
        # past the wire window the act is plain again
        repos["meetings"]["finished"][0]["at"] = NOW - rs.FINISHED_KEEP_S
        tr = ended(repos)[S]["acts"][2]
        self.assertEqual(tr, {"name": "transcribe", "st": "done"})
        # a run that failed AFTER its last track (the landing job): every track was decoded
        repos = self._meetings(fin(1, f"session/{S}", "failed", 30, real=True,
                                   tracks=["1-a_0.flac", "2-b_0.flac"], k=2))
        tr = ended(repos)[S]["acts"][2]
        self.assertEqual((tr["st"], [t["st"] for t in tr["tracks"]]), ("bad", ["done", "done"]))
        # where it stopped is unread: no stations are drawn rather than guessed
        repos = self._meetings(fin(1, f"session/{S}", "failed", 30, real=True,
                                   tracks=["1-a_0.flac"], k=None))
        self.assertNotIn("tracks", ended(repos)[S]["acts"][2])

    def test_a_walk_that_is_not_past_transcribe_keeps_its_act(self):
        """The session is being ingested again while its last run's pipeline is still on
        the page: the act is where the walk puts it, never an ending pasted over it."""
        repos = self._meetings(fin(1, f"session/{S}", "success", 60, tracks=["1-a_0.flac"]))
        share = [{"session": S, "channel": "Trace", "cooking": False, "since": NOW - 10,
                  "complete": True, "quiesce_at": NOW - 10}]
        rows = rs.assemble(share, repos, [], REPO_ROWS, NOW)
        self.assertEqual(rows[0]["acts"][2], {"name": "transcribe", "st": "wait"})
