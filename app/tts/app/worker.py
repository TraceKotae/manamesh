"""The serial worker — one lane, FIFO, in-process. Claims one pending job, runs the handler,
records the result. CPU-heavy synthesis + one lane = the box is protected and the design is
simplest; quality-over-latency accepts the wait (ADR-0043).

`process_one` is the single-job step (directly unit-testable); `worker_loop` just calls it on
a poll. The handler call is awaited (httpx async), so no thread pool is needed and the event
loop keeps serving GET /jobs/{id} polls while a synthesis runs."""
from __future__ import annotations

import asyncio
import logging

from . import handler

log = logging.getLogger("tts.worker")


async def process_one(db, registry, settings) -> bool:
    """Process at most one job. Returns True if a job was claimed (so the loop polls again
    immediately), False if the queue was empty."""
    job = await db.get_pending_job()
    if job is None:
        return False
    if not await db.claim_job(job["id"]):
        return False  # lost the race — shouldn't happen on one lane; re-poll
    target = registry.get(job["target"])
    if target is None:
        await db.fail_job(job["id"], f"unknown target: {job['target']}")
        log.warning("job %s failed: unknown target %r", job["id"], job["target"])
        return True
    try:
        artifact = await handler.synthesise(job, target, settings)
        await db.complete_job(job["id"], artifact)
        log.info("job %s done -> %s", job["id"], artifact)
    except Exception as exc:  # noqa: BLE001 — a failed job must not kill the lane
        await db.fail_job(job["id"], str(exc))
        log.warning("job %s failed: %s", job["id"], exc)
    return True


async def worker_loop(db, registry, settings, stop: asyncio.Event) -> None:
    log.info("worker started (poll=%.2fs)", settings.poll_interval)
    while not stop.is_set():
        try:
            did_work = await process_one(db, registry, settings)
        except Exception:  # noqa: BLE001 — never let the lane die on an unexpected error
            log.exception("worker iteration error")
            did_work = False
        if not did_work:
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.poll_interval)
            except asyncio.TimeoutError:
                pass
    log.info("worker stopped")
