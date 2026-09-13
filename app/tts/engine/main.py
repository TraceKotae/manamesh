"""The Higgs engine's door: OpenAI /v1/audio/speech on 127.0.0.1:8881 (ADR-0085 §3/§5).

WHAT THIS PROCESS IS: the door, the queue of one, /health and the progress file — never
the model. The model lives in a child that exits so the card can sleep (supervisor.py,
child.py, ADR-0083 §2). An idle pod with no child is healthy by design.

LOOPBACK ONLY. The pod is one netns (ADR-0003/0016) and the ACL opens :8000 on the
sidecar; this door binds 127.0.0.1 so it is not a mesh surface even by accident — the
portal beside it is the only caller there can be.

WAV ONLY, and that is a decision, not a gap (ADR-0085 §5): the chosen vendor image
carries no ffmpeg [measured 2026-09-12], and installing one would cost the property that
chose the image. The portal transcodes with nixpkgs' ffmpeg, where the format moves with
the flake. A request for anything else is refused by name here rather than answered with
a WAV wearing the wrong extension.

Concurrency is whisper's: exactly one render at a time, further requests QUEUE in arrival
order (the asyncio.Lock is FIFO-fair), and the blocking work runs on a dedicated
single-thread executor so the event loop — and therefore /health — stays responsive for
the whole render. Requires --workers 1: the queue lives in-process.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from . import gpuqueue
from . import supervisor as sup

logging.basicConfig(level=os.environ.get("TTS_ENGINE_LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s [%(levelname)s] tts-engine: %(message)s")
logger = logging.getLogger("tts-engine")

STATE_WRITE_MIN_S = 2.0        # the throttle; a finished chunk always forces a write
HOLD_CHECK_S = 60.0


def _header_safe(s: str, limit: int = 200) -> str:
    """A header value HTTP can carry. Headers are latin-1 (starlette encodes them as such)
    and every refusal reason in this engine is estate prose full of em dashes: the first
    card refusal with a non-ASCII reason raised UnicodeEncodeError INSIDE the 503's
    construction and the caller got a bare 500 — the wrong status at exactly the moment
    the portal needs the right one to fall back to Kokoro (found by firing the branch,
    2026-09-12). The body keeps the full reason; this is the header's copy."""
    return s.encode("ascii", "replace").decode("ascii")[:limit]

_engine: Optional[sup.Engine] = None
_cfg: Optional[sup.EngineConfig] = None
_lock = asyncio.Lock()
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="speak")
_inflight = 0

# The running render's facts. Touched from the executor thread and copied (never mutated)
# by /health; key updates on a dict are atomic under the GIL, so no lock.
_job: Optional[dict] = None
_last: Optional[dict] = None
_state_written_at = 0.0


def _job_state() -> dict:
    return {"schema": "tts-engine/v1", "updated": int(time.time()),
            "job": dict(_job) if _job else None,
            "last": dict(_last) if _last else None,
            "engine": _engine.state() if _engine is not None else None}


def _publish_state(force: bool = False) -> None:
    """Write the progress file atomically (tmp + rename), throttled unless forced.

    THIS FILE IS THE LANE ALARM'S EVIDENCE (ADR-0085 §7): below 1x realtime a wall-clock
    ceiling calls every long audiobook wedged, so the alarm keys on `job.chunk` moving —
    "no chunk finished in N minutes" — and `updated` is the liveness clock that says this
    process is still alive at all. Best-effort by design: a full disk must never fail a
    render.
    """
    global _state_written_at
    if not _cfg or not _cfg.state_file:
        return
    now = time.monotonic()
    if not force and now - _state_written_at < STATE_WRITE_MIN_S:
        return
    _state_written_at = now
    try:
        d = os.path.dirname(_cfg.state_file) or "."
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".engine-", dir=d)
        with os.fdopen(fd, "w") as fh:
            json.dump(_job_state(), fh)
        os.chmod(tmp, 0o644)       # mkstemp gives 0600; the host-side readers are not this user
        os.replace(tmp, _cfg.state_file)
    except OSError as exc:
        logger.warning("progress file not written (%s)", exc)


def _finish(ok: bool, elapsed: float, receipt: Optional[dict] = None, error: str = "") -> None:
    global _job, _last
    job, _job = _job, None
    if job is not None:
        _last = {**job, "finished": int(time.time()), "elapsed_s": round(elapsed, 1),
                 "ok": ok, **({"error": error} if error else {}), **(receipt or {})}
    _publish_state(force=True)


async def _guarded(awaitable, t0: float):
    """Run the render, and retire the job even if this request is ABANDONED.

    `CancelledError` is a BaseException, so it walks straight past `except Exception` and
    `_job` would stay set for ever. That is not a cosmetic leak: the lane alarm keys on
    `job.chunk` not advancing (ADR-0085 §7), so a phantom job is a false "wedged" that pages
    Daniel about a pod doing nothing wrong.

    ⚠ This guard is UNFIRED, deliberately recorded as such. Hanging a client up mid-render
    was tried (2026-09-12) and did NOT cancel anything: uvicorn does not cancel a handler
    blocked in `run_in_executor`, so the render ran to completion and retired normally.
    What remains is the cancellation this cannot rule out — shutdown mid-render, a future
    uvicorn — and the render itself is uncancellable either way (a model on a card, on the
    single executor thread), so it finishes into a discarded receipt while the next request
    queues behind it exactly as it would have anyway.
    """
    try:
        return await awaitable
    except asyncio.CancelledError:
        if _job is not None:
            _finish(False, time.monotonic() - t0, error="request abandoned by the caller")
        raise


def _on_queue_wait(ahead: int) -> None:
    """Say, in the progress file and the log, that this render is WAITING for the card and is
    not wedged. The wait can be hours by decision (ADR-0083 §4 amended), and the lane alarm
    keys on `job.chunk` moving (ADR-0085 §7) — so a wait that looked like a stall would page
    Daniel every time the design worked.

    Called when the wait begins, when the depth changes and on the queue's heartbeat
    (gpuqueue.py, "a wait keeps saying so"): every call rewrites the progress file, so its
    `updated` keeps moving through an hours-long wait and only a change reaches the log.
    Because `updated` now moves while waiting, it can no longer say how LONG a job has
    waited — `waiting_since` does, and it is the clock the lane alarm's waiting bound reads
    (hosts/msa2/tts-lane-check)."""
    was_waiting = _job is not None and _job.get("waiting_for_card")
    if not was_waiting or _job.get("card_queue_ahead") != ahead:
        logger.info("card queue: %d job(s) ahead — waiting for the card", ahead)
    if _job is not None:
        if not was_waiting:
            _job["waiting_since"] = int(time.time())
        _job.update({"card_queue_ahead": ahead, "waiting_for_card": True})
        _publish_state(force=True)


def _do_speak(text: str, voice: str, out_path: str,
              turn: Optional[gpuqueue.Turn] = None) -> dict:
    """The blocking render, on the executor thread. Advances `_job` as pieces finish."""
    receipt = {}
    for kind, payload in _engine.speak(text, voice, out_path, turn=turn,
                                       on_queue_wait=_on_queue_wait):
        if kind == "start":
            # The turn is ours and the model is loading: say so NOW. Without this write the
            # file kept `waiting_for_card: true` through the whole model load, so the wall
            # drew a job that holds the card as a job waiting for it. `running_since` is the
            # work's own start — `started` is when the request reached this door, before
            # any wait.
            _job.update(pid=payload.get("pid"), waiting_for_card=False,
                        running_since=int(time.time()))
            _publish_state(force=True)
        elif kind == "chunks":
            _job.update(chunks=payload["n"])
            _publish_state(force=True)
        elif kind == "chunk":
            _job.update(chunk=payload["i"] + 1, chunks=payload["n"],
                        audio_s=round(float(_job.get("audio_s") or 0) + payload["audio_s"], 2))
            _publish_state(force=True)      # a finished piece is exactly what the alarm watches
        elif kind == "done":
            receipt = payload
    return receipt


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _engine, _cfg
    try:
        _cfg = sup.config_from_env(os.environ)
    except sup.StartupRefused as exc:
        logger.critical("REFUSING TO START: %s", exc)
        raise
    _engine = sup.Engine(_cfg)
    logger.info("engine: model=%s card=%s hold=%dmin voices=%s max_chars=%d",
                _cfg.model_repo, _cfg.gpu_bdf, _cfg.hold_s // 60,
                ",".join(sup.voice_names(_cfg)) or "NONE", _cfg.max_chars)
    _publish_state(force=True)      # idle, published: clears a file left by a killed process
    hold_task = asyncio.create_task(_hold_loop())
    yield
    hold_task.cancel()
    loop = asyncio.get_running_loop()
    try:
        await loop.run_in_executor(_executor, lambda: _engine.quit("shutdown"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("engine quit at shutdown failed (%s)", exc)
    _engine = None
    _executor.shutdown(wait=False, cancel_futures=True)


async def _hold_loop() -> None:
    """The hold (ADR-0083 §2), on the engine's own thread — the executor serialises it
    behind a running render, so an expiry can never race one."""
    loop = asyncio.get_running_loop()
    while True:
        await asyncio.sleep(HOLD_CHECK_S)
        try:
            expired = await loop.run_in_executor(_executor, _engine.expire_if_idle)
        except Exception as exc:  # noqa: BLE001 — the loop must outlive one bad tick
            logger.warning("hold check failed (%s)", exc)
            continue
        if expired:
            _publish_state(force=True)


app = FastAPI(title="tts-engine-higgs", lifespan=lifespan)


@app.get("/health")
async def health():
    if _engine is None:
        return JSONResponse({"status": "loading"}, status_code=503)
    busy = _lock.locked()
    return {
        # `ok` = the door is open. The model is in the child, spawned on the first render
        # and gone after the hold — an idle pod with no child is healthy, and the card asleep
        # is the point. A latched card refusal shows in `engine.card_refused` and every
        # render 503s until the next start.
        "status": "ok",
        "busy": busy,
        "queue_depth": max(0, _inflight - (1 if busy else 0)),
        "job": dict(_job) if _job else None,
        "last": dict(_last) if _last else None,
        "engine": _engine.state(),
    }


@app.get("/v1/models")
async def models():
    return {"object": "list", "data": [{"id": "higgs", "object": "model", "owned_by": "manamesh"}]}


@app.post("/v1/audio/speech")
async def speech(request: Request):
    global _inflight, _job
    if _engine is None:
        return JSONResponse({"error": "engine still starting"}, status_code=503)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "body must be JSON"}, status_code=400)

    text = (body.get("input") or "").strip()
    if not text:
        return JSONResponse({"error": "input is required"}, status_code=400)
    fmt = (body.get("response_format") or "wav").lower()
    if fmt != "wav":
        return JSONResponse(
            {"error": f"response_format {fmt!r}: this engine answers wav only — the image "
                      "carries no ffmpeg by design and the portal transcodes (ADR-0085 §5)"},
            status_code=400)
    voice = body.get("voice") or ""

    # THE CARD QUEUE ([[gpu-job-queue]]): the ticket is taken HERE, the moment the request has
    # arrived and before it queues behind this engine's own renders. That is what makes the
    # order wall-clock across consumers — a second whisper job arriving while this render is
    # already waiting gets a later number and goes second.
    #
    # A queue that cannot be reached AT RUNTIME answers 503, not 500. The directory is a bind
    # and a bind resolves its source once, so this is not a transient: every later request
    # fails the same way until the container restarts, which is exactly what the caller should
    # be told. Unwrapped it raised through FastAPI as a bare 500 — the same shape as the
    # em-dash bug this engine's first change found, a refusal reaching the caller with the
    # wrong status. `check()` already refuses at STARTUP (supervisor.py); this is the other
    # half. take() cleans up after itself on any exception, so the Turn is left inert.
    turn: Optional[gpuqueue.Turn] = None
    if _cfg is not None and _cfg.queue_dir:
        turn = gpuqueue.Turn(_cfg.queue_dir, "tts-higgs")
        try:
            turn.take()
        except gpuqueue.QueueUnavailable as exc:
            logger.error("card queue unavailable: %s", exc)
            return JSONResponse(
                {"error": f"card queue unavailable: {exc}"}, status_code=503,
                headers={"X-TTS-Engine-Refused": _header_safe(f"card queue: {exc}")})

    _inflight += 1
    try:
        async with _lock:
            out_path = os.path.join(_cfg.out_dir, f"speech-{uuid.uuid4().hex}.wav")
            _job = {"voice": voice, "chars": len(text), "chunk": 0, "chunks": None,
                    "audio_s": 0.0, "started": int(time.time())}
            _publish_state(force=True)
            t0 = time.monotonic()
            loop = asyncio.get_running_loop()
            try:
                receipt = await _guarded(
                    loop.run_in_executor(_executor, _do_speak, text, voice, out_path, turn), t0)
            except sup.JobFailed as exc:
                _finish(False, time.monotonic() - t0, error=str(exc))
                return JSONResponse({"error": str(exc)}, status_code=400)
            except sup.CardRefused as exc:
                _finish(False, time.monotonic() - t0, error=str(exc))
                # 503 + the reason, and the portal FAILS the job with it (ADR-0085 §5 as
                # amended 2026-09-12, back onto ADR-0083 §3's own default: refuse with a
                # distinguishable error, never degrade silently). This body carried
                # `"fallback": "kokoro"` until that amendment — Daniel withdrew the automatic
                # re-run, so the field is gone rather than left advertising a promise nothing
                # keeps. Kokoro is reached by an explicit `model: kokoro` resubmit.
                return JSONResponse({"error": f"card refused: {exc}"}, status_code=503,
                                    headers={"X-TTS-Engine-Refused": _header_safe(str(exc))})
            except Exception as exc:  # noqa: BLE001
                _finish(False, time.monotonic() - t0, error=f"{type(exc).__name__}: {exc}")
                logger.exception("render failed")
                return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=500)
            try:
                with open(out_path, "rb") as fh:
                    data = fh.read()
            finally:
                try:
                    os.unlink(out_path)
                except OSError:
                    pass
            _finish(True, time.monotonic() - t0, receipt)
            logger.info("rendered %d chars as %s in %.1fs (%.3fx realtime, %s chunks)",
                        len(text), voice, receipt.get("engine_s") or 0.0,
                        receipt.get("rtf") or 0.0, receipt.get("chunks"))
            return Response(content=data, media_type="audio/wav",
                            headers={"X-TTS-Engine-Rtf": str(receipt.get("rtf")),
                                     "X-TTS-Engine-Chunks": str(receipt.get("chunks"))})
    finally:
        # After the render generator has finished, so after the child was reaped: releasing
        # earlier would let the next consumer start loading while our model is still on the
        # card (gpuqueue.py). Idempotent, and it covers every refusal path above.
        if turn is not None:
            turn.release()
        _inflight -= 1
