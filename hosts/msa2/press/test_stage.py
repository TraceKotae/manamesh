#!/usr/bin/env python3
"""The suite of press-stage (stage.py, beside this file): part 2's first station, `take`,
with every ending it has fired once. It runs where msa2's system is built
(hosts/msa2/press.nix), on the unit's own PATH, so a broken ending fails the gate and the
box's converge — never the first run that meets it. By hand:
`python3 hosts/msa2/press/test_stage.py`, with git on PATH.

A prepared update is not made up here: each test first runs part 1 itself (prepare.py) over
the rig of its own suite (test_prepare.py — real git over repos made there, and that suite's
stand-ins for `nix` and for the pins' program), so what part 2 takes is a record and a
commit exactly as part 1 leaves them. Then `main` moves, or does not, by real commits in
the repos' homes, and part 2 is started. What no stand-in can show — a real lock under a
real `nix build`, a real box's system path — is proven on msa2 and recorded in the folder's
README.
"""
import contextlib
import datetime
import fcntl
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import feed  # noqa: E402
import test_prepare as part1  # noqa: E402 — its rig, and its stand-ins

STAGE = os.path.join(HERE, "stage.py")
MARKER = part1.MARKER
NEW_NIXPKGS = part1.NEW_NIXPKGS
OLD_NIXPKGS = part1.HELD[part1.NIXPKGS]
STOPS_HERE = ("the update is taken and built on today's main, and nothing was pushed — the run "
              "stops after `take`: the gates, the merge and the boxes' stage are not built yet")

# A file a pin lives in: twenty lines, the pin in the middle, so that a landing can change a
# line of the same file that is not the pin's and not beside it.
PIN_AT = 10


def pin_file(tag="0.82.0", **other):
    lines = ["# line %d" % n for n in range(1, 21)]
    lines[PIN_AT - 1] = 'finalImageTag = "%s";' % tag
    for at, text in other.items():
        lines[int(at[1:]) - 1] = text
    return "\n".join(lines) + "\n"


# A lock as Nix writes one: a key a line, so that two changes to it are two places in a file.
def lock_text(**revs):
    lock = json.loads(json.dumps(part1.LOCK))
    for name, rev in revs.items():
        lock["nodes"][name]["locked"]["rev"] = rev
    return json.dumps(lock, indent=2, sort_keys=True) + "\n"


def load_stage():
    spec = importlib.util.spec_from_file_location("press_stage", STAGE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Rig(part1.Rig):
    """Part 1's rig — two repos, three boxes — with a pin's file and a lock of many lines on
    both repos' `main`, and what part 2 adds: its own starts, runs and reads."""

    def __init__(self, tmp):
        super().__init__(tmp)
        for name in ("one", "two"):
            self.land(name, {"pins/sidecar.nix": pin_file(), "flake.lock": lock_text()}, "a pin")

    def land(self, name, files, text="a landing"):
        """A landing on a repo's `main`, at its home: these files, as one commit."""
        work = self.url(name)
        for path, body in files.items():
            full = os.path.join(work, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(body)
        self.git("add", "-A", cwd=work)
        self.git("commit", "--quiet", "-m", text, cwd=work)
        self.tips[name] = self.git("rev-parse", "HEAD", cwd=work)
        return self.tips[name]

    def prepared(self, moving=True):
        """Part 1, run once: an update that moves nixpkgs in both repos and the pin in `one`
        — or, with `moving` false, one that moves nothing. Returns its record."""
        if moving:
            self.plan(tips={part1.NIXPKGS: NEW_NIXPKGS},
                      pins={"write": {"one": {"pins/sidecar.nix": pin_file("0.83.0")}},
                            "say": {"one": {"suffix": "; sidecar 0.82.0 → 0.83.0",
                                            "suffix_compact": "; sidecar",
                                            "lines": ["sidecar 0.82.0 → 0.83.0"]}},
                            "subjects": [{"key": "sidecar", "outcome": "moved"}]})
        p = self.start()
        if p.returncode != 0 or self.record()["outcome"] != "prepared":
            raise AssertionError("part 1 did not prepare an update: %s" % (p.stdout + p.stderr))
        self.plan()
        return self.record()

    def stage(self, update="newest", roster=None, args=None):
        if args is None:
            args = ["--roster", roster or self.roster(), "--update", update]
        return subprocess.run([sys.executable, STAGE] + args, env=self.env, capture_output=True,
                              text=True, timeout=120)

    def spawn_stage(self, update="newest"):
        return subprocess.Popen([sys.executable, STAGE, "--roster", self.roster(), "--update", update],
                                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True)

    def runs2(self):
        folder = os.path.join(self.state, "runs-2")
        return sorted(entry for entry in os.listdir(folder) if entry[:1].isdigit()) \
            if os.path.isdir(folder) else []

    def record2(self, run_id=None):
        with open(os.path.join(self.state, "runs-2", run_id or self.runs2()[-1], "record.json")) as f:
            return json.load(f)

    def status2(self):
        with open(os.path.join(self.state, "status-2.json")) as f:
            return json.load(f)

    def take(self, run_id=None):
        """The `take` station of a run's walk."""
        return {act["id"]: act for act in self.record2(run_id)["walk"]}["take"]

    def taken(self, name):
        return self.git("--git-dir", self.mirror(name), "for-each-ref",
                        "--format=%(refname) %(objectname)", "refs/taken/").splitlines()

    def builds_since(self, mark):
        """The systems built since a count of the stand-in's calls: (box, commit) each."""
        return [(call[2].split("#", 1)[1].split(".")[1], call[2].split("rev=")[1].split("#")[0])
                for call in self.calls_of()[mark:] if call[:2] == ["nix", "build"]]

    def entry(self):
        with open(os.path.join(self.state, "feed.json")) as f:
            return json.load(f)


class Suite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="press-stage-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.rig = Rig(self.tmp)

    def not_taken(self, p, *words):
        """A run that ended by itself with the update not taken: clean, and by name."""
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record2()
        self.assertEqual((rec["outcome"], rec["taken"]), ("not staged", False))
        for word in words:
            self.assertIn(word, " | ".join(rec["why"]))
        self.assertEqual(self.rig.take()["st"], "bad")
        return rec

    # -- main stands where the update was prepared ----------------------------------------

    def test_a_main_that_stands_is_part_1s_own_commit_and_its_own_systems(self):
        rig = self.rig
        was = rig.prepared()
        mark = len(rig.calls_of())
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual(rec["schema"], "press-stage/v1")
        # The station made what the next one takes, and the run stops there: never `staged`.
        self.assertEqual((rec["outcome"], rec["taken"], rec["why"]), ("not staged", True, [STOPS_HERE]))
        self.assertEqual(rec["update"], {"run": was["id"], "asked": "newest", "prepared": was["ended"],
                                         "moves": 2, "held": 0})
        self.assertEqual(rec["build_lock"], {"waited_s": 0, "held_by": None, "had": True})
        for name in ("one", "two"):
            repo = rec["repos"][name]
            self.assertEqual((repo["read"], repo["base"], repo["moved"]), ("ok", rig.tips[name], False))
            self.assertEqual(repo["prepared"], {"base": was["repos"][name]["base"],
                                                "commit": was["repos"][name]["commit"]})
            # Part 1's own commit, hash for hash — kept by a ref of this run's own.
            self.assertEqual((repo["again"], repo["commit"], repo["again_reason"], repo["clash"]),
                             ("own", was["repos"][name]["commit"], None, None))
            self.assertEqual(repo["changed"], was["repos"][name]["changed"])
            self.assertEqual(rig.taken(name), ["refs/taken/%s %s" % (rec["id"], repo["commit"])])
        self.assertEqual(rec["repos"]["one"]["changed"], ["flake.lock", "pins/sidecar.nix"])
        run_dir = os.path.join(rig.state, "runs-2", rec["id"])
        for box in ("a", "b", "c"):
            entry = rec["boxes"][box]
            # The same commit gives the same system: the one part 1 built.
            self.assertEqual((entry["state"], entry["same"], entry["reason"]), ("built", True, None))
            self.assertEqual(entry["system"], was["boxes"][box]["system"])
            self.assertEqual(entry["prepared_system"], was["boxes"][box]["system"])
            self.assertEqual(os.path.realpath(os.path.join(run_dir, "systems", box)), entry["system"])
            self.assertTrue(os.path.getsize(os.path.join(run_dir, entry["log"])) > 0)
        # Every box is built once more, at exactly the commit that was taken, in the roster's
        # order — and nothing is decided again: no tip is asked, no lock written, no pin walked.
        self.assertEqual(rig.builds_since(mark),
                         [("a", rec["repos"]["one"]["commit"]), ("b", rec["repos"]["one"]["commit"]),
                          ("c", rec["repos"]["two"]["commit"])])
        self.assertEqual([call[:2] for call in rig.calls_of()[mark:]], [["nix", "build"]] * 3)
        for call in rig.calls_of()[mark:]:
            self.assertIn("--no-update-lock-file", call)
        # The walk: `take` is done and says what it did; the stations that are not built wait.
        self.assertEqual([(act["id"], act["st"]) for act in rec["walk"]],
                         [("take", "done"), ("gates", "wait"), ("merge", "wait"),
                          ("stage-a", "wait"), ("stage-b", "wait"), ("stage-c", "wait")])
        take = rig.take()
        self.assertEqual((take["k"], take["n"], take["did"]),
                         (3, 3, "3 built"))
        self.assertNotIn("doing", take)
        # The run's sentence: which update and, at its end, how it ended.
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — taken: every main stood "
                                        "where it was prepared" % was["id"])
        self.assertIn("run %s: started — taking the update of run %s: 2 moves, prepared at %s, kept in"
                      % (rec["id"], was["id"], was["ended"]), p.stdout)
        self.assertIn("run %s: not staged, the update taken" % rec["id"], p.stdout)
        self.assertIn("[press-stage] one: part 1's own commit", p.stdout)
        self.assertNotIn("[press-prepare]", p.stdout)
        # Part 2's status, in part 1's shape, with the update the run carries and its walk.
        status = rig.status2()
        this = {"id": rec["id"], "started": rec["started"], "ended": rec["ended"],
                "outcome": "not staged", "why": [STOPS_HERE],
                "update": {"prepared": was["ended"], "staged": None, "live": None}}
        self.assertEqual((status["schema"], status["newest"], status["finished"]),
                         ("press-status/v1", this, this))
        self.assertEqual((status["staged"], status["prepared"], status["process"]), (None, None, None))
        self.assertEqual(status["walk"], {"run": rec["id"], "point": "take", "acts": rec["walk"],
                                          "detail": rec["detail"]})
        # The entry on the hub's feed: this run, as one that did not make its part's product;
        # part 1 would start again, and the menu is still told that part 2 is not built.
        entry = rig.entry()
        self.assertEqual((entry["run"]["part"], entry["run"]["id"], entry["run"]["outcome"],
                          entry["run"]["ok"]), (2, rec["id"], "not staged", False))
        self.assertEqual(entry["run"]["update"], this["update"])
        self.assertEqual((entry["run"]["point"], entry["run"]["detail"]), ("take", rec["detail"]))
        self.assertEqual([(part["live"], part["why"]) for part in entry["parts"][:2]],
                         [(True, None), (False, "not built yet")])
        self.assertEqual(entry["parts"][1]["last"], {"at": rec["ended"], "outcome": "not staged"})
        self.assertEqual((entry["stands"]["prepared"]["run"], entry["stands"]["main"], entry["unread"]),
                         (was["id"], "open", None))
        # Part 1's own runs and its status are as they were: neither program lists the other's.
        self.assertEqual(rig.runs(), [was["id"]])
        self.assertEqual(rig.status()["prepared"]["id"], was["id"])
        self.assertEqual([e for e in os.listdir(rig.state) if e.endswith(".tmp")], [])

    def test_an_update_that_is_named_is_the_one_that_is_taken(self):
        rig = self.rig
        older = rig.prepared(moving=False)
        time.sleep(1.1)  # a run is named by its second
        newer = rig.prepared()
        p = rig.stage(older["id"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["update"]["run"], rec["update"]["asked"], rec["update"]["moves"]),
                         (older["id"], older["id"], 0))
        self.assertEqual(rec["repos"]["one"]["commit"], older["repos"]["one"]["commit"])
        self.assertNotEqual(rec["repos"]["one"]["commit"], newer["repos"]["one"]["commit"])
        self.assertEqual(rec["taken"], True)
        self.assertTrue(rec["detail"].startswith("the update of run %s: 0 moves — taken" % older["id"]))

    # -- main has moved --------------------------------------------------------------------

    def landings(self):
        """Landings that leave what the update moves alone: a file of their own, another
        line of the file the pin is in, and another input of the lock."""
        rig = self.rig
        rig.land("one", {"docs/notes.md": "a note\n"}, "docs: a note")
        rig.land("one", {"pins/sidecar.nix": pin_file(L2="# line 2, changed by a landing"),
                         "flake.lock": lock_text(**{"estate-lib": part1.NEW_ESTATE_LIB})},
                 "a landing beside the update")
        return rig.tips["one"]

    def test_a_main_that_moved_takes_the_same_moves_on_its_new_tip(self):
        rig = self.rig
        was = rig.prepared()
        tip = self.landings()
        mark = len(rig.calls_of())
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["taken"], rec["why"]), ("not staged", True, [STOPS_HERE]))
        one, two = rec["repos"]["one"], rec["repos"]["two"]
        self.assertEqual((one["base"], one["moved"], one["again"]), (tip, True, "made"))
        self.assertEqual((two["moved"], two["again"], two["commit"]),
                         (False, "own", was["repos"]["two"]["commit"]))
        commit, before = one["commit"], was["repos"]["one"]["commit"]
        self.assertNotEqual(commit, before)
        # A commit of its own on today's tip: part 1's message byte for byte, the roster's
        # committer, and the date of the tip it sits on.
        self.assertEqual(rig.in_mirror("one", "rev-parse", commit + "^"), tip)
        self.assertEqual(rig.in_mirror("one", "cat-file", "commit", commit).split("\n\n", 1)[1],
                         rig.in_mirror("one", "cat-file", "commit", before).split("\n\n", 1)[1])
        self.assertIn(MARKER, rig.in_mirror("one", "log", "-1", "--format=%B", commit).splitlines())
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%an <%ae> %cn <%ce>", commit),
                         "the press <press@example.org> the press <press@example.org>")
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%at %ct", commit),
                         " ".join([rig.in_mirror("one", "log", "-1", "--format=%ct", tip)] * 2))
        # It changes the files the prepared commit changed, and what the landings did stands:
        # their file, their line beside the pin's, their input beside the update's.
        self.assertEqual(one["changed"], ["flake.lock", "pins/sidecar.nix"])
        self.assertEqual(rig.changed_by("one", commit), ["flake.lock", "pins/sidecar.nix"])
        self.assertEqual(rig.in_mirror("one", "show", commit + ":pins/sidecar.nix") + "\n",
                         pin_file("0.83.0", L2="# line 2, changed by a landing"))
        self.assertEqual(rig.in_mirror("one", "show", commit + ":docs/notes.md"), "a note")
        lock = rig.lock_at("one", commit)
        self.assertEqual((lock["nixpkgs"], lock["estate-lib"]), (NEW_NIXPKGS, part1.NEW_ESTATE_LIB))
        self.assertEqual(rig.taken("one"), ["refs/taken/%s %s" % (rec["id"], commit)])
        # The boxes of the repo that moved are built from the commit made again and are
        # other systems; the box of the repo that stood is part 1's.
        self.assertEqual(rig.builds_since(mark), [("a", commit), ("b", commit),
                                                 ("c", two["commit"])])
        for box in ("a", "b"):
            self.assertEqual((rec["boxes"][box]["state"], rec["boxes"][box]["same"]), ("built", False))
            self.assertNotEqual(rec["boxes"][box]["system"], was["boxes"][box]["system"])
        self.assertEqual((rec["boxes"]["c"]["state"], rec["boxes"]["c"]["same"]), ("built", True))
        self.assertEqual(rig.take()["did"], "3 built")
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — taken: made again on "
                                        "today's main in one" % was["id"])
        self.assertIn("one: the same moves on today's main — its commit is %s" % commit[:12], p.stdout)
        # Nothing was decided again, and nothing reached the repos' homes.
        self.assertEqual([call[:2] for call in rig.calls_of()[mark:]], [["nix", "build"]] * 3)
        self.assertEqual(rig.git("rev-parse", "HEAD", cwd=rig.url("one")), tip)
        self.assertEqual(rig.git("for-each-ref", "--format=%(refname)", cwd=rig.url("one")),
                         "refs/heads/main")
        # The same update on the same main is the same commit, whoever makes it and whenever.
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record2()["repos"]["one"]["commit"], commit)
        self.assertEqual(len(rig.runs2()), 2)

    def test_an_update_that_moves_nothing_is_an_empty_commit_on_todays_tip(self):
        rig = self.rig
        was = rig.prepared(moving=False)
        self.assertEqual(was["repos"]["one"]["changed"], [])
        tip = rig.land("one", {"docs/notes.md": "a note\n"})
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        one = rig.record2()["repos"]["one"]
        self.assertEqual((one["again"], one["changed"]), ("made", []))
        self.assertEqual(rig.in_mirror("one", "rev-parse", one["commit"] + "^{tree}"),
                         rig.in_mirror("one", "rev-parse", tip + "^{tree}"))
        self.assertEqual(rig.in_mirror("one", "log", "-1", "--format=%B", one["commit"]),
                         "press: nothing moved in this repo\n\n" + MARKER)
        self.assertEqual(rig.record2()["taken"], True)

    # -- a landing changed what the update moves --------------------------------------------

    def test_a_landing_that_changed_the_very_lines_is_a_clash_and_the_file_is_named(self):
        rig = self.rig
        rig.prepared()
        rig.land("one", {"pins/sidecar.nix": pin_file("0.82.9")}, "the pin, by hand")
        rig.land("two", {"flake.lock": lock_text(nixpkgs="d" * 40)}, "nixpkgs, by hand")
        mark = len(rig.calls_of())
        p = rig.stage()
        rec = self.not_taken(p, "one: a landing changed the lines the update moves in pins/sidecar.nix",
                             "two: a landing changed the lines the update moves in flake.lock",
                             "this prepared update is refused, and a new one has to be prepared")
        # Every clash is named before anything is built, and nothing is built from a part.
        for name, files in (("one", ["pins/sidecar.nix"]), ("two", ["flake.lock"])):
            repo = rec["repos"][name]
            self.assertEqual((repo["again"], repo["clash"], repo["commit"]), ("clash", files, None))
            self.assertEqual(rig.taken(name), [])
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual([entry["state"] for entry in rec["boxes"].values()], ["pending"] * 3)
        self.assertEqual(rig.take()["failed"], "a clash in one, two")
        # The wall says the run's sentence in place of its reasons: they are in it.
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — not taken: %s"
                         % (rec["update"]["run"], " · ".join(rec["why"])))
        self.assertIn("one: a landing changed the lines the update moves in pins/sidecar.nix",
                      rig.entry()["run"]["detail"])
        self.assertIn("one: refused — a landing changed the lines the update moves in "
                      "pins/sidecar.nix", p.stdout)
        entry = rig.entry()
        self.assertEqual((entry["run"]["ok"], entry["run"]["point"]), (False, "take"))
        self.assertEqual(entry["parts"][0]["live"], True)

    def test_a_landing_that_made_one_of_the_updates_changes_itself_is_a_clash_too(self):
        # git merges two sides that made the same change without a word. The update would
        # then no longer move what its record says it moves: held to the lines, and refused.
        rig = self.rig
        rig.prepared()
        rig.land("one", {"pins/sidecar.nix": pin_file("0.83.0")}, "the pin, by hand, to the same")
        mark = len(rig.calls_of())
        rec = self.not_taken(rig.stage(), "one: on today's main the update would no longer change "
                                          "what it changed when it was prepared, in pins/sidecar.nix: "
                                          "a landing made part of the same change",
                             "this prepared update is refused")
        self.assertEqual((rec["repos"]["one"]["again"], rec["repos"]["one"]["clash"]),
                         ("clash", ["pins/sidecar.nix"]))
        self.assertEqual(rec["repos"]["two"]["again"], "own")
        self.assertEqual(rig.calls_of()[mark:], [])

    def test_a_landing_that_changed_the_file_beside_the_updates_lines_is_held_to_the_lines(self):
        # The line right under the pin's: git may still put the two changes together, and then
        # what the update changes on today's main is read line by line, not taken on trust.
        rig = self.rig
        rig.prepared()
        rig.land("one", {"pins/sidecar.nix": pin_file(**{"L%d" % (PIN_AT + 3): "# three lines below"})})
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["taken"], rec["repos"]["one"]["again"]), (True, "made"))
        self.assertEqual(rig.in_mirror("one", "show", rec["repos"]["one"]["commit"] + ":pins/sidecar.nix")
                         + "\n", pin_file("0.83.0", **{"L%d" % (PIN_AT + 3): "# three lines below"}))

    def test_a_landing_that_moved_the_updates_lines_down_the_file_is_no_clash(self):
        # Two lines more at the head of the pin's file: the pin now stands two lines lower,
        # and the update still takes away and adds the very same lines.
        rig = self.rig
        rig.prepared()
        rig.land("one", {"pins/sidecar.nix": "# a new head\n# of two lines\n" + pin_file()})
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record2()
        self.assertEqual((rec["taken"], rec["repos"]["one"]["again"], rec["repos"]["one"]["clash"]),
                         (True, "made", None))
        self.assertEqual(rig.in_mirror("one", "show", rec["repos"]["one"]["commit"] + ":pins/sidecar.nix")
                         + "\n", "# a new head\n# of two lines\n" + pin_file("0.83.0"))

    def test_the_moves_are_held_file_by_file_and_line_by_line(self):
        # stage.py's own question, asked directly: is what a merge made the update's change?
        rig = self.rig
        was = rig.prepared()
        stage = load_stage()
        mirror = rig.mirror("one")
        base, commit = was["repos"]["one"]["base"], was["repos"]["one"]["commit"]
        names = stage.changed(mirror, base, commit)
        self.assertEqual(names, ["flake.lock", "pins/sidecar.nix"])
        self.assertEqual(stage.not_the_same(mirror, base, commit, base, commit, names), [])
        # A clash always says where: git's files, or that git named none.
        self.assertIn("in pins/sidecar.nix", stage.Clash(["pins/sidecar.nix"]).why)
        self.assertTrue(stage.Clash([]).why.endswith("in a file git did not name"))
        # A file no landing touched must simply be the prepared commit's: a tree on the very
        # main the update was prepared on, in which the pin stands at another value.
        rig.git("clone", "--quiet", rig.url("one"), os.path.join(self.tmp, "stand"))
        with open(os.path.join(self.tmp, "stand", "pins/sidecar.nix"), "w") as f:
            f.write(pin_file("0.84.0"))
        with open(os.path.join(self.tmp, "stand", "flake.lock"), "w") as f:
            f.write(rig.in_mirror("one", "show", commit + ":flake.lock") + "\n")
        rig.git("commit", "--quiet", "-am", "a tree", cwd=os.path.join(self.tmp, "stand"))
        stood = rig.git("rev-parse", "HEAD", cwd=os.path.join(self.tmp, "stand"))
        rig.in_mirror("one", "fetch", "--quiet", os.path.join(self.tmp, "stand"), stood)
        self.assertEqual(stage.not_the_same(mirror, base, commit, base, stood, names),
                         ["pins/sidecar.nix"])
        tip = self.landings()
        rig.in_mirror("one", "fetch", "--quiet", rig.url("one"), "+refs/heads/main:refs/heads/main")

        def tree_with(files):
            """A tree on today's tip in which these files hold this text."""
            work = os.path.join(self.tmp, "tree-work")
            shutil.rmtree(work, ignore_errors=True)
            rig.git("clone", "--quiet", rig.url("one"), work)
            for path, text in files.items():
                with open(os.path.join(work, path), "w") as f:
                    f.write(text)
            rig.git("add", "-A", cwd=work)
            rig.git("commit", "--quiet", "--allow-empty", "-m", "a tree", cwd=work)
            made = rig.git("rev-parse", "HEAD", cwd=work)
            rig.in_mirror("one", "fetch", "--quiet", work, made)
            return made

        moved_lock = rig.in_mirror("one", "show", commit + ":flake.lock") + "\n"
        landed_lock = json.loads(rig.in_mirror("one", "show", tip + ":flake.lock"))
        landed_lock["nodes"]["nixpkgs"] = json.loads(moved_lock)["nodes"]["nixpkgs"]
        good_lock = json.dumps(landed_lock, indent=2, sort_keys=True) + "\n"
        good_pin = pin_file("0.83.0", L2="# line 2, changed by a landing")
        good = tree_with({"flake.lock": good_lock, "pins/sidecar.nix": good_pin})
        self.assertEqual(stage.not_the_same(mirror, base, commit, tip, good, names), [])
        stage.lock_holds(mirror, base, commit, tip, good)
        # The pin moved to another value; the pin's file left as the landing had it; one more
        # line changed in it; a file the update never touched.
        for label, files, differ in (
                ("another value", {"pins/sidecar.nix": pin_file("0.84.0", L2="# line 2, changed by a landing")},
                 ["pins/sidecar.nix"]),
                ("a file left out", {"pins/sidecar.nix": pin_file(L2="# line 2, changed by a landing")},
                 ["pins/sidecar.nix"]),
                ("a line more", {"pins/sidecar.nix": pin_file("0.83.0", L2="# line 2, changed by a landing",
                                                                 L15="# and one more")},
                 ["pins/sidecar.nix"]),
                ("a file more", {"pins/sidecar.nix": good_pin, "docs/notes.md": "another note\n"},
                 ["docs/notes.md"])):
            with self.subTest(label):
                tree = tree_with(dict({"flake.lock": good_lock}, **files))
                self.assertEqual(stage.not_the_same(mirror, base, commit, tip, tree, names), differ)
        # The lock, read back by what it means: an input the update moves that stands
        # elsewhere, and one it does not move that no longer stands where today's main has it.
        for label, change, word in (
                ("the moved input elsewhere", {"nixpkgs": "e" * 40},
                 "holds nixpkgs at eeeeeeeeeeee, where the update moves it to %s" % NEW_NIXPKGS[:12]),
                ("the moved input not moved", {"nixpkgs": OLD_NIXPKGS},
                 "holds nixpkgs at %s, where the update moves it to" % OLD_NIXPKGS[:12]),
                ("another input moved", {"estate-lib": "f" * 40},
                 "holds estate-lib at ffffffffffff, where today's main has it at %s"
                 % part1.NEW_ESTATE_LIB[:12])):
            with self.subTest(label):
                lock = json.loads(good_lock)
                for name, rev in change.items():
                    lock["nodes"][name]["locked"]["rev"] = rev
                tree = tree_with({"flake.lock": json.dumps(lock, indent=2, sort_keys=True) + "\n",
                                  "pins/sidecar.nix": good_pin})
                with self.assertRaises(stage.Unmade) as caught:
                    stage.lock_holds(mirror, base, commit, tip, tree)
                self.assertIn(word, str(caught.exception))
        # A revision that is the update's, with a content hash that is not: Nix would take it
        # for as long as its store holds that content, so the read-back holds the whole entry.
        lock = json.loads(good_lock)
        lock["nodes"]["nixpkgs"]["locked"]["narHash"] = "sha256-" + "A" * 43 + "="
        tree = tree_with({"flake.lock": json.dumps(lock, indent=2, sort_keys=True) + "\n",
                          "pins/sidecar.nix": good_pin})
        with self.assertRaises(stage.Unmade) as caught:
            stage.lock_holds(mirror, base, commit, tip, tree)
        self.assertIn("holds nixpkgs at %s with another content hash, where the update moves it to %s"
                      % (NEW_NIXPKGS[:12], NEW_NIXPKGS[:12]), str(caught.exception))
        tree = tree_with({"flake.lock": "{ no lock", "pins/sidecar.nix": good_pin})
        with self.assertRaises(stage.Unmade) as caught:
            stage.lock_holds(mirror, base, commit, tip, tree)
        self.assertIn("a lock could not be read back", str(caught.exception))
        # A commit that is made again is read back so, each time: the read-back's word ends it.
        asked = []

        def no(*args):
            asked.append(args)
            raise stage.Unmade("the lock made again holds nothing it should")
        real, stage.lock_holds = stage.lock_holds, no
        try:
            with self.assertRaises(stage.Unmade):
                stage.take_commit(mirror, base, commit, tip, rig.default())
        finally:
            stage.lock_holds = real
        self.assertEqual([args[:4] for args in asked], [(mirror, base, commit, tip)])
        self.assertEqual(rig.in_mirror("one", "rev-parse", asked[0][4] + "^"), tip)
        made, own, files = stage.take_commit(mirror, base, commit, tip, rig.default())
        self.assertEqual((made, own, files), (asked[0][4], False, names))

    def test_a_change_that_is_not_one_of_lines_is_never_taken_for_the_same(self):
        # A file git reads as binary, which a landing touched too: its change cannot be held
        # line by line, so it is not believed to be the update's.
        rig = self.rig
        stage = load_stage()
        work = rig.url("one")

        def commit(files, text, mode=None):
            for path, body in files.items():
                with open(os.path.join(work, path), "wb") as f:
                    f.write(body)
                if mode:
                    os.chmod(os.path.join(work, path), mode)
            rig.git("add", "-A", cwd=work)
            rig.git("commit", "--quiet", "--allow-empty", "-m", text, cwd=work)
            return rig.git("rev-parse", "HEAD", cwd=work)

        base = commit({"blob.bin": b"\x00\x01one\x00"}, "a binary file")
        moved = commit({"blob.bin": b"\x00\x01two\x00"}, "the update's change")
        rig.git("reset", "--quiet", "--hard", base, cwd=work)
        tip = commit({"blob.bin": b"\x00\x01one\x00"}, "a landing: its mode", mode=0o755)
        tree = commit({"blob.bin": b"\x00\x01two\x00"}, "what a merge would make")
        mirror = os.path.join(self.tmp, "bare.git")
        rig.git("clone", "--quiet", "--bare", work, mirror)
        rig.git("--git-dir", mirror, "fetch", "--quiet", work, moved)
        self.assertEqual(stage.lines_changed(mirror, base, moved, "blob.bin"), None)
        self.assertEqual(stage.not_the_same(mirror, base, moved, tip, tree, ["blob.bin"]), ["blob.bin"])
        # The same file with no landing on it is simply the prepared commit's: the same.
        self.assertEqual(stage.not_the_same(mirror, base, moved, base, moved, ["blob.bin"]), [])
        # A question git could not answer is never an answer.
        with self.assertRaises(stage.Unmade) as caught:
            stage.changed(mirror, base, "0" * 39 + "1")
        self.assertIn("git diff-tree", str(caught.exception))

    # -- a commit that cannot be taken -------------------------------------------------------

    def doctored(self, was, **change):
        """Part 1's record of a run, with one repo's entry changed."""
        path = os.path.join(self.rig.state, "runs", was["id"], "record.json")
        rec = json.loads(json.dumps(was))
        rec["repos"]["one"].update(change)
        with open(path, "w") as f:
            json.dump(rec, f)

    def test_a_main_whose_history_was_rewritten_is_refused_by_name(self):
        rig = self.rig
        was = rig.prepared()
        work = rig.url("one")
        rig.git("commit", "--quiet", "--amend", "-m", "the same files, another commit", cwd=work)
        rig.tips["one"] = rig.git("rev-parse", "HEAD", cwd=work)
        mark = len(rig.calls_of())
        rec = self.not_taken(rig.stage(), "one: the update could not be put onto today's main",
                             "no longer holds the commit the update was prepared on (%s)"
                             % was["repos"]["one"]["base"][:12])
        self.assertEqual(rec["repos"]["one"]["again"], "unmade")
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual(rig.take()["failed"], "not made again: one")

    def test_a_commit_without_the_stage_marker_is_never_taken(self):
        # The line that makes a box stage a landing and not switch to it: a commit without it
        # would go live on every box at the merge. Held where every run passes, whether main
        # moved or not.
        rig = self.rig
        rig.prepared()
        roster = rig.roster(marker="Another-Marker: stage-only")
        rig.land("two", {"docs/notes.md": "a note\n"})
        mark = len(rig.calls_of())
        rec = self.not_taken(rig.stage(roster=roster), "does not carry the stage marker, "
                                                       "`Another-Marker: stage-only`")
        self.assertEqual([rec["repos"][name]["again"] for name in ("one", "two")], ["unmade"] * 2)
        self.assertEqual(rig.calls_of()[mark:], [])

    def test_a_commit_the_copy_does_not_hold_or_that_sits_elsewhere_is_said_by_name(self):
        rig = self.rig
        was = rig.prepared()
        self.doctored(was, commit="1" * 40)
        self.not_taken(rig.stage(), "msa2's copy of the repo does not hold the commit the update "
                                    "names (111111111111)")
        # Another commit of the same repo than the one the prepared commit sits on.
        self.doctored(was, base=rig.in_mirror("one", "rev-parse", was["repos"]["one"]["base"] + "^"))
        time.sleep(1.1)
        self.not_taken(rig.stage(), "does not sit on the main its record names")

    def test_a_repo_that_cannot_be_read_leaves_the_update_not_taken_and_nothing_built(self):
        rig = self.rig
        rig.prepared()
        repos = rig.default()["repos"]
        repos["two"]["url"] = os.path.join(self.tmp, "remotes", "nowhere")
        mark = len(rig.calls_of())
        p = rig.stage(roster=rig.roster(repos=repos))
        rec = self.not_taken(p, "two: unread — the fetch of main failed")
        self.assertEqual((rec["repos"]["one"]["read"], rec["repos"]["two"]["read"]), ("ok", "unread"))
        # An update is taken whole or not at all: the repo that was read gets no commit either.
        self.assertEqual(rec["repos"]["one"]["again"], "pending")
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual(rig.take()["failed"], "1 of 2 repos unread: two")
        self.assertIn("[press-stage] two: fetch failed", p.stdout)

    # -- the builds --------------------------------------------------------------------------

    def test_a_box_that_will_not_build_is_named_and_the_others_are_built(self):
        rig = self.rig
        rig.prepared()
        rig.plan(fail=["b"])
        p = rig.stage()
        rec = self.not_taken(p, "b: will not build — error: Cannot build")
        self.assertEqual([rec["boxes"][box]["state"] for box in ("a", "b", "c")],
                         ["built", "failed", "built"])
        take = rig.take()
        self.assertEqual((take["k"], take["n"], take["failed"]), (2, 3, "1 of 3 will not build: b"))
        self.assertIn("run %s: not staged, the update not taken" % rec["id"], p.stdout)

    def test_part_1s_own_commit_that_builds_another_system_is_a_fault_by_name(self):
        rig = self.rig
        was = rig.prepared()
        rig.plan(drift={"a": "something the commit does not hold"})
        rec = self.not_taken(rig.stage(), "a: part 1's own commit built another system here than "
                                          "run %s recorded" % was["id"])
        a = rec["boxes"]["a"]
        self.assertEqual((a["state"], a["same"], a["prepared_system"]),
                         ("failed", False, was["boxes"]["a"]["system"]))
        self.assertNotEqual(a["system"], a["prepared_system"])
        self.assertIn(a["system"], a["reason"])
        self.assertEqual([rec["boxes"][box]["state"] for box in ("b", "c")], ["built", "built"])

    # -- a start that is refused -------------------------------------------------------------

    def refused(self, p, word):
        """A refusal: clean, in the part's own words, and no run was started."""
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[press-stage] refused: ", p.stdout)
        self.assertIn(word, p.stdout)
        self.assertIn("this start did nothing", p.stdout)
        self.assertEqual(self.rig.runs2(), [])
        self.assertFalse(os.path.exists(os.path.join(self.rig.state, "status-2.json")))

    def stand(self, **stands):
        with open(os.path.join(self.rig.state, "stands.json"), "w") as f:
            json.dump(dict(stands, schema="press-stands/v1"), f)

    def test_a_start_is_refused_by_the_parts_own_check_and_writes_nothing(self):
        rig = self.rig
        os.makedirs(rig.state)
        self.refused(rig.stage(), "the press's status was not read")
        was = rig.prepared()
        feed_before = rig.entry()
        mark = len(rig.calls_of())
        self.refused(rig.stage("newst"), "'newst' names no update")
        self.refused(rig.stage("20200101T000000Z"), "run 20200101T000000Z is not kept on msa2")
        self.stand(hold={"box": "kopia", "why": "kopia fell back"})
        self.refused(rig.stage(), "the press is held at kopia — kopia fell back")
        self.stand(staged={"run": was["id"], "at": "2026-11-17T19:00:00Z"}, main="closed")
        self.refused(rig.stage(), "an update is staged already (run %s)" % was["id"])
        self.stand(main="closed")
        self.refused(rig.stage(), "main is closed by the press and no update is staged")
        os.remove(os.path.join(rig.state, "stands.json"))
        # None of them read a repo or built anything.
        self.assertEqual(rig.calls_of()[mark:], [])
        # A run that did not end prepared is no update, by its name.
        rig.plan(fail=["a"])
        time.sleep(1.1)
        rig.start()
        failed = rig.record()
        self.assertEqual(failed["outcome"], "not prepared")
        mark = len(rig.calls_of())
        self.refused(rig.stage(failed["id"]), "run %s is no prepared update: its record says "
                                              "not prepared" % failed["id"])
        # An update prepared for other boxes than the press has today.
        boxes = rig.default()["boxes"][:2]
        self.refused(rig.stage(roster=rig.roster(boxes=boxes)),
                     "run %s prepared its update for other repos or boxes than the press has "
                     "today — then the boxes a, b, c, in the repos one, two; today the boxes a, b, "
                     "in the repos one, two — a new update has to be prepared" % was["id"])
        # Nor did these — and the wall's picture is part 1's last word, as it was.
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual((rig.entry()["run"]["part"], rig.entry()["run"]["id"]), (1, failed["id"]))
        self.assertEqual(feed_before["run"]["id"], was["id"])

    def test_a_start_while_a_part_is_running_is_told_which_and_does_nothing(self):
        rig = self.rig
        rig.prepared()
        fd = os.open(os.path.join(rig.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.ftruncate(fd, 0)
        os.pwrite(fd, b"run 20261117T064500Z, pid 4242\n", 0)
        self.refused(rig.stage(), "part 1 is running (run 20261117T064500Z, pid 4242)")
        os.ftruncate(fd, 0)
        os.pwrite(fd, b"part 2, run 20261117T193100Z, pid 4243\n", 0)
        self.refused(rig.stage(), "part 2 is running (part 2, run 20261117T193100Z, pid 4243)")

    def test_what_it_does_not_understand_is_refused_before_anything_is_touched(self):
        rig = self.rig
        for args in ([], ["--roster", rig.roster()], ["--update", "newest", "--roster", rig.roster()],
                     ["--roster", rig.roster(), "--update", "newest", "--more"],
                     ["--roster", os.path.join(self.tmp, "no-roster.json"), "--update", "newest"],
                     ["--roster", rig.roster(keep_days=None), "--update", "newest"]):
            with self.subTest(args=args[:1] + args[2:3]):
                p = rig.stage(args=args)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("[press-stage] refused: ", p.stderr)
                self.assertIn("usage: press-stage --roster FILE --update RUN|newest", p.stderr)
        self.assertFalse(os.path.exists(rig.state))

    # -- one part at a time, and one build -----------------------------------------------------

    def test_while_it_runs_part_1_is_told_part_2_is_running_and_the_wall_where_it_stands(self):
        rig = self.rig
        was = rig.prepared()
        rig.plan(sleep={"b": 60})
        proc = rig.spawn_stage()
        rig.wait_for(lambda: rig.record2()["boxes"]["b"]["state"] == "building")
        rec = rig.record2()
        # The press's one lock and msa2's build lock both say who holds them.
        with open(os.path.join(rig.state, "lock")) as f:
            self.assertEqual(f.read(), "part 2, run %s, pid %d\n" % (rec["id"], proc.pid))
        with open(rig.build_lock) as f:
            self.assertEqual(f.read(), "the press's part 2, run %s, pid %d\n" % (rec["id"], proc.pid))
        self.assertEqual(feed.ask(rig.state), 2)
        # A start of part 1 — its timer's, a hand's — and a second start of part 2.
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[press-prepare] refused: part 2 is running (part 2, run %s, pid %d)"
                      % (rec["id"], proc.pid), p.stdout)
        self.assertEqual(rig.runs(), [was["id"]])
        p = rig.stage()
        self.assertIn("refused: part 2 is running", p.stdout)
        self.assertEqual(len(rig.runs2()), 1)
        # The wall: part 2 in flight at `take`, one box built of three, and which update.
        take = rig.take()
        self.assertEqual((take["st"], take["k"], take["n"], take["doing"]), ("on", 1, 3, "building b"))
        status = rig.status2()
        self.assertEqual((status["newest"]["outcome"], status["finished"], status["process"]["pid"]),
                         ("running", None, proc.pid))
        entry = rig.entry()
        self.assertEqual((entry["run"]["part"], entry["run"]["outcome"], entry["run"]["ok"],
                          entry["run"]["point"]), (2, "running", None, "take"))
        self.assertEqual(entry["run"]["detail"], "the update of run %s: 2 moves" % was["id"])
        self.assertEqual((entry["parts"][0]["live"], entry["parts"][0]["why"]),
                         (False, "part 2 is running"))
        # A stop: nix is ended with it, the record says so, and part 1 would start again.
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1, out)
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["why"], rec["taken"]),
                         ("stopped", ["stopped by SIGTERM"], None))
        self.assertEqual((rig.take()["st"], rig.take()["failed"]), ("bad", "stopped"))
        entry = rig.entry()
        self.assertEqual((entry["run"]["outcome"], entry["run"]["ok"], entry["parts"][0]["live"]),
                         ("stopped", False, True))
        self.assertEqual(entry["run"]["detail"], "the update of run %s: 2 moves — stopped by SIGTERM"
                         % was["id"])
        self.assertEqual(feed.ask(rig.state), False)

    def test_what_the_program_has_no_name_for_ends_the_run_crashed_and_fails_the_unit(self):
        rig = self.rig
        was = rig.prepared()
        stage = load_stage()

        def boom(*_args):
            raise RuntimeError("a thing nobody named")
        stage.take = boom
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(io.StringIO()):
                code = stage.main(["--roster", rig.roster(), "--update", "newest"])
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(code, 1, said.getvalue())
        rec = rig.record2()
        self.assertEqual((rec["outcome"], rec["why"], rec["taken"]),
                         ("crashed", ["RuntimeError: a thing nobody named"], None))
        self.assertEqual(rec["detail"], "the update of run %s: 2 moves — crashed: RuntimeError: a "
                                        "thing nobody named" % was["id"])
        self.assertIsNotNone(rec["ended"])
        # The status and the entry are told the ending, and part 1 would start again.
        self.assertEqual(rig.status2()["newest"]["outcome"], "crashed")
        entry = rig.entry()
        self.assertEqual((entry["run"]["part"], entry["run"]["outcome"], entry["run"]["ok"],
                          entry["parts"][0]["live"]), (2, "crashed", False, True))

    def test_a_status_that_cannot_be_written_at_a_station_is_said_once_and_the_run_goes_on(self):
        rig = self.rig
        rig.prepared()
        stage = load_stage()
        real, calls = stage.write_status, []

        def at_stations_only(state, process=None):
            calls.append(process)
            # The start's write is the first, and the end's has no process: both go through.
            if process is not None and len(calls) > 1:
                raise OSError(28, "No space left on device")
            return real(state, process)
        stage.write_status = at_stations_only
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        said = io.StringIO()
        try:
            with contextlib.redirect_stdout(said):
                code = stage.main(["--roster", rig.roster(), "--update", "newest"])
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(code, 0, said.getvalue())
        rec = rig.record2()
        self.assertEqual((rec["taken"], rig.take()["st"]), (True, "done"))
        self.assertGreater(len(calls), 4)
        self.assertEqual(said.getvalue().count("part 2's status was not written at a station"), 1)
        self.assertIn("No space left on device", said.getvalue())
        # The end's write went through, so the status has the whole walk after all.
        self.assertEqual(rig.status2()["walk"]["acts"], rec["walk"])

    def hold_build_lock(self, line="nixcache-build, pid 4711\n"):
        fd = os.open(self.rig.build_lock, os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.ftruncate(fd, 0)      # part 1 held it before, and left its own line
        os.pwrite(fd, line.encode(), 0)
        return fd

    def test_it_waits_for_msa2s_build_lock_at_its_station_and_gives_up_by_name(self):
        rig = self.rig
        rig.prepared()
        fd = self.hold_build_lock()
        proc = rig.spawn_stage()
        rig.wait_for(lambda: rig.take().get("doing") == "waiting for msa2's build lock")
        fcntl.flock(fd, fcntl.LOCK_UN)
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, out)
        rec = rig.record2()
        self.assertEqual((rec["taken"], rec["build_lock"]["had"], rec["build_lock"]["held_by"]),
                         (True, True, "nixcache-build, pid 4711"))
        self.assertIn("msa2's build lock is held by nixcache-build, pid 4711", out)
        # Held past the wait: nothing is read or built, by name.
        fcntl.flock(fd, fcntl.LOCK_EX)
        mark = len(rig.calls_of())
        p = rig.stage(roster=rig.roster(build_wait_s=0))
        rec = self.not_taken(p, "msa2's build lock was not free after 0 s", "nothing was read or built")
        self.assertEqual(rec["build_lock"]["had"], False)
        self.assertEqual([repo["read"] for repo in rec["repos"].values()], ["pending"] * 2)
        self.assertEqual(rig.calls_of()[mark:], [])
        self.assertEqual(rig.take()["failed"], "msa2's build lock was not had")

    # -- what is kept ------------------------------------------------------------------------

    def old_run2(self, days, outcome="not staged"):
        """A run of part 2 as an earlier start left it, `days` ago, with its ref in a mirror."""
        when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        run_id = when.strftime("%Y%m%dT%H%M%SZ")
        run_dir = os.path.join(self.rig.state, "runs-2", run_id)
        os.makedirs(os.path.join(run_dir, "systems"))
        acts = [{"id": "take", "name": "take", "ph": "land", "say": "taking", "st": "done",
                 "since": 1, "took_s": 40 + days}]
        with open(os.path.join(run_dir, "record.json"), "w") as f:
            json.dump({"schema": "press-stage/v1", "id": run_id, "outcome": outcome, "why": [],
                       "walk": acts}, f)
        self.rig.in_mirror("one", "update-ref", "refs/taken/" + run_id, self.rig.tips["one"])
        return run_id

    def test_its_runs_are_kept_as_part_1s_are_and_neither_part_touches_the_others(self):
        rig = self.rig
        was = rig.prepared()
        os.makedirs(os.path.join(rig.state, "runs-2"))
        old, young = self.old_run2(9), self.old_run2(3)
        between = self.old_run2(5)
        # Two that ended with the part's product, which no run of today can: the newest of
        # them stays whatever its age, as part 1's newest prepared run does.
        staged_long_ago, staged = self.old_run2(30, "staged"), self.old_run2(20, "staged")
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        new = rig.record2()["id"]
        self.assertEqual(rig.runs2(), sorted([staged, between, young, new]))
        for gone in (old, staged_long_ago):
            self.assertIn("run %s deleted — older than 7 days" % gone, p.stdout)
        self.assertEqual(sorted(ref.split()[0] for ref in rig.taken("one")),
                         sorted("refs/taken/" + run for run in (staged, between, young, new)))
        self.assertEqual(rig.status2()["staged"]["id"], staged)
        # Part 1's run and its ref are where they were, and a run of part 1 leaves part 2's.
        self.assertEqual((rig.runs(), [ref.split()[0] for ref in rig.refs("one")]),
                         ([was["id"]], ["refs/prepared/" + was["id"]]))
        # A station's usual length is the median of what it took in the kept runs: the five
        # that were there when the run started took 43, 45, 49, 60 and 70 seconds.
        self.assertEqual(rig.take(new)["typical_s"], 49)
        time.sleep(1.1)
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.runs2(), sorted([staged, between, young, new]))
        self.assertEqual(len(rig.taken("one")), 4)
        self.assertEqual(len(rig.runs()), 2)

    def test_a_run_that_ended_without_a_word_is_recorded_as_died_by_the_next_start(self):
        rig = self.rig
        rig.prepared()
        rig.plan(sleep={"a": 60})
        proc = rig.spawn_stage()
        rig.wait_for(lambda: rig.record2()["boxes"]["a"]["state"] == "building")
        dead = rig.record2()["id"]
        proc.kill()
        proc.communicate(timeout=30)
        # Nothing wrote an ending: the status still says running, and the entry is told by
        # the next writer that the run is gone.
        self.assertEqual(rig.status2()["newest"]["outcome"], "running")
        self.assertEqual(feed.compose(rig.state)["run"]["outcome"], "died")
        # (The build it had started outlives it, as on msa2 a killed unit's would not: the
        # stand-in sleeps on and then finds its run's folder gone or swept.)
        rig.plan()
        p = rig.stage()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record2(dead)["outcome"], "died")
        self.assertEqual({act["id"]: act for act in rig.record2(dead)["walk"]}["take"]["failed"],
                         "ended without a word")
        self.assertEqual(rig.record2()["taken"], True)
        self.assertIn("run %s: found still `running` with nothing running — recorded as died" % dead,
                      p.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
