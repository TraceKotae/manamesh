# tts-engine — the Chatterbox TTS server (devnen/Chatterbox-TTS-Server), built FIRST-PARTY.
#
# Upstream publishes NO official image (its CPU path ships only as a local Dockerfile.cpu), so —
# unlike the jellyfin/vaultwarden upstream-pin pattern — the estate builds it on the manamesh-ci
# runner and the pin-bot digest-pins the result, exactly like tts-app (ADR-0043 / ADR-0017/0025/
# 0031). This mirrors upstream's Dockerfile.cpu, pinned to a release ref; bump CHATTERBOX_REF (and
# re-sync the pip steps from upstream's Dockerfile.cpu if they change) to update the engine.
#
# Serves the OpenAI-compatible /v1/audio/speech on :8004 (pod loopback). CPU-only — msa2's iGPU is
# video-only (ADR-0039). Weights download once into HF_HOME -> the NVMe model-cache volume.
# Renovate's dockerfile manager pins the FROM digest (docker:pinDigests), the whisper precedent.
FROM python:3.10-slim@sha256:5f9928ea39771e8ddf4fb9a96ab24f65f087793635614405a1dc9384f040852e

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    HF_HOME=/app/hf_cache \
    HF_HUB_ENABLE_HF_TRANSFER=1 \
    # Match the pod cpuset (cores 8-15 = 8 threads) so torch doesn't size for all 32 (the whisper
    # WHISPER_CPU_THREADS precedent); override per deploy if the cpuset changes.
    OMP_NUM_THREADS=8

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libsndfile1 ffmpeg git curl \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Pin to an upstream release; bumping this is how we update the engine. Cloned with network on the
# CI runner (the whisper faster-whisper precedent — image inputs may reach the network at build).
ARG CHATTERBOX_REF=v2.0.0
RUN git clone --depth 1 --branch "${CHATTERBOX_REF}" \
    https://github.com/devnen/Chatterbox-TTS-Server.git .

# Upstream's Dockerfile.cpu recipe: CPU torch + server deps from requirements.txt, then chatterbox
# (--no-deps, to avoid pip pulling conflicting versions) + its companions. chatterbox-v2@master is
# upstream's own pin; reproducibility-at-deploy is the pin-bot-frozen IMAGE digest, not the build
# inputs (so a rebuild only happens when CHATTERBOX_REF or this Dockerfile changes).
RUN python3 -m pip install --no-cache-dir --upgrade pip && \
    python3 -m pip install --no-cache-dir -r requirements.txt && \
    python3 -m pip install --no-cache-dir --no-deps \
        git+https://github.com/devnen/chatterbox-v2.git@master s3tokenizer==0.3.0 onnx==1.16.0 && \
    python3 -m pip install --no-cache-dir "protobuf>=4.25.0"

RUN mkdir -p model_cache reference_audio outputs voices logs hf_cache

EXPOSE 8004

# server.py serves /v1/audio/speech; its port + voices come from the bundled config.yaml. Harden
# the bind to 127.0.0.1 and pick the default voice via a mounted config.yaml at deploy (README).
# Long start-period: a cold first boot downloads the model weights (~GBs) into the HF cache.
HEALTHCHECK --interval=30s --timeout=10s --start-period=600s --retries=3 \
    CMD curl -f http://localhost:8004/ || exit 1

CMD ["python3", "server.py"]
