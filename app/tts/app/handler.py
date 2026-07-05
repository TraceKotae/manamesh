"""The TTS edge — the one piece of the portal that knows it's doing speech.

Everything else (the queue, the API, the worker loop) is engine-agnostic. Swap this function
— POST somewhere else, write a different artifact — and the same portal serves any
'submit work -> get an artifact' job. We speak the OpenAI /v1/audio/speech contract, so the
engine container (Chatterbox today, Kokoro tomorrow) is swappable underneath without touching
a single client (ADR-0043)."""
from __future__ import annotations

import json
from pathlib import Path

import httpx

from .config import Settings
from .targets import Target


async def synthesise(job, target: Target, settings: Settings, *, transport=None) -> str:
    """Render `job`'s text to audio via the engine and return the written artifact path.

    `transport` is a test seam (an httpx.MockTransport); production passes None so httpx uses
    its real transport."""
    payload = json.loads(job["payload"])
    body = {
        "model": payload.get("model") or settings.default_model,
        "input": payload["text"],
        "voice": payload.get("voice") or target.default_voice,
        # wav by default — lossless + universal for batch listen-to audio, a NATIVE
        # /v1/audio/speech output on Kokoro (no ffmpeg transcode). Per-job `format` overrides.
        "response_format": payload.get("format") or settings.default_format,
    }
    async with httpx.AsyncClient(timeout=settings.engine_timeout, transport=transport) as client:
        resp = await client.post(f"{settings.engine_url}/v1/audio/speech", json=body)
        resp.raise_for_status()
        audio = resp.content

    out_dir = Path(target.dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # A client-chosen filename (validated at submit, main.py) names the artifact for
    # human-browsed targets (briefing/audiobook in Jellyfin/Nextcloud); same name = overwrite,
    # which is what makes a re-submitted daily briefing idempotent. Path(...).name is a
    # defence-in-depth strip should anything path-like ever get past the API validation.
    stem = Path(payload.get("filename") or job["id"]).name
    artifact = out_dir / f"{stem}.{body['response_format']}"
    artifact.write_bytes(audio)
    return str(artifact)
