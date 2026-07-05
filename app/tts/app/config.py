"""Portal configuration (pydantic-settings) — all knobs are TTS_*-prefixed env vars.

The portal core is engine-agnostic; only `engine_url`, the voice/model defaults, and the
target registry (targets.py) carry any TTS specificity."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TTS_", extra="ignore")

    # HTTP — the mesh port (srv_acc_tts -> scar_tts:8000, the whisper precedent).
    port: int = 8000

    # Storage. NVMe hot tier on msa2 (ADR-0014); audiobooks_dir/briefings_dir are the NAS binds
    # (/tank/media/{audiobooks,briefings}) the `audiobook`/`briefing` targets write to.
    db_path: str = "/data/db/tts.db"
    audio_dir: str = "/data/audio"
    audiobooks_dir: str = "/audiobooks"
    briefings_dir: str = "/briefings"

    # Engine — OpenAI /v1/audio/speech over the pod loopback. Kokoro (ghcr.io kokoro-fastapi-cpu)
    # is the engine (ADR-0043 amendment: chosen for the cleanest CPU voice on batch listen-to audio);
    # any OpenAI-compatible engine is a drop-in swap. The portal is just an HTTP client to this.
    engine_url: str = "http://127.0.0.1:8880"
    engine_timeout: float = 3600.0  # synthesis is slow on CPU — quality over latency (ADR-0043)
    default_model: str = "kokoro"
    default_voice: str = "af_heart"  # a Kokoro voice id; override per deploy via TTS_DEFAULT_VOICE
    default_format: str = "wav"      # lossless + universal for batch listen-to audio; per-job overridable

    # Worker — one serial lane; reap-on-startup requeues an interrupted job up to N times.
    poll_interval: float = 2.0
    job_max_auto_retries: int = 2
