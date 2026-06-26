"""Configuration for the D&D transcription worker and pipeline tool image
(env-driven; the watcher gets its env from compose, pipeline stages from
ci/recording-pipeline.yml)."""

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

# ---------------------------------------------------------------------------
# Pipeline stages (Phase 8 item 2, P3 — docs/plan-phase8-recording-pipeline.md)
# ---------------------------------------------------------------------------

# Campaign-repo layout (post-import migration): vault/ is the Quartz+Obsidian
# root; recordings/ + transcripts/ live OUTSIDE it. The agentic LLM stages live
# on the obsidianai portal now (ADR-0038), so the old CLAUDE_* pod config +
# entity-category / prompt-template machinery moved out with them.
VAULT_DIR = "vault"

# CAMPAIGN values whose sessions get a simple meeting summary instead of full
# session notes + entities (the per-repo stub CI sets CAMPAIGN). ADR-0038 Stage 3:
# the land+enqueue step routes these to the single-repo agentic `recording_meeting`
# path (content == recordings == campaigns/meeting-minutes); the portal's `meetings`
# profile runs the agent. No content/recordings split — meetings is Daniel-only.
SIMPLE_CAMPAIGNS = {"meetings"}

# DM/player analysis lands in the private vault repo via its own branch + MR
# (main is protected everywhere). Analysis dirs keep the PRE-pipeline campaign
# names so delta tracking reads the analyses already in the vault.
DM_VAULT_PROJECT = os.getenv("DM_VAULT_PROJECT", "campaigns/avernus-dm-vault")
ANALYSIS_DIRS = {
    "avernus": "descent-into-avernus",
    "pirates": "pirate-campaign",
}

# ADR-0038 Stage 2b: which campaigns get an agentic recording_analysis job, and
# in which mode. avernus -> dm (player1 is the DM); pirates -> player (player1
# plays Snap). A campaign absent here gets no analysis. The land+enqueue step
# drops recording-jobs/pending/<s>__analysis.json into DM_VAULT_PROJECT for these,
# and the obsidianai dm_analysis profile's scanner consumes them.
ANALYSIS_MODES = {
    "avernus": "dm",
    "pirates": "player",
}

# ADR-0038: each player campaign's CONTENT repo (campaigns/ group) — where the
# obsidianai git-as-queue scanner reads recording-jobs/pending/ and the agent
# writes the session notes. The `land+enqueue` stage (in the -recordings repo)
# drops a recording_notes job-file here. Keyed by CAMPAIGN; meetings is NOT here —
# it's the single-repo case (content == recordings == meeting-minutes, handled by
# the SIMPLE_CAMPAIGNS branch in cmd_land_enqueue, ADR-0038 Stage 3).
CONTENT_REPOS = {
    "avernus": "campaigns/descent-into-avernus",
    "pirates": "campaigns/pirate-campaign",
}

# Identity on pipeline commits (the ingest commits are "recording-ingest").
GIT_USER_NAME = "recording-pipeline"
GIT_USER_EMAIL = "pipeline@ci.manamesh.org"
