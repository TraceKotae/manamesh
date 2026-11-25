#!/usr/bin/env python3
"""The suite of press-walk (walk.py, beside this file): each part's list of stations, and every
way a walk moves, each fired once. It runs where msa2's system is built (hosts/msa2/press.nix),
so a list or a move broken by an edit fails the gate and not the wall's band. By hand:
`python3 hosts/msa2/press/test_walk.py`.

What no test here shows — part 1 writing its walk as it runs, and the entry on the hub's feed
carrying it — is in test_prepare.py and test_feed.py.
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import walk  # noqa: E402

# Six boxes in the press's order, as the roster has them: the third is the press's own.
BOXES = [{"name": "nas"}, {"name": "kopia"}, {"name": "msa2", "own_store": True},
         {"name": "nixci", "away": "ci"},
         {"name": "wallbee", "away": "this wall, gatus", "wall": True, "watch": True},
         {"name": "forgebee", "away": "the forge"}]
NAMES = [box["name"] for box in BOXES]


def ids(acts):
    return [act["id"] for act in acts]


def at(acts, sid):
    return next(act for act in acts if act["id"] == sid)


class Lists(unittest.TestCase):
    def test_part_1_reads_the_repos_builds_every_box_in_order_and_reads_the_views(self):
        acts = walk.stations(1, BOXES)
        self.assertEqual(ids(acts), ["repos", "moves"] + ["build-" + n for n in NAMES] + ["views"])
        self.assertEqual([a["name"] for a in acts], ["repos", "moves"] + NAMES + ["views"])
        self.assertEqual([a["id"] for a in acts if a.get("box")], ["build-" + n for n in NAMES])
        # Four spans, in order, and nothing of part 1 takes anything away.
        self.assertEqual([a["ph"] for a in acts],
                         ["read", "decide"] + ["build every box"] * 6 + ["check"])
        for act in acts:
            self.assertEqual(act["st"], "wait")
            for key in ("down", "blind", "will"):
                self.assertNotIn(key, act)

    def test_part_2_lands_the_update_and_then_every_box_stages(self):
        acts = walk.stations(2, BOXES)
        self.assertEqual(ids(acts), ["take", "gates", "merge"] + ["stage-" + n for n in NAMES])
        self.assertEqual([a["ph"] for a in acts], ["land"] * 3 + ["every box stages"] * 6)
        self.assertEqual([a["name"] for a in acts if a.get("box")], NAMES)

    def test_part_3_keeps_the_services_off_until_the_presss_own_box_is_back_and_green(self):
        acts = walk.stations(3, BOXES)
        self.assertEqual(ids(acts), ["stop", "backup", "reboot-nas", "reboot-kopia", "reboot-msa2",
                                     "green", "reboot-nixci", "reboot-wallbee", "reboot-forgebee",
                                     "open"])
        # One span of stations that keep the services off, unbroken, from the stop to the green.
        off = [a["id"] for a in acts if a.get("down")]
        self.assertEqual(off, ids(acts)[:6])
        self.assertEqual({a["ph"] for a in acts[:6]}, {walk.SERVICES_OFF})
        self.assertEqual({a["ph"] for a in acts[6:]}, {"the other three"})
        # The hub goes with the press's own box, and with no other.
        self.assertEqual([a["id"] for a in acts if a.get("blind")], ["reboot-msa2"])
        # What a station takes away while it runs: the box's own words where it has them.
        self.assertEqual({a["id"]: a["will"] for a in acts if "will" in a},
                         {"reboot-msa2": "the hub goes blind", "green": "services back",
                          "reboot-nixci": "ci", "reboot-wallbee": "this wall, gatus",
                          "reboot-forgebee": "the forge", "open": "main opens"})

    def test_part_3_marks_the_reboot_that_takes_the_walls_own_screen_and_the_watch_tower(self):
        # The page on the wall cannot draw across the reboot of the box it runs on, and the
        # spine cannot read Gatus across its box's: each such station says so, by the roster's
        # flags, and no other does — a flag that is not `true` marks nothing.
        acts = walk.stations(3, BOXES)
        self.assertEqual([a["id"] for a in acts if a.get("wall")], ["reboot-wallbee"])
        self.assertEqual([a["id"] for a in acts if a.get("watch")], ["reboot-wallbee"])
        odd = [dict(box, wall="yes", watch=1) if box["name"] == "nixci" else box for box in BOXES]
        self.assertEqual([a["id"] for a in walk.stations(3, odd) if a.get("wall") or a.get("watch")],
                         ["reboot-wallbee"])
        # A box before the press's own may carry them too: the walk spells no box.
        early = [dict(box, wall=True) if box["name"] == "kopia" else box for box in BOXES]
        self.assertEqual([a["id"] for a in walk.stations(3, early) if a.get("wall")],
                         ["reboot-kopia", "reboot-wallbee"])
        # Parts 1 and 2 take nothing away from the wall: their boxes' stations carry neither.
        for part in (1, 2):
            self.assertFalse([a for a in walk.stations(part, BOXES) if "wall" in a or "watch" in a])

    def test_part_3_names_its_last_span_for_any_number_of_boxes_after_its_own(self):
        cases = [(BOXES[:3], "the rest"),                       # none after it
                 (BOXES[:4], "the rest"),                       # one
                 (BOXES[:5], "the other two"),
                 (BOXES + [{"name": "probepi"}], "the other four")]
        for boxes, span in cases:
            with self.subTest(span=span, boxes=len(boxes)):
                acts = walk.stations(3, boxes)
                self.assertEqual(acts[-1]["id"], "open")
                self.assertEqual(acts[-1]["ph"], span)

    def test_part_3_refuses_a_roster_without_exactly_one_box_of_the_presss_own(self):
        none = [{"name": n} for n in NAMES]
        two = [dict(box, own_store=True) if box["name"] in ("nas", "msa2") else box for box in BOXES]
        for label, boxes in (("none", none), ("two", two)):
            with self.subTest(label):
                with self.assertRaisesRegex(ValueError, "exactly one box"):
                    walk.stations(3, boxes)

    def test_a_key_that_does_not_apply_is_left_out_of_every_station(self):
        for part in walk.PARTS:
            for act in walk.stations(part, BOXES):
                with self.subTest(part=part, station=act["id"]):
                    self.assertTrue(all(value not in (None, "", False) for value in act.values()))
                    self.assertLessEqual({"id", "name", "ph", "say", "st"}, set(act))

    def test_the_ids_of_a_walk_are_unique_within_every_part(self):
        for part in walk.PARTS:
            with self.subTest(part=part):
                got = ids(walk.stations(part, BOXES))
                self.assertEqual(len(got), len(set(got)))

    def test_what_is_no_part_and_boxes_named_twice_are_refused(self):
        for part in (0, 4, "1", None):
            with self.subTest(part=part):
                with self.assertRaisesRegex(ValueError, "no part"):
                    walk.stations(part, BOXES)
        for part in walk.PARTS:
            with self.subTest(part=part, twice=True):
                with self.assertRaisesRegex(ValueError, "each once"):
                    walk.stations(part, BOXES + [{"name": "nas"}])


class Moves(unittest.TestCase):
    def setUp(self):
        self.acts = walk.stations(1, BOXES)

    def test_a_station_begins_at_a_second_given_as_a_number(self):
        acts = walk.begin(self.acts, "build-nas", 1794000000.9, doing="building")
        nas = at(acts, "build-nas")
        self.assertEqual((nas["st"], nas["since"], nas["doing"]), ("on", 1794000000, "building"))
        self.assertIs(type(nas["since"]), int)
        self.assertEqual({a["st"] for a in acts if a["id"] != "build-nas"}, {"wait"})

    def test_a_station_that_counts_begins_at_none_of_its_n(self):
        repos = at(walk.begin(self.acts, "repos", 100, n=4), "repos")
        self.assertEqual((repos["k"], repos["n"]), (0, 4))
        repos = at(walk.count(walk.begin(self.acts, "repos", 100, n=4), "repos", 3), "repos")
        self.assertEqual((repos["k"], repos["n"], repos["st"]), (3, 4, "on"))
        # A count may learn its n late, and say what it is doing now.
        views = at(walk.count(walk.begin(self.acts, "views", 100), "views", 1, n=5,
                              doing="reading kopia's"), "views")
        self.assertEqual((views["k"], views["n"], views["doing"]), (1, 5, "reading kopia's"))

    def test_a_station_ends_done_with_how_long_it_took_and_what_it_did(self):
        acts = walk.begin(self.acts, "repos", 100, doing="reading", n=4)
        acts = walk.end(walk.count(acts, "repos", 4), "repos", 109.7, did="4 of 4")
        repos = at(acts, "repos")
        self.assertEqual((repos["st"], repos["took_s"], repos["did"], repos["since"]),
                         ("done", 9, "4 of 4", 100))
        self.assertNotIn("doing", repos)

    def test_a_station_goes_bad_with_its_reason_and_the_walk_can_go_on(self):
        acts = walk.begin(self.acts, "build-nas", 100, doing="building")
        acts = walk.fail(acts, "build-nas", 130, "will not build")
        nas = at(acts, "build-nas")
        self.assertEqual((nas["st"], nas["failed"], nas["took_s"]), ("bad", "will not build", 30))
        self.assertNotIn("doing", nas)
        # The next box is walked as if nothing had happened: the run goes on.
        acts = walk.end(walk.begin(acts, "build-kopia", 130), "build-kopia", 140)
        self.assertEqual([a["st"] for a in acts][2:5], ["bad", "done", "wait"])

    def test_a_station_begun_again_drops_what_its_last_walk_left(self):
        acts = walk.fail(walk.begin(self.acts, "repos", 100, n=4), "repos", 105, "1 of 4 unread")
        repos = at(walk.begin(acts, "repos", 200, n=4), "repos")
        self.assertEqual((repos["st"], repos["since"], repos["k"]), ("on", 200, 0))
        for key in ("failed", "took_s", "did"):
            self.assertNotIn(key, repos)

    def test_stations_run_side_by_side_and_each_ends_by_itself(self):
        acts = walk.stations(2, BOXES)
        for name, since in (("nas", 100), ("kopia", 100), ("msa2", 101)):
            acts = walk.begin(acts, "stage-" + name, since, doing="downloading")
        acts = walk.end(acts, "stage-kopia", 160)
        self.assertEqual([at(acts, "stage-" + n)["st"] for n in ("nas", "kopia", "msa2", "nixci")],
                         ["on", "done", "on", "wait"])
        self.assertEqual(at(acts, "stage-kopia")["took_s"], 60)
        self.assertEqual(walk.point(acts), "stage-nas")

    def test_a_station_passed_over_keeps_nothing_of_a_walk(self):
        acts = walk.skip(walk.begin(self.acts, "build-wallbee", 100, doing="building"), "build-wallbee")
        self.assertEqual(at(acts, "build-wallbee"),
                         {"id": "build-wallbee", "name": "wallbee", "ph": "build every box",
                          "say": "building wallbee", "st": "skip", "box": True})
        # A count it had begun goes with the rest: a station passed over counted nothing.
        counting = walk.count(walk.begin(self.acts, "views", 100, n=5), "views", 2)
        self.assertEqual(at(walk.skip(counting, "views"), "views"),
                         dict(at(self.acts, "views"), st="skip"))

    def test_a_station_a_run_goes_back_behind_waits_again_as_it_did_before(self):
        # Part 2 goes back to `take` when a main moves under its gates: `gates` then waits.
        fresh = walk.stations(2, BOXES)
        acts = walk.end(walk.begin(fresh, "take", 90), "take", 95, did="6 built")
        acts = walk.count(walk.begin(acts, "gates", 100, doing="waiting for manamesh", n=4), "gates", 3)
        acts = walk.wait(acts, "gates")
        self.assertEqual(at(acts, "gates"), at(fresh, "gates"))
        self.assertEqual(walk.point(acts), "take")
        # …and so does one that had ended, or gone bad.
        for moved in (walk.end(walk.begin(fresh, "gates", 100), "gates", 130, did="4 green"),
                      walk.fail(walk.begin(fresh, "gates", 100), "gates", 130, "red: manamesh")):
            self.assertEqual(at(walk.wait(moved, "gates"), "gates"), at(fresh, "gates"))
        # The station it goes back to begins anew, with nothing of its first walk left.
        again = at(walk.begin(acts, "take", 200, doing="reading the repos", n=6), "take")
        self.assertEqual((again["st"], again["since"], again["k"], again["n"]), ("on", 200, 0, 6))
        self.assertNotIn("did", again)
        self.assertNotIn("took_s", again)

    def test_a_run_that_ended_where_it_stood_leaves_every_running_station_bad(self):
        acts = walk.stations(2, BOXES)
        acts = walk.end(walk.begin(acts, "take", 90), "take", 95)
        for name in ("nas", "kopia"):
            acts = walk.begin(acts, "stage-" + name, 100, doing="downloading")
        acts = walk.stop(acts, 130, "stopped by SIGTERM")
        self.assertEqual([(a["id"], a["failed"], a["took_s"]) for a in acts if a["st"] == "bad"],
                         [("stage-nas", "stopped by SIGTERM", 30),
                          ("stage-kopia", "stopped by SIGTERM", 30)])
        self.assertEqual(at(acts, "take")["st"], "done")
        self.assertEqual(at(acts, "stage-msa2")["st"], "wait")
        # A walk with nothing running is left as it is.
        self.assertEqual(walk.stop(self.acts, 130, "stopped"), self.acts)

    def test_no_move_changes_the_walk_it_was_handed(self):
        before = copy.deepcopy(self.acts)
        walk.begin(self.acts, "repos", 1, doing="reading", n=4)
        walk.count(self.acts, "repos", 2, n=4)
        walk.end(self.acts, "repos", 2, did="x")
        walk.fail(self.acts, "repos", 2, "y")
        walk.skip(self.acts, "repos")
        walk.wait(self.acts, "repos")
        walk.stop(walk.begin(self.acts, "repos", 1), 2, "z")
        walk.usual(self.acts, [walk.end(walk.begin(self.acts, "repos", 1), "repos", 5)] * 3)
        self.assertEqual(self.acts, before)

    def test_a_station_the_walk_does_not_have_is_an_error_that_names_the_stations(self):
        for move in (lambda: walk.begin(self.acts, "pins", 1),
                     lambda: walk.count(self.acts, "pins", 1),
                     lambda: walk.end(self.acts, "pins", 1),
                     lambda: walk.fail(self.acts, "pins", 1, "why"),
                     lambda: walk.skip(self.acts, "pins"),
                     lambda: walk.wait(self.acts, "pins")):
            with self.assertRaisesRegex(KeyError, "no station 'pins'.*repos, moves, build-nas"):
                move()

    def test_where_a_run_stands(self):
        acts = self.acts
        self.assertIsNone(walk.point(acts))
        acts = walk.begin(acts, "repos", 1)
        self.assertEqual(walk.point(acts), "repos")
        acts = walk.end(acts, "repos", 2)
        self.assertEqual(walk.point(acts), "repos")             # left behind, nothing running
        acts = walk.skip(acts, "build-nas")
        self.assertEqual(walk.point(acts), "build-nas")
        acts = walk.fail(walk.begin(acts, "build-kopia", 3), "build-kopia", 4, "will not build")
        self.assertEqual(walk.point(acts), "build-kopia")       # the first that went bad
        acts = walk.begin(acts, "build-msa2", 5)
        self.assertEqual(walk.point(acts), "build-msa2")        # a running one comes first
        acts = walk.end(acts, "build-msa2", 6)
        self.assertEqual(walk.point(acts), "build-kopia")


class Usual(unittest.TestCase):
    def setUp(self):
        self.acts = walk.stations(1, BOXES)

    def took(self, sid, seconds, ending=walk.end):
        acts = walk.begin(self.acts, sid, 1000)
        return ending(acts, sid, 1000 + seconds, "x") if ending is walk.fail else ending(acts, sid, 1000 + seconds)

    def test_a_usual_length_is_the_median_of_the_walks_in_which_the_station_ended_well(self):
        earlier = [self.took("build-nas", s) for s in (40, 300, 60)]
        got = at(walk.usual(self.acts, earlier), "build-nas")
        self.assertEqual(got["typical_s"], 60)
        # An even number of them: the middle of the two in the middle, as a whole second.
        got = at(walk.usual(self.acts, earlier + [self.took("build-nas", 61)]), "build-nas")
        self.assertEqual(got["typical_s"], 60)
        self.assertIs(type(got["typical_s"]), int)

    def test_fewer_walks_than_make_a_usual_length_leave_none(self):
        earlier = [self.took("build-nas", s) for s in (40, 60)]
        self.assertNotIn("typical_s", at(walk.usual(self.acts, earlier), "build-nas"))
        self.assertEqual(at(walk.usual(self.acts, earlier, least=2), "build-nas")["typical_s"], 50)
        # A walk that carried one from before loses it rather than keep a stale one.
        stale = [dict(a, typical_s=999) for a in self.acts]
        self.assertNotIn("typical_s", at(walk.usual(stale, earlier), "build-nas"))

    def test_a_station_that_went_bad_was_passed_over_or_still_runs_is_no_sample(self):
        bad = self.took("build-nas", 500, ending=walk.fail)
        skipped = walk.skip(self.acts, "build-nas")
        running = walk.begin(self.acts, "build-nas", 1000)
        good = [self.took("build-nas", s) for s in (10, 20, 30)]
        got = at(walk.usual(self.acts, good + [bad, skipped, running]), "build-nas")
        self.assertEqual(got["typical_s"], 20)
        self.assertNotIn("typical_s", at(walk.usual(self.acts, [bad, skipped, running] * 3), "build-nas"))

    def test_an_earlier_walk_that_is_no_walk_is_passed_over(self):
        good = [self.took("views", s) for s in (10, 20, 30)]
        odd = [None, [], ["views"], [{"id": "views", "st": "done", "took_s": True}],
               [{"id": "views", "st": "done", "took_s": "12"}], [{"st": "done", "took_s": 4}]]
        self.assertEqual(at(walk.usual(self.acts, good + odd), "views")["typical_s"], 20)

    def test_every_station_gets_its_own_and_a_station_another_part_has_gets_none(self):
        earlier = []
        for seconds in (10, 20, 30):
            acts = self.acts
            for sid in ("repos", "build-nas"):
                acts = walk.end(walk.begin(acts, sid, 1000), sid, 1000 + seconds * (2 if sid == "repos" else 1))
            earlier.append(acts)
        got = walk.usual(walk.stations(1, BOXES), earlier)
        self.assertEqual({a["id"]: a["typical_s"] for a in got if "typical_s" in a},
                         {"repos": 40, "build-nas": 20})
        self.assertEqual([a for a in walk.usual(walk.stations(2, BOXES), earlier) if "typical_s" in a], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
