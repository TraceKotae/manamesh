#!/usr/bin/env python3
"""checks.craig-exporter (app/craig/exporter/check.nix): app/craig/exporter/export-recordings.sh,
run one sweep at a time on the image's own tools (app/craig/exporter/tools.nix), against a
stand-in for kitchen — Craig v3's cook — and a stand-in psql. Every way a recording can go is
fired here once: archived; a job of ours gone on with; the raw files gone; kitchen away, refusing,
starting; a cook failing until it is given up; a cook cancelled, forgotten, past its ceiling; a
zip that is missing or does not read back; a share that will not take the unpacking; a stop in
the middle of a wait; a recording Craig cut short, cooked from its raw files; what is owed, in
owed.txt, for every reason it can be owed and every way it stops being owed; and the two hand
acts, retry and give-up.

The stand-in answers the way kitchen's routes answer in the pinned build (a5a6de69:
apps/kitchen/src/index.ts, packages/types/src/kitchen.d.ts): JobJSON bodies; 400 {"error": …}
for a job it does not know or a request it refuses; 404 for a recording it holds no .ogg.info
for; a DELETE that removes the job's cooked file. A bump of the image that changes those files
changes this stand-in in the same change (app/craig/image.nix, TO BUMP BY HAND).

Run: EXPORTER=<the script> EXPORTER_PATH=<PATH of its tools> python3 exporter_test.py
"""

import http.server
import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

EXPORTER = os.environ["EXPORTER"]
TOOLS_PATH = os.environ["EXPORTER_PATH"]

REC = "AbCdEf123456"  # Craig's ids: 12 of [0-9A-Za-z]
DATE = "2026-11-21"
TRACKS = {"1-player1.flac": b"fLaC-one", "2-player6.flac": b"fLaC-two",
          "info.txt": b"Recording AbCdEf123456\r\n", "raw.dat": b"OggS-raw"}

PSQL = """#!/bin/bash
# stand-in psql: records how it was asked, answers the rows the test wrote (or fails like psql)
printf '%s\\n' "$*" >> "$PSQL_ARGS_LOG"
if [ -n "${PSQL_FAIL:-}" ]; then
  echo 'psql: error: connection to server at "127.0.0.1", port 5432 failed: Connection refused' >&2
  exit 2
fi
cat "$PSQL_ROWS"
"""


class Kitchen:
    """kitchen's job API as the pinned build answers it, driven per test."""

    def __init__(self, cooked: Path):
        self.cooked = cooked
        self.requests = []          # (method, path, body or None)
        self.jobs = {}              # job id -> JobJSON (+ "_walk": statuses still to come)
        self.n = 0
        self.walk = ["running", "complete"]   # what a NEW job's polls see, one status per GET
        self.fail_reason = "Error: Command failed: cook exited 1"
        self.write_zip = "good"     # "good" | "corrupt" | "none" | "conflicting" — on complete
        self.output_name = None     # overrides outputFileName when set
        self.post_answer = None     # (code, body) instead of creating a job
        self.list_answer = None     # (code, body) instead of GET /recordings/<id>'s list
        self.poll_answer = None     # (code, body) instead of GET /jobs/<job>'s answer
        self.lock = threading.Lock()
        kitchen = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _send(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _route(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                body = json.loads(raw) if raw else None
                with kitchen.lock:
                    kitchen.requests.append((self.command, self.path, body))
                    code, answer = kitchen.answer(self.command, self.path, body)
                self._send(code, answer)

            do_GET = do_POST = do_DELETE = _route

            def log_message(self, *_args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    @staticmethod
    def public(job):
        return {k: v for k, v in job.items() if not k.startswith("_")}

    def add_job(self, rec, from_="exporter", walk=("running", "complete"), status="running"):
        self.n += 1
        jid = f"seededJob_{self.n:04d}-x"
        self.jobs[jid] = self.job_json(jid, rec, from_, status)
        self.jobs[jid]["_walk"] = list(walk)
        return jid

    def job_json(self, jid, rec, from_, status):
        return {"id": jid, "from": from_, "recordingId": rec, "continued": False,
                "createdAt": f"2026-11-21T12:00:{self.n:02d}.000Z",
                "outputFile": f"/data/output/{jid}.flac.zip", "outputFileName": f"{jid}.flac.zip",
                "type": "recording", "status": status, "state": {}, "outputData": {},
                "options": {"format": "flac", "container": "zip", "dynaudnorm": True}}

    def cooked_file(self, job):
        return self.cooked / job["outputFileName"]

    def complete(self, job):
        job["status"] = "complete"
        if self.output_name is not None:
            job["outputFileName"] = self.output_name
            return
        path = self.cooked_file(job)
        if self.write_zip == "good":
            with zipfile.ZipFile(path, "w") as z:
                for name, data in TRACKS.items():
                    z.writestr(name, data)
        elif self.write_zip == "conflicting":
            # reads back fine (-t), yet cannot be unpacked: `a` is a file and then a folder
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("a", b"file")
                z.writestr("a/b", b"inside")
        elif self.write_zip == "corrupt":
            path.write_bytes(b"PK\x03\x04 this is no zip at all")

    def answer(self, method, path, body):
        parts = path.strip("/").split("/")
        if method == "GET" and len(parts) == 2 and parts[0] == "recordings":
            if self.list_answer:
                return self.list_answer
            return 200, {"jobs": [self.public(j) for j in self.jobs.values() if j["recordingId"] == parts[1]]}
        if method == "POST" and parts == ["jobs"]:
            if self.post_answer:
                return self.post_answer
            self.n += 1
            jid = f"exporterJob_{self.n:04d}-x"
            job = self.job_json(jid, body["id"], body.get("from"), "running")
            job["_walk"] = list(self.walk)
            self.jobs[jid] = job
            return 200, self.public(job)
        if len(parts) == 2 and parts[0] == "jobs":
            job = self.jobs.get(parts[1])
            if job is None:
                return 400, {"error": "Job not found"}
            if method == "GET":
                if self.poll_answer:
                    return self.poll_answer
                if job["_walk"]:
                    status = job["_walk"].pop(0)
                    if status == "complete":
                        self.complete(job)
                    else:
                        job["status"] = status
                        if status == "error":
                            job["failReason"] = self.fail_reason
                        elif status == "cancelled":
                            job["failReason"] = "SERVICE_RESTARTING"
                return 200, self.public(job)
            if method == "DELETE":
                if "/" not in job["outputFileName"]:  # never a path a test made hostile
                    self.cooked_file(job).unlink(missing_ok=True)  # kitchen's cleanup(true)
                del self.jobs[parts[1]]
                return 200, self.public(job)
        return 404, {"message": f"Route {method}:{path} not found", "error": "Not Found", "statusCode": 404}


class ExporterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.rec = self.tmp / "rec"
        self.cooked = self.tmp / "cooked"
        self.share = self.tmp / "share"
        self.state = self.tmp / "state"
        self.bin = self.tmp / "bin"
        for d in (self.rec, self.cooked, self.share / "craig", self.state, self.bin):
            d.mkdir(parents=True)
        psql = self.bin / "psql"
        # the tools' own bash: neither NixOS nor the build sandbox has a /bin/bash
        psql.write_text(PSQL.replace("#!/bin/bash", f"#!{shutil.which('bash', path=TOOLS_PATH)}", 1))
        psql.chmod(0o755)
        self.rows_file = self.tmp / "rows"
        self.kitchen = Kitchen(self.cooked)
        self.log = ""

    def tearDown(self):
        self.kitchen.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- helpers ----
    def recording(self, rec=REC, guild="Dungeon Crew", channel="Trace"):
        (self.rec / f"{rec}.ogg.info").write_text(json.dumps({
            "format": 1, "key": "kEy123", "delete": "dEl456", "guild": guild,
            "guildExtra": {"name": guild, "id": "111", "icon": None},
            "channel": channel, "channelExtra": {"name": channel, "id": "222", "type": 2},
            "startTime": "2026-11-21T18:00:00.000Z", "expiresAfter": 168, "features": {}}))

    def env(self, **extra):
        env = {
            "PATH": f"{self.bin}:{TOOLS_PATH}", "HOME": str(self.tmp), "TZ": "UTC",
            "SHARE_DIR": str(self.share), "REC_DIR": str(self.rec), "COOKED_DIR": str(self.cooked),
            "STATE_DIR": str(self.state), "KITCHEN_URL": self.kitchen.url,
            "MAX_SWEEPS": "1", "POLL_INTERVAL": "0", "COOK_POLL_SECONDS": "0", "COOK_POLL_TRIES": "20",
            "PSQL_ROWS": str(self.rows_file), "PSQL_ARGS_LOG": str(self.tmp / "psql-args"),
        }
        env.update(extra)
        return env

    @staticmethod
    def row(rec, date=DATE, settled="t", overdue="f", live="t", errored="f"):
        """One row as the sweep's query prints it: id|ended day|settled|owed|unexpired|errored."""
        return f"{rec}|{date}|{settled}|{overdue}|{live}|{errored}\n"

    def sweep(self, rows=((REC, DATE),), **extra):
        self.rows_file.write_text("".join(self.row(*r) for r in rows))
        env = self.env(**extra)
        bash = shutil.which("bash", path=env["PATH"])
        p = subprocess.run([bash, EXPORTER], env=env, capture_output=True, text=True, timeout=120)
        self.log = p.stdout + p.stderr
        self.assertEqual(p.returncode, 0, self.log)
        return self.log

    def state_lines(self):
        return (self.state / "exported.txt").read_text().splitlines()

    def failure_lines(self):
        return (self.state / "cook-failures.txt").read_text().splitlines()

    def target(self, rec=REC, guild="Dungeon Crew", channel="Trace"):
        return self.share / "craig" / guild / channel / f"{DATE}_{rec}"

    def calls(self, method=None):
        return [(m, p) for m, p, _ in self.kitchen.requests if method is None or m == method]

    def assert_archived(self, rec=REC, **names):
        t = self.target(rec, **names)
        self.assertTrue(t.is_dir(), self.log)
        self.assertEqual(sorted(p.name for p in t.iterdir()), sorted([*TRACKS, ".complete"]), self.log)
        for name, data in TRACKS.items():
            self.assertEqual((t / name).read_bytes(), data)
        self.assertFalse((self.share / ".tmp" / rec).exists(), "the tmpdir stayed behind")
        self.assertIn(rec, self.state_lines())
        self.assertEqual((self.share / "craig" / ".poke").read_text().strip(),
                         str(t.relative_to(self.share)))

    def assert_untouched(self, rec=REC):
        self.assertFalse(self.target(rec).exists(), self.log)
        self.assertNotIn(rec, [l.split()[0] for l in self.state_lines() if l.strip()], self.log)

    # ---- the way that should be the usual one ----
    def test_archived(self):
        self.recording()
        self.sweep()
        self.assert_archived()
        posts = [b for m, p, b in self.kitchen.requests if m == "POST"]
        self.assertEqual(posts, [{"id": REC, "jobType": "recording", "from": "exporter",
                                  "options": {"format": "flac", "container": "zip", "dynaudnorm": True}}])
        (jid,) = [p.split("/")[2] for m, p in self.calls("DELETE")]
        self.assertTrue(jid.startswith("exporterJob_"))
        self.assertEqual(self.kitchen.jobs, {}, "the job was not dropped after the archive took it")
        self.assertEqual(list(self.cooked.iterdir()), [], "the cooked zip stayed in kitchen's output/")
        self.assertIn(f"[{REC}] archived -> craig/Dungeon Crew/Trace/{DATE}_{REC}", self.log)

    def test_the_sweep_asks_for_what_it_reads_and_no_key(self):
        self.recording()
        self.sweep()
        query = (self.tmp / "psql-args").read_text()
        for needle in ('FROM "Recording"', '"endedAt" < NOW() - INTERVAL \'2 minutes\'',
                       '"endedAt" < NOW() - INTERVAL \'120 minutes\'', '"expiresAt" > NOW()',
                       '"errored"', 'ORDER BY "endedAt" ASC NULLS LAST'):
            self.assertIn(needle, query)
        self.assertNotIn("WHERE", query, "what is owed reads every row, expired or not")
        self.assertNotIn("accessKey", query, "v3's exporter needs no access key")

    def test_names_become_safe_path_parts(self):
        self.recording(guild=".D&D / Table ", channel="  pirate deck  ")
        self.sweep()
        self.assert_archived(guild="D_D _ Table", channel="pirate deck")

    # ---- a job kitchen already holds ----
    def test_goes_on_with_its_own_job_and_leaves_the_page_alone(self):
        self.recording()
        page = self.kitchen.add_job(REC, from_="download-page", walk=["running"])
        ours = self.kitchen.add_job(REC, from_="exporter", walk=["complete"])
        self.sweep()
        self.assert_archived()
        self.assertEqual(self.calls("POST"), [], "a second cook was started beside our own")
        self.assertEqual(self.calls("DELETE"), [("DELETE", f"/jobs/{ours}")])
        self.assertIn(page, self.kitchen.jobs, "the page's job was touched")
        self.assertIn(f"going on with kitchen's job {ours}", self.log)

    def test_a_failed_job_of_ours_is_not_gone_on_with(self):
        self.recording()
        self.kitchen.add_job(REC, from_="exporter", walk=[], status="error")
        self.sweep()
        self.assert_archived()
        self.assertEqual(len(self.calls("POST")), 1)

    # ---- nothing to cook ----
    def test_rec_files_gone(self):
        self.sweep()
        self.assertIn(f"{REC} # rec files missing", self.state_lines())
        self.assertEqual(self.kitchen.requests, [])

    def test_target_exists(self):
        self.recording()
        self.target().mkdir(parents=True)
        self.sweep()
        self.assertIn(REC, self.state_lines())
        self.assertEqual(self.kitchen.requests, [])

    def test_marked_ids_are_skipped(self):
        self.recording()
        (self.state / "exported.txt").write_text(f"{REC} # rec files missing\n")
        self.sweep()
        self.assertEqual(self.kitchen.requests, [])
        self.assertEqual(self.state_lines(), [f"{REC} # rec files missing"])

    def test_malformed_id(self):
        bad = "../etc.passwd"
        self.sweep(rows=((bad, DATE),))
        self.sweep(rows=((bad, DATE),))
        self.assertEqual(self.state_lines(), [f"{bad} # malformed id"], "marked once, then skipped")
        self.assertEqual(self.kitchen.requests, [])

    def test_one_bad_recording_does_not_stop_the_sweep(self):
        other = "Zz9Yy8Xx7Ww6"
        self.recording()
        self.sweep(rows=((other, DATE), (REC, DATE)))
        self.assertIn(f"{other} # rec files missing", self.state_lines())
        self.assert_archived()

    def test_psql_fails(self):
        self.sweep(PSQL_FAIL="1")
        self.assertIn("psql sweep failed", self.log)
        self.assertEqual(self.kitchen.requests, [])

    # ---- kitchen away or refusing ----
    def test_kitchen_unreachable(self):
        self.recording()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            closed = f"http://127.0.0.1:{s.getsockname()[1]}"
        self.sweep(KITCHEN_URL=closed)
        self.assertIn("kitchen unreachable (transient)", self.log)
        self.assert_untouched()

    def test_kitchen_job_list_fails(self):
        self.recording()
        self.kitchen.list_answer = (500, {"error": "Internal Server Error"})
        self.sweep()
        self.assertIn("kitchen's job list HTTP 500", self.log)
        self.assert_untouched()

    def test_kitchen_has_no_such_recording(self):
        self.recording()
        self.kitchen.post_answer = (404, {"error": "Non-existant recording"})
        self.sweep()
        self.assertIn(f"{REC} # rec files missing (kitchen)", self.state_lines())

    def test_kitchen_starting(self):
        self.recording()
        self.kitchen.post_answer = (400, {"error": "NOT_ACCEPTING_NEW_JOBS"})
        self.sweep()
        self.assertIn("kitchen is starting or stopping (transient)", self.log)
        self.assert_untouched()

    def test_kitchen_refuses_the_request(self):
        self.recording()
        self.kitchen.post_answer = (400, {"error": "Invalid recording ID"})
        self.sweep()
        self.assertIn(f"{REC} # cook refused: Invalid recording ID", self.state_lines())

    def test_kitchen_400_otherwise(self):
        self.recording()
        self.kitchen.post_answer = (400, {"error": "ENOSPC: no space left on device"})
        self.sweep()
        self.assertIn("kitchen HTTP 400", self.log)
        self.assert_untouched()

    def test_kitchen_5xx(self):
        self.recording()
        self.kitchen.post_answer = (502, {"error": "Bad Gateway"})
        self.sweep()
        self.assertIn("kitchen HTTP 502", self.log)
        self.assert_untouched()

    def test_kitchen_names_no_job(self):
        self.recording()
        self.kitchen.post_answer = (200, {"status": "running"})
        self.sweep()
        self.assertIn("named no job", self.log)
        self.assert_untouched()

    # ---- a cook that does not come out ----
    def test_cook_error_is_counted(self):
        self.recording()
        self.kitchen.walk = ["running", "error"]
        self.sweep()
        self.assertIn("cook failed (1 of 3)", self.log)
        self.assertEqual(len(self.failure_lines()), 1)
        self.assertTrue(self.failure_lines()[0].startswith(f"{REC} Error: Command failed"))
        self.assertEqual(len(self.calls("DELETE")), 1, "the failed job was not dropped")
        self.assert_untouched()

    def test_cook_error_the_third_time_gives_up(self):
        self.recording()
        (self.state / "cook-failures.txt").write_text(f"{REC} first\n{REC} second\nZz9Yy8Xx7Ww6 other\n")
        self.kitchen.walk = ["error"]
        self.sweep()
        self.assertIn(f"{REC} # cook failed 3x: Error: Command failed: cook exited 1", self.state_lines())
        self.assertIn("permanent skip", self.log)

    def test_cancelled_is_transient_and_not_counted(self):
        self.recording()
        self.kitchen.walk = ["running", "cancelled"]
        self.sweep()
        self.assertIn("was cancelled: SERVICE_RESTARTING (transient)", self.log)
        self.assertEqual(self.failure_lines(), [])
        self.assertEqual(len(self.calls("DELETE")), 1)
        self.assert_untouched()

    def test_kitchen_forgot_the_job(self):
        self.recording()
        jid = self.kitchen.add_job(REC, walk=["running"])
        del self.kitchen.jobs[jid]  # listed once, then gone, as after a restart
        self.kitchen.list_answer = (200, {"jobs": [Kitchen.public(self.kitchen.job_json(jid, REC, "exporter", "running"))]})
        self.sweep()
        self.assertIn(f"no longer knows job {jid}", self.log)
        self.assert_untouched()

    def test_an_answer_kitchen_never_gives_is_said_at_once(self):
        self.recording()
        self.kitchen.poll_answer = (500, {"error": "Internal Server Error"})
        self.sweep(COOK_POLL_TRIES="600", COOK_POLL_SECONDS="1")  # waited out, this would take 10 min
        self.assertIn("kitchen answered HTTP 500 for job", self.log)
        polls = [p for m, p in self.calls("GET") if p.startswith("/jobs/")]
        self.assertEqual(len(polls), 1, "the answer was waited out instead of said")
        self.assertEqual(self.calls("DELETE"), [], "a cook kitchen may still hold was dropped")
        self.assert_untouched()

    def test_cook_past_its_ceiling(self):
        self.recording()
        self.kitchen.walk = ["running"] * 10
        self.sweep(COOK_POLL_TRIES="3")
        self.assertIn("not finished after", self.log)
        self.assertEqual(self.calls("DELETE"), [], "a cook still running was dropped")
        self.assert_untouched()

    def test_zip_missing_from_output(self):
        self.recording()
        self.kitchen.write_zip = "none"
        self.sweep()
        self.assertIn("is not in", self.log)
        self.assertEqual(len(self.calls("DELETE")), 1)
        self.assertEqual(self.failure_lines(), [])
        self.assert_untouched()

    def test_zip_does_not_read_back(self):
        self.recording()
        self.kitchen.write_zip = "corrupt"
        self.sweep()
        self.assertIn("does not read back", self.log)
        self.assertEqual(len(self.failure_lines()), 1)
        self.assert_untouched()

    def test_output_name_that_is_no_zip_of_a_job(self):
        self.recording()
        self.kitchen.output_name = "../../etc/passwd"
        self.sweep()
        self.assertIn("not a <job>.flac.zip", self.log)
        self.assertEqual(len(self.failure_lines()), 1)
        self.assert_untouched()

    # ---- a share that does not take it ----
    def test_unpacking_fails_and_the_job_is_kept(self):
        self.recording()
        self.kitchen.write_zip = "conflicting"
        self.sweep()
        self.assertIn("unpacking onto the share failed", self.log)
        self.assertEqual(self.calls("DELETE"), [], "a good cook was dropped over the share's fault")
        self.assertEqual(self.failure_lines(), [])
        self.assertFalse((self.share / ".tmp" / REC).exists())
        self.assert_untouched()

    def test_tmpdir_fails(self):
        self.recording()
        (self.share / ".tmp").write_text("not a folder")
        self.sweep()
        self.assertIn("tmpdir failed (transient)", self.log)
        self.assert_untouched()

    def test_final_rename_fails(self):
        self.recording()
        (self.share / "craig" / "Dungeon Crew").write_text("a file where the guild's folder goes")
        self.sweep()
        self.assertIn("final rename failed (transient)", self.log)
        self.assertFalse((self.share / ".tmp" / REC).exists())
        self.assertNotIn(REC, self.state_lines())

    def test_poke_fails_and_the_archive_stands(self):
        self.recording()
        (self.share / "craig" / ".poke").mkdir()
        self.sweep()
        self.assertIn("poke flag write failed", self.log)
        self.assertTrue(self.target().is_dir())
        self.assertIn(REC, self.state_lines())

    def test_an_archived_recording_forgets_its_failures(self):
        self.recording()
        (self.state / "cook-failures.txt").write_text(f"{REC} first\nZz9Yy8Xx7Ww6 other\n")
        self.sweep()
        self.assert_archived()
        self.assertEqual(self.failure_lines(), ["Zz9Yy8Xx7Ww6 other"])

    # ---- which rows are cooked ----
    def test_only_an_ended_settled_unexpired_row_is_cooked(self):
        self.recording()
        for row in ((REC, "", "f"), (REC, DATE, "f"), (REC, DATE, "t", "f", "f"), (REC, DATE, "t", "f", "t", "t")):
            self.sweep(rows=(row,))
            self.assertEqual(self.kitchen.requests, [], f"cooked {row}")
        self.sweep()
        self.assert_archived()

    # ---- what is owed: owed.txt, read by msa2's recording-lane-check ----
    def owed(self):
        lines = (self.state / "owed.txt").read_text().splitlines()
        self.assertTrue(lines and lines[0].startswith("# owed "), f"{lines} / {self.log}")
        return int(lines[0].split()[2]), lines[1:]

    def test_nothing_owed_is_a_list_that_says_when_and_nothing_else(self):
        self.recording()
        t0 = int(time.time())
        self.sweep(rows=((REC, DATE, "t", "t"),))
        self.assert_archived()
        at, lines = self.owed()
        self.assertEqual(lines, [], "an archived recording is owed nothing")
        self.assertLessEqual(abs(at - t0), 10)

    def test_a_give_up_is_owed_once_two_hours_have_passed(self):
        (self.state / "exported.txt").write_text(f"{REC} # cook failed 3x: Error: boom\n")
        self.sweep(rows=((REC, DATE, "t", "f"),))
        self.assertEqual(self.owed()[1], [], "owed before its two hours")
        self.sweep(rows=((REC, DATE, "t", "t"),))
        self.assertEqual(self.owed()[1], [f"{DATE}_{REC} cook-failed"])
        self.assertEqual(self.kitchen.requests, [], "a recording given up was cooked again")

    def test_each_give_up_is_owed_by_its_own_word(self):
        reasons = {"Aa1111111111": "rec files missing", "Bb2222222222": "rec files missing (kitchen)",
                   "Cc3333333333": "cook refused: Invalid recording ID", "Dd4444444444": "cook failed 3x: x",
                   "Ee5555555555": "a reason nobody has written yet"}
        (self.state / "exported.txt").write_text("".join(f"{i} # {r}\n" for i, r in reasons.items()))
        self.sweep(rows=[(i, DATE, "t", "t") for i in reasons])
        self.assertEqual(self.owed()[1], [
            f"{DATE}_Aa1111111111 rec-missing", f"{DATE}_Bb2222222222 rec-missing",
            f"{DATE}_Cc3333333333 cook-refused", f"{DATE}_Dd4444444444 cook-failed",
            f"{DATE}_Ee5555555555 skipped"])

    def test_a_recording_still_retried_past_two_hours_is_owed(self):
        self.recording()
        self.kitchen.post_answer = (502, {"error": "Bad Gateway"})
        self.sweep(rows=((REC, DATE, "t", "t"),))
        self.assert_untouched()
        self.assertEqual(self.owed()[1], [f"{DATE}_{REC} not-archived"])

    def test_an_expired_recording_never_archived_stays_owed_and_is_not_cooked(self):
        self.recording()
        self.sweep(rows=((REC, DATE, "t", "t", "f"),))
        self.assertEqual(self.kitchen.requests, [], "an expired recording was cooked")
        self.assertEqual(self.owed()[1], [f"{DATE}_{REC} not-archived"])

    def test_an_errored_recording_is_owed_by_that_word_and_not_cooked(self):
        self.recording()
        self.sweep(rows=((REC, DATE, "t", "t", "t", "t"),))
        self.assertEqual(self.kitchen.requests, [])
        self.assertEqual(self.owed()[1], [f"{DATE}_{REC} errored"])

    def test_a_recording_given_up_by_hand_is_owed_no_more(self):
        (self.state / "exported.txt").write_text(f"{REC} # cook failed 3x: x\n{REC} # given up by hand\n")
        self.sweep(rows=((REC, DATE, "t", "t"),))
        self.assertEqual(self.owed()[1], [])

    def test_a_give_up_the_database_does_not_hold_is_owed_at_once(self):
        (self.state / "exported.txt").write_text(f"{REC} # cook refused: x\nZz9Yy8Xx7Ww6\n")
        self.sweep(rows=())
        self.assertEqual(self.owed()[1], [f"unknown_{REC} cook-refused"])

    def test_a_malformed_id_is_owed_without_its_name(self):
        self.sweep(rows=(("../etc.passwd", DATE, "t", "t"),))
        self.assertEqual(self.owed()[1], ["- malformed-id"])
        self.assertNotIn("passwd", (self.state / "owed.txt").read_text())

    def test_psql_failing_leaves_the_owed_list_as_it_was(self):
        (self.state / "owed.txt").write_text("# owed 1 the last sweep that looked\n")
        self.sweep(PSQL_FAIL="1")
        self.assertEqual((self.state / "owed.txt").read_text(), "# owed 1 the last sweep that looked\n")

    def test_an_unreadable_rec_dir_cooks_nothing_gives_nothing_up_and_leaves_the_list(self):
        self.recording()
        (self.state / "owed.txt").write_text("# owed 1 the last sweep that looked\n")
        self.sweep(REC_DIR=str(self.tmp / "no-such-folder"))
        self.assertIn("rec dir unread", self.log)
        self.assertEqual(self.kitchen.requests, [])
        self.assertNotIn(REC, [l.split()[0] for l in self.state_lines() if l.strip()],
                         "a recording was given up over a folder that could not be read")
        self.assertEqual((self.state / "owed.txt").read_text(), "# owed 1 the last sweep that looked\n")

    # ---- a recording Craig cut short: its row deleted, its raw files on disk ----
    def cut_short(self, rec=REC, age=3600, data=True):
        self.recording(rec)
        if data:
            path = self.rec / f"{rec}.ogg.data"
            path.write_bytes(b"OggS-raw")
            t = time.time() - age
            os.utime(path, (t, t))
        return time.strftime("%Y-%m-%d", time.gmtime(time.time() - age))

    def test_a_recording_cut_short_is_cooked_from_its_raw_files(self):
        day = self.cut_short()
        self.sweep(rows=())
        target = self.share / "craig" / "Dungeon Crew" / "Trace" / f"{day}_{REC}"
        self.assertTrue(target.is_dir(), self.log)
        self.assertIn(REC, self.state_lines())
        self.assertIn("a recording cut short", self.log)
        (line,) = (self.state / "cut-short.txt").read_text().splitlines()
        self.assertTrue(line.startswith(f"{REC} {day} "), line)
        self.assertEqual(self.owed()[1], [])

    def test_a_recording_cut_short_is_written_down_once(self):
        self.cut_short()
        self.kitchen.post_answer = (502, {"error": "Bad Gateway"})
        self.sweep(rows=())
        self.sweep(rows=())
        self.assertEqual(len((self.state / "cut-short.txt").read_text().splitlines()), 1)

    def test_audio_still_being_written_is_not_cut_short(self):
        self.cut_short(age=10)
        self.sweep(rows=())
        self.assertEqual(self.kitchen.requests, [])
        self.assertEqual((self.state / "cut-short.txt").read_text(), "")

    def test_a_recording_craig_holds_is_not_cut_short(self):
        self.cut_short()
        self.sweep(rows=((REC, "", "f"),))  # its row, not ended: still recording
        self.assertEqual(self.kitchen.requests, [])

    def test_audio_deleted_on_the_download_page_is_not_cut_short(self):
        self.cut_short(data=False)  # the page removes .data and keeps .info
        self.sweep(rows=())
        self.assertEqual(self.kitchen.requests, [])

    def test_a_recording_cut_short_is_owed_two_hours_after_it_was_found_and_after_its_files(self):
        self.cut_short(age=86400)
        self.kitchen.post_answer = (502, {"error": "Bad Gateway"})
        self.sweep(rows=())
        self.assertEqual(self.owed()[1], [], "owed when found, though its last write was a day old")
        day = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))
        (self.state / "cut-short.txt").write_text(f"{REC} {day} {int(time.time()) - 3 * 3600}\n")
        for path in self.rec.iterdir():  # expired since: its files gone must not clear it
            path.unlink()
        self.sweep(rows=())
        self.assertEqual(self.owed()[1], [f"{day}_{REC} not-archived"])

    # ---- the two hand acts ----
    def hand(self, *args):
        env = self.env()
        bash = shutil.which("bash", path=env["PATH"])
        p = subprocess.run([bash, EXPORTER, *args], env=env, capture_output=True, text=True, timeout=30)
        self.log = p.stdout + p.stderr
        return p.returncode

    def test_retry_takes_the_marks_and_failed_cooks_away(self):
        other = "Zz9Yy8Xx7Ww6"
        (self.state / "exported.txt").write_text(f"{REC} # cook failed 3x: x\n{other}\n")
        (self.state / "cook-failures.txt").write_text(f"{REC} one\n{other} two\n{REC} three\n")
        self.assertEqual(self.hand("retry", REC), 0, self.log)
        self.assertEqual(self.state_lines(), [other])
        self.assertEqual(self.failure_lines(), [f"{other} two"])
        self.recording()
        self.sweep()
        self.assert_archived()

    def test_retry_refuses_an_archived_recording(self):
        (self.state / "exported.txt").write_text(f"{REC}\n")
        self.assertEqual(self.hand("retry", REC), 1, self.log)
        self.assertEqual(self.state_lines(), [REC])

    def test_give_up_is_written_once_and_the_recording_never_cooked(self):
        self.assertEqual(self.hand("give-up", REC), 0, self.log)
        self.assertEqual(self.hand("give-up", REC), 0, self.log)
        self.assertEqual(self.state_lines(), [f"{REC} # given up by hand"])
        self.recording()
        self.sweep(rows=((REC, DATE, "t", "t"),))
        self.assertEqual(self.kitchen.requests, [])
        self.assertEqual(self.owed()[1], [])

    def test_what_a_hand_act_does_not_understand_is_refused(self):
        for args in (("give-up", "../x"), ("retry",), ("retry", REC, "extra"), ("frobnicate",)):
            self.assertEqual(self.hand(*args), 2, f"{args}: {self.log}")
        self.assertFalse((self.state / "exported.txt").exists(), "a refused act wrote state")
        self.assertEqual(self.kitchen.requests, [], "an argument it did not understand ran a sweep")

    # ---- a stop while it waits ----
    def test_stop_during_a_wait_leaves_at_once(self):
        self.recording()
        self.kitchen.walk = ["running"] * 1000
        self.rows_file.write_text(self.row(REC))
        env = self.env(COOK_POLL_SECONDS="1", COOK_POLL_TRIES="600", MAX_SWEEPS="0")
        bash = shutil.which("bash", path=env["PATH"])
        p = subprocess.Popen([bash, EXPORTER], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            deadline = time.monotonic() + 30
            while not any(m == "GET" and pa.startswith("/jobs/") for m, pa, _ in self.kitchen.requests):
                self.assertLess(time.monotonic(), deadline, "the exporter never polled its cook")
                time.sleep(0.05)
            t0 = time.monotonic()
            p.send_signal(signal.SIGTERM)
            out, _ = p.communicate(timeout=10)
            took = time.monotonic() - t0
        finally:
            if p.poll() is None:
                p.kill()
        self.log = out
        self.assertEqual(p.returncode, 0, out)
        self.assertLess(took, 3, f"the stop took {took:.1f}s")
        self.assertIn("kitchen keeps cooking job", out)
        self.assertIn("SIGTERM received", out)
        self.assertEqual(self.calls("DELETE"), [], "a running cook was dropped at a stop")
        self.assert_untouched()


if __name__ == "__main__":
    unittest.main(verbosity=2)
