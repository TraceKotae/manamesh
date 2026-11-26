#!/usr/bin/env python3
"""manamesh-stop-pods — the estate's ONE way to switch every service off.

Behind `systemctl start --wait manamesh-stop-pods.service`. Three callers want exactly
this and no more: the press's 5.2 (the box stays up), the estate's shutdown and a hand shutdown via
`manamesh-safe-stop`, and eventually a backup window. This is deliberately the half that
never shuts anything DOWN and never starts anything back — so it can be run on a live box
any afternoon, which makes it the drillable piece.

WHAT IT IS NOT. It carries no timeout of its own for a service: `systemctl stop` already
waits out the unit's own `TimeoutStopSec`, which modules/service-pod.nix derives from the
same expression as the pod's `docker compose down --timeout` (the stop leash, ADR-0007
amendment). A second copy of that number here is the exact drift the leash was built to
make impossible.

ONE TRANSACTION, NOT BATCHES (decided 2026-09-05, on session 1's own measurements).
`systemctl stop <all 26>` runs fully parallel — verified that day: no pod or container
unit carries an After/Requires on another, so nothing serialises. A measured whole-estate
pass took 11.6 s wall where the serial loop it replaces costs 2m38s / 2m24s. Batches of
ten would have cost the SUM of the batch maxima (~44 s against ~36 s worst case) and
would have resolved progress only to a batch boundary. The sampler below is what buys
per-unit attribution instead, and it buys per-unit TIMES, which a batch cannot.

⚠ THE BOUNDED WAIT IS THE POINT, not a backstop. A oneshot inherits
DefaultTimeoutStartUSec (90 s on msa2) unless its unit says otherwise, and the stop it
performs can legitimately run to 180 s — one pod holding a full leash. The unit therefore
derives TimeoutStartSec from the units' own TimeoutStopSec, and this script stops WAITING
a margin before that, reports whoever is still up as a survivor, and exits. Being
SIGKILLed by our own start timeout would lose the whole receipt at exactly the moment it
is worth having; and a caller shutting the box down must always reach its verb.

Exit code is advisory: 0 when every target stopped clean and the keep-up pair is still
up, non-zero otherwise. `manamesh-safe-stop` reads the receipt and powers off anyway — a
stop that could block a poweroff would make the estate's shutdown silently not shut the box down.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

SCHEMA = "stop-pods/v1"

# Set by modules/stop-pods.nix. Both unit lists are baked at EVAL in both dialects
# (ADR-0080 rule 4) and never spelled here: hub and ntfy have each changed dialect, and
# the two literals that outlived a move cost two press runs with the estate stopped
# (a name that lives in two dialects resolved once at eval). Nothing in
# this file may quote a service unit name.
STOP_UNITS = os.environ.get("STOP_UNITS", "").split()
KEEP_UP_UNITS = os.environ.get("KEEP_UP_UNITS", "").split()
PROGRESS_FILE = os.environ.get("PROGRESS_FILE", "/run/manamesh-stop-pods.json")

# The drill seam. `STOP_UNITS_OVERRIDE` aims the whole run at a scratch unit so the
# survivor branch can be fired on purpose without touching the estate; `STOP_WAIT_MAX`
# shortens the wait so that drill takes seconds. A failure branch that has never executed
# is unshipped code.
if os.environ.get("STOP_UNITS_OVERRIDE"):
    STOP_UNITS = os.environ["STOP_UNITS_OVERRIDE"].split()
WAIT_MAX_S = float(os.environ.get("STOP_WAIT_MAX", "180"))
SAMPLE_S = float(os.environ.get("STOP_SAMPLE_S", "0.5"))

# ⭐ Resolution, stated so nobody reads these numbers as more than they are: a unit's
# `elapsed` is the first SAMPLE at which it was no longer active, so it is accurate to
# SAMPLE_S and never finer. That is ample for what the field exists to answer — "did this
# one take its whole leash?" — and would be a lie at three decimal places.


def log(msg):
    print("[stop-pods] %s" % msg, flush=True)


# A read that hangs is not a read that failed, and neither is a unit that would not stop.
# `systemctl show` talks to a D-Bus that is, by construction, busy running 26 stop jobs;
# without a bound, a wedged read would hold the sampler past its own deadline and the only
# backstop left would be systemd killing us at TimeoutStartSec — with no receipt at all,
# which is the outcome the bounded wait exists to prevent.
SCTL_TIMEOUT_S = 15


def _sctl(*args):
    try:
        return subprocess.run(["systemctl", *args], capture_output=True, text=True,
                              timeout=SCTL_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "systemctl timed out")


def parse_show(out):
    """`systemctl show -p ... <many units>` emits one blank-line-separated block per
    unit. Keyed on the block's own `Id=`, never on the order we asked in: systemd prints
    properties in ITS canonical order, and a positional parse would break the day one of
    them is renamed or dropped."""
    blocks, cur = {}, {}
    for line in out.splitlines() + [""]:
        if not line.strip():
            if cur.get("Id"):
                blocks[cur["Id"]] = cur
            cur = {}
            continue
        k, _, v = line.partition("=")
        cur[k] = v
    return blocks


SHOW_PROPS = ("Id", "ActiveState", "Result", "TimeoutStopUSec")


def unit_states(units):
    """States keyed by unit — or None when the READ itself failed.

    ⚠ None is not {}. A rollup keyed on "is there an answer?" cannot tell a failed SUBJECT
    from a failed CHECK, and the check fails far more often (buildpi's `all_ok`,
    [[pibuilder-rollup-verdicts]]). Returning {} here would make every unit look like it
    had not stopped; returning None lets the caller leave the state it learned NOTHING
    about untouched, and say so."""
    if not units:
        return {}
    args = []
    for p in SHOW_PROPS:
        args += ["-p", p]
    r = _sctl("show", *args, *units)
    if r.returncode != 0:
        return None
    return parse_show(r.stdout)


def present(units):
    """`systemctl cat` is the only read that tells an ABSENT unit from an inactive one:
    `show` answers `ActiveState=inactive` for a name that has no unit file at all
    (measured 2026-09-05), while `stop` on that name fails the WHOLE call with rc 5 —
    which in one transaction would take every other unit down with it.

    ⚠ It does NOT skip a declared-but-idle service. msa2's on-demand game pods and the
    second Foundry world are `cat` rc 0 / inactive (ADR-0045), and `stop` on those is a
    rc-0 no-op — they land in `already down` below, which is the honest bucket. What this
    filter really catches is generation skew: a running press holds the STOP_UNITS its
    generation baked, and a converge landing under it can remove a unit file."""
    return [u for u in units if _sctl("cat", u).returncode == 0]


def docker_names():
    """id -> name for every running container, read BEFORE the stop. dockerd's
    force-kill line names a container only by its 64-char id, and by the time we read the
    journal `compose down` has removed the container, so the name is unrecoverable
    afterwards. This snapshot is the whole reason the receipt can say `nextcloud-cron`
    instead of a hex string. Absent on a host with no docker — nas and kopia — and that
    is not an error."""
    if not shutil.which("docker"):
        return {}
    try:
        p = subprocess.run(["docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}}"],
                           capture_output=True, text=True, timeout=SCTL_TIMEOUT_S)
    except (subprocess.TimeoutExpired, OSError):
        # A wedged daemon costs the receipt its NAMES, never the stop. The ids still land.
        log("docker ps did not answer — force-killed containers will be named by id only")
        return {}
    out = {}
    for line in p.stdout.splitlines():
        cid, _, name = line.partition(" ")
        if cid:
            out[cid] = name or cid[:12]
    return out


def forced_containers(since_epoch, names):
    """Containers docker had to SIGKILL inside this run's window.

    The pod unit exits 0 either way — compose reports success whether a container left on
    its own or was forced — so this journal line is the only witness, and msa2's health
    publisher reds `container-force-killed` on it estate-wide. That row is the ALARM; this
    is the RECEIPT, at the moment of the stop, naming which one and which grace it blew.

    `--since @<epoch>`, never a formatted stamp: journalctl reads the BOX's timezone and
    msa2 runs CEST, so a bare UTC stamp lands two hours early and returns nothing
    (`journalctl --since` reads the BOX's timezone). `-t dockerd`, docker's own
    lines: a container's log comes through docker.service as well, under the container's
    id, so by that unit a log line quoting these words would read as a force-kill
    ([[force-kill-check-reads-quotes]])."""
    try:
        p = subprocess.run(
            ["journalctl", "-q", "-t", "dockerd", "--no-pager",
             "--since", "@%d" % since_epoch, "--grep", "using the force"],
            capture_output=True, text=True, timeout=SCTL_TIMEOUT_S,
            env={**os.environ, "TZ": "UTC"})
    except (subprocess.TimeoutExpired, OSError):
        # ⚠ Distinguish "none" from "could not look"
        # (a probe that could not look reports unread, never fine): a silent []
        # here would report a clean stop on a run nothing read.
        log("could not read docker's journal — force-kills for this run are UNKNOWN, "
            "not zero (hosts_msa2's container-force-killed still covers them)")
        return [{"container": "<journal unread>", "id": "", "grace": "", "signal": ""}]
    out = []
    for line in p.stdout.splitlines():
        cid = ""
        for tok in line.split():
            if tok.startswith("container="):
                cid = tok[len("container="):]
        # "...failed to exit within 10s of signal 15 - using the force". Both halves are
        # worth keeping: the grace says WHICH budget was blown (compose's declared
        # stop_grace_period, i.e. the leash), the signal says whether the container even
        # had a chance — a PID 1 with no handler for that signal never received it, which
        # is the whole reason two containers are declared `stop_signal: SIGKILL`.
        grace, signal = "", ""
        if "failed to exit within " in line:
            span = line.split("failed to exit within ", 1)[1].split(" - ", 1)[0]
            grace, _, signal = span.partition(" of signal ")
        out.append({"container": names.get(cid, cid[:12] or "?"), "id": cid[:12],
                    "grace": grace, "signal": signal})
    return out


def usec_to_s(v):
    """systemd prints TimeoutStopUSec humanised ('3min', '1min 30s', 'infinity')."""
    if not v or v == "infinity":
        return None
    total, num = 0.0, ""
    units = {"us": 1e-6, "ms": 1e-3, "s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0}
    i = 0
    while i < len(v):
        c = v[i]
        if c.isdigit() or c == ".":
            num += c
            i += 1
            continue
        if c == " ":
            i += 1
            continue
        suf = ""
        while i < len(v) and v[i].isalpha():
            suf += v[i]
            i += 1
        if not num:
            return None
        total += float(num) * units.get(suf, 1.0)
        num = ""
    if num:
        total += float(num)
    return total


class Progress:
    """The live surface, written atomically to tmpfs. The JOURNAL is the durable record —
    this file exists so a caller blocked in `systemctl start --wait` (which returns one
    exit code and nothing else) and the wall behind it can watch the stop advance.
    Field shape is `stop-pods/v1`, owed to [[hub-press-optics]]: adding a field is fine,
    renaming or repurposing one is a schema bump."""

    def __init__(self, path, targets, absent, already):
        self.path = path
        self.d = {
            "schema": SCHEMA,
            "started": now_iso(),
            "updated": now_iso(),
            "total": len(targets),
            "stopped": 0,
            "absent": absent,
            "already_down": already,
            "done": False,
            "verdict": None,
            "units": {u: {"state": "stopping", "elapsed": None, "result": None}
                      for u in targets},
            "survivors": [],
            "failed": [],
            "forced": [],
            "unread": [],
            "keep_up_down": [],
            "wall_s": 0.0,
        }
        # ⭐ EVERY key is present from the first write, including on the paths that return
        # early (nothing declared, everything already down). Found by drilling those paths
        # on msa2 2026-09-05: they wrote a SHORT object, so a reader that had only ever
        # seen a full run would find `wall_s` undefined on exactly the quiet runs it is
        # least likely to be tested against. A stable field shape is the promise this file
        # makes to [[hub-press-optics]]; a field that appears only sometimes is not one.

    def flush(self):
        self.d["updated"] = now_iso()
        tmp = self.path + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            with open(tmp, "w") as f:
                json.dump(self.d, f)
            os.replace(tmp, self.path)
        except OSError as e:
            # Never let the receipt kill the stop: a caller powering the box down needs
            # the stop far more than it needs the file.
            log("could not write %s: %s" % (self.path, e))


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def run(units, keep_up, progress_path, wait_max, sample_s):
    """The whole run. Returns (exit_code, progress_dict)."""
    # Point 0 — refuse before touching anything, at the one point EVERY shape of this run
    # passes through. A pass that swept the wall and the pager in would blind the estate
    # for the whole outage; the eval-side exclusion is the real guard, this is its tooth
    # at the cheapest reachable place.
    overlap = sorted(set(units) & set(keep_up))
    if overlap:
        log("REFUSING: keep-up unit(s) are in the stop list — %s" % " ".join(overlap))
        return 2, None

    if not units:
        # nas and kopia: no pods, no containers, nothing to do. Not an error — it is what
        # makes `manamesh-safe-stop` one shape on every host instead of two.
        log("nothing declared to stop on this host")
        p = Progress(progress_path, [], [], [])
        p.d.update(done=True, verdict="green")
        p.flush()
        return 0, p.d

    live = present(units)
    absent = [u for u in units if u not in live]
    # An unreadable PRE-state means we do not know which units were already down — so we
    # target them all. `systemctl stop` on an inactive unit is a rc-0 no-op (measured
    # 2026-09-05), so the cost of being wrong here is nothing; assuming they were down and
    # skipping them is the expensive mistake.
    pre = unit_states(live)
    if pre is None:
        log("could not read the pre-state — treating every present unit as a target")
        pre = {}
    already = [u for u in live if pre.get(u, {}).get("ActiveState") == "inactive"]
    targets = [u for u in live if u not in already]

    log("%d declared · %d absent · %d already down · %d to stop"
        % (len(units), len(absent), len(already), len(targets)))
    if absent:
        log("absent (no unit file — generation skew): %s" % " ".join(absent))

    prog = Progress(progress_path, targets, absent, already)
    prog.flush()
    if not targets:
        prog.d.update(done=True, verdict="green")
        prog.flush()
        log("every declared unit was already down")
        return 0, prog.d

    names = docker_names()
    t0_epoch = int(time.time())
    t0 = time.monotonic()

    # One transaction. systemd enqueues every stop job at once and runs them in parallel,
    # honouring any ordering it finds — which is where inter-service ordering BELONGS if
    # the estate ever grows some, not in a batching loop here.
    #
    # ⚠ Output goes to a FILE, never to a pipe. Nothing reads this process until it exits,
    # and a `subprocess.PIPE` nobody drains blocks the writer once the kernel buffer fills
    # — which would present as `systemctl stop` hanging, i.e. as the estate refusing to
    # stop, for a reason nothing in the receipt could name. A file has no such wall.
    err = tempfile.TemporaryFile(mode="w+")
    proc = subprocess.Popen(["systemctl", "stop", *targets],
                            stdout=err, stderr=subprocess.STDOUT, text=True)

    unread = {"n": 0}

    def sample():
        st = unit_states(targets)
        if st is None:
            # Learned nothing this tick. Change nothing — an unreadable probe is not a
            # state, and a unit left at `stopping` is the truthful record of that.
            unread["n"] += 1
            return None
        for u in targets:
            rec = prog.d["units"][u]
            if rec["elapsed"] is not None:
                continue
            s = st.get(u, {})
            if s.get("ActiveState") in ("inactive", "failed"):
                rec["elapsed"] = round(time.monotonic() - t0, 1)
                rec["result"] = s.get("Result")
                rec["state"] = "stopped" if (s.get("ActiveState") == "inactive"
                                             and s.get("Result") == "success") else "failed"
                prog.d["stopped"] = sum(
                    1 for r in prog.d["units"].values() if r["state"] == "stopped")
        prog.flush()
        return st

    log("stopping %d units in one transaction" % len(targets))
    deadline = t0 + wait_max
    while proc.poll() is None and time.monotonic() < deadline:
        sample()
        time.sleep(sample_s)
    gave_up = proc.poll() is None
    if gave_up:
        # Let the client go; systemd's stop JOBS keep running without it. We stop
        # WATCHING, we do not cancel anything — and we report rather than being killed by
        # our own TimeoutStartSec with the receipt unwritten.
        proc.terminate()
        log("stopped waiting after %.0fs — the stop jobs continue in systemd" % wait_max)

    final = sample()
    wall = round(time.monotonic() - t0, 1)

    # ⭐ A unit with no reading is only a SURVIVOR if the final read worked. If it did not,
    # we do not know what that unit did — `unread` is its own bucket, and it reds for a
    # different reason and with a different sentence than "it would not stop".
    for u in targets:
        rec = prog.d["units"][u]
        st = (final or {}).get(u, {})
        if rec["elapsed"] is None:
            rec["state"] = "survivor" if final is not None else "unread"
            rec["result"] = st.get("Result")
            rec["leash"] = st.get("TimeoutStopUSec")
        if rec["state"] == "survivor":
            prog.d["survivors"].append(u)
        elif rec["state"] == "failed":
            prog.d["failed"].append(u)
        elif rec["state"] == "unread":
            prog.d["unread"].append(u)

    prog.d["forced"] = forced_containers(t0_epoch, names)
    prog.d["wall_s"] = wall

    # systemctl's own words, if it had any — a refusal names the unit and the reason far
    # better than an exit code, and on the give-up path this is the only place it exists.
    err.seek(0)
    said = err.read().strip()
    err.close()
    if said:
        for line in said.splitlines():
            log("  systemctl: %s" % line)

    # The keep-up pair, by the units EVAL resolved. If the wall or the pager went down in
    # here, the estate just lost the only two things that could tell anyone about it. One
    # read for both; an unreadable one is NOT reported as down.
    keep_st = unit_states(keep_up) if keep_up else {}
    keep_down = ([] if keep_st is None
                 else [u for u in keep_up
                       if keep_st.get(u, {}).get("ActiveState") != "active"])
    if keep_st is None:
        log("could not read the keep-up pair — not claiming they are down")

    for u in sorted(targets, key=lambda x: (prog.d["units"][x]["elapsed"] is None,
                                            -(prog.d["units"][x]["elapsed"] or 0))):
        rec = prog.d["units"][u]
        if rec["state"] == "stopped":
            log("  %-42s %6.1fs  stopped" % (u, rec["elapsed"]))
        elif rec["state"] == "failed":
            log("  %-42s %6.1fs  FAILED (Result=%s)" % (u, rec["elapsed"], rec["result"]))
        elif rec["state"] == "unread":
            log("  %-42s %6s   UNREAD — the last %d state read(s) failed, so what this "
                "unit did is unknown, NOT 'it would not stop'" % (u, "-", unread["n"]))
        else:
            leash = usec_to_s(rec.get("leash"))
            log("  %-42s %6s   SURVIVOR after %.0fs (its own leash: %s)"
                % (u, "-", wall, rec.get("leash") or "?"))
            if leash and wall >= leash:
                log("      ^ it burned its whole leash — the offender signature")
    for f in prog.d["forced"]:
        log("  FORCED %s (%s) — exceeded %s" % (f["container"], f["id"], f["grace"]))
    if keep_down:
        log("KEEP-UP DOWN: %s" % " ".join(keep_down))

    ok = not (prog.d["survivors"] or prog.d["failed"] or prog.d["unread"] or keep_down)
    prog.d["keep_up_down"] = keep_down
    prog.d["verdict"] = "green" if ok else "red"
    prog.d["done"] = True
    prog.flush()

    log("%d/%d stopped in %.1fs · %d survivor(s) · %d failed · %d unread · %d force-killed"
        % (prog.d["stopped"], len(targets), wall, len(prog.d["survivors"]),
           len(prog.d["failed"]), len(prog.d["unread"]), len(prog.d["forced"])))
    return (0 if ok else 1), prog.d


def configured():
    """Is there a unit list at all? `[]` and "never told" are different answers.

    ⚠ This command is in `environment.systemPackages`, and its unit list arrives in the
    UNIT's environment — so a hand run has no list, falls into the "nothing declared"
    branch below, and prints a GREEN no-op over a fully running box. Measured on msa2
    2026-09-05: `manamesh-stop-pods` at a root prompt logged "nothing declared to stop on
    this host", exited 0, and left all 46 containers up. Someone who read that as "the
    estate is stopped" would then reboot nas under a live hard NFS mount, which is the
    2026-08-23 incident verbatim (msa2's pods stop before nas reboots).

    An EMPTY list stays legitimate — it is exactly what nas and kopia declare, and it is
    what lets `manamesh-safe-stop` be one shape on three boxes. What is refused is an
    UNSET one. Same family as `readlink -f`: a tool that cannot tell "absent" from "fine"
    turns a sentinel into a lie."""
    return "STOP_UNITS" in os.environ or bool(os.environ.get("STOP_UNITS_OVERRIDE"))


def main():
    if not configured():
        log("REFUSING: no STOP_UNITS in the environment. This command's unit list is "
            "baked into its UNIT, so a hand run would stop NOTHING and report success.")
        log("  use:  systemctl start --wait manamesh-stop-pods.service")
        return 2
    rc, _ = run(STOP_UNITS, KEEP_UP_UNITS, PROGRESS_FILE, WAIT_MAX_S, SAMPLE_S)
    return rc


if __name__ == "__main__":
    sys.exit(main())
