"""Configuration for the D&D transcription worker (env-driven, set in compose)."""

import os
from pathlib import Path

# Whisper server — the scar_whisper sidecar's mesh IP, no DNS record by design
# (S2S class, docs/handover-phase7-dnd-worker.md). The localhost default only
# suits a manual dev run next to a local server.
WHISPER_URL = os.getenv("WHISPER_URL", "http://localhost:8000/v1/audio/transcriptions")
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "large-v3")

# 72h-class timeout: long-form CPU transcription holds ONE POST open for the
# whole job (the old worker's proven contract — never size this like a
# voice-note path).
WHISPER_TIMEOUT = int(os.getenv("WHISPER_TIMEOUT", "259200"))

# A whisper deploy aborts an in-flight job (compose down → SIGKILL after
# grace); a dropped connection is retryable, idempotently (re-POST the track).
# The backoff comfortably covers a warm server restart (~1 min model reload).
WHISPER_RETRIES = int(os.getenv("WHISPER_RETRIES", "5"))
WHISPER_RETRY_BACKOFF = int(os.getenv("WHISPER_RETRY_BACKOFF", "120"))  # seconds

# Opt-in quality levers — unsent when empty, i.e. parameter-faithful to the old
# worker (the server treats absent params as old behavior):
#   WHISPER_HOTWORDS        decoder-level vocabulary biasing. "auto" derives the
#                           list from corrections.json CANONICAL values (the
#                           spellings we want, not the misspellings); any other
#                           non-empty string passes through verbatim.
#   WHISPER_VAD_PARAMETERS  Silero VAD tuning as a JSON object string, e.g.
#                           '{"min_silence_duration_ms": 500}' — Craig
#                           per-speaker tracks are mostly silence.
WHISPER_HOTWORDS = os.getenv("WHISPER_HOTWORDS", "")
WHISPER_VAD_PARAMETERS = os.getenv("WHISPER_VAD_PARAMETERS", "")

# Drop-folder root: DATA_DIR/{Inbox,Processed,Failed} — the folder contract is
# the job interface (README). /data is the pod mount of /var/lib/dnd-worker.
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "30"))
