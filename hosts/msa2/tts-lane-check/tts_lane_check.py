#!/usr/bin/env python3
"""tts-lane-check — the verdict behind the `services_tts-lane` Gatus row (ADR-0043, §7 of
ADR-0085).

Run by hosts/msa2/tts-lane-reporter.nix every ~5 min:

    tts-lane-check /var/lib/tts/db/tts.db /var/lib/tts/state/engine.json \
        /var/lib/hoststats/latest.json imagegen 43200

Prints ONE line on stdout: empty = healthy, anything else = the error string Gatus shows.
Exit 0 either way; a crash exits non-zero and the reporter pushes `checker-crashed` — it
reads the status, not just the output, so a broken checker can never push green. (The
inline version of this check had no such guard: it crashed straight into `[ -z "$err" ]`
and a broken watcher pushed HEALTHY. That is why this is a file with a suite.)

WHY A WALL CLOCK IS NOT ENOUGH ANY MORE. The portal ran one engine at ~10x realtime, so
"processing for more than 45 minutes" meant wedged. Two things broke that on 2026-09-12:
the card engine renders at ~1x, so a 45-minute audiobook takes 45 minutes while working
perfectly; and the card is taken one job at a time in arrival order
([[gpu-job-queue]]), so a render can legitimately WAIT hours behind a transcribe —
Daniel's own words, "even hours long, wait behind another job is explicitly accepted".
Raising the constant only moves the lie. So the card engine's own progress file is the
evidence, and the wall clock keeps the case it is still right for.

WHICH RULE APPLIES IS READ, NOT ASSUMED. `job` in the progress file is non-null exactly
while the card engine is rendering, so:

  * a card render in flight  -> the progress rules below (chunks, or waiting)
  * no card render in flight -> the wall clock on the portal's own row, which is the
    honest rule for a Kokoro job AND for a portal stuck before or after its POST
  * the file unreadable      -> `state-unread`, because neither rule can be chosen. A
    probe that could not look reports unread, never fine (CLAUDE.md).

Verdicts, in the order they are tested:
  db-read-error                          the queue DB exists and could not be read
  state-unread-<Error>                   a job is processing and the progress file is gone
  no-progress-<id>-<N>m-chunk-<k>-of-<n> rendering, no piece finished in NO_CHUNK_S
  waiting-<id>-<N>m-<A>-ahead            waiting for the card past WAITING_S
  waiting-<id>-<N>m-behind-<who>-session-<H>h-past-its-limit
                                         ...behind a SESSION that has outlived its own backstop
  waiting-<id>-<N>m-holder-unread-<why>  ...and who holds the card could not be read
  wedged-<id>-<N>s                       processing past WEDGED_S with no card render
  worker-stalled-<N>s                    pending jobs and nothing processing at all
  failed-<id>-engine-<N>m                a job failed on an ENGINE fault within FAILED_WINDOW_S
  failed-<id>-unclassified-<N>m          ...and the column that would classify it is absent

ABSENT IS NOT FAILED. A missing DB is a portal that has never run (a fresh box, a first
deploy) and is not this alarm's business; a DB that exists and refuses to be read is
`db-read-error`. The same split applies to the progress file, with the difference that
its absence only matters while a job is in flight.

WHAT THIS CANNOT SEE, named rather than dressed up. The progress file carries no job id —
the engine never learns the portal's — so "a card render is in flight" and "THIS row is
that render" are the same statement here. With one serial lane in the portal
(app/tts/worker.py) there can only be one job in flight at a time, which is what makes
that safe; a second lane would need the id to travel.
"""

import datetime
import json
import os
import sqlite3
import sys
import time

# The wall clock, kept for the case it still fits: Kokoro renders at ~10x realtime, so a
# multi-hour text is minutes of work. A job past this with no card render behind it is
# either a stuck Kokoro synthesis or a portal that is not moving.
WEDGED_S = 2700
# No piece of a card render finished in this long. A piece is <=300 characters (ADR-0085
# §4) — about 20 s of audio, rendered at ~1x with the guard's retries on top — so this is
# roughly thirty times the expected gap between two writes of the progress file, and the
# widest gap on the happy path is the FIRST piece (model load ~8 s plus the port's
# first-chunk warmup).
NO_CHUNK_S = 600
# Waiting for the card is healthy by decision, and unbounded in the queue itself. It is
# bounded HERE because "accepted" is not "invisible": behind a JOB — whisper's are minutes,
# and the portal's single lane means a tts job never waits behind another tts job — a wait
# this long means the card is not coming back.
#
# ⚠ BEHIND A SESSION IT MEANS NOTHING OF THE KIND (ADR-0088, 2026-09-17). imagegen holds the
# card while Daniel works — 30 minutes past his last prompt, 12 hours at most — and a speech job
# that arrives meanwhile waits the session out, by his decision. So past this bound the check
# asks WHO has the card (hoststats relays the queue's tickets; the first live one holds it):
# a session inside its own declared backstop is a healthy wait, however long; a session whose
# ticket is older than that backstop plus this same bound is not coming back either, and says
# so by name. The slack is this bound on purpose: a session may itself have waited for the card
# before its twelve hours began, and the ticket's age counts that wait too. If the holder
# cannot be read the wait stays red and names why — unread, never fine.
WAITING_S = 7200
# hoststats rewrites its snapshot every few seconds; older than this it is not evidence.
SNAPSHOT_STALE_S = 900
# How long a FAILED job keeps this row red. Six reporter ticks: long enough that Daniel sees
# it without staring at the wall, short enough that it clears itself once the next job works.
FAILED_WINDOW_S = 1800
# The fault classes app/tts/app/handler.py can assign (SynthFailed.FAULT_*). Only `engine`
# reds this row — Daniel's scope, 2026-09-12: a card refusal or an unreachable engine is the
# estate's problem, a client's bad voice name or undeclared format is the client's and must
# not page anyone. `portal` is ours (a transcode that failed) and is deliberately NOT red
# either: it fails the job loudly in the row, and reddening on it would mean the alarm fires
# for a class this checker cannot help with.
#
# ⚠ THIS TUPLE IS A CONTRACT WITH ANOTHER TREE, and it is enforced rather than remembered:
# test_tts_lane_check.py SCANS the handler for its FAULT_* literals and fails if they are not
# exactly these. A fourth class added over there reds the gate here instead of silently
# falling outside the rule.
FAULT_CLASSES = ("engine", "caller", "portal")
FAULT_RED = "engine"


def _age(stamp, now):
    """Seconds since an ISO-8601 stamp written by the portal (UTC, `datetime.isoformat`).

    Raises TypeError/ValueError on anything that is not one — the caller turns that into
    a verdict rather than a pass."""
    return int(now - datetime.datetime.fromisoformat(stamp).timestamp())


def _read_state(path):
    """The card engine's progress file, or ("", exc) when it could not be read.

    Returns (state|None, error_name|""): None with no error means "absent", which is a
    different fact from "unreadable" and gets a different verdict."""
    try:
        with open(path) as fh:
            state = json.load(fh)
    except FileNotFoundError:
        return None, "FileNotFoundError"
    except (OSError, ValueError) as exc:
        return None, type(exc).__name__
    if not isinstance(state, dict):
        return None, "NotAnObject"
    return state, ""


def _card_holder(snap_path, now):
    """Who holds the card, from hoststats' relay of the queue's tickets: ((who, at), "") or
    (None, why). The first live ticket has the card, or is taking it this instant."""
    try:
        with open(snap_path) as fh:
            snap = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, "hoststats-%s" % type(exc).__name__
    try:
        stamp = str(snap.get("collected_at") or "").replace("Z", "+00:00")
        age = int(now - datetime.datetime.fromisoformat(stamp).timestamp())
    except (AttributeError, TypeError, ValueError):
        return None, "hoststats-unstamped"
    if age > SNAPSHOT_STALE_S:
        return None, "hoststats-stale-%ds" % age
    gpu = snap.get("gpu")
    queue = gpu.get("queue") if isinstance(gpu, dict) else None
    if not isinstance(queue, list):
        return None, "no-queue-in-hoststats"      # null = the collector was handed no queue
    if not queue:
        return None, "queue-empty"                # we are waiting, so SOMEONE has a ticket: ours
    head = queue[0]
    if not isinstance(head, dict) or not head.get("who") or not isinstance(head.get("at"), int):
        return None, "holder-unparsed"
    return (str(head["who"]), head["at"]), ""


def verdict(db_path, state_path, now=None, session=None):
    """The one line the reporter pushes: "" when healthy, else the error string.

    `session` = (hoststats snapshot path, the session consumer's ticket name, its backstop in
    seconds) — hosts/msa2/dgpu.nix's one declaration, passed by the reporter. None = this host
    has no session-shaped consumer, and every wait is judged the old way."""
    now = time.time() if now is None else now
    if not os.path.exists(db_path):
        return ""                      # never deployed, or never run: not this alarm's business

    try:
        conn = sqlite3.connect(db_path)
        try:
            proc = conn.execute(
                "SELECT id, picked_up_at FROM jobs WHERE status = 'processing' "
                "ORDER BY created_at ASC LIMIT 1").fetchone()
            pend = conn.execute(
                "SELECT id, created_at FROM jobs WHERE status = 'pending' "
                "ORDER BY created_at ASC LIMIT 1").fetchone()
            # `fault` arrives with the portal's migration 002, which runs when the portal
            # starts. Asking for it unconditionally would make every reporter tick in the
            # converge window a `db-read-error` — so the column is PROBED, and its absence
            # only becomes a verdict below if there is a recent failure it cannot classify.
            cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
            if "fault" in cols:
                failed = conn.execute(
                    "SELECT id, completed_at, fault FROM jobs WHERE status = 'failed' "
                    "ORDER BY completed_at DESC LIMIT 1").fetchone()
            else:
                failed = conn.execute(
                    "SELECT id, completed_at, NULL FROM jobs WHERE status = 'failed' "
                    "ORDER BY completed_at DESC LIMIT 1").fetchone()
        finally:
            conn.close()
    except (sqlite3.Error, OSError):
        return "db-read-error"

    out = []

    if proc is not None and proc[1]:
        try:
            job_age = _age(proc[1], now)
        except (TypeError, ValueError):
            return "db-unstamped"
        short = proc[0][:8]

        state, err = _read_state(state_path)
        if state is None:
            # A job is in flight and the file that says which rule applies is not there.
            return "state-unread-%s" % err

        job = state.get("job")
        if isinstance(job, dict):
            # A card render. Its own file is the clock while RENDERING: every finished piece
            # forces a write, so the age of `updated` is "time since the last piece".
            #
            # ⚠ NOT while WAITING, since [[gpu-work-on-the-wall]]. The wait used to announce
            # itself once and go quiet, which made the same age "time spent waiting" — and
            # made every wait past ten minutes read as a DEAD engine on the wall, whose
            # readers call a file that stops moving for 600 s a consumer that died. The wait
            # now re-announces on the queue's heartbeat (gpuqueue.py), so `updated` stays
            # young however long it waits, and the bound below reads `waiting_since`, the
            # wait's own start, instead. An engine from before that field (the converge
            # window) still waits the old way, so its quiet file is still its clock.
            try:
                quiet = int(now - int(state.get("updated")))
            except (TypeError, ValueError):
                return "state-unstamped"
            if job.get("waiting_for_card"):
                waited = quiet
                if job.get("waiting_since") is not None:
                    try:
                        waited = int(now - int(job.get("waiting_since")))
                    except (TypeError, ValueError):
                        return "state-unstamped"
                if waited > WAITING_S:
                    out.extend(_long_wait(short, waited, job.get("card_queue_ahead"), session, now))
            elif quiet > NO_CHUNK_S:
                out.append("no-progress-%s-%dm-chunk-%s-of-%s"
                           % (short, quiet // 60, job.get("chunk"), job.get("chunks")))
        elif job_age > WEDGED_S:
            # Nothing on the card, and the row has been processing for too long to be a
            # Kokoro render: a stuck synthesis, or a portal not moving.
            out.append("wedged-%s-%ds" % (short, job_age))

    if pend is not None and proc is None:
        try:
            pend_age = _age(pend[1], now)
        except (TypeError, ValueError):
            return "db-unstamped"
        if pend_age > WEDGED_S:
            out.append("worker-stalled-%ds" % pend_age)

    # A FAILED job, recently, whose fault was the engine's. This is what keeps Daniel's
    # "failing jobs are accepted" from meaning "failing jobs are silent" (ADR-0085 §5 as
    # amended: a card refusal fails the job, and nothing re-runs it on Kokoro). Structural,
    # on the column the handler wrote — never a pattern match against its prose.
    if failed is not None and failed[1]:
        try:
            fail_age = _age(failed[1], now)
        except (TypeError, ValueError):
            return "db-unstamped"
        if fail_age <= FAILED_WINDOW_S:
            if failed[2] == FAULT_RED:
                out.append("failed-%s-%s-%dm" % (failed[0][:8], FAULT_RED, fail_age // 60))
            elif failed[2] is None:
                # Either the column is not there yet, or nothing classified this failure. A
                # recent failure nobody can classify is exactly "could not look" about the
                # thing this verdict exists for — so it is loud rather than assumed benign.
                out.append("failed-%s-unclassified-%dm" % (failed[0][:8], fail_age // 60))

    return ",".join(out)


def _long_wait(short, waited, ahead, session, now):
    """A wait past WAITING_S: red, unless the card is held by a session inside its own limit."""
    plain = ["waiting-%s-%dm-%s-ahead" % (short, waited // 60, ahead)]
    if session is None:
        return plain
    snap_path, session_who, session_max_s = session
    holder, why = _card_holder(snap_path, now)
    if holder is None:
        return ["waiting-%s-%dm-holder-unread-%s" % (short, waited // 60, why)]
    who, at = holder
    if who != session_who:
        return plain
    over = int(now - at) - (session_max_s + WAITING_S)
    if over <= 0:
        return []                      # Daniel is working; the speech job waits him out, by decision
    return ["waiting-%s-%dm-behind-%s-session-%dh-past-its-limit"
            % (short, waited // 60, who, over // 3600)]


def main(argv):
    if len(argv) not in (2, 5):
        sys.stderr.write("usage: tts-lane-check DB STATE_FILE [HOSTSTATS SESSION_WHO SESSION_MAX_S]\n")
        return 2
    session = (argv[2], argv[3], int(argv[4])) if len(argv) == 5 else None
    print(verdict(argv[0], argv[1], session=session))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

# ── WHAT IS DELIBERATELY NOT HERE ───────────────────────────────────────────────────
# A `caller` or `portal` fault does not red this row, by scope (Daniel, 2026-09-12: "red on
# engine-class failures only"). Both still fail the job loudly and both are in the row and in
# `GET /jobs/<id>`; what they are not is a page. The day a client's malformed submits become
# a real problem, the lever is the client, not this alarm.
