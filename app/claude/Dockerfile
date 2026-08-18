# claude-api — the Claude-as-a-service pod image (Phase 8 item 2 / P0).
# Recipe proven by the bee1-era obsidianai stack: python-alpine + the claude
# CLI from npm, pinned exactly (the CLI's print-mode flags ARE the API contract
# — --effort/--model/--output-format verified against this version). Built
# rootless by the manamesh-ci runner per app/claude/.gitlab-ci.yml (ADR-0017).
FROM python:3.14-alpine@sha256:05b2b8b732ecd268fee8727a369f936f022d1321b59befd13c30ede22769dcdc

# nodejs+npm: the claude CLI runtime; curl: healthcheck.
RUN apk add --no-cache nodejs npm curl

# The claude CLI, version-pinned (ADR-0010; bumped manually until the one-press update
# job lands — ADR-0073).
RUN npm install -g @anthropic-ai/claude-code@2.1.232

# Unprivileged runtime user. ~/.claude is pre-created WITH ownership so the
# named volume that mounts there (compose.yaml) inherits uid 1000 on first
# use — a volume materialized onto a missing path would be root-owned and
# the CLI couldn't write its state.
RUN adduser -D -u 1000 claude && \
    mkdir -p /home/claude/.claude && chown -R claude:claude /home/claude/.claude

WORKDIR /app
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/

USER claude
# Docker does not derive HOME from USER; the CLI needs it for ~/.claude.
ENV HOME=/home/claude

EXPOSE 8200

# /health answers during a running generation (the queue runs off-loop) and
# the startup selftest never blocks binding — a generous start_period only
# covers slow first-boot npm/python imports.
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8200/health || exit 1

# Single worker is LOAD-BEARING, not a tuning choice: the FIFO queue that
# serializes generations (the usage gate rides on it) lives in-process.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8200", "--workers", "1"]
