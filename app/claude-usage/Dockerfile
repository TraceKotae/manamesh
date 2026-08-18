# claude-usage — the estate's Claude subscription-usage meter (S2S mesh service).
# Holds the user:profile OAuth login and serves the account-wide 5h/7d usage % over
# the mesh (GET /usage) + a credential-health probe (GET /healthz). Same base + pinned
# CLI as app/claude: the official CLI owns OAuth refresh/rotation (verified Phase 0), so
# the meter never hand-rolls the token endpoint. Built rootless by the manamesh-ci runner
# per app/claude-usage/.gitlab-ci.yml (ADR-0017).
FROM python:3.14-alpine@sha256:05b2b8b732ecd268fee8727a369f936f022d1321b59befd13c30ede22769dcdc

# nodejs+npm: the claude CLI runtime (used only for the OAuth token refresh); curl: healthcheck.
RUN apk add --no-cache nodejs npm curl

# The claude CLI, version-pinned — KEEP IN LOCKSTEP with app/claude + app/obsidianai (the
# OAuth refresh path rides on the CLI; bumped manually until the one-press update job
# lands — ADR-0073). The User-Agent in app/usage.py mirrors this version.
RUN npm install -g @anthropic-ai/claude-code@2.1.232

# Unprivileged runtime user — uid 1000 matches the /data bind-mount owner on msa2.
RUN adduser -D -u 1000 claude

WORKDIR /app
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/

USER claude
# Docker does not derive HOME from USER; the CLI needs it.
ENV HOME=/home/claude
# The user:profile OAuth login lives here (a host bind-mount, seeded once via
# `claude auth login`); the CLI reads/refreshes the credential under this dir and the
# meter reads the access token from it.
ENV CLAUDE_CONFIG_DIR=/data/usage-claude

EXPOSE 8080

# Liveness only (/livez is always 200 while the process is up) — a dead OAuth credential
# must NOT mark the container unhealthy; that is /healthz's job (the Gatus mesh probe).
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD curl -f http://localhost:8080/livez || exit 1

# Single worker is load-bearing: the in-process usage cache + refresh lock live here;
# more workers would duplicate the cache and race the CLI-owned token refresh.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
