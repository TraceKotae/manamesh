"""Unit tests for `pi_round_jobs` — round 2's walk as ADR-0081 job records.

Its own file rather than an eighteenth class in test_hoststats.py: this is the
contract's first producer and the emit rule below is the load-bearing part of it.

Run:  python3 -m unittest discover -s hosts/msa2/hoststats -v
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hoststats as hs  # noqa: E402

TOP = "/nix/store/aaa-nixos-system-wallpi-26.05"


def a_round(boxes, started="2026-08-28T14:58:44Z"):
    return {"pi_round": {"started": started, "boxes": boxes}}


def manifest(box="wallpi", top=TOP):
    return {"targets": {box: {"toplevel": top}}}


def acts_of(jobs, i=0):
    return [(a["name"], a["st"]) for a in jobs[i]["acts"]]


class TestNothingToDraw(unittest.TestCase):
    def test_no_press_no_round_no_boxes(self):
        for arg in (None, {}, {"pi_round": None}, {"pi_round": {"boxes": {}}}):
            self.assertEqual(hs.pi_round_jobs(arg, {}, {}), [], repr(arg))

    def test_finished_round_all_committed_emits_nothing(self):
        """Absence is the green signal — the wall's first law, the contract's too."""
        self.assertEqual(
            hs.pi_round_jobs(a_round({"wallpi": {"stage": "committed"}}), {}, {}), [])


class TestABoxThatIsNotAnObject(unittest.TestCase):
    def test_it_reads_as_a_box_with_no_stage_and_the_tick_survives(self):
        """The press writes every box as an object. If one ever is not, this function must
        still return: it runs inside hoststats' snapshot, and an exception there is a tick
        that writes nothing — the whole wall on a stale feed over one malformed entry. Found
        by running random rounds through it, 2026-10-01; the loop already tolerated such a
        box and the `moving` line above it did not."""
        r = a_round({"wallpi": "junk", "forgepi": {"stage": "building", "tip": "a" * 40}})
        jobs = {j["host"]: j for j in hs.pi_round_jobs(r, {}, {})}
        self.assertEqual(sorted(jobs), ["forgepi", "wallpi"])
        self.assertEqual(acts_of([jobs["wallpi"]])[0], ("merged", "wait"))
        concluded = a_round({"wallpi": "junk"})
        concluded["pi_round"]["verdict"] = "red"
        self.assertEqual([j["host"] for j in hs.pi_round_jobs(concluded, {}, {})], ["wallpi"])


class TestConcludedRound(unittest.TestCase):
    """2026-09-23: the round red on its stall bound while boxes sat at `building` /
    `waiting-builder`; the lane landed every box overnight, and the wall kept drawing
    the frozen walk because those stages alone read as 'still moving'."""

    def red_round(self):
        r = a_round({"wallpi": {"stage": "building", "tip": "a" * 40},
                     "forgepi": {"stage": "waiting-builder", "tip": "b" * 40}})
        r["pi_round"]["verdict"] = "red"
        return r

    def test_a_verdict_ends_the_walk_and_landed_boxes_drop(self):
        pib = {"targets": {"wallpi": {"toplevel": TOP}, "forgepi": {"toplevel": TOP + "f"}}}
        pis = {"wallpi": {"current_system": TOP}, "forgepi": {"current_system": TOP + "f"}}
        self.assertEqual(hs.pi_round_jobs(self.red_round(), pis, pib), [])

    def test_a_box_still_off_its_toplevel_stays_after_the_verdict(self):
        pib = {"targets": {"wallpi": {"toplevel": TOP}, "forgepi": {"toplevel": TOP + "f"}}}
        pis = {"wallpi": {"current_system": TOP}, "forgepi": {"current_system": TOP + "old"}}
        self.assertEqual([j["host"] for j in hs.pi_round_jobs(self.red_round(), pis, pib)],
                         ["forgepi"])

    def test_an_unverifiable_box_stays_after_the_verdict(self):
        self.assertEqual(sorted(j["host"] for j in hs.pi_round_jobs(self.red_round(), {}, {})),
                         ["forgepi", "wallpi"])


class TestLiveRound(unittest.TestCase):
    def test_moving_round_emits_every_box_including_a_finished_one(self):
        """While the round has work outstanding it reads as a SET, so a box that is
        already done still shows its completed walk beside the ones still moving."""
        r = a_round({"wallpi": {"stage": "committed"},
                     "forgepi": {"stage": "downloading", "tip": "b" * 40}})
        self.assertEqual(sorted(j["host"] for j in hs.pi_round_jobs(r, {}, {})),
                         ["forgepi", "wallpi"])

    def test_host_is_the_box_never_msa2(self):
        """The contract's whole point: the estate's only lanes naming another box."""
        r = a_round({"buildpi": {"stage": "building", "tip": "c" * 40}})
        self.assertEqual(hs.pi_round_jobs(r, {}, {})[0]["host"], "buildpi")

    def test_id_is_stable_across_the_walk_and_new_per_round(self):
        """`syncList` reconciles by key: an id that moves mid-walk tears the lane
        down and builds another beside it ([[hub-oai-pipeline-split]])."""
        a = hs.pi_round_jobs(a_round({"wallpi": {"stage": "building"}}), {}, {})
        b = hs.pi_round_jobs(a_round({"wallpi": {"stage": "booted"}}), {}, {})
        self.assertEqual(a[0]["id"], b[0]["id"])
        c = hs.pi_round_jobs(
            a_round({"wallpi": {"stage": "building"}},
                    started="2026-08-29T00:00:00Z"), {}, {})
        self.assertNotEqual(a[0]["id"], c[0]["id"])


class TestStageToActs(unittest.TestCase):
    def test_spine_is_done_before_the_lit_act_and_wait_after(self):
        r = a_round({"wallpi": {"stage": "downloading", "tip": "d" * 40}})
        self.assertEqual(acts_of(hs.pi_round_jobs(r, {}, {})),
                         [("merged", "done"), ("built", "done"), ("served", "done"),
                          ("downloaded", "on"), ("booted", "wait"),
                          ("committed", "wait")])

    def test_every_stage_the_PRODUCER_can_emit_is_mapped(self):
        """⭐ Read out of update-press.py, never a list copied into this file.

        The stage vocabulary has TWO homes: `pi_stage()` derives twelve and returns
        them, and `pi_round()` assigns `gated` and `merged` directly. A table built
        from the docstring alone missed both, and an unmapped stage does not crash —
        it silently draws as "waiting at station 0", so a merged box read as
        un-merged for the whole window before the builder picked it up (found
        2026-08-28, minutes before a live press). A hand-maintained list is a list
        somebody has to keep correct forever; scanning the producer cannot be
        forgotten and covers stages that do not exist yet.
        """
        # In the nix build only this directory is copied into the sandbox, so
        # hoststats.nix hands the producer over explicitly. ⚠ Deliberately NOT
        # skipped when neither path resolves: a drift guard that cannot look has
        # not passed, and skipping is how it would go quiet without anyone noticing.
        src = os.environ.get("UPDATE_PRESS_SRC") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..", "update-press", "update-press.py")
        self.assertTrue(os.path.exists(src),
                        f"cannot reach the producer at {src} — the guard is blind")
        text = open(src).read()
        # `box_stage()` RETURNS the derived stages; scoped to that function's body
        # because update-press.py is full of other `return ("word", …)` verdicts
        # (staged/green/red/noop) that are not stages at all — the first cut of this
        # test caught seven of them and failed for the wrong reason.
        body = re.search(r"\ndef box_stage\(.*?(?=\ndef )", text, re.S)
        self.assertIsNotNone(body, "box_stage() not found — has the producer moved?")
        found = set(re.findall(r'return\s*\("([a-z-]+)"', body.group(0)))
        # …plus the two the ROUND assigns directly, which no docstring lists.
        found |= set(re.findall(r'"stage":\s*"([a-z-]+)"', text))
        found |= set(re.findall(r'\["stage"\]\s*=\s*"([a-z-]+)"', text))
        self.assertGreaterEqual(len(found), 12,
                                f"only found {sorted(found)} — has the producer moved?")
        self.assertEqual(sorted(found - set(hs._PI_STAGE)), [],
                         f"unmapped: {sorted(found - set(hs._PI_STAGE))}")

    def test_dark_is_wait_never_bad(self):
        """wallpi is switched off by design — deferred, not a fault."""
        r = a_round({"wallpi": {"stage": "dark", "tip": "e" * 40}})
        got = dict(acts_of(hs.pi_round_jobs(r, {}, {})))
        self.assertEqual(got["downloaded"], "wait")
        self.assertNotIn("bad", got.values())

    def test_landed_waits_for_the_reboot_rather_than_claiming_it(self):
        r = a_round({"wallpi": {"stage": "landed", "tip": "a" * 40}})
        got = dict(acts_of(hs.pi_round_jobs(r, {}, {})))
        self.assertEqual((got["downloaded"], got["booted"]), ("done", "wait"))

    def test_reverted_reds_the_boot_station(self):
        r = a_round({"wallpi": {"stage": "reverted", "tip": "f" * 40}})
        self.assertEqual(dict(acts_of(hs.pi_round_jobs(r, {}, {})))["booted"], "bad")

    def test_failed_reds_built_when_the_builder_broke(self):
        r = a_round({"wallpi": {"stage": "failed", "tip": "0" * 40}})
        got = dict(acts_of(hs.pi_round_jobs(r, {}, {})))
        self.assertEqual((got["merged"], got["built"]), ("done", "bad"))

    def test_failed_with_no_tip_reds_the_MERGE_instead(self):
        """One stage name, two different failures; the absent tip separates them —
        a refused merge never reached the builder at all."""
        r = a_round({"wallpi": {"stage": "failed", "tip": None}})
        got = dict(acts_of(hs.pi_round_jobs(r, {}, {})))
        self.assertEqual((got["merged"], got["built"]), ("bad", "wait"))

    def test_committed_completes_every_station(self):
        r = a_round({"wallpi": {"stage": "committed"},
                     "forgepi": {"stage": "building", "tip": "a" * 40}})
        jobs = [j for j in hs.pi_round_jobs(r, {}, {}) if j["host"] == "wallpi"]
        self.assertEqual({st for _, st in acts_of(jobs)}, {"done"})


class TestSince(unittest.TestCase):
    def test_only_the_lit_act_carries_since_and_it_is_an_epoch(self):
        """Only an `on` act may fill, and every elapsed is derived at render time —
        a producer-frozen duration on a moving job is the wall lying (ADR-0081)."""
        r = a_round({"wallpi": {"stage": "downloading", "tip": "a" * 40,
                                "stamps": {"downloading": "2026-08-28T14:00:00Z"}}})
        acts = hs.pi_round_jobs(r, {}, {})[0]["acts"]
        self.assertEqual([a["name"] for a in acts if "since" in a], ["downloaded"])
        since = next(a["since"] for a in acts if a["name"] == "downloaded")
        self.assertEqual(since, hs._epoch("2026-08-28T14:00:00Z"))
        self.assertIsInstance(since, int)

    def test_a_red_act_carries_since_too(self):
        r = a_round({"wallpi": {"stage": "reverted", "tip": "a" * 40,
                                "stamps": {"reverted": "2026-08-28T14:00:00Z"}}})
        acts = hs.pi_round_jobs(r, {}, {})[0]["acts"]
        self.assertEqual([a["name"] for a in acts if "since" in a], ["booted"])

    def test_unparseable_or_absent_stamp_DROPS_since_rather_than_shipping_null(self):
        for stamp in ("not-a-time", None):
            r = a_round({"wallpi": {"stage": "downloading", "tip": "a" * 40,
                                    "stamps": {"downloading": stamp}}})
            acts = hs.pi_round_jobs(r, {}, {})[0]["acts"]
            self.assertTrue(all("since" not in a for a in acts), repr(stamp))


class TestEmitRuleOnAFinishedRound(unittest.TestCase):
    """The rule is NOT the round's verdict — see `pi_round_jobs`' docstring."""

    def test_red_box_still_off_the_tip_is_kept(self):
        r = a_round({"wallpi": {"stage": "reverted", "tip": "a" * 40}})
        pis = {"wallpi": {"current_system": "/nix/store/OLD-nixos-system-wallpi"}}
        self.assertEqual(len(hs.pi_round_jobs(r, pis, manifest())), 1)

    def test_red_box_since_HEALED_is_dropped(self):
        """The measured bug this rule exists to prevent: on 2026-08-28 a
        `pi-merge-reject` drill healed at 15:09Z still read `pi_round.verdict: red`
        at 16:58Z. Keyed on the facts instead of the verdict, it is simply gone."""
        r = a_round({"wallpi": {"stage": "failed", "tip": None}})
        self.assertEqual(hs.pi_round_jobs(r, {"wallpi": {"current_system": TOP}},
                                          manifest()), [])

    def test_red_box_that_cannot_be_COMPARED_is_kept(self):
        """What a probe could not look at is not a state it learned — and hiding an
        unverifiable red is the wrong direction for a fault."""
        r = a_round({"wallpi": {"stage": "reverted", "tip": "a" * 40}})
        self.assertEqual(len(hs.pi_round_jobs(r, {}, manifest())), 1)
        self.assertEqual(len(hs.pi_round_jobs(r, {"wallpi": {}}, {})), 1)
        self.assertEqual(len(hs.pi_round_jobs(r, {"wallpi": {"current_system": TOP}},
                                              {"targets": {}})), 1)


class TestTheLapAfterTheVerdict(unittest.TestCase):
    """[[hoststats-finished-work]] (Daniel, 2026-09-29: the round "draws as one set while it
    runs and holds three minutes after its verdict"). The boxes that committed keep their
    records for the window after the verdict, each saying `ended`, all at the one moment —
    and the ways that could lie are a lap with no end to time it by, a lap for a box that
    did not commit, and a round that never leaves the feed."""

    NOW = hs._epoch("2026-09-28T18:52:00Z")
    VERDICT_AT = "2026-09-28T18:50:14Z"

    def concluded(self, boxes, verdict="green", updated=VERDICT_AT):
        r = a_round(boxes, started="2026-09-28T18:13:05Z")
        r["pi_round"].update(verdict=verdict, updated=updated)
        return r

    def test_the_committed_set_holds_together_from_the_verdict(self):
        r = self.concluded({n: {"stage": "committed", "tip": "a" * 40,
                                "note": "booted into its new system"}
                            for n in ("buildpi", "forgepi", "wallpi", "watchpi")})
        jobs = hs.pi_round_jobs(r, {}, {}, now=self.NOW)
        self.assertEqual([j["host"] for j in jobs], ["buildpi", "forgepi", "wallpi", "watchpi"])
        self.assertEqual({j["ended"] for j in jobs}, {hs._epoch(self.VERDICT_AT)})
        self.assertEqual({st for j in jobs for _, st in acts_of([j])}, {"done"})
        # the wall leads the verdict with the producer's own word, not a stage's sentence
        self.assertEqual({j["note"] for j in jobs}, {"committed"})

    def test_the_lap_keeps_the_id_the_walk_had(self):
        moving = a_round({"wallpi": {"stage": "booted", "tip": "a" * 40}},
                         started="2026-09-28T18:13:05Z")
        (walking,) = hs.pi_round_jobs(moving, {}, {}, now=self.NOW)
        (lap,) = hs.pi_round_jobs(self.concluded({"wallpi": {"stage": "committed"}}), {}, {},
                                  now=self.NOW)
        self.assertEqual(lap["id"], walking["id"])
        self.assertNotIn("ended", walking)

    def test_the_set_leaves_the_feed_after_the_window(self):
        r = self.concluded({"wallpi": {"stage": "committed"}})
        at = hs._epoch(self.VERDICT_AT)
        self.assertEqual(len(hs.pi_round_jobs(r, {}, {}, now=at + hs.FINISHED_KEEP_S - 1)), 1)
        self.assertEqual(hs.pi_round_jobs(r, {}, {}, now=at + hs.FINISHED_KEEP_S), [])

    def test_a_verdict_with_no_readable_stamp_grants_no_lap(self):
        """An end with no time could never leave the feed: no lap, the rule before this one."""
        for updated in (None, "not-a-time"):
            r = self.concluded({"wallpi": {"stage": "committed"}}, updated=updated)
            self.assertEqual(hs.pi_round_jobs(r, {}, {}, now=self.NOW), [], repr(updated))

    def test_all_committed_with_no_verdict_yet_is_still_nothing(self):
        """A round whose press died before writing its verdict must not draw for ever."""
        r = a_round({"wallpi": {"stage": "committed"}})
        r["pi_round"]["updated"] = self.VERDICT_AT
        self.assertEqual(hs.pi_round_jobs(r, {}, {}, now=self.NOW), [])

    def test_a_red_round_laps_what_committed_and_keeps_what_needs_a_hand(self):
        """A failure that needs a hand is not a lap: the reverted box stays, with no `ended`,
        until it is healed; a box healed since still just leaves."""
        r = self.concluded({"buildpi": {"stage": "committed", "tip": "a" * 40},
                            "forgepi": {"stage": "reverted", "tip": "b" * 40},
                            "wallpi": {"stage": "failed", "tip": "c" * 40}}, verdict="red")
        pib = {"targets": {"wallpi": {"toplevel": TOP}, "forgepi": {"toplevel": TOP + "f"}}}
        pis = {"wallpi": {"current_system": TOP}, "forgepi": {"current_system": TOP + "old"}}
        jobs = {j["host"]: j for j in hs.pi_round_jobs(r, pis, pib, now=self.NOW)}
        self.assertEqual(sorted(jobs), ["buildpi", "forgepi"])
        self.assertEqual(jobs["buildpi"]["ended"], hs._epoch(self.VERDICT_AT))
        self.assertNotIn("ended", jobs["forgepi"])
        self.assertEqual(dict(acts_of([jobs["forgepi"]]))["booted"], "bad")
        late = hs.pi_round_jobs(r, pis, pib, now=self.NOW + hs.FINISHED_KEEP_S)
        self.assertEqual([j["host"] for j in late], ["forgepi"])


class TestRecordShape(unittest.TestCase):
    def test_carries_the_contract_keys_and_the_producers_own_note(self):
        r = a_round({"wallpi": {"stage": "downloading", "tip": "abcdef12" + "0" * 32,
                                "note": "pulling from harmonia"}})
        job = hs.pi_round_jobs(r, {}, {})[0]
        self.assertTrue({"id", "host", "label", "acts", "note"} <= set(job))
        self.assertEqual(job["label"], "pi round · abcdef12")
        self.assertEqual(job["note"], "pulling from harmonia")

    def test_no_note_leaves_the_walls_default_to_build_one(self):
        r = a_round({"wallpi": {"stage": "building", "tip": "a" * 40}})
        self.assertIsNone(hs.pi_round_jobs(r, {}, {})[0]["note"])

    def test_unmerged_label_names_the_absence_rather_than_guessing(self):
        r = a_round({"wallpi": {"stage": "failed", "tip": None}})
        self.assertEqual(hs.pi_round_jobs(r, {}, {})[0]["label"],
                         "pi round · unmerged")

    def test_boxes_come_out_in_a_stable_order(self):
        r = a_round({"wallpi": {"stage": "building", "tip": "a" * 40},
                     "buildpi": {"stage": "building", "tip": "a" * 40},
                     "forgepi": {"stage": "building", "tip": "a" * 40}})
        self.assertEqual([j["host"] for j in hs.pi_round_jobs(r, {}, {})],
                         ["buildpi", "forgepi", "wallpi"])


if __name__ == "__main__":
    unittest.main()
