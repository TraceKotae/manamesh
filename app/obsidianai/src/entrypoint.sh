#!/bin/bash
set -e
#
# obsidianai — pod entrypoint (manamesh service-pod, ADR-0030).
#
# The pod runs under the service-pod module (hosts/msa2) sharing its
# sidecar's netns; it runs as uid 1000 (`claude`) from the image, so
# there is NO in-container privilege drop. /data is a HOST bind mount
# (/var/lib/obsidianai on msa2 NVMe, uid 1000 via tmpfiles) and is
# writable directly — no chown. The Claude OAuth credential arrives via
# the pod environment (CLAUDE_CODE_OAUTH_TOKEN, the shared sops secret) —
# NOT a credentials file, NOT an initContainer. Nothing depends on
# Tailscale; mesh reachability is the sidecar's job. We keep ONLY the
# app+worker startup, the health-gate ordering, and SIGTERM-clean
# supervision (exit if either dies so the pod restarts).

# Data dirs/files the code does not self-create (it makedirs audio_path
# only). Created as the claude user on the writable bind mount — no chown.
for d in /data/audio /data/vault-index /data/worker-vault \
         /data/attachments/incoming /data/web-fetches; do
    mkdir -p "$d"
done
touch /data/web-allowlist.txt /data/web-fetches.log

echo "Starting ObsidianAI backend..."
( cd /app && python main.py ) &
APP_PID=$!

echo "Waiting for backend health (/api/health on :8100)..."
for i in $(seq 1 30); do
    if curl -fsS -o /dev/null "http://localhost:8100/api/health" 2>/dev/null; then
        echo "Backend ready"
        break
    fi
    sleep 1
done

echo "Starting worker..."
# PYTHONPATH: /app/worker first (its own config/vault/claude modules win),
# then /app so both processes share the top-level vault_profiles.py.
( cd /app/worker && PYTHONPATH=/app/worker:/app python main.py ) &
WORKER_PID=$!
echo "Worker started (PID $WORKER_PID)"

# Forward SIGTERM/SIGINT for graceful shutdown (the pod stop sends SIGTERM).
trap 'echo "Received shutdown signal"; kill $APP_PID $WORKER_PID 2>/dev/null; wait $APP_PID $WORKER_PID 2>/dev/null; exit 0' SIGTERM SIGINT

# Supervise: if either process dies, exit so the pod is restarted.
wait -n $APP_PID $WORKER_PID
EXITED_RC=$?
echo "One of the supervised processes exited (rc=$EXITED_RC), stopping"
kill $APP_PID $WORKER_PID 2>/dev/null || true
exit $EXITED_RC
