"""The rewrite's own record, written for the wall ([[hub-oai-listening-stage]]).

A speech job has its answer rewritten for listening by one model turn before the portal renders
it (handlers/speak_reply.py), and until the job ends that turn wrote nothing anywhere: the wall
could only guess where a speech job stood between its claim and its render. Here the handler
says it — when each rewrite began, when it ended, and which text the job went on to read — so
the message's `rewrite` station on the wall is the work's own word.

/data is host-visible (/var/lib/obsidianai), so msa2's hoststats reads this file the way it reads
the usage gate's verdict and the queue db: no new grant, no API change. One file for the speech
lane, keyed by job: the lane runs one job at a time, and a finished job stays on the wall's feed
for minutes after the next one has begun, so each job keeps its own entry for KEEP_S.

Shape, `speech-rewrites/v1`:

    {"schema": "speech-rewrites/v1",
     "rewrites": {"<job id>": {"began": <epoch>, "ended": <epoch> | null,
                               "read": "listening version" | "as written" | null}}}

A retried job begins again under its id, so an entry is always its newest attempt's, and the
reader holds `began` against the attempt's claim. Writing is best effort, like the gate's
verdict: the speech must never fail because its telemetry did, and a failure is logged.

⚠ A CONTRACT WITH ANOTHER TREE: hosts/msa2/hoststats reads this file. Its gate tests write a
record through this module and read it back through hoststats' own reader, so the two cannot
drift apart in silence — and this module stays stdlib-only, so they can import it.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

RECORD_FILE = Path("/data/speech-rewrites.json")
SCHEMA = "speech-rewrites/v1"

# Which text a speech job read — the same words its result's `read` carries.
LISTENING = "listening version"
AS_WRITTEN = "as written"

# An hour of rewrites: the wall needs a finished job's entry for the five minutes the job stays
# on its feed, and a quiet hour leaves the file holding only what is still worth reading.
KEEP_S = 3600

_LOCK = threading.Lock()


def began(job_id: str, *, path: Path | None = None, now: float | None = None) -> None:
    """The rewrite of `job_id` has begun (a retry begins its job's entry again)."""
    now = time.time() if now is None else now
    _write(job_id, lambda _old: {"began": now, "ended": None, "read": None}, path, now)


def ended(job_id: str, read: str, *, path: Path | None = None, now: float | None = None) -> None:
    """The rewrite of `job_id` has ended, and the job goes on to read `read` — LISTENING, or
    AS_WRITTEN when the rewrite failed and the answer is read as it was posted."""
    now = time.time() if now is None else now
    _write(job_id, lambda old: {"began": old.get("began"), "ended": now, "read": read}, path, now)


def _write(job_id: str, entry, path: Path | None, now: float) -> None:
    path = RECORD_FILE if path is None else path    # read at the call, so a test can move it
    try:
        with _LOCK:
            try:
                with open(path) as fh:
                    rewrites = json.load(fh).get("rewrites")
            except (OSError, ValueError, AttributeError):
                rewrites = None
            if not isinstance(rewrites, dict):
                rewrites = {}
            rewrites = {jid: e for jid, e in rewrites.items()
                        if isinstance(e, dict) and isinstance(e.get("began"), (int, float))
                        and now - e["began"] < KEEP_S}
            rewrites[job_id] = entry(rewrites.get(job_id) or {})
            tmp = f"{path}.tmp"
            with open(tmp, "w") as fh:
                json.dump({"schema": SCHEMA, "rewrites": rewrites}, fh)
            os.replace(tmp, path)
    except Exception:  # noqa: BLE001 — telemetry for the wall; the speech goes on without it
        logger.warning("The rewrite record for job %s could not be written; the wall cannot "
                       "say where this speech job stands", job_id, exc_info=True)
