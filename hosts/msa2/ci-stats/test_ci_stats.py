"""Unit tests for ci-stats — no network.

Run:  python3 -m unittest discover -s hosts/msa2/ci-stats -v

Every pinned behaviour here is a way this collector could lie to a wall panel:
  * a re-run-green pipeline still showing red (latest-per-ref wins)
  * a queued pipeline counted as idle, when waiting on the ONE serial nixci runner is
    exactly the "CI is the bottleneck" signal the card exists for
  * a running pipeline blanking the "did the last image build pass" answer
  * ⭐ a red `main` hidden behind a newer green MR pipeline — `last` is newest-on-any-ref,
    so the gate's red rows must be an EXPLICIT list, never inferred from it (2026-08-09,
    when the forge row replaced the GitHub Actions half and `failing` came with it)
  * a Kestra-shared token used verbatim — those are stored BASE64, and v1 of
    agenda-stats shipped that bug to the wall as a plausible empty day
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


def pl(iid, status, ref="main", updated="2026-08-02T17:00:00Z", created=None,
       source="push"):
    """A GitLab pipeline row as the /pipelines LIST returns it — note it carries no
    `duration` field, which is why the gate median is measured created -> updated.
    `source` defaults to the gate's own door; web/trigger are Renovate sessions."""
    return {"iid": iid, "id": 900 + iid, "ref": ref, "status": status,
            "sha": f"sha{iid:03d}" + "0" * 34, "source": source,
            "web_url": f"https://forge/x/y/-/pipelines/{900 + iid}",
            "created_at": created or updated, "updated_at": updated}


class TestEpoch(unittest.TestCase):
    def test_zulu_and_offset_and_millis(self):
        self.assertEqual(cs._epoch("2026-08-02T17:00:00Z"), 1785690000)
        self.assertEqual(cs._epoch("2026-08-02T19:00:00+02:00"), 1785690000)
        self.assertEqual(cs._epoch("2026-08-02T17:17:59.498Z"), 1785691079)
        self.assertIsNone(cs._epoch(None))
        self.assertIsNone(cs._epoch("later"))


class TestGate(unittest.TestCase):
    """parse_gate — the half that replaced the GitHub Actions rows (2026-08-09).

    Same pinned behaviours parse_runs carried, re-expressed against GitLab pipelines:
    the wall must not keep a red row for a gate that was re-run green, must not age a
    fixed one forever, and must not invent an ETA from one lucky run.
    """

    def test_a_red_gate_is_not_hidden_by_a_newer_green_mr_pipeline(self):
        """⭐ The reason `failing` exists at all. `last` is the newest FINISHED pipeline
        on ANY ref, so a green MR pipeline landing after a red `main` makes `last` green
        — and a wall reading only `last` would call the gate healthy while `deploy` sits
        behind a broken build. This is the failure signal that came across with the
        Actions half; inferring it from `last` would have deleted it silently."""
        payload = [pl(9, "success", ref="pin/whisper"),
                   pl(8, "failed", ref="main")]
        self.assertEqual(cs.parse_pipelines(payload)["last"]["status"], "success")
        self.assertEqual([f["iid"] for f in cs.parse_gate(payload, "main", NOW)["failing"]],
                         [8])

    def test_rerun_green_hides_the_earlier_failure(self):
        """Newest-first: a gate re-run green must not keep a red row on the wall."""
        self.assertEqual(cs.parse_gate([pl(9, "success"), pl(8, "failed")],
                                       "main", NOW)["failing"], [])

    def test_a_green_gate_over_an_older_red_one_is_still_green(self):
        """The inverse of the trap above, and the reason only the NEWEST finished row is
        judged: yesterday's red must not resurface because it is still on the page."""
        got = cs.parse_gate([pl(9, "success"), pl(8, "failed"), pl(7, "failed")],
                            "main", NOW)
        self.assertEqual(got["failing"], [])

    def test_another_refs_failure_is_not_the_gate(self):
        """The gate is one ref. A red feature branch is the author's problem; this card
        is about what reaches the estate."""
        self.assertEqual(cs.parse_gate([pl(8, "failed", ref="hub/x")],
                                       "main", NOW)["failing"], [])

    def test_stale_failure_is_history_not_news(self):
        old = "2026-08-01T00:00:00Z"   # ~41 h before NOW, past FAIL_WINDOW_H
        self.assertEqual(cs.parse_gate([pl(8, "failed", updated=old)],
                                       "main", NOW)["failing"], [])

    def test_canceled_with_one_l_is_not_a_failure(self):
        """⭐ GitLab spells it `canceled`; the API rejects `cancelled` with HTTP 400
        (measured 2026-08-09). The GitHub spelling would fall through to the red branch
        and paint the wall on every cancel."""
        self.assertEqual(cs.parse_gate([pl(5, "canceled")], "main", NOW)["failing"], [])

    def test_skipped_is_not_red(self):
        self.assertEqual(cs.parse_gate([pl(5, "skipped")], "main", NOW)["failing"], [])

    def test_a_running_pipeline_is_neither_red_nor_a_sample(self):
        got = cs.parse_gate([pl(9, "running"), pl(8, "pending")], "main", NOW)
        self.assertEqual(got["failing"], [])
        self.assertIsNone(got["gate_typical_s"])

    def test_a_running_pipeline_does_not_shield_the_red_one_under_it(self):
        """A gate re-running after a failure is still a failed gate until it goes green
        — the running row is skipped, so the verdict is the newest FINISHED one."""
        got = cs.parse_gate([pl(9, "running"), pl(8, "failed")], "main", NOW)
        self.assertEqual([f["iid"] for f in got["failing"]], [8])

    def test_empty_payload_is_quiet(self):
        self.assertEqual(cs.parse_gate([], "main", NOW),
                         {"failing": [], "gate_typical_s": None})

    def test_gate_typical_is_the_median_of_green_gates_on_the_gate_ref_only(self):
        """The gate wagon's denominator: green pipelines on the gate ref, wall time
        created->updated (the LIST carries no `duration`), and every green pipeline is a
        sample rather than only the newest. Failures and other refs never skew it."""
        payload = [pl(n, "success", created="2026-08-02T17:00:00Z",
                      updated=f"2026-08-02T17:{m:02d}:00Z")
                   for n, m in ((9, 8), (8, 10), (7, 12))]
        payload += [pl(6, "failed", created="2026-08-02T17:00:00Z",
                       updated="2026-08-02T17:59:00Z"),
                    pl(5, "success", ref="hub/x", created="2026-08-02T17:00:00Z",
                       updated="2026-08-02T17:45:00Z")]
        self.assertEqual(cs.parse_gate(payload, "main", NOW)["gate_typical_s"], 10 * 60)

    def test_gate_typical_needs_three_samples_not_one_lucky_run(self):
        got = cs.parse_gate([pl(9, "success", created="2026-08-02T17:00:00Z",
                                updated="2026-08-02T17:09:00Z")], "main", NOW)
        self.assertIsNone(got["gate_typical_s"])

    def test_a_renovate_session_on_main_is_not_the_gate_verdict(self):
        """⭐ web/trigger pipelines land on ref `main` too (ci/forge-gate.yml's manual
        doors). A failed or canceled Renovate SESSION is a fact about discovery, never
        a gate verdict — reading it as one would page 'deploys are paused' over a
        button-press somebody cancelled."""
        got = cs.parse_gate([pl(9, "failed", source="trigger"), pl(8, "success")],
                            "main", NOW)
        self.assertEqual(got["failing"], [])

    def test_a_session_green_does_not_skew_the_gate_median(self):
        """A green Renovate session takes 20-30 min on the same ref; one of those in
        the median and the gate wagon's denominator triples."""
        payload = [pl(n, "success", created="2026-08-02T17:00:00Z",
                      updated=f"2026-08-02T17:{m:02d}:00Z")
                   for n, m in ((9, 8), (8, 10), (7, 12))]
        payload.append(pl(6, "success", source="web", created="2026-08-02T17:00:00Z",
                          updated="2026-08-02T17:30:00Z"))
        self.assertEqual(cs.parse_gate(payload, "main", NOW)["gate_typical_s"], 10 * 60)

    def test_gate_rows_carry_the_sha_the_walk_is_keyed_on(self):
        got = cs.parse_gate([pl(8, "failed")], "main", NOW)
        self.assertTrue(got["failing"][0]["sha"].startswith("sha008"))


class TestDelivery(unittest.TestCase):
    """collect_delivery — main..deploy, ported from the GitHub half unchanged in meaning.

    `main` merged, `deploy` build-verified, the distance between them is what the gate
    wagon carries. Every test here is a way the wall could show the wrong distance.
    """

    def _run(self, replies, was=None, deg=None):
        seen = []

        def fake(url, headers, cond=None):
            seen.append(url)
            for frag, val in replies.items():
                if frag in url:
                    if isinstance(val, Exception):
                        raise val
                    return val
            raise AssertionError(f"unstubbed call: {url}")

        with mock.patch.object(cs, "_get_json", side_effect=fake):
            out = cs.collect_delivery("https://f", "1", {}, ("main", "deploy"),
                                      deg if deg is not None else [], "forge",
                                      None, was)
        return out, seen

    def test_equal_tips_mean_nothing_is_at_the_gate_and_no_compare_is_made(self):
        out, seen = self._run({"branches/main": {"commit": {"id": "aaa"}},
                               "branches/deploy": {"commit": {"id": "aaa"}}})
        self.assertEqual(out, {"main_sha": "aaa", "deploy_sha": "aaa", "unverified": 0})
        self.assertFalse(any("compare" in u for u in seen), seen)

    def test_a_gap_is_counted_by_comparing(self):
        out, _ = self._run({"branches/main": {"commit": {"id": "bbb"}},
                            "branches/deploy": {"commit": {"id": "aaa"}},
                            "compare": {"commits": [{"id": "x"}, {"id": "y"}]}})
        self.assertEqual(out["unverified"], 2)
        self.assertEqual((out["main_sha"], out["deploy_sha"]), ("bbb", "aaa"))

    def test_the_compare_runs_deploy_to_main_not_the_other_way(self):
        """Backwards and the gate wagon reads 0 forever: `deploy` never leads `main`."""
        _, seen = self._run({"branches/main": {"commit": {"id": "bbb"}},
                             "branches/deploy": {"commit": {"id": "aaa"}},
                             "compare": {"commits": []}})
        cmp_url = next(u for u in seen if "compare" in u)
        self.assertIn("from=deploy", cmp_url)
        self.assertIn("to=main", cmp_url)

    def test_a_ref_read_that_fails_is_reported_never_published_as_null(self):
        deg = []
        out, _ = self._run({"branches/main": cs.SourceError("HTTP 404: gone"),
                            "branches/deploy": {"commit": {"id": "aaa"}}}, deg=deg)
        self.assertNotIn("main_sha", out)
        self.assertTrue(any("forge refs" in d for d in deg), deg)

    def test_a_branch_name_with_a_slash_is_url_encoded(self):
        """A release/x ref must reach the API as release%2Fx — a bare slash makes it a
        different (nonexistent) route and every read 404s."""
        seen = []

        def fake(url, headers, cond=None):
            seen.append(url)
            return {"commit": {"id": "aaa"}}

        with mock.patch.object(cs, "_get_json", side_effect=fake):
            cs.collect_delivery("https://f", "1", {}, ("release/x", "deploy"), [], "forge")
        self.assertTrue(any("branches/release%2Fx" in u for u in seen), seen)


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

    def test_rows_carry_identity_for_the_walk(self):
        """v3: `sha` keys the wall's walk, `id` reaches the per-pipeline jobs route,
        `source` tells a merge from a Renovate session."""
        got = cs.parse_pipelines([pl(9, "running", created="2026-08-02T17:00:00Z")])
        row = got["running"][0]
        self.assertEqual(row["id"], 909)
        self.assertTrue(row["sha"].startswith("sha009"))
        self.assertEqual(row["source"], "push")


class TestRecent(unittest.TestCase):
    """parse_pipelines' v4 `recent` — the wall's done/failed laps
    ([[hub-ci-done-strips]]). The rules are parse_gate's judgments re-applied to
    EVERY ref, plus the no-double rule for the delivery gate ref."""

    def test_a_fresh_green_ships_and_an_old_one_is_history(self):
        """The window bounds the wire: pl() is 400 s before NOW (inside), the old row
        far outside RECENT_WINDOW_S."""
        got = cs.parse_pipelines([pl(9, "success", ref="mr/9"),
                                  pl(3, "success", ref="mr/3",
                                     updated="2026-08-01T00:00:00Z")], NOW)
        self.assertEqual([r["iid"] for r in got["recent"]], [9])

    def test_without_a_clock_the_key_is_absent_not_empty(self):
        """v3 callers (and carried snapshots) read by presence — absent means
        "no laps", never a fabricated empty list from a judgment that never ran."""
        self.assertNotIn("recent", cs.parse_pipelines([pl(9, "success")]))

    def test_manual_is_blocked_not_failed_and_never_ships(self):
        """⭐ A pipeline whose remaining jobs are manual sits in `manual` — blocked on a
        human, not finished. The wall paints any non-green lap "failed" (app.js's done
        laps), so shipping it draws a red lap for a diagnostics door someone opened and
        did not fully play (measured 2026-08-30: claude:gate's pipelines on the mirror,
        the gate itself green). `last` may still say manual — the wall's own rule
        tolerates that — but `recent` must not carry it."""
        got = cs.parse_pipelines([pl(8, "manual", ref="main", source="api")], NOW)
        self.assertEqual(got["recent"], [])
        self.assertEqual(got["last"]["status"], "manual")

    def test_canceled_one_l_never_ships(self):
        """parse_gate's spelling lesson holds here too: GitLab spells it `canceled`,
        and a human changing their mind is not news for the wall."""
        got = cs.parse_pipelines([pl(9, "canceled", ref="mr/9")], NOW)
        self.assertEqual(got["recent"], [])

    def test_a_failed_row_buried_by_a_newer_pipeline_on_its_ref_never_ships(self):
        """⭐ The Renovate-rebase respawn guard (Daniel's sighting): GitLab spells an
        auto-canceled rebase `failed`, and the respawn — finished OR still running —
        is the same intent, so the corpse must not draw a red lap beside it."""
        got = cs.parse_pipelines([pl(9, "success", ref="renovate/x"),
                                  pl(8, "failed", ref="renovate/x")], NOW)
        self.assertEqual([r["iid"] for r in got["recent"]], [9])
        got = cs.parse_pipelines([pl(9, "running", ref="renovate/x"),
                                  pl(8, "failed", ref="renovate/x")], NOW)
        self.assertEqual(got["recent"], [])

    def test_a_fresh_failed_row_with_no_successor_ships_red(self):
        got = cs.parse_pipelines([pl(8, "failed", ref="mr/8")], NOW)
        self.assertEqual([(r["iid"], r["status"]) for r in got["recent"]],
                         [(8, "failed")])

    def test_only_the_newest_finished_row_per_ref_ships(self):
        """Two greens on one ref are one fact — the newest."""
        got = cs.parse_pipelines([pl(9, "success", ref="mr/9"),
                                  pl(8, "success", ref="mr/9")], NOW)
        self.assertEqual([r["iid"] for r in got["recent"]], [9])

    def test_a_green_gate_ships_its_own_lap(self):
        """The gate on main holds a lap like every finished pipeline ([[hub-finished-lap]],
        2026-09-29) — the fact the landing strip's `gate` station carried until Daniel
        cut it as a duplicate. Until then this ref never shipped at all."""
        got = cs.parse_pipelines([pl(9, "success", ref="main"),
                                  pl(8, "success", ref="mr/8")],
                                 NOW, gate_ref="main")
        self.assertEqual([r["iid"] for r in got["recent"]], [9, 8])

    def test_a_red_gate_never_ships(self):
        """The no-double rule, now for the red half alone: the red-gate strip owns a
        failed gate and holds it until a re-run, so a red `recent` twin would draw that
        failure twice — and then drop one copy after its lap while the other stayed."""
        got = cs.parse_pipelines([pl(9, "failed", ref="main"),
                                  pl(8, "failed", ref="mr/8")],
                                 NOW, gate_ref="main")
        self.assertEqual([r["iid"] for r in got["recent"]], [8])

    def test_a_success_behind_a_newer_live_walk_on_its_ref_still_ships(self):
        """Suppression-by-live is for red rows only: a green lap beside the ref's
        fresh walk is completion plus new work, not a duplicate."""
        got = cs.parse_pipelines([pl(9, "running", ref="mr/9"),
                                  pl(8, "success", ref="mr/9")], NOW)
        self.assertEqual([r["iid"] for r in got["recent"]], [8])

    def test_the_cap_bounds_a_mass_cancel_spree(self):
        payload = [pl(i, "success", ref=f"mr/{i}") for i in range(20, 8, -1)]
        got = cs.parse_pipelines(payload, NOW)
        self.assertEqual(len(got["recent"]), cs.RECENT_CAP)

    def test_rows_carry_identity_and_a_timestamp(self):
        r = cs.parse_pipelines([pl(9, "success", ref="mr/9")], NOW)["recent"][0]
        self.assertEqual((r["id"], r["ref"], r["sha"][:6], r["source"]),
                         (909, "mr/9", "sha009", "push"))
        self.assertEqual(r["at"], 1785690000)


class TestStages(unittest.TestCase):
    """parse_stages — one pipeline's jobs become the wall's cells. Every pin here is a
    way a stage bar could lie: a soft-failed note-poster reading as a red gate, a
    manual door making a stage read unfinished forever, stages in config order rather
    than the pipeline's own."""

    _ids = 0

    @classmethod
    def job(cls, name, stage, status, allow_failure=False,
            started="2026-08-02T17:00:00Z", jid=None):
        cls._ids += 1
        return {"id": jid if jid is not None else cls._ids, "name": name,
                "stage": stage, "status": status,
                "allow_failure": allow_failure, "started_at": started}

    def test_stage_order_is_the_pipelines_own(self):
        got = cs.parse_stages([self.job("tasks-lint", "lint", "success"),
                               self.job("flake-check", "check", "running"),
                               self.job("advance-deploy", "deploy", "created")])
        self.assertEqual([s["name"] for s in got], ["lint", "check", "deploy"])
        self.assertEqual([s["st"] for s in got], ["done", "on", "wait"])

    def test_the_api_pages_newest_first_and_the_order_survives(self):
        """⭐ /pipelines/:id/jobs returns jobs id-DESCENDING. Trusting payload order
        reversed every strip on the wall — completed cells piling up on the RIGHT,
        the active one walking left ("its running right to left", Daniel, on the
        serialized gate's maiden run). Creation ids are the truth; sort by them."""
        got = cs.parse_stages([
            self.job("advance-deploy", "deploy", "created", jid=903),
            self.job("flake-check", "check", "running", jid=902),
            self.job("tasks-lint", "lint", "success", jid=901)])
        self.assertEqual([s["name"] for s in got], ["lint", "check", "deploy"])

    def test_a_running_stage_speaks_its_job(self):
        got = cs.parse_stages([self.job("flake-check", "check", "running")])
        self.assertEqual(got[0]["job"]["name"], "flake-check")
        self.assertEqual(got[0]["job"]["since"], 1785690000)

    def test_an_allow_failure_job_cannot_redden_a_stage(self):
        """image-ident is allow_failure BY DESIGN (ci/forge-gate.yml): its pipeline
        stays green, so its stage must too — a red cell here would read as a paused
        estate over a note-poster hiccup."""
        got = cs.parse_stages([self.job("image-ident", "lint", "failed",
                                        allow_failure=True),
                               self.job("tasks-lint", "lint", "success")])
        self.assertEqual(got[0]["st"], "done")
        self.assertEqual(got[0]["done"], 2)

    def test_a_real_failure_reddens_and_names_the_culprit(self):
        got = cs.parse_stages([self.job("sops-guard", "lint", "failed"),
                               self.job("tasks-lint", "lint", "success")])
        self.assertEqual(got[0]["st"], "bad")
        self.assertEqual(got[0]["job"]["name"], "sops-guard")

    def test_manual_jobs_are_doors_not_work(self):
        """A `manual` job never runs unless pressed — counted, its stage would read
        1/2 done forever and the bar would never complete."""
        got = cs.parse_stages([self.job("tasks-lint", "lint", "success"),
                               self.job("renovate", "lint", "manual")])
        self.assertEqual(got[0]["total"], 1)
        self.assertEqual(got[0]["st"], "done")

    def test_pending_jobs_leave_the_stage_waiting(self):
        got = cs.parse_stages([self.job("flake-check", "check", "pending")])
        self.assertEqual(got[0]["st"], "wait")
        self.assertIsNone(got[0]["job"])

    def test_a_parallel_stage_lists_its_jobs_in_creation_order(self):
        """The forge gate since 2026-08-27: eleven jobs in one stage. One summary per
        stage drew the whole gate as a single node ([[hub-parallel-stage-nodes]]);
        the wall needs each job, in the order the pipeline created them, with its
        own state — a soft failure is `skip` (it ran, it does not count), never red."""
        got = cs.parse_stages([
            self.job("tofu-validate", "gate", "pending", jid=910),
            self.job("image-ident", "gate", "failed", allow_failure=True, jid=905),
            self.job("tasks-lint", "gate", "success", jid=902),
            self.job("flake-check", "gate", "running", jid=901),
            self.job("advance-deploy", "deploy", "created", jid=911)])
        gate, deploy = got
        self.assertEqual([j["name"] for j in gate["jobs"]],
                         ["flake-check", "tasks-lint", "image-ident", "tofu-validate"])
        self.assertEqual([j["st"] for j in gate["jobs"]], ["on", "done", "skip", "wait"])
        self.assertEqual(gate["jobs"][0]["since"], 1785690000)
        self.assertEqual((gate["st"], gate["done"], gate["total"]), ("on", 2, 4))
        self.assertEqual(gate["job"]["name"], "flake-check")
        self.assertNotIn("jobs", deploy)          # one job: the summary IS the job

    def test_a_real_failure_inside_a_parallel_stage_is_the_red_node(self):
        got = cs.parse_stages([self.job("sops-guard", "gate", "failed", jid=920),
                               self.job("tasks-lint", "gate", "success", jid=921)])
        self.assertEqual([j["st"] for j in got[0]["jobs"]], ["bad", "done"])
        self.assertEqual(got[0]["st"], "bad")


class TestMrs(unittest.TestCase):
    """parse_mrs — the MR count. The lane/hopper parsing retired 2026-08-18 with the
    update train (ADR-0073); `open` counts everything, drafts and humans included."""

    @staticmethod
    def mr(iid, branch="task/x", labels=(), draft=False,
           created="2026-08-02T17:00:00Z", title=None):
        return {"iid": iid, "source_branch": branch, "labels": list(labels),
                "draft": draft, "created_at": created,
                "title": title or f"mr {iid}"}

    def test_open_counts_every_mr_including_drafts(self):
        got = cs.parse_mrs([self.mr(5, branch="task/forge-wall-stats"),
                            self.mr(6, branch="fix/tts"),
                            self.mr(7, draft=True)])
        self.assertEqual(got, {"open": 3})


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
        env = {"GITLAB_URL": "https://g",
               "GITLAB_PROJECTS": json.dumps([
                   {"id": 3, "label": "m", "token_env": "GL"},
                   {"id": 1, "label": "forge", "token_env": "GLF",
                    "url": "https://f", "delivery": True}]),
               "GL": "glpat-alsosecret", "GLF": "glpat-forgesecret"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(cs, "_get_json",
                                  side_effect=cs.SourceError("HTTP 500: boom")):
            blob = json.dumps(cs.snapshot())
        self.assertNotIn("glpat-alsosecret", blob)
        self.assertNotIn("glpat-forgesecret", blob)
        self.assertIn("HTTP 500", blob)   # the failure is still legible on the wall

    def test_the_snapshot_no_longer_carries_a_github_section(self):
        """[[forge-train-and-bots]] step 4. The wall reads `ci.github.*` through optional
        chaining, so an ABSENT section degrades correctly where a frozen one lied — the
        delivery card's inStep collapses to null instead of a permanent false. Pinned so
        a later change cannot quietly reintroduce a half nothing feeds."""
        with mock.patch.dict(os.environ, {"GITLAB_PROJECTS": "[]"}, clear=True):
            snap = cs.snapshot()
        self.assertNotIn("github", snap)
        self.assertEqual(snap["schema"], "ci-stats/v5")

    def test_the_delivery_flag_reaches_the_wire(self):
        """v3: the wall finds the delivery row BY flag (forge-wall-stats's own brief) —
        until now the flag lived only in this collector's config and consumers quietly
        keyed on the label, which a relabel would have broken silently."""
        with mock.patch.dict(os.environ, {"GL": "t", "GLF": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json",
                                  side_effect=lambda u, h, c=None: []):
            got = cs.collect_gitlab("https://g", [
                {"id": 3, "label": "m", "token_env": "GL"},
                {"id": 1, "label": "forge", "token_env": "GLF",
                 "url": "https://f", "delivery": True}], [])
        self.assertNotIn("delivery", got[0])
        self.assertIs(got[1]["delivery"], True)

    def test_the_delivery_row_reads_mrs_and_a_plain_row_does_not(self):
        seen = []

        def fake(url, headers, c=None):
            seen.append(url)
            if "merge_requests" in url:
                return [TestMrs.mr(1, branch="fix/tts")]
            return []

        with mock.patch.dict(os.environ, {"GL": "t", "GLF": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            got = cs.collect_gitlab("https://g", [
                {"id": 3, "label": "m", "token_env": "GL"},
                {"id": 1, "label": "forge", "token_env": "GLF",
                 "url": "https://f", "delivery": True}], [])
        mr_urls = [u for u in seen if "merge_requests" in u]
        self.assertEqual(len(mr_urls), 1)
        self.assertIn("https://f/", mr_urls[0])
        self.assertEqual(got[1]["mrs"], {"open": 1})
        self.assertNotIn("mrs", got[0])

    def test_unchanged_mrs_are_carried_forward(self):
        """The MR page 304s most of the day; the count must ride through, not blank."""
        prev = {"project": "forge", "mrs": {"open": 4}}
        with mock.patch.dict(os.environ, {"GLF": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=cs.NotModified("u")):
            got = cs.collect_gitlab("https://f", [
                {"id": 1, "label": "forge", "token_env": "GLF", "delivery": True}], [],
                cs.Conditional(None), [prev], {}, 1_000_000)
        self.assertEqual(got[0]["mrs"]["open"], 4)


class TestSchemaGuard(unittest.TestCase):
    """⭐ A 304 reuses what the LAST run judged, so the last run must have been this code.
    On 2026-09-29 the landing that let the gate ref's green row into `recent` carried the
    old code's `recent` through every 304 until the gate's pipeline had aged out of it, and
    the gate's first lap never drew ([[hub-finished-lap]]). A snapshot written under another
    schema is no snapshot: one unconditional pass, every row judged again."""

    def _run(self, prev_schema):
        import tempfile
        prev_rows = [{"project": "forge", "recent": []}]
        seen = {}

        def fake(base, projects, degraded, cond, was, norms, now):
            seen.update(conditional=cond.enabled, was=was)
            return []

        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "latest.json")
            with open(out, "w") as fh:
                json.dump({"schema": prev_schema, "gitlab": prev_rows}, fh)
            env = {"GITLAB_URL": "https://f", "GITLAB_PROJECTS": json.dumps(
                [{"id": 1, "label": "forge", "token_env": "GLF", "delivery": True}])}
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(cs, "collect_gitlab", side_effect=fake):
                cs.snapshot(out, d)
        return seen, prev_rows

    def test_a_snapshot_of_this_schema_is_reused(self):
        seen, prev_rows = self._run(cs.SCHEMA)
        self.assertTrue(seen["conditional"])
        self.assertEqual(seen["was"], prev_rows)

    def test_a_snapshot_of_another_schema_is_judged_again(self):
        seen, _ = self._run("ci-stats/v4")
        self.assertFalse(seen["conditional"])
        self.assertIsNone(seen["was"])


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

    def _delivery_project(self):
        return [{"id": 1, "label": "forge", "token_env": "GLF", "delivery": True}]

    def _carry(self, prev_entry, now):
        """A whole delivery project read where every call answers 304."""
        with mock.patch.dict(os.environ, {"GLF": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=cs.NotModified("u")):
            return cs.collect_gitlab("https://f", self._delivery_project(), [],
                                     cs.Conditional(None), [prev_entry], {}, now)[0]

    def test_unchanged_pipelines_are_carried_forward(self):
        out = self._carry({"project": "forge", "running": [{"iid": 9}], "last": {"iid": 8},
                           "failing": [], "gate_typical_s": 555}, 1_000_000)
        self.assertEqual(out["running"], [{"iid": 9}])
        self.assertEqual(out["last"], {"iid": 8})
        self.assertEqual(out["gate_typical_s"], 555)   # the wagon keeps its denominator

    def test_a_carried_failure_still_ages_out_of_its_window(self):
        """⭐ The trap: `failing` means "red in the last 12 h". On a project quiet for
        13 hours the ETag never changes, so a copied row would sit on the wall forever —
        naming a gate that was fixed and re-run green last night."""
        now = 1_000_000
        out = self._carry({"project": "forge", "running": [], "failing": [
            {"iid": 1, "at": now - 13 * 3600},
            {"iid": 2, "at": now - 3600},
        ]}, now)
        self.assertEqual([f["iid"] for f in out["failing"]], [2])

    def test_both_refs_unchanged_carries_the_delivery_gap(self):
        prev = {"project": "forge", "main_sha": "aaa", "deploy_sha": "bbb",
                "unverified": 2}
        calls = []

        def fake(url, headers, cond=None):
            calls.append(url)
            raise cs.NotModified(url)

        with mock.patch.dict(os.environ, {"GLF": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            out = cs.collect_gitlab("https://f", self._delivery_project(), [],
                                    cs.Conditional(None), [prev], {}, 1)[0]
        self.assertEqual(out["unverified"], 2)
        # …and no compare call was made for a gap that cannot have changed.
        self.assertFalse(any("compare" in u for u in calls), calls)

    def test_a_ref_304_with_no_remembered_sha_is_reported_not_guessed(self):
        # The ETag file outliving latest.json must not silently publish a null sha.
        deg = []
        with mock.patch.dict(os.environ, {"GLF": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=cs.NotModified("u")):
            out = cs.collect_gitlab("https://f", self._delivery_project(), deg,
                                    cs.Conditional(None), [], {}, 1)[0]
        self.assertNotIn("main_sha", out)
        self.assertTrue(any("refs" in d for d in deg), deg)

    def test_a_plain_project_never_pays_for_the_delivery_reads(self):
        """Only the project that IS the delivery path reads refs — edgewalk and the
        image-build mirror would each add two calls a minute for a gap they do not have."""
        seen = []
        with mock.patch.dict(os.environ, {"GL": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json",
                                  side_effect=lambda u, h, c=None: seen.append(u) or []):
            cs.collect_gitlab("https://g", [{"id": 3, "label": "m", "token_env": "GL"}], [])
        self.assertFalse(any("branches" in u or "compare" in u for u in seen), seen)
        self.assertTrue(any(f"per_page={cs.PIPELINES_PER_PAGE}" in u for u in seen), seen)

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


class TestStageReads(unittest.TestCase):
    """v3's idle-cost discipline: job-level reads exist ONLY while a pipeline is live,
    one conditional read per live pipeline — the same skip that retired the v2
    running-jobs call."""

    def _run(self, pipelines, jobs=None, prev=None, cond=None):
        seen = []

        def fake(url, headers, c=None):
            seen.append(url)
            if "/pipelines?" in url:
                return pipelines
            if "/pipelines/" in url and "/jobs" in url:
                return jobs or []
            return []

        with mock.patch.dict(os.environ, {"GL": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            out = cs.collect_gitlab("https://g", [{"id": 3, "label": "m",
                                                   "token_env": "GL"}], [],
                                    cond, prev, {}, 1_000_000)
        return out, seen

    def test_an_idle_project_reads_no_jobs_at_all(self):
        _, seen = self._run([pl(9, "success")])
        self.assertFalse(any("/pipelines/" in u and "/jobs" in u for u in seen), seen)

    def test_a_live_pipeline_gets_its_stage_cells(self):
        out, seen = self._run([pl(10, "running")],
                              jobs=[TestStages.job("flake-check", "check", "running")])
        self.assertTrue(any(u.endswith(
            f"/pipelines/910/jobs?per_page={cs.STAGE_JOBS_PER_PAGE}") for u in seen), seen)
        self.assertEqual(out[0]["running"][0]["stages"][0]["name"], "check")

    def test_a_pipeline_flood_is_capped(self):
        """Auto-cancel racing a push burst can leave many rows live at once; the tick
        must not turn into a dozen job reads."""
        _, seen = self._run([pl(n, "running") for n in range(20, 26)])
        self.assertEqual(sum("/pipelines/9" in u and "/jobs" in u for u in seen),
                         cs.MAX_STAGE_PIPELINES)

    def test_a_304_on_the_jobs_read_carries_the_previous_cells(self):
        def fake(url, headers, c=None):
            if "/pipelines?" in url:
                return [pl(10, "running")]
            raise cs.NotModified(url)

        prev = [{"project": "m", "running": [
            {"iid": 10, "id": 910, "stages": [{"name": "check", "st": "on"}]}]}]
        with mock.patch.dict(os.environ, {"GL": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            out = cs.collect_gitlab("https://g", [{"id": 3, "label": "m",
                                                   "token_env": "GL"}], [],
                                    None, prev, {}, 1_000_000)
        self.assertEqual(out[0]["running"][0]["stages"][0]["name"], "check")

    def test_a_finished_pipelines_stage_etag_is_pruned(self):
        """A pipeline id never recurs — an unpruned key per pipeline would grow the
        ETag memory forever, and the v2 running-jobs key is the same kind of leftover."""
        cond = cs.Conditional(None)
        dead = (f"https://g/api/v4/projects/3/pipelines/777/jobs"
                f"?per_page={cs.STAGE_JOBS_PER_PAGE}")
        legacy = "https://g/api/v4/projects/3/jobs?scope[]=running&per_page=10"
        cond.tags[dead] = 'W/"old"'
        cond.tags[legacy] = 'W/"older"'
        self._run([pl(9, "success")], cond=cond)
        self.assertNotIn(dead, cond.tags)
        self.assertNotIn(legacy, cond.tags)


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

    def test_a_speaking_job_carries_its_norm_to_the_wall(self):
        """The stage cell's "2m of ~11m": the norm rides the stage's speaking job."""
        def fake(url, headers, c=None):
            if "/pipelines?" in url:
                return [pl(4, "running")]
            if "/pipelines/" in url and "/jobs" in url:
                return [TestStages.job("build-whisper", "build", "running")]
            return [{"name": "build-whisper", "duration": 660}]

        norms = {}
        with mock.patch.dict(os.environ, {"GL": "t"}, clear=True), \
                mock.patch.object(cs, "_get_json", side_effect=fake):
            out = cs.collect_gitlab("https://g", [{"id": 3, "label": "m",
                                                   "token_env": "GL"}], [],
                                    None, None, norms, 1_000_000)
        self.assertEqual(out[0]["running"][0]["stages"][0]["job"]["typical_s"], 660)
        self.assertIn("m", norms)   # …and it is remembered for the next run


if __name__ == "__main__":
    unittest.main()
