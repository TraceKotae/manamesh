from pydantic_settings import BaseSettings, SettingsConfigDict

from vault_profiles import VaultProfile, load_profiles


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Matrix
    matrix_homeserver: str
    matrix_user_id: str
    matrix_access_token: str
    # The human who co-owns the self-provisioned orchestrator rooms + Spaces.
    # On startup the bot creates each profile's room/Space whose alias does not
    # resolve and invites this mxid at power level 100, so there is zero manual
    # room creation. Read from env MATRIX_OWNER_ID, e.g.
    # "@daniel:matrix.manamesh.org".
    matrix_owner_id: str

    # Server — two sockets (main.bind_sockets): the backend's, every route, on loopback alone (a
    # host that is not a loopback address is refused at start), and the probe's, /api/health
    # alone, on the port the mesh policy opens (ADR-0030, amended 2026-10-25).
    api_host: str = "127.0.0.1"
    api_port: int = 8101
    probe_host: str = "0.0.0.0"
    probe_port: int = 8100

    # Database
    db_path: str = "/data/assistant.db"

    # Vault profiles — the single source of truth (mandatory on manamesh,
    # set via VAULT_PROFILES_PATH). Per-vault rooms, repos, paths, Spaces
    # and slugs all come from this YAML; there is no singleton fallback.
    vault_profiles_path: str | None = None

    # Reindex every profile's FTS5 index on startup.
    vault_reindex_on_startup: bool = True

    # Audio
    audio_path: str = "/data/audio"

    # Attachments (staging area for files downloaded from Matrix)
    attachments_path: str = "/data/attachments/incoming"

    # Quartz-rendered sites (multi-site: one subdirectory per vault slug)
    quartz_base_url: str = ""  # e.g. "https://vault.manamesh.org"
    # The SilverBullet spaces that show a vault's notes, by the vault repo's address:
    # {"https://gitlab…/campaigns/research-de.git": {"url": "https://sb-…", "subdir": "vault"}}
    # — JSON in SILVERBULLET_SPACES, rendered from the spaces' declaration (container.nix).
    silverbullet_spaces: dict[str, dict[str, str]] = {}
    # claude-usage meter mesh service (GET ${url}/usage), for the !usage command.
    claude_usage_url: str = ""
    gitlab_api_url: str = "https://gitlab.manamesh.org/api/v4"
    gitlab_project_id: str = ""  # Numeric project ID of obsidianbuddy
    gitlab_token: str = ""  # Token for GitLab API (read_api scope)

    # Worker
    worker_heartbeat_timeout: int = 60

    # Agentic recording jobs (ADR-0038). The backend's POST /jobs/recording
    # endpoint enqueues a job-file only if no active job exists for it and it
    # hasn't already failed this many times; past the cap it returns
    # "escalated" and the scanner moves the file to recording-jobs/failed/.
    # Keep in sync with the worker's recording_max_attempts.
    recording_max_attempts: int = 3

    # Ephemeral room cleanup
    room_stale_days: int = 30
    room_warn_days: int = 23

    # Stale-job recovery: max number of automatic retries for a job stuck
    # in 'processing' state at bee1 backend startup. Each restart bumps a
    # job's retry_count; once it hits this cap the job is marked failed
    # and the bot posts a "please resend" notification in the matching
    # vault's room. Default 2 — one is too parsimonious, more risks
    # poison-message loops on a genuinely broken payload.
    job_max_auto_retries: int = 2

    # Logging
    log_level: str = "INFO"

    def get_vault_profiles(self) -> list[VaultProfile]:
        """Load and return the list of configured vault profiles.

        Reads the YAML at `vault_profiles_path` (mandatory). Each call
        re-reads the file — main.py calls this once at startup and stores
        the result on app.state.
        """
        return load_profiles(self.vault_profiles_path)
