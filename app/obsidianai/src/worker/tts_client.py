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
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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

# A poll or an audio fetch that loses its connection is asked again; the submit never is.
#
# On 2026-11-03 one status poll for an answer being read aloud found its connection closed with
# no answer ("Remote end closed connection without response"). With no second try the job failed,
# and the portal finished the audio nine minutes later: the third answer lost so since 2026-10-27,
# all three long renders, whose many polls give a stall more chances ([[obsidianai-tts-poll-drop]]).
# The likely cause, not proven: obsidianai and tts are two peers on msa2 that reach each other
# through a NetBird relay (ADR-0068), the portal's uvicorn closes a connection quiet for 5 s, and
# a poll that stalls on the relay for a few seconds arrives at a closed connection.
#
# Five more tries, the first at once and the rest after 2, 4, 8 and 16 s: a portal still
# unreachable after that fails the job as before. Only GET is retried — asking for a job or its
# audio again changes nothing — and the submit keeps requests' default of no retry, because a
# submit sent twice renders twice. urllib3 logs each retry as a WARNING, `Retrying (Retry(total=…))
# after connection broken by …`, and that line in the worker's journal is the only trace of one.
POLL_RETRY = Retry(total=5, backoff_factor=1, allowed_methods=frozenset({"GET"}))


class TtsError(RuntimeError):
    pass


class TtsClient:
    def __init__(self, base_url: str, timeout: int = 30):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.mount("http://", HTTPAdapter(max_retries=POLL_RETRY))
        self.session.mount("https://", HTTPAdapter(max_retries=POLL_RETRY))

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
        # Not through self.session: the submit keeps requests' default of no retry (POLL_RETRY).
        resp = requests.post(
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
