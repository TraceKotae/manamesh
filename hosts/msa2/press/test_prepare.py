#!/usr/bin/env python3
"""The suite of press-prepare (prepare.py, beside this file): every ending the program has,
fired once. It runs where msa2's system is built (hosts/msa2/press.nix), on the unit's own
PATH, so a broken ending fails the gate and the box's converge — never the first run that
meets it. By hand: `python3 hosts/msa2/press/test_prepare.py`, with git on PATH.

Real git over repos made here; `nix` is a stand-in written into a folder ahead of the real
one on PATH. It builds nothing: it records the arguments it was called with, makes the
out-link to a folder that plays the store, and fails, waits or succeeds as the test's plan
says. What no stand-in can show — a token read through the credential helper, a real build's
path — is proven on msa2 and recorded in the folder's README.
"""
import datetime
import fcntl
import importlib.util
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
PREPARE = os.path.join(HERE, "prepare.py")
UTC = datetime.timezone.utc

FAKE_NIX = r'''#!%s
import hashlib, json, os, sys, time
plan = json.load(open(os.environ["FAKE_NIX_PLAN"]))
args = sys.argv[1:]
with open(plan["calls"], "a") as f:
    f.write(json.dumps(args) + "\n")
ref = args[1]
link = args[args.index("--out-link") + 1]
box = ref.split("#", 1)[1].split(".")[1]
rev = ref.split("rev=", 1)[1].split("#", 1)[0]
print("evaluating derivation '%%s'" %% ref, flush=True)
# git's progress as nix passes it through: one line, redrawn with carriage returns.
sys.stderr.write("Receiving objects:   1%% (1/100)\rReceiving objects:  50%% (50/100)\r"
                 "Receiving objects: 100%% (100/100), done.\n")
sys.stderr.flush()
time.sleep(plan.get("sleep", {}).get(box, 0))
if box in plan.get("fail", []):
    # nix 2.34.9's own words for a failed build, as read on 2026-11-14.
    sys.stderr.write(
        "error: Cannot build '/nix/store/aaaa-%%s-units.drv'.\n"
        "       Reason: builder failed with exit code 1.\n"
        "       Output paths:\n         /nix/store/cccc-%%s-units\n"
        "       Last 25 log lines:\n       > boom\n"
        "       For full logs, run:\n         nix log /nix/store/aaaa-%%s-units.drv\n"
        "error: Cannot build '/nix/store/bbbb-nixos-system-%%s.drv'.\n"
        "       Reason: 1 dependency failed.\n"
        %% (box, box, box, box))
    sys.exit(1)
if box in plan.get("no_attr", []):
    sys.stderr.write(
        "error:\n       … while evaluating the flake\n"
        "       error: flake '%%s' does not provide attribute '%%s'\n" %% tuple(ref.split("#", 1)))
    sys.exit(1)
if box in plan.get("no_link", []):
    sys.exit(0)
path = os.path.join(plan["store"], "%%s-nixos-system-%%s"
                    %% (hashlib.sha256((rev + box).encode()).hexdigest()[:32], box))
os.makedirs(path, exist_ok=True)
os.symlink(path, link)
''' % sys.executable

LOCK = {
    "nodes": {
        "root": {"inputs": {"nixpkgs": "nixpkgs", "estate-lib": "estate-lib", "disko": "disko",
                            "also": ["disko", "nixpkgs"]}},
        "nixpkgs": {"locked": {"type": "github", "owner": "NixOS", "repo": "nixpkgs",
                               "rev": "c56a87d8e41ce69bd2af57eb35dcc117a9dfca33"},
                    "original": {"type": "github", "owner": "NixOS", "repo": "nixpkgs",
                                 "ref": "nixos-26.05"}},
        "estate-lib": {"flake": False,
                       "locked": {"type": "git", "url": "https://forge.example/estate-lib",
                                  "rev": "0f7b8365bad5f23510caff7b8b9986fa800d83bc"},
                       "original": {"type": "git", "url": "https://forge.example/estate-lib",
                                    "ref": "main"}},
        "disko": {"inputs": {"nixpkgs": ["nixpkgs"]},
                  "locked": {"type": "github", "owner": "nix-community", "repo": "disko",
                             "rev": "cedd626e11b635470fa6f9fdb8ad79b0075dd7f9"},
                  "original": {"type": "github", "owner": "nix-community", "repo": "disko"}},
    },
    "root": "root", "version": 7,
}


def load_program():
    spec = importlib.util.spec_from_file_location("press_prepare", PREPARE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Rig:
    """Two repos and three boxes on a state folder of their own: `one` has boxes a and b,
    `two` has box c — so a repo that is not read leaves a box to skip and boxes to build."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.state = os.path.join(tmp, "state")
        self.store = os.path.join(tmp, "store")
        self.calls = os.path.join(tmp, "nix-calls.jsonl")
        self.plan_file = os.path.join(tmp, "plan.json")
        self.bin = os.path.join(tmp, "bin")
        os.makedirs(self.bin)
        os.makedirs(self.store)
        with open(os.path.join(self.bin, "nix"), "w") as f:
            f.write(FAKE_NIX)
        os.chmod(os.path.join(self.bin, "nix"), 0o755)
        for name in ("user", "token"):
            with open(os.path.join(tmp, name), "w") as f:
                f.write("unused-by-a-local-path\n")
        self.env = dict(os.environ, HOME=tmp, FAKE_NIX_PLAN=self.plan_file,
                        PATH=self.bin + os.pathsep + os.environ["PATH"],
                        GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        self.rosters = 0
        self.tips = {"one": self.remote("one"), "two": self.remote("two")}
        self.plan()

    def git(self, *args, cwd=None):
        p = subprocess.run(["git", "-c", "user.name=suite", "-c", "user.email=suite@example",
                            "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false", *args],
                           cwd=cwd, env=self.env, capture_output=True, text=True)
        if p.returncode != 0:
            raise AssertionError("git %s: %s" % (" ".join(args), p.stderr))
        return p.stdout.strip()

    def url(self, name):
        return os.path.join(self.tmp, "remotes", name)

    def remote(self, name, lock=LOCK):
        work = self.url(name)
        os.makedirs(work)
        self.git("init", "--quiet", work)
        with open(os.path.join(work, "flake.lock"), "w") as f:
            f.write(lock if isinstance(lock, str) else json.dumps(lock))
        return self.commit(name, "first")

    def commit(self, name, text):
        work = self.url(name)
        with open(os.path.join(work, "flake.nix"), "w") as f:
            f.write("# %s\n" % text)
        self.git("add", "-A", cwd=work)
        self.git("commit", "--quiet", "-m", text, cwd=work)
        return self.git("rev-parse", "HEAD", cwd=work)

    def plan(self, **plan):
        plan.update(calls=self.calls, store=self.store)
        with open(self.plan_file, "w") as f:
            json.dump(plan, f)

    def default(self):
        return {
            "schema": "press-roster/v1", "state_dir": self.state, "keep_days": 7, "cores": 16,
            "fetch_retries": 1, "fetch_wait_s": 0,
            "repos": {name: {"url": self.url(name), "branch": "main",
                             "token_user_file": os.path.join(self.tmp, "user"),
                             "token_file": os.path.join(self.tmp, "token")}
                      for name in ("one", "two")},
            "boxes": [{"name": box, "repo": repo,
                       "attr": "nixosConfigurations.%s.config.system.build.toplevel" % box}
                      for box, repo in (("a", "one"), ("b", "one"), ("c", "two"))],
        }

    def roster(self, **change):
        """The roster as a file: the default one, with whole keys replaced, or dropped (None)."""
        roster = self.default()
        for key, value in change.items():
            if value is None:
                del roster[key]
            else:
                roster[key] = value
        self.rosters += 1  # a file of its own each time: a test may hold several at once
        path = os.path.join(self.tmp, "roster-%d.json" % self.rosters)
        with open(path, "w") as f:
            json.dump(roster, f)
        return path

    def start(self, roster=None, args=None):
        if args is None:
            args = ["--roster", roster or self.roster()]
        return subprocess.run([sys.executable, PREPARE] + args, env=self.env,
                              capture_output=True, text=True, timeout=120)

    def spawn(self):
        return subprocess.Popen([sys.executable, PREPARE, "--roster", self.roster()], env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def entries(self):
        runs_dir = os.path.join(self.state, "runs")
        return sorted(os.listdir(runs_dir)) if os.path.isdir(runs_dir) else []

    def runs(self):
        return [entry for entry in self.entries() if entry[:1].isdigit()]

    def record(self, run_id=None):
        with open(os.path.join(self.state, "runs", run_id or self.runs()[-1], "record.json")) as f:
            return json.load(f)

    def nix_calls(self):
        if not os.path.exists(self.calls):
            return []
        with open(self.calls) as f:
            return [json.loads(line) for line in f]

    def mirror(self, name):
        return os.path.join(self.state, "repos", name + ".git")

    def refs(self, name):
        return self.git("--git-dir", self.mirror(name), "for-each-ref",
                        "--format=%(refname) %(objectname)", "refs/prepared/").splitlines()

    def wait_for(self, what, seconds=30):
        """Until what() is true: a state the program writes, never a sleep sized by guess."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if what():
                    return
            except (OSError, ValueError, IndexError, KeyError):
                pass
            time.sleep(0.05)
        raise AssertionError("waited %d s for a state the program never wrote" % seconds)

    def old_run(self, days, outcome):
        """A run as an earlier start left it, `days` ago, with a ref in every mirror."""
        when = datetime.datetime.now(UTC) - datetime.timedelta(days=days)
        run_id = when.strftime("%Y%m%dT%H%M%SZ")
        run_dir = os.path.join(self.state, "runs", run_id)
        os.makedirs(os.path.join(run_dir, "systems"))
        with open(os.path.join(run_dir, "record.json"), "w") as f:
            json.dump({"schema": "press-prepared/v1", "id": run_id, "outcome": outcome}, f)
        for name, tip in self.tips.items():
            self.git("--git-dir", self.mirror(name), "update-ref", "refs/prepared/" + run_id, tip)
        return run_id


class Suite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="press-prepare-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.rig = Rig(self.tmp)

    # -- prepared ------------------------------------------------------------------------

    def test_every_repo_read_and_every_system_built_is_prepared(self):
        rig = self.rig
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual(rec["schema"], "press-prepared/v1")
        self.assertEqual(rec["outcome"], "prepared")
        self.assertEqual(rec["why"], [])
        self.assertEqual(rec["id"], rig.runs()[-1])
        self.assertRegex(rec["started"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertRegex(rec["ended"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        for name in ("one", "two"):
            repo = rec["repos"][name]
            self.assertEqual((repo["read"], repo["base"], repo["commit"]),
                             ("ok", rig.tips[name], rig.tips[name]))
            # The commit is kept by a ref of the run's own name in the repo's mirror.
            self.assertEqual(rig.refs(name), ["refs/prepared/%s %s" % (rec["id"], rig.tips[name])])
        run_dir = os.path.join(rig.state, "runs", rec["id"])
        for box in ("a", "b", "c"):
            entry = rec["boxes"][box]
            self.assertEqual(entry["state"], "built")
            self.assertTrue(entry["system"].endswith("-nixos-system-" + box))
            # The record's path is where the out-link points: the root and the word agree.
            self.assertEqual(os.path.realpath(os.path.join(run_dir, "systems", box)), entry["system"])
            self.assertTrue(os.path.getsize(os.path.join(run_dir, entry["log"])) > 0)
            self.assertIsInstance(entry["seconds"], int)
        self.assertIn("run %s: prepared" % rec["id"], p.stdout)

    def test_each_box_is_one_nix_build_at_the_exact_commit_in_the_rosters_order(self):
        rig = self.rig
        rig.start()
        rec, calls = rig.record(), rig.nix_calls()
        self.assertEqual(len(calls), 3)
        for call, (box, repo) in zip(calls, (("a", "one"), ("b", "one"), ("c", "two"))):
            self.assertEqual(call[0], "build")
            self.assertEqual(call[1], "git+file://%s?rev=%s#nixosConfigurations.%s.config.system.build.toplevel"
                             % (rig.mirror(repo), rig.tips[repo], box))
            self.assertEqual(call[call.index("--out-link") + 1],
                             os.path.join(rig.state, "runs", rec["id"], "systems", box))
            self.assertEqual(call[call.index("--cores") + 1], "16")
            self.assertIn("--no-update-lock-file", call)

    def test_a_progress_line_redrawn_with_carriage_returns_is_kept_as_its_last_state(self):
        rig = self.rig
        p = rig.start()
        with open(os.path.join(rig.state, "runs", rig.runs()[-1], "logs", "a.log"), "rb") as f:
            log = f.read()
        self.assertIn(b"Receiving objects: 100% (100/100), done.\n", log)
        self.assertNotIn(b"\r", log)
        self.assertNotIn(b"50% (50/100)", log)
        self.assertIn("[a] Receiving objects: 100% (100/100), done.\n", p.stdout)
        self.assertNotIn("\r", p.stdout)

    def test_the_locks_inputs_are_in_the_record(self):
        rec = (self.rig.start(), self.rig.record())[1]
        inputs = rec["repos"]["one"]["inputs"]
        self.assertEqual(inputs["nixpkgs"], {"rev": "c56a87d8e41ce69bd2af57eb35dcc117a9dfca33",
                                             "ref": "nixos-26.05", "source": "github:NixOS/nixpkgs"})
        self.assertEqual(inputs["estate-lib"], {"rev": "0f7b8365bad5f23510caff7b8b9986fa800d83bc",
                                                "ref": "main",
                                                "source": "git+https://forge.example/estate-lib"})
        self.assertEqual(inputs["disko"]["ref"], None)
        # An input that follows another's is read where it leads.
        self.assertEqual(inputs["also"], inputs["nixpkgs"])
        self.assertNotIn("inputs_unread", rec["repos"]["one"])

    def test_a_lock_that_cannot_be_read_is_unread_by_name_and_the_box_is_still_built(self):
        rig = self.rig
        rig.tips["three"] = rig.remote("three", lock="not json")
        roster = rig.default()
        roster["repos"]["three"] = dict(roster["repos"]["one"], url=rig.url("three"))
        roster["boxes"].append({"name": "d", "repo": "three",
                                "attr": "nixosConfigurations.d.config.system.build.toplevel"})
        p = rig.start(rig.roster(repos=roster["repos"], boxes=roster["boxes"]))
        rec = rig.record()
        self.assertEqual((p.returncode, rec["outcome"]), (0, "prepared"))
        self.assertIsNone(rec["repos"]["three"]["inputs"])
        self.assertIn("JSONDecodeError", rec["repos"]["three"]["inputs_unread"])
        self.assertEqual(rec["boxes"]["d"]["state"], "built")

    def test_a_second_run_reads_the_new_tip_and_the_first_runs_commit_is_still_kept(self):
        rig = self.rig
        rig.start()
        first = rig.record()
        new_tip = rig.commit("one", "second")
        time.sleep(1.1)  # a run is named by its second
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        second = rig.record()
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["repos"]["one"]["base"], new_tip)
        self.assertEqual(second["repos"]["two"]["base"], rig.tips["two"])
        self.assertEqual(rig.refs("one"), ["refs/prepared/%s %s" % (first["id"], rig.tips["one"]),
                                           "refs/prepared/%s %s" % (second["id"], new_tip)])
        self.assertNotEqual(first["boxes"]["a"]["system"], second["boxes"]["a"]["system"])
        self.assertEqual(first["boxes"]["c"]["system"], second["boxes"]["c"]["system"])

    # -- not prepared --------------------------------------------------------------------

    def test_a_box_that_will_not_build_is_named_and_the_others_are_built(self):
        rig = self.rig
        rig.plan(fail=["b"])
        p = rig.start()
        rec = rig.record()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rec["outcome"], "not prepared")
        # The derivation that broke, with nix's reason, and then what it cost: the system.
        self.assertEqual(rec["why"], [
            "b: will not build — error: Cannot build '/nix/store/aaaa-b-units.drv'. Reason: "
            "builder failed with exit code 1. — error: Cannot build "
            "'/nix/store/bbbb-nixos-system-b.drv'. Reason: 1 dependency failed."])
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["built", "failed", "built"])
        self.assertIsNone(rec["boxes"]["b"]["system"])
        self.assertEqual(len(rig.nix_calls()), 3)
        self.assertIn("not prepared — b: will not build", p.stdout)
        with open(os.path.join(rig.state, "runs", rec["id"], "logs", "b.log")) as f:
            self.assertIn("> boom", f.read())

    def test_a_system_that_does_not_evaluate_is_named_with_the_one_line_under_its_trace(self):
        rig = self.rig
        rig.plan(no_attr=["c"])
        rig.start()
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["why"], [
            "c: will not build — error: flake 'git+file://%s?rev=%s' does not provide attribute "
            "'nixosConfigurations.c.config.system.build.toplevel'" % (rig.mirror("two"), rig.tips["two"])])

    def test_a_build_that_ends_well_and_leaves_no_system_has_not_built(self):
        rig = self.rig
        rig.plan(no_link=["a"])
        rig.start()
        rec = rig.record()
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["boxes"]["a"]["state"], "failed")
        self.assertIn("ended well and left no system", rec["boxes"]["a"]["reason"])

    def test_a_repo_that_cannot_be_read_is_named_its_box_skipped_and_the_others_built(self):
        rig = self.rig
        roster = rig.default()
        roster["repos"]["two"]["url"] = os.path.join(rig.tmp, "remotes", "nowhere")
        p = rig.start(rig.roster(repos=roster["repos"]))
        rec = rig.record()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rec["outcome"], "not prepared")
        self.assertEqual(rec["repos"]["two"]["read"], "unread")
        self.assertIsNone(rec["repos"]["two"]["commit"])
        # fetch_retries is 1: two tries, and the reason says so.
        self.assertIn("failed 2 times", rec["repos"]["two"]["reason"])
        self.assertEqual(p.stdout.count("two: fetch failed"), 1)
        self.assertEqual(len(rec["why"]), 1)
        self.assertTrue(rec["why"][0].startswith("two: unread — "))
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["built", "built", "skipped"])
        self.assertEqual(rec["boxes"]["c"]["reason"], "its repo, two, was not read")
        self.assertEqual(len(rig.nix_calls()), 2)

    # -- refused -------------------------------------------------------------------------

    def test_a_start_while_a_run_is_in_flight_is_refused_and_writes_nothing(self):
        rig = self.rig
        os.makedirs(rig.state)
        fd = os.open(os.path.join(rig.state, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, b"run 20261114T064500Z, pid 4242\n")
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("refused: a run is in flight (run 20261114T064500Z, pid 4242)", p.stdout)
        self.assertEqual(rig.runs(), [])
        self.assertEqual(rig.nix_calls(), [])

    def test_what_it_does_not_understand_is_refused_before_anything_is_written(self):
        rig = self.rig
        boxes = rig.default()["boxes"]
        cases = [
            ("no argument", dict(args=[])),
            ("an unknown argument", dict(args=["--roster", rig.roster(), "--force"])),
            ("a flag that is not --roster", dict(args=["--config", rig.roster()])),
            ("a roster that is not there", dict(args=["--roster", os.path.join(rig.tmp, "none.json")])),
            ("a key the program does not read", dict(roster=rig.roster(dry_run=True))),
            ("a key that is missing", dict(roster=rig.roster(cores=None))),
            ("a count that is not a number", dict(roster=rig.roster(keep_days="7"))),
            ("a box whose repo the roster does not hold",
             dict(roster=rig.roster(boxes=boxes + [{"name": "z", "repo": "nine", "attr": "x"}]))),
            ("a box named twice", dict(roster=rig.roster(boxes=boxes + [boxes[0]]))),
            ("a box with a key too many", dict(roster=rig.roster(boxes=[dict(boxes[0], skip=True)]))),
        ]
        for label, how in cases:
            with self.subTest(label):
                p = rig.start(**how)
                self.assertEqual(p.returncode, 2, label + ": " + p.stdout + p.stderr)
                self.assertIn("refused:", p.stderr)
                self.assertIn("usage: press-prepare --roster FILE", p.stderr)
                self.assertFalse(os.path.exists(rig.state), label)

    # -- crashed, stopped, died ----------------------------------------------------------

    def test_a_crash_is_in_the_record_and_fails_the_start(self):
        rig = self.rig
        mod = load_program()

        def boom(*_args):
            raise RuntimeError("the store is gone")
        mod.build_box = boom
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(rig.env)
        try:
            code = mod.main(["--roster", rig.roster()])
        finally:
            os.environ.clear()
            os.environ.update(old)
        rec = rig.record()
        self.assertEqual(code, 1)
        self.assertEqual(rec["outcome"], "crashed")
        self.assertEqual(rec["why"], ["RuntimeError: the store is gone"])
        self.assertIsNotNone(rec["ended"])
        self.assertEqual(rec["boxes"]["a"]["state"], "building")

    def test_a_stop_is_in_the_record_ends_the_build_and_fails_the_start(self):
        rig = self.rig
        rig.plan(sleep={"b": 60})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.record()["boxes"]["b"]["state"] == "building")
        rig.wait_for(lambda: len(rig.nix_calls()) == 2)
        began = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        # It ended its nix build and did not sit out the 60 s that build had left.
        self.assertLess(time.monotonic() - began, 20)
        rec = rig.record()
        self.assertEqual(proc.returncode, 1, out)
        self.assertEqual(rec["outcome"], "stopped")
        self.assertEqual(rec["why"], ["stopped by SIGTERM"])
        self.assertEqual([rec["boxes"][box]["state"] for box in "abc"], ["built", "building", "pending"])

    def test_a_run_that_was_killed_is_recorded_as_died_by_the_next_start_which_runs(self):
        rig = self.rig
        rig.plan(sleep={"a": 3})
        proc = rig.spawn()
        rig.wait_for(lambda: rig.record()["boxes"]["a"]["state"] == "building")
        rig.wait_for(lambda: len(rig.nix_calls()) == 1)
        proc.kill()
        proc.communicate(timeout=30)
        killed = rig.runs()[-1]
        self.assertEqual(rig.record(killed)["outcome"], "running")
        rig.plan()
        time.sleep(1.1)  # a run is named by its second
        # The killed run's nix is still alive here, and holds no lock: this start is not refused.
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(rig.runs()), 2)
        self.assertEqual(rig.record(killed)["outcome"], "died")
        self.assertIn("ended without writing its outcome", rig.record(killed)["why"][0])
        self.assertEqual(rig.record()["outcome"], "prepared")
        self.assertIn("run %s: found still `running`" % killed, p.stdout)

    def test_a_record_that_cannot_be_read_is_left_and_said(self):
        rig = self.rig
        os.makedirs(os.path.join(rig.state, "runs", "20200101T000000Z"))
        with open(os.path.join(rig.state, "runs", "20200101T000000Z", "record.json"), "w") as f:
            f.write("{half a rec")
        p = rig.start(rig.roster(keep_days=9999))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("run 20200101T000000Z: its record was not read", p.stdout)
        with open(os.path.join(rig.state, "runs", "20200101T000000Z", "record.json")) as f:
            self.assertEqual(f.read(), "{half a rec")

    # -- what is kept --------------------------------------------------------------------

    def test_runs_older_than_the_days_kept_go_with_their_refs_and_younger_ones_stay(self):
        rig = self.rig
        rig.start()
        first = rig.runs()[-1]
        old_prepared = rig.old_run(9, "prepared")
        old_failed = rig.old_run(8, "not prepared")
        young = rig.old_run(3, "not prepared")
        os.makedirs(os.path.join(rig.state, "runs", "notes"))
        time.sleep(1.1)  # a run is named by its second
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        new = rig.runs()[-1]
        self.assertEqual(rig.runs(), sorted([young, first, new]))
        self.assertEqual(rig.entries()[-1], "notes")
        for name in ("one", "two"):
            self.assertEqual(sorted(ref.split()[0] for ref in rig.refs(name)),
                             sorted("refs/prepared/" + run for run in (young, first, new)))
        self.assertIn("run %s deleted — older than 7 days" % old_prepared, p.stdout)
        self.assertIn("run %s deleted — older than 7 days" % old_failed, p.stdout)
        self.assertIn("notes under", p.stdout)

    def test_the_newest_prepared_run_stays_whatever_its_age(self):
        rig = self.rig
        rig.start()
        shutil.rmtree(os.path.join(rig.state, "runs", rig.runs()[-1]))
        older = rig.old_run(30, "prepared")
        newest = rig.old_run(20, "prepared")
        rig.plan(fail=["a"])
        time.sleep(1.1)  # a run is named by its second
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.record()["outcome"], "not prepared")
        self.assertEqual(rig.runs(), sorted([newest, rig.record()["id"]]))
        self.assertNotIn(older, rig.runs())
        # The first run's folder was deleted by hand above; its ref went with this run's sweep.
        self.assertEqual(sorted(ref.split()[0] for ref in rig.refs("one")),
                         sorted("refs/prepared/" + run for run in (newest, rig.record()["id"])))


if __name__ == "__main__":
    unittest.main(verbosity=2)
