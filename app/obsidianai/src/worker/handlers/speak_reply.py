"""speak_reply — a workspace answer, read aloud (ADR-0087).

The router enqueues one after posting an answer's text in a room whose answers are read aloud
(`!tts on`). This handler flattens the answer into prose, picks the voice by its language,
has the speech portal render it on Higgs, and drops the audio on the shared /data volume; the
router's completion posts it into the room as a voice message and deletes the file.

It runs in the speech lane (worker/lanes.py) — never behind a Claude job and never in front
of one — because a render can wait a long time: the card takes one job at a time, whisper's
included, in the order they arrive; the lane changes nothing about that order. The text
answer is already in the room, so everything here is a follow-up that may fail; a failure is
the job's, and the room hears about it in one line (api/router.py fail_job).
"""
from __future__ import annotations

import json
import logging
import os

from api_client import Bee1Client
from config import Settings
from speech import VOICES, detect_language, speech_text
from tts_client import TtsClient
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

# Worker and backend share the container filesystem; /data is the shared volume.
AUDIO_DROP_DIR = "/data/speech-replies"

# A CEILING, NOT A DELAY — the client returns the moment the render is done. Sized to the
# portal's own engine read ceiling (ADR-0085 §7, 21600 s), which is what fails a render that
# waited too long for the card: waiting here any less would give up on renders the portal
# still finishes, spending card time on audio nobody fetches.
WAIT_SECONDS = 21600

# The name the portal gives this job's render, and how the wall finds it: hoststats joins the
# message strip's `speak` station to the portal row carrying this filename and reads the
# render's pieces from the engine's progress file ([[hub-oai-speak-stage]]). A worker restart
# re-renders under the same name, and the newest row wins there.
# ⚠ A CONTRACT WITH ANOTHER TREE: hosts/msa2/hoststats reads this literal in the gate and
# fails when its own copy differs — change both or neither.
RENDER_FILENAME = "speak_reply-{job_id}"


def handle_speak_reply(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)

    spoken = speech_text(payload.get("text", ""))
    if not spoken:
        # e.g. an answer that is only a code block: nothing to render, nothing to post.
        return {"skipped": "no speakable text"}
    if not config.tts_url:
        raise RuntimeError("TTS_URL is not set, so there is no speech service to ask")

    language = detect_language(spoken)
    voice = VOICES[language]
    logger.info(
        "Reading job %s aloud: %d chars, language=%s, voice=%s",
        job["id"], len(spoken), language, voice,
    )
    audio = TtsClient(config.tts_url).synthesise(
        spoken, target="ephemeral", model="higgs", voice=voice, fmt="opus",
        filename=RENDER_FILENAME.format(job_id=job["id"]), wait_seconds=WAIT_SECONDS,
    )

    os.makedirs(AUDIO_DROP_DIR, exist_ok=True)
    path = os.path.join(AUDIO_DROP_DIR, f"{job['id']}.opus")
    with open(path, "wb") as f:
        f.write(audio)
    return {
        "audio_path": path, "language": language, "voice": voice,
        "chars": len(spoken), "bytes": len(audio),
    }
