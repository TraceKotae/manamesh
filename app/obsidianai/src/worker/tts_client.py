"""Client for the estate TTS job portal (ADR-0043) — the whisperclient mirror.

Submit -> poll -> fetch against http://<scar_tts mesh ip>:8000 (TTS_URL; the
srv_acc_tts grant). Two callers: briefing_assemble for the spoken morning report
(ADR-0046) with target='briefing' — the portal writes the audio to
/tank/media/briefings (Jellyfin/Nextcloud) AND serves the same artifact back
via GET /jobs/{id}/audio for the Matrix voice message — and speak_reply for a
workspace answer read aloud (ADR-0087), target='ephemeral', fetched back the same way.

Callers treat TTS as BEST-EFFORT (the portal README contract): raise nothing
fatal upward — a synth failure must never fail the client's primary job.
"""
from __future__ import annotations

import logging
import time

import requests

logger = logging.getLogger(__name__)

# A CEILING, NOT A DELAY: this client polls and returns the moment the job is done.
#
# 300 s until 2026-09-12, sized for Kokoro at ~10x realtime, where a multi-minute briefing
# synthesised in seconds. ADR-0085 §7 raises it to 900 because the card engine renders at
# UNDER 1x: a two-minute briefing is ~130 s of work, and 300 s was inside that only by
# coincidence — one longer briefing and it would have expired while the render was fine.
# 1800 since 2026-10-24 (ADR-0085 §7's amendment, Daniel's call): from 10-21 the morning's
# file landed 16.5–18 min after it was asked for, just past 900 s, four mornings running,
# and none of them got its voice message. The claude lane, where the briefing runs, waits
# with it.
#
# ⚠ What 1800 s does NOT cover, named so nobody reads it as a guarantee: since
# [[gpu-job-queue]] the card is taken one job at a time in arrival order, so a briefing can
# WAIT behind a transcribe before it starts — hours, by decision. This ceiling expiring
# therefore costs the Matrix voice message and never the file: the portal keeps rendering
# and the artifact still lands in /tank/media/briefings for Jellyfin/Nextcloud. The briefing
# itself is unaffected either way — TTS is best-effort here (the portal README contract).
DEFAULT_WAIT_SECONDS = 1800
POLL_INTERVAL = 2.0


class TtsError(RuntimeError):
    pass


class TtsClient:
    def __init__(self, base_url: str, timeout: int = 30):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def synthesise(
        self,
        text: str,
        *,
        target: str = "briefing",
        filename: str | None = None,
        voice: str | None = None,
        fmt: str | None = None,
        model: str | None = None,
        wait_seconds: int = DEFAULT_WAIT_SECONDS,
    ) -> bytes:
        """Submit, poll until done, and return the audio bytes.

        `model` names the engine (`higgs` or `kokoro`); None takes the portal's
        default. Raises TtsError on submit failure, job failure, or timeout — the
        caller decides how soft to treat that (briefing: log + carry on).
        """
        body: dict = {"text": text, "target": target}
        if filename:
            body["filename"] = filename
        if voice:
            body["voice"] = voice
        if model:
            body["model"] = model
        if fmt:
            body["format"] = fmt
        resp = self.session.post(
            f"{self.base_url}/jobs", json=body, timeout=self.timeout
        )
        if resp.status_code != 200:
            raise TtsError(f"submit failed: HTTP {resp.status_code} {resp.text[:200]}")
        job_id = resp.json()["job_id"]

        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            st = self.session.get(
                f"{self.base_url}/jobs/{job_id}", timeout=self.timeout
            )
            st.raise_for_status()
            job = st.json()
            if job["status"] == "done":
                audio = self.session.get(
                    f"{self.base_url}/jobs/{job_id}/audio", timeout=self.timeout
                )
                audio.raise_for_status()
                logger.info(
                    "tts job %s done (%d bytes, target=%s)",
                    job_id, len(audio.content), target,
                )
                return audio.content
            if job["status"] == "failed":
                raise TtsError(f"tts job {job_id} failed: {job.get('error')}")
            time.sleep(POLL_INTERVAL)
        raise TtsError(f"tts job {job_id} not done after {wait_seconds}s")
