# obsidianai — the agentic Matrix→Claude-Code vault assistant image (ADR-0030).
#
# Mirrors the bee1-era original's already-thin image AND app/claude: stock
# python:3.12-alpine (same digest as app/claude) + the claude CLI from npm,
# version-pinned (the CLI's print-mode flags ARE the contract). The pod runs
# under the manamesh service-pod module (hosts/msa2) as uid 1000 (`claude`)
# sharing its sidecar's netns; /data is a host bind mount and the Claude OAuth
# credential arrives via the pod environment — NOT baked here, NOT an
# initContainer. Built rootless by the manamesh-ci runner (ADR-0017), digest
# pinned in compose.yaml (two-PR cadence, ADR-0025).
FROM python:3.14-alpine@sha256:05b2b8b732ecd268fee8727a369f936f022d1321b59befd13c30ede22769dcdc

# Runtime system deps:
#   git/git-lfs              — continuous vault clone/pull/push (campaign repos)
#   ffmpeg                   — voice-message audio handling (ogg → wav)
#   curl                     — entrypoint healthcheck + the safe-curl wrapper
#   nodejs/npm               — the Claude Code CLI (global npm package)
#   bash                     — entrypoint (`wait -n`) + the claude shell
#   ca-certificates, locales — TLS to matrix/whisper/gitlab/anthropic; UTF-8
RUN apk add --no-cache \
    git git-lfs ffmpeg curl nodejs npm bash \
    ca-certificates musl-locales musl-locales-lang

# The claude CLI, version-pinned (matches app/claude; bumped manually until the
# one-press update job lands — ADR-0073). The print-mode flags are the API
# contract — bump deliberately.
RUN npm install -g @anthropic-ai/claude-code@2.1.232

# Unprivileged runtime user. ~/.claude is pre-created WITH ownership so the
# `claude-state` named volume that mounts there (compose.yaml) inherits uid
# 1000 on first use — a volume materialized onto a missing path would be
# root-owned and the CLI couldn't write its --resume session state.
RUN adduser -D -s /bin/bash -u 1000 claude && \
    mkdir -p /home/claude/.claude && chown -R claude:claude /home/claude/.claude
ENV LANG=C.UTF-8 LC_ALL=C.UTF-8 HOME=/home/claude

WORKDIR /app

# Python deps (backend + worker, one requirements.txt). Build context is
# app/obsidianai/, so source lives under src/.
COPY src/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code (backend at /app, worker at /app/worker).
COPY src/ /app

# safe-curl / todoist: root-owned, world-executable. The unprivileged
# `claude` user runs them but cannot modify them (privilege boundary —
# safe-curl is the SSRF guard for the agent's web research).
COPY src/safe_curl.py /usr/local/bin/safe-curl
COPY src/todoist_cli.py /usr/local/bin/todoist
RUN chmod 755 /usr/local/bin/safe-curl /usr/local/bin/todoist

COPY src/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8100

# Backend health endpoint; a generous start_period covers slow first-boot
# npm/python imports and the initial vault clones.
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8100/api/health || exit 1

USER claude
ENTRYPOINT ["/entrypoint.sh"]
