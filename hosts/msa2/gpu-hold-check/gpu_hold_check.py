#!/usr/bin/env python3
"""gpu-hold-check — the verdict behind the `hosts_msa2-gpu` Gatus row (ADR-0083 §5).

Run by hosts/msa2/gpu-hold-reporter.nix every ~5 min:

    gpu-hold-check /var/lib/hoststats/latest.json /var/lib/gpu-hold-reporter

Reads hoststats' snapshot — never the card (ADR-0083 §5: one reader on this estate, and a
second poller would be the second thing able to wake it) — and prints ONE line on stdout:
empty = healthy, anything else = the error string Gatus shows. Exit 0 either way; a crash
exits non-zero and the reporter pushes `checker-crashed` (it reads the status, not just the
output, so a broken checker can never push green).

Verdicts, in the order they are tested:
  hoststats-unread-<Error> / hoststats-not-an-object / hoststats-unstamped
  hoststats-stale-<N>s                the collector is not running at all (> STALE_S)
  no-gpu-block / gpu-unread           the collector lost the card, or could not look
  wake-error-see-dgpu-md-rules-3-4    a wake FAILED; nothing but a reboot recovers it
  awake-<A>m-nobody-holding-<H>m      the card `loaded` with no DRM client for >= NOBODY_S
  hold-memory-unwritable-<Error> / hold-memory-corrupt   this checker's own memory failed

THE ONE CONDITION THAT NEEDS MEMORY. "Awake with nobody holding it for more than five
minutes" cannot be read off a single snapshot: a residence ends with the last handle
closing and the card draining into BACO over the next seconds, so a tick that lands in
that window sees `loaded` and no holders — a card being released, not a stuck one. The
first version measured `awake_s` (time since the WAKE) against the threshold and read a
45-minute residence's normal release as a 45-minute stuck hold (2026-09-09 17:11Z,
[[gpu-hold-alarm-release-red]]). So an unheld sighting is REMEMBERED (`unheld-since` in
the state dir, this checker's wall clock) and only a sighting that has persisted past
NOBODY_S is a verdict; a held or asleep card forgets it. With the reporter's 5-minute
timer that is two consecutive unheld ticks, and with Gatus's failure-threshold of 2 a
stuck card reaches anyone about fifteen minutes after its last handle closed.

A memory that cannot be written is a verdict, not a pass: a checker whose stamp never
lands would see a "first sighting" for ever and never red on the exact card it exists to
catch (CLAUDE.md: a probe that could not look reports unread, never fine).
"""

import datetime
import json
import os
import sys
import time

# hoststats refreshes every ~5 s but rests when nobody is looking (its demand gate), with a
# 120 s stale floor that runs it anyway. 15 min is well past that floor, so a file older
# than this means the collector is not running at all.
STALE_S = 900
# BACO enters ~5 s after the last handle closes. Five minutes of `loaded` with no DRM
# client is not a job finishing and not a release draining — it is something holding the
# card that is not a consumer (a stuck runtime-PM reference, or a monitor reading amdgpu
# sysfs on a timer, the precise regression this arc must not ship).
NOBODY_S = 300
STAMP = "unheld-since"


def _read_stamp(path):
    """The remembered first-unheld-sighting, as epoch seconds; None when there is none.

    Raises ValueError on a stamp that is not an integer — a corrupt memory is loud."""
    try:
        with open(path) as fh:
            return int(fh.read().strip())
    except FileNotFoundError:
        return None


def _write_stamp(path, now):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        fh.write("%d\n" % now)
    os.replace(tmp, path)


def _forget(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def verdict(snap_path, state_dir, now=None):
    """The one line the reporter pushes: "" when healthy, else the error string."""
    now = time.time() if now is None else now

    try:
        with open(snap_path) as fh:
            snap = json.load(fh)
    except (OSError, ValueError) as exc:
        return "hoststats-unread-%s" % type(exc).__name__
    if not isinstance(snap, dict):
        return "hoststats-not-an-object"

    try:
        stamp = str(snap.get("collected_at") or "").replace("Z", "+00:00")
        age = int(now - datetime.datetime.fromisoformat(stamp).timestamp())
    except (TypeError, ValueError):
        return "hoststats-unstamped"
    if age > STALE_S:
        return "hoststats-stale-%ds" % age

    gpu = snap.get("gpu")
    if not isinstance(gpu, dict):
        # v6 declares this key. Its absence is a collector that lost it, not a quiet card.
        return "no-gpu-block"

    state = gpu.get("state")
    if state == "error":
        return "wake-error-see-dgpu-md-rules-3-4"
    if state == "unread":
        return "gpu-unread"

    unheld = state == "loaded" and not gpu.get("holders")
    stamp_path = os.path.join(state_dir, STAMP)
    try:
        if not unheld:
            _forget(stamp_path)
            return ""
        since = _read_stamp(stamp_path)
        if since is None:
            _write_stamp(stamp_path, now)
            return ""
    except ValueError:
        return "hold-memory-corrupt"
    except OSError as exc:
        return "hold-memory-unwritable-%s" % type(exc).__name__

    unheld_s = int(now - since)
    if unheld_s >= NOBODY_S:
        awake = gpu.get("awake_s") or 0
        return "awake-%dm-nobody-holding-%dm" % (awake // 60, unheld_s // 60)
    return ""


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: gpu-hold-check SNAPSHOT STATE_DIR\n")
        return 2
    print(verdict(argv[0], argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
