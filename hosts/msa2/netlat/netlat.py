#!/usr/bin/env python3
"""netlat — how the line FEELS, as opposed to how fast it is.

The hub's WAN dials answer "how much of the pipe is in use". They do not answer the
question actually asked in a living room, which is "why is everything laggy right now" —
and the answer to that is usually latency under load, not throughput. A saturated line
and a responsive line can show identical Mbit/s.

So this measures round-trip time from msa2, and the panel puts it beside the throughput
dials on purpose: when the line chokes, the WAN ring fills AND this one reddens, and
cause sits next to effect. That is bufferbloat, and it is the single most useful number
this panel can gain.

Two targets, because "the internet is slow" and "my LAN is sick" are different problems:

  * an internet anchor (1.1.1.1) — the real answer
  * the gateway — the tiebreaker. Its RTT is sub-millisecond and boring right up until
    the moment it is not, and then it says the problem is inside the house.

Reported per target: min / p50 / p95 / jitter / loss.

  ⭐ JITTER IS IPDV (RFC 3393): the mean absolute difference between CONSECUTIVE round
  trips, not the standard deviation around the mean. They are not the same thing and
  the difference matters — a link that alternates 10 ms, 60 ms, 10 ms, 60 ms is
  horrible to use and has an unremarkable stddev.

⭐⭐ PACING, and it is deliberate (Daniel, 2026-08-03): "only ping every couple of
seconds, not at near realtime (500ms)". A wall panel is not a monitoring probe. Ten
echoes at two-second spacing = a 20 s sample per one-minute beat, which is ample for a
stable median and an honest jitter figure while putting ~10 packets a minute on the
wire. `ping` itself defaults to one per second; this is gentler than that.

⭐⭐ And it runs ONLY while the home screen is being looked at (hosts/msa2/hub-demand.nix
gates it on the `host` feed, which is what the home screen polls). Nobody watching ⇒ not
one packet leaves the house. The cost of that choice, stated plainly: this panel cannot
tell you whether the line was bad at 3 a.m. It is a NOW instrument; overnight history is
Gatus's job, not the wall's.

Stdlib only, and raw sockets rather than parsing `ping` output: the per-packet round
trips are the whole point, and a parser that silently mis-reads one locale's output
would produce plausible numbers. Needs CAP_NET_RAW, which the unit grants ambiently.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import select
import socket
import struct
import sys
import time
from datetime import datetime, timezone

SCHEMA = "netlat/v1"

ICMP_ECHO_REQUEST = 8
ICMP_ECHO_REPLY = 0
# Two seconds between echoes, ten of them: a 20 s window per minute-long beat.
DEFAULT_COUNT = 10
DEFAULT_SPACING = 2.0
# Past this a reply is not late, it is lost — and counting a 3-second straggler as a
# sample would drag the median somewhere no user would recognise.
DEFAULT_TIMEOUT = 1.5

# The jitter ring shows the WORST of the recent samples, not the latest one: a single
# calm minute should not clear the memory of a link that was unusable a moment ago, and
# jitter is precisely the fault that comes and goes. Ten samples ~= the last ten minutes
# of watching.
HISTORY_KEEP = 10
# …but only if they are actually recent. The collector is demand-gated, so "the last ten
# samples" can otherwise reach back across a whole night of nobody looking and report
# last evening's worst minute as if it were now.
HISTORY_MAX_AGE_S = 1800


def default_gateway() -> str | None:
    """This host's first hop, read from /proc/net/route.

    Discovered rather than configured: the LAN leg msa2 actually uses is the one worth
    timing, and pinning an address would quietly measure the wrong thing (or nothing)
    the day the box is replugged onto another port or VLAN — the same durability
    argument omada-stats makes for the OTHER direction.
    """
    try:
        with open("/proc/net/route") as fh:
            for line in fh.readlines()[1:]:
                parts = line.split()
                if len(parts) > 2 and parts[1] == "00000000":       # destination 0.0.0.0
                    packed = int(parts[2], 16).to_bytes(4, "little")
                    return socket.inet_ntoa(packed)
    except (OSError, ValueError):
        return None
    return None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def checksum(data: bytes) -> int:
    """The classic one's-complement sum. The kernel does not fill this in for us."""
    if len(data) % 2:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) + data[i + 1]
    total = (total >> 16) + (total & 0xFFFF)
    total += total >> 16
    return ~total & 0xFFFF


def echo_packet(ident: int, seq: int) -> bytes:
    header = struct.pack("!BBHHH", ICMP_ECHO_REQUEST, 0, 0, ident, seq)
    payload = b"manamesh-hub-netlat"
    return struct.pack("!BBHHH", ICMP_ECHO_REQUEST, 0,
                       checksum(header + payload), ident, seq) + payload


def ping(host: str, count: int = DEFAULT_COUNT, spacing: float = DEFAULT_SPACING,
         timeout: float = DEFAULT_TIMEOUT) -> dict:
    """Send `count` echoes `spacing` apart; return the round trips that came back.

    Replies are matched on (ident, seq) rather than assumed in order: a late reply from
    the PREVIOUS echo arriving during this one's window would otherwise be recorded as
    an impossibly fast round trip.
    """
    ident = os.getpid() & 0xFFFF
    rtts: list[float] = []
    sent = 0
    error: str | None = None

    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
    except PermissionError:
        return {"target": host, "error": "no CAP_NET_RAW (the unit grants it ambiently)",
                "sent": 0, "received": 0}
    except OSError as exc:
        return {"target": host, "error": str(exc)[:120], "sent": 0, "received": 0}

    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 64 * 1024)
        try:
            addr = socket.gethostbyname(host)
        except OSError as exc:
            return {"target": host, "error": f"resolve failed: {exc}", "sent": 0,
                    "received": 0}

        for seq in range(count):
            if seq:
                time.sleep(spacing)
            try:
                sock.sendto(echo_packet(ident, seq), (addr, 0))
            except OSError as exc:
                error = error or str(exc)[:120]
                continue
            sent += 1
            sent_at = time.monotonic()
            deadline = sent_at + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                ready, _, _ = select.select([sock], [], [], remaining)
                if not ready:
                    break
                packet, src = sock.recvfrom(1024)
                arrived = time.monotonic()
                if src[0] != addr or len(packet) < 28:
                    continue
                # Skip the IPv4 header (IHL is in 32-bit words) to reach the ICMP part.
                ihl = (packet[0] & 0x0F) * 4
                icmp = packet[ihl:]
                if len(icmp) < 8:
                    continue
                kind, _, _, r_ident, r_seq = struct.unpack("!BBHHH", icmp[:8])
                if kind != ICMP_ECHO_REPLY or r_ident != ident or r_seq != seq:
                    continue    # someone else's traffic, or a straggler from before
                rtts.append((arrived - sent_at) * 1000)
                break
    finally:
        sock.close()

    out = summarise(rtts, sent)
    out["target"] = host
    if error:
        out["error"] = error
    return out


def percentile(ordered: list[float], q: float) -> float:
    """Nearest-rank, because with ten samples interpolation invents precision."""
    if not ordered:
        return 0.0
    idx = min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))
    return ordered[idx]


def ipdv(rtts: list[float]) -> float | None:
    """RFC 3393 jitter: mean |difference| between CONSECUTIVE round trips.

    Deliberately not the standard deviation. A link alternating 10/60/10/60 ms is
    miserable to use and its stddev is unremarkable; its IPDV is 50.
    """
    if len(rtts) < 2:
        return None
    diffs = [abs(b - a) for a, b in zip(rtts, rtts[1:])]
    return sum(diffs) / len(diffs)


def summarise(rtts: list[float], sent: int) -> dict:
    received = len(rtts)
    loss_pct = round(100 * (sent - received) / sent) if sent else 100
    if not rtts:
        return {"sent": sent, "received": 0, "loss_pct": loss_pct}
    ordered = sorted(rtts)
    jitter = ipdv(rtts)
    return {
        "sent": sent,
        "received": received,
        "loss_pct": loss_pct,
        "min_ms": round(ordered[0], 1),
        "p50_ms": round(percentile(ordered, 0.5), 1),
        "p95_ms": round(percentile(ordered, 0.95), 1),
        "max_ms": round(ordered[-1], 1),
        # Computed in ARRIVAL order, not sorted order — consecutive means consecutive.
        "jitter_ms": None if jitter is None else round(jitter, 1),
    }


def update_history(path: str | None, jitter: float | None, now_epoch: float,
                   keep: int = HISTORY_KEEP,
                   max_age: float = HISTORY_MAX_AGE_S) -> list[list[float]]:
    """Append this sample's jitter, drop what is old or surplus, return the window.

    Kept on disk rather than in the page, because the panel reloads itself whenever a
    PR lands and the kiosk restarts on reboot — a rolling window that resets on either
    would quietly become "since the last deploy" instead of "recently".
    """
    window: list[list[float]] = []
    try:
        with open(path) as fh:                                   # type: ignore[arg-type]
            data = json.load(fh)
        if isinstance(data, list):
            window = [e for e in data
                      if isinstance(e, list) and len(e) == 2
                      and all(isinstance(v, (int, float)) for v in e)]
    except (OSError, ValueError, TypeError):
        window = []

    if jitter is not None:
        window.append([now_epoch, float(jitter)])
    window = [e for e in window if now_epoch - e[0] <= max_age][-keep:]

    if path:
        try:
            tmp = f"{path}.tmp"
            with open(tmp, "w") as fh:
                json.dump(window, fh)
            os.replace(tmp, path)
        except OSError:
            pass
    return window


def emit(payload: dict, output: str | None) -> None:
    text = json.dumps(payload, indent=2)
    if not output:
        print(text)
        return
    tmp = f"{output}.tmp"
    with open(tmp, "w") as fh:
        fh.write(text + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, output)


def snapshot(anchor: str, gateway: str | None, count: int, spacing: float,
             history: str | None = None) -> dict:
    degraded: list[str] = []
    snap: dict = {"schema": SCHEMA, "collected_at": _now(), "degraded": degraded}

    snap["internet"] = ping(anchor, count, spacing)
    if snap["internet"].get("error"):
        degraded.append(f"{anchor}: {snap['internet']['error']}")
    elif snap["internet"].get("received", 0) == 0:
        degraded.append(f"{anchor}: no replies")

    # The LAN leg is cheap (it never leaves the house) and only interesting when the
    # anchor looks bad — but measuring it always means the answer is already there when
    # it is needed, instead of a minute late.
    if gateway:
        snap["lan"] = ping(gateway, max(3, count // 3), spacing)
        if snap["lan"].get("error"):
            degraded.append(f"{gateway}: {snap['lan']['error']}")

    # The jitter ring reads the worst of the recent window; the current sample rides
    # the same ring as a tick, so a big arc with a small tick says "it was bad a minute
    # ago, it is calm now" — which is the honest picture of an intermittent link.
    net = snap["internet"]
    window = update_history(history, net.get("jitter_ms"), time.time())
    if window:
        net["jitter_max_ms"] = round(max(e[1] for e in window), 1)
        net["jitter_samples"] = len(window)
        net["jitter_window_s"] = round(window[-1][0] - window[0][0])

    snap["window_s"] = round((count - 1) * spacing, 1)
    return snap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--anchor", default="1.1.1.1", help="internet target (default: %(default)s)")
    ap.add_argument("--gateway", default="auto",
                    help="LAN tiebreaker target; 'auto' reads this host's first hop from "
                         "/proc/net/route, '' skips it (default: %(default)s)")
    ap.add_argument("--count", type=int, default=DEFAULT_COUNT)
    ap.add_argument("--spacing", type=float, default=DEFAULT_SPACING,
                    help="seconds between echoes (default: %(default)s — a wall panel "
                         "is not a monitoring probe)")
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    ap.add_argument("--history", metavar="PATH",
                    help=f"rolling jitter window (last {HISTORY_KEEP} samples, none "
                         f"older than {HISTORY_MAX_AGE_S // 60} min). Without it the "
                         "jitter ring has only the current sample to show.")
    args = ap.parse_args(argv)

    if args.count < 2:
        print("--count must be at least 2 (jitter needs consecutive samples)",
              file=sys.stderr)
        return 2
    gateway = default_gateway() if args.gateway == "auto" else (args.gateway or None)
    emit(snapshot(args.anchor, gateway, args.count, args.spacing, args.history),
         args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
