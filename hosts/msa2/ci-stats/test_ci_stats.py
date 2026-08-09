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


def pl(iid, status, ref="main", updated="2026-08-02T17:00:00Z", created=None):
    """A GitLab pipeline row as the /pipelines LIST returns it — note it carries no
    `duration` field, which is why the gate median is measured created -> updated."""
    return {"iid": iid, "id": 900 + iid, "ref": ref, "status": status,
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
        self.assertEqual(snap["schema"], "ci-stats/v2")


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
