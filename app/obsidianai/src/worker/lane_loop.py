"""One worker lane's loop over the job queue, and the heartbeat that vouches for every lane (ADR-0055,
ADR-0087, ADR-0095 §7).

worker/main.py wires them; they live apart from it so the gate's tests run the loop itself
(tests/test_rooms_in_parallel.py) — the backend's main.py owns the module name, so worker/main.py
is never imported there.
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager

from vault_profiles import get_profile_by_id

logger = logging.getLogger(__name__)

# How often the container's loop asks the box to delete ended conversations' storage (box_ends.py):
# between runs, at most once a minute — `!end` is not in a hurry, and a run of the conversation
# that is still open makes the box refuse until it is over.
BOX_ENDS_EVERY_S = 60

# The repositories the boxed loops' runs hold, each for a whole job (ADR-0095 §7): the queue never
# hands out a second run of one repository, and this keeps it so should it ever do — the second
# waits here, and says so.
_REPOSITORIES: dict[str, threading.Lock] = {}
_HOLDERS: dict[str, str] = {}
_REPOSITORIES_GUARD = threading.Lock()

# How long a lane's looks at the queue may all fail before it counts as unable to take jobs.
LOOK_STUCK_S = 120


class LaneLooks:
    """Which lanes get no answer from their looks at the queue, and since when.

    A look ends in an answer: no job, the gate says wait, a claim won or lost. Everything it asks has
    a bound of its own (the api and the meter 10 s, the gate's lock held only across those), so a look
    that cannot answer raises rather than hangs and its loop goes round again: the thread alive, the
    job pending, the heartbeat beating. On 2026-11-01 that ran for ten hours under a green row
    ([[obsidianai-usage-empty-window]]). A run in progress is no look, so it is never held against
    its lane, nor is a paused gate, which is an answer and tells its own rooms.
    """

    def __init__(self, stuck_after_s: float = LOOK_STUCK_S) -> None:
        self._stuck_after_s = stuck_after_s
        self._failing: dict[str, float] = {}
        self._guard = threading.Lock()

    def failed(self, lane: str) -> None:
        with self._guard:
            self._failing.setdefault(lane, time.monotonic())

    def answered(self, lane: str) -> None:
        with self._guard:
            self._failing.pop(lane, None)

    def stuck(self) -> list[str]:
        now = time.monotonic()
        with self._guard:
            return sorted(lane for lane, since in self._failing.items()
                          if now - since >= self._stuck_after_s)


# One for the process, so a lane that main.py adds later cannot go unwatched: every polling_loop tells
# it, and the heartbeat reads it.
LOOKS = LaneLooks()


@contextmanager
def repository_held(profile, job_id: str):
    """The profile's repository, held while the job runs. A wait here is a fault of the queue's,
    named in the journal with the job that holds it."""
    repository = profile.repository
    with _REPOSITORIES_GUARD:
        lock = _REPOSITORIES.setdefault(repository, threading.Lock())
        holder = _HOLDERS.get(repository)
    if not lock.acquire(blocking=False):
        logger.error("Job %s (vault %s) waits for repository %s, which job %s holds: the queue handed "
                     "out a second run of one repository (ADR-0095 §7)",
                     job_id, profile.id, repository, holder or "?")
        lock.acquire()
    with _REPOSITORIES_GUARD:
        _HOLDERS[repository] = job_id
    try:
        yield
    finally:
        with _REPOSITORIES_GUARD:
            _HOLDERS.pop(repository, None)
        lock.release()


def polling_loop(
    client,
    config,
    profiles,
    handlers: dict,
    shutdown: threading.Event,
    *,
    usage_gate=None,
    job_types: tuple[str, ...] | None = None,
    lane: str = "claude",
    vaults: tuple[str, ...] | None = None,
    not_vaults: tuple[str, ...] | None = None,
    one_per_repository: bool = False,
    drain_ends=None,
) -> None:
    """Serial job-processing loop for ONE lane (ADR-0055, ADR-0087).

    Claims only `job_types` (None = every type) and runs them FIFO. The
    claude lane passes the usage gate; the transcription and speech lanes
    pass None — whisper and the speech engine are estate-local, and the two
    lanes' one-turn calls (the haiku/opus one-shots, the opus turn that
    rewrites an answer for listening) are small and fail soft, so voice
    messages keep transcribing and answers keep being read aloud while the
    gate pauses claude-lane work.

    The claude lane is several such loops (ADR-0095 §7): the boxed vaults'
    (`vaults`), each passing over a job whose repository has a run open and
    holding its job's repository while it runs (`one_per_repository`) — so as many
    repositories are worked at once as there are such loops, one run at a time in
    each, whichever profile writes it; and the container's, which takes a job of
    any other vault (`not_vaults`) — one no profile names, failed by name below,
    since every profile runs in the box — and calls `drain_ends` between its looks.

    Each claimed job carries a `vault_id`. The dispatcher resolves it to
    a VaultProfile from the configured list and passes the profile to the
    handler. Jobs whose vault_id has no matching profile are failed with a
    clear error rather than running against the wrong vault.
    """
    last_ends = 0.0
    while not shutdown.is_set():
        job = None
        claimed = False
        try:
            if drain_ends is not None and time.monotonic() - last_ends >= BOX_ENDS_EVERY_S:
                last_ends = time.monotonic()
                try:
                    drain_ends()
                except Exception:
                    logger.exception("Asking the box to end conversations failed; next time")
            job = client.get_pending_job(job_types, vaults=vaults, not_vaults=not_vaults,
                                         free_repositories=one_per_repository)
            if job is None:
                LOOKS.answered(lane)
                shutdown.wait(config.poll_interval)
                continue

            # Usage gate: check before claiming. Job stays pending if paused.
            if usage_gate is not None and not usage_gate.allows_processing():
                LOOKS.answered(lane)
                shutdown.wait(config.poll_interval)
                continue

            job_id = job["id"]
            job_type = job["type"]
            job_vault_id = job.get("vault_id", "daily")

            won = client.claim_job(job_id)
            LOOKS.answered(lane)
            if not won:
                # The boxed loops ask together, and all but one lose a new job's claim: their race
                # is the design, and the journal says only who took it. A lone lane losing one is not.
                if vaults is not None:
                    logger.debug("Job %s was taken by another loop (lane=%s)", job_id, lane)
                else:
                    logger.warning("Failed to claim job %s, skipping (lane=%s)", job_id, lane)
                continue
            claimed = True
            logger.info(
                "Picked up job %s (type=%s, vault=%s, lane=%s)",
                job_id, job_type, job_vault_id, lane,
            )

            profile = get_profile_by_id(profiles, job_vault_id)
            if profile is None:
                msg = (
                    f"job {job_id} references unknown vault_id={job_vault_id!r}; "
                    f"configured profiles: {[p.id for p in profiles]}"
                )
                logger.error(msg)
                client.fail_job(job_id, msg)
                continue

            handler = handlers.get(job_type)
            if handler is None:
                client.fail_job(job_id, f"Unknown job type: {job_type}")
                continue

            if one_per_repository:
                with repository_held(profile, job_id):
                    result = handler(job, client, config, profile)
            else:
                result = handler(job, client, config, profile)
            client.complete_job(job_id, result)
            logger.info("Completed job %s (lane=%s)", job_id, lane)

        except KeyboardInterrupt:
            break
        except Exception as e:
            if claimed:
                logger.exception("Error processing job")
                try:
                    client.fail_job(job["id"], str(e))
                except Exception:
                    logger.exception("Failed to report job failure")
            else:
                # Before its claim a job is still the queue's and still pending: there is nothing to
                # fail, and the api would refuse it. This is the lane's fault, not the job's.
                LOOKS.failed(lane)
                logger.exception("Lane %s got no answer from its look at the queue", lane)
            shutdown.wait(config.poll_interval)


def heartbeat_loop(client, interval: int, shutdown: threading.Event,
                   threads: tuple[threading.Thread, ...] = ()) -> None:
    """Send heartbeats to the api on a regular interval — while every one of `threads` lives and no
    lane is stuck (LaneLooks).

    A lane's loop catches every job's error, so a lane thread that has died is a fault of the loop
    itself, and nothing else would show it: its rooms would wait, and the api would still read the
    worker online. With a thread dead, or a lane whose looks have all failed for LOOK_STUCK_S, the
    heartbeat stops, the api's `worker_online` goes false after its timeout, and the Gatus row
    `obsidianai` goes red; the journal names the thread or the lane. A dead thread stays dead until
    the worker restarts; a stuck lane's next answer starts the heartbeat again."""
    named: set[str] = set()
    said_stuck: set[str] = set()
    while not shutdown.is_set():
        dead = [t.name for t in threads if not t.is_alive()]
        stuck = LOOKS.stuck()
        new = [name for name in dead if name not in named]
        if new:
            logger.error("Worker thread(s) died: %s — the heartbeat stops, so the worker reads "
                         "as offline until it is restarted", ", ".join(new))
            named.update(new)
        new_stuck = [lane for lane in stuck if lane not in said_stuck]
        if new_stuck:
            logger.error("Lane(s) %s cannot take jobs: their looks at the queue have all failed — the "
                         "heartbeat stops, so the worker reads as offline until they get an answer",
                         ", ".join(new_stuck))
        back = said_stuck.difference(stuck)
        if back:
            logger.info("Lane(s) %s got an answer from the queue again", ", ".join(sorted(back)))
        said_stuck = set(stuck)
        if not dead and not stuck:
            client.send_heartbeat()
        shutdown.wait(interval)
