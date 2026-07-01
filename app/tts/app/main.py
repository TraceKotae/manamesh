"""The tts portal HTTP surface — a generic job API over the SQLite queue.

POST /jobs enqueues; one in-process serial worker (started in the lifespan) drains the queue
through the TTS handler; GET /jobs/{id} and /jobs/{id}/audio read the result back. Four
endpoints, one lane, no liveness bookkeeping — the simplest reusable portal (ADR-0043)."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .config import Settings
from .db import Database
from .targets import build_registry
from .worker import worker_loop

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("tts")

settings = Settings()


class JobCreate(BaseModel):
    text: str
    target: str = "ephemeral"
    voice: str | None = None
    format: str | None = None
    model: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = Database(settings.db_path)
    await db.init()
    registry = build_registry(settings)
    requeued, failed = await db.reap_stale_processing_jobs(settings.job_max_auto_retries)
    if requeued or failed:
        log.info("reaped stale jobs on startup: %d requeued, %d failed", requeued, failed)
    stop = asyncio.Event()
    worker_task = asyncio.create_task(worker_loop(db, registry, settings, stop))
    app.state.db = db
    app.state.registry = registry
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
    job_id = await app.state.db.create_job(
        text=body.text, voice=body.voice, target=body.target, fmt=body.format, model=body.model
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
