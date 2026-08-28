"""Unit tests for `pi_round_jobs` — round 2's walk as ADR-0081 job records.

Its own file rather than an eighteenth class in test_hoststats.py: this is the
contract's first producer and the emit rule below is the load-bearing part of it.

Run:  python3 -m unittest discover -s hosts/msa2/hoststats -v
"""

import os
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

    def test_every_published_stage_maps(self):
        """A stage the table does not know would silently draw as `unmerged`."""
        for stage in ("unmerged", "waiting-builder", "building", "built",
                      "downloading", "dark", "landed", "rebooting", "booted",
                      "committed", "reverted", "failed"):
            self.assertIn(stage, hs._PI_STAGE, stage)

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
