# tts portal app — the job queue + source-agnostic API (ADR-0043). Engine-agnostic: it just
# POSTs to the co-located engine's OpenAI /v1/audio/speech. Built rootless by the manamesh-ci
# runner per app/tts/.gitlab-ci.yml (ADR-0017); the pin-bot bumps the compose digest (ADR-0031).
# Same pinned base as whisper (no model, no ffmpeg — opus is the engine's native output).
# 2026-08-05: touched to trigger the make-up rebuild owed by #869/#876 — both base bumps
# merged but their pipelines died at creation (needs/rules mismatch, fixed alongside in
# .gitlab-ci.yml), leaving the running image two base digests behind this file.
FROM python:3.14-slim@sha256:e11c17f46f87983eb946b121694dedba6290ee2b0dd5294d137d82943502d179

WORKDIR /app

# curl: healthcheck only.
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

EXPOSE 8000

# The portal has no model to load — it is ready in seconds.
HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Single worker is LOAD-BEARING: the serial queue worker runs in-process (one lane). More
# uvicorn workers would each spawn their own worker loop and break the single-lane guarantee.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
