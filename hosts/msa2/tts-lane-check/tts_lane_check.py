#!/usr/bin/env python3
"""tts-lane-check — the verdict behind the `services_tts-lane` Gatus row (ADR-0043, §7 of
ADR-0085).

Run by hosts/msa2/tts-lane-reporter.nix every ~5 min:

    tts-lane-check /var/lib/tts/db/tts.db /var/lib/tts/state/engine.json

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
  wedged-<id>-<N>s                       processing past WEDGED_S with no card render
  worker-stalled-<N>s                    pending jobs and nothing processing at all
  failed-*                               NOT HERE YET — see the note at the bottom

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
# bounded HERE because "accepted" is not "invisible": the only other consumer is whisper,
# whose jobs are minutes, and the portal's single lane means a tts job never waits behind
# another tts job. So a wait this long means the card is not coming back.
WAITING_S = 7200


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


def verdict(db_path, state_path, now=None):
    """The one line the reporter pushes: "" when healthy, else the error string."""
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
            # A card render. Its own file is the clock: every finished piece forces a
            # write, and the wait announces itself once and then goes quiet — so the age
            # of `updated` is "time since the last piece" while rendering and "time spent
            # waiting" while waiting, and the flag picks which.
            try:
                quiet = int(now - int(state.get("updated")))
            except (TypeError, ValueError):
                return "state-unstamped"
            if job.get("waiting_for_card"):
                if quiet > WAITING_S:
                    out.append("waiting-%s-%dm-%s-ahead"
                               % (short, quiet // 60, job.get("card_queue_ahead")))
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

    return ",".join(out)


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: tts-lane-check DB STATE_FILE\n")
        return 2
    print(verdict(argv[0], argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

# ── WHAT IS DELIBERATELY NOT HERE YET ────────────────────────────────────────────────
# A FAILED job does not red this row. That is a gap with a date on it: Daniel withdrew
# the automatic Kokoro fallback on 2026-09-12 (ADR-0085 §5 as amended — a card refusal
# FAILS the job), and chose "red on engine-class failures only" as the signal that keeps
# "failing jobs are accepted" from meaning "failing jobs are silent".
#
# It lands with the routing rather than here, and the reason is that it can then be
# STRUCTURAL instead of textual: [[tts-card-lane]]'s second change adds the job row's
# `engine` column, so the rule becomes "failed recently AND routed to the card" — a
# question about a column, not a pattern match against whatever prose the handler put in
# `error`. Building it here would mean pinning that prose in two trees at once and hoping
# they stay spelled the same. Until then a failed job is in the row and nowhere else.
