#!/usr/bin/env python3
"""manamesh-follow — run a download so that it ends on its own result, on a stall, or on a
ceiling: never on a guess of how long good work takes ([[press-one-run]] session 2).

    manamesh-follow --what LABEL [--max SECONDS] [--report FILE] -- COMMAND [ARGS…]
    manamesh-follow --numbers      # {"stall_s": 600, "floor_bytes": 1048576}
    manamesh-follow --self-test

WHY THIS SHAPE. Every download the estate waits on used to carry a fixed clock sized for a
line it did not have: the press's prefetch had 30 min and kokoro's took 28 min 59 s on
msa2 (2026-09-13); msa2's Pi fetch had 2 h and one system took 1 h 15 min (2026-09-14). A
clock cannot tell a slow download from a dead one, so it ends good work on a slow day and
waits out a dead connection on a fast one — and every line upgrade re-sizes it.

THE STALL (Daniel, 2026-09-14: "your definition makes sense"): a download is STALLED when
the unit it runs in has taken in less than 1 MiB over the last 10 minutes.
  - The reading is the unit's OWN received-bytes counter (systemd's IPIngressBytes; NixOS
    turns IP accounting on for every unit — measured on msa2, DefaultIPAccounting=yes). It
    counts whatever skopeo, git, node or `nix copy`'s ssh receive, whichever tool it is, and
    nothing a child does can hide from it. A process's own read counter is not a network
    reading: skopeo's `rchar` reached 4.52 GiB while 1.52 GiB arrived (it re-reads its blobs).
  - 1 MiB is a noise floor, not a speed floor: a dead connection still receives keepalives
    (a few KiB per 10 min); a download on msa2's slowest measured line (~0.9 MiB/s) moves
    ~500 MiB in the same window. A minimum SPEED would be a line-sized number again.
  - 10 min is longer than every quiet stretch a good download is known to have (the local
    hash + store add after kokoro's 1.5 GiB: 35 s) and short enough that a dead one is
    caught long before any ceiling.
Consumers take these two numbers from here and never re-spell them; the flags exist for
the harness below.

THE CEILING (`--max`, optional) is the hang backstop for a trickle — a download that keeps
moving and never finishes. Without it, the unit's own TimeoutStartSec is the ceiling.

THE STOP. The command runs in its own process group, and a stall or a ceiling stops the
whole group: SIGTERM, a grace period, then SIGKILL. A plain subprocess timeout kills only the
direct child, and nix-prefetch-docker's skopeo kept downloading after its parent died
([[press-fetch-timeout-unnamed]]). TERM comes first because it lets a bash EXIT trap run —
measured 2026-09-14: TERM to the group, nix-prefetch-docker's temp dir removed; KILL, left.

A counter that cannot be read is never read as progress and never as a stall: the run says
`stall unread` and only the ceiling applies.

Exit: the command's own code when it finished (128+N for a signal), 124 when stopped on a
stall or the ceiling, 2 for a usage error. Every run prints one `[follow]` line on stderr —
its outcome, the bytes, and the longest quiet stretch (the receipt that tells whether 10 min
is ever cut close) — and `--report` writes the same facts as JSON.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

STALL_S = 10 * 60
FLOOR_BYTES = 1 << 20
POLL_S = 15
GRACE_S = 10
STOPPED_RC = 124


def fmt_bytes(n) -> str:
    """Pure: MiB below a GiB, GiB above — a stall's '0.2 MiB' and a system's '1.52 GiB'."""
    if n is None:
        return "? MiB"
    if n >= 1 << 30:
        return "%.2f GiB" % (n / (1 << 30))
    return "%.1f MiB" % (n / (1 << 20))


def fmt_dur(s) -> str:
    """Pure: '35 s', '10 min', '28 min 59 s', '1 h 15 min'."""
    s = int(round(s))
    if s < 60:
        return "%d s" % s
    if s < 3600:
        return "%d min" % (s // 60) + (" %d s" % (s % 60) if s % 60 else "")
    return "%d h" % (s // 3600) + (" %d min" % (s % 3600 // 60) if s % 3600 // 60 else "")


def unit_of(cgroup_text: str):
    """Pure: the systemd unit a process runs in, from /proc/self/cgroup's text (cgroup v2:
    `0::/system.slice/pibuilder-fetch.service`) — or None outside a service or scope."""
    for line in cgroup_text.splitlines():
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[0] == "0":
            leaf = parts[2].rstrip("/").rsplit("/", 1)[-1]
            if leaf.endswith((".service", ".scope")):
                return leaf
    return None


def unit_counter():
    """A reader for this process's unit's received bytes -> int, or None when unreadable
    (not in a unit, accounting off, systemctl missing). Read, never assumed."""
    try:
        with open("/proc/self/cgroup") as f:
            unit = unit_of(f.read())
    except OSError:
        unit = None
    if not unit:
        return None, "not running inside a systemd unit"

    def read():
        try:
            p = subprocess.run(["systemctl", "show", "-p", "IPIngressBytes", "--value", unit],
                               capture_output=True, text=True, timeout=10)
            return int(p.stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            return None   # '[no data]' (accounting off) lands here too
    return read, unit


def file_counter(path):
    """The harness seam: the counter is an integer in a file the test writes."""
    def read():
        try:
            with open(path) as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return None
    return read


class Quiet:
    """Pure (self-tested): the stall arithmetic over (t, bytes) samples. `quiet(t)` is how
    long the counter has grown by less than the floor, measured from the earliest sample
    still inside that stretch — conservative by at most one poll."""

    def __init__(self, floor):
        self.floor, self.samples, self.j, self.longest = floor, [], 0, 0.0

    def add(self, t, b):
        if self.samples and b < self.samples[-1][1]:
            self.samples, self.j = [], 0   # the counter restarted: a new stretch
        self.samples.append((t, b))
        while self.samples[-1][1] - self.samples[self.j][1] >= self.floor:
            self.j += 1
        q = t - self.samples[self.j][0]
        self.longest = max(self.longest, q)
        return q

    def total(self):
        return self.samples[-1][1] - self.samples[0][1] if self.samples else None

    def in_last(self, window):
        """Bytes received over the last `window` seconds (from the latest sample at or
        before its start; the whole run when shorter)."""
        if not self.samples:
            return None
        t_end, b_end = self.samples[-1]
        base = self.samples[0][1]
        for t, b in self.samples:
            if t <= t_end - window:
                base = b
            else:
                break
        return b_end - base


def stop_group(proc, grace):
    """TERM the whole group, wait `grace` for its leader, then KILL whatever is left."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        if sig == signal.SIGTERM:
            try:
                proc.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                pass
    proc.wait()


def follow(cmd, what, counter, unread, stall=STALL_S, floor=FLOOR_BYTES, max_s=None,
           poll=POLL_S, grace=GRACE_S, clock=time.monotonic, source="the counter"):
    """Run `cmd` to one of three ends. Returns the report dict (see the module docstring).
    `counter` is a reader (-> int | None); `unread` is the reason it cannot be read at all,
    or None; `source` names the counter in an unread line."""
    t0 = clock()
    q = Quiet(floor)
    proc = subprocess.Popen(cmd, start_new_session=True)
    outcome, quiet = None, 0.0
    while True:
        rc = proc.poll()
        now = clock()
        if unread is None:
            b = counter()
            if b is None:
                unread = ("%s stopped answering after %s" % (source, fmt_dur(now - t0))
                          if q.samples else "%s did not answer" % source)
            else:
                quiet = q.add(now, b)
        if rc is not None:
            outcome = "done"
            break
        if unread is None and quiet >= stall:
            outcome = "stalled"
            break
        if max_s and now - t0 >= max_s:
            outcome = "timed-out"
            break
        try:
            proc.wait(timeout=poll)   # wakes the moment the command ends
        except subprocess.TimeoutExpired:
            pass
    if outcome != "done":
        stop_group(proc, grace)
    secs = clock() - t0
    rc = proc.returncode
    rep = {"what": what, "outcome": outcome, "seconds": round(secs, 1),
           "rc": (rc if rc >= 0 else 128 - rc) if outcome == "done" else STOPPED_RC,
           "bytes": q.total() if unread is None else None,
           "last_window_bytes": q.in_last(stall) if unread is None else None,
           "longest_quiet_s": round(q.longest, 1) if unread is None else None,
           "stall_s": stall, "floor_bytes": floor, "max_s": max_s, "unread": unread}
    rep["line"] = say(rep)
    return rep


def say(rep) -> str:
    """Pure (self-tested): the one line, verdict first — a reason cut at 200 characters
    still says what happened."""
    what, window = rep["what"], fmt_dur(rep["stall_s"])
    if rep["outcome"] == "stalled":
        return ("[follow] %s: download STALLED — %s in the last %s (%s over %s); "
                "stopped its process group" % (what, fmt_bytes(rep["last_window_bytes"]),
                                               window, fmt_bytes(rep["bytes"]),
                                               fmt_dur(rep["seconds"])))
    if rep["outcome"] == "timed-out":
        moving = ("still moving — %s in the last %s, %s in all"
                  % (fmt_bytes(rep["last_window_bytes"]), window, fmt_bytes(rep["bytes"]))
                  if rep["unread"] is None else "stall unread: %s" % rep["unread"])
        return ("[follow] %s: download TIMED OUT after %s, %s; stopped its process group"
                % (what, fmt_dur(rep["max_s"]), moving))
    if rep["unread"] is not None:
        return ("[follow] %s: exit %d after %s — stall unread (%s), ceiling only"
                % (what, rep["rc"], fmt_dur(rep["seconds"]), rep["unread"]))
    return ("[follow] %s: exit %d after %s — %s in, longest quiet stretch %s"
            % (what, rep["rc"], fmt_dur(rep["seconds"]), fmt_bytes(rep["bytes"]),
               fmt_dur(rep["longest_quiet_s"])))


def _self_test():
    """Every end fired once, with real processes and a counter the test writes."""
    fails, ran = [], [0]

    def check(name, got, want):
        ran[0] += 1
        if got != want:
            fails.append("%s\n      got:  %r\n      want: %r" % (name, got, want))

    check("fmt_bytes: a stall", fmt_bytes(200 * 1024), "0.2 MiB")
    check("fmt_bytes: a system", fmt_bytes(int(1.52 * (1 << 30))), "1.52 GiB")
    check("fmt_dur: seconds", fmt_dur(35), "35 s")
    check("fmt_dur: whole minutes", fmt_dur(600), "10 min")
    check("fmt_dur: kokoro's", fmt_dur(28 * 60 + 59), "28 min 59 s")
    check("fmt_dur: hours", fmt_dur(4536), "1 h 15 min")
    check("unit_of: a service", unit_of("0::/system.slice/pibuilder-fetch.service\n"),
          "pibuilder-fetch.service")
    check("unit_of: a login session is no unit to read", unit_of(
        "0::/user.slice/user-1000.slice/user@1000.service/app.slice/x.txt\n"), None)
    q = Quiet(100)
    check("Quiet: growth under the floor is quiet", [q.add(0, 0), q.add(1, 50), q.add(2, 99)],
          [0, 1, 2])
    check("Quiet: crossing the floor restarts the stretch", q.add(3, 200), 0)
    check("Quiet: the longest stretch is kept", q.longest, 2)
    check("Quiet: bytes in the last window", q.in_last(2), 150)
    check("Quiet: a counter that went backwards starts over", (q.add(4, 5), q.total()), (0, 0))

    tmp = tempfile.mkdtemp(prefix="follow-selftest-")
    ctr = os.path.join(tmp, "counter")
    fast = dict(stall=0.6, floor=100, poll=0.05, grace=2)

    def grow(step, every, until=None):
        """A shell loop that 'receives' `step` bytes every `every` s, forever or `until` s."""
        body = ("n=0; i=0; while :; do n=$((n+%d)); echo $n > %s.tmp; mv %s.tmp %s; "
                "sleep %s; i=$((i+1)); %s done"
                % (step, ctr, ctr, ctr, every,
                   "[ $i -ge %d ] && exit 0;" % int(until / every) if until else ""))
        return ["sh", "-c", body]

    def run(cmd, **kw):
        with open(ctr, "w") as f:
            f.write("0")
        return follow(cmd, "t", file_counter(ctr), None, **{**fast, **kw})

    # 1. progressing work finishes with its own code, and is never ended by the window.
    r = run(grow(1000, 0.05, until=1.5))
    check("progressing: done, rc 0, past the stall window", (r["outcome"], r["rc"],
          r["seconds"] > fast["stall"]), ("done", 0, True))
    check("progressing: the receipt names bytes and the longest quiet stretch",
          r["bytes"] > 0 and r["longest_quiet_s"] < fast["stall"], True)
    # 2. its own failure code comes back unchanged.
    check("rc: the command's own code", run(["sh", "-c", "exit 3"])["rc"], 3)
    # 3. nothing arriving is a stall, the WHOLE group stops — a grandchild included — and
    #    TERM comes first, so an EXIT trap runs.
    pidf, trapf = os.path.join(tmp, "grandchild"), os.path.join(tmp, "trapped")
    r = run(["bash", "-c", "trap 'touch %s' EXIT; sleep 60 & echo $! > %s; wait" % (trapf, pidf)])
    check("stall: outcome and exit", (r["outcome"], r["rc"]), ("stalled", STOPPED_RC))
    check("stall: ended near the window, not at a clock", r["seconds"] < 10, True)
    try:   # a zombie is gone too: in a build sandbox the orphan's reaper is the builder
        with open("/proc/%d/stat" % int(open(pidf).read())) as f:
            gone = f.read().rsplit(")", 1)[1].split()[0] == "Z"
    except (ValueError, OSError):
        gone = True
    check("stall: the grandchild is gone with its group", gone, True)
    check("stall: TERM first — the EXIT trap ran", os.path.exists(trapf), True)
    check("stall: the line leads with the verdict",
          r["line"].startswith("[follow] t: download STALLED — "), True)
    # 4. a trickle under the floor is no progress.
    check("trickle under the floor: stalled", run(grow(1, 0.05))["outcome"], "stalled")
    # 5. a trickle over the floor meets the ceiling, which says it was still moving.
    r = run(grow(1000, 0.05), max_s=1.0)
    check("ceiling: timed out", (r["outcome"], r["rc"]), ("timed-out", STOPPED_RC))
    check("ceiling: says it was still moving", "still moving" in r["line"], True)
    # 6. an unreadable counter is never a stall — only the ceiling ends the run, by name.
    os.unlink(ctr)
    r = follow(["sleep", "60"], "t", file_counter(ctr), None, max_s=1.0, **fast)
    check("unread: never a stall, the ceiling ends it", (r["outcome"], r["unread"] is not None),
          ("timed-out", True))
    check("unread: the line says so", "stall unread" in r["line"], True)
    r = follow(["true"], "t", None, "not running inside a systemd unit", **fast)
    check("unread from the start: done, ceiling only", ("ceiling only" in r["line"],
          r["bytes"]), (True, None))
    # 7. a quiet stretch shorter than the window is progress, and is measured.
    r = run(["sh", "-c", "echo 500 > {c}; sleep 0.35; echo 1000 > {c}; sleep 0.3; "
             "echo 1500 > {c}".format(c=ctr)])
    check("quiet under the window: done, the stretch measured",
          (r["outcome"], 0.2 < r["longest_quiet_s"] < fast["stall"]), ("done", True))

    for p in os.listdir(tmp):
        os.unlink(os.path.join(tmp, p))
    os.rmdir(tmp)
    if fails:
        print("manamesh-follow self-test: FAILED %d of %d" % (len(fails), ran[0]),
              file=sys.stderr)
        for f in fails:
            print("  - " + f, file=sys.stderr)
        return 1
    print("manamesh-follow self-test: %d checks green" % ran[0])
    return 0


def main(argv):
    if argv[1:] == ["--self-test"]:
        return _self_test()
    if argv[1:] == ["--numbers"]:
        # For a consumer that follows a counter it does not run (the press's Pi round reads
        # msa2's fetch and harmonia): the estate's two numbers, never a second spelling.
        print(json.dumps({"stall_s": STALL_S, "floor_bytes": FLOOR_BYTES}))
        return 0
    ap = argparse.ArgumentParser(prog="manamesh-follow", allow_abbrev=False)
    ap.add_argument("--what", required=True)
    ap.add_argument("--max", type=float, default=None, dest="max_s")
    ap.add_argument("--report")
    # The harness's seams — consumers use the estate's numbers above.
    ap.add_argument("--stall", type=float, default=STALL_S)
    ap.add_argument("--floor", type=int, default=FLOOR_BYTES)
    ap.add_argument("--poll", type=float, default=POLL_S)
    ap.add_argument("--counter-file")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv[1:])
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        ap.error("no command after --")
    if a.counter_file:
        counter, unread, source = file_counter(a.counter_file), None, a.counter_file
    else:
        counter, unit = unit_counter()
        unread = unit if counter is None else None
        source = "%s's IPIngressBytes" % unit
    rep = follow(cmd, a.what, counter, unread, stall=a.stall, floor=a.floor, max_s=a.max_s,
                 poll=a.poll, source=source)
    print(rep["line"], file=sys.stderr, flush=True)
    if a.report:
        with open(a.report, "w") as f:
            json.dump(rep, f)
    return rep["rc"]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
