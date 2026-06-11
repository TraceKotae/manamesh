"""Generic client for the estate's Whisper server — deliberately free of any
D&D imports so the next consumer (obsidianai, meeting pipelines) can lift it
as-is.

No failover, no health-check picker: the server queues a busy request FIFO and
holds the POST open instead of declining (whisper Phase-7 semantics), so there
is nothing to route around. The only failure modes that matter client-side are
a dropped connection (a whisper deploy aborts in-flight jobs — retryable,
idempotently, by re-POSTing the file) and a 4xx rejection (permanent).
"""

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import requests

logger = logging.getLogger(__name__)


@dataclass
class Segment:
    """A transcription segment with timing info."""
    start: float
    end: float
    text: str
    speaker: str


@dataclass
class TranscriptionResult:
    """Result of transcribing a single audio file."""
    speaker: str
    text: str
    segments: list[Segment]
    language: str
    duration: float


class TranscriptionError(Exception):
    """Base: this track could not be transcribed."""


class PermanentTranscriptionError(TranscriptionError):
    """The server rejected the request (4xx) — retrying cannot help."""


class RetriesExhaustedError(TranscriptionError):
    """Transient failures (connection drop / 5xx) outlasted the retry budget."""


def transcribe_file(
    audio_path: Path,
    speaker: str,
    *,
    url: str,
    data: dict[str, str],
    timeout: int = 259200,
    retries: int = 5,
    backoff: int = 120,
) -> TranscriptionResult:
    """POST one audio file, parse the verbose_json reply, retry transient failures.

    `data` is sent verbatim as the multipart form fields — the caller owns the
    parameter contract (model, language, thresholds, ...).
    """
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with open(audio_path, "rb") as f:
                files = {"file": (audio_path.name, f)}
                response = requests.post(url, files=files, data=data, timeout=timeout)
        except requests.RequestException as e:
            last_error = e
            logger.warning(
                f"Attempt {attempt}/{retries} for {audio_path.name}: connection failed ({e})"
            )
        else:
            if response.status_code >= 500:
                last_error = RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
                logger.warning(
                    f"Attempt {attempt}/{retries} for {audio_path.name}: {last_error}"
                )
            elif response.status_code >= 400:
                raise PermanentTranscriptionError(
                    f"{audio_path.name}: HTTP {response.status_code}: {response.text[:200]}"
                )
            else:
                return parse_verbose_json(response.json(), speaker)
        if attempt < retries:
            time.sleep(backoff)
    raise RetriesExhaustedError(
        f"{audio_path.name}: gave up after {retries} attempts"
    ) from last_error


def parse_verbose_json(result: dict, speaker: str) -> TranscriptionResult:
    """Build a TranscriptionResult from a verbose_json response body."""
    segments = []
    for seg in result.get("segments", []):
        segments.append(Segment(
            start=seg["start"],
            end=seg["end"],
            text=seg["text"].strip(),
            speaker=speaker,
        ))

    return TranscriptionResult(
        speaker=speaker,
        text=result.get("text", "").strip(),
        segments=segments,
        language=result.get("language", "unknown"),
        duration=result.get("duration", 0),
    )


def result_to_dict(result: TranscriptionResult) -> dict:
    """JSON-serializable form — the per-track checkpoint artifact."""
    return {
        "speaker": result.speaker,
        "text": result.text,
        "language": result.language,
        "duration": result.duration,
        "segments": [
            {"start": s.start, "end": s.end, "text": s.text, "speaker": s.speaker}
            for s in result.segments
        ],
    }


def result_from_dict(data: dict) -> TranscriptionResult:
    """Rebuild a TranscriptionResult from its checkpoint dict."""
    return TranscriptionResult(
        speaker=data["speaker"],
        text=data.get("text", ""),
        segments=[
            Segment(
                start=s["start"], end=s["end"], text=s["text"],
                speaker=s.get("speaker", data["speaker"]),
            )
            for s in data.get("segments", [])
        ],
        language=data.get("language", "unknown"),
        duration=data.get("duration", 0),
    )
