"""The tts portal HTTP surface — a generic job API over the SQLite queue.

POST /jobs enqueues; one in-process serial worker (started in the lifespan) drains the queue
through the TTS handler; GET /jobs/{id} and /jobs/{id}/audio read the result back. Four
endpoints, one lane, no liveness bookkeeping — the simplest reusable portal (ADR-0043)."""
from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import engines
from .config import Settings
from .db import Database
from .targets import build_registry
from .worker import worker_loop

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("tts")

settings = Settings()

# Client-chosen artifact names (human-browsed targets: briefing/audiobook in Jellyfin/
# Nextcloud). A bare stem — no extension (the job `format` picks it), no path separators,
# no leading dot; same name overwrites (idempotent daily re-submits).
_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,99}$")


class JobCreate(BaseModel):
    text: str
    target: str = "ephemeral"
    voice: str | None = None
    format: str | None = None
    model: str | None = None
    filename: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = Database(settings.db_path)
    await db.init()
    registry = build_registry(settings)
    engine_registry = engines.build_registry(settings)
    requeued, failed = await db.reap_stale_processing_jobs(settings.job_max_auto_retries)
    if requeued or failed:
        log.info("reaped stale jobs on startup: %d requeued, %d failed", requeued, failed)
    stop = asyncio.Event()
    worker_task = asyncio.create_task(
        worker_loop(db, registry, engine_registry, settings, stop))
    app.state.db = db
    app.state.registry = registry
    app.state.engines = engine_registry
    app.state.worker_task = worker_task
    try:
        yield
    finally:
        stop.set()
        await worker_task
        await db.close()


app = FastAPI(title="tts portal", lifespan=lifespan)


@app.post("/jobs")
async def create_job(body: JobCreate):
    """Enqueue a synthesis job. Returns its id; poll GET /jobs/{id} for the result."""
    if body.target not in app.state.registry:
        raise HTTPException(status_code=400, detail=f"unknown target: {body.target}")
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="text must not be empty")
    if body.filename is not None and not _FILENAME_RE.match(body.filename):
        raise HTTPException(
            status_code=400,
            detail="filename must be a bare stem: [A-Za-z0-9._ -], no leading dot, max 100 chars",
        )
    # An unknown `model` is refused HERE, not silently redirected to the default: the two
    # engines answer in different voices (ADR-0085 §5), so rendering a typo somewhere else
    # would hide a client bug behind audio that sounds wrong. The list is named in the error
    # because the caller cannot see the registry.
    if engines.resolve(app.state.engines, body.model, settings.default_model) is None:
        raise HTTPException(
            status_code=400,
            detail=f"unknown model: {body.model!r} — this portal has "
                   f"{sorted(app.state.engines)}",
        )
    job_id = await app.state.db.create_job(
        text=body.text, voice=body.voice, target=body.target, fmt=body.format,
        model=body.model, filename=body.filename,
    )
    return {"job_id": job_id}


@app.get("/jobs/{job_id}")
async def get_job(job_id: str):
    job = await app.state.db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="no such job")
    done = job["status"] == "done"
    return {
        "job_id": job["id"],
        "status": job["status"],
        "target": job["target"],
        "artifact_ref": f"/jobs/{job_id}/audio" if done else None,
        "error": job["error"],
        # Since 2026-09-12 (migration 002): which engine rendered it — set at CLAIM, so a
        # `processing` row already answers it — and, on a failure, whose fault it was
        # (engine | caller | portal). A client that sees `fault: engine` knows a resubmit with
        # `model: kokoro` is the manual lane; one that sees `caller` knows to fix its request.
        "engine": job["engine"],
        "fault": job["fault"],
    }


@app.get("/jobs/{job_id}/audio")
async def get_job_audio(job_id: str):
    job = await app.state.db.get_job(job_id)
    if job is None or job["status"] != "done" or not job["artifact_path"]:
        raise HTTPException(status_code=404, detail="no audio for this job")
    path = Path(job["artifact_path"])
    if not path.exists():
        raise HTTPException(status_code=410, detail="artifact no longer available")
    return FileResponse(path)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "queue_depth": await app.state.db.count_pending(),
        "worker_alive": not app.state.worker_task.done(),
    }
