#!/usr/bin/env python3
"""The suite of press-live (live.py, beside this file): part 3's start, its first station — the
services' stop, judged from the stop's own receipt — and its unit's stop step, which starts them
again, with every ending fired once. It runs where msa2's system is built (hosts/msa2/press.nix),
on the unit's own PATH, so a broken ending fails the gate and the box's converge — never the
first run that meets it. By hand: `python3 hosts/msa2/press/test_live.py`, with git on PATH
(part 1's rig makes its repos and its roster).

systemd is a stand-in (FAKE_SYSTEMCTL): the estate's units in a file, and the stop run apart
from the client that started it — as systemd runs a unit, so a client that is stopped or killed
leaves the stop going — writing its receipt as modules/stop-pods/stop_pods.py writes one. What
no stand-in can show — the real stop under the real unit, and its stop step on msa2's systemd —
is proven on msa2 and recorded in the folder's README.
"""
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
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import feed  # noqa: E402
import walk  # noqa: E402
import test_prepare as part1  # noqa: E402 — its rig: a roster, a state folder, a PATH

LIVE = os.path.join(HERE, "live.py")
STOP_UNIT = "manamesh-stop-pods.service"
KEEP_UP = ["container@hub.service", "container@ntfy.service"]
# Up before the stop, both dialects — and an on-demand pod that is down before it, and stays so.
UP = ["manamesh-pod-gitlab.service", "manamesh-pod-nextcloud.service", "container@vault.service"]
DOWN = ["manamesh-pod-minecraft.service"]
STOP_LIST = UP + DOWN
BUILT_HERE = ("part 3 is built as far as its stop, and a run ends there: its unit's stop step "
              "starts the services again")
STAGED = {"run": "20261123T124629Z", "at": "2026-11-23T14:44:47Z", "by": "20261123T140000Z"}

FAKE_SYSTEMCTL = r'''#!%s
"""systemctl as part 3's suite has it: units in FAKE_UNITS, the stop's script in FAKE_STOP,
every call in FAKE_CALLS. `start --wait` of the stop runs the stop apart from this client."""
import fcntl, json, os, subprocess, sys, time

UNITS, PLAN, CALLS = os.environ["FAKE_UNITS"], os.environ["FAKE_STOP"], os.environ["FAKE_CALLS"]
STOP_UNIT, PROGRESS = os.environ["PRESS_STOP_UNIT"], os.environ["PRESS_STOP_PROGRESS"]
STOP_LIST = os.environ.get("FAKE_STOP_UNITS", "").split()


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, data):
    tmp = "%%s.%%d.tmp" %% (path, os.getpid())
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def change(fn):
    with open(UNITS + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        units = load(UNITS, {})
        fn(units)
        save(UNITS, units)
        return units


def iso():
    return time.strftime("%%Y-%%m-%%dT%%H:%%M:%%SZ", time.gmtime())


def the_stop():
    plan = load(PLAN, {})
    with open(PLAN + ".pid", "w") as f:
        f.write(str(os.getpid()))
    units = change(lambda u: u.update({STOP_UNIT: "activating", "@" + STOP_UNIT: int(time.time())}))
    targets = [u for u in STOP_LIST if units.get(u) == "active"]
    receipt = {"schema": plan.get("schema", "stop-pods/v1"), "started": plan.get("started") or iso(),
               "updated": iso(), "total": len(targets), "stopped": 0,
               "absent": [u for u in STOP_LIST if u not in units],
               "already_down": [u for u in STOP_LIST if units.get(u) in ("inactive", "failed")],
               "done": False, "verdict": None,
               "units": {u: {"state": "stopping", "elapsed": None, "result": None} for u in targets},
               "survivors": [], "failed": [], "forced": [], "unread": [], "keep_up_down": [],
               "wall_s": 0.0}
    write = not plan.get("no_receipt")
    if write:
        save(PROGRESS, receipt)
    t0 = time.monotonic()
    for unit in targets:
        time.sleep(plan.get("step_s", 0.01))
        if unit in plan.get("survivors", []):
            continue
        state = "failed" if unit in plan.get("failed", []) else "inactive"
        change(lambda u: u.update({unit: state}))
        receipt["units"][unit]["state"] = "failed" if state == "failed" else "stopped"
        receipt["stopped"] = sum(1 for r in receipt["units"].values() if r["state"] == "stopped")
        if write:
            save(PROGRESS, dict(receipt, updated=iso()))
    time.sleep(plan.get("hang", 0))
    change(lambda u: u.update({k: "inactive" for k in plan.get("keep_down_after", [])}))
    receipt.update(done=True, wall_s=round(time.monotonic() - t0, 1),
                   survivors=[u for u in targets if u in plan.get("survivors", [])],
                   failed=[u for u in targets if u in plan.get("failed", [])],
                   unread=list(plan.get("unread", [])),
                   keep_up_down=list(plan.get("keep_up_down", [])),
                   forced=list(plan.get("forced", [])))
    for unit in receipt["survivors"]:
        receipt["units"][unit]["state"] = "survivor"
    clean = not (receipt["survivors"] or receipt["failed"] or receipt["unread"]
                 or receipt["keep_up_down"])
    receipt["verdict"] = plan.get("verdict") or ("green" if clean else "red")
    if write and not plan.get("in_flight"):
        save(PROGRESS, receipt)
    code = plan.get("exit", 0 if receipt["verdict"] == "green" else 1)
    change(lambda u: u.update({STOP_UNIT: "inactive" if code == 0 else "failed"}))
    save(PLAN + ".rc", code)


args = sys.argv[1:]
if args == ["--the-stop"]:
    the_stop()
    sys.exit(0)
with open(CALLS, "a") as f:
    f.write(json.dumps(args) + "\n")
plan = load(PLAN, {})
if args == ["start", "--wait", STOP_UNIT]:
    if plan.get("refuse"):
        print(plan["refuse"], file=sys.stderr)
        sys.exit(5)
    if os.path.exists(PLAN + ".rc"):
        os.remove(PLAN + ".rc")
    subprocess.Popen([sys.executable, __file__, "--the-stop"], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while not os.path.exists(PLAN + ".rc"):
        time.sleep(0.01)
    code = load(PLAN + ".rc", 1)
    if code:
        print("Job for %%s failed." %% STOP_UNIT, file=sys.stderr)
    sys.exit(code)
if args[:1] == ["show"]:
    if plan.get("show_fails"):
        print("Failed to connect to bus", file=sys.stderr)
        sys.exit(1)
    props, value, names, rest = [], False, [], args[1:]
    while rest:
        word = rest.pop(0)
        if word == "-p":
            props.append(rest.pop(0))
        elif word == "--value":
            value = True
        elif word not in ("--", "--timestamp=unix"):
            names.append(word)
    units = load(UNITS, {})
    blocks = []
    for name in [n for n in names if n not in plan.get("show_omits", [])]:
        said = {"Id": name, "ActiveState": units.get(name, "inactive"),
                "LoadState": "loaded" if name in units else "not-found",
                "ExecMainStartTimestamp": "@%%d" %% units["@" + name] if "@" + name in units else ""}
        blocks.append("\n".join(said[p] if value else "%%s=%%s" %% (p, said[p]) for p in props))
    print(("\n" if value else "\n\n").join(blocks))
    sys.exit(0)
if args[:1] == ["start"]:
    names = [a for a in args[1:] if a != "--"]
    time.sleep(plan.get("start_s", 0))
    wont = plan.get("wont_start", [])
    change(lambda u: u.update({n: "failed" if n in wont else "active" for n in names}))
    for name in names:
        if name in wont:
            print("Job for %%s failed because the control process exited with error code." %% name,
                  file=sys.stderr)
    sys.exit(1 if any(n in wont for n in names) else 0)
if args == ["is-system-running"]:
    print(os.environ.get("FAKE_SYSTEM_STATE", "running"))
    sys.exit(0)
print("fake systemctl: no such call: %%r" %% (args,), file=sys.stderr)
sys.exit(2)
'''


def load_live():
    spec = importlib.util.spec_from_file_location("press_live", LIVE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Rig:
    """Part 1's rig — its roster with box b the press's own store, its state folder and its
    PATH — and a stand-in systemd on that PATH: the stop's list up but for one on-demand pod,
    the two units it keeps up, and the stop itself waiting."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.part1 = part1.Rig(tmp)
        self.state = self.part1.state
        os.makedirs(self.state, exist_ok=True)
        fake = os.path.join(self.part1.bin, "systemctl")
        with open(fake, "w") as f:
            f.write(FAKE_SYSTEMCTL % sys.executable)
        os.chmod(fake, 0o755)
        self.units_file = os.path.join(tmp, "units.json")
        self.plan_file = os.path.join(tmp, "stop-plan.json")
        self.calls_file = os.path.join(tmp, "systemctl-calls.jsonl")
        os.makedirs(os.path.join(tmp, "run"))
        self.progress = os.path.join(tmp, "run", "manamesh-stop-pods.json")
        self.env = dict(self.part1.env, FAKE_UNITS=self.units_file, FAKE_STOP=self.plan_file,
                        FAKE_CALLS=self.calls_file, FAKE_STOP_UNITS=" ".join(STOP_LIST),
                        PRESS_STOP_UNIT=STOP_UNIT, PRESS_STOP_PROGRESS=self.progress,
                        PRESS_KEEP_UP=" ".join(KEEP_UP), PRESS_STOP_BOUND_S="20",
                        PRESS_START_BOUND_S="20", PRESS_LIVE_UNIT="", PRESS_LIVE_POLL_S="0.02",
                        PRESS_THROUGH="gates")
        units = {u: "active" for u in UP + KEEP_UP}
        units.update({u: "inactive" for u in DOWN + [STOP_UNIT]})
        self.set_units(units)
        self.roster_file = self.part1.roster(boxes=self.part1.taking("a", "c"))

    def stop_the_stop(self):
        """A stop the suite left going — one that hangs on purpose — goes with the test."""
        try:
            with open(self.plan_file + ".pid") as f:
                os.killpg(int(f.read()), signal.SIGKILL)
        except (OSError, ValueError):
            pass

    def set_units(self, units):
        with open(self.units_file, "w") as f:
            json.dump(units, f)

    def units(self):
        with open(self.units_file) as f:
            return json.load(f)

    def plan(self, **plan):
        with open(self.plan_file, "w") as f:
            json.dump(plan, f)

    def environ(self, env):
        out = dict(self.env)
        for key, value in (env or {}).items():
            if value is None:
                out.pop(key, None)
            else:
                out[key] = value
        return out

    def start(self, *args, env=None):
        return subprocess.run([sys.executable, LIVE, "--roster", self.roster_file, *args],
                              env=self.environ(env), capture_output=True, text=True, timeout=60)

    def back(self, **env):
        """The unit's stop step, as systemd runs it after the run's process has ended."""
        return self.start("--start-back", env=env)

    def spawn(self):
        return subprocess.Popen([sys.executable, LIVE, "--roster", self.roster_file], env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def runs(self):
        folder = os.path.join(self.state, "runs-3")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def record(self, run_id=None):
        with open(os.path.join(self.state, "runs-3", run_id or self.runs()[-1], "record.json")) as f:
            return json.load(f)

    def walk(self, run_id=None):
        return {act["id"]: act for act in self.record(run_id)["walk"]}

    def status(self):
        with open(feed.status_path(self.state, 3)) as f:
            return json.load(f)

    def calls(self):
        try:
            with open(self.calls_file) as f:
                return [json.loads(line) for line in f]
        except FileNotFoundError:
            return []

    def starts(self):
        """Every start of a unit but the stop's own."""
        return [call for call in self.calls() if call[:1] == ["start"] and call[1:2] != ["--wait"]]

    def stands(self, **keys):
        feed.write_stands(self.state, **keys)

    def hold_the_lock(self, line):
        fd = os.open(feed.lock_path(self.state), os.O_RDWR | os.O_CREAT, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.pwrite(fd, line.encode(), 0)
        return fd

    def receipt_begun(self, timeout=20):
        """Wait until a stop has begun and written its receipt."""
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            if os.path.exists(self.progress):
                return
            time.sleep(0.01)
        raise AssertionError("no stop began within %d s" % timeout)


class Suite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="press-live-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.rig = Rig(self.tmp)
        self.addCleanup(self.rig.stop_the_stop)

    def fresh_rig(self):
        tmp = tempfile.mkdtemp(prefix="press-live-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        rig = Rig(tmp)
        self.addCleanup(rig.stop_the_stop)
        return rig

    # -- a run ---------------------------------------------------------------------------

    def test_a_run_by_hand_stops_the_services_through_the_one_stop_and_ends_where_the_part_is_built(self):
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual((rec["schema"], rec["outcome"], rec["why"], rec["update"], rec["built"]),
                         ("press-live/v1", "not live", [BUILT_HERE], None, "stop"))
        self.assertIsNotNone(rec["ended"])
        acts = self.rig.walk()
        self.assertEqual((acts["stop"]["st"], acts["stop"]["did"], acts["stop"]["k"], acts["stop"]["n"]),
                         ("done", "3 stopped", 3, 3))
        self.assertTrue(all(act["st"] == "wait" for sid, act in acts.items() if sid != "stop"),
                        acts)
        # The estate's one stop, started once — and nothing else is started by the run itself.
        self.assertEqual([c for c in self.rig.calls() if c[:1] == ["start"]],
                         [["start", "--wait", STOP_UNIT]])
        units = self.rig.units()
        self.assertEqual([units[u] for u in UP + DOWN + KEEP_UP],
                         ["inactive"] * 4 + ["active"] * 2)
        stop = rec["stop"]
        self.assertEqual((stop["ok"], stop["reason"], stop["receipt"]["total"], stop["exit"]),
                         (True, None, 3, 0))
        self.assertEqual(stop["receipt"]["already_down"], DOWN)
        self.assertEqual(stop["keep_up"], {u: "active" for u in KEEP_UP})
        self.assertTrue(rec["detail"].startswith("nothing staged — a run by hand, each box on what it runs — "
                                                 "the services stopped: 3 of 3 stopped in "), rec["detail"])
        self.assertIn("1 already down, hub and ntfy up; part 3 is built as far as its stop", rec["detail"])
        # Its status, in part 1's shape, and the press's entry, which carries both to the wall.
        status = self.rig.status()
        self.assertEqual((status["newest"]["id"], status["newest"]["outcome"], status["process"],
                          status["walk"]["run"], status["walk"]["point"]),
                         (rec["id"], "not live", None, rec["id"], "stop"))
        self.assertEqual(status["newest"]["update"], {"prepared": None, "staged": None, "live": None})
        entry = feed.compose(self.rig.state)
        self.assertEqual((entry["run"]["part"], entry["run"]["outcome"], entry["run"]["ok"],
                          entry["run"]["detail"]), (3, "not live", False, rec["detail"]))
        self.assertEqual((entry["parts"][2]["live"], entry["parts"][2]["why"],
                          entry["parts"][2]["last"]["outcome"]), (False, feed.NOTHING_STAGED, "not live"))
        self.assertIn("run %s: not live — %s" % (rec["id"], BUILT_HERE), p.stdout)

    def test_the_band_counts_the_stop_while_it_runs(self):
        self.rig.plan(step_s=0.3)
        proc = self.rig.spawn()
        self.addCleanup(proc.kill)
        seen, until = None, time.monotonic() + 20
        while time.monotonic() < until and seen is None:
            try:
                acts = {act["id"]: act for act in self.rig.status()["walk"]["acts"]}
            except (OSError, ValueError, KeyError, TypeError):
                acts = {}
            stop = acts.get("stop") or {}
            if stop.get("st") == "on" and stop.get("k", 0) >= 1:
                seen = stop
            time.sleep(0.02)
        proc.communicate(timeout=30)
        self.assertIsNotNone(seen, "the band never saw the stop count")
        self.assertEqual((seen["n"], seen["doing"]), (3, "%d of 3 stopped" % seen["k"]))
        self.assertEqual(self.rig.status()["newest"]["outcome"], "not live")

    def test_a_run_carries_the_update_every_box_staged(self):
        self.rig.stands(staged=dict(STAGED), main="closed")
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual(rec["update"], {"run": STAGED["run"], "staged": STAGED["at"],
                                         "by": STAGED["by"], "prepared": None})
        self.assertTrue(rec["detail"].startswith("the update run %s prepared, staged on every box — "
                                                 % STAGED["run"]), rec["detail"])
        self.assertEqual(self.rig.status()["newest"]["update"],
                         {"prepared": None, "staged": STAGED["at"], "live": None})
        # The wall's row: the part's own check passes, and the part is not built whole.
        self.assertEqual(feed.compose(self.rig.state)["parts"][2]["why"], feed.LIVE_PARTIAL % "stop")
        # main stays as part 2 left it: part 3 opens it once it is built as far as `open`.
        self.assertEqual(feed.read_stands(feed.stands_path(self.rig.state))["main"], "closed")

    def test_a_start_is_refused_in_the_checks_words_and_writes_nothing(self):
        hold = {"box": "nas", "at": "2026-11-23T15:00:00Z", "why": "it booted another system",
                "lift": "manamesh-press lift", "run": None}
        cases = [
            ("another part holds the press's lock", dict(lock="part 2, run 20261123T150000Z, pid 7\n"),
             "refused: part 2 is running (part 2, run 20261123T150000Z, pid 7) — this start did nothing"),
            ("a hold", dict(stands={"hold": hold}),
             "refused: the press is held at nas — it booted another system; lifted by hand on msa2: "
             "manamesh-press lift — this start did nothing"),
            ("main closed with nothing staged", dict(stands={"main": "closed"}),
             "refused: %s — this start did nothing" % feed.CLOSED),
        ]
        for what, setup, said in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                if "lock" in setup:
                    fd = rig.hold_the_lock(setup["lock"])
                    self.addCleanup(os.close, fd)
                if "stands" in setup:
                    rig.stands(**setup["stands"])
                p = rig.start()
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertIn(said, p.stdout)
                self.assertEqual((rig.runs(), rig.calls()), ([], []))

    def test_a_stop_that_did_not_go_well_is_said_by_name_and_the_run_ends_there(self):
        cases = [
            (dict(survivors=[UP[0]]), "left running: manamesh-pod-gitlab.service", "1 left running: gitlab"),
            (dict(failed=[UP[1]]), "failed: manamesh-pod-nextcloud.service", "1 failed: nextcloud"),
            (dict(unread=[UP[2]]), "not read: container@vault.service", "1 not read: vault"),
            (dict(keep_up_down=[KEEP_UP[1]]), "kept up and went down: container@ntfy.service",
             "1 kept up and went down: ntfy"),
            (dict(verdict="red"), "the stop's verdict is 'red' and it names nothing", "verdict red"),
            (dict(no_receipt=True), "its receipt was not read: no receipt could be read", "receipt unread"),
            (dict(started="2020-01-01T00:00:00Z"), "its receipt was not read: the receipt is an "
             "earlier stop's: it began 2020-01-01T00:00:00Z", "receipt unread"),
            (dict(schema="stop-pods/v0"), "its receipt was not read: the receipt is a 'stop-pods/v0', "
             "not a stop-pods/v1", "receipt unread"),
            (dict(in_flight=True), "its receipt was not read: the stop ended with its receipt still "
             "in flight", "receipt unread"),
            (dict(keep_down_after=[KEEP_UP[0]]), "kept up and not active by this run's own read: "
             "container@hub.service", "1 kept up, down: hub"),
            (dict(show_fails=True), "whether the units the stop keeps up are active was not read",
             "keep-up unread"),
        ]
        for plan, said, brief in cases:
            with self.subTest(plan=plan):
                rig = self.fresh_rig()
                rig.plan(**plan)
                p = rig.start()
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                rec = rig.record()
                self.assertEqual(rec["outcome"], "not live")
                self.assertEqual(len(rec["why"]), 1, rec["why"])
                self.assertTrue(rec["why"][0].startswith("the services' stop: " + said), rec["why"])
                self.assertFalse(rec["stop"]["ok"])
                self.assertEqual((rig.walk()["stop"]["st"], rig.walk()["stop"]["failed"]), ("bad", brief))
                self.assertIn(" — the services' stop went wrong: ", rec["detail"])

    def test_a_stop_whose_unit_failed_with_a_green_receipt_is_judged_by_the_receipt(self):
        # The stop's exit is advisory (stop_pods.py's header): its receipt is the verdict.
        self.rig.plan(exit=1)
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], rec["stop"]["ok"], rec["stop"]["exit"], rec["stop"]["said"]),
                         ("not live", True, 1, "Job for %s failed." % STOP_UNIT))
        self.assertEqual(self.rig.walk()["stop"]["st"], "done")

    def test_a_unit_docker_forced_is_named_and_is_no_fault_here(self):
        self.rig.plan(forced=[{"container": "gitlab-app", "grace": "120s"}])
        self.rig.start()
        rec = self.rig.record()
        self.assertEqual((rec["stop"]["ok"], self.rig.walk()["stop"]["did"]), (True, "3 stopped, 1 force-killed"))
        self.assertIn("docker force-killed gitlab-app", rec["detail"])

    def test_a_stop_that_does_not_end_within_its_bound_is_not_known(self):
        self.rig.plan(hang=4)
        p = self.rig.start(env={"PRESS_STOP_BOUND_S": "1"})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertTrue(rec["why"][0].startswith("the services' stop: the stop had not ended 1 s after "
                                                 "it began — it goes on in systemd"), rec["why"])
        self.assertEqual(self.rig.walk()["stop"]["failed"], "no end in 1 s")

    def test_a_stop_that_systemd_would_not_start_is_said_in_its_words(self):
        self.rig.plan(refuse="Failed to start manamesh-stop-pods.service: Unit manamesh-stop-pods.service not found.")
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertIn("no receipt could be read; systemctl said: Failed to start manamesh-stop-pods.service",
                      rec["why"][0])
        self.assertEqual(rec["stop"]["exit"], 5)

    def test_a_run_told_to_stop_ends_stopped_and_its_stop_step_waits_for_the_stop_it_left(self):
        self.rig.plan(step_s=0.4)
        proc = self.rig.spawn()
        self.rig.receipt_begun()
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1, out)
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("stopped", ["stopped by SIGTERM"]))
        self.assertEqual((self.rig.walk()["stop"]["st"], self.rig.walk()["stop"]["failed"]), ("bad", "stopped"))
        self.assertIn("stopped by SIGTERM; its unit's stop step starts again", rec["detail"])
        # The stop goes on in systemd after its client went; the stop step waits for it.
        p = self.rig.back(SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([self.rig.units()[u] for u in UP + DOWN], ["active"] * 3 + ["inactive"])
        back = self.rig.record()["start_back"]
        self.assertEqual((back["asked"], back["back"], back["not_back"], back["how"]),
                         (3, 3, [], "exited 1 — exit-code"))
        self.assertGreaterEqual(back["waited_s"], 0)
        self.assertEqual(self.rig.units()[STOP_UNIT], "inactive")

    def test_a_run_that_meets_what_it_has_no_name_for_ends_crashed(self):
        live = load_live()
        fds, claim = [], feed.claim

        def claiming(state):
            fd, holder = claim(state)
            fds.append(fd)
            return fd, holder

        with mock.patch.object(live, "receipt_problems", side_effect=RuntimeError("a shape it does not know")), \
                mock.patch.object(feed, "claim", side_effect=claiming):
            code, said = part1.in_process(self.rig.env, live.main, ["--roster", self.rig.roster_file])
        for fd in fds:
            os.close(fd)
        self.assertEqual(code, 1, said)
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("crashed", ["RuntimeError: a shape it does not know"]))
        self.assertEqual((self.rig.walk()["stop"]["st"], self.rig.walk()["stop"]["failed"]), ("bad", "crashed"))
        p = self.rig.back(SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([self.rig.units()[u] for u in UP], ["active"] * 3)

    # -- its unit's stop step ---------------------------------------------------------------

    def test_its_stop_step_starts_again_exactly_what_the_stop_stopped(self):
        self.rig.start()
        p = self.rig.back(SERVICE_RESULT="success", EXIT_CODE="exited", EXIT_STATUS="0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([self.rig.units()[u] for u in UP + DOWN + KEEP_UP],
                         ["active"] * 3 + ["inactive"] + ["active"] * 2)
        self.assertEqual(self.rig.starts(), [["start", "--"] + UP])
        rec = self.rig.record()
        back = rec["start_back"]
        self.assertEqual((back["asked"], back["back"], back["not_back"], back["how"], back["reason"]),
                         (3, 3, [], "exited 0", None))
        self.assertEqual(rec["outcome"], "not live")
        self.assertRegex(rec["detail"], r" · started again: 3 of 3 back in \d+ s$")
        self.assertEqual(self.rig.status()["walk"]["detail"], rec["detail"])
        self.assertEqual(feed.compose(self.rig.state)["run"]["detail"], rec["detail"])
        # A second pass starts nothing.
        p = self.rig.back()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("were started again already — nothing to start", p.stdout)
        self.assertEqual(len(self.rig.starts()), 1)

    def test_a_killed_run_is_recorded_died_by_its_stop_step_which_starts_the_services_again(self):
        self.rig.plan(step_s=0.4)
        proc = self.rig.spawn()
        self.rig.receipt_begun()
        proc.kill()
        proc.communicate(timeout=30)
        self.assertEqual(self.rig.record()["outcome"], "running")
        p = self.rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], rec["why"]),
                         ("died", ["it ended without a word — killed by SIGKILL — signal; found by its "
                                   "unit's stop step"]))
        self.assertEqual((self.rig.walk()["stop"]["st"], self.rig.walk()["stop"]["failed"]),
                         ("bad", "ended without a word"))
        self.assertEqual((rec["start_back"]["back"], rec["start_back"]["not_back"]), (3, []))
        self.assertEqual([self.rig.units()[u] for u in UP + DOWN], ["active"] * 3 + ["inactive"])
        self.assertEqual(feed.compose(self.rig.state)["run"]["outcome"], "died")

    def test_a_run_that_died_with_no_stop_step_is_found_by_the_next_start(self):
        # A power cut: no stop step ran, and the box's boot started every service.
        self.rig.plan(step_s=0.3)
        proc = self.rig.spawn()
        self.rig.receipt_begun()
        proc.kill()
        proc.communicate(timeout=30)
        self.rig.stop_the_stop()
        first = self.rig.runs()[-1]
        units = {u: "active" for u in UP + KEEP_UP}
        units.update({u: "inactive" for u in DOWN + [STOP_UNIT]})
        self.rig.set_units(units)
        self.rig.plan()
        time.sleep(1.1)  # a run is named by its second
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record(first)
        self.assertEqual(rec["outcome"], "died")
        self.assertIn("found by the next start", rec["why"][0])
        self.assertEqual(len(self.rig.runs()), 2)

    def test_a_unit_that_does_not_come_back_fails_the_stop_step_by_name(self):
        self.rig.start()
        self.rig.plan(wont_start=[UP[0]])
        p = self.rig.back()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("not back: manamesh-pod-gitlab.service", p.stdout)
        rec = self.rig.record()
        self.assertEqual((rec["start_back"]["back"], rec["start_back"]["not_back"]), (2, [UP[0]]))
        self.assertIn("Job for manamesh-pod-gitlab.service failed", rec["start_back"]["said"])
        self.assertTrue(rec["detail"].endswith(" · started again, not all back: manamesh-pod-gitlab.service"),
                        rec["detail"])

    def test_a_start_that_does_not_return_within_its_bound_names_what_is_not_back(self):
        self.rig.start()
        self.rig.plan(start_s=3)
        p = self.rig.back(PRESS_START_BOUND_S="1")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        back = self.rig.record()["start_back"]
        self.assertEqual(back["not_back"], UP)
        self.assertTrue(back["said"].startswith("systemctl start had not returned in 1 s — the starts go on "
                                                "in systemd"), back["said"])

    def test_units_whose_states_cannot_be_read_are_never_taken_for_back(self):
        self.rig.start()
        self.rig.plan(show_fails=True)
        p = self.rig.back()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        back = self.rig.record()["start_back"]
        self.assertEqual((back["back"], back["not_back"], back["reason"]),
                         (0, None, "the units' states were not read"))
        self.assertIn("not all back: their states were not read", self.rig.record()["detail"])

    def test_an_answer_that_leaves_a_unit_out_is_no_answer(self):
        self.rig.start()
        self.rig.plan(show_omits=[UP[1]])
        p = self.rig.back()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.rig.record()["start_back"]["reason"], "the units' states were not read")

    def test_the_stop_step_takes_the_runs_own_receipt_over_a_later_stops(self):
        # A hand's stop right after the run's: its receipt finds everything down already, and
        # names nothing to start. The run's own copy names what the run's stop stopped.
        self.rig.start()
        with open(self.rig.progress) as f:
            later = json.load(f)
        later.update(started="2099-01-01T00:00:00Z", total=0, stopped=0, units={},
                     already_down=STOP_LIST)
        with open(self.rig.progress, "w") as f:
            json.dump(later, f)
        p = self.rig.back()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.rig.starts(), [["start", "--"] + UP])

    def test_a_stop_step_that_cannot_read_what_was_stopped_starts_nothing_and_says_so(self):
        self.rig.plan(step_s=0.3, no_receipt=True)
        proc = self.rig.spawn()
        until = time.monotonic() + 20
        while time.monotonic() < until and self.rig.units().get(STOP_UNIT) != "activating":
            time.sleep(0.01)
        proc.kill()
        proc.communicate(timeout=30)
        p = self.rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("its receipt was not read", p.stdout)
        self.assertEqual(self.rig.starts(), [])
        back = self.rig.record()["start_back"]
        self.assertTrue(back["reason"].startswith("the receipt was not read: no receipt could be read"),
                        back["reason"])
        self.assertEqual(self.rig.record()["outcome"], "died")

    def test_a_stop_that_never_ran_leaves_nothing_to_start(self):
        self.rig.plan(refuse="Unit manamesh-stop-pods.service not found.")
        self.rig.start()
        p = self.rig.back()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("stop did not run — nothing was stopped, nothing to start", p.stdout)
        self.assertEqual((self.rig.starts(), self.rig.record()["start_back"]["reason"]),
                         ([], "the stop did not run"))

    def test_a_run_that_never_reached_its_stop_needs_no_start(self):
        # Killed between its record and its stop: the record names no stop begun.
        live = load_live()
        run_dir = os.path.join(self.rig.state, "runs-3", "20261123T170000Z")
        os.makedirs(run_dir)
        rec = {"schema": live.SCHEMA, "id": "20261123T170000Z", "started": "2026-11-23T17:00:00Z",
               "ended": None, "outcome": "running", "why": [], "built": "stop", "update": None,
               "stop": {"unit": STOP_UNIT, "began": None}, "start_back": None, "detail": "nothing staged",
               "walk": walk.stations(3, self.rig.part1.taking("a", "c"))}
        with open(os.path.join(run_dir, "record.json"), "w") as f:
            json.dump(rec, f)
        p = self.rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("never reached its stop — nothing to start", p.stdout)
        got = self.rig.record()
        self.assertEqual((got["outcome"], got["start_back"]["reason"]), ("died", "the run never reached its stop"))
        self.assertEqual(self.rig.calls(), [])

    def test_nothing_is_started_while_the_box_goes_down(self):
        self.rig.start()
        p = self.rig.back(FAKE_SYSTEM_STATE="stopping")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((self.rig.starts(), self.rig.record()["start_back"]["reason"]),
                         ([], "the box was going down"))

    def test_the_stop_step_starts_nothing_under_a_run_in_flight(self):
        self.rig.start()
        fd = self.rig.hold_the_lock("part 3, run 20261123T180000Z, pid 9\n")
        self.addCleanup(os.close, fd)
        p = self.rig.back()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("a run of part 3 is in flight", p.stdout)
        self.assertEqual((self.rig.starts(), self.rig.record()["start_back"]), ([], None))

    def test_a_record_the_stop_step_cannot_read_still_has_its_services_started_and_fails_it(self):
        self.rig.start()
        with open(os.path.join(self.rig.state, "runs-3", self.rig.runs()[-1], "record.json"), "w") as f:
            f.write("{not json")
        p = self.rig.back()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.rig.starts(), [["start", "--"] + UP])
        self.assertIn("record was not read", p.stdout)

    def test_a_stop_step_on_a_box_where_part_3_never_ran_does_nothing(self):
        p = self.rig.back()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("part 3 has not run on this box — nothing to start", p.stdout)
        self.assertEqual(self.rig.calls(), [])

    # -- what it is handed, and what it walks -------------------------------------------------

    def test_a_run_outside_its_own_unit_is_refused_and_stops_nothing(self):
        p = self.rig.start(env={"PRESS_LIVE_UNIT": "manamesh-press-live.service"})
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("a run starts only inside its own unit, manamesh-press-live.service", p.stderr)
        self.assertEqual((self.rig.runs(), self.rig.calls()), ([], []))

    def test_what_the_module_hands_over_is_checked_before_anything_is_touched(self):
        cases = [dict(PRESS_KEEP_UP=""), dict(PRESS_KEEP_UP=None), dict(PRESS_STOP_UNIT="stop pods"),
                 dict(PRESS_STOP_UNIT=None), dict(PRESS_STOP_BOUND_S="0"), dict(PRESS_START_BOUND_S="x"),
                 dict(PRESS_STOP_PROGRESS="run/x.json"), dict(PRESS_LIVE_UNIT=None),
                 dict(PRESS_LIVE_UNIT="press live")]
        for env in cases:
            for args in ((), ("--start-back",)):
                with self.subTest(env=env, args=args):
                    p = self.rig.start(*args, env=env)
                    self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                    self.assertIn("refused", p.stderr)
        p = subprocess.run([sys.executable, LIVE, "--roster", self.rig.roster_file, "--stop"],
                           env=self.rig.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 2)
        self.assertEqual((self.rig.runs(), self.rig.calls()), ([], []))

    def test_a_run_walks_what_is_built_and_no_station_it_has_no_code_for(self):
        live = load_live()
        acts = walk.stations(3, self.rig.part1.taking("a", "c"))
        self.assertEqual(live.walked(acts, "stop"), ["stop"])
        for built in ("backup", "nope", None):
            with self.subTest(built=built), self.assertRaises(ValueError):
                live.walked(acts, built)
        # …and a start that would walk one is refused before anything is touched.
        with mock.patch.object(feed, "LIVE_BUILT", "backup"):
            code, said = part1.in_process(self.rig.env, live.main, ["--roster", self.rig.roster_file])
        self.assertEqual(code, 2, said)
        self.assertIn("this program has no code for backup", said)
        self.assertEqual((self.rig.runs(), self.rig.calls()), ([], []))

    def test_runs_older_than_the_days_kept_go_and_no_repo_is_asked(self):
        old = os.path.join(self.rig.state, "runs-3", "20200101T000000Z")
        os.makedirs(old)
        with open(os.path.join(old, "record.json"), "w") as f:
            json.dump({"schema": "press-live/v1", "outcome": "not live", "why": []}, f)
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(self.rig.runs()), 1)
        self.assertIn("run 20200101T000000Z deleted — older than 7 days", p.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.rig.state, "repos")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
