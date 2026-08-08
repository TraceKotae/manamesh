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
import io
import json
import os
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ci_stats as cs  # noqa: E402

NOW = 1785690400  # 2026-08-02T17:06:40Z


def run(name, number, status, conclusion, branch="main",
        updated="2026-08-02T17:00:00Z", started=None):
    return {"name": name, "run_number": number, "status": status,
            "conclusion": conclusion, "head_branch": branch, "event": "push",
            "html_url": f"https://github.com/x/y/actions/runs/{number}",
            "run_started_at": started or updated, "created_at": started or updated,
            "updated_at": updated}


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
        self.assertEqual(cs.parse_runs({}, NOW), {"running": [], "failing": [],
                                                  "ok": 0, "gate_typical_s": None})

    def test_gate_typical_is_the_median_of_green_main_gates_only(self):
        """The gate wagon's denominator: green flake-check on MAIN, wall time
        started->updated, dedup-independent (every green run is a sample, not just
        the latest). Failures, other branches and other workflows never skew it."""
        runs = [run("flake-check", n, "completed", "success",
                    started="2026-08-02T17:00:00Z",
                    updated=f"2026-08-02T17:{m:02d}:00Z")
                for n, m in ((9, 8), (8, 10), (7, 12))]
        runs += [run("flake-check", 6, "completed", "failure",
                     started="2026-08-02T17:00:00Z", updated="2026-08-02T17:59:00Z"),
                 run("flake-check", 5, "completed", "success", branch="hub/x",
                     started="2026-08-02T17:00:00Z", updated="2026-08-02T17:45:00Z"),
                 run("image-ident", 4, "completed", "success",
                     started="2026-08-02T17:00:00Z", updated="2026-08-02T17:30:00Z")]
        self.assertEqual(cs.parse_runs({"workflow_runs": runs}, NOW)["gate_typical_s"],
                         10 * 60)

    def test_gate_typical_needs_three_samples_not_one_lucky_run(self):
        got = cs.parse_runs({"workflow_runs": [
            run("flake-check", 9, "completed", "success",
                started="2026-08-02T17:00:00Z", updated="2026-08-02T17:09:00Z")]}, NOW)
        self.assertIsNone(got["gate_typical_s"])


class TestPulls(unittest.TestCase):
    def _pr(self, n, login, labels, head="update/x", created=""):
        return {"number": n, "title": f"pr {n}", "user": {"login": login},
                "labels": [{"name": x} for x in labels], "head": {"ref": head},
                "created_at": created}

    def test_splits_bot_queue_from_what_waits_on_a_human(self):
        got = cs.parse_pulls([
            self._pr(1, "manamesh-renovate[bot]", ["update/t0"]),
            self._pr(2, "manamesh-renovate[bot]", ["update/t2"]),
            self._pr(3, "manamesh-pinbot[bot]", []),
            self._pr(4, "Daniel", ["update/t1"])])
        self.assertEqual((got["open"], got["bot"], got["waiting"]), (4, 3, 1))
        self.assertEqual(got["waiting_titles"], ["#2 pr 2"])

    def test_queue_counts_what_the_train_takes_alone(self):
        """The hopper's number — the label half of eligible(): pin/t0/safe-t1 ride.
        t2 vetoes absolutely (labels are ADDITIVE, the #709 accident: t0+t2 fires
        both renovate rules and must read as t2) and t1-manual re-routes to Daniel."""
        got = cs.parse_pulls([
            self._pr(1, "manamesh-pinbot[bot]", [], head="pin/whisper-app"),
            self._pr(2, "manamesh-renovate[bot]", ["update/t0"]),
            self._pr(3, "manamesh-renovate[bot]", ["update/t1"]),
            self._pr(4, "manamesh-renovate[bot]", ["update/t1", "update/t1-manual"]),
            self._pr(5, "manamesh-renovate[bot]", ["update/t0", "update/t2"]),
            self._pr(6, "Daniel", ["update/t0"])])
        self.assertEqual(got["queue"], 3)
        self.assertEqual((got["open"], got["bot"], got["waiting"]), (6, 5, 2))

    def test_queue_prs_ride_in_the_trains_own_order(self):
        """Row one is the PR the next tick actually takes: pins first, then t0,
        then safe t1 — oldest first within a class (ADR-0056) — capped at three
        with `queue` still counting all of them."""
        got = cs.parse_pulls([
            self._pr(1, "manamesh-renovate[bot]", ["update/t1"],
                     created="2026-08-01T00:00:00Z"),
            self._pr(2, "manamesh-renovate[bot]", ["update/t0"],
                     created="2026-08-03T00:00:00Z"),
            self._pr(3, "manamesh-renovate[bot]", ["update/t0"],
                     created="2026-08-02T00:00:00Z"),
            self._pr(4, "manamesh-pinbot[bot]", [], head="pin/whisper-app",
                     created="2026-08-04T00:00:00Z")])
        self.assertEqual([(p["n"], p["lane"]) for p in got["queue_prs"]],
                         [(4, "pin"), (3, "t0"), (2, "t0")])
        self.assertEqual(got["queue"], 4)   # the t1 is counted, capped out of the list

    def test_build_inputs_without_probes_wait_on_a_human(self):
        """The branch-suffix half (2026-08-07, the first attended session's tail):
        craig's and dnd-worker's build inputs carry update/t1 but the train never
        takes them — only FUNC_PROBE services ride end-to-end; the rest is the
        two-phase class and belongs in `waiting`, not the hopper."""
        got = cs.parse_pulls([
            self._pr(1, "manamesh-renovate[bot]", ["update/t1"],
                     head="renovate/craig-build-inputs"),
            self._pr(2, "manamesh-renovate[bot]", ["update/t1"],
                     head="renovate/claude-usage-build-inputs"),
            self._pr(3, "manamesh-renovate[bot]", ["update/t1"],
                     head="renovate/dnd-worker-build-inputs")])
        self.assertEqual(got["queue"], 1)
        self.assertEqual(got["waiting"], 2)
        self.assertEqual([p["n"] for p in got["queue_prs"]], [2])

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

    def test_forge_project_uses_its_own_instance_url(self):
        """ADR-0070: the architecture forge is a SECOND GitLab instance. A project
        carrying `url` must be read from there while its siblings stay on GITLAB_URL —
        one collector, two instances; a base-URL mixup would read the wrong forge's
        pipelines and the wall would lie about the deploy gate."""
        seen = []

        def fake(url, headers, cond=None):
            seen.append(url)
            return []

        env = {"A": "glpat-a", "B": "glpat-b"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            cs.collect_gitlab("https://gitlab.manamesh.org",
                              [{"id": "manamesh/manamesh", "label": "manamesh",
                                "token_env": "A"},
                               {"id": "architecture/manamesh", "label": "forge",
                                "token_env": "B",
                                "url": "https://forge.manamesh.org"}], [])
        self.assertTrue(seen[0].startswith(
            "https://gitlab.manamesh.org/api/v4/projects/manamesh%2Fmanamesh/"))
        self.assertTrue(any(u.startswith(
            "https://forge.manamesh.org/api/v4/projects/architecture%2Fmanamesh/")
            for u in seen))

    def test_b64_project_token_is_decoded_not_used_raw(self):
        """edgewalk's read_api token is shared with Kestra ⇒ base64 in sops. Using it
        verbatim would 401 and the project would look permanently idle."""
        seen = {}

        def fake(url, headers, cond=None):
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
                                  side_effect=lambda u, h, c=None: seen.append(u) or []):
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


class TestConditionalReads(unittest.TestCase):
    """A 304 costs no rate limit (measured 2026-08-02) — but only if "unchanged"
    reliably means "reuse what you already had". Everything that could quietly turn
    that into "show nothing" or "show it forever" is pinned here."""

    def test_no_previous_snapshot_means_no_conditional_headers(self):
        # A 304 would otherwise mean "reuse" with nothing to reuse, and the card would
        # go blank on the first run after latest.json is lost.
        cond = cs.Conditional("/tmp/nowhere.json", enabled=False)
        cond.tags["u"] = 'W/"x"'
        self.assertEqual(cond.headers_for("u"), {})

    def test_unchanged_runs_are_carried_forward(self):
        prev = {"running": [{"name": "flake-check"}], "failing": [], "ok": 12,
                "gate_typical_s": 555}
        deg = []
        with mock.patch.object(cs, "_get_json", side_effect=cs.NotModified("u")):
            out = cs.collect_github("o/r", "t", 1_000_000, deg, None, prev)
        self.assertEqual(out["running"], prev["running"])
        self.assertEqual(out["ok"], 12)
        self.assertEqual(out["gate_typical_s"], 555)   # the wagon keeps its denominator

    def test_a_carried_failure_still_ages_out_of_its_window(self):
        """⭐ The trap: `failing` means "red in the last 12 h". On a repo that is quiet
        for 13 hours the ETag never changes, so a copied row would sit on the wall
        forever — naming a branch that was fixed and force-pushed last night."""
        now = 1_000_000
        prev = {"running": [], "ok": 3, "failing": [
            {"name": "old", "at": now - 13 * 3600},
            {"name": "recent", "at": now - 3600},
        ]}
        with mock.patch.object(cs, "_get_json", side_effect=cs.NotModified("u")):
            out = cs.collect_github("o/r", "t", now, [], None, prev)
        self.assertEqual([f["name"] for f in out["failing"]], ["recent"])

    def test_both_refs_unchanged_carries_the_delivery_gap(self):
        prev = {"main_sha": "aaa", "deploy_sha": "bbb", "unverified": 2}
        calls = []

        def fake(url, headers, cond=None):
            calls.append(url)
            raise cs.NotModified(url)

        with mock.patch.object(cs, "_get_json", side_effect=fake):
            out = cs.collect_github("o/r", "t", 1, [], None, prev)
        self.assertEqual(out["unverified"], 2)
        # …and no compare call was made for a gap that cannot have changed.
        self.assertFalse(any("/compare/" in u for u in calls))

    def test_a_ref_304_with_no_remembered_sha_is_reported_not_guessed(self):
        # The ETag file outliving latest.json must not silently publish a null sha.
        deg = []
        with mock.patch.object(cs, "_get_json", side_effect=cs.NotModified("u")):
            out = cs.collect_github("o/r", "t", 1, deg, None, {})
        self.assertNotIn("main_sha", out)
        self.assertTrue(any("refs" in d for d in deg), deg)

    def test_an_error_drops_the_etag(self):
        """Holding an ETag for a resource we could not read would keep answering
        "unchanged" about a state we never actually saw."""
        cond = cs.Conditional(None)
        cond.tags["https://x/y"] = 'W/"stale"'
        err = urllib.error.HTTPError("https://x/y", 500, "boom", {}, io.BytesIO(b"nope"))
        with mock.patch.object(cs.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(cs.SourceError):
                cs._get_json("https://x/y", {}, cond)
        self.assertNotIn("https://x/y", cond.tags)


class TestSkipJobsWhenIdle(unittest.TestCase):
    def _run(self, pipelines, prev=None, cond=None):
        seen = []

        def fake(url, headers, c=None):
            seen.append(url)
            return pipelines if "/pipelines" in url else []

        with mock.patch.dict(os.environ, {"GL": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            out = cs.collect_gitlab("https://g", [{"id": 3, "label": "m",
                                                   "token_env": "GL"}], [],
                                    cond, prev, {}, 1_000_000)
        return out, seen

    def test_idle_project_never_asks_for_running_jobs(self):
        out, seen = self._run([{"iid": 9, "status": "success", "updated_at": None}])
        self.assertEqual(out[0]["jobs"], [])
        self.assertFalse(any("scope" in u for u in seen), seen)

    def test_a_live_pipeline_does_ask(self):
        out, seen = self._run([{"iid": 10, "status": "running", "created_at": None}])
        self.assertTrue(any("scope" in u for u in seen), seen)

    def test_going_idle_drops_the_jobs_etag(self):
        # Otherwise the next build's first poll is answered "unchanged" against a
        # job list from whenever the previous build ended.
        cond = cs.Conditional(None)
        url = "https://g/api/v4/projects/3/jobs?scope[]=running&per_page=10"
        cond.tags[url] = 'W/"old"'
        self._run([{"iid": 9, "status": "success"}], cond=cond)
        self.assertNotIn(url, cond.tags)


class TestJobNorms(unittest.TestCase):
    """"4m" is a fact; "4m of ~11m" is an answer. The norms are what make the
    difference, and they must never cost anything while the estate is idle."""

    def test_median_ignores_a_contended_outlier(self):
        got = cs.parse_norms([{"name": "build-whisper", "duration": d}
                              for d in (600, 640, 660, 2400)])
        self.assertEqual(got["build-whisper"]["median_s"], 650)

    def test_jobs_without_a_duration_are_skipped(self):
        got = cs.parse_norms([{"name": "x", "duration": None},
                              {"name": "x", "duration": 0}, {"name": "x", "duration": 10}])
        self.assertEqual(got["x"], {"median_s": 10, "samples": 1})

    def test_never_fetched_while_nothing_is_running(self):
        self.assertFalse(cs.norms_due({}, set(), 1_000_000))

    def test_an_unknown_job_name_refetches_but_not_every_minute(self):
        now = 1_000_000
        entry = {"fetched_at": now - 60, "by_name": {"build-a": {"median_s": 5}}}
        self.assertFalse(cs.norms_due(entry, {"build-b"}, now))     # inside the floor
        entry["fetched_at"] = now - cs.NORMS_FLOOR_S - 1
        self.assertTrue(cs.norms_due(entry, {"build-b"}, now))
        self.assertFalse(cs.norms_due(entry, {"build-a"}, now))     # known: no refetch

    def test_stale_norms_refresh_even_when_every_name_is_known(self):
        now = 1_000_000
        entry = {"fetched_at": now - cs.NORMS_TTL_S - 1, "by_name": {"a": {"median_s": 5}}}
        self.assertTrue(cs.norms_due(entry, {"a"}, now))

    def test_a_running_job_carries_its_norm_to_the_wall(self):
        def fake(url, headers, c=None):
            if "/pipelines" in url:
                return [{"iid": 4, "status": "running"}]
            if "scope[]=running" in url:
                return [{"name": "build-whisper", "stage": "build", "ref": "main"}]
            return [{"name": "build-whisper", "duration": 660}]

        norms = {}
        with mock.patch.dict(os.environ, {"GL": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            out = cs.collect_gitlab("https://g", [{"id": 3, "label": "m",
                                                   "token_env": "GL"}], [],
                                    None, None, norms, 1_000_000)
        self.assertEqual(out[0]["jobs"][0]["typical_s"], 660)
        self.assertIn("m", norms)   # …and it is remembered for the next run


if __name__ == "__main__":
    unittest.main()
