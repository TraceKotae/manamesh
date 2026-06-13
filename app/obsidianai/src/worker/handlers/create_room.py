"""Handler for create_room jobs.

Runs when a user message in an orchestrator room needs a new ephemeral
room. Optionally transcribes audio, then calls Opus to extract a short
title and refined context from the (possibly rambling) user input.

The completion handler in router.py uses the result to create the Matrix
room and chain an ask_claude job.
"""
import json
import logging
import subprocess

from api_client import Bee1Client
from config import Settings
from handlers.transcribe import cleanup_for_display, transcribe_audio
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)

ROOM_EXTRACTION_PROMPT = """\
You are a message intent analyzer. Given a user's raw message (which may \
be a voice transcription with filler words and false starts), extract:

1. A short, descriptive title (3-7 words) that captures the core topic.
2. A refined version of the message that preserves all actionable \
information but removes verbal filler, false starts, and repetition.

Rules:
- The title should be specific enough to distinguish this conversation \
from others. Bad: "Question about notes". Good: "Migrate project notes \
to new structure".
- The refined message should be a clean, complete request. Do not add \
information that was not in the original. Do not remove important \
context, names, or details.
- If the original message is already clean and concise, the refined \
message can be identical.

User message:
{message}

Respond with ONLY a JSON object, no explanation:
{{"title": "...", "context": "..."}}"""


def handle_create_room(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    """Transcribe (if audio) then extract title + context via Opus."""
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)

    user_text = payload.get("text", "")
    audio_filename = payload.get("audio_filename")
    sender = payload.get("sender")
    mode = payload.get("mode")
    attachments = payload.get("attachments")

    # 1. Transcribe if audio (no text provided)
    display_transcription = None
    if audio_filename and not user_text:
        transcription = transcribe_audio(audio_filename, config)
        if not transcription:
            return {"rejected": True}
        user_text = transcription
        display_transcription = cleanup_for_display(transcription, config)

    # 2. Run Opus extraction (title + context)
    extraction = _extract_title_and_context(user_text, config)

    result = {
        "title": extraction["title"],
        "context": extraction["context"],
        "original_text": user_text,
        "sender": sender,
    }
    if display_transcription:
        result["display_transcription"] = display_transcription
    if mode:
        result["mode"] = mode
    if attachments:
        result["attachments"] = attachments
    return result


def _extract_title_and_context(user_text: str, config: Settings) -> dict:
    """Single-turn Opus call to extract title and refined context."""
    prompt = ROOM_EXTRACTION_PROMPT.replace("{message}", user_text)
    try:
        result = subprocess.run(
            [
                config.claude_code_path, "-p", prompt,
                "--output-format", "json",
                "--model", "opus",
                "--max-turns", "1",
                "--permission-mode", "bypassPermissions",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0:
            logger.warning(
                "Opus extraction failed (rc=%d): %s",
                result.returncode, result.stderr[:500],
            )
            return _fallback_extraction(user_text)

        output = json.loads(result.stdout)
        response_text = ""
        if isinstance(output, dict) and "result" in output:
            response_text = output["result"]
        elif isinstance(output, str):
            response_text = output

        response_text = response_text.strip()
        # Strip markdown code fences if present
        if response_text.startswith("```"):
            lines = response_text.split("\n")
            response_text = "\n".join(
                l for l in lines if not l.startswith("```")
            )

        extraction = json.loads(response_text)
        title = extraction.get("title", "")
        context = extraction.get("context", "")
        if not title or not context:
            return _fallback_extraction(user_text)
        return {"title": title, "context": context}

    except Exception:
        logger.exception("Opus extraction failed, using fallback")
        return _fallback_extraction(user_text)


def _fallback_extraction(user_text: str) -> dict:
    """Naive fallback: first 50 chars as title, full text as context."""
    title = user_text[:50].strip()
    if len(user_text) > 50:
        title += "..."
    return {"title": title or "Untitled", "context": user_text}
