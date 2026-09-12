"""The TTS edge — the one piece of the portal that knows it's doing speech.

Everything else (the queue, the API, the worker loop) is engine-agnostic. Swap this function
— POST somewhere else, write a different artifact — and the same portal serves any
'submit work -> get an artifact' job. We speak the OpenAI /v1/audio/speech contract, so an
engine container is swappable underneath without touching a single client (ADR-0043).

SINCE 2026-09-12 THERE ARE TWO ENGINES and the job's `model` picks one (ADR-0085 §5,
engines.py). Three things follow, and each is a decision rather than plumbing:

  * **A refusal FAILS the job.** There is no automatic fallback to the other engine — Kokoro's
    answer is a different VOICE, so degrading silently means a briefing that arrives sounding
    wrong. `model: kokoro` on a resubmit is the explicit manual lane (Daniel, 2026-09-12).
  * **The fault is CLASSIFIED, not just recorded.** `engine` for a 5xx or an unreachable
    engine, `caller` for a 4xx (a voice that is not in the registry, a format nobody declared),
    `portal` for our own transcode or write failing. The lane alarm reds on `engine` only —
    which is what keeps "failing jobs are accepted" from meaning "failing jobs are silent"
    without paging Daniel about a client's typo (hosts/msa2/tts-lane-check).
  * **The answer is STREAMED to disk, never buffered.** `resp.content` holds the whole render
    in memory, and this container has a 1 GiB ceiling: a briefing is ~6 MB but a three-hour
    audiobook WAV at 24 kHz mono is ~520 MB, and the transcode wants a file anyway.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import httpx

from . import transcode
from .config import Settings
from .engines import Engine
from .targets import Target


@dataclass(frozen=True)
class Rendered:
    """What the worker records: where the artifact is, and which engine made it."""
    artifact: str
    engine: str


class SynthFailed(RuntimeError):
    """A job that will not produce audio, with the fault classified for the row.

    `fault` is one of the three literals below; `status` is the engine's HTTP status when
    there was one. ⚠ The fault literals are the contract the lane alarm reads
    (hosts/msa2/tts-lane-check), and `checks.tts-lane-check-tests` SCANS THIS FILE for them —
    so adding a fourth class here fails the gate until the checker knows it, rather than
    quietly falling outside the rule."""

    FAULT_ENGINE = "engine"
    FAULT_CALLER = "caller"
    FAULT_PORTAL = "portal"

    def __init__(self, message: str, fault: str, status: int | None = None):
        super().__init__(message)
        self.fault = fault
        self.status = status


def _timeout(settings: Settings) -> httpx.Timeout:
    """Per-operation, never one number for all four.

    `read` is a ceiling on (card queue wait + model load + render) because the engine sends no
    bytes until the render is done — a flat 3600 s across all four FAILED any job whose wait
    plus render passed an hour (ADR-0085 §7). `connect` stays short: this is loopback, so a
    slow connect is a dead engine, not a busy one."""
    return httpx.Timeout(connect=settings.engine_connect_timeout,
                         read=settings.engine_read_timeout,
                         write=settings.engine_write_timeout,
                         pool=settings.engine_connect_timeout)


async def synthesise(job, target: Target, engine: Engine, settings: Settings, *,
                     transport=None) -> Rendered:
    """Render `job`'s text through `engine` and return the written artifact.

    `transport` is a test seam (an httpx.MockTransport); production passes None so httpx uses
    its real transport."""
    payload = json.loads(job["payload"])
    # The voice, in the only order that works: what the job asked for, then what the TARGET
    # pins (None today for all three — the seam is there for a destination that wants one
    # language), then the ENGINE's own. A deploy-wide default cannot come last here, because
    # the two engines do not share voice names.
    voice = payload.get("voice") or target.default_voice or engine.default_voice
    want_fmt = (payload.get("format") or settings.default_format).lower()
    # Ask the engine for what it emits itself; anything else it renders as WAV and we convert.
    # Higgs is wav-only by decision (its image has no ffmpeg, ADR-0085 §5).
    engine_fmt = want_fmt if want_fmt in engine.native_formats else "wav"
    if engine_fmt != want_fmt and not transcode.supported(want_fmt):
        raise SynthFailed(
            f"format {want_fmt!r}: engine {engine.name!r} does not emit it and the portal has "
            f"no encoder declared for it", SynthFailed.FAULT_CALLER)

    body = {"model": engine.name, "input": payload["text"], "voice": voice,
            "response_format": engine_fmt}

    out_dir = Path(target.dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # A client-chosen filename (validated at submit, main.py) names the artifact for
    # human-browsed targets (briefing/audiobook in Jellyfin/Nextcloud); same name = overwrite,
    # which is what makes a re-submitted daily briefing idempotent. Path(...).name is a
    # defence-in-depth strip should anything path-like ever get past the API validation.
    stem = Path(payload.get("filename") or job["id"]).name
    artifact = out_dir / f"{stem}.{want_fmt}"
    raw = out_dir / f".{stem}.{engine_fmt}.part"

    try:
        await _fetch(body, engine, settings, raw, transport=transport)
        if engine_fmt == want_fmt:
            os.replace(raw, artifact)          # atomic: no reader sees a half-written artifact
        else:
            try:
                await transcode.to_format(settings.ffmpeg_bin, str(raw), str(artifact),
                                          want_fmt)
            except transcode.TranscodeError as exc:
                # OUR fault, not the engine's: it answered, we could not convert.
                raise SynthFailed(str(exc), SynthFailed.FAULT_PORTAL) from exc
    finally:
        try:
            os.unlink(raw)
        except OSError:
            pass
    return Rendered(artifact=str(artifact), engine=engine.name)


async def _fetch(body: dict, engine: Engine, settings: Settings, dest: Path, *,
                 transport=None) -> None:
    """POST the text and stream the audio to `dest`, classifying every way it can fail."""
    try:
        async with httpx.AsyncClient(timeout=_timeout(settings),
                                     transport=transport) as client:
            async with client.stream("POST", f"{engine.url}/v1/audio/speech",
                                     json=body) as resp:
                if resp.status_code != 200:
                    # The body carries the engine's own reason (a card refusal, an unreachable
                    # card queue, a voice that is not in the registry) and it is the whole
                    # value of failing loudly — so it is read before being thrown away.
                    await resp.aread()
                    reason = _reason(resp)
                    fault = (SynthFailed.FAULT_CALLER if 400 <= resp.status_code < 500
                             else SynthFailed.FAULT_ENGINE)
                    raise SynthFailed(
                        f"{engine.name} refused with HTTP {resp.status_code}: {reason}",
                        fault, status=resp.status_code)
                with open(dest, "wb") as fh:
                    async for chunk in resp.aiter_bytes():
                        fh.write(chunk)
    except httpx.HTTPError as exc:
        # Never reached it, or it died mid-answer. The engine's fault by definition: a timeout
        # here means six hours with no bytes, which is not a slow render, and a connect error
        # means the container is not there.
        raise SynthFailed(f"{engine.name} unreachable: {type(exc).__name__}: {exc}",
                          SynthFailed.FAULT_ENGINE) from exc


def _reason(resp: httpx.Response) -> str:
    """The engine's reason, from the body's `error` if it speaks our shape, else the header it
    sets, else the raw text. Trimmed: this lands in a job row a human reads."""
    try:
        body = resp.json()
        if isinstance(body, dict) and body.get("error"):
            return str(body["error"])[:400]
    except Exception:  # noqa: BLE001 — a non-JSON body is a fact, not an error
        pass
    return (resp.headers.get("X-TTS-Engine-Refused") or resp.text or "")[:400].strip()
