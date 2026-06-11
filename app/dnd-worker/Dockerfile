# dnd-worker — drop-folder transcription worker (Phase 7). A pure mesh
# CLIENT: no listening port, no inbound policy; the sidecar exists only to
# give the pod a mesh identity to reach whisper from. Built rootless by the
# manamesh-ci runner per app/dnd-worker/.gitlab-ci.yml (ADR-0017).
#
# Same pinned base as app/whisper (base discipline + shared layer cache).
FROM python:3.11-slim@sha256:a3ab0b966bc4e91546a033e22093cb840908979487a9fc0e6e38295747e49ac0

WORKDIR /app

COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# Fixed uid 1000: the host data dir's tmpfiles rule matches it (hosts/msa2),
# and the Phase-8 NAS share must be writable without root (NFS root squash).
RUN useradd --uid 1000 --create-home worker
USER worker

# No HEALTHCHECK: nothing listens, and a 72h transcription POST legitimately
# blocks the loop. Process liveness (restart: unless-stopped) is the contract;
# real probing is Phase 9 (whisper's /health queue_depth is the signal source).
CMD ["python", "-m", "app.main"]
