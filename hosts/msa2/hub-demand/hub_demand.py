#!/usr/bin/env python3
"""hub-demand — is anyone actually looking at this feed right now?

The hub's collectors used to run forever: every 30 s, every minute, every two minutes,
all night, whether or not a browser existed. This is the gate that stops that, and the
whole mechanism rests on one observation:

    ⭐⭐ THE PAGE'S EXISTING POLL *IS* THE DEMAND SIGNAL.

No beacon, no new endpoint, no daemon. The hub pod's nginx already receives a request
every time the wall (or a phone, or nixmain) wants a feed — so each `/api/*` location
writes a one-byte line to its own log under a bind-mounted directory, and **the mtime
of that file is the answer**. Data leaves the host through a bind mount; demand arrives
through one. Nothing else changes shape.

    /var/lib/hub-demand/<feed>.log     mtime = the last time someone asked for <feed>

Two verbs:

  hub-demand due <feed> --output PATH --demand-ttl S --min-interval S [--source PATH]
      The collectors' ExecCondition. Exit 0 = do the work. Exit 1 = skip, which systemd
      records as a clean skip and NOT a failure (that is the whole reason this is an
      ExecCondition and not an ExecStartPre — a gated-off collector must never show up
      in `systemctl --failed` or page the health publisher).

      ⭐ Exit 255 = the gate could not answer: a bad feed name, an argument it refuses, a
      demand log it cannot read, a crash (`CANNOT_ANSWER`). systemd takes every exit from
      1 to 254 of an ExecCondition as that clean skip and only 255 as a failure
      (systemd.service(5), fired on msa2's 260.5), so an error that exited 2 — or Python's
      1 — rested its collector for good, nothing failed and nothing paged
      ([[hub-demand-error-reads-as-skip]]). Now the unit fails, `hosts_msa2` counts it, and
      the wall calls its payload stale rather than resting (hoststats'
      `collector_resting`). A demand log that is not there is an answer — nobody asked —
      and msa2's build refuses a gate on a feed whose log is not made at boot
      (hub-demand.nix), so a misspelt feed cannot read as nobody asking.

      A payload that is a reading of one file can name it with `--source`: while the
      feed is wanted, a source changed after the payload was written makes the run due
      however young the payload is. The board's is the deploy checkout's HEAD, which
      moves only when a landing reaches msa2 ([[board-fresh-on-open]]): the first fetch
      after a landing reads the board again, and the minimum interval still spares the
      re-reads while nothing has moved. Demand comes first all the same — a source that
      moves with nobody looking runs nothing — and a source that cannot be read runs the
      collector, which then names what it could not read rather than a skip hiding it.

      Each answer is one line, at a level of its own (`is_due`). An answer that follows
      from demand and the payload's age alone — wanted, not wanted, young enough, the
      floor — is routine, info; one another input decided, or that finds something
      missing — a moved source, a source it cannot read, a demand log that is not there —
      is notice; and a demand log that is no file at all — a link the hub's nginx could
      put in its place (`open_log`) — is a warning, and is never followed. Under systemd
      the line carries its level as sd-daemon(3)'s prefix, and
      the collectors' units keep notice and up (estate-lib's quiet-timers.nix), so a
      routine answer leaves no line: about 26,000 a day on msa2 until 2026-12-02
      ([[hub-demand-gate-lines]]). At a terminal every answer prints, as it reads.

      ⭐ So "why is this collector not running" is not read in the journal: systemd keeps
      the gate's last verdict, `systemctl status <unit>` — `Result: exec-condition` and
      the gate's whole command line, its feed and TTL — and `hub-demand status` says how
      long ago each feed was asked for. The same `due …`, run by hand, prints the answer.

  hub-demand poke <feed>
      Demand from a MACHINE. The speedtest quiet gate needs a fresh Omada sample at
      06:12 UTC, when nobody is awake to look at the wall — without this it would read
      a stale snapshot, silently decide the line was quiet, and poison the WAN baseline
      it exists to produce. Machines are allowed to want things too.

      A machine that CANNOT poke gets `due … --stale-floor S` instead: run regardless
      of demand once the payload is older than S. The reader that forced this was the
      update train's landing bar ([[train-landing-evidence]], caught live 2026-08-12;
      train retired 2026-08-18, ADR-0073) — the floor stays for the one-press update
      job, the same class of unpolled machine reader.

  hub-demand status
      What the gate currently believes, for triage.

⭐ A skipped collector leaves its payload OLD, which is correct and visible: the page's
per-card staleness marker greys the card until the first fresh run lands. What it must
never do is lie — so nothing here ever touches a payload's timestamp.
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
import time
import traceback

# Generous by default: three missed polls rather than one. A single dropped request
# (a wifi hiccup on the wall) must not stall a collector for a whole cycle.
DEFAULT_TTL = 90.0
# One byte per request adds up to a few kB a day; truncating in place is safe because
# nginx holds the file O_APPEND — it keeps writing at the new end. Never DELETE it:
# nginx would go on writing to the unlinked inode and the mtime would freeze, which
# reads exactly like "nobody is looking" forever.
MAX_LOG_BYTES = 64 * 1024

# The levels a line is written at, syslog's numbers (sd-daemon(3)).
ERR, WARNING, NOTICE, INFO = 3, 4, 5, 6

# What every verb exits with when it cannot answer (module docstring, `due`): the one exit an
# ExecCondition fails its unit with. Never 1 or 2, which systemd reads there as a skip.
CANNOT_ANSWER = 255


def to_journal(stream) -> bool:
    """Whether `stream` is the journal. systemd names the stream it connected in
    $JOURNAL_STREAM as `<device>:<inode>` (systemd.exec(5)) — its documented way for a
    program to tell; in a collector's ExecCondition stdout and stderr are one stream, and
    it is that one (measured on msa2, 2026-12-02). Anything else — a terminal, a pipe —
    is not, and its lines print as they read."""
    want = os.environ.get("JOURNAL_STREAM")
    if not want:
        return False
    try:
        st = os.fstat(stream.fileno())
    except (OSError, ValueError, AttributeError):
        return False
    return want == f"{st.st_dev}:{st.st_ino}"


def say(level: int, text: str, stream=None) -> None:
    """One line at `level`: in the journal it carries the level as sd-daemon(3)'s prefix,
    which journald files it at, and a unit's LogLevelMax= then keeps or drops it."""
    stream = sys.stdout if stream is None else stream
    print((f"<{level}>" if to_journal(stream) else "") + text, file=stream)


def demand_path(directory: str, feed: str) -> str:
    if not feed or "/" in feed or feed.startswith("."):
        raise ValueError(f"bad feed name: {feed!r}")
    return os.path.join(directory, f"{feed}.log")


def age_of(path: str) -> float | None:
    """Seconds since `path` was last written, or None if it does not exist."""
    try:
        return max(0.0, time.time() - os.stat(path).st_mtime)
    except OSError:
        return None


def mtime_of(path: str) -> float | None:
    """When `path` was last written, or None if it cannot be read."""
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


class NotALog(OSError):
    """What stands where a demand log belongs is not a regular file."""


def kind_of(mode: int) -> str:
    return ("a link" if stat.S_ISLNK(mode) else "a directory" if stat.S_ISDIR(mode)
            else "a pipe" if stat.S_ISFIFO(mode) else "a socket" if stat.S_ISSOCK(mode)
            else "a device")


def open_log(path: str, flags: int) -> int:
    """A descriptor for the demand log at `path` itself, never for what a link in its
    place leads to.

    ⭐ The logs' folder belongs to the hub container's nginx (uid 60) and is bound into it
    read-write, while seven of msa2's collectors run this gate as root over the whole
    host: a link put in a log's place would have root empty, stamp or create whatever it
    leads to ([[hub-demand-root-follows-links]]). O_NOFOLLOW refuses a link as the path's
    last part — the folder before it is the bind's source, which the container cannot
    swap — O_NONBLOCK keeps a pipe in the log's place from hanging the open, and what
    opens must be a regular file. A hard link is no way round it: `fs.protected_hardlinks`
    lets uid 60 link only a file it may write already. Raises OSError — NotALog among them.
    """
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o644)
    try:
        mode = os.fstat(fd).st_mode
        if not stat.S_ISREG(mode):
            raise NotALog(f"{path} is {kind_of(mode)}")
    except BaseException:
        os.close(fd)
        raise
    return fd


def demand_age_of(path: str) -> float | None:
    """Seconds since the demand log at `path` was last written — its own clock, read
    without following a link (`open_log`) — or None if nothing is there. Raises NotALog
    when what is there is not a regular file, and OSError when it cannot be looked at:
    absent and unread are two answers, and only the first is nobody asking."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode):
        raise NotALog(f"{path} is {kind_of(st.st_mode)}")
    return max(0.0, time.time() - st.st_mtime)


def truncate_if_large(path: str, limit: int = MAX_LOG_BYTES) -> None:
    """Keep the log small WITHOUT touching the clock it carries.

    ⭐ Truncating updates mtime, and mtime IS the demand signal — so a naive truncate
    would look exactly like a fresh request and keep the collector awake with nobody
    watching. The timestamps are restored afterwards. (Caught by its own test.) All of it
    goes through the one descriptor `open_log` gives, so nothing a link leads to is
    emptied or stamped; what it will not open is left alone, and `is_due` has said why.
    """
    try:
        fd = open_log(path, os.O_RDWR)
    except OSError:
        return
    try:
        st = os.fstat(fd)
        if st.st_size <= limit:
            return
        os.ftruncate(fd, 0)
        os.utime(fd, ns=(st.st_atime_ns, st.st_mtime_ns))
    except OSError:
        pass
    finally:
        os.close(fd)


def is_due(directory: str, feed: str, ttl: float,
           output: str | None = None, min_interval: float = 0.0,
           stale_floor: float = 0.0, source: str | None = None) -> tuple[bool, str, int]:
    """(should the collector run, why, the level `why` is written at).

    The level is INFO for an answer that follows from demand and the payload's age alone
    — the gate doing what it is for at every tick, tens of thousands of times a day — and
    NOTICE for one another input decided or that finds something missing (module
    docstring, `due`). The collectors' units drop INFO.
    """
    # ⭐ The staleness FLOOR outranks demand ([[train-landing-evidence]], 2026-08-12):
    # a feed with a MACHINE consumer that cannot poke must never starve. Found live
    # with the retired update train: its landing bar read evidence frozen at "last
    # wanted 2253 s ago" the moment Daniel stopped watching the wall — every
    # unattended landing would have parked unknown. The floor bounds idle staleness
    # at ~stale_floor while viewers still buy the fast demand-gated cadence; the
    # one-press update job is the class's next member.
    if output and stale_floor > 0:
        data_age = age_of(output)
        if data_age is None or data_age > stale_floor:
            return True, (f"{feed} floor: payload "
                          + ("missing" if data_age is None else f"{data_age:.0f}s old")
                          + f" (floor {stale_floor:.0f}s)"), INFO
    path = demand_path(directory, feed)
    try:
        demand_age = demand_age_of(path)
    except NotALog as exc:
        # Nothing the estate declares puts anything but a file here, and the folder is the
        # hub container's to write in: never followed, never run on (`open_log`).
        return False, f"{exc} where {feed}'s demand log belongs: not followed", WARNING
    if demand_age is None:
        # Not routine: every declared feed's log is made at boot (hub-demand.nix), so one
        # that is not there was deleted — and a deleted log is the silent idle forever.
        return False, f"nobody has ever asked for {feed}", NOTICE
    if demand_age > ttl:
        return False, f"{feed} last wanted {demand_age:.0f}s ago (ttl {ttl:.0f}s)", INFO

    if output and min_interval > 0:
        data_age = age_of(output)
        if data_age is not None and data_age < min_interval:
            # ⭐ A payload read before its source last changed is out of date however young
            # it is (module docstring, `--source`). Compared as two mtimes, never as two ages
            # each taken at its own instant. What it cannot see: a read that overlaps the
            # source's change is written after it, so it is trusted until the minimum passes.
            if source:
                src, out = mtime_of(source), mtime_of(output)
                if src is None:
                    return True, (f"{feed} wanted {demand_age:.0f}s ago, and its source "
                                  f"{source} could not be read"), NOTICE
                # A landing reached the checkout while the page is read — a couple a day — and
                # this line says why a payload younger than its minimum was read again
                # (Daniel, 2026-12-02: kept at notice).
                if out is None or src > out:
                    return True, (f"{feed} wanted {demand_age:.0f}s ago, and its source moved "
                                  f"{max(0.0, time.time() - src):.0f}s ago, after its data "
                                  f"({data_age:.0f}s old)"), NOTICE
            return False, (f"{feed} is wanted, and its data is {data_age:.0f}s old "
                           f"(< {min_interval:.0f}s)"
                           + (", its source not moved since" if source else "")), INFO
    return True, f"{feed} wanted {demand_age:.0f}s ago", INFO


def cmd_due(args: argparse.Namespace) -> int:
    ok, why, level = is_due(args.dir, args.feed, args.demand_ttl,
                            args.output, args.min_interval, args.stale_floor, args.source)
    truncate_if_large(demand_path(args.dir, args.feed), args.max_log)
    # Printed either way, at its level: a routine answer leaves the journal, by the units'
    # LogLevelMax=, and stays on a terminal (module docstring, `due`).
    say(level, ("running: " if ok else "skipping: ") + why)
    return 0 if ok else 1


def cmd_poke(args: argparse.Namespace) -> int:
    path = demand_path(args.dir, args.feed)
    try:
        os.makedirs(args.dir, exist_ok=True)
        # Created as this file, never through a link in its place (`open_log`).
        fd = open_log(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
        try:
            os.utime(fd, None)
        finally:
            os.close(fd)
    except OSError as exc:
        print(f"cannot poke {path}: {exc}", file=sys.stderr)
        return 1
    print(f"poked {args.feed}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    try:
        entries = sorted(f for f in os.listdir(args.dir) if f.endswith(".log"))
    except OSError as exc:
        print(f"no demand directory: {exc}", file=sys.stderr)
        return 1
    if not entries:
        print("nothing has ever been asked for")
        return 0
    for name in entries:
        feed = name[: -len(".log")]
        try:
            age = demand_age_of(os.path.join(args.dir, name))
        except NotALog as exc:
            print(f"{feed:10s} {exc}: not followed")
            continue
        except OSError as exc:
            print(f"{feed:10s} could not be read: {exc.strerror or exc}")
            continue
        print(f"{feed:10s} last wanted {age:.0f}s ago" if age is not None
              else f"{feed:10s} unknown")
    return 0


class Parser(argparse.ArgumentParser):
    """argparse's parser, but an argument it refuses is the gate not answering: argparse exits
    2, which an ExecCondition reads as a skip (module docstring, `due`). The verbs' parsers
    are of this class too — `add_subparsers` makes them of its parser's own."""

    def error(self, message: str):
        self.print_usage(sys.stderr)
        say(ERR, f"ERROR: {self.prog}: {message}", sys.stderr)
        self.exit(CANNOT_ANSWER)


def main(argv: list[str] | None = None) -> int:
    """The verb's own exit, or CANNOT_ANSWER, said at err, for any error on its way: a bad feed
    name and a log it cannot read in one line, a fault of the gate's own with its traceback. An
    argument it refuses exits CANNOT_ANSWER from the parser (`Parser`)."""
    ap = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="/var/lib/hub-demand",
                    help="where the pod's nginx records demand (default: %(default)s)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    due = sub.add_parser("due", help="ExecCondition: exit 0 to run, 1 to skip,"
                                     " 255 when it cannot answer")
    due.add_argument("feed")
    due.add_argument("--demand-ttl", type=float, default=DEFAULT_TTL,
                     help="how recently the feed must have been asked for (seconds)")
    due.add_argument("--output", help="the collector's payload — its age is the other half")
    due.add_argument("--min-interval", type=float, default=0.0,
                     help="skip while the payload is younger than this (seconds)")
    due.add_argument("--stale-floor", type=float, default=0.0,
                     help="run REGARDLESS of demand once the payload is older than this"
                          " — for feeds with a machine consumer that cannot poke")
    due.add_argument("--source", metavar="PATH",
                     help="the file the payload is a reading of: while the feed is wanted, run"
                          " once it changed after the payload was written, however young the"
                          " payload is")
    due.add_argument("--max-log", type=int, default=MAX_LOG_BYTES,
                     help=argparse.SUPPRESS)
    due.set_defaults(func=cmd_due)

    poke = sub.add_parser("poke", help="mark a feed as wanted (machine consumers)")
    poke.add_argument("feed")
    poke.set_defaults(func=cmd_poke)

    sub.add_parser("status", help="what the gate currently believes").set_defaults(
        func=cmd_status)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:
        say(ERR, f"ERROR: {exc}", sys.stderr)
    except Exception:
        say(ERR, "ERROR: the gate failed:", sys.stderr)
        traceback.print_exc()
    return CANNOT_ANSWER


if __name__ == "__main__":
    # Python's own exit for an exception that escapes is 1, a skip to systemd: whatever gets past
    # main() — saying an error that fails itself, a stream that is gone — still exits 255.
    try:
        code = main()
    except SystemExit:
        raise
    except BaseException:
        code = CANNOT_ANSWER
    raise SystemExit(code)
