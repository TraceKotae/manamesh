"""Portal configuration (pydantic-settings) — all knobs are TTS_*-prefixed env vars.

The portal core is engine-agnostic; only the engine registry (engines.py), the handler and
the target registry (targets.py) carry any TTS specificity."""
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

    # ── THE TWO ENGINES, on the pod's loopback (ADR-0085 §5). The job's `model` picks one;
    # engines.py turns these into the registry. Each has its OWN default voice, because the
    # two answer in different voices and neither knows the other's names: `boson_mabel` means
    # nothing to Kokoro and `af_heart` means nothing to Higgs.
    kokoro_url: str = "http://127.0.0.1:8880"
    kokoro_voice: str = "af_heart"        # the chosen Kokoro voice (ADR-0043)
    higgs_url: str = "http://127.0.0.1:8881"
    higgs_voice: str = "boson_mabel"      # every English text (ADR-0085 §2)
    default_model: str = "higgs"          # ADR-0085 §5; `kokoro` is the explicit manual lane

    # ── THE ENGINE CALL. `engine_read_timeout` is the one that matters and it is a CEILING on
    # (queue wait + model load + render), not on latency: the engine sends no bytes until the
    # render is done, and since [[gpu-job-queue]] a request can WAIT hours for the card by
    # decision. It was a flat 3600 s across all four httpx timeouts until 2026-09-12, which
    # FAILED any job whose wait plus render passed an hour (ADR-0085 §7). Daniel's call: six
    # hours, so a hung engine still fails loudly and a long audiobook does not.
    engine_read_timeout: float = 21600.0
    engine_connect_timeout: float = 10.0   # loopback: a slow connect is a dead engine
    engine_write_timeout: float = 60.0

    default_format: str = "wav"      # lossless + universal for batch listen-to audio; per-job overridable
    # The transcoder for a format the chosen engine does not emit itself (ADR-0085 §5): Higgs
    # answers WAV only, because its vendor image carries no ffmpeg and installing one would
    # cost the property that chose the image. nixpkgs' ffmpeg-headless ships in THIS image
    # (image.nix), where it autoupdates with the flake. A path here is also the test seam.
    ffmpeg_bin: str = "ffmpeg"

    # Worker — one serial lane; reap-on-startup requeues an interrupted job up to N times.
    poll_interval: float = 2.0
    job_max_auto_retries: int = 2
