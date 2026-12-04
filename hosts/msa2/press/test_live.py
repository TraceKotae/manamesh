#!/usr/bin/env python3
"""The suite of press-live (live.py, beside this file): part 3's start, its stations — the services'
stop, judged from the stop's own receipt, the snapshots, each judged by its job's own end and stamp,
the backup box asked before either, and the reboot of each box before the press's own, each read back
through its lane — and its unit's stop step, which starts the services again once no snapshot runs
and every box it sent a reboot is back, with every ending fired once. It runs where msa2's system is built (hosts/msa2/press.nix),
on the unit's own PATH, so a broken ending fails the gate and the box's converge — never the
first run that meets it. By hand: `python3 hosts/msa2/press/test_live.py`, with git on PATH
(part 1's rig makes its repos and its roster).

systemd is a stand-in (FAKE_SYSTEMCTL): the estate's units in a file, and the stop run apart
from the client that started it — as systemd runs a unit, so a client that is stopped or killed
leaves the stop going — writing its receipt as modules/stop-pods/stop_pods.py writes one. The
backup jobs run apart from their clients too, as hosts/msa2/backups.nix makes them: a job
stops and starts again what it keeps up, and writes its stamp when it went through — or, held,
stays where it is once it has begun until the test lets it go, and its client writes when the
press forked it, so that what a test reads while a job runs depends on no builder's speed; and the
backup box is a stand-in kopia-mesh (FAKE_KOPIA), and each box's lane part 1's stand-in
(test_prepare.py, FAKE_LANE), which answers from its next boot once it took a reboot. What no
stand-in can show — the real stop and the real jobs under the real unit, a real box's safe stop
and boot, and its stop step on msa2's systemd — is proven on msa2 and recorded in the folder's
README.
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
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import feed  # noqa: E402
import walk  # noqa: E402
import test_prepare as part1  # noqa: E402 — its rig: a roster, a state folder, a PATH
import test_estate  # noqa: E402 — its stand-in Gatus, served on the loopback
import test_stage as part2  # noqa: E402 — its stand-in GitLab, which `open` opens main on
import gitlab  # noqa: E402 — how the press's rule that closes a `main` is named

LIVE = os.path.join(HERE, "live.py")
STAGE = os.path.join(HERE, "stage.py")
STOP_UNIT = "manamesh-stop-pods.service"
KEEP_UP = ["container@hub.service", "container@ntfy.service"]
# Up before the stop, both dialects — and an on-demand pod that is down before it, and stays so.
UP = ["manamesh-pod-gitlab.service", "manamesh-pod-nextcloud.service", "container@vault.service"]
DOWN = ["manamesh-pod-minecraft.service"]
STOP_LIST = UP + DOWN
# The backup jobs the station takes — ntfy's first, whose service the stop keeps up — and the
# one it leaves to its own box's turn, as the module hands them (hosts/msa2/press.nix).
JOBS_FIRST, JOBS_REST, JOBS_LEFT = ["ntfy"], ["craig", "gitlab"], ["forge"]
JOB_FMT = "kopia-backup-%s.service"
JOB_UNITS = [JOB_FMT % job for job in JOBS_FIRST + JOBS_REST]
STAGED = {"run": "20261123T124629Z", "at": "2026-11-23T14:44:47Z", "by": "20261123T140000Z"}
# Box a, the one the rig's roster has before the press's own (b): what it booted, what it boots
# next, and the update's commit and system where one is staged.
SYS_BOOTED = "/nix/store/%s-nixos-system-a-booted" % ("b" * 32)
SYS_NEXT = "/nix/store/%s-nixos-system-a-next" % ("n" * 32)
SYS_OTHER = "/nix/store/%s-nixos-system-a-other" % ("o" * 32)
UPDATE_COMMIT = "c" * 40


def said(boot_id, booted=SYS_BOOTED, profile=SYS_NEXT, pool="ONLINE", **more):
    """A box's answer through its lane, as estate-lib's reboot-lane.nix prints it: by default a box
    that reboots plainly, its system running."""
    lines = {"booted": booted, "profile": profile, "boot_id": boot_id, "staged": "",
             "staged_top": "", "applied": "a" * 40, "quarantined": "", "failed": "", "pool": pool,
             "reboot_unit": "none", "reboot_unit_state": "", "reboot_unit_result": "",
             "reboot_unit_run": "", "reboot_unit_said": "", "system_state": "running"}
    lines.update(more)
    return "".join("%s=%s\n" % (key, value) for key, value in lines.items())


# A box whose lane names a reboot unit of its own (live.py, A BOX'S OWN WAY DOWN): its answer with
# that unit's state, its run's id and the newest line it wrote.
UNIT = "box-reboot.service"
RUN_EARLIER, RUN_SENT = "e" * 32, "f" * 32
DRAINING = "press-reboot: asking gitlab-runner to finish what it holds and take nothing new"
SNAPSHOT_FAILED = ("box-reboot: not rebooting: the forge's snapshot failed — the stop step starts "
                   "the forge again, and this box stays up")


def by_unit(boot_id="boot-1", state="inactive", result="success", run="", line="", **more):
    return said(boot_id, reboot_unit=UNIT, reboot_unit_state=state, reboot_unit_result=result,
                reboot_unit_run=run, reboot_unit_said=line, **more)


BEFORE = said("boot-1")
AFTER = said("boot-2", booted=SYS_NEXT)
# Box b, the press's own (the rig's roster marks it `own_store`): a test that walks its reboot
# writes its lane (`own`); with none written it is away, as any box no test wrote for, and a run
# ends there with it not rebooted. Its pool is none, as msa2's lane prints it.
SYS_B_BOOTED = "/nix/store/%s-nixos-system-b-booted" % ("e" * 32)
SYS_B_NEXT = "/nix/store/%s-nixos-system-b-next" % ("f" * 32)
B_BEFORE = said("own-1", booted=SYS_B_BOOTED, profile=SYS_B_NEXT, pool="none")
B_AFTER = said("own-2", booted=SYS_B_NEXT, profile=SYS_B_NEXT, pool="none")
B_STAGED = said("own-1", booted=SYS_B_BOOTED, profile=SYS_B_NEXT, pool="none",
                staged=UPDATE_COMMIT, staged_top=SYS_B_NEXT)
B_UNREAD = (r"^the reboots: b: it was not read before its reboot, asked 8 times: .+ — it was not "
            r"rebooted$")
# Box c, the one the rig's roster has after the press's own: the box the wall's kiosk and Gatus
# run on (`wall`, `watch`), rebooted once the estate is green, after its beat (live.py, THE
# BOXES AFTER THE PRESS'S OWN, THE WALL'S OWN BOX). Its pool is none, as wallbee's lane prints it.
SYS_C_BOOTED = "/nix/store/%s-nixos-system-c-booted" % ("g" * 32)
SYS_C_NEXT = "/nix/store/%s-nixos-system-c-next" % ("h" * 32)
C_BEFORE = said("c-1", booted=SYS_C_BOOTED, profile=SYS_C_NEXT, pool="none")
C_AFTER = said("c-2", booted=SYS_C_NEXT, profile=SYS_C_NEXT, pool="none")
C_STAGED = said("c-1", booted=SYS_C_BOOTED, profile=SYS_C_NEXT, pool="none",
                staged=UPDATE_COMMIT, staged_top=SYS_C_NEXT)
C_BOOTED = said("c-2", booted=SYS_C_NEXT, profile=SYS_C_NEXT, pool="none", applied=UPDATE_COMMIT)
C_AWAY = "this wall, gatus"
# The two repos' tokens that merge, as the stand-in GitLab knows them.
TOKENS = {"group/" + name: "the-token-that-merges-in-%s" % name for name in ("one", "two")}
OWN_UNIT = "manamesh-safe-reboot.service"
LIVE_UNIT = "manamesh-press-live.service"
# The roster's lift, and what a hold says of a box before the press's own that is not back.
LIFT = part1.MERGE["lift"]
DARK = " — msa2's services stay dark until it is back, and a hand starts them"
GREEN_HERE = ("part 3 is built as far as the estate turning green, and a run ends there: b's boot "
              "started its services")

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


JOBS = os.environ.get("FAKE_JOBS", "")
STAMPS = os.environ.get("PRESS_BACKUP_STAMPS", "")
JOB_FMT = os.environ.get("PRESS_BACKUP_UNIT") or "kopia-backup-%%s.service"
JOB_HEAD, JOB_TAIL = JOB_FMT.split("%%s")


def job_of(unit):
    if unit.startswith(JOB_HEAD) and unit.endswith(JOB_TAIL) and len(unit) > len(JOB_HEAD + JOB_TAIL):
        return unit[len(JOB_HEAD):len(unit) - len(JOB_TAIL)]
    return None


def note(*what):
    with open(JOBS + ".log", "a") as f:
        f.write(json.dumps(list(what) + [time.time()]) + "\n")


# A job held stays where it is until the test lets it go, or this long at most: past every wait
# of the suite, so the bound never ends what a test still means to read.
HELD_S = 60


def held(job):
    return JOBS + "." + job + ".held"


def forked_s():
    """When this process was forked, in seconds since the box's boot, as the kernel keeps it
    (/proc/self/stat's 22nd field, in clock ticks): for a job's client, the moment the press
    started it, however long the client then took to start."""
    with open("/proc/self/stat") as f:
        return int(f.read().rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK")


def the_job(unit):
    """A backup job as hosts/msa2/backups.nix makes one: it stops what it keeps up and starts
    it again, and writes its stamp when it went through. A job `held` stays where it is once it
    has begun — what it keeps up stopped — until the test lets it go (the Rig's `let_go`)."""
    job, rc = job_of(unit), JOBS + "." + unit + ".rc"
    plan = load(JOBS, {}).get(job, {})
    if os.path.exists(rc):
        os.remove(rc)
    units = change(lambda u: u.update({unit: "activating", "@" + unit: int(time.time())}))
    window = [w for w in plan.get("window", []) if units.get(w) == "active"]
    change(lambda u: u.update({w: "inactive" for w in window}))
    note("began", job)
    until = time.monotonic() + HELD_S
    while plan.get("held") and os.path.exists(held(job)) and time.monotonic() < until:
        time.sleep(0.01)
    time.sleep(plan.get("took_s", 0.02))
    if not plan.get("window_stays_down"):
        change(lambda u: u.update({w: "active" for w in window}))
    change(lambda u: u.update({r: "active" for r in plan.get("restarts", [])}))
    code = 1 if plan.get("fails") else 0
    if code == 0 and not plan.get("no_stamp"):
        stamp = os.path.join(STAMPS, job)
        open(stamp, "a").close()
        os.utime(stamp, None)
    note("ended", job)
    change(lambda u: u.update({unit: "inactive" if code == 0 else "failed"}))
    save(rc, code)


args = sys.argv[1:]
if args == ["--the-stop"]:
    the_stop()
    sys.exit(0)
if args[:1] == ["--the-job"]:
    the_job(args[1])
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
if args[:3] == ["start", "--wait", "--"] and len(args) == 4 and job_of(args[3]):
    # A job's client: it returns when the job has ended — one running already is joined, as
    # systemd joins a start to an activation under way — and says how.
    unit = args[3]
    rc = JOBS + "." + unit + ".rc"
    # When the press forked this client: the suite reads the spacing of the starts from it.
    with open(JOBS + ".asked", "a") as f:
        f.write(json.dumps([job_of(unit), forked_s()]) + "\n")
    if unit not in load(UNITS, {}) or load(JOBS, {}).get(job_of(unit), {}).get("not_found"):
        print("Failed to start %%s: Unit %%s not found." %% (unit, unit), file=sys.stderr)
        sys.exit(5)
    if load(UNITS, {}).get(unit) != "activating":
        if os.path.exists(rc):
            os.remove(rc)
        subprocess.Popen([sys.executable, __file__, "--the-job", unit], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while not os.path.exists(rc) or load(UNITS, {}).get(unit) == "activating":
        time.sleep(0.01)
    code = load(rc, 1)
    if code:
        print("Job for %%s failed because the control process exited with error code." %% unit,
              file=sys.stderr)
    sys.exit(code)
if args[:1] == ["show"]:
    if plan.get("show_fails") or set(args) & set(plan.get("show_fails_units", [])):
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
                "Job": units.get("&" + name, ""),
                "ExecMainStartTimestamp": "@%%d" %% units["@" + name] if "@" + name in units else ""}
        blocks.append("\n".join(said[p] if value else "%%s=%%s" %% (p, said[p]) for p in props))
    print(("\n" if value else "\n\n").join(blocks))
    sys.exit(0)
if args[:2] == ["start", "--no-block"]:
    # The press's own reboot (its safe stop, started without waiting), or part 3's own unit
    # started by the boot's trigger: each written down, neither doing more here.
    unit = args[-1]
    if unit == os.environ.get("PRESS_OWN_REBOOT_UNIT"):
        if plan.get("own_refuse"):
            print(plan["own_refuse"], file=sys.stderr)
            sys.exit(5)
        open(UNITS + ".own-sent", "a").close()
        sys.exit(0)
    if plan.get("unit_refuse"):
        print(plan["unit_refuse"], file=sys.stderr)
        sys.exit(5)
    sys.exit(0)
if args[:1] == ["start"]:
    names = [a for a in args[1:] if a != "--"]
    # A service started while a snapshot job runs is what the stop step must never do.
    running = [u for u, state in load(UNITS, {}).items() if job_of(u) and state == "activating"]
    if running:
        with open(UNITS + ".overlap", "a") as f:
            f.write(json.dumps({"started": names, "while": running}) + "\n")
    time.sleep(plan.get("start_s", 0))
    wont = plan.get("wont_start", [])
    change(lambda u: u.update({n: "failed" if n in wont else "active" for n in names}))
    for name in names:
        if name in wont:
            print("Job for %%s failed because the control process exited with error code." %% name,
                  file=sys.stderr)
    sys.exit(1 if any(n in wont for n in names) else 0)
if args == ["is-system-running"]:
    try:
        with open(UNITS + ".system") as f:
            print(f.read().strip())
    except FileNotFoundError:
        print(os.environ.get("FAKE_SYSTEM_STATE", "running"))
    sys.exit(0)
print("fake systemctl: no such call: %%r" %% (args,), file=sys.stderr)
sys.exit(2)
'''

FAKE_KOPIA = r'''#!%s
"""kopia-mesh as part 3's suite has it: the backup box answers, or is silent for its first
`silent_times` askings, or always (`silent`); every call in FAKE_KOPIA's .calls."""
import json, os, sys

PLAN = os.environ["FAKE_KOPIA"]
try:
    with open(PLAN) as f:
        plan = json.load(f)
except (OSError, ValueError):
    plan = {}
with open(PLAN + ".calls", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
with open(PLAN + ".calls") as f:
    asked = sum(1 for _ in f)
if sys.argv[1:] != ["repository", "status"]:
    print("fake kopia-mesh: no such call: %%r" %% (sys.argv[1:],), file=sys.stderr)
    sys.exit(2)
if plan.get("silent") or asked <= plan.get("silent_times", 0):
    print("ERROR error connecting to API server: dial tcp 100.94.4.51:51515: connect: no route to host",
          file=sys.stderr)
    sys.exit(1)
print("Config file:         /var/lib/kopia-client/repository.config")
print("Description:         Repository Server")
sys.exit(0)
'''


_LIVE = {}


def gatus_now():
    """Now, as Gatus writes a result's time — to the nanosecond: after this box's boot, which a
    landing bar's results count from in a run carried on here (live.py, THE LANDING BARS)."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".123456789Z"


def live_mod():
    """live.py, loaded once, for its constants."""
    if "mod" not in _LIVE:
        _LIVE["mod"] = load_live()
    return _LIVE["mod"]


def load_live():
    spec = importlib.util.spec_from_file_location("press_live", LIVE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Rig:
    """Part 1's rig — its roster with box b the press's own store, its state folder and its
    PATH — and a stand-in systemd on that PATH: the stop's list up but for one on-demand pod,
    the two units it keeps up, the stop itself and the backup jobs waiting; and a backup box
    that answers."""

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
        kopia = os.path.join(self.part1.bin, "kopia-mesh")
        with open(kopia, "w") as f:
            f.write(FAKE_KOPIA % sys.executable)
        os.chmod(kopia, 0o755)
        self.kopia_file = os.path.join(tmp, "kopia-plan.json")
        self.jobs_file = os.path.join(tmp, "jobs-plan.json")
        self.stamps = os.path.join(tmp, "stamps")
        os.makedirs(self.stamps)
        # The watch-tower's Gatus, every row green unless a test says otherwise.
        self.gatus = test_estate.Gatus([test_estate.row("services_hub", True),
                                        test_estate.row("hosts_msa2", True)])
        self.env = dict(self.part1.env, FAKE_UNITS=self.units_file, FAKE_STOP=self.plan_file,
                        FAKE_CALLS=self.calls_file, FAKE_STOP_UNITS=" ".join(STOP_LIST),
                        FAKE_KOPIA=self.kopia_file, FAKE_JOBS=self.jobs_file,
                        PRESS_STOP_UNIT=STOP_UNIT, PRESS_STOP_PROGRESS=self.progress,
                        PRESS_KEEP_UP=" ".join(KEEP_UP), PRESS_STOP_BOUND_S="20",
                        PRESS_START_BOUND_S="20", PRESS_LIVE_UNIT="", PRESS_LIVE_POLL_S="0.02",
                        PRESS_BACKUP_FIRST=" ".join(JOBS_FIRST), PRESS_BACKUP_REST=" ".join(JOBS_REST),
                        PRESS_BACKUP_LEFT=" ".join(JOBS_LEFT), PRESS_BACKUP_UNIT=JOB_FMT,
                        PRESS_BACKUP_STAMPS=self.stamps, PRESS_BACKUP_SPACING_S="0.05",
                        PRESS_BACKUP_BOUND_S="20", PRESS_BACKUP_ASK_S="1", PRESS_KOPIA=kopia,
                        PRESS_LIVE_ASK_EVERY_S="0.05", PRESS_THROUGH="gates",
                        PRESS_REBOOT_BOUND_S="2", PRESS_REBOOT_POLL_S="0.02",
                        PRESS_REBOOT_UNIT_BOUND_S="10",
                        PRESS_BOXES="a b c", PRESS_OWN_BOX="b",
                        PRESS_OWN_REBOOT_UNIT=OWN_UNIT, PRESS_OWN_DOWN_S="3",
                        PRESS_GATUS=self.gatus.url, PRESS_GREEN_BOUND_S="2",
                        PRESS_GREEN_POLL_S="0.05", PRESS_WALL_BEAT_S="0.05",
                        PRESS_ESTATE_FIRST_S="2")
        self.set_units(self.as_before())
        self.jobs()
        # The repos' GitLab, which `open` opens main on — each `main` open as the roster declares
        # it, the press's covering rule nowhere — with each repo's token that merges.
        for name in ("one", "two"):
            with open(os.path.join(tmp, "merge-" + name), "w") as f:
                f.write(TOKENS["group/" + name] + "\n")
        self.gitlab = part2.FakeGitlab({"group/" + name: self.part1.url(name) for name in ("one", "two")},
                                       TOKENS, self.part1.env,
                                       {"group/" + name: part1.OPEN[name] for name in ("one", "two")})
        self.roster_file = self.roster()
        # Box a reboots and comes back on its next boot, its pool ONLINE, unless a test says so;
        # and so does box c, after the press's own, once the estate is green.
        self.lane("a", before=BEFORE, after=[AFTER])
        self.lane("c", before=C_BEFORE, after=[C_AFTER])
        # Box b, the press's own, answers the run's first ask of every box (live.py, EVERY BOX
        # FIRST) and is away from then on, unless a test walks its reboot (`own`): a run then
        # walks the stop, the snapshots and a's reboot, and ends at b, not rebooted.
        self.own_walked = False
        self.lane("b", before=[B_BEFORE, "!away\n"])

    def roster(self, boxes=None, **change):
        """The rig's roster as a file: part 1's, with box b the press's own, box c the wall's and
        the watch-tower's, and the repos on the stand-in GitLab — or these boxes, or keys changed."""
        if boxes is None:
            boxes = self.part1.taking("a", "c")
            boxes[2].update(away=C_AWAY, wall=True, watch=True)
        repos = self.part1.default()["repos"]
        for name, repo in repos.items():
            repo.update(api=self.gitlab.url, merge_token_file=os.path.join(self.tmp, "merge-" + name))
        return self.part1.roster(**dict({"boxes": boxes, "repos": repos}, **change))

    @staticmethod
    def as_before():
        """The units as a run finds them: the stop's list up but for one, kept up, jobs idle."""
        units = {u: "active" for u in UP + KEEP_UP}
        units.update({u: "inactive" for u in DOWN + [STOP_UNIT] + JOB_UNITS})
        return units

    def lane(self, box, before=None, after=None, reboot=None):
        """What a box's lane answers before its reboot and from its next boot after it — each an
        answer, or a list of them, one per ask and the last for good — and what its reboot does
        (part 1's FAKE_LANE): None leaves the box away there, and a reboot taken at once."""
        for name, steps in ((box, before), (box + ".after", after), (box + ".reboot", reboot)):
            path = os.path.join(self.part1.lanes, name)
            if steps is None:
                if os.path.exists(path):
                    os.remove(path)
                continue
            with open(path, "w") as f:
                f.write(steps if isinstance(steps, str) else "---\n".join(steps))
        for name in (box + ".rebooted",):
            if os.path.exists(os.path.join(self.part1.lanes, name)):
                os.remove(os.path.join(self.part1.lanes, name))

    def lane_log(self):
        """Every ask of a lane and every reboot sent, in order: `a`, `reboot a`, `a.after`."""
        try:
            with open(os.path.join(self.part1.lanes, "asks.log")) as f:
                return [line.strip() for line in f if line.strip()]
        except FileNotFoundError:
            return []

    def own(self, before=B_BEFORE, after=B_AFTER):
        """Box b, the press's own, answers through its lane: from its boot of before until the
        test boots it (`boot`), from its next boot after."""
        self.own_walked = True
        self.lane("b", before=before, after=after)

    def system(self, word):
        """What systemd says of the box as a whole from now on: `stopping` on its way down."""
        with open(self.units_file + ".system", "w") as f:
            f.write(word)

    def own_sent(self):
        """Whether the run started the press's own box's safe stop."""
        return os.path.exists(self.units_file + ".own-sent")

    def boot(self):
        """The press's own box is back from its reboot: a new boot, its next system, systemd up."""
        open(os.path.join(self.part1.lanes, "b.rebooted"), "w").close()
        self.system("running")

    def carry(self):
        """The file of a run that waits to be carried on (feed.py), or None."""
        return feed.read_carry(self.state)

    def after_boot(self, **env):
        """The boot's trigger, as its timer starts it once msa2 is back."""
        return self.start("--after-boot", env=dict({"PRESS_LIVE_UNIT": LIVE_UNIT}, **env))

    def rebooted(self, box="a"):
        return os.path.exists(os.path.join(self.part1.lanes, box + ".rebooted"))

    def staged_update(self, system=SYS_NEXT, bars=()):
        """An update staged on every box, with the record of the run of part 2 that staged it:
        box a holds the commit as staged with `system`, which it boots next — and the record of
        the run of part 1 that prepared it, which moves a recipe of repo one naming each of
        `bars` as its landing bar (`prepared`)."""
        self.prepared(bars)
        self.stands(staged=dict(STAGED), main="closed")
        if not self.own_walked:
            # Box b stands staged on the update at the run's first ask, then is away.
            self.lane("b", before=[B_STAGED, "!away\n"])
        # Box c stands staged on it until its reboot, and has booted it after.
        self.lane("c", before=C_STAGED, after=[C_BOOTED])
        folder = os.path.join(self.state, "runs-2", STAGED["by"])
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "record.json"), "w") as f:
            json.dump({"id": STAGED["by"], "repos": {"one": {"commit": UPDATE_COMMIT},
                                                     "two": {"commit": UPDATE_COMMIT}},
                       "boxes": {"a": {"repo": "one", "system": system},
                                 "b": {"repo": "one", "system": SYS_B_NEXT},
                                 "c": {"repo": "two", "system": SYS_C_NEXT}}}, f)

    def prepared(self, bars=(), subjects=None, **change):
        """The record of the run of part 1 that prepared the staged update, as part 1 writes one
        (prepare.py; feed.py, `prepared_record`): a recipe of repo one moved for each of `bars`,
        naming it as its landing bar, beside a pin and a recipe that name none — or these
        `subjects`, or keys changed (None takes one out). No `ended`: the run's record then says
        no time it was prepared (`carried`)."""
        if subjects is None:
            subjects = [{"key": "image:one/app.nix", "kind": "image", "repo": "one", "name": "app",
                         "outcome": "moved", "from": "1.0", "to": "1.1",
                         "detail": {"name": "app", "target": "1.1"}},
                        {"key": "recipe:app/held/image.nix", "kind": "recipe", "repo": "one",
                         "name": "held", "outcome": "held", "from": None, "to": None,
                         "detail": {"name": "held", "bar": "services_held"}}]
            subjects += [{"key": "recipe:app/r%d/image.nix" % i, "kind": "recipe", "repo": "one",
                          "name": "recipe-%d" % i, "outcome": "moved", "from": "2.%d" % i,
                          "to": "3.%d" % i, "notes": ["landing bar %s" % bar],
                          "detail": {"name": "recipe-%d" % i, "bar": bar, "target": "3.%d" % i}}
                         for i, bar in enumerate(bars)]
        rec = {"schema": "press-prepared/v8", "id": STAGED["run"], "outcome": "prepared",
               "repos": {name: {"base": "b" * 40, "commit": UPDATE_COMMIT} for name in ("one", "two")},
               "boxes": {"a": {"repo": "one", "system": SYS_NEXT},
                         "b": {"repo": "one", "system": SYS_B_NEXT},
                         "c": {"repo": "two", "system": SYS_C_NEXT}},
               "pins": {"state": "moved", "subjects": subjects}}
        for key, value in change.items():
            if value is None:
                rec.pop(key, None)
            else:
                rec[key] = value
        folder = os.path.join(self.state, "runs", STAGED["run"])
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "record.json"), "w") as f:
            json.dump(rec, f)

    def jobs(self, **plans):
        """What each backup job does: ntfy's, as on msa2, stops and starts the pager it keeps up.
        A job `held` stays where it is once it has begun until the test lets it go (`let_go`), so
        that what a test reads while a job runs no builder's speed can end first."""
        plans.setdefault("ntfy", {})
        plans["ntfy"].setdefault("window", [KEEP_UP[1]])
        for job, plan in plans.items():
            if plan.get("held"):
                open(self.held(job), "w").close()
        with open(self.jobs_file, "w") as f:
            json.dump(plans, f)

    def held(self, job):
        return "%s.%s.held" % (self.jobs_file, job)

    def let_go(self, job):
        """A held job goes on: what it keeps up starts again, and it ends."""
        try:
            os.remove(self.held(job))
        except FileNotFoundError:
            pass

    def kopia(self, **plan):
        with open(self.kopia_file, "w") as f:
            json.dump(plan, f)

    def kopia_calls(self):
        try:
            with open(self.kopia_file + ".calls") as f:
                return [json.loads(line) for line in f]
        except FileNotFoundError:
            return []

    def job_log(self):
        """[(began|ended, job, when)] as the jobs ran."""
        try:
            with open(self.jobs_file + ".log") as f:
                return [tuple(json.loads(line)) for line in f]
        except FileNotFoundError:
            return []

    def noted(self, what):
        """The jobs that have noted `what` — began, ended — so far."""
        return {job for said, job, _ in self.job_log() if said == what}

    def asked(self):
        """{job: when the press forked its first client, in seconds since the box's boot}."""
        out = {}
        try:
            with open(self.jobs_file + ".asked") as f:
                for line in f:
                    job, at = json.loads(line)
                    out.setdefault(job, at)
        except FileNotFoundError:
            pass
        return out

    def overlaps(self):
        """Every start of a service made while a snapshot job ran."""
        try:
            with open(self.units_file + ".overlap") as f:
                return [json.loads(line) for line in f]
        except FileNotFoundError:
            return []

    def job_starts(self):
        return [call for call in self.calls() if call[:3] == ["start", "--wait", "--"]]

    def until(self, what, timeout=20):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            if what():
                return
            time.sleep(0.01)
        raise AssertionError("not within %d s" % timeout)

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

    def spawn(self, env=None):
        return subprocess.Popen([sys.executable, LIVE, "--roster", self.roster_file],
                                env=self.environ(env), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)

    def runs(self):
        folder = os.path.join(self.state, "runs-3")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def record(self, run_id=None):
        with open(os.path.join(self.state, "runs-3", run_id or self.runs()[-1], "record.json")) as f:
            return json.load(f)

    def walk(self, run_id=None):
        return {act["id"]: act for act in self.record(run_id)["walk"]}

    def peek(self):
        """The newest run's record for a wait to poll — {} where no run has written one yet: a
        run makes its folder an instant before its first record, and a wait that reads in that
        instant must read "not yet", never fail."""
        try:
            return self.record() if self.runs() else {}
        except (OSError, ValueError):
            return {}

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
        self.addCleanup(self.rig.gatus.close)
        self.addCleanup(self.rig.gitlab.close)

    def fresh_rig(self):
        tmp = tempfile.mkdtemp(prefix="press-live-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        rig = Rig(tmp)
        self.addCleanup(rig.stop_the_stop)
        self.addCleanup(rig.gatus.close)
        self.addCleanup(rig.gitlab.close)
        return rig

    # -- a run ---------------------------------------------------------------------------

    def test_a_run_by_hand_stops_the_services_takes_the_snapshots_and_reboots_the_boxes_before_its_own(self):
        # Box b, the press's own, answers nothing on the default rig: the run ends at its station,
        # not rebooted, everything before it walked (a whole walk: test_a_whole_run_…).
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual((rec["schema"], rec["outcome"], rec["update"], rec["built"], rec["parked"]),
                         ("press-live/v1", "not live", None, "open", None))
        # Nothing staged: no landing bar to read (THE LANDING BARS).
        self.assertIsNone(rec["bars"])
        self.assertEqual(len(rec["why"]), 1)
        self.assertRegex(rec["why"][0], B_UNREAD)
        self.assertIsNotNone(rec["ended"])
        acts = self.rig.walk()
        self.assertEqual((acts["stop"]["st"], acts["stop"]["did"], acts["stop"]["k"], acts["stop"]["n"]),
                         ("done", "3 stopped", 3, 3))
        self.assertEqual((acts["backup"]["st"], acts["backup"]["did"], acts["backup"]["k"],
                          acts["backup"]["n"]), ("done", "3 taken", 3, 3))
        self.assertEqual(acts["reboot-a"]["st"], "done")
        self.assertRegex(acts["reboot-a"]["did"], r"^back in \d+ s$")
        self.assertEqual((acts["reboot-b"]["st"], acts["reboot-b"]["failed"]),
                         ("bad", "unread — not rebooted"))
        self.assertTrue(all(act["st"] == "wait" for sid, act in acts.items()
                            if sid not in ("stop", "backup", "reboot-a", "reboot-b")), acts)
        self.assertFalse(self.rig.own_sent())
        self.assertIsNone(self.rig.carry())
        # Box a, the one before the press's own: asked, sent its reboot, read back from its next
        # boot — and box c, after the press's own, asked with every box before anything stopped,
        # and never sent its reboot.
        self.assertEqual(self.rig.lane_log()[:6], ["a", "b", "c", "a", "reboot a", "a.after"])
        self.assertEqual([line for line in self.rig.lane_log() if "c" in line.split()], ["c"])
        boot = rec["reboots"]["a"]
        self.assertEqual((boot["ok"], boot["reason"], boot["exit"], boot["taken"], boot["want"]),
                         (True, None, 0, True, SYS_NEXT))
        self.assertEqual(boot["before"], {"boot_id": "boot-1", "booted": SYS_BOOTED,
                                          "profile": SYS_NEXT, "pool": "ONLINE",
                                          "reboot_unit": "none", "reboot_unit_run": ""})
        self.assertEqual(boot["after"], {"boot_id": "boot-2", "booted": SYS_NEXT, "pool": "ONLINE"})
        self.assertTrue(boot["asked"] and boot["back"] and boot["back"] >= boot["asked"], boot)
        # The backup box asked once; the estate's one stop started once, then each job by its own
        # unit, ntfy's first — the forge's never. Nothing else is started by the run itself.
        self.assertEqual(self.rig.kopia_calls(), [["repository", "status"]])
        self.assertEqual([c for c in self.rig.calls() if c[:1] == ["start"]],
                         [["start", "--wait", STOP_UNIT]] + [["start", "--wait", "--", u] for u in JOB_UNITS])
        units = self.rig.units()
        self.assertEqual([units[u] for u in UP + DOWN + KEEP_UP],
                         ["inactive"] * 4 + ["active"] * 2)
        snap = rec["backup"]
        self.assertEqual((snap["ok"], snap["reason"], snap["left"], snap["box"]["answered"],
                          snap["box"]["tries"], snap["spacing_s"], snap["bound_s"]),
                         (True, None, JOBS_LEFT, True, 1, 0.05, 20))
        self.assertEqual({job: (one["ok"], one["exit"], one["reason"]) for job, one in snap["jobs"].items()},
                         {job: (True, 0, None) for job in JOBS_FIRST + JOBS_REST})
        self.assertTrue(all(one["stamp"] and one["stamp"] >= one["started"] for one in snap["jobs"].values()),
                        snap["jobs"])
        self.assertEqual(snap["after"], {"came_back": [], "keep_up": {u: "active" for u in KEEP_UP}})
        self.assertRegex(rec["detail"], r"1 already down, hub and ntfy up; the snapshots: 3 of 3 taken in "
                                        r"\d+ s, forge left to its own box's turn; the reboots: a back in "
                                        r"\d+ s, b: it was not read before its reboot, asked 8 times: .+ — "
                                        r"it was not rebooted; its unit's stop step starts the services "
                                        r"again once every box it sent a reboot is back$")
        stop = rec["stop"]
        self.assertEqual((stop["ok"], stop["reason"], stop["receipt"]["total"], stop["exit"]),
                         (True, None, 3, 0))
        self.assertEqual(stop["receipt"]["already_down"], DOWN)
        self.assertEqual(stop["keep_up"], {u: "active" for u in KEEP_UP})
        self.assertTrue(rec["detail"].startswith("nothing staged — a run by hand, each box on what it runs — "
                                                 "the services stopped: 3 of 3 stopped in "), rec["detail"])
        # Its status, in part 1's shape, and the press's entry, which carries both to the wall.
        status = self.rig.status()
        self.assertEqual((status["newest"]["id"], status["newest"]["outcome"], status["process"],
                          status["walk"]["run"], status["walk"]["point"]),
                         (rec["id"], "not live", None, rec["id"], "reboot-b"))
        self.assertEqual(status["newest"]["update"], {"prepared": None, "staged": None, "live": None})
        entry = feed.compose(self.rig.state)
        self.assertEqual((entry["run"]["part"], entry["run"]["outcome"], entry["run"]["ok"],
                          entry["run"]["detail"]), (3, "not live", False, feed.clip(rec["detail"], 400)))
        self.assertEqual((entry["parts"][2]["live"], entry["parts"][2]["why"],
                          entry["parts"][2]["last"]["outcome"]), (False, feed.NOTHING_STAGED, "not live"))
        self.assertIn("run %s: not live — %s" % (rec["id"], rec["why"][0]), p.stdout)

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
        self.rig.staged_update()
        self.rig.lane("a", before=said("boot-1", staged=UPDATE_COMMIT, staged_top=SYS_NEXT),
                      after=[said("boot-2", booted=SYS_NEXT, staged=UPDATE_COMMIT, staged_top=SYS_NEXT)])
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual(rec["update"], {"run": STAGED["run"], "staged": STAGED["at"],
                                         "by": STAGED["by"], "prepared": None})
        self.assertTrue(rec["detail"].startswith("the update run %s prepared, staged on every box — "
                                                 % STAGED["run"]), rec["detail"])
        self.assertEqual(self.rig.status()["newest"]["update"],
                         {"prepared": None, "staged": STAGED["at"], "live": None})
        # Box a held to the system part 2 read it staged, and back on it.
        self.assertEqual((rec["reboots"]["a"]["ok"], rec["reboots"]["a"]["want"]), (True, SYS_NEXT))
        # The wall's row: the part's own check passes, the part is built whole, and the update is
        # still staged — a run that ended before any of its boxes after msa2 offers it again.
        row = feed.compose(self.rig.state)["parts"][2]
        self.assertEqual((row["live"], row["why"]), (True, None))
        # main stays as part 2 left it: part 3 opens it at its last station, not reached here.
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

        def claiming(state, **kw):
            fd, holder = claim(state, **kw)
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

    # -- the backup box, and the snapshots ------------------------------------------------

    def test_a_backup_box_that_does_not_answer_ends_the_run_with_nothing_stopped(self):
        self.rig.kopia(silent=True)
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual(rec["outcome"], "not live")
        self.assertRegex(rec["why"][0], r"^the backup box: did not answer in \d+ s, asked \d+ times: ERROR "
                                        r"error connecting to API server: .* — nothing was stopped$")
        box = rec["backup"]["box"]
        self.assertEqual(box["answered"], False)
        self.assertGreaterEqual(box["tries"], 2)
        self.assertEqual(len(self.rig.kopia_calls()), box["tries"])
        # Nothing was started: not the stop, not a job — the services run as they did.
        self.assertEqual([c for c in self.rig.calls() if c[:1] == ["start"]], [])
        self.assertEqual([self.rig.units()[u] for u in UP + KEEP_UP], ["active"] * 5)
        self.assertEqual((self.rig.walk()["stop"]["st"], self.rig.walk()["stop"]["failed"]),
                         ("bad", "backup box silent"))
        self.assertEqual((self.rig.walk()["backup"]["st"], rec["stop"]["began"]), ("wait", None))
        self.assertIn(" — the backup box did not answer in ", rec["detail"])
        self.assertTrue(rec["detail"].endswith("; nothing was stopped, and nothing is started again"),
                        rec["detail"])
        p = self.rig.back(SERVICE_RESULT="success", EXIT_CODE="exited", EXIT_STATUS="0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("never reached its stop — nothing to start", p.stdout)

    def test_a_backup_box_that_answers_after_a_blip_is_waited_for_as_the_jobs_wait(self):
        self.rig.kopia(silent_times=2)
        p = self.rig.start(env={"PRESS_BACKUP_ASK_S": "10"})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], rec["why"], rec["backup"]["box"]["answered"],
                          rec["backup"]["box"]["tries"]), ("not live", rec["why"], True, 3))
        self.assertRegex(rec["why"][0], B_UNREAD)

    def test_ntfys_job_goes_first_and_alone_and_the_rest_one_every_spacing_side_by_side(self):
        # What the test reads while a job runs is held until it has read it — ntfy's window, and
        # craig's job until gitlab's runs beside it — never timed: a window 0.4 s long reddened
        # part 2's gate on a loaded nixci ([[press-test-ntfy-window-race]]).
        self.rig.jobs(ntfy=dict(window=[KEEP_UP[1]], held=True), craig=dict(held=True),
                      gitlab=dict(took_s=0.2))
        proc = self.rig.spawn(env={"PRESS_BACKUP_SPACING_S": "0.5"})
        self.addCleanup(proc.kill)
        for job in ("ntfy", "craig"):
            self.addCleanup(self.rig.let_go, job)
        # While its window is open the pager is down, and the band says whose window it is: read
        # once the job has said it began, its window open, and before it is let go.
        self.rig.until(lambda: "ntfy" in self.rig.noted("began"))
        self.assertEqual(self.rig.units()[KEEP_UP[1]], "inactive")
        self.rig.until(lambda: (self.rig.status().get("walk") or {}).get("acts", [{}, {}])[1].get("doing")
                       == "ntfy's own window")
        self.rig.let_go("ntfy")
        self.rig.until(lambda: "gitlab" in self.rig.noted("began"))
        self.rig.let_go("craig")
        proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0)
        began = {job: t for what, job, t in self.rig.job_log() if what == "began"}
        ended = {job: t for what, job, t in self.rig.job_log() if what == "ended"}
        self.assertLess(ended["ntfy"], began["craig"])
        # One every half second, as the station starts them: read from when it forked each job's
        # client, which no load brings closer — within the kernel's tick.
        asked = self.rig.asked()
        self.assertGreaterEqual(asked["gitlab"] - asked["craig"], 0.5 - 1 / os.sysconf("SC_CLK_TCK"))
        self.assertLess(began["gitlab"], ended["craig"])
        self.assertEqual(sorted(began), sorted(JOBS_FIRST + JOBS_REST))
        self.assertEqual(self.rig.units()[KEEP_UP[1]], "active")
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], rec["backup"]["ok"]), ("not live", True))
        self.assertGreaterEqual(rec["backup"]["jobs"]["craig"]["took_s"], 0)

    def test_a_job_that_fails_is_a_red_light_and_the_run_ends_before_any_reboot(self):
        self.rig.jobs(craig=dict(fails=True))
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], rec["why"]),
                         ("not live", ["the snapshots: failed: kopia-backup-craig.service"]))
        acts = self.rig.walk()
        self.assertEqual((acts["backup"]["st"], acts["backup"]["failed"], acts["backup"]["k"]),
                         ("bad", "1 failed: craig", 2))
        self.assertTrue(all(act["st"] == "wait" for sid, act in acts.items() if sid.startswith("reboot-")))
        craig, gitlab = rec["backup"]["jobs"]["craig"], rec["backup"]["jobs"]["gitlab"]
        self.assertEqual((craig["ok"], craig["exit"], gitlab["ok"]), (False, 1, True))
        self.assertTrue(craig["reason"].startswith("its start returned 1: Job for kopia-backup-craig.service "
                                                   "failed"), craig["reason"])
        self.assertIn("— journalctl -u kopia-backup-craig.service", craig["reason"])
        self.assertIn("; the snapshots went wrong: failed: kopia-backup-craig.service; its unit's stop step "
                      "starts the services again once no snapshot runs", rec["detail"])
        # A red light, and no hold: no reboot went out, and the row offers part 3 again once
        # mended (Daniel, D3 of #54; WHERE A RUN HOLDS).
        self.assertIsNone(feed.read_stands(feed.stands_path(self.rig.state)).get("hold"))
        p = self.rig.back(SERVICE_RESULT="success", EXIT_CODE="exited", EXIT_STATUS="0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([self.rig.units()[u] for u in UP], ["active"] * 3)

    def test_a_job_systemd_does_not_know_is_failed_by_name(self):
        self.rig.jobs(gitlab=dict(not_found=True))
        self.rig.start()
        rec = self.rig.record()
        self.assertEqual(self.rig.walk()["backup"]["failed"], "1 failed: gitlab")
        self.assertIn("its start returned 5: Failed to start kopia-backup-gitlab.service: Unit "
                      "kopia-backup-gitlab.service not found.", rec["backup"]["jobs"]["gitlab"]["reason"])

    def test_a_job_that_ends_well_without_a_stamp_newer_than_its_start_is_not_taken(self):
        old = time.time() - 86400
        stale = os.path.join(self.rig.stamps, "gitlab")
        open(stale, "w").close()
        os.utime(stale, (old, old))
        self.rig.jobs(craig=dict(no_stamp=True), gitlab=dict(no_stamp=True))
        self.rig.start()
        rec = self.rig.record()
        self.assertEqual(rec["why"], ["the snapshots: ended well and wrote no stamp after its start: craig, gitlab"])
        self.assertEqual(self.rig.walk()["backup"]["failed"], "2 unstamped: craig, gitlab")
        jobs = rec["backup"]["jobs"]
        self.assertTrue(jobs["craig"]["reason"].endswith("it has none"), jobs["craig"]["reason"])
        self.assertIn("the last is from ", jobs["gitlab"]["reason"])
        self.assertEqual((jobs["craig"]["exit"], jobs["craig"]["ok"]), (0, False))

    def test_a_job_past_the_snapshots_bound_goes_on_in_systemd_and_its_stop_step_waits_for_it(self):
        self.rig.jobs(gitlab=dict(took_s=3))
        p = self.rig.start(env={"PRESS_BACKUP_BOUND_S": "1"})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertRegex(rec["why"][0], r"^the snapshots: still running \d+ s after the station began, its "
                                        r"bound — they go on in systemd: kopia-backup-gitlab.service$")
        self.assertEqual(self.rig.walk()["backup"]["failed"], "no end in 1 s: gitlab")
        self.assertEqual(self.rig.units()[JOB_UNITS[2]], "activating")
        # Its stop step waits for the job before it starts a service (D4 of #54).
        p = self.rig.back(SERVICE_RESULT="success", EXIT_CODE="exited", EXIT_STATUS="0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        back = self.rig.record()["start_back"]
        self.assertGreaterEqual(back["snapshots_waited_s"], 1)
        self.assertEqual((back["snapshots_running"], back["back"], back["not_back"]), ([], 3, []))
        self.assertEqual(self.rig.overlaps(), [])
        self.assertEqual(self.rig.units()[JOB_UNITS[2]], "inactive")

    def test_a_service_that_came_back_during_the_snapshots_is_named_and_the_station_is_bad(self):
        cases = [(UP[0], "manamesh-pod-gitlab.service", "1 came back: gitlab"),
                 (DOWN[0], "manamesh-pod-minecraft.service", "1 came back: minecraft")]
        for unit, named, brief in cases:
            with self.subTest(unit=unit):
                rig = self.fresh_rig()
                rig.jobs(craig=dict(restarts=[unit]))
                rig.start()
                rec = rig.record()
                self.assertEqual(rec["why"], ["the snapshots: up again after the stop, and would run "
                                              "through the reboots: %s" % named])
                self.assertEqual(rig.walk()["backup"]["failed"], brief)
                self.assertEqual(rec["backup"]["after"]["came_back"], [unit])

    def test_a_unit_the_stop_keeps_up_that_is_down_after_the_snapshots_is_named(self):
        self.rig.jobs(ntfy=dict(window=[KEEP_UP[1]], window_stays_down=True))
        self.rig.start()
        rec = self.rig.record()
        self.assertEqual(rec["why"], ["the snapshots: kept up and not active after the snapshots: "
                                      "container@ntfy.service"])
        self.assertEqual(self.rig.walk()["backup"]["failed"], "1 kept up, down: ntfy")

    def test_whether_the_services_stayed_off_unread_is_never_taken_for_off(self):
        # The stop's own read of what it keeps up is asked first and answers; the station's read
        # after the snapshots asks for the stop's units too, and gets no answer.
        live = load_live()
        real, asked = live.unit_states, []

        def states(units):
            asked.append(list(units))
            return None if len(asked) > 1 else real(units)

        fds, claim = [], feed.claim

        def claiming(state, **kw):
            fd, holder = claim(state, **kw)
            fds.append(fd)
            return fd, holder

        with mock.patch.object(live, "unit_states", side_effect=states), \
                mock.patch.object(feed, "claim", side_effect=claiming):
            code, said = part1.in_process(self.rig.env, live.main, ["--roster", self.rig.roster_file])
        for fd in fds:
            os.close(fd)
        self.assertEqual(code, 0, said)
        rec = self.rig.record()
        self.assertEqual(rec["why"], ["the snapshots: whether the services stayed off, and the units the "
                                      "stop keeps up stayed up, was not read"])
        self.assertEqual((self.rig.walk()["backup"]["failed"], rec["backup"]["after"]),
                         ("services unread", None))

    def test_the_jobs_left_to_their_own_box_are_named_and_never_started(self):
        self.rig.start()
        rec = self.rig.record()
        self.assertEqual(rec["backup"]["left"], JOBS_LEFT)
        self.assertNotIn("forge", rec["backup"]["jobs"])
        self.assertNotIn(["start", "--wait", "--", JOB_FMT % "forge"], self.rig.calls())

    # -- the reboots --------------------------------------------------------------------------

    def assert_hold(self, rig, where, rec, why_starts, dark=False, main="open"):
        """The hold a run left where the press stands (live.py, WHERE A RUN HOLDS): where, since
        the run's end, why in the station's own words — saying the services stay dark where a box
        before the press's own is not back — the lift, the run as it ended, and `main` as it
        stood: a run by hand never closed it, and a hold of part 3's does not."""
        stands = feed.read_stands(feed.stands_path(rig.state))
        hold = stands["hold"]
        self.assertIsNotNone(hold, stands)
        self.assertEqual((hold["box"], hold["at"], hold["lift"]), (where, rec["ended"], LIFT))
        self.assertTrue(hold["why"].startswith(why_starts), hold["why"])
        self.assertEqual(hold["why"].endswith(DARK), dark, hold["why"])
        run = hold["run"]
        self.assertEqual((run["part"], run["id"], run["outcome"], run["ok"]), (3, rec["id"], "held", False))
        # A key that is missing is the quiet answer (feed.py, WHERE THE PRESS STANDS).
        self.assertEqual(stands.get("main", "open"), main)
        # While it stands part 3's start is refused in its words, and writes nothing.
        before = rig.runs()
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("refused: the press is held at %s — " % where, p.stdout)
        self.assertEqual(rig.runs(), before)
        return hold

    def ended_at_a(self, brief, why_starts, sent=True, rig=None, held=False, dark=False):
        """A run that ended at box a's reboot: the station bad with `brief`, the boxes after it
        waiting, and its why — `not live` where no reboot went out, `held` once one did, with its
        hold (`assert_hold`) — and whether a reboot was sent at all."""
        rig = rig or self.rig
        rec = rig.record()
        acts = rig.walk()
        self.assertEqual((rec["outcome"], acts["reboot-a"]["st"], acts["reboot-a"]["failed"]),
                         ("held" if held else "not live", "bad", brief))
        self.assertTrue(all(act["st"] == "wait" for sid, act in acts.items()
                            if sid not in ("stop", "backup", "reboot-a")), acts)
        self.assertEqual(len(rec["why"]), 1, rec["why"])
        self.assertTrue(rec["why"][0].startswith("the reboots: a: " + why_starts), rec["why"])
        self.assertIn("its unit's stop step starts the services again once every box it sent a "
                      "reboot is back", rec["detail"])
        self.assertEqual("reboot a" in rig.lane_log(), sent, rig.lane_log())
        self.assertEqual(rec["reboots"]["a"]["ok"], False)
        if held:
            self.assertIn("; held at a — a hand lifts it on msa2: %s" % LIFT, rec["detail"])
            self.assert_hold(rig, "a", rec, why_starts, dark=dark)
        else:
            self.assertIsNone(feed.read_stands(feed.stands_path(rig.state)).get("hold"))
        return rec

    # -- the estate first (live.py, THE ESTATE FIRST) ------------------------------------

    def assert_nothing_touched(self, rig, rec, failed):
        """A run that ended at the estate, before any box was asked: nothing started, no box and
        no backup box asked, every service up as it was, the stop's station red in `failed` —
        and its stop step finds nothing to start."""
        self.assertEqual(rec["outcome"], "not live")
        self.assertEqual([c for c in rig.calls() if c[:1] == ["start"]], [])
        self.assertEqual([rig.units()[u] for u in UP + KEEP_UP], ["active"] * 5)
        self.assertEqual((rig.lane_log(), rig.kopia_calls(), rec["ready"], rec["backup"]["box"],
                          rec["stop"]["began"]), ([], [], None, None, None))
        acts = rig.walk()
        self.assertEqual((acts["stop"]["st"], acts["stop"]["failed"], acts["backup"]["st"]),
                         ("bad", failed, "wait"))
        self.assertTrue(rec["detail"].endswith("; nothing was stopped, and nothing is started again"),
                        rec["detail"])
        self.assertIsNone(feed.read_stands(feed.stands_path(rig.state)).get("hold"))
        p = rig.back(SERVICE_RESULT="success", EXIT_CODE="exited", EXIT_STATUS="0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("never reached its stop — nothing to start", p.stdout)

    def test_a_start_on_a_red_estate_waits_and_ends_at_its_bound_with_nothing_touched_by_name(self):
        row = test_estate.row
        cases = [
            ("a red row", [[row("services_hub", True), row("hosts_nixci", False)]],
             "the estate: still red 1 s after the run began to ask: hosts_nixci — nothing was stopped",
             "still red at 1 s — hosts_nixci"),
            ("two, NetBird's and msa2's disk among them",
             [[row("mesh_netbird-nas", False), row("hosts_msa2", True, False), row("services_hub", True)]],
             "the estate: still red 1 s after the run began to ask: hosts_msa2, mesh_netbird-nas — nothing "
             "was stopped", "still red at 1 s — hosts_msa2, mesh_netbird-nas"),
            ("a reboot debt of a box it does not reboot", [[row("reboot_nixci", False)]],
             "the estate: still red 1 s after the run began to ask: reboot_nixci — nothing was stopped",
             "still red at 1 s — reboot_nixci"),
            ("Gatus away", [502],
             "the estate: Gatus was not read 1 s after the run began to ask: Gatus answered HTTP 502 — "
             "nothing was stopped", "Gatus unread"),
        ]
        for what, answers, why, failed in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                rig.gatus.answer(*answers)
                p = rig.start(env={"PRESS_ESTATE_FIRST_S": "1"})
                # A run that declines to go on is no fault of its unit, and pages nothing.
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                rec = rig.record()
                self.assertEqual(rec["why"], [why])
                first = rec["estate"]
                self.assertEqual((first["ok"], first["bound_s"], first["reason"]),
                                 (False, 1, why[len("the estate: "):-len(" — nothing was stopped")]))
                self.assertGreater(first["asks"], 1)
                self.assertEqual(first["excused"], ["reboot_a", "reboot_b", "reboot_c", "services_press-prepare"])
                self.assertIn(" — the estate: %s; nothing was stopped" % first["reason"], rec["detail"])
                self.assert_nothing_touched(rig, rec, failed)

    def test_a_red_that_clears_within_the_wait_lets_the_run_go_on_and_the_band_says_it_meanwhile(self):
        rig = self.rig
        row = test_estate.row
        rig.gatus.answer([row("services_hub", True), row("hosts_nixci", False)])
        proc = rig.spawn(env={"PRESS_ESTATE_FIRST_S": "60"})
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        # The record is written when the band's words change: at the first red.
        rig.until(lambda: (rig.peek().get("estate") or {}).get("asks", 0) >= 1)
        self.assertEqual(rig.walk()["stop"]["doing"], "1 row red — hosts_nixci")
        self.assertEqual(feed.held(rig.state)[0], True)
        # Meanwhile nothing is asked and nothing is started.
        self.assertEqual((rig.lane_log(), rig.kopia_calls()), ([], []))
        self.assertEqual([c for c in rig.calls() if c[:1] == ["start"]], [])
        rig.gatus.answer([row("services_hub", True), row("hosts_nixci", True)])
        proc.communicate(timeout=60)
        rec = rig.record()
        first = rec["estate"]
        self.assertEqual((first["ok"], first["verdict"], first["reason"]), (True, "green", None))
        self.assertGreaterEqual(first["asks"], 2)
        # Then every box was asked, the backup box, and the stop: the run went on as any run does.
        self.assertEqual(rig.lane_log()[:3], ["a", "b", "c"])
        self.assertTrue(rec["backup"]["box"]["answered"])
        self.assertTrue(rec["stop"]["ok"], rec["stop"])

    def test_the_debt_of_every_box_it_reboots_and_part_1s_row_are_not_waited_on(self):
        row = test_estate.row
        self.rig.gatus.answer([row("reboot_a", False), row("reboot_b", False), row("reboot_c", False),
                               row("services_press-prepare", False), row("services_hub", True)])
        p = self.rig.start(env={"PRESS_ESTATE_FIRST_S": "60"})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual((rec["estate"]["ok"], rec["estate"]["asks"]), (True, 1))
        self.assertTrue(rec["stop"]["ok"], rec["stop"])

    def test_an_update_whose_record_cannot_be_read_ends_the_run_before_the_estate_is_asked(self):
        rig = self.rig
        rig.gatus.answer(502)
        rig.stands(staged=dict(STAGED), main="closed")
        p = rig.start(env={"PRESS_ESTATE_FIRST_S": "60"})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["estate"], rig.gatus.asks), ("not live", None, 0))
        self.assertTrue(rec["why"][0].startswith("the staged update: "), rec["why"])

    def test_every_box_is_asked_before_anything_stops_and_one_unread_ends_the_run_there(self):
        # Daniel, D3 of #57: a box not ready ends the run with nothing stopped, as a backup box
        # that does not answer does — every box asked, not the first alone.
        self.rig.lane("a", before=None, after=[AFTER])
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual(rec["outcome"], "not live")
        self.assertEqual(len(rec["why"]), 1, rec["why"])
        self.assertTrue(rec["why"][0].startswith("the boxes: a: it was not read, asked 8 times: its "
                                                 "lane ended 255"), rec["why"])
        self.assertTrue(rec["why"][0].endswith("; nothing was stopped"), rec["why"])
        self.assertIn("nothing was stopped, and nothing is started again", rec["detail"])
        self.assertNotIn("lift --anyway", rec["detail"])
        # Every box the run reboots, in the roster's order — box c, after the press's own, too.
        self.assertEqual(self.rig.lane_log(), ["a"] * 8 + ["b", "c"])
        self.assertEqual((rec["ready"]["a"]["ok"], rec["ready"]["a"]["said"], rec["ready"]["b"]["ok"],
                          rec["ready"]["c"]["ok"]), (False, None, True, True))
        self.assertEqual(rec["ready"]["b"]["said"]["boot_id"], "own-1")
        acts = self.rig.walk()
        self.assertEqual((acts["stop"]["st"], acts["stop"]["failed"]), ("bad", "a: unread"))
        self.assertTrue(all(act["st"] == "wait" for sid, act in acts.items() if sid != "stop"), acts)
        # Nothing stopped: the stop never started, the backup box was never asked, and no hold.
        self.assertEqual((self.rig.calls(), self.rig.kopia_calls(), rec["reboots"]), ([], [], {}))
        self.assertIsNone(feed.read_stands(feed.stands_path(self.rig.state)).get("hold"))
        p = self.rig.back()
        self.assertEqual((p.returncode, self.rig.starts()), (0, []), p.stdout)

    def test_a_box_not_ready_before_anything_stops_is_named_and_one_off_the_update_names_the_lift(self):
        on_top = ("an update that landed after a lift sits on top of it: %s --anyway takes the stage "
                  "out, and part 2 stages the next" % LIFT)
        cases = [
            ("its pool degraded", said("boot-1", pool="DEGRADED"), False, "a: pool DEGRADED",
             "the boxes: a: its pool is DEGRADED before its reboot; nothing was stopped", False),
            ("no word of its pool", BEFORE.replace("pool=ONLINE\n", ""), False, "a: unread on the box",
             "the boxes: a: it said nothing of its pool; nothing was stopped", False),
            ("a state file unread, with an update staged", said("boot-1", staged="unread"), True,
             "a: unread on the box", "the boxes: a: its `staged` was not read on the box; nothing "
             "was stopped", False),
            ("staged, and booting another system next",
             said("boot-1", profile=SYS_OTHER, staged=UPDATE_COMMIT, staged_top=SYS_NEXT), True,
             "a: boots another system", "the boxes: a does not stand on the staged update — it staged ",
             True),
            ("an update that landed after a lift, on top of the staged one", said("boot-1"), True,
             "a: not staged", "the boxes: a does not stand on the staged update — it runs aaaaaaaaaaaa",
             True),
        ]
        for what, before, staged, brief, why, off in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                if staged:
                    rig.staged_update()
                rig.lane("a", before=before, after=[AFTER])
                p = rig.start()
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                rec = rig.record()
                self.assertEqual(rec["outcome"], "not live")
                self.assertTrue(rec["why"][0].startswith(why), rec["why"])
                self.assertTrue(rec["why"][0].endswith("; nothing was stopped"), rec["why"])
                self.assertEqual(rec["why"][1:], [on_top] if off else [])
                self.assertEqual(rec["detail"].endswith(". " + on_top[:1].upper() + on_top[1:]), off,
                                 rec["detail"])
                self.assertEqual((rig.walk()["stop"]["st"], rig.walk()["stop"]["failed"]), ("bad", brief))
                self.assertEqual((rig.calls(), rig.kopia_calls(), rig.rebooted()), ([], [], False))
                self.assertIsNone(feed.read_stands(feed.stands_path(rig.state)).get("hold"))

    def test_a_box_that_cannot_be_read_at_its_own_station_is_not_rebooted(self):
        # Ready at the run's first ask, away when its station asks again before the send.
        self.rig.lane("a", before=[BEFORE, "!away\n"], after=[AFTER])
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.ended_at_a("unread — not rebooted", "it was not read before its reboot, asked 8 "
                              "times: its lane ended 255", sent=False)
        self.assertEqual(self.rig.lane_log(), ["a", "b", "c"] + ["a"] * 8)
        self.assertEqual((rec["reboots"]["a"]["asked"], rec["reboots"]["a"]["before"]), (None, None))
        # Nothing was sent, so its stop step waits for nothing and starts the services again.
        p = self.rig.back()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.rig.starts(), [["start", "--"] + UP])
        self.assertEqual(self.rig.record()["start_back"]["boxes_waited_s"], 0)

    def test_a_box_that_would_not_boot_what_it_is_to_or_whose_pool_is_not_online_is_not_rebooted(self):
        # Each ready at the run's first ask, and not when its station asks again before the send:
        # nothing went out, so nothing holds (WHERE A RUN HOLDS).
        ready = said("boot-1", staged=UPDATE_COMMIT, staged_top=SYS_NEXT)
        cases = [
            ("its pool degraded", dict(before=[BEFORE, said("boot-1", pool="DEGRADED")]), False,
             "pool DEGRADED", "its pool is DEGRADED before its reboot — it was not rebooted"),
            ("no word of its pool", dict(before=[BEFORE, BEFORE.replace("pool=ONLINE\n", "")]), False,
             "unread on the box", "it said nothing of its pool — it was not rebooted"),
            ("a state file unread, with an update staged", dict(before=[ready, said("boot-1", staged="unread")]),
             True, "unread on the box", "its `staged` was not read on the box — it was not rebooted"),
            ("staged, and booting another system next",
             dict(before=[ready, said("boot-1", profile=SYS_OTHER, staged=UPDATE_COMMIT, staged_top=SYS_NEXT)]),
             True, "boots another system", "it does not stand staged on the update: it staged "),
            ("the update not staged on it", dict(before=[ready, said("boot-1")]), True, "not staged",
             "it does not stand staged on the update: it runs aaaaaaaaaaaa"),
            # What its own reboot unit and its system say (A BOX'S OWN WAY DOWN).
            ("a lane that says nothing of its own reboot unit",
             dict(before=[BEFORE, "".join(line for line in BEFORE.splitlines(True)
                                          if not line.startswith(("reboot_unit", "system_state")))]),
             False, "unread on the box", "its lane says nothing of its own reboot unit (no reboot_unit, "
             "reboot_unit_state, reboot_unit_result, reboot_unit_run, reboot_unit_said, system_state): "
             "its estate-lib is older than part 3's reading — it was not rebooted"),
            ("its own reboot unit at work already",
             dict(before=[by_unit(), by_unit(state="activating", run=RUN_EARLIER, line=DRAINING)]), False,
             "its own reboot at work", "its own reboot unit, box-reboot.service, is at work already: «%s» "
             "— a reboot sent now would join that run — it was not rebooted" % DRAINING),
            ("its own reboot unit a name systemd does not know",
             dict(before=[by_unit(), by_unit(state="not-found", result="")]), False,
             "its own reboot not-found", "its own reboot unit, box-reboot.service, is not-found: systemd "
             "would not run it — it was not rebooted"),
            ("what its own reboot unit does unread", dict(before=[by_unit(), by_unit(state="unread", result="")]),
             False, "unread on the box", "what its own reboot unit, box-reboot.service, is doing was not "
             "read — it was not rebooted"),
            ("on its way down already", dict(before=[BEFORE, said("boot-1", system_state="stopping")]), False,
             "going down already", "it is on its way down already — it was not rebooted"),
        ]
        for what, lane, staged, brief, why in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                if staged:
                    rig.staged_update()
                rig.lane("a", after=[AFTER], **lane)
                p = rig.start()
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                rec = self.ended_at_a(brief, why, sent=False, rig=rig)
                self.assertIsNone(rec["reboots"]["a"]["asked"])
                self.assertFalse(rig.rebooted())
                p = rig.back()
                self.assertEqual((p.returncode, rig.starts()), (0, [["start", "--"] + UP]), p.stdout)

    def test_a_reboot_the_box_refuses_is_named_and_waited_for_by_nobody(self):
        cases = [
            ("the lane refuses the word", "!exit 2\nreboot-lane: rejected request 'reboot'\n",
             "exit 2: reboot-lane: rejected request 'reboot'"),
            ("sudo refuses the start", "!exit 1\nSorry, user reboottrigger is not allowed to execute "
             "'/run/current-system/sw/bin/systemctl start --no-block x.service' as root.\n",
             "exit 1: Sorry, user reboottrigger is not allowed to execute"),
        ]
        for what, script, said_ in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                rig.lane("a", before=BEFORE, after=[AFTER], reboot=script)
                p = rig.start()
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                rec = self.ended_at_a("reboot refused", "its lane refused the reboot, " + said_, rig=rig)
                self.assertEqual((rec["reboots"]["a"]["taken"], rig.rebooted()), (False, False))
                self.assertEqual(rig.lane_log(), ["a", "b", "c", "a", "reboot a"])
                # A refused reboot took nothing down: the stop step asks no box, and starts.
                p = rig.back()
                self.assertEqual((p.returncode, rig.starts()), (0, [["start", "--"] + UP]), p.stdout)
                self.assertEqual(rig.lane_log(), ["a", "b", "c", "a", "reboot a"])

    def test_a_reboot_whose_send_drops_is_read_back_by_the_boxs_boot(self):
        self.rig.lane("a", before=BEFORE, after=["!away\n", "!away\n", AFTER], reboot="!dropped\n")
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        boot = self.rig.record()["reboots"]["a"]
        self.assertEqual((boot["ok"], boot["exit"], boot["taken"]), (True, 255, None))
        self.assertIsNotNone(boot["away"])
        self.assertEqual(self.rig.walk()["reboot-a"]["st"], "done")
        self.assertEqual([line for line in self.rig.lane_log() if line not in ("b", "c")],
                         ["a", "a", "reboot a", "a.after", "a.after", "a.after"])

    def test_a_box_that_never_goes_down_is_named_at_the_bound_and_is_up_for_the_services(self):
        # The send ends 255 with nothing taken: the box answers from its boot of before throughout.
        self.rig.lane("a", before=BEFORE, after=[AFTER], reboot="!away\n")
        t0 = time.monotonic()
        p = self.rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertGreaterEqual(time.monotonic() - t0, 2)
        rec = self.ended_at_a("never went down", "it still answered from its boot of before 2 s after "
                              "its reboot was sent", held=True)
        self.assertEqual((rec["reboots"]["a"]["exit"], rec["reboots"]["a"]["taken"]), (255, None))
        # Its stop step: past the bound, the box still answers from its boot of before — it never
        # went down, and is up: the services start.
        p = self.rig.back()
        self.assertEqual((p.returncode, self.rig.starts()), (0, [["start", "--"] + UP]), p.stdout)
        self.assertEqual(self.rig.record()["start_back"]["boxes_away"], [])

    def test_a_box_that_does_not_come_back_keeps_msa2s_services_dark(self):
        # Daniel, D1 of #55: «Services on msa2 stay dark if nas is down.»
        self.rig.lane("a", before=BEFORE, after=["!away\n"])
        p = self.rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the press is held at a — it did not answer from a new boot within 2 s", p.stdout)
        rec = self.ended_at_a("not back in 2 s", "it did not answer from a new boot within 2 s of its "
                              "reboot: its lane ended 255", held=True, dark=True)
        self.assertIsNotNone(rec["reboots"]["a"]["away"])
        p = self.rig.back(SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="1")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.rig.starts(), [])
        self.assertEqual([self.rig.units()[u] for u in UP], ["inactive"] * 3)
        back = self.rig.record()["start_back"]
        self.assertEqual((back["boxes_away"], back["asked"], back["back"]), (["a"], None, None))
        self.assertTrue(back["reason"].startswith("a not back "), back["reason"])
        self.assertIn("msa2's services stay dark while a: it does not answer", back["reason"])
        self.assertIn("· not started again: a not back", self.rig.record()["detail"])
        self.assertIn("a hand starts what the stop stopped once it is back", p.stdout)

    def test_a_box_that_boots_another_system_or_comes_back_degraded_is_named_at_once(self):
        cases = [
            ("another system", said("boot-2", booted=SYS_OTHER), "booted another system",
             "it booted ooooooooo"),
            ("its pool degraded", said("boot-2", booted=SYS_NEXT, pool="DEGRADED"), "pool DEGRADED",
             "it booted nnnnnnnn"),
        ]
        for what, after, brief, why in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                rig.lane("a", before=BEFORE, after=[after])
                t0 = time.monotonic()
                p = rig.start()
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                rec = self.ended_at_a(brief, why[:len("it booted ")], rig=rig, held=True)
                self.assertLess(time.monotonic() - t0, 30)
                self.assertEqual(rec["reboots"]["a"]["after"]["boot_id"], "boot-2")
                # Up, on whatever it booted, its pool there: msa2's services start against it.
                p = rig.back()
                self.assertEqual((p.returncode, rig.starts()), (0, [["start", "--"] + UP]), p.stdout)

    def test_a_pool_not_there_after_the_reboot_is_waited_for_and_keeps_the_services_dark(self):
        none = said("boot-2", booted=SYS_NEXT, pool="none")
        self.rig.lane("a", before=BEFORE, after=[none, none, AFTER])
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.rig.record()["reboots"]["a"]["ok"], True)
        rig = self.fresh_rig()
        rig.lane("a", before=BEFORE, after=[none])
        p = rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.ended_at_a("pool not there", "it booted nnnnnnnn", rig=rig, held=True, dark=True)
        p = rig.back()
        self.assertEqual((p.returncode, rig.starts()), (1, []), p.stdout)
        self.assertEqual(rig.record()["start_back"]["boxes_away"], ["a"])

    def test_after_a_holds_lift_part_3_walks_again_from_its_start_on_the_same_update(self):
        # Daniel, D3 of #52 («B»), built in #57: the lift opens main, takes the hold away and
        # leaves the stage — test_stage.py holds that write — and part 3 then walks the same
        # update again from its start: the stop, the snapshots and every box.
        rig = self.rig
        rig.staged_update()
        # a falls back at the first run's reboot, its staged system still its next boot; its
        # stop step finds it up; the second run asks it twice and reboots it onto what it staged.
        fell_back = said("boot-2", booted=SYS_OTHER, profile=SYS_NEXT, staged=UPDATE_COMMIT,
                         staged_top=SYS_NEXT)
        rig.lane("a", before=said("boot-1", staged=UPDATE_COMMIT, staged_top=SYS_NEXT),
                 after=[fell_back] * 4 + [said("boot-3", booted=SYS_NEXT, staged=UPDATE_COMMIT,
                                               staged_top=SYS_NEXT)])
        # b stands staged at each run's first ask, and is away at its own station.
        rig.lane("b", before=[B_STAGED, B_STAGED, "!away\n"])
        p = rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        first = rig.record()
        self.assertEqual((first["outcome"], rig.walk()["reboot-a"]["failed"]), ("held", "booted another system"))
        # main stays as part 2 closed it: the hold leaves it as it stands.
        self.assert_hold(rig, "a", first, "it booted ", main="closed")
        p = rig.back(SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="1")
        self.assertEqual((p.returncode, rig.starts()), (0, [["start", "--"] + UP]), p.stdout)
        # The lift's own write under a hold (stage.py, THE LIFT): main open, the hold gone, the
        # stage left — and part 3's check lets a start through on it.
        feed.write_stands(rig.state, main="open", hold=None)
        self.assertEqual(feed.live_check(rig.state)[0], None)
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        second = rig.record()
        self.assertNotEqual(second["id"], first["id"])
        self.assertEqual((second["update"], second["update"]["run"]), (first["update"], STAGED["run"]))
        acts = rig.walk()
        self.assertEqual((acts["stop"]["st"], acts["backup"]["st"], acts["reboot-a"]["st"]),
                         ("done", "done", "done"))
        self.assertEqual((second["reboots"]["a"]["ok"], second["reboots"]["a"]["want"],
                          second["reboots"]["a"]["after"]["boot_id"]), (True, SYS_NEXT, "boot-3"))
        self.assertEqual(second["outcome"], "not live")
        self.assertRegex(second["why"][0], B_UNREAD)
        stands = feed.read_stands(feed.stands_path(rig.state))
        self.assertEqual((stands["staged"], stands["main"], stands["hold"]), (dict(STAGED), "open", None))

    def test_a_hold_that_cannot_be_written_is_said_and_the_run_still_ends_held(self):
        rig = self.rig
        rig.lane("a", before=BEFORE, after=["!sleep 1\n" + said("boot-2", booted=SYS_OTHER)])
        proc = rig.spawn()
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        rig.until(lambda: ((rig.peek().get("reboots") or {}).get("a") or {}).get("asked") is not None)
        with open(feed.stands_path(rig.state), "w") as f:
            f.write("{not json")
        said_, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 1, said_)
        self.assertEqual(rig.record()["outcome"], "held")
        self.assertIn("the hold was not written into the press's entry", said_)
        self.assertIn("held at a — it booted ", said_)

    def test_a_run_killed_while_a_box_is_away_has_its_stop_step_wait_for_the_box(self):
        cases = [("the box comes back", ["!away\n"] * 8 + [AFTER], "10", 0),
                 ("the box stays away", ["!away\n"], "2", 1)]
        for what, after, bound, code in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                rig.lane("a", before=BEFORE, after=after)
                proc = rig.spawn(env={"PRESS_REBOOT_BOUND_S": bound})
                self.addCleanup(proc.kill)
                rig.until(lambda: ((rig.peek().get("reboots") or {}).get("a") or {}).get("away"))
                proc.kill()
                proc.communicate(timeout=30)
                self.assertEqual(rig.record()["outcome"], "running")
                p = rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL",
                             PRESS_REBOOT_BOUND_S=bound)
                self.assertEqual(p.returncode, code, p.stdout + p.stderr)
                rec = rig.record()
                self.assertEqual((rec["outcome"], rig.walk()["reboot-a"]["st"],
                                  rig.walk()["reboot-a"]["failed"]), ("died", "bad", "ended without a word"))
                if code == 0:
                    # Every answer the box gave on its way back was asked before the first start.
                    self.assertEqual(rig.lane_log().count("a.after"), len(after))
                    self.assertEqual(rig.starts(), [["start", "--"] + UP])
                    self.assertEqual(rec["start_back"]["boxes_away"], [])
                else:
                    self.assertEqual((rig.starts(), rec["start_back"]["boxes_away"]), ([], ["a"]))

    # -- a box's own way down (live.py, A BOX'S OWN WAY DOWN; boxes.py, `unit`) -------------

    def test_a_box_whose_own_reboot_unit_works_is_waited_for_past_the_reboots_bound(self):
        # Daniel, D1 of #64: «A». Its unit at work for 3 s, past the reboots' 2 s from the send:
        # waited for, its 2 s counting from the last ask that found it at work, then read back.
        working = "!sleep 0.5\n" + by_unit(state="activating", run=RUN_SENT, line=DRAINING)
        self.rig.lane("a", before=by_unit(), after=[working] * 6 + [
            by_unit(run=RUN_SENT, system_state="stopping"), "!away\n", AFTER])
        p = self.rig.start(env={"PRESS_REBOOT_UNIT_BOUND_S": "20"})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertRegex(rec["why"][0], B_UNREAD)
        one = rec["reboots"]["a"]
        self.assertEqual((one["ok"], one["reason"], one["before"]["reboot_unit"],
                          one["before"]["reboot_unit_run"]), (True, None, UNIT, ""))
        self.assertGreaterEqual(one["took_s"], 3)
        self.assertGreaterEqual(one["unit"]["worked_s"], 2)
        self.assertEqual((one["unit"]["seen"], one["unit"]["reboot_unit_run"]), ("going down", RUN_SENT))
        self.assertIn("a: back in", p.stdout)

    def test_a_box_whose_own_reboot_unit_fails_is_named_at_once_and_is_up_for_the_services(self):
        # Daniel, D1-A of #58 read at once: forgebee's failed snapshot leaves the box up, its unit
        # failed — the station names it in the unit's own words, and the run holds there.
        failed = by_unit(state="failed", result="exit-code", run=RUN_SENT, line=SNAPSHOT_FAILED)
        self.rig.lane("a", before=by_unit(), after=[
            by_unit(state="activating", run=RUN_SENT, line="box-reboot: waiting out a tick"), failed])
        t0 = time.monotonic()
        p = self.rig.start(env={"PRESS_REBOOT_BOUND_S": "60"})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertLess(time.monotonic() - t0, 30)
        rec = self.ended_at_a("its own reboot failed", "its own reboot unit, box-reboot.service, failed "
                              "(exit-code): «%s», and the box is not going down — it never went down"
                              % SNAPSHOT_FAILED, held=True)
        self.assertEqual((rec["reboots"]["a"]["unit"]["seen"], rec["reboots"]["a"]["unit"]["reboot_unit_said"]),
                         ("failed", SNAPSHOT_FAILED))
        # Its stop step, given the same 60 s from the send: it never went down, and will not — the
        # services start without waiting for them.
        p = self.rig.back(PRESS_REBOOT_BOUND_S="60")
        self.assertEqual((p.returncode, self.rig.starts()), (0, [["start", "--"] + UP]), p.stdout)
        back = self.rig.record()["start_back"]
        self.assertEqual(back["boxes_away"], [])
        self.assertLess(back["boxes_waited_s"], 30)

    def test_a_run_of_its_own_reboot_unit_from_before_the_send_is_not_this_sends(self):
        # Its unit failed in an earlier run (history, so it is sent its reboot) and no newer run
        # comes: never named a failure — the box never went down, by its 2 s.
        earlier = by_unit(state="failed", result="exit-code", run=RUN_EARLIER, line=SNAPSHOT_FAILED)
        self.rig.lane("a", before=earlier, after=[earlier])
        p = self.rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.ended_at_a("never went down", "it still answered from its boot of before 2 s after its "
                        "reboot was sent — its own reboot unit, box-reboot.service, has no run newer "
                        "than its reboot's send", held=True)

    def test_a_box_going_down_after_its_own_reboot_unit_failed_is_read_back_as_any(self):
        # A safe stop whose own stop failed still reaches its verb (modules/safe-stop.nix): a box
        # on its way down is never a failure, whatever its unit says.
        self.rig.lane("a", before=by_unit(), after=[
            by_unit(state="failed", result="timeout", run=RUN_SENT, system_state="stopping"),
            "!away\n", AFTER])
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        one = self.rig.record()["reboots"]["a"]
        self.assertEqual((one["ok"], one["unit"]["seen"]), (True, "going down"))

    def test_a_box_whose_own_reboot_unit_still_works_at_its_bound_is_named_and_keeps_the_services_dark(self):
        self.rig.lane("a", before=by_unit(), after=[by_unit(state="activating", run=RUN_SENT, line=DRAINING)])
        p = self.rig.start(env={"PRESS_REBOOT_UNIT_BOUND_S": "1"})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.ended_at_a("its own reboot past 1 s", "its own reboot unit, box-reboot.service, is at work: "
                        "«%s» 1 s after its reboot was sent — it never went down" % DRAINING,
                        held=True, dark=True)
        # Its stop step: past the reboots' bound it still answers from its boot of before, its unit
        # at work — it may yet go down, so msa2's services stay dark (D1 of #55).
        p = self.rig.back(SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="1")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.rig.starts(), [])
        back = self.rig.record()["start_back"]
        self.assertEqual(back["boxes_away"], ["a"])
        self.assertIn("msa2's services stay dark while a: its own reboot unit, box-reboot.service, is "
                      "at work", back["reason"])

    def test_a_run_killed_as_its_reboot_is_sent_has_its_stop_step_wait_while_the_box_is_on_its_old_boot(self):
        # The reboot is taken, and the box still answers from its boot of before for a while —
        # its safe stop under way: a box on its old boot is not up for msa2's services.
        after = [BEFORE, BEFORE, BEFORE, "!away\n", "!away\n", AFTER]
        self.rig.lane("a", before=BEFORE, after=after, reboot="!sleep 0.3\n")
        proc = self.rig.spawn(env={"PRESS_REBOOT_BOUND_S": "10"})
        self.addCleanup(proc.kill)
        self.rig.until(lambda: self.rig.rebooted())
        proc.kill()
        proc.communicate(timeout=30)
        p = self.rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL",
                          PRESS_REBOOT_BOUND_S="10")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        # Every answer of its way down and back was asked before a service started: none was
        # started while it answered from its boot of before.
        self.assertEqual(self.rig.lane_log().count("a.after"), len(after), self.rig.lane_log())
        self.assertEqual(self.rig.starts(), [["start", "--"] + UP])
        self.assertEqual(self.rig.record()["start_back"]["boxes_away"], [])

    def test_a_run_told_to_stop_while_a_box_is_away_ends_stopped_and_its_stop_step_waits(self):
        self.rig.lane("a", before=BEFORE, after=["!away\n"] * 6 + [AFTER])
        proc = self.rig.spawn(env={"PRESS_REBOOT_BOUND_S": "10"})
        self.addCleanup(proc.kill)
        self.rig.until(lambda: ((self.rig.peek().get("reboots") or {}).get("a") or {}).get("away"))
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1, out)
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], self.rig.walk()["reboot-a"]["st"]), ("stopped", "bad"))
        p = self.rig.back(SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="1",
                          PRESS_REBOOT_BOUND_S="10")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.rig.starts(), [["start", "--"] + UP])

    def test_a_stop_step_that_cannot_read_its_record_waits_for_every_box_before_the_presss_own(self):
        self.rig.lane("a", before=BEFORE, after=["!away\n"])
        self.rig.start()
        with open(os.path.join(self.rig.state, "runs-3", self.rig.runs()[-1], "record.json"), "w") as f:
            f.write("{not json")
        p = self.rig.back()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.rig.starts(), [])
        self.assertIn("a not back", p.stdout)

    def test_an_update_whose_record_names_no_system_for_a_box_ends_the_run_with_nothing_stopped(self):
        self.rig.stands(staged=dict(STAGED), main="closed")
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        self.assertEqual(rec["outcome"], "not live")
        self.assertTrue(rec["why"][0].startswith("the staged update: the record of run %s of part 2, "
                                                 "which staged the update, was not read" % STAGED["by"]),
                        rec["why"])
        self.assertEqual((self.rig.calls(), self.rig.kopia_calls(), self.rig.lane_log()), ([], [], []))
        p = self.rig.back()
        self.assertEqual((p.returncode, self.rig.starts()), (0, []), p.stdout)
        self.assertIn("never reached its stop", p.stdout)

    # -- the press's own reboot, the carry-on and the estate turning green (#56) -------------

    def parked(self, rig=None, **env):
        """A run that sent box b, the press's own, its reboot and was then ended by the box's
        shutdown's stop, as systemd ends it: (its record, what it said). The box is still on its
        boot of before, going down."""
        rig = rig or self.rig
        if not rig.own_walked:
            rig.own()
        proc = rig.spawn(env=dict({"PRESS_REBOOT_BOUND_S": "60"}, **env))
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        rig.until(rig.own_sent)
        rig.system("stopping")
        rig.until(lambda: ((rig.peek().get("reboots") or {}).get("b") or {}).get("away") is not None)
        proc.send_signal(signal.SIGTERM)
        said_, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, said_)
        return rig.record(), said_

    def service_starts(self, rig=None):
        """Every start of a service the stop stopped: the stop step's `start -- …`."""
        return [call for call in (rig or self.rig).starts() if call[1:2] == ["--"]]

    def test_a_whole_run_reboots_every_box_in_order_and_ends_live_with_main_open(self):
        rig = self.rig
        rec, said_ = self.parked()
        # On its way down: the run is in flight still, waiting to be carried on.
        self.assertIn("b goes down by part 3's own reboot (SIGTERM) — its boot starts the services, "
                      "and the run carries on after it", said_)
        self.assertEqual((rec["outcome"], rec["ended"], rec["start_back"]), ("running", None, None))
        carry = rig.carry()
        self.assertEqual(rec["parked"], {key: carry[key] for key in feed.CARRY_KEYS})
        self.assertEqual((carry["run"], carry["box"], carry["boot_id"]), (rec["id"], "b", "own-1"))
        boot = rec["reboots"]["b"]
        self.assertEqual((boot["own"], boot["ok"], boot["exit"], boot["taken"], boot["want"]),
                         (True, None, 0, True, SYS_B_NEXT))
        self.assertEqual(boot["asked"], carry["since"])
        acts = rig.walk()
        self.assertEqual((acts["reboot-b"]["st"], acts["reboot-b"]["doing"], acts["reboot-b"]["blind"]),
                         ("on", "safe stop and reboot", True))
        self.assertTrue(all(acts[sid]["st"] == "wait" for sid in ("green", "reboot-c", "open")), acts)
        self.assertRegex(rec["detail"], r"the reboots: a back in \d+ s; b goes down by part 3's own "
                                        r"reboot, and the run carries on after its boot$")
        self.assertEqual([call for call in rig.starts() if call[:2] == ["start", "--no-block"]],
                         [["start", "--no-block", "--", OWN_UNIT]])
        # Nothing holds the kernel's lock, and part 3 runs all the same: the wall shows it in
        # flight, and every other start is turned away.
        entry = feed.compose(rig.state)
        self.assertEqual((entry["run"]["part"], entry["run"]["outcome"], entry["run"]["point"]),
                         (3, "running", "reboot-b"))
        self.assertEqual([part["why"] for part in entry["parts"]], ["part 3 is running"] * 3)
        fd, holder = feed.claim(rig.state)
        self.assertEqual((fd, feed.part_of(holder)), (None, 3))
        # The shutdown's stop step: the box is going down, nothing is started, the run is left
        # waiting — never `died`.
        p = rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="TERM")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("rebooted b, which is going down — its boot starts the services", p.stdout)
        self.assertEqual(self.service_starts(), [])
        self.assertEqual((rig.record()["outcome"], rig.record()["start_back"]), ("running", None))
        # The boot: the box answers from a new boot, and its trigger starts part 3's unit once.
        rig.boot()
        p = rig.after_boot()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("b is back from part 3's own reboot of run %s — %s started" % (rec["id"], LIVE_UNIT),
                      p.stdout)
        self.assertEqual([call for call in rig.starts() if call[:2] == ["start", "--no-block"]][-1],
                         ["start", "--no-block", "--", LIVE_UNIT])
        # The unit carries the same run on: b back on the system it was to boot, the estate green,
        # then box c, after the press's own — its beat first, as the wall's box — and `main`.
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(rig.runs(), [rec["id"]])
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"], rec["parked"]), ("live", [], None))
        self.assertEqual((rec["carried"]["boot_id"], rec["carried"]["since"]), ("own-2", carry["since"]))
        boot = rec["reboots"]["b"]
        self.assertEqual((boot["ok"], boot["reason"], boot["after"]),
                         (True, None, {"boot_id": "own-2", "booted": SYS_B_NEXT, "pool": "none"}))
        green = rec["green"]
        self.assertEqual((green["ok"], green["verdict"], green["asks"], green["excused"], green["bound_s"]),
                         (True, "green", 1, ["reboot_c", "services_press-prepare"], 2))
        # The start asked once, with every box's debt excused, and the carry-on asked nothing before
        # its station `green`: two asks of Gatus in the whole run (THE ESTATE FIRST).
        first = rec["estate"]
        self.assertEqual((first["ok"], first["asks"], first["excused"], first["bound_s"], rig.gatus.asks),
                         (True, 1, ["reboot_a", "reboot_b", "reboot_c", "services_press-prepare"], 2, 2))
        acts = rig.walk()
        self.assertEqual([acts[sid]["st"] for sid in ("reboot-b", "green", "reboot-c", "open")],
                         ["done"] * 4)
        self.assertRegex(acts["reboot-b"]["did"], r"^back in \d+ s$")
        self.assertRegex(acts["green"]["did"], r"^green in \d+ s$")
        self.assertRegex(acts["reboot-c"]["did"], r"^back in \d+ s$")
        self.assertEqual((acts["reboot-c"]["wall"], acts["reboot-c"]["watch"], acts["reboot-c"]["will"]),
                         (True, True, C_AWAY))
        self.assertEqual(acts["open"]["did"], "main stood open — nothing staged")
        # Box c: asked with every box before anything stopped, then again at its station, its
        # beat waited, its reboot sent, read back from its next boot on the system it was to boot.
        c = rec["reboots"]["c"]
        self.assertEqual((c["ok"], c["reason"], c["taken"], c["want"], c["beat_s"]),
                         (True, None, True, SYS_C_NEXT, 0.05))
        self.assertEqual(c["after"], {"boot_id": "c-2", "booted": SYS_C_NEXT, "pool": "none"})
        log = rig.lane_log()
        self.assertEqual(log[log.index("reboot c") - 1:log.index("reboot c") + 2], ["c", "reboot c", "c.after"])
        self.assertLess(log.index("reboot a"), log.index("reboot c"))
        # `main`, with nothing staged: found open as the roster declares it on both repos, and
        # nothing changed there or in the press's entry — nothing is marked live.
        opened = rec["open"]
        self.assertEqual((opened["ok"], opened["staged"], opened["live"], opened["boxes"], opened["left"]),
                         (True, False, None, None, None))
        self.assertEqual(sorted(opened["repos"]), ["one", "two"])
        self.assertEqual(rig.gitlab.sent, [])
        stands = feed.read_stands(feed.stands_path(rig.state))
        self.assertEqual((stands.get("main"), stands.get("live"), stands.get("staged"), stands.get("hold")),
                         ("open", None, None, None))
        self.assertRegex(rec["detail"], r" · carried on after its boot: b back in \d+ s; the estate green "
                                        r"in \d+ s; the boxes after it: c back in \d+ s; main stood open — "
                                        r"nothing was staged, and nothing is marked live$")
        self.assertIsNone(rig.carry())
        self.assertEqual(feed.held(rig.state), (False, ""))
        self.assertEqual(rig.status()["walk"]["point"], "open")
        # The wall: the run made its product, and the part's row offers nothing — nothing staged.
        entry = feed.compose(rig.state)
        self.assertEqual((entry["run"]["outcome"], entry["run"]["ok"]), ("live", True))
        self.assertEqual(rig.status()["live"]["id"], rec["id"])
        # Its stop step starts nothing: b's boot started the services (D5 of #56).
        p = rig.back(SERVICE_RESULT="success", EXIT_CODE="exited", EXIT_STATUS="0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("b rebooted under it, and its boot started its services — nothing is started",
                      p.stdout)
        self.assertEqual(self.service_starts(), [])
        self.assertEqual(rig.record()["start_back"]["reason"],
                         "the press's own box rebooted, and its boot started the services")
        self.assertEqual(rig.record()["outcome"], "live")

    # -- the boxes after the press's own, and `main` (#59) --------------------------------

    def staged_everywhere(self, rig, bars=()):
        """An update staged on every box, each box standing on it before its reboot and naming it
        after, and `main` closed on both repos' GitLab as part 2's merge leaves it — moving a
        recipe for each of `bars` that names it as its landing bar."""
        rig.staged_update(bars=bars)
        rig.lane("a", before=said("boot-1", staged=UPDATE_COMMIT, staged_top=SYS_NEXT),
                 after=[said("boot-2", booted=SYS_NEXT, staged=UPDATE_COMMIT, staged_top=SYS_NEXT)])
        rig.own(before=said("own-1", booted=SYS_B_BOOTED, profile=SYS_B_NEXT, pool="none",
                            staged=UPDATE_COMMIT, staged_top=SYS_B_NEXT),
                after=said("own-2", booted=SYS_B_NEXT, profile=SYS_B_NEXT, pool="none",
                           staged=UPDATE_COMMIT, staged_top=SYS_B_NEXT))
        for project in TOKENS:
            rig.gitlab.rules[project] = [part2.FakeGitlab.rule(gitlab.cover_of("main"), 0, 0)]

    def carried(self, rig, **env):
        """A run parked at the press's own reboot, then carried on after its boot: (the carry-on's
        process, its record)."""
        self.parked(rig=rig)
        rig.boot()
        p = rig.start(env=env)
        return p, rig.record()

    def test_a_whole_run_with_an_update_staged_marks_it_live_and_opens_main(self):
        rig = self.rig
        self.staged_everywhere(rig)
        p, rec = self.carried(rig)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((rec["outcome"], rec["why"]), ("live", []))
        # An update that moves no recipe with a landing bar: green waits for the rows alone.
        self.assertEqual((rec["bars"], "bars" in rec["green"]), ([], False))
        self.assertRegex(rig.walk()["green"]["did"], r"^green in \d+ s$")
        # Every box held to what part 2 staged on it, read before anything stopped — box c's too,
        # which the run carried on after msa2's boot rebooted.
        self.assertEqual(rec["want"], {"a": [UPDATE_COMMIT, SYS_NEXT], "b": [UPDATE_COMMIT, SYS_B_NEXT],
                                       "c": [UPDATE_COMMIT, SYS_C_NEXT]})
        self.assertEqual((rec["reboots"]["c"]["ok"], rec["reboots"]["c"]["want"]), (True, SYS_C_NEXT))
        # `main`: every box read as booted on the update, the update marked live by this run, and
        # `main` opened on both repos as the roster declares it — the press's rule gone.
        opened = rec["open"]
        self.assertEqual((opened["ok"], opened["staged"], opened["left"]), (True, True, None))
        self.assertEqual([(name, how) for name, how, _ in opened["boxes"]],
                         [("a", "booted"), ("b", "booted"), ("c", "booted")])
        self.assertEqual((opened["live"]["run"], opened["live"]["by"]),
                         (STAGED["run"], "part 3, run %s" % rec["id"]))
        for name in ("one", "two"):
            self.assertEqual(rig.gitlab.stands("group/" + name),
                             [{"name": "main", "push": [part1.OPEN[name]["push"]],
                               "merge": [part1.OPEN[name]["merge"]]}])
        stands = feed.read_stands(feed.stands_path(rig.state))
        self.assertEqual((stands["main"], stands.get("staged"), stands.get("hold"), stands["live"]),
                         ("open", None, None, opened["live"]))
        self.assertEqual(rig.walk()["open"]["did"], "main open — live")
        self.assertRegex(rec["detail"], r"; the boxes after it: c back in \d+ s; main open — the update "
                                        r"of run %s is live$" % STAGED["run"])
        self.assertIn("main: lifted: main is open in one, two and in the press's entry, and the update "
                      "of run %s is live" % STAGED["run"], p.stdout)
        # The wall: the update the estate went live on, and part 2 refuses it again (#49).
        entry = feed.compose(rig.state)
        self.assertEqual((entry["run"]["outcome"], entry["run"]["ok"], entry["stands"]["live"]["run"]),
                         ("live", True, STAGED["run"]))
        self.assertEqual(entry["parts"][2]["why"], feed.NOTHING_STAGED)

    def test_the_walls_own_box_waits_its_beat_before_its_reboot_and_no_other_does(self):
        rig = self.rig
        self.parked(rig=rig)
        rig.boot()
        proc = rig.spawn(env={"PRESS_WALL_BEAT_S": "1.5"})
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        seen, until = None, time.monotonic() + 30
        while time.monotonic() < until and seen is None:
            try:
                acts = {act["id"]: act for act in rig.status()["walk"]["acts"]}
            except (OSError, ValueError, KeyError, TypeError):
                acts = {}
            station = acts.get("reboot-c") or {}
            if station.get("st") == "on" and station.get("doing") == live_mod().WALL_BEAT:
                seen = (station, list(rig.lane_log()))
            time.sleep(0.02)
        out, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, out)
        self.assertIsNotNone(seen, "the band never saw box c's beat")
        station, log = seen
        # While the wall's box waits its beat, its station says so — with its flags, so the page
        # on the wall draws its calm line — and its reboot has not gone out.
        self.assertEqual((station["wall"], station["watch"], station["say"]), (True, True, "the c reboot"))
        self.assertNotIn("reboot c", log)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["reboots"]["c"]["beat_s"], rec["reboots"]["a"]["beat_s"]),
                         ("live", 1.5, None))
        self.assertGreaterEqual(rec["reboots"]["c"]["took_s"], 0)

    def test_a_box_after_the_presss_own_that_does_not_come_back_holds_the_press_there(self):
        # Once its reboot went out: held at the box, by name, no dark-services suffix — msa2's
        # boot started them — and `main` and the stage left as they stand (WHERE A RUN HOLDS).
        rig = self.rig
        self.staged_everywhere(rig)
        rig.lane("c", before=C_STAGED, after=None)
        p, rec = self.carried(rig)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(rec["outcome"], "held")
        self.assertEqual(rig.walk()["reboot-c"]["failed"], "not back in 2 s")
        self.assertEqual(rig.walk()["open"]["st"], "wait")
        self.assertIsNone(rec["open"])
        hold = self.assert_hold(rig, "c", rec, rec["reboots"]["c"]["reason"][:80], main="closed")
        self.assertNotIn("stay dark", hold["why"])
        stands = feed.read_stands(feed.stands_path(rig.state))
        self.assertEqual((stands["main"], stands["staged"]["run"]), ("closed", STAGED["run"]))
        self.assertEqual(rig.gitlab.sent, [])
        # Not ready at its own station — nothing went out — ends the run `not live`, no hold.
        rig = self.fresh_rig()
        self.staged_everywhere(rig)
        rig.lane("c", before=[C_STAGED, "!away\n"], after=[C_BOOTED])
        p, rec = self.carried(rig)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((rec["outcome"], rig.walk()["reboot-c"]["failed"]), ("not live", "unread — not rebooted"))
        self.assertTrue(rec["why"][0].startswith("the reboots: c: it was not read before its reboot"), rec["why"])
        self.assertIsNone(feed.read_stands(feed.stands_path(rig.state)).get("hold"))
        self.assertNotIn("reboot c", rig.lane_log())
        # A record that holds it to no system of the staged update — never written so by a run,
        # which reads every box's system before anything stops — is not guessed at: not rebooted.
        rig = self.fresh_rig()
        self.staged_everywhere(rig)
        self.parked(rig=rig)
        path = os.path.join(rig.state, "runs-3", rig.runs()[-1], "record.json")
        with open(path) as f:
            parked = json.load(f)
        del parked["want"]["c"]
        with open(path, "w") as f:
            json.dump(parked, f)
        rig.boot()
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rig.walk()["reboot-c"]["failed"]), ("not live", "not staged"))
        self.assertEqual(rec["why"], ["the reboots: c: the run's record holds it to no system of the "
                                      "staged update — it was not rebooted"])
        self.assertNotIn("reboot c", rig.lane_log())
        self.assertIsNone(feed.read_stands(feed.stands_path(rig.state)).get("hold"))

    def test_main_that_does_not_open_holds_the_press_at_open_and_the_lift_marks_the_update_live(self):
        rig = self.rig
        self.staged_everywhere(rig)
        silent = {"on": True}

        def booting(method, _project, rest, _body):
            # A GitLab that is starting answers 502 with a page: no answer to wait out.
            return (502, "<html>booting</html>") if silent["on"] and rest.startswith("/protected") else None

        rig.gitlab.hooks.append(booting)
        p, rec = self.carried(rig)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(rec["outcome"], "held")
        opened = rec["open"]
        self.assertEqual((opened["ok"], sorted(opened["left"]), opened["live"]), (False, ["one", "two"], None))
        self.assertTrue(rig.walk()["open"]["failed"].startswith("main not opened: one — "),
                        rig.walk()["open"]["failed"])
        self.assertTrue(rec["why"][0].startswith("main's opening: main was not opened: main is not open in "
                                                 "one, two"), rec["why"])
        hold = self.assert_hold(rig, "open", rec, opened["reason"][:80], main="closed")
        stands = feed.read_stands(feed.stands_path(rig.state))
        self.assertEqual((stands["main"], stands["staged"]["run"], stands.get("live")),
                         ("closed", STAGED["run"], None))
        # The hand's lift on a hold at `open` reads the boxes as a lift with no hold does: every
        # one booted, so it marks the update live and opens `main` — part 3 is not offered again.
        silent["on"] = False
        lift = subprocess.run([sys.executable, STAGE, "--roster", rig.roster_file, "--lift"],
                              env=rig.environ(None), capture_output=True, text=True, timeout=60)
        self.assertEqual(lift.returncode, 0, lift.stdout + lift.stderr)
        self.assertIn("c: booted — ", lift.stdout)
        stands = feed.read_stands(feed.stands_path(rig.state))
        self.assertEqual((stands["main"], stands.get("staged"), stands.get("hold")), ("open", None, None))
        self.assertEqual((stands["live"]["run"], stands["live"]["by"]), (STAGED["run"], "the lift, by hand"))
        self.assertEqual(feed.compose(rig.state)["parts"][2]["why"], feed.NOTHING_STAGED)
        del hold

    def test_main_waits_for_a_gitlab_that_comes_back_within_the_lifts_wait(self):
        # The forge's GitLab answers 502 for its first minutes after forgebee's boot: `open` asks
        # again, as the lift does, and opens main once it answers.
        rig = self.rig
        self.staged_everywhere(rig)
        asked = {"n": 0}

        def starting(method, _project, rest, _body):
            if method == "GET" and rest.startswith("/protected"):
                asked["n"] += 1
                return (502, "<html>starting</html>") if asked["n"] <= 3 else None
            return None

        rig.gitlab.hooks.append(starting)
        p, rec = self.carried(rig)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((rec["outcome"], rec["open"]["ok"]), ("live", True))
        self.assertGreater(asked["n"], 3)
        self.assertIn("unread — ", p.stdout)

    def test_the_presss_own_box_is_held_to_the_system_part_2_staged_on_it(self):
        rig = self.rig
        rig.staged_update()
        rig.lane("a", before=said("boot-1", staged=UPDATE_COMMIT, staged_top=SYS_NEXT),
                 after=[said("boot-2", booted=SYS_NEXT, staged=UPDATE_COMMIT, staged_top=SYS_NEXT)])
        rig.own(before=said("own-1", booted=SYS_B_BOOTED, profile=SYS_B_NEXT, pool="none",
                            staged=UPDATE_COMMIT, staged_top=SYS_B_NEXT),
                after=said("own-2", booted=SYS_B_NEXT, profile=SYS_B_NEXT, pool="none",
                           staged=UPDATE_COMMIT, staged_top=SYS_B_NEXT))
        rec, _ = self.parked()
        self.assertEqual(rec["reboots"]["b"]["want"], SYS_B_NEXT)
        rig.boot()
        self.assertEqual(rig.start().returncode, 0)
        self.assertEqual((rig.record()["outcome"], rig.record()["reboots"]["b"]["ok"]), ("live", True))
        # A box not staged on the update is not rebooted, and the run waits for nothing.
        rig = self.fresh_rig()
        rig.staged_update()
        rig.lane("a", before=said("boot-1", staged=UPDATE_COMMIT, staged_top=SYS_NEXT),
                 after=[said("boot-2", booted=SYS_NEXT, staged=UPDATE_COMMIT, staged_top=SYS_NEXT)])
        rig.own()
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["parked"], rig.own_sent(), rig.carry()),
                         ("not live", None, False, None))
        self.assertEqual(rig.walk()["stop"]["failed"], "b: not staged")
        self.assertTrue(rec["why"][0].startswith("the boxes: b does not stand on the staged update — "),
                        rec["why"])
        self.assertEqual((rig.calls(), rec["reboots"]), ([], {}))
        # Ready at the run's first ask, and no longer when its own station asks: named there, and
        # nothing holds — its reboot never went out.
        rig = self.fresh_rig()
        rig.staged_update()
        rig.lane("a", before=said("boot-1", staged=UPDATE_COMMIT, staged_top=SYS_NEXT),
                 after=[said("boot-2", booted=SYS_NEXT, staged=UPDATE_COMMIT, staged_top=SYS_NEXT)])
        rig.own(before=[B_STAGED, B_BEFORE])
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["parked"], rig.own_sent(), rig.carry()),
                         ("not live", None, False, None))
        self.assertEqual(rig.walk()["reboot-b"]["failed"], "not staged")
        self.assertIsNone(feed.read_stands(feed.stands_path(rig.state)).get("hold"))

    def test_a_safe_stop_systemd_refuses_is_named_and_the_services_come_back(self):
        rig = self.rig
        rig.own()
        rig.plan(own_refuse="Failed to start manamesh-safe-reboot.service: Unit not found.")
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["parked"], rig.carry()), ("not live", None, None))
        self.assertEqual(rec["why"], ["the reboots: b: its safe stop was not started — systemctl start "
                                      "manamesh-safe-reboot.service exit 5: Failed to start "
                                      "manamesh-safe-reboot.service: Unit not found."])
        self.assertEqual((rig.walk()["reboot-b"]["st"], rig.walk()["reboot-b"]["failed"]),
                         ("bad", "reboot refused"))
        p = rig.back(SERVICE_RESULT="success", EXIT_CODE="exited", EXIT_STATUS="0")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.service_starts(), [["start", "--"] + UP])

    def test_a_presss_own_box_that_never_goes_down_is_named_and_its_services_come_back(self):
        rig = self.rig
        rig.own()
        p = rig.start(env={"PRESS_OWN_DOWN_S": "1"})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["parked"], rig.carry(), rig.own_sent()),
                         ("held", None, None, True))
        self.assertEqual(rec["why"], ["the reboots: b: it was not going down 1 s after its safe stop was "
                                      "started — systemd says running; the reboot did not happen"])
        self.assertEqual(rig.walk()["reboot-b"]["failed"], "never went down")
        # Its reboot went out and was taken: it holds, and says nothing of dark services.
        self.assert_hold(rig, "b", rec, "it was not going down 1 s after its safe stop was started")
        # The stop step does not wait for the press's own box: msa2's services come back at once.
        p = rig.back(SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.service_starts(), [["start", "--"] + UP])
        self.assertEqual(rig.record()["start_back"]["boxes_waited_s"], 0)

    def test_a_run_killed_after_its_own_reboot_was_sent_has_its_stop_step_wait_for_the_way_down(self):
        # The box that goes down does so half a second into the stop step's wait, well inside
        # its time on a runner of any speed; the one that never does is given three seconds.
        for goes_down, down_s in ((True, "15"), (False, "3")):
            with self.subTest(goes_down=goes_down):
                rig = self.fresh_rig()
                rig.own()
                proc = rig.spawn(env={"PRESS_REBOOT_BOUND_S": "60", "PRESS_OWN_DOWN_S": down_s})
                rig.until(rig.own_sent)
                proc.kill()
                proc.communicate(timeout=30)
                if goes_down:
                    threading.Timer(0.5, rig.system, args=("stopping",)).start()
                p = rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL",
                             PRESS_OWN_DOWN_S=down_s)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                rec = rig.record()
                if goes_down:
                    self.assertIn("which is going down", p.stdout)
                    self.assertEqual(self.service_starts(rig), [])
                    self.assertEqual((rec["outcome"], rec["parked"]["box"]), ("running", "b"))
                    self.assertIsNotNone(rig.carry())
                else:
                    self.assertIn("b never went down after its safe stop was started — the run waits "
                                  "for nothing, and the services are started again", p.stdout)
                    self.assertEqual(self.service_starts(rig), [["start", "--"] + UP])
                    self.assertEqual((rec["outcome"], rec["parked"], rig.carry()), ("died", None, None))
                    self.assertTrue(rec["reboots"]["b"]["reason"].endswith("found by the unit's stop step"))

    def test_a_presss_own_box_back_on_another_system_is_named_and_green_is_never_asked(self):
        rig = self.rig
        rig.own(after=said("own-2", booted=SYS_OTHER, profile=SYS_OTHER, pool="none"))
        self.parked()
        rig.boot()
        asks = rig.gatus.asks
        p = rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["green"], rig.gatus.asks), ("held", None, asks))
        self.assertEqual(rig.walk()["reboot-b"]["failed"], "booted another system")
        self.assertTrue(rec["why"][0].startswith("the reboots: b: "), rec["why"])
        self.assertIsNone(rig.carry())
        self.assertIn("; held at b — a hand lifts it on msa2: %s" % LIFT, rec["detail"])
        self.assert_hold(rig, "b", rec, "it booted ")

    def test_a_carry_on_past_its_time_is_not_back_in_time_and_starts_no_other_run(self):
        rig = self.rig
        rec, _ = self.parked(PRESS_REBOOT_BOUND_S="1")
        # Its time is kept in whole seconds: two seconds after the send are past a one-second
        # time whatever second the send fell in, on a runner of any speed.
        time.sleep(2.5)
        rig.boot()
        p = rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(rig.runs(), [rec["id"]])
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["green"], rig.carry()), ("held", None, None))
        self.assert_hold(rig, "b", rec, "it was not read back from a new boot within 1 s of its reboot")
        # The words carry the run's own time, from its file — not the bound of the start that
        # carried it on (the rig's 2 s).
        self.assertEqual(rig.walk()["reboot-b"]["failed"], "not back in 1 s")
        self.assertRegex(rec["why"][0], r"^the reboots: b: it was not read back from a new boot within 1 s "
                                        r"of its reboot — \d+ s after it, the run is not carried on$")

    def test_a_start_in_the_boot_the_run_was_sent_from_does_nothing_until_its_time_has_passed(self):
        rig = self.rig
        # Within its time — four seconds, kept in whole seconds — then well past it.
        rec, _ = self.parked(PRESS_REBOOT_BOUND_S="4")
        rig.system("running")   # never went down, and the run is gone
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("waits for b's reboot, which has not come in this boot — its own unit's stop step "
                      "decides; this start did nothing", p.stdout)
        self.assertEqual((rig.runs(), rig.record()["outcome"]), ([rec["id"]], "running"))
        self.assertIsNotNone(rig.carry())
        # Past its time, the next start writes it down, and starts nothing else.
        time.sleep(5.5)
        p = rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("b never went down after its reboot was sent", p.stdout)
        self.assertEqual(rig.runs(), [rec["id"]])
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["parked"], rig.carry()), ("died", None, None))
        self.assertEqual(rig.walk()["reboot-b"]["failed"], "never went down")

    def test_the_estate_turning_green_waits_for_red_rows_and_names_them_at_its_bound(self):
        row = test_estate.row
        cases = [
            ("red, then green", [[row("hosts_forgebee", False)], [row("hosts_forgebee", True)]], "2",
             True, None, None),
            ("a later box's reboot debt is excused", [[row("reboot_c", False), row("hosts_msa2", True)]],
             "2", True, None, None),
            ("a box before the press's own is not", [[row("reboot_a", False)]], "1", False,
             "still red at 1 s — reboot_a", "the estate turning green: still red 1 s after it began: reboot_a"),
            ("still red at the bound", [[row("hosts_forgebee", False), row("hosts_nixci", False)]], "1",
             False, "still red at 1 s — hosts_forgebee, hosts_nixci",
             "the estate turning green: still red 1 s after it began: hosts_forgebee, hosts_nixci"),
            ("Gatus away at the bound", [502], "1", False, "Gatus unread",
             "the estate turning green: Gatus was not read 1 s after it began: Gatus answered HTTP 502"),
        ]
        for what, answers, bound, ok, failed, why in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                self.parked(rig=rig)
                rig.boot()
                rig.gatus.answer(*answers)
                p = rig.start(env={"PRESS_GREEN_BOUND_S": bound})
                self.assertEqual(p.returncode, 0 if ok else 1, p.stdout + p.stderr)
                rec = rig.record()
                self.assertEqual((rec["outcome"], rec["green"]["ok"]), ("live" if ok else "held", ok))
                if ok:
                    # Green, then box c and `main`: the part made its product.
                    self.assertEqual((rec["why"], rig.walk()["open"]["st"]), ([], "done"))
                    self.assertEqual(rec["green"]["asks"], len(answers))
                    self.assertIsNone(feed.read_stands(feed.stands_path(rig.state)).get("hold"))
                else:
                    self.assertEqual((rig.walk()["green"]["st"], rig.walk()["green"]["failed"], rec["why"]),
                                     ("bad", failed, [why]))
                    self.assertGreater(rec["green"]["asks"], 1)
                    hold = self.assert_hold(rig, "green", rec, why[len("the estate turning green: "):])
                    self.assertEqual(hold["why"], rec["green"]["reason"])
                self.assertEqual(rig.walk()["reboot-b"]["st"], "done")

    # -- the landing bars (THE LANDING BARS; Daniel, D1–D3 of #65) ------------------------------

    def test_a_landing_bar_holds_green_until_its_row_goes_through_after_msa2s_boot(self):
        # Read before anything stopped, kept in the run's record for the run carried on after
        # msa2's boot; a result from before the boot, and Gatus's own red for a silent row, are no
        # verdict on the new version (D2), and the band says the bar it waits for.
        rig = self.rig
        bar = "services_silverbullet-spaces"
        self.staged_everywhere(rig, bars=[bar])
        self.parked(rig=rig)
        self.assertEqual(rig.record()["bars"], [{"row": bar, "recipe": "recipe-0 2.0 → 3.0", "repo": "one"}])
        rig.boot()
        hub = test_estate.row("services_hub", True)
        # Every row green, the bar's from before msa2's boot: the band says the bar it waits for.
        rig.gatus.answer([hub, test_estate.pushed(bar, True, "2001-01-01T00:00:00Z")])
        proc = rig.spawn(env={"PRESS_GREEN_BOUND_S": "60"})
        self.addCleanup(lambda: proc.poll() is None and proc.kill())

        def doing():
            acts = {act.get("id"): act for act in rig.peek().get("walk") or []}
            return (acts.get("green") or {}).get("doing")

        rig.until(lambda: doing() == "landing bar not yet — " + bar)
        one = rig.record()["green"]["bars"][bar]
        self.assertEqual((one["answer"], one["recipes"], one["met"]), ("not yet", ["recipe-0 2.0 → 3.0"], None))
        self.assertTrue(one["words"].startswith("its newest result is from 2001-01-01T00:00:00Z"), one["words"])
        # Gatus's own red for the silent row, asked again and again: a red row like any, which the
        # band names, and no verdict on the bar — the run still waits.
        rig.gatus.answer([hub, test_estate.pushed(bar, False, gatus_now(), test_estate.HEARTBEAT)])
        rig.until(lambda: rig.gatus.asks >= 3 and doing() == "1 row red — " + bar)
        self.assertIsNone(proc.poll())
        # The row's own push, after msa2's boot, through: the bar is met and the run goes on.
        rig.gatus.answer([hub, test_estate.pushed(bar, True, gatus_now())])
        said_, _ = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, said_)
        rec = rig.record()
        self.assertEqual((rec["outcome"], rec["why"], rec["green"]["ok"]), ("live", [], True))
        g = rec["green"]
        self.assertEqual((g["bars"][bar]["answer"], g["failed"], g["since_from"]), ("met", None, "msa2's boot"))
        self.assertTrue(g["bars"][bar]["words"].startswith("green at "), g["bars"][bar]["words"])
        self.assertIsNotNone(g["bars"][bar]["met"])
        self.assertRegex(g["since"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertRegex(rig.walk()["green"]["did"], r"^green in \d+ s, 1 landing bar met$")
        self.assertIn("; the estate green in %s s, its landing bars met: %s;" % (g["took_s"], bar), rec["detail"])
        self.assertIn("the landing bars of the update: %s — results count from msa2's boot" % bar, said_)
        self.assertEqual((rig.walk()["reboot-c"]["st"], rig.walk()["open"]["st"]), ("done", "done"))

    def test_a_landing_bars_own_red_holds_the_press_at_green_at_once_in_its_words(self):
        rig = self.rig
        bar = "services_authentik-sign-in"
        self.staged_everywhere(rig, bars=[bar])
        self.parked(rig=rig)
        rig.boot()
        rig.gatus.answer([test_estate.row("services_hub", True),
                          test_estate.pushed(bar, False, gatus_now(), "flow-walk: 1 failure(s): FAIL the admin door")])
        p = rig.start(env={"PRESS_GREEN_BOUND_S": "60"})
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        rec = rig.record()
        g = rec["green"]
        self.assertEqual((rec["outcome"], g["ok"], g["asks"], g["failed"], g["bars"][bar]["answer"]),
                         ("held", False, 1, bar, "failed"))
        self.assertLess(g["took_s"], 30)
        self.assertRegex(g["reason"], r"^the landing bar of recipe-0 2\.0 → 3\.0, services_authentik-sign-in, went red "
                                      r"after msa2 booted into the update — the new version fails the work: red at "
                                      r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ: flow-walk: 1 failure\(s\): FAIL the admin door$")
        self.assertEqual(rec["why"], ["the estate turning green: " + g["reason"]])
        self.assertEqual((rig.walk()["green"]["st"], rig.walk()["green"]["failed"]), ("bad", "landing bar red — " + bar))
        # The boxes after the press's own are not rebooted, and the hold names the bar.
        self.assertEqual((rig.walk()["reboot-c"]["st"], rig.rebooted("c")), ("wait", False))
        hold = self.assert_hold(rig, "green", rec, "the landing bar of recipe-0 2.0 → 3.0, " + bar, main="closed")
        self.assertEqual(hold["why"], g["reason"])

    def test_a_landing_bar_with_no_green_by_the_bound_holds_the_press_at_green_by_name(self):
        bar = "services_authentik-sign-in"
        hub, red = test_estate.row("services_hub", True), test_estate.row("hosts_forgebee", False)
        stale = test_estate.pushed(bar, True, "2001-01-01T00:00:00Z")
        of = "the landing bar of recipe-0 2.0 → 3.0, %s, has no green since msa2 booted into the update, 1 s after it began — " % bar
        cases = [
            ("from before msa2's boot", [hub, stale],
             of + "its newest result is from 2001-01-01T00:00:00Z, before msa2's boot", "landing bar not met at 1 s — " + bar),
            ("no such row", [hub], of + "no result on Gatus", "landing bar not met at 1 s — " + bar),
            # Gatus's own red is a red row like any, and no verdict on the bar: both are named.
            ("Gatus's own red", [hub, test_estate.pushed(bar, False, gatus_now(), test_estate.HEARTBEAT)],
             "still red 1 s after it began: %s; %sGatus's own red at " % (bar, of), "still red at 1 s — " + bar),
            ("a row red beside it", [red, stale], "still red 1 s after it began: hosts_forgebee; " + of
             + "its newest result is from 2001", "still red at 1 s — hosts_forgebee"),
        ]
        for what, rows, why, failed in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                self.staged_everywhere(rig, bars=[bar])
                self.parked(rig=rig)
                rig.boot()
                rig.gatus.answer(rows)
                p = rig.start(env={"PRESS_GREEN_BOUND_S": "1"})
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                rec = rig.record()
                self.assertEqual((rec["outcome"], rec["green"]["ok"], rec["green"]["failed"]), ("held", False, None))
                self.assertTrue(rec["green"]["reason"].startswith(why), rec["green"]["reason"])
                self.assertGreater(rec["green"]["asks"], 1)
                self.assertEqual((rig.walk()["green"]["failed"], rig.walk()["reboot-c"]["st"]), (failed, "wait"))
                self.assert_hold(rig, "green", rec, why[:60], main="closed")

    def test_landing_bars_that_cannot_be_read_at_msa2s_boot_end_the_run_before_anything_stops(self):
        bar = "services_authentik-sign-in"

        def moved(repo, row):
            return [{"key": "recipe:app/x/image.nix", "kind": "recipe", "repo": repo, "name": "x",
                     "outcome": "moved", "from": "1", "to": "2", "detail": {"name": "x", "bar": row}}]

        cases = [
            ("part 1's record is not kept", None,
             "its landing bars were not read: run %s is not kept on msa2" % STAGED["run"]),
            ("it names no pins", {"pins": None},
             "its landing bars were not read: run %s's record names no pins" % STAGED["run"]),
            ("a bar in a repo with a box after the press's own", {"subjects": moved("two", bar)},
             "x 1 → 2 names the landing bar %s, and part 3 reads a landing bar once msa2 is back, before "
             "a box of two reboots — it would pass on that box's version of before" % bar),
            ("a bar that is no Gatus row's key", {"subjects": moved("one", "Sign In")},
             "x 1 → 2 names a landing bar that is no Gatus row's key: 'Sign In'"),
        ]
        for what, prepared, why in cases:
            with self.subTest(what):
                rig = self.fresh_rig()
                self.staged_everywhere(rig)
                if prepared is None:
                    os.remove(os.path.join(rig.state, "runs", STAGED["run"], "record.json"))
                else:
                    rig.prepared(**prepared)
                rig.gatus.answer(502)
                p = rig.start(env={"PRESS_ESTATE_FIRST_S": "60"})
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                rec = rig.record()
                self.assertEqual((rec["outcome"], rec["estate"], rec["bars"], rec["ready"], rec["stop"]["began"],
                                  rig.gatus.asks), ("not live", None, None, None, None, 0))
                self.assertEqual(len(rec["why"]), 1)
                self.assertTrue(rec["why"][0].startswith("the staged update: " + why), rec["why"])
                self.assertTrue(rec["why"][0].endswith(" — nothing was stopped"), rec["why"])
                self.assertEqual((self.service_starts(rig), rig.lane_log()), ([], []))

    def test_msa2s_boot_is_read_from_btime_and_the_carry_on_stands_in_where_it_cannot_be(self):
        live = live_mod()
        self.assertEqual(live.boot_began("cpu  1 2 3\nbtime 1795964400\nprocesses 9\n"), 1795964400.0)
        for junk in ("", "cpu 1 2 3\n", "btime soon\n"):
            with self.subTest(junk=junk):
                self.assertIsNone(live.boot_began(junk))
        # Where the boot cannot be read, the moment the run was carried on, which is later: it can
        # hold a good update, never pass one on the version before.
        with mock.patch.object(live, "boot_began", return_value=None):
            self.assertEqual(live.landing_since({"carried": {"at": "2026-11-29T15:00:00Z"}}),
                             (1795964400.0, "the carry-on"))
        self.assertEqual(live.landing_since({})[1], "msa2's boot")
        # The repos whose bars can be read at msa2's boot: the press's own box's, with no box after it.
        self.assertEqual(live.bar_repos({"boxes": [{"name": "a", "repo": "one"}, {"name": "b", "repo": "one", "own_store": True},
                                                   {"name": "c", "repo": "two"}]}), {"one"})
        self.assertEqual(live.bar_repos({"boxes": [{"name": "a", "repo": "one"}, {"name": "b", "repo": "two", "own_store": True},
                                                   {"name": "c", "repo": "one"}]}), {"two"})

    def test_a_carry_on_killed_in_its_green_wait_is_recorded_died_and_its_stop_step_starts_nothing(self):
        rig = self.rig
        self.parked()
        rig.boot()
        rig.gatus.answer([test_estate.row("hosts_forgebee", False)])
        proc = rig.spawn(env={"PRESS_GREEN_BOUND_S": "60"})
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        rig.until(lambda: (rig.peek().get("green") or {}).get("asks", 0) >= 1)
        self.assertEqual(rig.walk()["green"]["doing"], "1 row red — hosts_forgebee")
        self.assertEqual(feed.held(rig.state)[0], True)
        proc.kill()
        proc.communicate(timeout=30)
        p = rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = rig.record()
        self.assertEqual((rec["outcome"], self.service_starts()), ("died", []))
        self.assertEqual(rig.walk()["green"]["st"], "bad")

    def test_the_boots_trigger_starts_part_3_only_for_a_run_that_waits_after_a_new_boot(self):
        rig = self.rig
        rig.own()
        carry = dict(run="20261124T230000Z", box="b", boot_id="own-1", since="2026-11-24T23:10:00Z",
                     until="2099-01-01T00:00:00Z")

        def unit_starts():
            return [call for call in rig.starts() if call == ["start", "--no-block", "--", LIVE_UNIT]]

        p = rig.after_boot()
        self.assertEqual((p.returncode, unit_starts()), (0, []), p.stdout)
        self.assertIn("no run of part 3 waits to be carried on — nothing to start", p.stdout)
        feed.write_carry(rig.state, **carry)
        p = rig.after_boot()
        self.assertEqual((p.returncode, unit_starts()), (0, []), p.stdout)
        self.assertIn("which has not come in this boot — nothing to start", p.stdout)
        rig.boot()
        p = rig.after_boot(PRESS_LIVE_UNIT="")
        self.assertEqual((p.returncode, unit_starts()), (0, []), p.stdout)
        self.assertIn("a drill's: a hand starts it", p.stdout)
        rig.plan(unit_refuse="Failed to start manamesh-press-live.service: Access denied")
        p = rig.after_boot()
        self.assertEqual(p.returncode, 1, p.stdout)
        rig.plan()
        p = rig.after_boot()
        self.assertEqual((p.returncode, len(unit_starts())), (0, 2), p.stdout)
        # A box it cannot read, and a file it cannot read, are said — and fail the trigger's unit.
        rig.lane("b")
        p = rig.after_boot()
        self.assertEqual(p.returncode, 1, p.stdout)
        with open(feed.carry_path(rig.state), "w") as f:
            f.write("{half")
        p = rig.after_boot()
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("was not read", p.stdout)
        # …and a start of part 3 with that file refuses, with nothing stopped.
        p = rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual((rig.runs(), rig.kopia_calls()), ([], []))

    def test_a_run_that_waits_to_be_carried_on_and_whose_record_cannot_be_read_is_given_up(self):
        rig = self.rig
        rig.own()
        feed.write_carry(rig.state, run="20261124T230000Z", box="b", boot_id="own-1",
                         since="2026-11-24T23:10:00Z", until="2099-01-01T00:00:00Z")
        p = rig.start()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("it is not carried on, and its file goes", p.stdout)
        self.assertIsNone(rig.carry())
        self.assertEqual(rig.kopia_calls(), [])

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
        self.assertEqual(feed.compose(self.rig.state)["run"]["detail"], feed.clip(rec["detail"], 400))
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
        self.rig.set_units(self.rig.as_before())
        self.rig.plan()
        self.rig.lane("a", before=BEFORE, after=[AFTER])
        time.sleep(1.1)  # a run is named by its second
        p = self.rig.start()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record(first)
        self.assertEqual(rec["outcome"], "died")
        self.assertIn("found by the next start", rec["why"][0])
        self.assertEqual(len(self.rig.runs()), 2)

    def test_a_killed_run_leaves_its_snapshots_to_end_before_its_stop_step_starts_anything(self):
        self.rig.jobs(gitlab=dict(took_s=1.5))
        proc = self.rig.spawn()
        self.rig.until(lambda: self.rig.units().get(JOB_UNITS[2]) == "activating")
        proc.kill()
        proc.communicate(timeout=30)
        p = self.rig.back(SERVICE_RESULT="signal", EXIT_CODE="killed", EXIT_STATUS="KILL")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        rec = self.rig.record()
        back = rec["start_back"]
        self.assertEqual((rec["outcome"], back["snapshots_running"], back["back"], back["not_back"]),
                         ("died", [], 3, []))
        self.assertGreaterEqual(back["snapshots_waited_s"], 1)
        self.assertEqual(self.rig.overlaps(), [])
        self.assertEqual((self.rig.walk()["backup"]["st"], self.rig.walk()["backup"]["failed"]),
                         ("bad", "ended without a word"))
        self.assertEqual([self.rig.units()[u] for u in UP + DOWN], ["active"] * 3 + ["inactive"])

    def test_a_run_told_to_stop_in_its_snapshots_ends_stopped_and_its_stop_step_waits_for_them(self):
        self.rig.jobs(gitlab=dict(took_s=1.5))
        proc = self.rig.spawn()
        self.rig.until(lambda: self.rig.units().get(JOB_UNITS[2]) == "activating")
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 1, out)
        rec = self.rig.record()
        self.assertEqual((rec["outcome"], rec["why"]), ("stopped", ["stopped by SIGTERM"]))
        self.assertEqual((self.rig.walk()["backup"]["st"], self.rig.walk()["backup"]["failed"]),
                         ("bad", "stopped"))
        # The job goes on in systemd after its client went; the stop step waits for it.
        self.assertEqual(self.rig.units()[JOB_UNITS[2]], "activating")
        p = self.rig.back(SERVICE_RESULT="exit-code", EXIT_CODE="exited", EXIT_STATUS="1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        back = self.rig.record()["start_back"]
        self.assertEqual((back["snapshots_running"], back["back"]), ([], 3))
        self.assertEqual(self.rig.overlaps(), [])

    def test_a_stop_step_starts_nothing_while_a_snapshot_runs_past_their_bound(self):
        self.rig.jobs(gitlab=dict(took_s=4))
        proc = self.rig.spawn()
        self.rig.until(lambda: self.rig.units().get(JOB_UNITS[2]) == "activating")
        proc.kill()
        proc.communicate(timeout=30)
        self.addCleanup(self.rig.until, lambda: self.rig.units().get(JOB_UNITS[2]) == "inactive")
        p = self.rig.back(PRESS_BACKUP_BOUND_S="1", SERVICE_RESULT="signal", EXIT_CODE="killed",
                          EXIT_STATUS="KILL")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("nothing is started, so that no snapshot reads a service as it starts", p.stdout)
        self.assertEqual(self.rig.starts(), [])
        rec = self.rig.record()
        back = rec["start_back"]
        self.assertEqual((back["asked"], back["back"], back["snapshots_running"]), (None, None, [JOB_UNITS[2]]))
        self.assertRegex(back["reason"], r"^1 snapshot job still running \d+ s on, the snapshots' bound: "
                                         r"kopia-backup-gitlab.service$")
        self.assertIn(" · not started again: %s" % back["reason"], rec["detail"])
        self.assertEqual([self.rig.units()[u] for u in UP], ["inactive"] * 3)

    def test_a_job_queued_and_not_yet_begun_counts_as_a_snapshot_that_runs(self):
        self.rig.start()
        units = self.rig.units()
        units["&" + JOB_UNITS[1]] = "4242"
        self.rig.set_units(units)
        p = self.rig.back(PRESS_BACKUP_BOUND_S="1")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual((self.rig.starts(), self.rig.record()["start_back"]["snapshots_running"]),
                         ([], [JOB_UNITS[1]]))

    def test_a_stop_step_that_cannot_ask_about_the_snapshots_starts_nothing(self):
        self.rig.start()
        self.rig.plan(show_fails_units=JOB_UNITS[:1])
        p = self.rig.back()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        back = self.rig.record()["start_back"]
        self.assertEqual((self.rig.starts(), back["reason"], back["snapshots_running"]),
                         ([], "whether a snapshot job still runs could not be read", None))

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
        self.rig.plan(show_fails_units=UP)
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
                 dict(PRESS_LIVE_UNIT="press live"),
                 dict(PRESS_BACKUP_REST=""), dict(PRESS_BACKUP_REST=None),
                 dict(PRESS_BACKUP_FIRST="ntfy craig"), dict(PRESS_BACKUP_LEFT="Forge!"),
                 dict(PRESS_BACKUP_UNIT="kopia-backup.service"), dict(PRESS_BACKUP_UNIT="kopia-%s-%s.service"),
                 dict(PRESS_BACKUP_UNIT="kopia-%d.service"), dict(PRESS_BACKUP_UNIT=None),
                 dict(PRESS_BACKUP_STAMPS="var/lib/stamps"), dict(PRESS_KOPIA=None),
                 dict(PRESS_BACKUP_SPACING_S="-1"), dict(PRESS_BACKUP_SPACING_S=None),
                 dict(PRESS_BACKUP_BOUND_S="0"), dict(PRESS_BACKUP_ASK_S="x"),
                 dict(PRESS_REBOOT_BOUND_S="0"), dict(PRESS_REBOOT_BOUND_S=None),
                 dict(PRESS_REBOOT_POLL_S="0"), dict(PRESS_REBOOT_POLL_S="-1"),
                 dict(PRESS_REBOOT_POLL_S=None), dict(PRESS_OWN_REBOOT_UNIT=None),
                 dict(PRESS_OWN_REBOOT_UNIT="safe reboot"), dict(PRESS_OWN_DOWN_S="0"),
                 dict(PRESS_OWN_DOWN_S=None), dict(PRESS_GATUS=None),
                 dict(PRESS_GATUS="file:///tmp/statuses.json"), dict(PRESS_GATUS="http://gatus x"),
                 dict(PRESS_GREEN_BOUND_S="0"), dict(PRESS_GREEN_BOUND_S=None),
                 dict(PRESS_GREEN_POLL_S="0"), dict(PRESS_GREEN_POLL_S=None),
                 dict(PRESS_ESTATE_FIRST_S="0"), dict(PRESS_ESTATE_FIRST_S="30m"),
                 dict(PRESS_ESTATE_FIRST_S=None)]
        for env in cases:
            for args in ((), ("--start-back",), ("--after-boot",)):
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
        self.assertEqual(live.walked(acts, "backup"), ["stop", "backup"])
        self.assertEqual(live.walked(acts, "reboot-a"), ["stop", "backup", "reboot-a"])
        self.assertEqual(live.walked(acts, feed.BEFORE_OWN), ["stop", "backup", "reboot-a"])
        # Two boxes before the press's own, as msa2's roster has nas and kopia before msa2.
        a, b, c, d = self.rig.part1.taking("a", "c", more=("d",))
        two = walk.stations(3, [a, d, b, c])
        self.assertEqual(live.walked(two, feed.BEFORE_OWN), ["stop", "backup", "reboot-a", "reboot-d"])
        # The press's own box, and the estate turning green after it: built since #56.
        self.assertEqual(live.walked(acts, "reboot-b"), ["stop", "backup", "reboot-a", "reboot-b"])
        self.assertEqual(live.walked(acts, "green"), ["stop", "backup", "reboot-a", "reboot-b", "green"])
        # The boxes after it and `main` opening: built since #59, the part whole.
        self.assertEqual(live.walked(acts, "reboot-c"),
                         ["stop", "backup", "reboot-a", "reboot-b", "green", "reboot-c"])
        self.assertEqual(live.walked(acts, None), [act["id"] for act in acts])
        self.assertEqual(live.walked(acts, feed.LIVE_BUILT), live.walked(acts, None))
        with self.assertRaises(ValueError):
            live.walked(acts, "nope")
        # …and a start that would walk a station this file has no code for is refused before
        # anything is touched — `open`, as it was before #59.
        with mock.patch.object(live, "STATIONS", (live.STOP, live.BACKUP, live.GREEN)):
            code, words = part1.in_process(self.rig.env, live.main, ["--roster", self.rig.roster_file])
        self.assertEqual(code, 2, words)
        self.assertIn("this program has no code for open", words)
        self.assertEqual((self.rig.runs(), self.rig.calls(), self.rig.lane_log()), ([], [], []))

    def test_a_box_to_reboot_with_no_way_to_send_it_one_is_refused_before_anything_is_touched(self):
        boxes = self.rig.part1.taking("a", "c")
        boxes[0]["reboot"] = None
        rig = self.rig
        rig.roster_file = rig.part1.roster(boxes=boxes)
        p = rig.start()
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("part 3 would reboot a, and the roster hands no `reboot` command to send it",
                      p.stderr)
        self.assertEqual((rig.runs(), rig.calls(), rig.lane_log()), ([], [], []))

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
