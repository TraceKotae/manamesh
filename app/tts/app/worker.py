"""The serial worker — one lane, FIFO, in-process. Claims one pending job, runs the handler,
records the result. One lane = the box is protected and the design is simplest;
quality-over-latency accepts the wait (ADR-0043). Since 2026-09-12 that wait can also include
the card queue: a render waits its turn behind whisper, by decision (ADR-0083 §4 amended).

`process_one` is the single-job step (directly unit-testable); `worker_loop` just calls it on
a poll. The handler call is awaited (httpx async), so no thread pool is needed and the event
loop keeps serving GET /jobs/{id} polls while a synthesis runs — for hours, now.
"""
from __future__ import annotations

import asyncio
import json
import logging

from . import engines, handler

log = logging.getLogger("tts.worker")


async def process_one(db, registry, engine_registry, settings) -> bool:
    """Process at most one job. Returns True if a job was claimed (so the loop polls again
    immediately), False if the queue was empty."""
    job = await db.get_pending_job()
    if job is None:
        return False
    # THE ENGINE IS RESOLVED BEFORE THE CLAIM, so the claim can write it into the row and a
    # `processing` row already says where the job went (db.claim_job, migration 002). An
    # unknown model was refused at submit (main.py); a job that predates an engine being
    # removed is caught here and fails by name rather than rendering in the wrong voice.
    try:
        model = (json.loads(job["payload"]) or {}).get("model")
    except (TypeError, ValueError):
        model = None
    engine = engines.resolve(engine_registry, model, settings.default_model)
    if not await db.claim_job(job["id"], engine.name if engine else None):
        return False  # lost the race — shouldn't happen on one lane; re-poll
    if engine is None:
        await db.fail_job(job["id"], f"unknown model: {model!r}",
                          handler.SynthFailed.FAULT_CALLER)
        log.warning("job %s failed: unknown model %r", job["id"], model)
        return True
    target = registry.get(job["target"])
    if target is None:
        await db.fail_job(job["id"], f"unknown target: {job['target']}",
                          handler.SynthFailed.FAULT_CALLER)
        log.warning("job %s failed: unknown target %r", job["id"], job["target"])
        return True
    try:
        rendered = await handler.synthesise(job, target, engine, settings)
        await db.complete_job(job["id"], rendered.artifact, rendered.engine)
        log.info("job %s done on %s -> %s", job["id"], rendered.engine, rendered.artifact)
    except handler.SynthFailed as exc:
        # Classified: the lane alarm reds on `engine` and stays quiet about `caller`
        # (hosts/msa2/tts-lane-check). There is no automatic retry on the other engine —
        # Kokoro answers in a different voice, so that is a person's decision, made by
        # resubmitting with `model: kokoro` (ADR-0085 §5 as amended).
        await db.fail_job(job["id"], str(exc), exc.fault)
        log.warning("job %s failed [%s fault]: %s", job["id"], exc.fault, exc)
    except Exception as exc:  # noqa: BLE001 — a failed job must not kill the lane
        await db.fail_job(job["id"], f"{type(exc).__name__}: {exc}",
                          handler.SynthFailed.FAULT_PORTAL)
        log.exception("job %s failed unexpectedly", job["id"])
    return True


async def worker_loop(db, registry, engine_registry, settings, stop: asyncio.Event) -> None:
    log.info("worker started (poll=%.2fs, default engine=%s)",
             settings.poll_interval, settings.default_model)
    while not stop.is_set():
        try:
            did_work = await process_one(db, registry, engine_registry, settings)
        except Exception:  # noqa: BLE001 — never let the lane die on an unexpected error
            log.exception("worker iteration error")
            did_work = False
        if not did_work:
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.poll_interval)
            except asyncio.TimeoutError:
                pass
    log.info("worker stopped")
