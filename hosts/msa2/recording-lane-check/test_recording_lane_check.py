#!/usr/bin/env python3
"""Tests for recording-lane-check (the `services_recording-lane` verdict).

None of what this row says can be manufactured cheaply on the estate — a transcription
that fails after its retries, a landing that loses a race, a GitLab that answers 502 for
one request of ten — so every verdict is fired here against a stand-in GitLab that keeps
branches, pipelines, jobs and the queue's directories and answers the same routes.

THREE CONTRACTS WITH THE PRODUCERS are enforced by reading their own files, handed in by
the flake check (checks.recording-lane-check-tests) and failing rather than skipping
without them: the pipeline's job names (ci/) and the queue's directory names and job-file
suffixes (app/obsidianai), plus the collector's list of pipeline states still walking; and
the list Craig's exporter writes (app/craig/exporter), every word of which the runbook's
table must name.

Run locally from this directory:
    nix shell --inputs-from ../../.. nixpkgs#python3 --command python3 -m unittest -v
"""

import contextlib
import io
import json
import os
import re
import tempfile
import unittest
import urllib.parse
from unittest import mock

import recording_lane_check as rlc

NOW = 1_800_000_000
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))

MEETINGS = {"id": "campaigns/meeting-minutes", "label": "meetings", "default": True}
AVERNUS = {"id": "campaigns/descent-into-avernus-recordings", "label": "avernus",
           "match": ["avernus"], "queue": "campaigns/descent-into-avernus"}
S1 = "2026-10-07_AbCdEf123456"
S2 = "2026-10-08_ZyXwVu654321"


def iso(epoch):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class FakeGitLab:
    """Branches, pipelines, jobs and queue trees, behind the routes the checker asks."""

    def __init__(self):
        self.branches = {}      # project -> {name: {"merged": bool, "at": epoch}}
        self.pipelines = {}     # project -> [row, ...] in creation order
        self.jobs = {}          # (project, pipeline id) -> [job, ...]
        self.trees = {}         # project -> {dir: [names]}  (dir under recording-jobs/)
        self.broken = {}        # substring of a url -> (status, body)
        self.after = []         # (substring, callable) run once after a matching answer
        self.asked = []
        self._next_id = 100

    # ---- building a world -------------------------------------------------
    def project(self, pid, queue_dirs=("done", "failed", "pending")):
        self.branches.setdefault(pid, {})
        self.pipelines.setdefault(pid, [])
        self.trees.setdefault(pid, {d: [".gitkeep"] for d in queue_dirs})
        return self

    def branch(self, pid, session, merged, at=NOW - 7200):
        self.branches[pid]["session/" + session] = {"merged": merged, "at": at}
        return self

    def pipeline(self, pid, ref, status, ended=NOW - 3600, jobs=(), source="push"):
        self._next_id += 1
        row = {"id": self._next_id, "iid": self._next_id, "ref": ref, "status": status,
               "source": source, "sha": "a" * 40, "created_at": iso(ended - 60),
               "updated_at": iso(ended), "web_url": "https://gitlab.example/p",
               "project_id": 1, "name": None}
        self.pipelines[pid].append(row)
        self.jobs[(pid, row["id"])] = [
            {"name": n, "stage": n, "status": st,
             "failure_reason": "SECRET job failure text"} for n, st in jobs]
        return row

    def queue_file(self, pid, sub, name):
        self.trees[pid].setdefault(sub, []).append(name)
        return self

    # ---- answering --------------------------------------------------------
    def fetch(self, url, headers):
        self.asked.append(url)
        assert headers.get("PRIVATE-TOKEN") == "tok", "the token must ride every read"
        for needle, (status, body) in self.broken.items():
            if needle in url:
                return status, {}, body
        status, hdrs, payload = self._route(url)
        for i, (needle, fn) in enumerate(list(self.after)):
            if needle in url:
                del self.after[i]
                fn()
                break
        return status, hdrs, (json.dumps(payload).encode() if status == 200 else b"{}")

    def _page(self, items, query):
        per = int(query.get("per_page", ["20"])[0])
        page = int(query.get("page", ["1"])[0])
        chunk = items[(page - 1) * per: page * per]
        nxt = str(page + 1) if page * per < len(items) else ""
        return 200, {"x-next-page": nxt}, chunk

    def _route(self, url):
        parts = urllib.parse.urlsplit(url)
        assert parts.path.startswith("/api/v4/projects/"), url
        rest = parts.path[len("/api/v4/projects/"):]
        raw_pid, _, tail = rest.partition("/")
        pid = urllib.parse.unquote(raw_pid)
        query = urllib.parse.parse_qs(parts.query)
        if pid not in self.branches:
            return 404, {}, None
        if tail == "repository/branches":
            want = query["search"][0]
            assert want == "^session/", want
            rows = [{"name": n, "merged": b["merged"],
                     "commit": {"committed_date": iso(b["at"]), "id": "c" * 40}}
                    for n, b in sorted(self.branches[pid].items())]
            return self._page(rows, query)
        if tail.startswith("repository/branches/"):
            name = urllib.parse.unquote(tail[len("repository/branches/"):])
            b = self.branches[pid].get(name)
            if b is None:
                return 404, {}, None
            return 200, {}, {"name": name, "merged": b["merged"],
                             "commit": {"committed_date": iso(b["at"]), "id": "c" * 40}}
        if tail == "pipelines":
            rows = list(reversed(self.pipelines[pid]))          # newest first
            if "ref" in query:
                rows = [p for p in rows if p["ref"] == query["ref"][0]]
            if "status" in query:
                rows = [p for p in rows if p["status"] == query["status"][0]]
            return 200, {}, rows[: int(query.get("per_page", ["20"])[0])]
        m = re.fullmatch(r"pipelines/(\d+)/jobs", tail)
        if m:
            return 200, {}, self.jobs.get((pid, int(m.group(1))), [])
        if tail == "repository/tree":
            path = query["path"][0]
            if path == "recording-jobs":
                if not self.trees[pid]:
                    return 404, {}, None
                return self._page([{"name": d, "type": "tree"} for d in sorted(self.trees[pid])],
                                  query)
            sub = path[len("recording-jobs/"):]
            if sub not in self.trees[pid]:
                return 404, {}, None
            return self._page([{"name": n, "type": "blob"} for n in self.trees[pid][sub]], query)
        raise AssertionError(f"a route the checker should not ask: {url}")


def world():
    return (FakeGitLab().project(MEETINGS["id"])
            .project(AVERNUS["id"], queue_dirs=()).project(AVERNUS["queue"]))


def run(gl, repos=(MEETINGS,), extra=(), now=NOW, craig_owed=None):
    api = rlc.Api("https://gitlab.example", "tok", fetch=gl.fetch)
    return rlc.verdict(api, list(repos), list(extra), now=now, craig_owed=craig_owed)


def owed_list(directory, *lines, at=NOW):
    """An owed.txt as Craig's exporter writes it (export-recordings.sh, write_owed)."""
    path = os.path.join(directory, "owed.txt")
    with open(path, "w") as fh:
        fh.write("".join(f"{line}\n" for line in (f"# owed {at} 2027-01-15T08:00:00Z", *lines)))
    return path


FAILED_TRANSCRIBE = (("transcribe", "failed"), ("land-enqueue", "skipped"))
FAILED_LAND = (("transcribe", "success"), ("land-enqueue", "failed"))
PASSED = (("transcribe", "success"), ("land-enqueue", "success"))


class TestClear(unittest.TestCase):
    def test_merged_sessions_and_an_empty_queue_say_nothing(self):
        gl = world().branch(MEETINGS["id"], S1, merged=True)
        gl.pipeline(MEETINGS["id"], "session/" + S1, "success", jobs=PASSED)
        self.assertEqual(run(gl), [])
        self.assertEqual(rlc.render([]), "")

    def test_the_estate_as_it_was_read_on_2026_10_07(self):
        """Measured on the campaigns GitLab: two June test sessions hold every failed
        session pipeline there is. One failed in transcribe and its branch is gone; the
        other failed three times, then passed and merged. Neither is stuck."""
        gl = world()
        mm = MEETINGS["id"]
        old = NOW - 100 * 86400
        gl.pipeline(mm, "session/2026-06-12_emailtest1", "failed", ended=old,
                    jobs=(("transcribe", "failed"), ("notes", "skipped"), ("finalize", "skipped")))
        gl.pipeline(mm, "session/2026-06-12_emailtest1", "failed", ended=old + 60, source="api",
                    jobs=(("transcribe", "failed"), ("notes", "skipped"), ("finalize", "skipped")))
        gl.branch(mm, "2026-06-11_S6OOm4jpj9zN", merged=True, at=old)
        for _ in range(3):
            gl.pipeline(mm, "session/2026-06-11_S6OOm4jpj9zN", "failed", ended=old,
                        jobs=(("transcribe", "failed"),))
        gl.pipeline(mm, "session/2026-06-11_S6OOm4jpj9zN", "success", ended=old + 600,
                    jobs=(("transcribe", "success"), ("notes", "success"), ("finalize", "success")))
        for _ in range(4):
            gl.pipeline(mm, "session/2026-06-11_S6OOm4jpj9zN", "skipped", ended=old + 700)
        gl.pipeline(mm, "main", "failed", ended=old)          # a push that published nothing
        self.assertEqual(run(gl), [])

    def test_a_quiet_estate_costs_a_handful_of_requests_however_many_sessions_it_holds(self):
        """Every session branch stays after its merge, so the listing grows for ever. A
        merged branch is settled by the listing alone: nothing is asked per session."""
        gl = world()
        for i in range(40):
            gl.branch(MEETINGS["id"], f"2026-09-{i % 28 + 1:02d}_done{i:04d}", merged=True)
        self.assertEqual(run(gl), [])
        self.assertEqual(len(gl.asked), 4, gl.asked)
        self.assertFalse([u for u in gl.asked if "pipelines?ref=" in u])


class TestTranscription(unittest.TestCase):
    """T: a session branch that is not merged, with nothing walking."""

    def setUp(self):
        self.gl = world().branch(MEETINGS["id"], S1, merged=False)
        self.ref = "session/" + S1

    def test_a_transcription_that_failed_after_its_retries_is_said(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_TRANSCRIBE)
        self.assertEqual(run(self.gl), [f"meetings:{S1}:transcribe-failed"])

    def test_checkpoint_rows_newer_than_the_failed_pipeline_do_not_hide_it(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_TRANSCRIBE)
        for _ in range(9):
            self.gl.pipeline(MEETINGS["id"], self.ref, "skipped", ended=NOW - 3000)
        self.assertEqual(run(self.gl), [f"meetings:{S1}:transcribe-failed"])

    def test_a_pipeline_still_walking_is_not_stuck_however_long_it_waits(self):
        for status in ("running", "pending", "created", "waiting_for_resource",
                       "preparing", "scheduled", "canceling"):
            gl = world().branch(MEETINGS["id"], S1, merged=False, at=NOW - 80 * 3600)
            gl.pipeline(MEETINGS["id"], self.ref, "failed", ended=NOW - 79 * 3600,
                        jobs=FAILED_TRANSCRIBE)
            gl.pipeline(MEETINGS["id"], self.ref, status, ended=NOW - 78 * 3600)
            self.assertEqual(run(gl), [], status)

    def test_a_landing_that_failed_before_the_merge_names_the_landing(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_LAND)
        self.assertEqual(run(self.gl), [f"meetings:{S1}:land-enqueue-failed"])

    def test_a_failed_pipeline_with_no_failed_job_is_still_said(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=())
        self.assertEqual(run(self.gl), [f"meetings:{S1}:pipeline-failed"])

    def test_a_cancelled_run_that_nothing_followed_is_said(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "canceled", jobs=(("transcribe", "canceled"),))
        self.assertEqual(run(self.gl), [f"meetings:{S1}:canceled"])

    def test_a_pipeline_that_passed_on_a_branch_that_is_not_merged_is_said_not_guessed(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "success", jobs=PASSED)
        self.assertEqual(run(self.gl), [f"meetings:{S1}:not-landed"])

    def test_a_push_with_no_pipeline_waits_its_grace_and_is_then_said(self):
        young = world().branch(MEETINGS["id"], S1, merged=False,
                               at=NOW - rlc.NO_PIPELINE_GRACE_S + 5)
        self.assertEqual(run(young), [])
        old = world().branch(MEETINGS["id"], S1, merged=False,
                             at=NOW - rlc.NO_PIPELINE_GRACE_S - 5)
        self.assertEqual(run(old), [f"meetings:{S1}:no-pipeline"])
        only_skipped = world().branch(MEETINGS["id"], S1, merged=False, at=NOW - 7200)
        only_skipped.pipeline(MEETINGS["id"], self.ref, "skipped")
        self.assertEqual(run(only_skipped), [f"meetings:{S1}:no-pipeline"])

    def test_a_pipeline_that_only_just_ended_is_not_yet_for_good(self):
        for status, jobs in (("failed", FAILED_TRANSCRIBE), ("canceled", ())):
            gl = world().branch(MEETINGS["id"], S1, merged=False)
            gl.pipeline(MEETINGS["id"], self.ref, status, ended=NOW - rlc.SETTLE_S + 5, jobs=jobs)
            self.assertEqual(run(gl), [], status)
            self.assertNotEqual(run(gl, now=NOW + 10), [], status)

    def test_a_branch_merged_between_the_listing_and_its_rows_is_not_stuck(self):
        """The listing says not merged; the pipeline passes and merges while the rows are
        read. The branch is asked again, after its rows."""
        gl = self.gl
        gl.pipeline(MEETINGS["id"], self.ref, "success", jobs=PASSED)
        gl.after.append(("pipelines?ref=", lambda: gl.branches[MEETINGS["id"]][self.ref]
                         .update(merged=True)))
        self.assertEqual(run(gl), [])

    def test_a_branch_deleted_is_somebody_having_acted(self):
        gl = self.gl
        gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_TRANSCRIBE)
        gl.after.append(("pipelines?ref=", lambda: gl.branches[MEETINGS["id"]].pop(self.ref)))
        self.assertEqual(run(gl), [])
        # ...and on the next run it is not in the listing at all.
        self.assertEqual(run(gl), [])

    def test_a_session_re_ingested_under_its_name_is_not_judged_by_its_old_run(self):
        mm = MEETINGS["id"]
        fresh = world().branch(mm, S1, merged=False, at=NOW - 20)
        fresh.pipeline(mm, self.ref, "failed", ended=NOW - 86400, jobs=FAILED_TRANSCRIBE)
        self.assertEqual(run(fresh), [], "the new push has no pipeline yet")
        stale = world().branch(mm, S1, merged=False, at=NOW - rlc.NO_PIPELINE_GRACE_S - 5)
        stale.pipeline(mm, self.ref, "failed", ended=NOW - 86400, jobs=FAILED_TRANSCRIBE)
        self.assertEqual(run(stale), [f"meetings:{S1}:no-pipeline"])

    def test_a_branch_named_for_no_session_is_still_said_in_safe_characters(self):
        gl = world()
        gl.branches[MEETINGS["id"]]["session/odd name,with:stuff"] = {"merged": False,
                                                                      "at": NOW - 7200}
        gl.pipeline(MEETINGS["id"], "session/odd name,with:stuff", "failed",
                    jobs=FAILED_TRANSCRIBE)
        self.assertEqual(run(gl), ["meetings:odd-name-with-stuff:transcribe-failed"])

    def test_the_split_campaigns_are_read_in_their_recordings_repo(self):
        gl = world().branch(AVERNUS["id"], S2, merged=False)
        gl.pipeline(AVERNUS["id"], "session/" + S2, "failed", jobs=FAILED_TRANSCRIBE)
        self.assertEqual(run(gl, repos=(MEETINGS, AVERNUS)), [f"avernus:{S2}:transcribe-failed"])


class TestLanding(unittest.TestCase):
    """L: the transcript landed and the notes were never asked for."""

    def setUp(self):
        self.gl = world().branch(MEETINGS["id"], S1, merged=True)
        self.ref = "session/" + S1

    def test_a_landing_that_failed_after_the_merge_is_said(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_LAND)
        self.assertEqual(run(self.gl), [f"meetings:{S1}:land-enqueue-failed"])

    def test_the_same_with_the_branch_already_gone(self):
        gl = world()
        gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_LAND)
        self.assertEqual(run(gl), [f"meetings:{S1}:land-enqueue-failed"])

    def test_a_job_file_anywhere_in_the_queue_means_the_notes_were_asked_for(self):
        for sub in ("pending", "done"):
            gl = world().branch(MEETINGS["id"], S1, merged=True)
            gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_LAND)
            gl.queue_file(MEETINGS["id"], sub, f"{S1}__meeting.json")
            self.assertEqual(run(gl), [], sub)
        other = world().branch(MEETINGS["id"], S1, merged=True)
        other.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_LAND)
        other.queue_file(MEETINGS["id"], "done", f"{S2}__meeting.json")
        self.assertEqual(run(other), [f"meetings:{S1}:land-enqueue-failed"],
                         "another session's job-file says nothing about this one")

    def test_a_run_that_passed_after_the_failures_is_the_one_that_counts(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "failed", ended=NOW - 7200, jobs=FAILED_LAND)
        self.gl.pipeline(MEETINGS["id"], self.ref, "success", ended=NOW - 3600, jobs=PASSED)
        self.gl.pipeline(MEETINGS["id"], self.ref, "skipped", ended=NOW - 3500)
        self.assertEqual(run(self.gl), [])
        self.assertFalse([u for u in self.gl.asked if "/jobs?" in u],
                         "a run that passed is not asked for its jobs")

    def test_a_transcription_that_failed_on_a_branch_that_is_gone_was_given_up(self):
        gl = world()
        gl.pipeline(MEETINGS["id"], self.ref, "failed", jobs=FAILED_TRANSCRIBE)
        self.assertEqual(run(gl), [])

    def test_a_failed_landing_only_just_ended_waits(self):
        self.gl.pipeline(MEETINGS["id"], self.ref, "failed", ended=NOW - 10, jobs=FAILED_LAND)
        self.assertEqual(run(self.gl), [])

    def test_a_split_campaign_looks_for_the_job_file_in_its_queue_repo(self):
        ref = "session/" + S2
        gl = world()
        gl.pipeline(AVERNUS["id"], ref, "failed", jobs=FAILED_LAND)
        self.assertEqual(run(gl, repos=(AVERNUS,)), [f"avernus:{S2}:land-enqueue-failed"])
        gl.queue_file(AVERNUS["queue"], "done", f"{S2}__notes.json")
        self.assertEqual(run(gl, repos=(AVERNUS,)), [])
        self.assertFalse([u for u in gl.asked if "avernus-recordings/repository/tree" in u],
                         "the recordings twin has no queue and is never asked for one")


class TestNotes(unittest.TestCase):
    """N: a job-file obsidianai moved to failed/."""

    def test_a_job_file_in_failed_is_said_and_the_keep_file_is_not(self):
        gl = world().queue_file(MEETINGS["id"], "failed", f"{S1}__meeting.json")
        self.assertEqual(run(gl), [f"meetings:{S1}:notes-failed"])

    def test_notes_and_analysis_are_told_apart_by_the_files_suffix(self):
        gl = world().queue_file(AVERNUS["queue"], "failed", f"{S2}__notes.json")
        self.assertEqual(run(gl, repos=(AVERNUS,)), [f"avernus:{S2}:notes-failed"])

    def test_a_queue_no_recordings_repo_names_is_read_when_handed_in(self):
        gl = world().project("campaigns/avernus-dm-vault")
        gl.queue_file("campaigns/avernus-dm-vault", "failed", f"{S2}__analysis.json")
        self.assertEqual(run(gl), [], "not asked for, not read")
        self.assertEqual(run(gl, extra=[("campaigns/avernus-dm-vault", "avernus-dm")]),
                         [f"avernus-dm:{S2}:analysis-failed"])

    def test_the_file_leaving_failed_clears_it(self):
        gl = world().queue_file(MEETINGS["id"], "failed", f"{S1}__meeting.json")
        self.assertTrue(run(gl))
        gl.trees[MEETINGS["id"]]["failed"].remove(f"{S1}__meeting.json")
        gl.queue_file(MEETINGS["id"], "pending", f"{S1}__meeting.json")
        self.assertEqual(run(gl), [])


class TestGivenUp(unittest.TestCase):
    def stuck_three_ways(self):
        mm = MEETINGS["id"]
        gl = world().branch(mm, S1, merged=False).branch(mm, S2, merged=True)
        gl.pipeline(mm, "session/" + S1, "failed", jobs=FAILED_TRANSCRIBE)
        gl.pipeline(mm, "session/" + S2, "failed", jobs=FAILED_LAND)
        gl.queue_file(mm, "failed", "2026-10-09_Third000__meeting.json")
        return gl

    def test_a_file_named_for_the_session_stops_the_announcement_for_that_session_only(self):
        gl = self.stuck_three_ways()
        self.assertEqual(run(gl), [f"meetings:{S1}:transcribe-failed",
                                   f"meetings:{S2}:land-enqueue-failed",
                                   "meetings:2026-10-09_Third000:notes-failed"])
        gl.queue_file(MEETINGS["id"], "given-up", S1)
        self.assertEqual(run(gl), [f"meetings:{S2}:land-enqueue-failed",
                                   "meetings:2026-10-09_Third000:notes-failed"])
        gl.queue_file(MEETINGS["id"], "given-up", f"{S2}__meeting.json")
        gl.queue_file(MEETINGS["id"], "given-up", "2026-10-09_Third000.md")
        gl.queue_file(MEETINGS["id"], "given-up", ".gitkeep")
        self.assertEqual(run(gl), [])

    def test_a_split_campaigns_marker_lives_in_its_queue_repo(self):
        gl = world().branch(AVERNUS["id"], S2, merged=False)
        gl.pipeline(AVERNUS["id"], "session/" + S2, "failed", jobs=FAILED_TRANSCRIBE)
        gl.queue_file(AVERNUS["queue"], "given-up", S2)
        self.assertEqual(run(gl, repos=(AVERNUS,)), [])

    def test_a_marker_in_one_queue_says_nothing_about_another(self):
        gl = world().branch(MEETINGS["id"], S1, merged=False)
        gl.pipeline(MEETINGS["id"], "session/" + S1, "failed", jobs=FAILED_TRANSCRIBE)
        gl.queue_file(AVERNUS["queue"], "given-up", S1)
        self.assertEqual(run(gl, repos=(MEETINGS, AVERNUS)), [f"meetings:{S1}:transcribe-failed"])


class TestUnread(unittest.TestCase):
    """A read that failed is never "nothing stuck" — and never a finding either."""

    def stuck(self):
        gl = world().branch(MEETINGS["id"], S1, merged=False)
        gl.pipeline(MEETINGS["id"], "session/" + S1, "failed", jobs=FAILED_TRANSCRIBE)
        return gl

    def assertUnread(self, gl, needle, repos=(MEETINGS,)):
        with self.assertRaises(rlc.Unread) as cm:
            run(gl, repos=repos)
        self.assertIn(needle, str(cm.exception))

    def test_each_read_of_a_run_failing_is_unread(self):
        for needle, named in (
                ("repository/branches?", "meetings branches"),
                ("pipelines?ref=", f"meetings {S1} pipelines"),
                ("/jobs?", f"meetings {S1} jobs"),
                ("repository/branches/session", f"meetings {S1} branch"),
                ("pipelines?status=failed", "meetings failed pipelines"),
                ("tree?path=recording-jobs&", "meetings recording-jobs/"),
                ("tree?path=recording-jobs%2Ffailed", "meetings recording-jobs/failed/")):
            for status in (500, 502, 401, 0):
                gl = self.stuck()
                gl.broken[needle] = (status, b"upstream said no")
                self.assertUnread(gl, named)

    def test_a_project_the_token_cannot_see_answers_404_and_that_is_unread_not_empty(self):
        gl = FakeGitLab()          # knows no project at all
        self.assertUnread(gl, "HTTP 404")

    def test_a_404_is_absent_only_for_the_branch_asked_again(self):
        """GitLab answers 404 for what the token may not see. One read may take that as
        "gone" — the branch, after a listing of the same project answered. Every other
        read that meets a 404 has not looked."""
        for needle in ("pipelines?ref=", "/jobs?", "pipelines?status=failed"):
            gl = self.stuck()
            gl.broken[needle] = (404, b'{"message":"404 Not Found"}')
            self.assertUnread(gl, "HTTP 404")
        gone = self.stuck()
        gone.broken["repository/branches/session"] = (404, b'{"message":"404 Branch Not Found"}')
        self.assertEqual(run(gone), [])

    def test_a_queue_repo_without_its_queue_is_unread(self):
        gl = world()
        gl.trees[MEETINGS["id"]] = {}
        self.assertUnread(gl, "meetings recording-jobs/: HTTP 404")

    def test_a_body_that_is_not_json_is_unread(self):
        gl = self.stuck()
        gl.broken["pipelines?status=failed"] = (200, b"<html>gateway</html>")
        self.assertUnread(gl, "not JSON")

    def test_an_answer_of_the_wrong_shape_is_unread(self):
        for needle in ("pipelines?ref=", "pipelines?status=failed", "/jobs?", "repository/branches?"):
            gl = self.stuck()
            gl.broken[needle] = (200, b'{"message": "an object where a list belongs"}')
            self.assertUnread(gl, "not a list")

    def test_a_listing_longer_than_the_page_bound_is_unread_not_cut(self):
        gl = world()
        for i in range(rlc.MAX_PAGES * rlc.PER_PAGE + 1):
            gl.branches[MEETINGS["id"]][f"session/2026-01-01_n{i:05d}"] = {"merged": True,
                                                                         "at": NOW - 9e6}
        self.assertUnread(gl, "more than")

    def test_a_listing_is_read_past_its_first_page(self):
        gl = world()
        for i in range(rlc.PER_PAGE + 20):
            gl.branches[MEETINGS["id"]][f"session/2026-01-01_n{i:05d}"] = {"merged": True,
                                                                         "at": NOW - 9e6}
        gl.branch(MEETINGS["id"], "2026-12-31_zzLast", merged=False)     # sorts onto page 2
        gl.pipeline(MEETINGS["id"], "session/2026-12-31_zzLast", "failed", jobs=FAILED_TRANSCRIBE)
        self.assertEqual(run(gl), ["meetings:2026-12-31_zzLast:transcribe-failed"])

    def test_a_run_that_spent_its_budget_is_unread(self):
        ticks = iter(range(0, 10_000, rlc.BUDGET_S // 2))
        api = rlc.Api("https://gitlab.example", "tok", fetch=self.stuck().fetch,
                      clock=lambda: next(ticks))
        with self.assertRaises(rlc.Unread) as cm:
            rlc.verdict(api, [MEETINGS], [], now=NOW)
        self.assertIn("were spent", str(cm.exception))


class TestWhatTheStringCarries(unittest.TestCase):
    def test_only_a_label_a_session_and_one_of_the_fixed_words(self):
        gl = TestGivenUp().stuck_three_ways()
        gl.branch(MEETINGS["id"], "2026-10-10_Cancel00", merged=False)
        gl.pipeline(MEETINGS["id"], "session/2026-10-10_Cancel00", "canceled")
        gl.project("campaigns/avernus-dm-vault")
        gl.queue_file("campaigns/avernus-dm-vault", "failed", f"{S2}__analysis.json")
        out = rlc.render(run(gl, extra=[("campaigns/avernus-dm-vault", "avernus-dm")]))
        words = ("transcribe-failed|land-enqueue-failed|pipeline-failed|canceled|no-pipeline|"
                 "not-landed|notes-failed|analysis-failed")
        for token in out.split(","):
            self.assertRegex(token, rf"^[a-z-]+:\d{{4}}-\d\d-\d\d_[A-Za-z0-9]+:({words})$")
        self.assertNotIn("SECRET", out)
        self.assertNotIn(" ", out)

    def test_more_than_an_alert_can_say_is_counted(self):
        tokens = [f"meetings:2026-10-{d:02d}_x:notes-failed" for d in range(1, 10)]
        out = rlc.render(tokens)
        self.assertEqual(out.count(","), rlc.MAX_TOKENS)
        self.assertTrue(out.endswith(",+3-more"))
        self.assertEqual(rlc.render(tokens[:rlc.MAX_TOKENS]).count(","), rlc.MAX_TOKENS - 1)


class TestMain(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.env = os.path.join(self.dir.name, "recording-stats.env")
        self.write_env(token="tok")

    def write_env(self, token="tok", repos=None):
        with open(self.env, "w") as fh:
            fh.write("# rendered by sops\nGITLAB_URL=https://gitlab.example\n"
                     f"RECORDING_REPOS={json.dumps(repos if repos is not None else [MEETINGS])}\n"
                     f"GL_TOKEN_CAMPAIGNS={token}\nSHARE_DIR=/tank/recordings/craig\n")

    def call(self, gl, *extra):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(rlc, "http_fetch", gl.fetch), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = rlc.main(["--env-file", self.env, *extra])
        return rc, out.getvalue(), err.getvalue()

    def test_nothing_stuck_is_exit_0_and_an_empty_line(self):
        self.assertEqual(self.call(world())[:2], (0, "\n"))

    def test_something_stuck_is_exit_0_and_its_tokens(self):
        gl = world().queue_file(MEETINGS["id"], "failed", f"{S1}__meeting.json")
        self.assertEqual(self.call(gl)[:2], (0, f"meetings:{S1}:notes-failed\n"))

    def test_unread_is_exit_3_with_nothing_on_stdout_and_the_read_named_on_stderr(self):
        gl = world()
        gl.broken["repository/branches?"] = (502, b"Bad Gateway")
        rc, out, err = self.call(gl)
        self.assertEqual((rc, out), (rlc.EXIT_UNREAD, ""))
        self.assertIn("unread: meetings branches: HTTP 502", err)

    def test_craigs_list_reaches_the_verdict_and_its_absence_is_unread(self):
        path = owed_list(self.dir.name, f"{S1} not-archived")
        self.assertEqual(self.call(world(), "--craig-owed", path)[:2],
                         (0, f"craig:{S1}:not-archived\n"))
        rc, out, err = self.call(world(), "--craig-owed", path + ".gone")
        self.assertEqual((rc, out), (rlc.EXIT_UNREAD, ""))
        self.assertIn("craig's owed list", err)

    def test_the_extra_queue_reaches_the_verdict(self):
        gl = world().project("campaigns/avernus-dm-vault")
        gl.queue_file("campaigns/avernus-dm-vault", "failed", f"{S2}__analysis.json")
        rc, out, _ = self.call(gl, "--queue", "campaigns/avernus-dm-vault=avernus-dm")
        self.assertEqual((rc, out), (0, f"avernus-dm:{S2}:analysis-failed\n"))

    def test_a_reporter_handed_nothing_to_read_is_broken_not_unread(self):
        """These must NOT exit 3: unread pushes nothing, and a reporter that can never
        read would then be silent until its heartbeat — it is red at once instead."""
        for breakage in ("no file", "no token", "no repos", "bad queue"):
            self.write_env()
            args = []
            if breakage == "no file":
                os.unlink(self.env)
            elif breakage == "no token":
                self.write_env(token="")
            elif breakage == "no repos":
                self.write_env(repos=[])
            else:
                args = ["--queue", "campaigns/avernus-dm-vault"]
            with self.assertRaises((SystemExit, OSError)) as cm, \
                    contextlib.redirect_stderr(io.StringIO()):
                rlc.main(["--env-file", self.env, *args])
            if isinstance(cm.exception, SystemExit):
                self.assertNotIn(cm.exception.code, (0, rlc.EXIT_UNREAD), breakage)


class TestCraig(unittest.TestCase):
    """Rule C: the list Craig's exporter writes of the recordings it owes."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "owed.txt")

    def raw(self, data):
        with open(self.path, "wb") as fh:
            fh.write(data)

    def unread(self, why):
        with self.assertRaises(rlc.Unread) as cm:
            rlc.craig_findings(self.path, NOW)
        self.assertIn(why, str(cm.exception))

    def test_nothing_owed_says_nothing(self):
        owed_list(self.dir.name)
        self.assertEqual(rlc.craig_findings(self.path, NOW), [])

    def test_each_recording_owed_is_said_by_its_session_and_the_exporters_word(self):
        owed_list(self.dir.name, f"{S1} cook-failed", "unknown_ZyXwVu654321 not-archived",
                  "- malformed-id")
        self.assertEqual(rlc.craig_findings(self.path, NOW), [
            f"craig:{S1}:cook-failed", "craig:unknown_ZyXwVu654321:not-archived",
            "craig:malformed-id"])

    def test_a_list_older_than_two_hours_is_the_exporter_stalled(self):
        owed_list(self.dir.name, f"{S1} cook-failed", at=NOW - rlc.CRAIG_STALL_S - 1)
        self.assertEqual(rlc.craig_findings(self.path, NOW),
                         ["craig:exporter-stalled", f"craig:{S1}:cook-failed"])
        owed_list(self.dir.name, at=NOW - rlc.CRAIG_STALL_S)
        self.assertEqual(rlc.craig_findings(self.path, NOW), [])

    def test_an_absent_list_is_unread(self):
        self.unread("absent")

    def test_a_list_that_will_not_open_is_unread(self):
        os.mkdir(self.path)
        self.unread("owed.txt")

    def test_a_list_without_its_first_line_is_unread(self):
        self.raw(b"")
        self.unread("first line")
        self.raw(b"# owed soon\n")
        self.unread("first line")
        self.raw(f"{S1} cook-failed\n".encode())
        self.unread("first line")

    def test_a_line_it_does_not_read_is_unread_never_dropped(self):
        for line in ("2026-10-07_AbCdEf123456 Cook-Failed", "2026-10-07_AbCdEf123456",
                     "Project Mana/Trace cook-failed", f"{S1} cook failed 3x: boom",
                     "../etc/passwd cook-failed"):
            owed_list(self.dir.name, line)
            self.unread("does not read")

    def test_a_list_that_is_not_text_is_unread(self):
        self.raw(f"# owed {NOW} x\n".encode() + b"\xff\xfe\n")
        self.unread("owed.txt")

    def test_the_lane_says_craigs_and_gitlabs_together(self):
        gl = world().queue_file(MEETINGS["id"], "failed", f"{S2}__meeting.json")
        path = owed_list(self.dir.name, f"{S1} rec-missing")
        self.assertEqual(run(gl, craig_owed=path),
                         [f"craig:{S1}:rec-missing", f"meetings:{S2}:notes-failed"])
        self.assertEqual(run(gl), [f"meetings:{S2}:notes-failed"], "nothing read when not handed in")

    def test_an_unread_list_makes_the_lane_unread_before_gitlab_is_asked(self):
        gl = world().queue_file(MEETINGS["id"], "failed", f"{S2}__meeting.json")
        with self.assertRaises(rlc.Unread):
            run(gl, craig_owed=self.path)
        self.assertEqual(gl.asked, [])

    def test_only_the_label_a_session_and_a_word_travel(self):
        path = owed_list(self.dir.name, f"{S1} cook-refused", "unknown_ZyXwVu654321 skipped",
                         "- malformed-id", at=NOW - 3 * 3600)
        for token in rlc.render(rlc.craig_findings(path, NOW)).split(","):
            self.assertRegex(token, r"^craig:((\d{4}-\d\d-\d\d|unknown)_[A-Za-z0-9]+:)?[a-z][a-z-]*$")


class TestContractsWithTheProducers(unittest.TestCase):
    """The names this checker keys on, read out of the files that own them."""

    def source(self, env, *default):
        path = os.environ.get(env) or os.path.join(REPO, *default)
        self.assertTrue(os.path.exists(path),
                        f"{env} is unset and {path} is not there — hand the producer in "
                        "(flake.nix checks.recording-lane-check-tests); never skip this")
        return path

    def test_the_pipelines_job_names_are_the_templates_own(self):
        for env, template in (("CI_MEETINGS_YML", "recording-meetings.yml"),
                              ("CI_TRANSCRIBE_YML", "recording-transcribe.yml")):
            with open(self.source(env, "ci", template)) as fh:
                text = fh.read()
            for job in (rlc.JOB_TRANSCRIBE, rlc.JOB_LAND):
                self.assertRegex(text, rf"(?m)^{re.escape(job)}:\s*$", f"{template}: {job}")

    def test_the_queues_directories_and_suffixes_are_obsidianais_own(self):
        with open(self.source("RECORDING_SCAN_PY", "app", "obsidianai", "src", "worker",
                              "recording_scan.py")) as fh:
            scan = fh.read()
        self.assertIn(f'PENDING_DIR = os.path.join("{rlc.QUEUE_ROOT}", "pending")', scan)
        self.assertIn(f'FAILED_DIR = os.path.join("{rlc.QUEUE_ROOT}", "failed")', scan)
        self.assertIn("pending", rlc.QUEUE_DIRS)
        self.assertIn("failed", rlc.QUEUE_DIRS)
        suffix = rlc.ANALYSIS_SUFFIX[len("__"):-len(".json")]
        self.assertRegex(scan, rf'"{suffix}": "recording_analysis"')
        with open(self.source("RECORDING_HANDLER_PY", "app", "obsidianai", "src", "worker",
                              "handlers", "recording.py")) as fh:
            handler = fh.read()
        self.assertIn(f'os.path.join(vault_path, "{rlc.QUEUE_ROOT}", "done")', handler)
        self.assertIn("done", rlc.QUEUE_DIRS)

    def test_craigs_exporter_writes_what_this_file_reads_and_the_runbook_names_each_word(self):
        with open(self.source("CRAIG_EXPORTER_SH", "app", "craig", "exporter",
                              "export-recordings.sh")) as fh:
            script = fh.read()
        self.assertIn('echo "# owed $now ', script, "the list's first line moved or changed")
        words = set(re.findall(r'st\[id\] = "([a-z-]+)"', script)) - {"archived", "hand"}
        words |= set(re.findall(r'\bst=([a-z-]+)\b', script))
        words |= set(re.findall(r'\$\{st:-([a-z-]+)\}', script))
        words |= set(re.findall(r'echo "- ([a-z-]+)"', script))
        self.assertLessEqual({"cook-failed", "rec-missing", "not-archived", "malformed-id"}, words,
                             f"read only {sorted(words)} out of the exporter — the reading broke")
        for word in sorted(words):
            self.assertRegex(f"{S1} {word}", rlc.CRAIG_LINE_RE, word)
        with open(self.source("DND_PIPELINE_README", "docs", "dnd-pipeline", "README.md")) as fh:
            readme = fh.read()
        for word in sorted(words | {"exporter-stalled"}):
            self.assertTrue(f"`{word}`" in readme, f"the runbook's table does not name `{word}`")

    def test_every_state_the_collector_calls_walking_is_walking_here(self):
        with open(self.source("RECORDING_STATS_PY", "hosts", "msa2", "recording-stats",
                              "recording_stats.py")) as fh:
            text = fh.read()
        m = re.search(r"^LIVE_PIPELINE = \(([^)]*)\)", text, re.M | re.S)
        self.assertIsNotNone(m, "recording_stats.py no longer spells LIVE_PIPELINE as a tuple")
        theirs = set(re.findall(r'"([a-z_]+)"', m.group(1)))
        self.assertTrue(theirs, "read no state out of the collector's tuple")
        self.assertLessEqual(theirs, set(rlc.LIVE_PIPELINE))


if __name__ == "__main__":
    unittest.main()
