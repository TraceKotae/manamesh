import json
import logging
import os
import re
import socket
import subprocess
import tempfile

import requests
import urllib3

from api_client import Bee1Client
from config import Settings
from vault_profiles import VaultProfile

logger = logging.getLogger(__name__)


class _KeepAliveAdapter(requests.adapters.HTTPAdapter):
    """HTTPAdapter that enables SO_KEEPALIVE on every connection and sets
    aggressive TCP keepalive intervals so a dead peer (cable yank, kernel
    panic, network partition) is detected in a few minutes instead of the
    full WHISPER_REQUEST_TIMEOUT (which is 24h in production).

    Without this, an obsidianai worker blocked on a long Whisper POST to
    the estate whisper server will not notice that server's abrupt
    disappearance until the full read timeout fires — Python
    requests/urllib3 does not enable SO_KEEPALIVE by default, and Linux's
    tcp_keepalive_time defaults to 7200s anyway. With it, dead-peer
    detection runs about 60s + 30s * 10 = ~6 minutes after the last byte
    of traffic.

    The TCP keepalive constants are Linux-only; getattr fallbacks let
    this adapter run cleanly on macOS dev machines (where TCP_KEEPIDLE,
    TCP_KEEPINTVL, TCP_KEEPCNT are not always defined) without losing
    the SO_KEEPALIVE base setting.
    """

    def init_poolmanager(self, *args, **kwargs):
        socket_options = list(
            urllib3.connection.HTTPConnection.default_socket_options
        )
        socket_options.append((socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1))
        for name, value in (
            ("TCP_KEEPIDLE", 60),    # first probe after 60s of idle
            ("TCP_KEEPINTVL", 30),   # retry every 30s
            ("TCP_KEEPCNT", 10),     # give up after 10 probes (~5 min total)
        ):
            const = getattr(socket, name, None)
            if const is not None:
                socket_options.append((socket.IPPROTO_TCP, const, value))
        kwargs["socket_options"] = socket_options
        return super().init_poolmanager(*args, **kwargs)


# Module-level session for the Whisper POST. Only the transcription lane's
# single thread runs transcribe/create_room jobs (ADR-0055), so a shared
# session is safe; pooling and connection reuse benefits are minor here
# (one request per job) but the keepalive adapter is the whole point. Only
# the long-running POST goes through this session — the audio download is
# a localhost call and doesn't need keepalive tuning.
_whisper_session = requests.Session()
_whisper_session.mount("http://", _KeepAliveAdapter())
_whisper_session.mount("https://", _KeepAliveAdapter())


def transcribe_audio(audio_filename: str, config: Settings) -> str | None:
    """Core transcription: download audio, convert, send to Whisper.

    Returns the transcription text, or None if rejected as hallucination.
    Reusable by both handle_transcribe and handle_create_room.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        ogg_path = os.path.join(tmpdir, audio_filename)
        logger.info("Downloading audio: %s", audio_filename)
        resp = requests.get(
            f"{config.bee1_api_url}/audio/{audio_filename}",
            timeout=30,
        )
        resp.raise_for_status()
        with open(ogg_path, "wb") as f:
            f.write(resp.content)

        wav_path = os.path.join(tmpdir, "audio.wav")
        logger.info("Converting ogg to wav")
        result = subprocess.run(
            ["ffmpeg", "-i", ogg_path, "-ar", "16000", "-ac", "1", wav_path, "-y"],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg conversion failed: {result.stderr}")

        logger.info(
            "Sending to the estate whisper server at %s (timeout=%ds)",
            config.whisper_url, config.whisper_request_timeout,
        )
        with open(wav_path, "rb") as f:
            whisper_resp = _whisper_session.post(
                f"{config.whisper_url}/v1/audio/transcriptions",
                files={"file": ("audio.wav", f, "audio/wav")},
                data={
                    "model": config.whisper_model,
                    "vad_filter": "true",
                    "temperature": config.whisper_temperature,
                    "beam_size": str(config.whisper_beam_size),
                    "condition_on_previous_text": str(config.whisper_condition_on_previous_text).lower(),
                    "compression_ratio_threshold": str(config.whisper_compression_ratio_threshold),
                    "log_prob_threshold": str(config.whisper_log_prob_threshold),
                    "no_speech_threshold": str(config.whisper_no_speech_threshold),
                    "repetition_penalty": str(config.whisper_repetition_penalty),
                    "hallucination_silence_threshold": str(config.whisper_hallucination_silence_threshold),
                },
                timeout=config.whisper_request_timeout,
            )
        whisper_resp.raise_for_status()
        transcription = whisper_resp.json().get("text", "").strip()
        logger.info(
            "Raw transcription (%d chars): %s",
            len(transcription), transcription[:200],
        )

        if not transcription or _is_hallucination(transcription):
            logger.warning(
                "Transcription rejected (empty or hallucination): %r",
                transcription,
            )
            return None

        transcription = _collapse_all_repetitions(transcription)

        if not transcription or _is_hallucination(transcription):
            logger.warning(
                "Transcription rejected after collapse: %r", transcription,
            )
            return None

        return transcription


def handle_transcribe(
    job: dict,
    api_client: Bee1Client,
    config: Settings,
    profile: VaultProfile,
) -> dict:
    """Process a transcription job. Thin wrapper around transcribe_audio."""
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    audio_filename = payload["audio_filename"]

    transcription = transcribe_audio(audio_filename, config)
    if transcription is None:
        return {"transcription": "", "rejected": True}
    display = cleanup_for_display(transcription, config)
    return {"transcription": transcription, "display_transcription": display}


def cleanup_for_display(transcription: str, config: Settings) -> str:
    """Best-effort Haiku pass to clean up transcription for display.

    Returns cleaned text, or the original transcription on any failure.
    This is display-only — the raw transcription continues through the pipeline.
    """
    prompt = (
        "You are a transcription display formatter. Clean up this voice "
        "transcription for display to the speaker. Remove filler words "
        "(um, uh, ehm, ähm, like, you know, basically, essentially, "
        "so, right), fix punctuation and capitalization, and make it "
        "readable — but preserve ALL meaning, technical terms, and "
        "intent. Do NOT summarize, paraphrase, or add information. "
        "Output ONLY the cleaned text, nothing else.\n\n"
        f"Transcription:\n{transcription}"
    )
    try:
        result = subprocess.run(
            [
                config.claude_code_path, "-p", prompt,
                "--output-format", "json",
                "--model", "haiku",
                "--max-turns", "1",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            logger.warning(
                "Haiku cleanup failed (rc=%d): %s",
                result.returncode, result.stderr[:200],
            )
            return transcription

        output = json.loads(result.stdout)
        response_text = ""
        if isinstance(output, dict) and "result" in output:
            response_text = output["result"]
        elif isinstance(output, str):
            response_text = output

        cleaned = response_text.strip()
        if not cleaned:
            logger.warning("Haiku cleanup returned empty, using raw")
            return transcription

        logger.info(
            "Haiku cleanup: %d -> %d chars", len(transcription), len(cleaned),
        )
        return cleaned

    except Exception:
        logger.exception("Haiku cleanup failed, using raw transcription")
        return transcription


# Known Whisper hallucinations on silence/noise
_HALLUCINATION_PATTERNS = {
    "you", ".", "..", "...", "thank you", "thanks for watching",
    "thanks for listening", "bye", "goodbye", "the end",
    "subtitles by", "subscribe", "like and subscribe",
}


def _is_hallucination(text: str) -> bool:
    """Filter out common Whisper hallucinations on silence."""
    cleaned = text.lower().strip().rstrip(".")
    if cleaned in _HALLUCINATION_PATTERNS:
        return True
    # Too short to be meaningful speech
    if len(cleaned) < 3:
        return True
    return False


# ---------------------------------------------------------------------------
# Repetition collapsing — adapted from the dnd transcription pipeline.
# Whisper sometimes hallucinates by looping: repeating the same sentence,
# phrase, or word dozens of times. These three passes catch consecutive
# repeats at sentence, phrase, and word granularity and collapse them down
# to max_repeats (default 2) occurrences.
# ---------------------------------------------------------------------------

def _normalize_for_comparison(text: str) -> str:
    """Normalize text for comparison: lowercase, collapse whitespace, strip punctuation."""
    text = ' '.join(text.lower().split())
    return text.strip('.,!?;: ')


def _collapse_repeated_sentences(text: str, max_repeats: int = 2) -> str:
    """Collapse consecutive repeated sentences.

    "Sentence X. Sentence X. Sentence X." -> "Sentence X. Sentence X."
    """
    sentence_pattern = re.compile(r'([^.!?]*[.!?]+)')
    parts = sentence_pattern.findall(text)

    if not parts:
        return text

    remainder = sentence_pattern.sub('', text).strip()

    result = []
    prev_norm = None
    repeat_count = 0

    for sentence in parts:
        sentence = sentence.strip()
        if not sentence:
            continue

        norm = _normalize_for_comparison(sentence)

        if len(norm) < 3:
            result.append(sentence)
            prev_norm = None
            repeat_count = 0
            continue

        if norm == prev_norm:
            repeat_count += 1
            if repeat_count <= max_repeats:
                result.append(sentence)
        else:
            result.append(sentence)
            prev_norm = norm
            repeat_count = 1

    output = ' '.join(result)
    if remainder:
        output += ' ' + remainder

    return output.strip()


def _collapse_repeated_phrases(text: str, max_repeats: int = 2) -> str:
    """Collapse repeated phrases (3+ words) that appear consecutively.

    "and yeah essentially and yeah essentially and yeah essentially"
    -> "and yeah essentially and yeah essentially"
    """
    pattern = re.compile(
        r'((?:\S+\s+){3,20}?)(\1){' + str(max_repeats) + r',}',
        re.IGNORECASE,
    )

    def replace_with_max(match: re.Match) -> str:
        phrase = match.group(1)
        return phrase * max_repeats

    prev = None
    iterations = 0
    while prev != text and iterations < 10:
        prev = text
        text = pattern.sub(replace_with_max, text)
        iterations += 1

    return text.strip()


def _collapse_repeated_words(text: str, max_repeats: int = 2) -> str:
    """Collapse excessive consecutive repetitions of single words.

    "um, um, um, um, um" -> "um, um"
    """
    pattern = re.compile(
        r'\b(\w+)\b(?:\s*[.,!?]?\s*,?\s*\b\1\b){' + str(max_repeats) + r',}',
        re.IGNORECASE | re.UNICODE,
    )

    def replace_with_max(match: re.Match) -> str:
        word = match.group(1)
        full = match.group(0)
        after_first = full[len(word):]
        sep_match = re.match(r'(\s*[.,!?]?\s*,?\s*)', after_first)
        sep = sep_match.group(1) if sep_match else ' '
        return sep.join([word] * max_repeats)

    return pattern.sub(replace_with_max, text).strip()


def _collapse_all_repetitions(text: str, max_repeats: int = 2) -> str:
    """Apply all repetition collapsing passes.

    Main entry point for cleaning Whisper repetition hallucinations.
    Runs three passes: sentences, phrases, single words.
    """
    original_len = len(text)

    text = _collapse_repeated_sentences(text, max_repeats)
    text = _collapse_repeated_phrases(text, max_repeats)
    text = _collapse_repeated_words(text, max_repeats)
    text = re.sub(r'  +', ' ', text)

    new_len = len(text)
    if original_len > new_len:
        reduction = (1 - new_len / original_len) * 100
        logger.info(
            "Collapsed repetitions: %d -> %d chars (%.1f%% reduction)",
            original_len, new_len, reduction,
        )

    return text.strip()
