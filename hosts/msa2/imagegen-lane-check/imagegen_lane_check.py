#!/usr/bin/env python3
"""imagegen-lane-check — the verdict behind the `services_imagegen-lane` Gatus row (ADR-0088 §5).

Run by hosts/msa2/imagegen-lane-reporter.nix every ~5 min:

    imagegen-lane-check /var/lib/imagegen/state/session.json /var/lib/hoststats/latest.json imagegen 43200 \
        /var/lib/imagegen-nextcloud-ring/state.json

Prints ONE line on stdout: empty = healthy, anything else = the error string Gatus shows. Exit 0
either way; a crash exits non-zero and the reporter pushes `checker-crashed` (the tts-lane-check
rule: the reporter reads the status, not just the output, so a broken checker never pushes green).

WHY THIS ROW EXISTS. imagegen is the one consumer that HOLDS the card while a person works, and the
estate's hold alarm cannot tell an abandoned session from a working one — any open DRM fd counts
as a holder, which is right for a job and blind for a session (hosts/msa2/gpu-hold-reporter.nix
names that gap as "the consumer's own"). So the session's own state file is the witness: the
supervisor rewrites it on every change and on a 30 s heartbeat, idle or not
(app/imagegen/supervisor/records.py), and this check reads what the session says about itself,
then asks the card queue whether it agrees.

Verdicts, in the order they are tested:
  state-unread-<Error>                    the state file exists and could not be read
  state-unstamped                         ...or carries no usable `updated`
  state-stale-<N>s                        the supervisor stopped writing: dead, or wedged
  session-<id>-held-<H>h-past-its-backstop  a session outlived its declared backstop plus the slack
  overdue-<clock>-<N>m-<id>               a clock the session itself published passed and nothing ended
  starting-<N>m-<id> / stopping-<N>m-<id> / selftest-<N>m-<id>
                                          a state that lasts seconds (a minute, for the self-test) has lasted far longer
  card-held-but-state-<state>             the queue says imagegen has a ticket, the session says it does not
  session-up-without-a-ticket             ...or the reverse: a model on the card outside the queue
  holder-unread-<why>                     the queue could not be asked — unread, never fine
  session-<reason>-<N>m-<id>              the last session ended by the ENGINE's fault, recently
  selftest-DIFFERENT-<N>h                 one seed drew two pictures — stays red until a self-test passes
  selftest-unread-<N>m                    the self-test could not look, recently
and, from the Nextcloud ring's own record (ADR-0094, hosts/msa2/imagegen-nextcloud-ring.nix):
  ring-unread-<Error> / ring-unstamped    the record exists and could not be read
  ring-silent-<N>m                        no run for an hour: the ring and its 15-min backstop are not running
  ring-failed-<N>m-<detail>               telling Nextcloud has failed for 20 min — renders stop showing up
  ring-deferred-<N>m-<detail>             Nextcloud (or the tank) not there to be told for two hours
  ring-result-<x>                         a result this check does not know — a refusal, never fine

THE RING IS BOUNDED BECAUSE THIS ROW PAGES ON ITS FIRST RED PUSH. A deploy, a Nextcloud restart or a
single failed scan is retried by the next ring or the backstop before it can page; no record at all is
a ring that has never run (the first minutes after its deploy) and is not red.

ABSENT IS NOT FAILED. No state file at all is a pod that has never started (a fresh box, a first
deploy) and is not this alarm's business — the door's own Gatus row covers a pod that is down.

WHAT ENDS BY ITSELF AND WHAT DOES NOT. A refused or crashed session clears after
FAILED_WINDOW_S, tts-lane's rule: long enough to be seen, short enough that the next good session
is not judged by the last bad one. A DIFFERENT self-test never clears by the clock: it says the
runtime gives wrong answers (hosts/msa2/dgpu.md), and only a passing self-test takes that back.
"""

import datetime
import json
import re
import sys
import time

# The supervisor's heartbeat is 30 s; the wall's readers call a state file that stopped moving for
# 600 s a consumer that died mid-job (hoststats), and this check agrees with them.
STALE_S = 600
# hoststats rewrites its snapshot every few seconds; older than this it is not evidence.
SNAPSHOT_STALE_S = 900
# Past its backstop a session takes no new prompt and ends with the RUNNING one — which may be a long
# render. The same two hours tts-lane gives any wait.
BACKSTOP_SLACK_S = 7200
# A published clock (idle, tab) that passed this long ago with the session still up: the supervisor's
# loop is not running while its heartbeat is. Five reporter-independent minutes; the tick is 1 s.
OVERDUE_S = 300
# ComfyUI answers 5-8 s after its start and is reaped in seconds [measured on the bench, 2026-09-17];
# the supervisor itself gives up a start after 300 s.
TRANSITION_S = 900
# The self-test is two cold renders, each with a 900 s budget of its own (supervisor/config.py).
SELFTEST_S = 2400
# The queue and the state file are written by different processes; a ticket taken or released a
# moment ago may be in one and not yet in the other.
AGREE_GRACE_S = 300
FAILED_WINDOW_S = 1800
ENGINE_FAULTS = ("crashed", "refused")
HOLDING = ("starting", "up", "draining", "stopping", "selftest")
# The Nextcloud ring runs on every receipt and on a backstop 15 min after its last run ended.
RING_SILENT_S = 3600        # four backstops missed
RING_FAILED_S = 1200        # failing since before a backstop could have cleared it
RING_DEFERRED_S = 7200      # Nextcloud or the tank not there to be told for two hours
RING_RESULTS = ("ok", "failed", "deferred")


def _snapshot_queue(snap_path, now):
    """hoststats' relay of the card queue: (list, when it was collected, "") or (None, None, why)."""
    try:
        with open(snap_path) as fh:
            snap = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, None, "hoststats-%s" % type(exc).__name__
    try:
        stamp = str(snap.get("collected_at") or "").replace("Z", "+00:00")
        taken = int(datetime.datetime.fromisoformat(stamp).timestamp())
    except (AttributeError, TypeError, ValueError):
        return None, None, "hoststats-unstamped"
    if now - taken > SNAPSHOT_STALE_S:
        return None, None, "hoststats-stale-%ds" % (now - taken)
    gpu = snap.get("gpu")
    queue = gpu.get("queue") if isinstance(gpu, dict) else None
    if not isinstance(queue, list):
        return None, None, "no-queue-in-hoststats"
    return queue, taken, ""


def _safe(text, limit=60):
    """A detail the ring recorded, made fit for Gatus's error string (and the reporter's URL)."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(text or ""))[:limit].strip("-") or "none"


def _ring(ring_path, now):
    """The Nextcloud ring's own record (ADR-0094): '' or one verdict."""
    if ring_path is None:
        return ""
    try:
        with open(ring_path) as fh:
            r = json.load(fh)
    except FileNotFoundError:
        return ""                      # never ran: the minutes after its deploy, or a fresh box
    except (OSError, ValueError) as exc:
        return "ring-unread-%s" % type(exc).__name__
    if not isinstance(r, dict) or not isinstance(r.get("at"), int):
        return "ring-unstamped"
    quiet = int(now - r["at"])
    if quiet > RING_SILENT_S:
        return "ring-silent-%dm" % (quiet // 60)
    result = r.get("result")
    if result not in RING_RESULTS:
        return "ring-result-%s" % _safe(result)
    if result == "ok":
        return ""
    since = r.get("pending_since")
    if not isinstance(since, int):
        return "ring-%s-unstamped" % result
    bound = RING_FAILED_S if result == "failed" else RING_DEFERRED_S
    if now - since > bound:
        return "ring-%s-%dm-%s" % (result, (now - since) // 60, _safe(r.get("detail")))
    return ""


def verdict(state_path, snap_path, who, max_s, now=None, ring_path=None):
    now = time.time() if now is None else now
    return ",".join(v for v in (_session(state_path, snap_path, who, max_s, now), _ring(ring_path, now)) if v)


def _session(state_path, snap_path, who, max_s, now):
    try:
        with open(state_path) as fh:
            st = json.load(fh)
    except FileNotFoundError:
        return ""                      # never started: not this alarm's business
    except (OSError, ValueError) as exc:
        return "state-unread-%s" % type(exc).__name__
    if not isinstance(st, dict):
        return "state-unread-NotAnObject"
    if not isinstance(st.get("updated"), int):
        return "state-unstamped"
    quiet = int(now - st["updated"])
    if quiet > STALE_S:
        return "state-stale-%ds" % quiet

    out = []
    state = st.get("state")
    s = st.get("session") if isinstance(st.get("session"), dict) else None
    sid = str(s.get("id"))[:8] if s else ""

    if s is not None:
        held = s.get("held_since")
        if isinstance(held, int) and now - held > max_s + BACKSTOP_SLACK_S:
            out.append("session-%s-held-%dh-past-its-backstop" % (sid, (now - held - max_s) // 3600))
        if state == "up":
            for clock, at in sorted((s.get("deadlines") or {}).items()):
                if clock != "max" and isinstance(at, int) and now - at > OVERDUE_S:
                    out.append("overdue-%s-%dm-%s" % (clock, (now - at) // 60, sid))
        since = st.get("since")
        bound = {"starting": TRANSITION_S, "stopping": TRANSITION_S, "selftest": SELFTEST_S}.get(state)
        if bound is not None and isinstance(since, int) and now - since > bound:
            out.append("%s-%dm-%s" % (state, (now - since) // 60, sid))

    # Does the card queue agree with what the session says about itself? The two are written by
    # different processes at different moments, so each disagreement is judged by the SNAPSHOT'S own
    # time, never by now: a snapshot taken before the session ended (or began) is not evidence about
    # after it, however fresh it still counts as.
    queue, taken, why = _snapshot_queue(snap_path, now)
    if queue is None:
        out.append("holder-unread-%s" % why)
    else:
        mine = [t for t in queue if isinstance(t, dict) and t.get("who") == who]
        since = st.get("since")
        if mine and s is None and isinstance(since, int) and taken - since > AGREE_GRACE_S:
            out.append("card-held-but-state-%s" % state)
        if not mine and state in HOLDING and s is not None:
            held = s.get("held_since")
            if isinstance(held, int) and taken - held > AGREE_GRACE_S:
                out.append("session-up-without-a-ticket")

    end = st.get("last_end")
    if isinstance(end, dict) and end.get("reason") in ENGINE_FAULTS and isinstance(end.get("at"), int):
        age = int(now - end["at"])
        if 0 <= age <= FAILED_WINDOW_S:
            out.append("session-%s-%dm-%s" % (end["reason"], age // 60, str(end.get("session"))[:8]))

    test = st.get("selftest")
    if isinstance(test, dict) and isinstance(test.get("at"), int):
        age = int(now - test["at"])
        if test.get("verdict") == "DIFFERENT":
            out.append("selftest-DIFFERENT-%dh" % (age // 3600))
        elif test.get("verdict") == "unread" and 0 <= age <= FAILED_WINDOW_S:
            out.append("selftest-unread-%dm" % (age // 60))

    return ",".join(out)


def main(argv):
    if len(argv) != 5:
        sys.stderr.write("usage: imagegen-lane-check STATE_FILE HOSTSTATS SESSION_WHO SESSION_MAX_S RING_STATE\n")
        return 2
    print(verdict(argv[0], argv[1], argv[2], int(argv[3]), ring_path=argv[4]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
