"""Worker process configuration.

Reads the same .env file as the backend (the two processes share the
pod) and the same vault-profiles YAML. On manamesh the YAML is mandatory
(set via VAULT_PROFILES_PATH) — per-profile vault paths, repos, rooms and
Spaces all come from it; there are no legacy singleton fallbacks.

Nothing in the worker handlers reads a vault path off Settings directly —
the polling loop resolves a profile from each job's vault_id and passes
it to the handler.
"""
from __future__ import annotations

import sys
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Add the app root to sys.path so the worker can import vault_profiles,
# which is shared between the backend and the worker. The app root is one
# level up from the worker package directory in dev (src/worker -> src)
# and in production with the PYTHONPATH=/app/worker:/app layout
# (entrypoint.sh sets this).
_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from vault_profiles import VaultProfile, load_profiles  # noqa: E402


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", populate_by_name=True,
    )

    # Backend API (the in-pod FastAPI process; localhost).
    bee1_api_url: str

    # Vault profiles — the single source of truth (mandatory on manamesh).
    # Same YAML the backend reads, so the two processes always agree on the
    # profile set.
    vault_profiles_path: str | None = None

    # Claude Code
    claude_code_path: str = "claude"
    quartz_base_url: str = ""  # Public URL for Quartz sites, used in system prompt
    # The SilverBullet spaces that show a vault's notes, by the vault repo's address (JSON in
    # SILVERBULLET_SPACES; the backend's config.py says what it holds).
    silverbullet_spaces: dict[str, dict[str, str]] = {}
    # claude-usage — the estate usage-meter mesh service (GET ${url}/usage). Empty =>
    # the usage gate fails open. Set via compose to http://<claude-usage mesh-ip>:8080.
    claude_usage_url: str = ""

    # Whisper — the estate's single FIFO transcription server (ADR-0027).
    # Full base URL, e.g. http://<mesh-ip>:8000; the code appends
    # /v1/audio/transcriptions. The server never declines, so the bee1-era
    # dual-endpoint health-check failover is gone (ADR-0030).
    whisper_url: str = ""

    # tts — the estate TTS job portal (ADR-0043), whisper's mirror. Full base
    # URL (http://<scar_tts mesh-ip>:8000, set via compose); empty => the
    # spoken briefing is skipped (best-effort by contract, ADR-0046).
    tts_url: str = ""
    whisper_model: str = "Systran/faster-whisper-large-v3"
    # Read-timeout (seconds) for the actual transcription POST. CPU-only
    # Whisper realistically takes 5-60 minutes for an ~8-minute voice
    # prompt (variance driven by how many segments VAD produces). Default
    # 1h is borderline for long prompts; production sets this to 86400
    # (24h) in .env to never time out.
    whisper_request_timeout: int = 3600

    # Anti-hallucination tuning — passed to the Whisper API as form data.
    # Temperature fallback: comma-separated list. Whisper retries at higher
    # temps when a segment has high compression ratio or low log probability.
    whisper_temperature: str = "0.0,0.2,0.4,0.6,0.8,1.0"
    whisper_beam_size: int = 5
    whisper_condition_on_previous_text: bool = False
    whisper_no_speech_threshold: float = 0.6
    whisper_compression_ratio_threshold: float = 2.4
    whisper_log_prob_threshold: float = -1.0
    whisper_repetition_penalty: float = 1.0
    whisper_hallucination_silence_threshold: float = 2.0

    # Worker
    poll_interval: int = 2
    heartbeat_interval: int = 30

    # Agentic recording jobs (ADR-0038). The notes job reads a whole transcript
    # and merge-updates many entity files over many turns, so it needs a far
    # larger subprocess timeout than interactive chat.
    recording_job_timeout: int = 14400      # 4h per agent run
    # The git-as-queue scanner polls each scan-enabled content repo's
    # recording-jobs/pending/ queue this often (seconds).
    recording_scan_interval: int = 3600     # hourly
    # After this many failed SQLite jobs for the same job-file, the scanner
    # stops re-enqueuing, moves the file pending->failed/, and notifies Daniel.
    recording_max_attempts: int = 3
    # Where the scanner keeps its dedicated lightweight scan clones (one per
    # scan-enabled repo) — separate from the worker's read-write vault clones so
    # the scanner thread and the job thread never race on the same .git.
    recording_scan_root: str = "/data/recording-scan"
    # The enqueue POKE ([[recording-pipeline-pokes]], ADR-0038 amendment 2026-08-27):
    # a push to a content repo's main publishes to this mesh-only ntfy topic and the
    # scanner wakes at once instead of sleeping to the next grid tick. Empty = no
    # subscription, grid only. The message is never read (zero-capability poke).
    recording_scan_poke_url: str = "https://ntfy.manamesh.org/obsidianai-scan"
    # Where the subscription publishes its own state (connected? last poke?) for
    # msa2's recording-stats to read host-side — the whisper job-file mold: the
    # hourly fallback hides a dead poke path, so the path must say how it is.
    recording_scan_poke_state: str = "/data/recording-scan/poke.json"

    def get_vault_profiles(self) -> list[VaultProfile]:
        """Load and return the list of configured vault profiles.

        Same source of truth as the backend's settings — both processes
        read the same YAML file so they always agree on the profile set.
        """
        return load_profiles(self.vault_profiles_path)
