# Whisper API — CPU-only (the GPU/CUDA base-image conditional of the bee1 era
# is gone: msa2 is the only deploy target and quality-first means float32 on
# CPU, ADR-0025 / Phase 7). Built rootless by the manamesh-ci runner per
# app/whisper/.gitlab-ci.yml (ADR-0017).
FROM python:3.14-slim@sha256:63a4c7f612a00f92042cbdcc7cdc6a306f38485af0a200b9c89de7d9b1607d15

WORKDIR /app

# ffmpeg: faster-whisper uses it for audio decoding
# curl: healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg curl \
    && rm -rf /var/lib/apt/lists/*

COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

ENV WHISPER_MODEL=large-v3
ENV WHISPER_DEVICE=auto
ENV WHISPER_COMPUTE_TYPE=auto

EXPOSE 8000

# start-period covers a cold start with an EMPTY model cache (first-ever boot
# downloads ~3 GB); warm starts (NVMe-cached model) are ready in well under a
# minute. /health answers during transcription — the queue runs off-loop.
HEALTHCHECK --interval=30s --timeout=10s --start-period=300s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Single worker is LOAD-BEARING, not a tuning choice: the FIFO queue that
# serializes transcriptions (OOM protection) lives in-process. More workers
# would transcribe concurrently and defeat it.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

# ci: rebuild trigger 2026-06-26 (re-fire the base-bump build after gitaly housekeeping)
