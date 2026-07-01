"""Portal configuration (pydantic-settings) — all knobs are TTS_*-prefixed env vars.

The portal core is engine-agnostic; only `engine_url`, the voice/model defaults, and the
target registry (targets.py) carry any TTS specificity."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TTS_", extra="ignore")

    # HTTP — the mesh port (srv_acc_tts -> scar_tts:8000, the whisper precedent).
    port: int = 8000

    # Storage. NVMe hot tier on msa2 (ADR-0014); audiobooks_dir is the NAS bind
    # (/tank/media/audiobooks) the `audiobook` target writes to.
    db_path: str = "/data/db/tts.db"
    audio_dir: str = "/data/audio"
    audiobooks_dir: str = "/audiobooks"

    # Engine — OpenAI /v1/audio/speech over the pod loopback (Chatterbox by default,
    # Kokoro the drop-in swap). The portal is just an HTTP client to this.
    engine_url: str = "http://127.0.0.1:8004"
    engine_timeout: float = 3600.0  # synthesis is slow on CPU — quality over latency (ADR-0043)
    default_model: str = "chatterbox"
    default_voice: str = "default"  # an engine-config voice id; set TTS_DEFAULT_VOICE per deploy

    # Worker — one serial lane; reap-on-startup requeues an interrupted job up to N times.
    poll_interval: float = 2.0
    job_max_auto_retries: int = 2
