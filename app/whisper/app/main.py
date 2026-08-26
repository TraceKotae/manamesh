"""Minimal FastAPI wrapper around faster-whisper's WhisperModel.

Uses WhisperModel.transcribe() directly (NOT BatchedInferencePipeline) so that
the temperature fallback mechanism and all anti-hallucination parameters work
as designed.  Exposes an OpenAI-compatible /v1/audio/transcriptions endpoint.

Concurrency model (Phase 7 reconstruction — differs from the bee1-era original):
exactly ONE transcription runs at a time; further requests QUEUE in arrival
order instead of being declined. The asyncio.Lock is FIFO-fair and the actual
model call runs in a dedicated single-thread executor, so the event loop — and
therefore /health — stays responsive for the whole (potentially hours-long)
job. The original consumed the generator on the event loop, which froze /health
and made the docker healthcheck flap; it also *accidentally* serialized
concurrent requests — the lock keeps that OOM protection, deliberately.
Requires --workers 1 (see image.nix Cmd): the queue lives in-process.
"""

import asyncio
import json
import logging
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Form, Request, Response, UploadFile
from fastapi.responses import JSONResponse

logger = logging.getLogger("whisper-api")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

# ---------------------------------------------------------------------------
# Configuration from environment
# ---------------------------------------------------------------------------
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "large-v3")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "auto")
# 0 = let ctranslate2 decide. Set this to the container's CPU allocation
# (e.g. cpuset 0-7 -> 8) so the thread pool matches what docker actually grants.
WHISPER_CPU_THREADS = int(os.getenv("WHISPER_CPU_THREADS", "0"))

# Default temperature fallback list — Whisper's built-in anti-hallucination
# mechanism retries with progressively higher temperatures when a segment has
# high compression ratio or low log probability.
DEFAULT_TEMPERATURE = "0.0,0.2,0.4,0.6,0.8,1.0"

# Where the running job's progress is published as a FILE (schema whisper-job/v1);
# empty = no file, /health only. The pod bind-mounts /var/lib/whisper/state so msa2's
# recording-stats reads it host-side — the obsidianai/tts direct-read mold: no new
# mesh grant, no API round-trip ([[whisper-progress-marker]]).
WHISPER_STATE_FILE = os.getenv("WHISPER_STATE_FILE", "")
# A segment costs up to a minute of CPU on large-v3 float32, but short ones can come
# every second; writes are throttled to this so the file never becomes disk chatter.
STATE_WRITE_MIN_S = 2.0

# ---------------------------------------------------------------------------
# Global model — loaded once at startup via lifespan
# ---------------------------------------------------------------------------
_model = None
_model_name = ""

# One job at a time, FIFO. The lock serializes (asyncio.Lock wakes waiters in
# arrival order); the single-thread executor is where the blocking model call
# lives so the event loop never stalls. _inflight counts admitted-but-unfinished
# requests; it is only ever touched on the event loop and is decremented in a
# finally, so a cancelled/disconnected request can never make it drift.
_transcribe_lock = asyncio.Lock()
_transcribe_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="transcribe")
_inflight = 0

# The running job's own facts ([[whisper-progress-marker]]): set by the endpoint once
# it holds the lock, advanced per segment by _do_transcribe on the executor thread,
# cleared by _finish_job. Key updates on a dict are atomic under the GIL and /health
# only ever copies it, so no lock. Exactly one job runs at a time, so "the job" needs
# no id. `_last` is the most recent finished job — a consumer's honest rate estimate.
_job: Optional[dict] = None
_last: Optional[dict] = None
_state_written_at = 0.0


def _job_state() -> dict:
    return {"schema": "whisper-job/v1", "updated": int(time.time()),
            "job": dict(_job) if _job else None,
            "last": dict(_last) if _last else None}


def _publish_state(force: bool = False) -> None:
    """Write the job file atomically (tmp + rename), throttled unless forced.

    Best-effort by design: a full disk must never fail a transcription. Runs on
    whichever thread advanced the job. `updated` is the consumer's liveness clock —
    a file that stops moving mid-job means this process died (the finally that
    clears it never ran), and startup republishes an idle state for that case.
    """
    global _state_written_at
    if not WHISPER_STATE_FILE:
        return
    now = time.monotonic()
    if not force and now - _state_written_at < STATE_WRITE_MIN_S:
        return
    _state_written_at = now
    try:
        d = os.path.dirname(WHISPER_STATE_FILE) or "."
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".job-", dir=d)
        with os.fdopen(fd, "w") as fh:
            json.dump(_job_state(), fh)
        os.replace(tmp, WHISPER_STATE_FILE)
    except OSError as exc:
        logger.warning("job state not written (%s)", exc)


def _finish_job(ok: bool, elapsed: float) -> None:
    """Retire the running job into `_last` and publish the idle state."""
    global _job, _last
    job, _job = _job, None
    if job is not None:
        _last = {**job, "finished": int(time.time()),
                 "elapsed_s": round(elapsed, 1), "ok": ok}
    _publish_state(force=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _model, _model_name
    logger.info(
        "Loading model=%s device=%s compute_type=%s cpu_threads=%d",
        WHISPER_MODEL, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE, WHISPER_CPU_THREADS,
    )
    t0 = time.monotonic()

    from faster_whisper import WhisperModel
    _model = WhisperModel(
        WHISPER_MODEL,
        device=WHISPER_DEVICE,
        compute_type=WHISPER_COMPUTE_TYPE,
        cpu_threads=WHISPER_CPU_THREADS,
    )
    _model_name = WHISPER_MODEL

    elapsed = time.monotonic() - t0
    logger.info("Model loaded in %.1fs", elapsed)
    # Idle, published: clears a job file left behind by a process killed mid-job.
    _publish_state(force=True)
    yield
    _model = None
    _transcribe_executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="whisper-api", lifespan=lifespan)

# ---------------------------------------------------------------------------
# Helper: parse form values
# ---------------------------------------------------------------------------

def parse_bool_form(value: str) -> bool:
    """Parse a boolean from an HTML form string value."""
    return value.lower() in ("true", "1", "yes")


def parse_temperature(value: str) -> list[float]:
    """Parse temperature from a comma-separated string into a list of floats.

    Single value: "0.0" -> [0.0]
    Fallback list: "0.0,0.2,0.4,0.6,0.8,1.0" -> [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    """
    parts = [p.strip() for p in value.split(",") if p.strip()]
    return [float(p) for p in parts]


def parse_vad_parameters(value: Optional[str]) -> Optional[dict]:
    """Parse the optional vad_parameters form field (a JSON object string).

    Passed through to faster-whisper's Silero VAD options, e.g.
    '{"min_silence_duration_ms": 500, "speech_pad_ms": 400}'.
    Returns None when unset; raises ValueError on malformed input.
    """
    if value is None or value.strip() == "":
        return None
    parsed = json.loads(value)
    if not isinstance(parsed, dict):
        raise ValueError("vad_parameters must be a JSON object")
    return parsed


# ---------------------------------------------------------------------------
# Response formatting
# ---------------------------------------------------------------------------

def _segments_to_text(segments: list[dict]) -> str:
    return " ".join(seg["text"].strip() for seg in segments).strip()


def format_json_response(segments: list[dict], info) -> dict:
    """Minimal OpenAI-compatible JSON response: {"text": "..."}."""
    return {"text": _segments_to_text(segments)}


def format_verbose_json_response(segments: list[dict], info) -> dict:
    """Full verbose_json response matching OpenAI spec.

    The DnD pipeline parses: segments[].{start, end, text}, text, language, duration.
    """
    return {
        "text": _segments_to_text(segments),
        "language": info.language if info else "unknown",
        "duration": info.duration if info else 0.0,
        "segments": segments,
    }


def _format_timestamp_srt(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _format_timestamp_vtt(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def format_srt(segments: list[dict]) -> str:
    lines = []
    for i, seg in enumerate(segments, 1):
        start = _format_timestamp_srt(seg["start"])
        end = _format_timestamp_srt(seg["end"])
        lines.append(f"{i}\n{start} --> {end}\n{seg['text'].strip()}\n")
    return "\n".join(lines)


def format_vtt(segments: list[dict]) -> str:
    lines = ["WEBVTT", ""]
    for seg in segments:
        start = _format_timestamp_vtt(seg["start"])
        end = _format_timestamp_vtt(seg["end"])
        lines.append(f"{start} --> {end}\n{seg['text'].strip()}\n")
    return "\n".join(lines)


def format_response(
    segments: list[dict], info, response_format: str
) -> Response:
    if response_format == "verbose_json":
        return JSONResponse(format_verbose_json_response(segments, info))
    if response_format == "text":
        return Response(
            content=_segments_to_text(segments), media_type="text/plain"
        )
    if response_format == "srt":
        return Response(content=format_srt(segments), media_type="text/plain")
    if response_format == "vtt":
        return Response(content=format_vtt(segments), media_type="text/plain")
    # Default: json
    return JSONResponse(format_json_response(segments, info))


# ---------------------------------------------------------------------------
# The blocking part — runs on the dedicated single-thread executor
# ---------------------------------------------------------------------------

def _do_transcribe(tmp_path: str, transcribe_kwargs: dict, use_word_ts: bool):
    """Run the model and consume the segment generator. Pure sync; never call
    on the event loop. Returns (segments, info)."""
    segments_gen, info = _model.transcribe(tmp_path, **transcribe_kwargs)

    # `info` arrives BEFORE the first segment is decoded: the denominator is known
    # from the start, and the progress file can say "0 of 3612 s" honestly.
    if _job is not None:
        dur = getattr(info, "duration", None)
        _job["duration_s"] = round(float(dur), 2) if dur is not None else None
        _job["language"] = getattr(info, "language", None)
        _publish_state(force=True)

    segments = []
    for seg in segments_gen:
        seg_dict = {
            "id": seg.id,
            "start": seg.start,
            "end": seg.end,
            "text": seg.text,
            "temperature": seg.temperature,
            "avg_logprob": seg.avg_logprob,
            "compression_ratio": seg.compression_ratio,
            "no_speech_prob": seg.no_speech_prob,
        }
        if use_word_ts and seg.words:
            seg_dict["words"] = [
                {"start": w.start, "end": w.end, "word": w.word, "probability": w.probability}
                for w in seg.words
            ]
        segments.append(seg_dict)
        # Seconds of AUDIO reached — the only honest numerator; `segments` is a
        # count with no total and is never a fraction.
        if _job is not None:
            _job["processed_s"] = round(float(seg.end), 2)
            _job["segments"] = len(segments)
            _publish_state()

    return segments, info


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    if _model is None:
        return JSONResponse({"status": "loading"}, status_code=503)
    busy = _transcribe_lock.locked()
    return {
        "status": "ok",
        "busy": busy,
        # Requests waiting behind the running one (the runner itself is `busy`).
        "queue_depth": max(0, _inflight - (1 if busy else 0)),
        # The running job's own facts ([[whisper-progress-marker]]), null when idle:
        # processed_s / duration_s is the fraction; the caller's filename is the
        # identity (whisper never knows a session — the consumer attributes it).
        "job": dict(_job) if _job else None,
        "last": dict(_last) if _last else None,
    }


@app.get("/v1/models")
async def models():
    return {
        "data": [
            {
                "id": _model_name,
                "object": "model",
                "owned_by": "faster-whisper",
            }
        ]
    }


@app.post("/v1/audio/transcriptions")
async def transcribe(
    request: Request,
    file: UploadFile,
    model: str = Form(default=WHISPER_MODEL),
    language: Optional[str] = Form(default=None),
    prompt: Optional[str] = Form(default=None),
    response_format: str = Form(default="json"),
    temperature: str = Form(default=DEFAULT_TEMPERATURE),
    beam_size: int = Form(default=5),
    best_of: int = Form(default=5),
    condition_on_previous_text: str = Form(default="true"),
    no_speech_threshold: float = Form(default=0.6),
    compression_ratio_threshold: float = Form(default=2.4),
    log_prob_threshold: float = Form(default=-1.0),
    repetition_penalty: float = Form(default=1.0),
    no_repeat_ngram_size: int = Form(default=0),
    hallucination_silence_threshold: Optional[float] = Form(default=None),
    vad_filter: str = Form(default="false"),
    word_timestamps: str = Form(default="false"),
    hotwords: Optional[str] = Form(default=None),
    vad_parameters: Optional[str] = Form(default=None),
):
    global _inflight, _job

    if _model is None:
        return JSONResponse({"error": "Model not loaded"}, status_code=503)

    if model != _model_name:
        logger.info(
            "Requested model=%s differs from loaded=%s, using loaded model",
            model, _model_name,
        )

    # Parse form values (before any disk I/O so a bad request costs nothing)
    temps = parse_temperature(temperature)
    cond_prev = parse_bool_form(condition_on_previous_text)
    use_vad = parse_bool_form(vad_filter)
    use_word_ts = parse_bool_form(word_timestamps)
    try:
        vad_params = parse_vad_parameters(vad_parameters)
    except ValueError as e:
        return JSONResponse({"error": f"invalid vad_parameters: {e}"}, status_code=400)

    # Stream the upload to a temp file in chunks — a multi-hour recording must
    # never be buffered into RAM in one piece (the original read() did).
    suffix = os.path.splitext(file.filename or "audio.wav")[1] or ".wav"
    size = 0
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp_path = tmp.name
        while chunk := await file.read(1024 * 1024):
            tmp.write(chunk)
            size += len(chunk)

    transcribe_kwargs = dict(
        language=language,
        initial_prompt=prompt,
        temperature=temps,
        beam_size=beam_size,
        best_of=best_of,
        condition_on_previous_text=cond_prev,
        no_speech_threshold=no_speech_threshold,
        compression_ratio_threshold=compression_ratio_threshold,
        log_prob_threshold=log_prob_threshold,
        repetition_penalty=repetition_penalty,
        no_repeat_ngram_size=no_repeat_ngram_size,
        hallucination_silence_threshold=hallucination_silence_threshold,
        vad_filter=use_vad,
        word_timestamps=use_word_ts,
        hotwords=hotwords,
        vad_parameters=vad_params,
    )

    _inflight += 1
    queued_at = time.monotonic()
    try:
        async with _transcribe_lock:
            # The client may have hung up while queued — don't burn hours of
            # CPU on a job nobody is waiting for.
            if await request.is_disconnected():
                logger.info(
                    "Client disconnected while queued, skipping %s", file.filename
                )
                return JSONResponse({"error": "client disconnected"}, status_code=499)

            waited = time.monotonic() - queued_at
            logger.info(
                "Transcribing %s (%.1f KB, language=%s, beam_size=%d, "
                "temperature=%s, condition_on_previous_text=%s, vad_filter=%s, "
                "hotwords=%s, queued %.1fs)",
                file.filename, size / 1024, language, beam_size,
                temps, cond_prev, use_vad,
                "yes" if hotwords else "no", waited,
            )
            t0 = time.monotonic()
            _job = {"file": file.filename, "size_b": size, "started": int(time.time()),
                    "queued_s": round(waited, 1), "duration_s": None,
                    "processed_s": 0.0, "segments": 0, "language": None}
            _publish_state(force=True)

            loop = asyncio.get_running_loop()
            ok = False
            try:
                segments, info = await loop.run_in_executor(
                    _transcribe_executor, _do_transcribe, tmp_path, transcribe_kwargs, use_word_ts
                )
                ok = True
            finally:
                _finish_job(ok, time.monotonic() - t0)

            elapsed = time.monotonic() - t0
            logger.info(
                "Transcription complete: %d segments, %.1fs elapsed, language=%s",
                len(segments), elapsed, info.language if info else "unknown",
            )

            return format_response(segments, info, response_format)

    finally:
        _inflight -= 1
        os.unlink(tmp_path)
