# dnd-worker — the recording-pipeline TOOL IMAGE (Phase 8 item 2) and, until
# P3.4 retires it, still the Phase-7 drop-folder watcher pod. CI jobs run
# `python -m app.cli <stage>` inside campaign-repo checkouts; the watcher CMD
# stays the default. Built rootless by the manamesh-ci runner per
# app/dnd-worker/.gitlab-ci.yml (ADR-0017).
#
# Same pinned base as app/whisper (base discipline + shared layer cache).
FROM python:3.14-slim@sha256:63a4c7f612a00f92042cbdcc7cdc6a306f38485af0a200b9c89de7d9b1607d15

# Pipeline stages live in git: checkout fetches/commits/pushes (git), audio is
# LFS (git-lfs). The runner helper clones /builds as root while jobs run as
# uid-1000 worker — safe.directory at system level or every git call dies on
# the dubious-ownership check.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git git-lfs ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system safe.directory '*'

WORKDIR /app

COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# Pipeline jobs run `python -m app.cli` from the campaign-repo CHECKOUT
# (cwd = CI_PROJECT_DIR, not /app) — the module must resolve from anywhere.
ENV PYTHONPATH=/app

# Fixed uid 1000: the host data dir's tmpfiles rule matches it (hosts/msa2),
# and the Phase-8 NAS share must be writable without root (NFS root squash).
RUN useradd --uid 1000 --create-home worker
USER worker

# No HEALTHCHECK: nothing listens, and a 72h transcription POST legitimately
# blocks the loop. Process liveness (restart: unless-stopped) is the contract;
# real probing is Phase 9 (whisper's /health queue_depth is the signal source).
CMD ["python", "-m", "app.main"]

# ci: rebuild trigger 2026-06-26 (re-fire the base-bump build after gitaly housekeeping)
