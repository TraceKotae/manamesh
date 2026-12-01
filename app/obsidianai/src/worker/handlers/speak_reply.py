"""speak_reply — a workspace answer, read aloud (ADR-0087).

The router enqueues one after posting an answer's text in a room whose answers are read aloud
(`!tts on`). This handler has the answer rewritten for listening — one Opus turn, offered no
tools — tells the language of what will be spoken, has the speech portal render it on the model
the room reads that language with (`!tts-eng` / `!tts-ger`, Higgs unless the room chose
otherwise — ADR-0087 as amended 2026-11-06) in that model's voice for it, and drops the audio on
the shared /data volume; the router's completion posts it into the room as a voice message and
deletes the file.

The rewrite is best effort: when it fails, the answer is read as written, its markup stripped by
rule (speech.py), and the job's result says so — the router then says it in one line under the
voice message. Nothing checks that a rewrite kept every fact; the text in the room stays the
record, and the result keeps what was spoken beside it.

It runs in the speech lane (worker/lanes.py) — never behind a Claude job and never in front
of one — because a render can wait a long time: the card takes one job at a time, whisper's
included, in the order they arrive; the lane changes nothing about that order. A Kokoro render
needs no card, and still waits behind any render ahead of it, in this lane and in the portal's
one worker (Daniel's call, 2026-11-06: no lane of its own). The text
answer is already in the room, so everything here is a follow-up that may fail; a failure is
the job's, and the room hears about it in one line (api/router.py fail_job).
"""
from __future__ import annotations

import json
import logging
import os

from api_client import Bee1Client
from claude.prompt import PROMPTS_DIR
from claude.runner import run_claude_oneshot
from config import Settings
from note_links import without_edit_links
import rewrite_record
from speech import detect_language, files_changed, speech_text
from tts_client import TtsClient
from tts_models import DEFAULT_MODEL, VOICES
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

# The listening version ([[obsidianai-spoken-answers]]). Opus, Daniel's call: on six real
# answers with tables Sonnet's version had a wrong or missing figure in two and Opus's in
# none (ADR-0087's amendment). The ceiling catches a hung call — the rig's ran 3 to 40
# seconds — and a call that reaches it is read as written, like every other failure.
LISTENING_PROMPT = "spoken_answer.md"
LISTENING_MODEL = "opus"
LISTENING_TIMEOUT = 300


def listening_version(answer: str, config: Settings) -> str:
    """The answer as text written to be heard: one turn, no tools (the runner checks the
    offer), so text an answer quotes from the web can at worst be read aloud. Whatever markup
    the model still wrote is stripped by the rule the fallback uses. Raises when the call
    fails or leaves nothing to say; the caller reads the answer as written instead."""
    prompt = (PROMPTS_DIR / LISTENING_PROMPT).read_text(encoding="utf-8")
    rewrite = run_claude_oneshot(
        f"{prompt}\n<answer>\n{answer}\n</answer>", config.claude_code_path,
        model=LISTENING_MODEL, timeout=LISTENING_TIMEOUT,
    )
    spoken = speech_text(rewrite)
    if not spoken:
        raise RuntimeError("the listening version had nothing speakable in it")
    return spoken


def handle_speak_reply(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)

    # The posted answer, without the `edit` links behind its notes: a link's text is read
    # aloud, and "edit" after every note's name is nothing to hear.
    answer = without_edit_links(payload.get("text", ""), profile.space_url(config.silverbullet_spaces))
    as_written = speech_text(answer)
    if not as_written:
        # e.g. an answer that is only a code block: nothing to render, nothing to post.
        return {"skipped": "no speakable text"}
    if not config.tts_url:
        raise RuntimeError("TTS_URL is not set, so there is no speech service to ask")

    # The rewrite says when it begins and ends, and which text the job goes on to read, so the
    # wall draws it as a station of its own ([[hub-oai-listening-stage]], rewrite_record.py).
    rewrite_record.began(job["id"])
    listening_error = None
    try:
        spoken = listening_version(answer, config)
    except Exception as err:  # noqa: BLE001 — best effort: any failure reads the answer as written
        listening_error = (str(err).strip().splitlines() or [type(err).__name__])[0]
        # The runner's failures say everything in their message; anything else gets its traceback.
        logger.warning(
            "No listening version for job %s (%s); reading the answer as written",
            job["id"], listening_error, exc_info=not isinstance(err, RuntimeError),
        )
        spoken = as_written
    read = rewrite_record.AS_WRITTEN if listening_error else rewrite_record.LISTENING
    rewrite_record.ended(job["id"], read)

    language = detect_language(spoken)
    # The model the room reads this language with, as the router put it on the job when the
    # answer was posted (!tts-eng / !tts-ger). A job from before the commands names none and
    # reads on the default model, as it did. A model this table does not know is refused by name,
    # never rendered in another model's voice — the portal's own rule (app/tts/app/engines.py).
    model = (payload.get("models") or {}).get(language) or DEFAULT_MODEL
    if model not in VOICES:
        raise RuntimeError(
            f"this room reads {language} answers with {model!r}, a speech model obsidianai "
            "does not know"
        )
    voice = VOICES[model][language]
    # What git changed, in one sentence (Daniel: "3 files changed"): the footers that name the
    # files stay text.
    changed = payload.get("changed")
    if isinstance(changed, int) and changed > 0:
        spoken = f"{spoken}\n\n{files_changed(changed, language)}"
    logger.info(
        "Reading job %s aloud: %d chars (%s, the answer has %d), language=%s, model=%s, voice=%s",
        job["id"], len(spoken), read,
        len(answer), language, model, voice,
    )
    audio = TtsClient(config.tts_url).synthesise(
        spoken, target="ephemeral", model=model, voice=voice, fmt="opus",
        filename=RENDER_FILENAME.format(job_id=job["id"]), wait_seconds=WAIT_SECONDS,
    )

    os.makedirs(AUDIO_DROP_DIR, exist_ok=True)
    path = os.path.join(AUDIO_DROP_DIR, f"{job['id']}.opus")
    with open(path, "wb") as f:
        f.write(audio)
    result = {
        "audio_path": path, "language": language, "model": model, "voice": voice,
        "chars": len(spoken), "bytes": len(audio),
        # Which text was read, and the text itself: the receipt to hold against the answer.
        "read": read,
        "spoken": spoken,
    }
    if listening_error:
        result["listening_error"] = listening_error
    return result
