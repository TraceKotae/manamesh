#!/usr/bin/env python3
"""nextcloud-ring-check — the verdict behind the `services_nextcloud-ring` Gatus row (ADR-0094).

Run by the reporter in hosts/msa2/nextcloud-ring.nix every ~5 min, one argument per storage:

    nextcloud-ring-check imagegen=/var/lib/nextcloud-ring/imagegen/state.json [NAME=STATE_FILE ...]

Prints ONE line on stdout: empty = every ring healthy, anything else = the error string Gatus shows,
one verdict per storage that is not, comma-joined. Exit 0 either way; an argument this check does not
understand exits 2 and a crash exits non-zero, and the reporter pushes `checker-crashed` for both (it
reads the status, not just the output, so a broken checker never pushes green).

Each storage's ring writes its own record (hosts/msa2/nextcloud-ring-script.nix, `record`), and the
verdicts are named for the storage:
  <name>-unread-<Error> / <name>-unstamped   the record exists and could not be read
  <name>-silent-<N>m                          no run for an hour: the ring and its 15-min backstop are not running
  <name>-failed-<N>m-<detail>                 telling Nextcloud has failed for 20 min — new files stop showing up
  <name>-deferred-<N>m-<detail>               Nextcloud (or the tank) not there to be told for two hours
  <name>-result-<x>                           a result this check does not know — a refusal, never fine
  <name>-<result>-unstamped                   a pending result without the stamp that bounds it

BOUNDED BECAUSE THE ROW PAGES ON ITS FIRST RED PUSH. A deploy, a Nextcloud restart or a single failed
scan is retried by the next ring or the backstop before it can page. No record at all is a ring that
has never run (the minutes after its deploy, a fresh box) and is not red.
"""

import json
import re
import sys
import time

# Every ring runs on its writer's ring and on a backstop 15 min after its last run ended.
SILENT_S = 3600        # four backstops missed
FAILED_S = 1200        # failing since before a backstop could have cleared it
DEFERRED_S = 7200      # Nextcloud or the tank not there to be told for two hours
RESULTS = ("ok", "failed", "deferred")
NAME = re.compile(r"[a-z0-9-]+")


def _safe(text, limit=60):
    """A detail the ring recorded, made fit for Gatus's error string (and the reporter's URL)."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(text or ""))[:limit].strip("-") or "none"


def ring(name, path, now):
    """One storage's ring record: '' or one verdict, named for the storage."""
    try:
        with open(path) as fh:
            r = json.load(fh)
    except FileNotFoundError:
        return ""                      # never ran: the minutes after its deploy, or a fresh box
    except (OSError, ValueError) as exc:
        return "%s-unread-%s" % (name, type(exc).__name__)
    if not isinstance(r, dict) or not isinstance(r.get("at"), int):
        return "%s-unstamped" % name
    quiet = int(now - r["at"])
    if quiet > SILENT_S:
        return "%s-silent-%dm" % (name, quiet // 60)
    result = r.get("result")
    if result not in RESULTS:
        return "%s-result-%s" % (name, _safe(result))
    if result == "ok":
        return ""
    since = r.get("pending_since")
    if not isinstance(since, int):
        return "%s-%s-unstamped" % (name, result)
    bound = FAILED_S if result == "failed" else DEFERRED_S
    if now - since > bound:
        return "%s-%s-%dm-%s" % (name, result, (now - since) // 60, _safe(r.get("detail")))
    return ""


def verdict(rings, now=None):
    """rings: [(name, state_file), ...] — every storage's verdict that is not healthy, comma-joined."""
    now = time.time() if now is None else now
    return ",".join(v for v in (ring(name, path, now) for name, path in rings) if v)


def main(argv):
    rings = []
    for arg in argv:
        name, sep, path = arg.partition("=")
        if not sep or not path or not NAME.fullmatch(name):
            rings = []
            break
        rings.append((name, path))
    if not rings:
        sys.stderr.write("usage: nextcloud-ring-check NAME=STATE_FILE [NAME=STATE_FILE ...]  (NAME is [a-z0-9-])\n")
        return 2
    print(verdict(rings))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
