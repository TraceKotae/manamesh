#!/usr/bin/env python3
"""The suite of press-feed (feed.py, beside this file): the press's one lock, each part's
answer and every picture the entry on the hub's feed can hold — a run's walk, where the press
stands, a later part's run — each fired once. It runs where
msa2's system is built (hosts/msa2/press.nix), so an entry broken by an edit fails the gate and
not the wall. By hand: `python3 hosts/msa2/press/test_feed.py`.

The locks are the kernel's own, taken here through a second open of the same file — which is
what another process's hold is to this one. What no test here shows — a run of part 1 writing
the entry at its start and at its end, and the reporter writing it after a run that was
killed — is in test_prepare.py and test_report.py.
"""
import contextlib
import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import feed  # noqa: E402

FEED = os.path.join(HERE, "feed.py")


def run_of(run_id, outcome, ended=None, why=()):
    started = "%s-%s-%sT%s:%s:%sZ" % (run_id[0:4], run_id[4:6], run_id[6:8],
                                      run_id[9:11], run_id[11:13], run_id[13:15])
    return {"id": run_id, "started": started, "ended": ended, "outcome": outcome, "why": list(why)}


MORNING = run_of("20261115T064500Z", "prepared", ended="2026-11-15T06:45:32Z")
NOON = run_of("20261115T120000Z", "not prepared", ended="2026-11-15T12:00:26Z",
              why=["wallbee: its repo was not read — HTTP 401"])
FLYING = run_of("20261115T130000Z", "running")
# Runs of part 2, as its status will have them once it is built: the evening after MORNING.
STAGED = dict(run_of("20261115T193100Z", "staged", ended="2026-11-15T19:42:08Z"),
              update={"prepared": "2026-11-15T06:45:32Z", "staged": "2026-11-15T19:42:08Z",
                      "live": None})
STAGING = dict(run_of("20261115T193100Z", "running"),
               update={"prepared": "2026-11-15T06:45:32Z", "staged": None, "live": None})


def walk_of(run, *states):
    """A status's walk under a run's name: three stations in these states."""
    acts = [{"id": sid, "name": sid, "ph": "read", "say": sid, "st": st}
            for sid, st in zip(("repos", "build-nas", "views"), states)]
    for act in acts:
        if act["st"] == "on":
            act.update(since=1794000000, doing="building")
    on = [act["id"] for act in acts if act["st"] == "on"]
    return {"run": run["id"], "point": on[0] if on else None, "acts": acts}


class Suite(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp(prefix="press-feed-")
        self.addCleanup(shutil.rmtree, self.state, ignore_errors=True)

    def leave(self, newest, finished=None, prepared=None, **change):
        """A status as part 1 writes it."""
        if finished is None and newest is not None and newest["outcome"] != "running":
            finished = newest
        status = {"schema": "press-status/v1", "written": "2026-11-15T13:00:01Z", "newest": newest,
                  "finished": finished, "prepared": prepared, "process": None}
        status.update(change)
        with open(os.path.join(self.state, "status.json"), "w") as f:
            json.dump(status, f)

    def leave_part(self, part, newest, finished=None, **change):
        """A later part's status, as it will write it: part 1's shape, in a file of its own."""
        if finished is None and newest["outcome"] != "running":
            finished = newest
        status = {"schema": "press-status/v1", "written": "2026-11-15T19:42:09Z", "newest": newest,
                  "finished": finished}
        status.update(change)
        with open(os.path.join(self.state, "status-%d.json" % part), "w") as f:
            json.dump(status, f)

    def stand(self, text=None, **stands):
        """Where the press stands, as parts 2 and 3 will write it."""
        with open(os.path.join(self.state, "stands.json"), "w") as f:
            f.write(text if text is not None else json.dumps(dict(stands, schema="press-stands/v1")))

    def hold(self, how=fcntl.LOCK_EX, text=b"run 20261115T130000Z, pid 4242\n"):
        """The press's lock, held as another process holds it, until the test ends."""
        fd = os.open(os.path.join(self.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, how)
        if text:
            os.pwrite(fd, text, 0)
        return fd

    def entry(self):
        with open(os.path.join(self.state, "feed.json")) as f:
            return json.load(f)

    def cli(self, *args):
        return subprocess.run([sys.executable, FEED] + list(args), capture_output=True, text=True,
                              timeout=60)

    # -- the press's one lock ------------------------------------------------------------

    def test_a_folder_no_part_has_started_in_holds_no_lock(self):
        self.assertEqual(feed.held(self.state), (False, ""))
        self.assertFalse(os.path.exists(os.path.join(self.state, "lock")))

    def test_a_lock_another_holds_is_held_and_names_its_holder(self):
        self.hold()
        self.assertEqual(feed.held(self.state), (True, "run 20261115T130000Z, pid 4242"))
        # Asked twice: the question keeps nothing, so it is still the other's alone.
        self.assertEqual(feed.held(self.state)[0], True)

    def test_a_lock_nobody_holds_is_free_and_the_question_leaves_it_free(self):
        fd = self.hold()
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual(feed.held(self.state), (False, ""))
        mine, holder = feed.claim(self.state)
        self.addCleanup(os.close, mine)
        self.assertIsNone(holder)

    def test_a_start_takes_the_lock_and_a_second_is_told_who_holds_it(self):
        fd, holder = feed.claim(self.state)
        self.addCleanup(os.close, fd)
        self.assertIsNone(holder)
        os.pwrite(fd, b"run 20261115T130000Z, pid 4242\n", 0)
        began = time.monotonic()
        again, holder = feed.claim(self.state)
        self.assertIsNone(again)
        self.assertEqual(holder, "run 20261115T130000Z, pid 4242")
        # It tried for its whole second before it said so.
        self.assertGreaterEqual(time.monotonic() - began,
                                (feed.CLAIM_TRIES - 1) * feed.CLAIM_WAIT_S)

    def test_a_question_asked_at_the_instant_of_a_start_does_not_turn_it_away(self):
        # `held` keeps a shared lock for an instant. Here one is kept for a third of the
        # start's patience: the start waits it out and is not refused.
        asking = self.hold(fcntl.LOCK_SH, text=None)
        threading.Timer(feed.CLAIM_TRIES * feed.CLAIM_WAIT_S / 3,
                        lambda: fcntl.flock(asking, fcntl.LOCK_UN)).start()
        fd, holder = feed.claim(self.state)
        self.assertIsNotNone(fd, holder)
        os.close(fd)

    def test_two_questions_at_once_do_not_read_each_other_as_a_part(self):
        self.hold(fcntl.LOCK_SH, text=None)
        self.assertEqual(feed.held(self.state), (False, ""))

    # -- each part's answer --------------------------------------------------------------

    def test_part_1_would_start_when_no_part_is_running(self):
        self.assertEqual(feed.answer(1, feed.ask(self.state)),
                         {"part": 1, "live": True, "why": None, "does": feed.DOES[1],
                          "acts_on": feed.ACTS_ON[1], "update": None})

    def test_part_1_would_not_start_while_a_part_is_running_and_says_so(self):
        self.hold()
        self.assertEqual(feed.answer(1, feed.ask(self.state)),
                         {"part": 1, "live": False, "why": "part 1 is running",
                          "does": feed.DOES[1], "acts_on": None, "update": None})

    def test_a_start_that_is_turned_away_is_told_the_part_that_runs(self):
        # The holder's own line says which part it is: part 1's has no such word, and a
        # holder that has written nothing yet is taken for part 1.
        for line, part in ((b"run 20261115T130000Z, pid 4242\n", 1),
                           (b"part 2, run 20261115T193100Z, pid 4243\n", 2),
                           (b"part 3, run 20261116T045000Z, pid 4244\n", 3),
                           (b"part 20, run x\n", 1), (b"partly\n", 1), (None, 1)):
            fd = self.hold(text=line)
            try:
                with self.subTest(line=line):
                    self.assertEqual(feed.ask(self.state), part)
                    self.assertEqual(feed.answer(1, feed.ask(self.state))["why"],
                                     "part %d is running" % part)
            finally:
                # Let go whatever the answer was: the next line's hold would wait for this one.
                os.ftruncate(fd, 0)
                fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual([feed.part_of(line) for line in ("", None, "part 2", "part 2, run x")],
                         [1, 1, 2, 2])
        # A run's own word about itself, with no number: part 1, as before a part 2 could run.
        self.assertEqual(feed.answer(1, True)["why"], "part 1 is running")

    def test_a_run_of_part_2_says_of_itself_that_part_2_is_running(self):
        self.leave(MORNING, prepared=MORNING)
        self.leave_part(2, STAGING)
        got = feed.compose(self.state, mine="running", part=2)
        self.assertEqual((got["parts"][0]["live"], got["parts"][0]["why"]), (False, "part 2 is running"))
        self.assertEqual((got["run"]["part"], got["run"]["outcome"]), (2, "running"))
        # …and the entry it writes says the same.
        self.assertEqual(feed.write(self.state, "running", part=2)["parts"][0]["why"],
                         "part 2 is running")
        with self.assertRaises(ValueError):
            feed.compose(self.state, mine="running", part=4)

    def test_part_3s_check_is_what_a_start_by_hand_is_held_to(self):
        hold = {"box": "kopia", "why": "it booted another system", "lift": "manamesh-press lift"}
        staged = {"run": "20261115T064500Z", "at": "2026-11-15T20:00:00Z", "by": "20261115T193100Z"}
        cases = [
            # Nothing staged, main open: a run by hand walks, each box on what it runs.
            ("nothing staged", {}, False, None),
            ("an update staged, main closed", dict(staged=staged, main="closed"), False, None),
            ("an update staged, main open again after a lift", dict(staged=staged), False, None),
            ("a part running", {}, 2, "part 2 is running"),
            ("part 3 running", {}, 3, "part 3 is running"),
            ("a lock that could not be asked", {}, OSError("no"), feed.LOCK_UNREAD % "no"),
            ("a hold", dict(hold=hold, main="closed"), False,
             "the press is held at kopia — it booted another system; lifted by hand on msa2: "
             "manamesh-press lift"),
            ("main closed and nothing staged", dict(main="closed"), False, feed.CLOSED),
        ]
        for what, stands, running, why in cases:
            with self.subTest(what):
                self.stand(**stands)
                got, read = feed.live_check(self.state, running)
                self.assertEqual(got, why)
                if why is None:
                    self.assertEqual(read.get("staged"), stands.get("staged"))
                else:
                    self.assertIsNone(read)
        self.stand(text="{not json")
        got, read = feed.live_check(self.state)
        self.assertTrue(got.startswith("where the press stands was not read"), got)

    def test_part_3s_answer_is_its_check_then_an_update_staged_then_the_part_built_whole(self):
        staged = {"run": "20261115T064500Z", "at": "2026-11-15T20:00:00Z", "by": "20261115T193100Z"}
        cases = [
            ("nothing staged", {}, False, feed.LIVE_BUILT, feed.NOTHING_STAGED),
            ("a part running comes first", {}, 1, feed.LIVE_BUILT, "part 1 is running"),
            ("main closed and nothing staged comes before nothing staged", dict(main="closed"),
             False, feed.LIVE_BUILT, feed.CLOSED),
            ("staged, and the part built as far as its stop", dict(staged=staged, main="closed"),
             False, "stop", "part 3 is built as far as its stop, so the wall does not start it"),
            ("staged, and the part built as far as the estate turning green", dict(staged=staged, main="closed"),
             False, "green", "part 3 is built as far as the estate turning green, so the wall does "
                             "not start it"),
            ("staged, the part built whole", dict(staged=staged, main="closed"), False, None, None),
            ("staged, the part built as far as feed.py says — whole since #59",
             dict(staged=staged, main="closed"), False, feed.LIVE_BUILT, None),
            # A hold's lift opens main and leaves the stage: the row offers the same update again
            # (Daniel, D3 of #52, built in #57).
            ("staged, main open again after a hold's lift, the part built whole", dict(staged=staged),
             False, None, None),
        ]
        for what, stands, running, built, why in cases:
            with self.subTest(what):
                self.stand(**stands)
                got = feed.live_answer(self.state, running, built)
                self.assertEqual((got["part"], got["live"], got["why"], got["does"], got["update"]),
                                 (3, why is None, why, feed.DOES[3], None))
                self.assertEqual(got["acts_on"],
                                 "the update run 20261115T064500Z prepared, staged on every box"
                                 if why is None else None)
        # The entry asks it as the part is built: the third row's answer is the one above —
        # built whole since #59, so a staged update is offered.
        self.stand(staged=staged, main="closed")
        self.assertIsNone(feed.LIVE_BUILT)
        self.assertEqual(feed.answer(3, False, self.state), feed.live_answer(self.state, False))
        self.assertEqual((feed.answer(3, False, self.state)["live"],
                          feed.answer(3, False, self.state)["why"]), (True, None))
        # …and where it was built as far as the boxes before the press's own, the box by its
        # name, where the module hands the roster's boxes over (D4 of #55).
        boxes = {feed.BOXES_ENV: "nas kopia msa2 nixci wallbee forgebee", feed.OWN_ENV: "msa2"}
        with mock.patch.dict(os.environ, boxes):
            self.assertEqual(feed.live_answer(self.state, False, feed.BEFORE_OWN)["why"],
                             "part 3 is built as far as kopia's reboot, so the wall does not start it")
            self.assertIsNone(feed.compose(self.state)["parts"][2]["why"])

    def test_the_rows_words_for_how_far_part_3_is_built_never_name_a_wrong_box(self):
        cases = [
            ("a station by its id", "backup", {}, "its backup"),
            ("a station whose id says nothing, in walk.py's words", "green", {},
             "the estate turning green"),
            ("the boxes before the press's own", feed.BEFORE_OWN,
             {feed.BOXES_ENV: "nas kopia msa2 nixci", feed.OWN_ENV: "msa2"}, "kopia's reboot"),
            ("nothing handed over", feed.BEFORE_OWN, {}, "the reboots before its own box"),
            ("the own box not among the boxes", feed.BEFORE_OWN,
             {feed.BOXES_ENV: "nas kopia", feed.OWN_ENV: "msa2"}, "the reboots before its own box"),
            ("the own box first, with none before it", feed.BEFORE_OWN,
             {feed.BOXES_ENV: "msa2 nas", feed.OWN_ENV: "msa2"}, "the reboots before its own box"),
            ("an empty own box", feed.BEFORE_OWN,
             {feed.BOXES_ENV: "nas kopia msa2", feed.OWN_ENV: " "}, "the reboots before its own box"),
        ]
        for what, built, environ, words in cases:
            with self.subTest(what):
                self.assertEqual(feed.built_words(built, environ), words)

    def test_a_lock_that_could_not_be_asked_is_never_a_part_that_would_start(self):
        with mock.patch.object(feed, "held", side_effect=PermissionError(13, "Permission denied")):
            running = feed.ask(self.state)
        got = feed.answer(1, running)
        self.assertFalse(got["live"])
        self.assertIn("the press's lock was not read", got["why"])
        self.assertIn("Permission denied", got["why"])
        self.assertIsNone(got["acts_on"])

    def test_the_entry_says_how_many_subjects_the_prepared_update_moves_and_holds(self):
        # The count is the run's own, from its status; nothing is a count that is not one.
        for said, told in ((5, 5), (0, 0), (None, None), (True, None), ("5", None), (-1, None),
                           (2.0, None)):
            with self.subTest(said=said):
                self.leave(MORNING, prepared=dict(MORNING, moves=said, held=said))
                self.assertEqual(feed.compose(self.state)["stands"]["prepared"],
                                 {"run": "20261115T064500Z", "at": "2026-11-15T06:45:32Z",
                                  "moves": told, "held": told, "by_hand": None})

    def test_the_entry_says_that_a_hand_holds_the_prepared_update_and_with_which_reason(self):
        # The reason is the run's own, from its status: a string that says something, or the
        # entry carries none — a hold is never made up from anything else.
        why = "the rebuilt press's first run is an empty landing"
        for said, told in ((why, why), (None, None), ("", None), (True, None), (0, None),
                           (["a reason"], None)):
            with self.subTest(said=said):
                self.leave(MORNING, prepared=dict(MORNING, moves=0, held=0, by_hand=said))
                self.assertEqual(feed.compose(self.state)["stands"]["prepared"],
                                 {"run": "20261115T064500Z", "at": "2026-11-15T06:45:32Z",
                                  "moves": 0, "held": 0, "by_hand": told})
        # A status from before runs said it carries no such word, and the entry says none.
        self.leave(MORNING, prepared=dict(MORNING, moves=3, held=1))
        self.assertIsNone(feed.compose(self.state)["stands"]["prepared"]["by_hand"])

    # -- part 2's check -------------------------------------------------------------------

    def prepared(self, run_id="20261115T064500Z", **change):
        """A prepared update's record, as far as part 2 reads it, in part 1's own folder."""
        rec = {"schema": "press-prepared/v7", "id": run_id, "outcome": "prepared",
               "ended": "2026-11-15T06:45:32Z", "moves": 3, "counts": {"held": 1},
               "repos": {"one": {"base": "a" * 40, "commit": "b" * 40}},
               "boxes": {"nas": {"repo": "one", "system": "/nix/store/x-nixos-system-nas"}}}
        rec.update(change)
        folder = os.path.join(self.state, "runs", run_id)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "record.json"), "w") as f:
            json.dump(rec, f)
        return rec

    def test_part_2_would_take_the_newest_prepared_update_or_the_one_that_is_named(self):
        self.leave(NOON, prepared=MORNING)
        newest = self.prepared()
        older = self.prepared("20261114T064500Z", moves=9)
        self.assertEqual(feed.stage_check(self.state), (None, newest))
        self.assertEqual(feed.stage_check(self.state, "newest"), (None, newest))
        self.assertEqual(feed.stage_check(self.state, "20261114T064500Z"), (None, older))
        # A named update is read from its own record: no status is needed for it.
        os.remove(os.path.join(self.state, "status.json"))
        self.assertEqual(feed.stage_check(self.state, "20261114T064500Z"), (None, older))
        self.assertEqual(feed.runs_path(self.state), os.path.join(self.state, "runs"))
        self.assertEqual(feed.runs_path(self.state, 2), os.path.join(self.state, "runs-2"))

    def test_part_2_would_not_start_and_says_why_each_in_its_own_words(self):
        self.leave(MORNING, prepared=MORNING)
        self.prepared()

        def why(update="newest", running=False):
            got, record = feed.stage_check(self.state, update, running)
            self.assertIsNone(record)       # a refusal never hands an update on
            return got

        # A part is running, by its number; and a lock that could not be asked is no "free".
        self.assertEqual(why(running=1), "part 1 is running")
        self.assertEqual(why(running=2), "part 2 is running")
        self.assertIn("the press's lock was not read", why(running=PermissionError(13, "no")))
        # A name that is no update's — before anything is read.
        for name in ("", "newst", "2026-11-15", "20261115T064500", "../x", None, 7):
            with self.subTest(name=name):
                self.assertIn("names no update", why(name))
        # A hold, with what lifts it; an update that is staged; a main that is closed.
        self.stand(hold={"box": "kopia", "why": "kopia fell back", "lift": "press-lift kopia"})
        self.assertEqual(why(), "the press is held at kopia — kopia fell back; lifted by hand on "
                                "msa2: press-lift kopia")
        self.stand(hold={})
        self.assertEqual(why(), "the press is held at a box it does not name — it gives no reason")
        self.stand(staged={"run": "20261114T064500Z", "at": "2026-11-14T19:00:00Z"}, main="closed")
        self.assertEqual(why(), "an update is staged already (run 20261114T064500Z) — part 3 "
                                "takes it live")
        self.stand(main="closed")
        self.assertIn("main is closed by the press and no update is staged", why())
        # Where the press stands could not be read: never taken for "nothing holds".
        self.stand("{half a sta")
        self.assertIn("where the press stands was not read", why())
        self.stand()
        # Nothing prepared; a status that cannot be read; a status that names no run.
        self.leave(NOON, prepared=None)
        self.assertEqual(why(), "no prepared update is kept on msa2 — part 1 prepares one")
        with open(os.path.join(self.state, "status.json"), "w") as f:
            f.write("{half")
        self.assertIn("the press's status was not read", why())
        os.remove(os.path.join(self.state, "status.json"))
        self.assertIn("the press's status was not read", why())
        self.leave(MORNING, prepared=MORNING)
        # A run that is not kept, one that did not end prepared, one whose record is no record.
        self.assertEqual(why("20261101T064500Z"), "run 20261101T064500Z is not kept on msa2: it "
                                                  "never ran, or it was older than the days kept")
        self.prepared("20261113T064500Z", outcome="not prepared")
        self.assertEqual(why("20261113T064500Z"),
                         "run 20261113T064500Z is no prepared update: its record says not prepared")
        self.prepared("20261113T064500Z", outcome="running")
        self.assertIn("its record says running", why("20261113T064500Z"))
        for label, change, word in (
                ("another schema", {"schema": "press-stage/v1"}, "is not a prepared update's"),
                ("another run's record", {"id": "20261114T064500Z"}, "names another run"),
                ("no repos", {"repos": {}}, "does not name a commit for each of its repos"),
                ("a repo with no commit", {"repos": {"one": {"base": "a" * 40, "commit": None}}},
                 "does not name a commit"),
                ("a commit that is no commit", {"repos": {"one": {"base": "a" * 40, "commit": "HEAD"}}},
                 "does not name a commit"),
                ("a box with no system", {"boxes": {"nas": {"repo": "one", "system": None}}},
                 "a system for each of its boxes"),
                ("a box with no repo", {"boxes": {"nas": {"system": "/nix/store/x"}}},
                 "a system for each of its boxes")):
            with self.subTest(label):
                self.prepared(**change)
                self.assertIn(word, why())
        with open(os.path.join(self.state, "runs", "20261115T064500Z", "record.json"), "w") as f:
            f.write("{half a rec")
        self.assertIn("run 20261115T064500Z's record was not read", why())
        with open(os.path.join(self.state, "runs", "20261115T064500Z", "record.json"), "w") as f:
            f.write("[]")
        self.assertIn("is not a prepared update's", why())

    def test_the_wall_starts_part_2_only_where_the_roster_lets_it_walk_whole(self):
        # Daniel, 2026-11-21: a hand on msa2 may start a run that stops at its gates, the
        # wall starts the part. Its own check would start; the roster's word decides.
        self.leave(MORNING, prepared=MORNING)
        self.prepared()
        self.assertIsNone(feed.stage_check(self.state)[0])
        for through, why in (("gates", "the roster stops part 2 at its gates, so the wall does not "
                                       "start it"),
                             ("merge", "the roster stops part 2 at its merge, so the wall does not "
                                       "start it"),
                             (None, feed.THROUGH_UNREAD), ("", feed.THROUGH_UNREAD),
                             ("  ", feed.THROUGH_UNREAD)):
            with self.subTest(through=through):
                got = feed.answer(2, False, self.state, "newest", through)
                self.assertEqual((got["live"], got["why"], got["acts_on"], got["update"]),
                                 (False, why, None, None))
        got = feed.answer(2, False, self.state, "newest", "stage")
        self.assertEqual(got, {"part": 2, "live": True, "why": None, "does": feed.DOES[2],
                               "acts_on": "the update run 20261115T064500Z prepared",
                               "update": "20261115T064500Z"})
        # The entry is composed with the word the module handed over, or one given to it.
        self.assertEqual(feed.compose(self.state, through="stage")["parts"][1]["update"],
                         "20261115T064500Z")
        with mock.patch.dict(os.environ, {feed.THROUGH_ENV: "stage"}):
            self.assertTrue(feed.compose(self.state)["parts"][1]["live"])
        with mock.patch.dict(os.environ, {feed.THROUGH_ENV: "gates"}):
            self.assertEqual(feed.compose(self.state)["parts"][1]["why"],
                             "the roster stops part 2 at its gates, so the wall does not start it")
        env = dict(os.environ)
        env.pop(feed.THROUGH_ENV, None)
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(feed.compose(self.state)["parts"][1]["why"], feed.THROUGH_UNREAD)

    def test_part_2_answers_its_own_check_first_and_names_the_update_it_would_take(self):
        # A part running, a hold, a stage and a closed main say what they say whatever the
        # roster's word — the truest reason the row cannot start — and a named update is
        # that update or a refusal, never another.
        self.leave(MORNING, prepared=MORNING)
        older = self.prepared("20261114T064500Z")
        self.prepared()
        got = feed.answer(2, 2, self.state, "newest", "stage")
        self.assertEqual((got["live"], got["why"]), (False, "part 2 is running"))
        got = feed.answer(2, False, self.state, "20261114T064500Z", "stage")
        self.assertEqual((got["live"], got["update"], got["acts_on"]),
                         (True, older["id"], "the update run 20261114T064500Z prepared"))
        got = feed.answer(2, False, self.state, "20261113T064500Z", "gates")
        self.assertEqual((got["live"], got["why"]), (False, feed.NOT_KEPT % "20261113T064500Z"))
        feed.write_stands(self.state, main="closed")
        got = feed.answer(2, False, self.state, "newest", "stage")
        self.assertEqual((got["live"], got["why"], got["update"]), (False, feed.CLOSED, None))

    def test_part_2_does_not_take_again_the_update_the_estate_went_live_on(self):
        # Daniel, 2026-11-15: "2 should go disabled once the press completed". After part 2's
        # first real run went live, the row offered that very update again (2026-11-21,
        # [[press-refuses-live-update]]): refused by name, whether it is named or the newest.
        self.leave(MORNING, prepared=MORNING)
        older = self.prepared("20261114T064500Z")
        newest = self.prepared()
        at = "2026-11-15T21:04:10Z"
        self.stand(live={"at": at, "run": "20261115T064500Z", "by": "the lift, by hand"})
        live = ("the update run 20261115T064500Z prepared went live at 2026-11-15T21:04:10Z — "
                "part 1 prepares the next")
        self.assertEqual(feed.WENT_LIVE % ("20261115T064500Z", at), live)
        for update in ("newest", "20261115T064500Z"):
            with self.subTest(update=update):
                self.assertEqual(feed.stage_check(self.state, update), (live, None))
        # `newest` does not fall back to an older update; one named by hand is taken, since
        # how old an update is is no rule: what msa2 keeps is what can be taken.
        self.assertEqual(feed.stage_check(self.state, "20261114T064500Z"), (None, older))
        # The row says it whatever the roster's word, as for a stage or a closed main.
        for through in ("stage", "gates", None):
            with self.subTest(through=through):
                got = feed.answer(2, False, self.state, "newest", through)
                self.assertEqual((got["live"], got["why"], got["acts_on"], got["update"]),
                                 (False, live, None, None))
        with mock.patch.dict(os.environ, {feed.THROUGH_ENV: "gates"}):
            self.assertEqual(feed.compose(self.state)["parts"][1]["why"], live)
        # What the wall's start asks, by the run its row showed: the same words, exit 0.
        env = dict(os.environ, **{feed.THROUGH_ENV: "stage"})
        p = subprocess.run([sys.executable, FEED, "--state", self.state, "--answer", "2",
                            "20261115T064500Z"], capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual((json.loads(p.stdout)["live"], json.loads(p.stdout)["why"]), (False, live))
        # A hold and a stage still say theirs first.
        self.stand(live={"at": at, "run": "20261115T064500Z"},
                   staged={"run": "20261115T064500Z", "at": at}, main="closed")
        self.assertIn("an update is staged already", feed.stage_check(self.state)[0])
        # When the estate last went live as msa2's module seeds it — the old press's last
        # ending, which names no update — refuses nothing; nor does a live one of another run,
        # which is refused only by its own name.
        self.stand(live={"at": "2026-11-09T00:27:50Z", "run": None, "by": "the old press"})
        self.assertEqual(feed.stage_check(self.state), (None, newest))
        self.stand(live={"at": at, "run": "20261114T064500Z", "by": "the lift, by hand"})
        self.assertEqual(feed.stage_check(self.state), (None, newest))
        self.assertEqual(feed.stage_check(self.state, "20261114T064500Z"),
                         (feed.WENT_LIVE % ("20261114T064500Z", at), None))
        # One that names no time is refused all the same, and says it does not name one; an
        # update that went live is refused even once its record is no longer kept.
        for live_at in (None, "", 7):
            with self.subTest(at=live_at):
                self.stand(live={"run": "20261115T064500Z", "at": live_at})
                self.assertEqual(feed.stage_check(self.state)[0],
                                 feed.WENT_LIVE % ("20261115T064500Z", "a time it does not name"))
        shutil.rmtree(os.path.join(self.state, "runs", "20261115T064500Z"))
        self.stand(live={"at": at, "run": "20261115T064500Z"})
        self.assertEqual(feed.stage_check(self.state), (live, None))

    def test_part_2_is_asked_of_an_update_by_hand_as_the_wall_asks_it(self):
        self.leave(MORNING, prepared=MORNING)
        self.prepared()
        env = dict(os.environ, **{feed.THROUGH_ENV: "stage"})
        for args in (("--answer", "2"), ("--answer", "2", "newest"),
                     ("--answer", "2", "20261115T064500Z")):
            with self.subTest(args=args):
                p = subprocess.run([sys.executable, FEED, "--state", self.state] + list(args),
                                   capture_output=True, text=True, timeout=60, env=env)
                self.assertEqual((p.returncode, p.stderr), (0, ""))
                got = json.loads(p.stdout)
                self.assertEqual((got["live"], got["update"]), (True, "20261115T064500Z"))
        p = subprocess.run([sys.executable, FEED, "--state", self.state, "--answer", "2",
                            "20261114T064500Z"], capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(json.loads(p.stdout)["why"], feed.NOT_KEPT % "20261114T064500Z")
        # Without the roster's word the row would not start, whatever the check says.
        p = self.cli("--state", self.state, "--answer", "2")
        self.assertEqual(json.loads(p.stdout)["why"], feed.THROUGH_UNREAD)
        # An update is a run's name or `newest`, and only part 2 is asked of one.
        for args in (("--answer", "2", "yesterday"), ("--answer", "1", "20261115T064500Z"),
                     ("--answer", "3", "newest"), ("--answer", "2", "newest", "x")):
            with self.subTest(args=args):
                p = self.cli("--state", self.state, *args)
                self.assertEqual((p.returncode, p.stdout), (2, ""))

    def test_a_part_the_press_does_not_have_is_refused(self):
        for part in (0, 4, "1", None):
            with self.subTest(part=part), self.assertRaises(feed.Refusal):
                feed.answer(part, False)

    # -- the entry -----------------------------------------------------------------------

    def test_at_rest_the_entry_says_what_is_prepared_and_that_part_1_would_start(self):
        self.leave(MORNING, prepared=MORNING)
        got = feed.compose(self.state)
        self.assertEqual(sorted(got), ["parts", "run", "schema", "stands", "unread", "written"])
        self.assertEqual(got["schema"], "press-feed/v1")
        self.assertIsNone(got["unread"])
        # MORNING is a run from before runs decided what moves: its count is not known, and
        # is not said to be none.
        self.assertEqual(got["stands"], {"prepared": {"run": "20261115T064500Z",
                                                     "at": "2026-11-15T06:45:32Z", "moves": None,
                                                     "held": None, "by_hand": None},
                                         "staged": None, "live": None, "main": "open", "hold": None})
        # A status with no walk gives a run with no stations, and never another run's. The
        # update a run of part 1 carries is the one it made.
        self.assertEqual(got["run"], {"part": 1, "id": "20261115T064500Z",
                                      "started": "2026-11-15T06:45:00Z",
                                      "ended": "2026-11-15T06:45:32Z", "outcome": "prepared",
                                      "ok": True, "why": [], "point": None, "acts": None,
                                      "headline": None, "detail": None,
                                      "update": {"prepared": "2026-11-15T06:45:32Z",
                                                 "staged": None, "live": None}})
        self.assertEqual([p["part"] for p in got["parts"]], [1, 2, 3])
        self.assertEqual(got["parts"][0], {"part": 1, "live": True, "why": None,
                                           "does": feed.DOES[1], "acts_on": feed.ACTS_ON[1],
                                           "update": None,
                                           "last": {"at": "2026-11-15T06:45:32Z",
                                                    "outcome": "prepared"}})
        # Part 2 says its own check: the update this status names is not kept in this folder.
        self.assertEqual((got["parts"][1]["live"], got["parts"][1]["why"], got["parts"][1]["last"]),
                         (False, feed.NOT_KEPT % "20261115T064500Z", None))
        self.assertEqual((got["parts"][2]["live"], got["parts"][2]["why"], got["parts"][2]["last"]),
                         (False, feed.NOTHING_STAGED, None))

    def test_a_run_that_did_not_end_prepared_is_the_last_run_and_the_older_update_still_stands(self):
        self.leave(NOON, prepared=MORNING)
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["id"], got["run"]["outcome"], got["run"]["why"]),
                         ("20261115T120000Z", "not prepared", NOON["why"]))
        self.assertEqual(got["parts"][0]["last"], {"at": "2026-11-15T12:00:26Z",
                                                   "outcome": "not prepared"})
        self.assertTrue(got["parts"][0]["live"])
        self.assertEqual(got["stands"]["prepared"]["run"], "20261115T064500Z")

    def test_while_a_run_is_in_flight_the_entry_says_so_and_keeps_what_ended_before_it(self):
        self.leave(FLYING, finished=NOON, prepared=MORNING)
        self.hold()
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["id"], got["run"]["outcome"], got["run"]["ended"]),
                         ("20261115T130000Z", "running", None))
        self.assertEqual((got["parts"][0]["live"], got["parts"][0]["why"]),
                         (False, "part 1 is running"))
        self.assertEqual(got["parts"][0]["last"], {"at": "2026-11-15T12:00:26Z",
                                                   "outcome": "not prepared"})
        self.assertEqual(got["stands"]["prepared"]["run"], "20261115T064500Z")

    def test_a_run_tells_of_the_lock_it_holds_itself_which_it_cannot_ask(self):
        # At its start: the status says running, and the run says so of its own lock.
        self.leave(FLYING, finished=MORNING, prepared=MORNING)
        with mock.patch.object(feed, "held", side_effect=AssertionError("asked the lock")):
            got = feed.compose(self.state, mine="running")
            self.assertEqual((got["run"]["outcome"], got["parts"][0]["live"]), ("running", False))
            # At its end: the status says how it ended, and part 1 would start again although
            # this process still holds the lock.
            self.leave(dict(FLYING, outcome="prepared", ended="2026-11-15T13:00:20Z"))
            got = feed.compose(self.state, mine="ended")
            self.assertEqual((got["run"]["outcome"], got["parts"][0]["live"]), ("prepared", True))
        with self.assertRaises(ValueError):
            feed.compose(self.state, mine="flying")

    def test_a_run_that_ended_without_a_word_is_told_to_the_wall_as_died(self):
        # The status still says running, and nothing holds the lock.
        self.leave(FLYING, finished=MORNING, prepared=MORNING)
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["id"], got["run"]["outcome"]), ("20261115T130000Z", "died"))
        self.assertEqual(got["run"]["why"], [feed.DIED])
        self.assertTrue(got["parts"][0]["live"])
        # It is the run that ran last, and it has no end: its start is when.
        self.assertEqual(got["parts"][0]["last"], {"at": "2026-11-15T13:00:00Z", "outcome": "died"})

    def test_a_lock_that_could_not_be_asked_leaves_the_run_as_the_status_has_it(self):
        self.leave(FLYING, finished=MORNING, prepared=MORNING)
        with mock.patch.object(feed, "held", side_effect=OSError(5, "Input/output error")):
            got = feed.compose(self.state)
        self.assertEqual(got["run"]["outcome"], "running")
        self.assertFalse(got["parts"][0]["live"])
        self.assertIn("the press's lock was not read", got["parts"][0]["why"])

    def test_a_status_that_cannot_be_read_is_unread_by_name_and_never_nothing_prepared(self):
        whole = {"schema": "press-status/v1", "newest": MORNING, "finished": MORNING,
                 "prepared": MORNING, "process": None}
        cases = [
            ("no file", None, "the press's status was not read"),
            ("half a file", "{half a stat", "the press's status was not read"),
            ("another schema", dict(whole, schema="press-prepared/v2"), "is not a press-status/v1"),
            ("no run", dict(whole, newest=None, finished=None, prepared=None), "names no run"),
            ("a run with no outcome", dict(whole, newest={"id": "20261115T064500Z", "why": []}),
             "names no run under `newest`"),
            ("a prepared update that is no run", dict(whole, prepared={"id": 7}),
             "names no run under `prepared`"),
        ]
        path = os.path.join(self.state, "status.json")
        for label, status, word in cases:
            with self.subTest(label):
                if status is None:
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(path)
                else:
                    with open(path, "w") as f:
                        f.write(status if isinstance(status, str) else json.dumps(status))
                got = feed.compose(self.state)
                self.assertIn(word, got["unread"])
                self.assertIsNone(got["run"])
                self.assertIsNone(got["stands"]["prepared"])
                self.assertIsNone(got["parts"][0]["last"])
                # The lock was still asked: part 1's answer does not rest on the status.
                self.assertTrue(got["parts"][0]["live"])

    # -- the walk ------------------------------------------------------------------------

    def test_a_runs_walk_is_in_the_entry_with_the_station_it_stands_at(self):
        self.leave(FLYING, finished=MORNING, prepared=MORNING,
                   walk=walk_of(FLYING, "done", "on", "wait"))
        self.hold()
        run = feed.compose(self.state)["run"]
        self.assertEqual(run["point"], "build-nas")
        self.assertEqual([(act["id"], act["st"]) for act in run["acts"]],
                         [("repos", "done"), ("build-nas", "on"), ("views", "wait")])
        self.assertEqual(run["acts"][1]["since"], 1794000000)
        # A run in flight has made nothing yet: no tooth of its update has a time.
        self.assertEqual(run["update"], {"prepared": None, "staged": None, "live": None})

    def test_a_walk_under_another_runs_name_is_never_drawn_under_this_one(self):
        cases = [("another run's", walk_of(MORNING, "done", "done", "done")),
                 ("no name", dict(walk_of(FLYING, "done", "on", "wait"), run=None)),
                 ("no stations", {"run": FLYING["id"], "point": None, "acts": "repos"}),
                 ("a station that is no station", {"run": FLYING["id"], "acts": [{"id": "repos"}]}),
                 ("not a walk", ["repos"])]
        self.hold()
        for label, walk in cases:
            with self.subTest(label):
                self.leave(FLYING, finished=MORNING, prepared=MORNING, walk=walk)
                run = feed.compose(self.state)["run"]
                self.assertEqual((run["id"], run["outcome"]), (FLYING["id"], "running"))
                self.assertEqual((run["point"], run["acts"]), (None, None))

    def test_a_run_that_ended_without_a_word_leaves_the_stations_it_ran_bad(self):
        self.leave(FLYING, finished=MORNING, prepared=MORNING,
                   walk=walk_of(FLYING, "done", "on", "wait"))
        run = feed.compose(self.state)["run"]
        self.assertEqual(run["outcome"], "died")
        self.assertEqual([(act["id"], act["st"], act.get("failed")) for act in run["acts"]],
                         [("repos", "done", None), ("build-nas", "bad", "ended without a word"),
                          ("views", "wait", None)])
        self.assertNotIn("doing", run["acts"][1])
        # The station it stood at is still the one the entry names.
        self.assertEqual(run["point"], "build-nas")

    def test_the_update_a_run_of_part_1_carries_is_prepared_only_when_it_ended_so(self):
        self.leave(NOON, prepared=MORNING)
        self.assertEqual(feed.compose(self.state)["run"]["update"],
                         {"prepared": None, "staged": None, "live": None})

    def test_a_run_says_itself_whether_it_ended_with_its_parts_product(self):
        self.leave(MORNING, prepared=MORNING)
        self.assertIs(feed.compose(self.state)["run"]["ok"], True)
        self.leave(NOON, prepared=MORNING)
        self.assertIs(feed.compose(self.state)["run"]["ok"], False)
        # A product is its part's own word: a run of part 2 that ended `prepared` made none.
        self.leave_part(2, STAGED)
        self.assertIs(feed.compose(self.state)["run"]["ok"], True)
        self.leave_part(2, dict(STAGED, outcome="prepared"))
        self.assertIs(feed.compose(self.state)["run"]["ok"], False)
        # In flight it has not ended, and that is neither.
        self.leave_part(2, STAGING)
        self.hold()
        self.assertIsNone(feed.compose(self.state)["run"]["ok"])

    def test_a_parts_own_words_ride_its_walk_and_no_other_runs(self):
        self.leave(MORNING, prepared=MORNING)
        # Part 1 says neither, and is told with neither.
        run = feed.compose(self.state)["run"]
        self.assertEqual((run["headline"], run["detail"]), (None, None))
        acts = [{"id": "stage-nas", "name": "nas", "ph": "every box stages", "say": "nas staging",
                 "st": "on", "since": 1794080000, "box": True}]
        said = {"run": STAGING["id"], "point": "stage-nas", "acts": acts,
                "headline": "3 of 6 staged", "detail": "msa2, wallbee and forgebee are staging"}
        self.leave_part(2, STAGING, walk=said)
        self.hold()
        run = feed.compose(self.state)["run"]
        self.assertEqual((run["headline"], run["detail"]),
                         ("3 of 6 staged", "msa2, wallbee and forgebee are staging"))
        cases = [("another run's walk", dict(said, run=MORNING["id"])),
                 ("words with no stations", dict(said, acts="none")),
                 ("words that are no words", dict(said, headline=6, detail=["staging"])),
                 ("empty words", dict(said, headline=" ", detail=""))]
        for label, walk in cases:
            with self.subTest(label):
                self.leave_part(2, STAGING, walk=walk)
                run = feed.compose(self.state)["run"]
                self.assertEqual((run["headline"], run["detail"]), (None, None))
        # A sentence is sized for the band's line, and is one line.
        self.leave_part(2, STAGING, walk=dict(said, detail="staging\n" + "x" * 900))
        detail = feed.compose(self.state)["run"]["detail"]
        self.assertEqual((len(detail), detail[:9], detail[-1]), (400, "staging x", "…"))

    def test_a_run_that_ended_without_a_word_keeps_nothing_it_last_said_of_itself(self):
        self.leave(MORNING, prepared=MORNING)
        acts = [{"id": "stage-nas", "name": "nas", "ph": "every box stages", "say": "nas staging",
                 "st": "on", "since": 1794080000, "box": True}]
        self.leave_part(2, STAGING, walk={"run": STAGING["id"], "point": "stage-nas", "acts": acts,
                                          "headline": "0 of 6 staged", "detail": "nas is staging"})
        run = feed.compose(self.state)["run"]          # nothing holds the lock
        self.assertEqual((run["outcome"], run["ok"], run["headline"], run["detail"]),
                         ("died", False, None, None))
        self.assertEqual((run["acts"][0]["st"], run["acts"][0]["failed"]),
                         ("bad", "ended without a word"))

    # -- where the press stands ----------------------------------------------------------

    def test_with_no_word_of_where_it_stands_nothing_is_staged_and_main_is_open(self):
        self.leave(MORNING, prepared=MORNING)
        got = feed.compose(self.state)
        self.assertEqual((got["stands"]["staged"], got["stands"]["live"], got["stands"]["main"],
                          got["stands"]["hold"], got["unread"]), (None, None, "open", None, None))

    def test_when_the_estate_last_went_live_is_relayed_as_it_was_written(self):
        self.leave(MORNING, prepared=MORNING)
        seed = {"at": "2026-11-09T00:27:50Z", "run": None, "by": "the old press"}
        self.stand(live=seed)
        got = feed.compose(self.state)
        self.assertEqual(got["stands"]["live"], seed)
        self.assertEqual((got["stands"]["main"], got["stands"]["staged"], got["stands"]["hold"]),
                         ("open", None, None))
        self.assertIsNone(got["unread"])

    def test_a_staged_update_a_closed_main_and_a_hold_are_relayed_as_they_were_written(self):
        self.leave(MORNING, prepared=MORNING)
        staged = {"run": "20261115T064500Z", "at": "2026-11-15T19:42:08Z"}
        hold = {"box": "kopia", "at": "2026-11-16T05:00:00Z", "why": "kopia fell back",
                "lift": "press-lift", "run": {"part": 3, "id": "20261116T045000Z", "acts": []}}
        self.stand(staged=staged, main="closed", hold=hold)
        got = feed.compose(self.state)["stands"]
        self.assertEqual((got["staged"], got["main"], got["hold"], got["live"]),
                         (staged, "closed", hold, None))
        self.assertEqual(got["prepared"]["run"], "20261115T064500Z")

    def test_where_it_stands_that_cannot_be_read_is_unread_and_main_is_not_called_open(self):
        self.leave(MORNING, prepared=MORNING)
        cases = [("half a file", "{half a sta", "where the press stands was not read"),
                 ("another schema", json.dumps({"schema": "press-status/v1"}), "is not a press-stands/v1"),
                 ("a list", "[]", "is not a press-stands/v1"),
                 ("a main that is neither", json.dumps({"schema": "press-stands/v1", "main": "ajar"}),
                  "says main is 'ajar'"),
                 ("a hold that is no hold", json.dumps({"schema": "press-stands/v1", "hold": "kopia"}),
                  "names no `hold`"),
                 ("a staged that is no update", json.dumps({"schema": "press-stands/v1", "staged": 7}),
                  "names no `staged`")]
        for label, text, word in cases:
            with self.subTest(label):
                self.stand(text)
                got = feed.compose(self.state)
                self.assertIn(word, got["unread"])
                self.assertEqual((got["stands"]["staged"], got["stands"]["live"],
                                  got["stands"]["main"], got["stands"]["hold"]),
                                 (None, None, None, None))
                # What was read is still told: the status is not what failed.
                self.assertEqual(got["stands"]["prepared"]["run"], "20261115T064500Z")
                self.assertEqual(got["run"]["id"], "20261115T064500Z")
        # A folder where the file is: not an absent file, and said.
        os.remove(os.path.join(self.state, "stands.json"))
        os.makedirs(os.path.join(self.state, "stands.json"))
        self.assertIn("where the press stands was not read", feed.compose(self.state)["unread"])

    # -- a later part's run --------------------------------------------------------------

    def test_a_later_part_that_has_never_run_has_no_status_and_that_is_not_unread(self):
        self.leave(MORNING, prepared=MORNING)
        got = feed.compose(self.state)
        self.assertIsNone(got["unread"])
        self.assertEqual([part["last"] for part in got["parts"][1:]], [None, None])
        self.assertEqual(feed.status_path(self.state), os.path.join(self.state, "status.json"))
        self.assertEqual(feed.status_path(self.state, 2), os.path.join(self.state, "status-2.json"))

    def test_a_later_part_in_flight_is_the_run_and_part_1_keeps_its_own_last(self):
        self.leave(MORNING, prepared=MORNING)
        walk = {"run": STAGING["id"], "point": "stage-nas",
                "acts": [{"id": "merge", "name": "merge", "ph": "land", "say": "the merge", "st": "done"},
                         {"id": "stage-nas", "name": "nas", "ph": "every box stages",
                          "say": "nas staging", "st": "on", "since": 1794080000, "box": True}]}
        self.leave_part(2, STAGING, walk=walk)
        self.hold()
        got = feed.compose(self.state)
        run = got["run"]
        self.assertEqual((run["part"], run["id"], run["outcome"]), (2, STAGING["id"], "running"))
        self.assertEqual((run["point"], [act["id"] for act in run["acts"]]),
                         ("stage-nas", ["merge", "stage-nas"]))
        # The update it carries is its own word, relayed.
        self.assertEqual(run["update"], STAGING["update"])
        self.assertEqual(got["parts"][0]["last"], {"at": "2026-11-15T06:45:32Z", "outcome": "prepared"})
        self.assertIsNone(got["parts"][1]["last"])

    def test_the_last_run_that_ended_is_the_run_whichever_part_it_was(self):
        self.leave(MORNING, prepared=MORNING)
        self.leave_part(2, STAGED)
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["part"], got["run"]["outcome"]), (2, "staged"))
        self.assertEqual(got["parts"][1]["last"], {"at": "2026-11-15T19:42:08Z", "outcome": "staged"})
        # The next morning's run of part 1 is then the last that ended, and part 2 keeps its own.
        tomorrow = run_of("20261116T064500Z", "prepared", ended="2026-11-16T06:45:29Z")
        self.leave(tomorrow, prepared=tomorrow)
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["part"], got["run"]["id"]), (1, "20261116T064500Z"))
        self.assertEqual(got["parts"][1]["last"], {"at": "2026-11-15T19:42:08Z", "outcome": "staged"})

    def test_a_run_of_part_1_in_flight_is_the_run_while_a_later_part_has_ended(self):
        self.leave(run_of("20261116T064500Z", "running"), finished=MORNING, prepared=MORNING)
        self.leave_part(2, STAGED)
        self.hold()
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["part"], got["run"]["outcome"]), (1, "running"))
        self.assertEqual(got["parts"][1]["last"]["outcome"], "staged")

    def test_a_later_part_that_ended_without_a_word_is_told_as_died(self):
        self.leave(MORNING, prepared=MORNING)
        self.leave_part(2, STAGING)
        got = feed.compose(self.state)          # nothing holds the lock
        self.assertEqual((got["run"]["part"], got["run"]["outcome"], got["run"]["why"]),
                         (2, "died", [feed.DIED]))
        self.assertEqual(got["parts"][1]["last"], {"at": "2026-11-15T19:31:00Z", "outcome": "died"})

    # -- a run that carries on after the press's own box rebooted ---------------------------

    def carry(self, until="2099-01-01T00:00:00Z", **change):
        """The file part 3 writes right before it sends msa2's own reboot (live.py)."""
        carry = dict(run="20261124T230000Z", box="msa2", boot_id="boot-1",
                     since="2026-11-24T23:10:00Z", until=until)
        carry.update(change)
        feed.write_carry(self.state, **carry)

    def test_a_run_that_carries_on_after_the_press_s_own_reboot_is_a_part_that_runs(self):
        self.leave(MORNING, prepared=MORNING)
        self.leave_part(3, run_of("20261124T230000Z", "running"))
        self.carry()
        # Nothing holds the kernel's lock — the run went down with msa2 — and part 3 runs all
        # the same: every answer says so, and the wall shows the run in flight, never died.
        self.assertEqual(feed.held(self.state),
                         (True, "part 3, run 20261124T230000Z, carries on after msa2's reboot"))
        self.assertEqual(feed.held(self.state, carry=False), (False, ""))
        self.assertEqual(feed.ask(self.state), 3)
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["part"], got["run"]["outcome"]), (3, "running"))
        self.assertEqual([(p["live"], p["why"]) for p in got["parts"]],
                         [(False, "part 3 is running")] * 3)
        # Every start is turned away in a running part's words — part 1's timer that catches up
        # after the boot among them — and the lock is left free for part 3's own start.
        fd, holder = feed.claim(self.state)
        self.assertEqual((fd, feed.running_words(feed.part_of(holder))), (None, "part 3 is running"))
        fd, holder = feed.claim(self.state, carry_on=True)
        self.addCleanup(os.close, fd)
        self.assertIsNotNone(fd)
        self.assertIsNone(holder)

    def test_a_run_whose_time_to_carry_on_has_passed_holds_nothing(self):
        self.leave(MORNING, prepared=MORNING)
        self.leave_part(3, run_of("20261124T230000Z", "running"))
        self.carry(until="2026-11-01T00:00:00Z")
        self.assertEqual(feed.held(self.state), (False, ""))
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["part"], got["run"]["outcome"]), (3, "died"))
        fd, holder = feed.claim(self.state)
        self.addCleanup(os.close, fd)
        self.assertIsNotNone(fd)
        # Gone, it is no run at all.
        feed.drop_carry(self.state)
        feed.drop_carry(self.state)
        self.assertIsNone(feed.read_carry(self.state))

    def test_a_carry_on_file_that_cannot_be_read_is_a_lock_that_could_not_be_asked(self):
        for what, text in (("half a file", "{half"), ("another schema", json.dumps({"schema": "x"})),
                           ("no time", json.dumps({"schema": feed.CARRY_SCHEMA, "run": "20261124T230000Z",
                                                   "box": "msa2", "boot_id": "b", "since": "s",
                                                   "until": "soon"}))):
            with self.subTest(what):
                with open(feed.carry_path(self.state), "w") as f:
                    f.write(text)
                with self.assertRaises(OSError):
                    feed.held(self.state)
                self.assertIsInstance(feed.ask(self.state), OSError)
                self.assertFalse(feed.answer(1, feed.ask(self.state))["live"])
                fd, holder = feed.claim(self.state)
                self.assertEqual((fd, feed.part_of(holder)), (None, 3))
        with self.assertRaises(ValueError):
            feed.write_carry(self.state, run="20261124T230000Z", box="msa2")

    def test_of_two_runs_that_say_running_the_one_that_started_last_holds_the_lock(self):
        self.leave(FLYING, finished=MORNING, prepared=MORNING)   # started 13:00, never ended
        self.leave_part(2, STAGING)                               # started 19:31
        self.hold()
        got = feed.compose(self.state)
        self.assertEqual((got["run"]["part"], got["run"]["outcome"]), (2, "running"))
        self.assertEqual(got["parts"][0]["last"], {"at": "2026-11-15T13:00:00Z", "outcome": "died"})

    def test_a_later_parts_status_that_cannot_be_read_is_unread_by_its_part(self):
        self.leave(MORNING, prepared=MORNING)
        with open(os.path.join(self.state, "status-3.json"), "w") as f:
            f.write("{half a stat")
        got = feed.compose(self.state)
        self.assertIn("part 3's status was not read", got["unread"])
        # Part 1's is still told.
        self.assertEqual((got["run"]["part"], got["run"]["id"]), (1, "20261115T064500Z"))
        self.assertEqual(got["stands"]["prepared"]["run"], "20261115T064500Z")
        # Two things unread are both named.
        self.stand("{")
        got = feed.compose(self.state)
        self.assertIn("part 3's status was not read", got["unread"])
        self.assertIn("where the press stands was not read", got["unread"])

    # -- writing it ----------------------------------------------------------------------

    def test_a_write_leaves_one_whole_file_and_no_other(self):
        self.leave(MORNING, prepared=MORNING)
        got = feed.write(self.state)
        self.assertEqual(self.entry(), got)
        self.assertEqual(sorted(os.listdir(self.state)),
                         ["feed.json", "feed.lock", "status.json"])

    def test_every_write_reads_what_is_true_only_once_it_holds_the_entry(self):
        self.leave(MORNING, prepared=MORNING)
        seen = []

        def composed(state, mine=None, when=None, part=1):
            other = os.open(os.path.join(state, "feed.lock"), os.O_RDWR)
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                seen.append("free")
            except BlockingIOError:
                seen.append("held")
            finally:
                os.close(other)
            return {"schema": "press-feed/v1"}

        with mock.patch.object(feed, "compose", composed):
            feed.write(self.state)
        self.assertEqual(seen, ["held"])

    def test_a_writer_waits_for_the_other_and_gives_up_by_name(self):
        self.leave(MORNING, prepared=MORNING)
        other = os.open(os.path.join(self.state, "feed.lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, other)
        fcntl.flock(other, fcntl.LOCK_EX)
        with mock.patch.object(feed, "WRITE_TRIES", 4), mock.patch.object(feed, "WRITE_WAIT_S", 0.01):
            with self.assertRaises(feed.Busy) as caught:
                feed.write(self.state)
        self.assertIn("another writer held the entry", str(caught.exception))
        self.assertFalse(os.path.exists(os.path.join(self.state, "feed.json")))
        # Once the other is done, the wait is all it costs.
        threading.Timer(0.2, lambda: fcntl.flock(other, fcntl.LOCK_UN)).start()
        self.assertEqual(feed.write(self.state)["run"]["id"], "20261115T064500Z")

    def test_a_folder_that_will_not_take_the_entry_is_an_error_and_never_half_a_file(self):
        self.leave(MORNING, prepared=MORNING)
        os.makedirs(os.path.join(self.state, "feed.json", "in-the-way"))
        with self.assertRaises(OSError):
            feed.write(self.state)

    # -- by hand, and for the button -----------------------------------------------------

    def test_an_answer_is_one_line_of_json_asked_of_the_lock_alone(self):
        p = self.cli("--state", self.state, "--answer", "1")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(json.loads(p.stdout), feed.answer(1, False))
        self.assertEqual(p.stdout.count("\n"), 1)
        self.hold()
        p = self.cli("--state", self.state, "--answer", "1")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["why"], "part 1 is running")
        p = self.cli("--state", self.state, "--answer", "3")
        self.assertEqual(json.loads(p.stdout)["why"], "part 1 is running")
        # No status was read for any of them, and nothing was written.
        self.assertEqual(os.listdir(self.state), ["lock"])

    def test_an_answer_that_could_not_be_had_is_exit_1_and_nothing_on_stdout(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(feed, "held", side_effect=PermissionError(13, "Permission denied")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = feed.main(["--state", self.state, "--answer", "1"])
        self.assertEqual((code, out.getvalue()), (1, ""))
        self.assertIn("the press's lock was not read", err.getvalue())

    def test_a_write_by_hand_says_what_it_wrote(self):
        self.leave(MORNING, prepared=MORNING)
        p = self.cli("--state", self.state, "--write")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("written: run 20261115T064500Z prepared; part 1 would start", p.stdout)
        self.assertEqual(self.entry()["run"]["id"], "20261115T064500Z")
        os.remove(os.path.join(self.state, "feed.json"))
        os.makedirs(os.path.join(self.state, "feed.json", "in-the-way"))
        p = self.cli("--state", self.state, "--write")
        self.assertEqual(p.returncode, 1)
        self.assertIn("the entry was not written", p.stderr)

    def test_what_it_does_not_understand_is_refused_before_anything_is_read(self):
        cases = [
            ("no argument", []),
            ("no mode", ["--state", self.state]),
            ("both modes", ["--state", self.state, "--write", "--answer", "1"]),
            ("an unknown argument", ["--state", self.state, "--write", "--now"]),
            ("a part the press does not have", ["--state", self.state, "--answer", "4"]),
            ("a part that is no number", ["--state", self.state, "--answer", "one"]),
            ("a state folder that is no path", ["--state", "state", "--write"]),
            ("the modes the other way round", ["--write", "--state", self.state]),
        ]
        for label, argv in cases:
            with self.subTest(label):
                p = self.cli(*argv)
                self.assertEqual(p.returncode, 2, label)
                self.assertIn("refused:", p.stderr)
                self.assertIn(feed.USAGE, p.stderr)
                self.assertEqual(p.stdout, "")
                self.assertEqual(os.listdir(self.state), [], label)


    def test_where_the_press_stands_is_written_key_by_key_and_never_over_what_was_not_read(self):
        state = self.state
        path = feed.stands_path(state)
        # A file that is not there is all quiet; a write names its keys and makes the rest.
        self.assertEqual(feed.write_stands(state, main="closed"),
                         {"schema": "press-stands/v1", "main": "closed"})
        with open(path, "w") as f:
            json.dump({"schema": "press-stands/v1", "main": "closed",
                       "live": {"at": "2026-11-09T00:27:50Z", "run": None, "by": "the old press"}}, f)
        hold = {"box": "the merge", "at": "2026-11-18T20:00:00Z", "why": "a drill",
                "lift": "manamesh-press lift", "run": None}
        # The keys a writer names change; the others stay — `live`, which the module seeds.
        self.assertEqual(feed.write_stands(state, hold=hold)["live"]["by"], "the old press")
        self.assertEqual(feed.read_stands(path),
                         {"schema": "press-stands/v1", "main": "closed", "hold": hold,
                          "live": {"at": "2026-11-09T00:27:50Z", "run": None, "by": "the old press"}})
        self.assertEqual(feed.write_stands(state, main="open", hold=None)["hold"], None)
        self.assertEqual(feed.read_stands(path)["main"], "open")
        self.assertFalse(os.path.exists(path + ".tmp"))
        before = open(path).read()
        # What it has no key for, and what is no value of a key, is refused with nothing written.
        for change in ({"mian": "closed"}, {"main": "ajar"}, {"hold": "kopia"}, {"staged": ["x"]}):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    feed.write_stands(state, **change)
                self.assertEqual(open(path).read(), before)
        # And a file that could not be read is never written over: what it held is not known.
        for text in ("{ not json", json.dumps({"schema": "something-else/v1", "main": "closed"}),
                     json.dumps({"schema": "press-stands/v1", "main": "ajar"})):
            with self.subTest(text=text[:20]):
                with open(path, "w") as f:
                    f.write(text)
                with self.assertRaises(feed.Unread):
                    feed.write_stands(state, main="open")
                self.assertEqual(open(path).read(), text)

if __name__ == "__main__":
    unittest.main(verbosity=2)
