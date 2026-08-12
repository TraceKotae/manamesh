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

  hub-demand due <feed> --output PATH --demand-ttl S --min-interval S
      The collectors' ExecCondition. Exit 0 = do the work. Exit 1 = skip, which systemd
      records as a clean skip and NOT a failure (that is the whole reason this is an
      ExecCondition and not an ExecStartPre — a gated-off collector must never show up
      in `systemctl --failed` or page the health publisher).

  hub-demand poke <feed>
      Demand from a MACHINE. The speedtest quiet gate needs a fresh Omada sample at
      06:12 UTC, when nobody is awake to look at the wall — without this it would read
      a stale snapshot, silently decide the line was quiet, and poison the WAN baseline
      it exists to produce. Machines are allowed to want things too.

      A machine that CANNOT poke gets `due … --stale-floor S` instead: run regardless
      of demand once the payload is older than S. The update train reads `host` from
      its exec sandbox (no path to this directory by design), and its landing bar
      starves without it ([[train-landing-evidence]], caught live 2026-08-12).

  hub-demand status
      What the gate currently believes, for triage.

⭐ A skipped collector leaves its payload OLD, which is correct and visible: the page's
per-card staleness marker greys the card until the first fresh run lands. What it must
never do is lie — so nothing here ever touches a payload's timestamp.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

# Generous by default: three missed polls rather than one. A single dropped request
# (a wifi hiccup on the wall) must not stall a collector for a whole cycle.
DEFAULT_TTL = 90.0
# One byte per request adds up to a few kB a day; truncating in place is safe because
# nginx holds the file O_APPEND — it keeps writing at the new end. Never DELETE it:
# nginx would go on writing to the unlinked inode and the mtime would freeze, which
# reads exactly like "nobody is looking" forever.
MAX_LOG_BYTES = 64 * 1024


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


def truncate_if_large(path: str, limit: int = MAX_LOG_BYTES) -> None:
    """Keep the log small WITHOUT touching the clock it carries.

    ⭐ Truncating updates mtime, and mtime IS the demand signal — so a naive truncate
    would look exactly like a fresh request and keep the collector awake with nobody
    watching. The timestamps are restored afterwards. (Caught by its own test.)
    """
    try:
        st = os.stat(path)
        if st.st_size <= limit:
            return
        with open(path, "r+") as fh:
            fh.truncate(0)
        os.utime(path, (st.st_atime, st.st_mtime))
    except OSError:
        pass


def is_due(directory: str, feed: str, ttl: float,
           output: str | None = None, min_interval: float = 0.0,
           stale_floor: float = 0.0) -> tuple[bool, str]:
    """(should the collector run, why). The `why` is what lands in the journal."""
    # ⭐ The staleness FLOOR outranks demand ([[train-landing-evidence]], 2026-08-12):
    # a feed with a MACHINE consumer that cannot poke (the update train reads `host`
    # from its exec sandbox — no path to this directory by design) must never starve.
    # Found live: the train's landing bar read evidence frozen at "last wanted 2253 s
    # ago" the moment Daniel stopped watching the wall — every unattended landing
    # would have parked unknown. The floor bounds idle staleness at ~stale_floor
    # while viewers still buy the fast demand-gated cadence.
    if output and stale_floor > 0:
        data_age = age_of(output)
        if data_age is None or data_age > stale_floor:
            return True, (f"{feed} floor: payload "
                          + ("missing" if data_age is None else f"{data_age:.0f}s old")
                          + f" (floor {stale_floor:.0f}s)")
    path = demand_path(directory, feed)
    demand_age = age_of(path)
    if demand_age is None:
        return False, f"nobody has ever asked for {feed}"
    if demand_age > ttl:
        return False, f"{feed} last wanted {demand_age:.0f}s ago (ttl {ttl:.0f}s)"

    if output and min_interval > 0:
        data_age = age_of(output)
        if data_age is not None and data_age < min_interval:
            return False, (f"{feed} is wanted, and its data is {data_age:.0f}s old "
                           f"(< {min_interval:.0f}s)")
    return True, f"{feed} wanted {demand_age:.0f}s ago"


def cmd_due(args: argparse.Namespace) -> int:
    ok, why = is_due(args.dir, args.feed, args.demand_ttl,
                     args.output, args.min_interval, args.stale_floor)
    truncate_if_large(demand_path(args.dir, args.feed), args.max_log)
    # Journalled either way: "why is this collector not running" must be answerable
    # without reading this file.
    print(("running: " if ok else "skipping: ") + why)
    return 0 if ok else 1


def cmd_poke(args: argparse.Namespace) -> int:
    path = demand_path(args.dir, args.feed)
    try:
        os.makedirs(args.dir, exist_ok=True)
        with open(path, "a"):
            os.utime(path, None)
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
        age = age_of(os.path.join(args.dir, name))
        print(f"{feed:10s} last wanted {age:.0f}s ago" if age is not None
              else f"{feed:10s} unknown")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default="/var/lib/hub-demand",
                    help="where the pod's nginx records demand (default: %(default)s)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    due = sub.add_parser("due", help="ExecCondition: exit 0 to run, 1 to skip")
    due.add_argument("feed")
    due.add_argument("--demand-ttl", type=float, default=DEFAULT_TTL,
                     help="how recently the feed must have been asked for (seconds)")
    due.add_argument("--output", help="the collector's payload — its age is the other half")
    due.add_argument("--min-interval", type=float, default=0.0,
                     help="skip while the payload is younger than this (seconds)")
    due.add_argument("--stale-floor", type=float, default=0.0,
                     help="run REGARDLESS of demand once the payload is older than this"
                          " — for feeds with a machine consumer that cannot poke"
                          " (the update train's landing evidence)")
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
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
