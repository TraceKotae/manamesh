"""Unit tests for ci-stats — no network.

Run:  python3 -m unittest discover -s hosts/msa2/ci-stats -v

Every pinned behaviour here is a way this collector could lie to a wall panel:
  * a re-run-green workflow still showing red (latest-per-branch wins)
  * a queued run counted as idle, when waiting on the ONE serial nixci runner is
    exactly the "CI is the bottleneck" signal the card exists for
  * a running pipeline blanking the "did the last image build pass" answer
  * the GitHub PAT used verbatim — it is shared with Kestra and stored BASE64, and
    v1 of agenda-stats shipped that bug to the wall as a plausible empty day
  * a token reaching the snapshot or a `degraded` string, i.e. every acc_hub viewer
"""

import base64
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ci_stats as cs  # noqa: E402

NOW = 1785690400  # 2026-08-02T17:06:40Z


def run(name, number, status, conclusion, branch="main", updated="2026-08-02T17:00:00Z"):
    return {"name": name, "run_number": number, "status": status,
            "conclusion": conclusion, "head_branch": branch, "event": "push",
            "html_url": f"https://github.com/x/y/actions/runs/{number}",
            "run_started_at": updated, "created_at": updated, "updated_at": updated}


class TestEpoch(unittest.TestCase):
    def test_github_zulu_and_gitlab_offset_and_millis(self):
        self.assertEqual(cs._epoch("2026-08-02T17:00:00Z"), 1785690000)
        self.assertEqual(cs._epoch("2026-08-02T19:00:00+02:00"), 1785690000)
        self.assertEqual(cs._epoch("2026-08-02T17:17:59.498Z"), 1785691079)
        self.assertIsNone(cs._epoch(None))
        self.assertIsNone(cs._epoch("later"))


class TestRuns(unittest.TestCase):
    def test_queued_counts_as_running(self):
        """The serial nixci runner means `queued` IS the interesting state."""
        got = cs.parse_runs({"workflow_runs": [
            run("flake-check", 2, "queued", None),
            run("image-ident", 3, "in_progress", None)]}, NOW)
        self.assertEqual([r["name"] for r in got["running"]], ["flake-check", "image-ident"])
        self.assertEqual([r["queued"] for r in got["running"]], [True, False])
        self.assertEqual(got["failing"], [])

    def test_rerun_green_hides_the_earlier_failure(self):
        """Newest-first: a workflow re-run green must not keep a red row on the wall."""
        got = cs.parse_runs({"workflow_runs": [
            run("flake-check", 9, "completed", "success", "hub/x"),
            run("flake-check", 8, "completed", "failure", "hub/x")]}, NOW)
        self.assertEqual(got["failing"], [])
        self.assertEqual(got["ok"], 1)

    def test_failure_on_another_branch_still_shows(self):
        got = cs.parse_runs({"workflow_runs": [
            run("flake-check", 9, "completed", "success", "main"),
            run("flake-check", 8, "completed", "failure", "hub/x")]}, NOW)
        self.assertEqual([(f["name"], f["branch"]) for f in got["failing"]],
                         [("flake-check", "hub/x")])

    def test_stale_failure_is_history_not_news(self):
        old = "2026-08-01T00:00:00Z"   # ~41 h before NOW, past FAIL_WINDOW_H
        got = cs.parse_runs({"workflow_runs": [
            run("flake-check", 8, "completed", "failure", "hub/x", old)]}, NOW)
        self.assertEqual(got["failing"], [])

    def test_cancelled_is_neither_failure_nor_success(self):
        got = cs.parse_runs({"workflow_runs": [
            run("renovate", 5, "completed", "cancelled")]}, NOW)
        self.assertEqual(got["failing"], [])
        self.assertEqual(got["ok"], 0)

    def test_skipped_counts_green(self):
        """The train treats skipped as success (kestra-flows on an unrelated diff)."""
        got = cs.parse_runs({"workflow_runs": [
            run("kestra-flows", 5, "completed", "skipped")]}, NOW)
        self.assertEqual(got["ok"], 1)

    def test_empty_payload_is_quiet(self):
        self.assertEqual(cs.parse_runs({}, NOW), {"running": [], "failing": [], "ok": 0})


class TestPulls(unittest.TestCase):
    def _pr(self, n, login, labels):
        return {"number": n, "title": f"pr {n}", "user": {"login": login},
                "labels": [{"name": x} for x in labels]}

    def test_splits_bot_queue_from_what_waits_on_a_human(self):
        got = cs.parse_pulls([
            self._pr(1, "manamesh-renovate[bot]", ["update/t0"]),
            self._pr(2, "manamesh-renovate[bot]", ["update/t2"]),
            self._pr(3, "manamesh-pinbot[bot]", []),
            self._pr(4, "Daniel", ["update/t1"])])
        self.assertEqual((got["open"], got["bot"], got["waiting"]), (4, 3, 1))
        self.assertEqual(got["waiting_titles"], ["#2 pr 2"])

    def test_t1_manual_waits_on_a_human_too(self):
        """ADR-0065 opened a lane for these, but only while every server is stopped —
        from a wall card's distance that is still 'yours'."""
        got = cs.parse_pulls([
            self._pr(9, "manamesh-renovate[bot]", ["update/t1", "update/t1-manual"])])
        self.assertEqual(got["waiting"], 1)

    def test_missing_user_object_does_not_crash(self):
        self.assertEqual(cs.parse_pulls([{"number": 1, "labels": []}])["bot"], 0)


class TestPipelines(unittest.TestCase):
    def test_running_pipeline_does_not_blank_the_last_verdict(self):
        got = cs.parse_pipelines([
            {"iid": 9, "ref": "main", "status": "running",
             "created_at": "2026-08-02T17:00:00Z"},
            {"iid": 8, "ref": "main", "status": "failed",
             "updated_at": "2026-08-02T16:00:00Z"}])
        self.assertEqual(len(got["running"]), 1)
        self.assertEqual(got["last"]["status"], "failed")
        self.assertEqual(got["last"]["iid"], 8)

    def test_pending_and_created_are_running(self):
        got = cs.parse_pipelines([
            {"iid": 9, "status": "pending", "created_at": "2026-08-02T17:00:00Z"},
            {"iid": 8, "status": "created", "created_at": "2026-08-02T17:00:00Z"}])
        self.assertEqual(len(got["running"]), 2)
        self.assertIsNone(got["last"])

    def test_skipped_is_not_the_last_verdict(self):
        """`rules:changes` skips every job when a push touches no custom service —
        that is not an answer to 'did the last image build pass'."""
        got = cs.parse_pipelines([
            {"iid": 9, "status": "skipped", "updated_at": "2026-08-02T17:00:00Z"},
            {"iid": 8, "status": "success", "updated_at": "2026-08-02T16:00:00Z"}])
        self.assertEqual(got["last"]["iid"], 8)

    def test_jobs_carry_the_service_name(self):
        got = cs.parse_jobs([{"name": "build-whisper", "stage": "build", "ref": "main",
                              "started_at": "2026-08-02T17:00:00Z"}])
        self.assertEqual(got[0]["name"], "build-whisper")
        self.assertEqual(got[0]["since"], 1785690000)


class TestBase64Contract(unittest.TestCase):
    def test_decodes_the_kestra_shared_value(self):
        with mock.patch.dict(os.environ,
                             {"T_B64": base64.b64encode(b"ghp_secret").decode()}):
            self.assertEqual(cs.b64_env("T_B64"), "ghp_secret")

    def test_raw_value_fails_loudly_and_names_kestra(self):
        """The failure mode that shipped agenda-stats degraded: a raw value used as-is
        would 401 forever and look like an empty estate."""
        with mock.patch.dict(os.environ, {"T_B64": "ghp_not_base64!!"}):
            with self.assertRaises(cs.SourceError) as ctx:
                cs.b64_env("T_B64")
            self.assertIn("Kestra", str(ctx.exception))


class TestSnapshotShape(unittest.TestCase):
    def test_missing_config_degrades_but_still_emits(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            snap = cs.snapshot()
        self.assertEqual(snap["schema"], cs.SCHEMA)
        self.assertTrue(snap["degraded"])
        self.assertEqual(snap["gitlab"], [])

    def test_unarmed_project_is_dark_not_broken(self):
        """A project whose token has not landed yet ships an explicit 'no token' row —
        the omada 'card ships dark until creds land' shape, never a silent gap."""
        with mock.patch.dict(os.environ, {}, clear=True):
            got = cs.collect_gitlab("https://g", [{"id": 3, "label": "manamesh",
                                                   "token_env": "NOPE"}], [])
        self.assertEqual(got[0]["degraded"], "no token")
        self.assertEqual(got[0]["running"], [])

    def test_b64_project_token_is_decoded_not_used_raw(self):
        """edgewalk's read_api token is shared with Kestra ⇒ base64 in sops. Using it
        verbatim would 401 and the project would look permanently idle."""
        seen = {}

        def fake(url, headers):
            seen["tok"] = headers.get("PRIVATE-TOKEN")
            return []

        env = {"GL": base64.b64encode(b"glpat-real").decode()}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            cs.collect_gitlab("https://g", [{"id": "e/e", "label": "edgewalk",
                                             "token_env": "GL", "b64": True}], [])
        self.assertEqual(seen["tok"], "glpat-real")

    def test_project_path_is_url_encoded(self):
        """`manamesh/manamesh` must reach the API as `manamesh%2Fmanamesh` — a bare
        slash makes it a different (nonexistent) route and every read 404s."""
        seen = []
        with mock.patch.dict(os.environ, {"GL": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json",
                                  side_effect=lambda u, h: seen.append(u) or []):
            cs.collect_gitlab("https://g", [{"id": "manamesh/manamesh",
                                             "token_env": "GL"}], [])
        self.assertTrue(all("projects/manamesh%2Fmanamesh/" in u for u in seen), seen)

    def test_no_token_ever_reaches_the_snapshot(self):
        """acc_hub is small but the JSON is served to every one of its browsers."""
        env = {"GITHUB_REPO": "o/r", "GITHUB_TOKEN_B64": base64.b64encode(
            b"ghp_topsecret").decode(), "GITLAB_URL": "https://g",
            "GITLAB_PROJECTS": json.dumps([{"id": 3, "label": "m",
                                            "token_env": "GL"}]),
            "GL": "glpat-alsosecret"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(cs, "_get_json",
                                  side_effect=cs.SourceError("HTTP 500: boom")):
            blob = json.dumps(cs.snapshot())
        self.assertNotIn("ghp_topsecret", blob)
        self.assertNotIn("glpat-alsosecret", blob)
        self.assertIn("HTTP 500", blob)   # the failure is still legible on the wall


if __name__ == "__main__":
    unittest.main()
