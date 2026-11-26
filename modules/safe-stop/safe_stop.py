#!/usr/bin/env python3
"""manamesh-safe-stop's body — everything a box does before its verb.

Behind `manamesh-safe-reboot.service` and `manamesh-safe-poweroff.service`, whose only
difference is the verb in `ExecStopPost`. This script never reboots and never powers
anything off: THE VERB IS THE UNIT'S, deliberately, because `ExecStopPost` fires even when
this process is SIGKILLed by its own `TimeoutStartSec` — measured on msa2 2026-09-05, that
path and the non-zero-exit path both. "Always reaches its verb" is therefore a property of
the unit rather than of a trap somebody has to keep correct, and it has to be: a stop that
could block a poweroff would make the estate's shutdown silently not shut the box down —
and under the reaper this was written for, nas then went down with msa2 still holding its
hard NFS mount (ADR-0021, ADR-0026).

Four steps, in this order and for these reasons:

  1. `systemctl start --wait <the stop unit>` — the estate's ONE stop
     ([[msa2-stop-pods-unit]]). Its exit code is advisory; its receipt carries the detail.
  2. Read that receipt and say in one line whether the stop was clean. On a poweroff this
     journal line is the last thing anyone will be able to read, and the journal is where
     it survives — the receipt itself lives on tmpfs and dies with the box.
  3. Stop the keep-up pair — the wall and the pager, which step 1 deliberately spares so
     the estate can say what it is doing for the whole ~40 s the stop takes. They are
     dropped here, in the last moment before the flush, by the units EVAL resolved.
  4. `sync`, while the box is still fully up. This is the whole point: the same flush
     inside the shutdown transaction is bounded at 30 s, and when it blew that bound on
     2026-09-05 the box spent ~4.5 further minutes flushing per unmount with journald
     already dead — ~8.5 min dark against a prepared 36-92 s.

⚠ THERE IS DELIBERATELY NO DRY-RUN FLAG. A file that suppresses the verb would be an off
switch on the estate's shutdown, and one left behind on a live box makes it silently not
shut the box down — the exact failure this unit exists to prevent. The drillable half is
the stop unit, which takes nothing down and can be run on a live box any afternoon;
everything below it is proven in tests/safe-stop.nix, where a machine may be destroyed.

Every bound comes from the unit's environment, derived at eval from the units themselves
(modules/safe-stop.nix). Nothing here is a second copy of a timeout that exists elsewhere.

The exit code is advisory — 0 when the stop was clean and the pair went down, non-zero
otherwise. Nothing reads it to decide whether to shut down, because nothing may.
"""

import json
import os
import subprocess
import sys
import time

SCHEMA = "stop-pods/v1"

# Set by modules/safe-stop.nix. KEEP_UP_UNITS is the one place the wall's and the pager's
# unit names are ever spelled, and it is spelled at EVAL from the declarations — the two
# services have each changed dialect (`manamesh-pod-*` -> `container@*`) and three stale
# literals cost two press runs with the estate stopped
# (a name that lives in two dialects resolved once at eval).
STOP_UNIT = os.environ.get("STOP_UNIT", "")
KEEP_UP_UNITS = os.environ.get("KEEP_UP_UNITS", "").split()
PROGRESS_FILE = os.environ.get("PROGRESS_FILE", "")
VERB = os.environ.get("VERB", "")
STOP_BUDGET_S = float(os.environ.get("STOP_BUDGET", "300"))
PAIR_BUDGET_S = float(os.environ.get("PAIR_BUDGET", "120"))
SYNC_BUDGET_S = float(os.environ.get("SYNC_BUDGET", "60"))


def log(msg):
    print("[safe-stop] %s" % msg, flush=True)


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def read_receipt(path, not_before):
    """The stop's receipt, or a reason it is not usable. Returns (dict|None, reason|None).

    ⚠ Two different nothings, and they must not share a sentence. A receipt that cannot be
    READ says nothing about the stop (the buildpi `all_ok` shape — a rollup keyed on "is
    there an answer?" cannot tell a failed subject from a failed check). And a receipt
    older than this run is a receipt from a DIFFERENT run: stop_pods.py writes no file at
    all on its refusal path, so a stale one from earlier in the same boot would otherwise
    be read as this run's verdict — the rule
    (keys on an observation NEWER than its trigger), which has already cost
    this estate a false green (2026-08-27)."""
    if not path:
        return None, "no receipt path was configured"
    try:
        with open(path) as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        return None, "could not read %s: %s" % (path, e)
    if d.get("schema") != SCHEMA:
        return None, ("%s carries schema %r, not %r — this reader will not guess at a "
                      "shape it does not know" % (path, d.get("schema"), SCHEMA))
    started = d.get("started") or ""
    if started < not_before:
        return None, ("%s is from an EARLIER run (started %s, this run began %s) — the "
                      "stop wrote no receipt of its own, which is what its refusal path "
                      "does" % (path, started or "<unset>", not_before))
    if not d.get("done"):
        return None, "%s was never finished by the stop — it is a run in flight" % path
    return d, None


def describe(receipt):
    """One line for the journal, plus the names behind it. Returns (clean, lines)."""
    verdict = receipt.get("verdict")
    lines = ["stop: verdict=%s · %s/%s stopped in %ss · %d survivor(s) · %d failed · "
             "%d unread · %d force-killed"
             % (verdict, receipt.get("stopped"), receipt.get("total"),
                receipt.get("wall_s"), len(receipt.get("survivors") or []),
                len(receipt.get("failed") or []), len(receipt.get("unread") or []),
                len(receipt.get("forced") or []))]
    for field, sentence in (
            ("survivors", "would NOT stop"),
            ("failed", "stopped, but FAILED"),
            ("unread", "UNKNOWN — the state read failed, which is not 'it would not stop'")):
        names = receipt.get(field) or []
        if names:
            lines.append("  %s: %s" % (sentence, " ".join(names)))
    forced = receipt.get("forced") or []
    if forced:
        lines.append("  force-killed by docker: %s"
                     % " ".join("%s(%s)" % (f.get("container"), f.get("grace"))
                                for f in forced))
    down = receipt.get("keep_up_down") or []
    if down:
        lines.append("  keep-up unit(s) already down before we dropped them: %s"
                     % " ".join(down))
    return verdict == "green", lines


def _run(argv, budget):
    """A bounded call. Returns (rc, timed_out). rc 124 marks the timeout, as `timeout(1)`
    does — a call that never answered is not a call that failed, and the log says which."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=budget)
    except subprocess.TimeoutExpired:
        return 124, True
    except OSError as e:
        log("could not run %s: %s" % (argv[0], e))
        return 127, False
    for stream in (p.stdout, p.stderr):
        for line in (stream or "").splitlines():
            log("  %s: %s" % (argv[0], line))
    return p.returncode, False


def prepare(stop_unit, keep_up, progress_file, stop_budget, pair_budget):
    """Steps 1-3. Returns True when the box is cleanly stopped, False otherwise."""
    if not stop_unit:
        log("REFUSING to claim anything: no stop unit was configured, so NOTHING has "
            "been stopped. The unit's environment comes from modules/safe-stop.nix.")
        return False

    began = now_iso()
    log("stopping every service except the keep-up pair via %s" % stop_unit)
    rc, timed_out = _run(["systemctl", "start", "--wait", stop_unit], stop_budget)
    if timed_out:
        log("%s did not finish within %.0fs — the stop jobs continue in systemd, but "
            "what they did is UNKNOWN from here" % (stop_unit, stop_budget))
    elif rc != 0:
        log("%s exited %d — its verdict is below; this does not stop the %s"
            % (stop_unit, rc, VERB or "verb"))

    receipt, why = read_receipt(progress_file, began)
    if receipt is None:
        # Not "clean": a stop nobody could read is a stop nobody knows the result of.
        log("stop receipt UNUSABLE — %s" % why)
        log("what the stop did is UNKNOWN, not clean — `journalctl -b -u %s` is the "
            "durable record" % stop_unit.replace(".service", ""))
        clean = False
    else:
        clean, lines = describe(receipt)
        for line in lines:
            log(line)

    if not keep_up:
        log("no keep-up pair on this host — nothing left to drop")
        return clean and rc == 0 and not timed_out

    log("dropping the keep-up pair (the wall and the pager): %s" % " ".join(keep_up))
    prc, ptimed = _run(["systemctl", "stop", *keep_up], pair_budget)
    if ptimed:
        log("the pair did not stop within %.0fs — going down over the top of it"
            % pair_budget)
    elif prc != 0:
        log("stopping the pair exited %d — going down anyway" % prc)
    return clean and rc == 0 and not timed_out and prc == 0 and not ptimed


def flush(sync_budget):
    """Step 4: the flush, timed and bounded, while the box is still fully up.

    Bounded because being SIGKILLed at our own TimeoutStartSec would cost the log line
    that says how long this took — and that number is the whole reason the step exists.
    Killing `sync` itself costs nothing: the kernel's writeback is not waiting on the
    process, and the shutdown's own flush picks up whatever is left."""
    t0 = time.monotonic()
    rc, timed_out = _run(["sync"], sync_budget)
    took = time.monotonic() - t0
    if timed_out:
        log("sync did NOT finish within %.0fs — the shutdown's own flush inherits the "
            "rest, which is the 30 s-bounded one this step exists to avoid" % sync_budget)
    elif rc != 0:
        log("sync exited %d after %.2fs" % (rc, took))
    else:
        log("sync: %.2fs" % took)
    return rc == 0 and not timed_out


def main():
    t0 = time.monotonic()
    log("preparing to %s — stop, flush, then the unit's ExecStopPost takes the box down"
        % (VERB or "<verb unset>"))
    ok = False
    try:
        ok = prepare(STOP_UNIT, KEEP_UP_UNITS, PROGRESS_FILE,
                     STOP_BUDGET_S, PAIR_BUDGET_S)
    except Exception as e:  # noqa: BLE001 — a bug here must never skip the flush
        log("UNEXPECTED ERROR before the flush: %r — flushing anyway" % e)
    flushed = flush(SYNC_BUDGET_S)
    log("prepared in %.1fs — %s. Handing over to %s."
        % (time.monotonic() - t0,
           "clean" if (ok and flushed) else "NOT clean (see above)",
           VERB or "the unit's verb"))
    return 0 if (ok and flushed) else 1


if __name__ == "__main__":
    sys.exit(main())
