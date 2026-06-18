"""Shared resolution of the Claude Code subscription OAuth token.

Both the bot's ``!usage`` command (``bot/commands.py``) and the worker's
usage gate (``worker/usage_gate.py``) query the Anthropic OAuth usage
endpoint, and both need the same bearer token. On manamesh that token is
the long-lived ``claude setup-token``, delivered to the pod as the
``CLAUDE_CODE_OAUTH_TOKEN`` environment variable — **NOT** a credentials
file (see ``entrypoint.sh`` and ``worker/handlers/ask_claude.py``, which
notes the on-disk login is stale and 401s).

Earlier both call sites read only the interactive-login credentials file
(``~/.claude/.credentials.json``, key ``claudeAiOauth``), which does not
exist in the pod. So ``!usage`` always reported "credentials not found",
and the worker's usage gate's fetch always returned ``None`` and
fail-opened — the 95%/98% queueing gate never actually engaged. This
module is the single source of truth for that token so the two paths can
never disagree again.

Resolution order:
  1. ``CLAUDE_CODE_OAUTH_TOKEN`` env var (the estate's setup-token) — used
     as the bearer verbatim; it is long-lived and carries no expiry
     metadata, so there is nothing to check.
  2. ``~/.claude/.credentials.json`` ``claudeAiOauth.accessToken`` — the
     interactive ``claude login`` format, kept only as a dev/legacy
     fallback; skipped when ``expiresAt`` (epoch ms) is in the past so we
     never send a guaranteed-401 request.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

logger = logging.getLogger(__name__)

# The env var carrying the long-lived `claude setup-token` (sops → pod env).
ENV_TOKEN_VAR = "CLAUDE_CODE_OAUTH_TOKEN"

# Interactive `claude login` writes here; absent in the pod (dev fallback only).
CREDENTIALS_PATH = Path.home() / ".claude" / ".credentials.json"

USAGE_API_URL = "https://api.anthropic.com/api/oauth/usage"
OAUTH_BETA_HEADER = "oauth-2025-04-20"
# Mirror the Claude Code CLI's own request to the usage endpoint.
CLAUDE_CODE_USER_AGENT = "claude-code/2.1.91"


def resolve_oauth_token() -> str | None:
    """Return the Claude Code OAuth bearer token, or ``None`` if unavailable.

    Prefers the ``CLAUDE_CODE_OAUTH_TOKEN`` env var (the long-lived
    setup-token used estate-wide); falls back to a non-expired access
    token in the interactive-login credentials file. Read fresh on each
    call so a rotated token is picked up without a restart.
    """
    env_token = os.environ.get(ENV_TOKEN_VAR, "").strip()
    if env_token:
        return env_token

    try:
        creds = json.loads(CREDENTIALS_PATH.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None

    oauth = creds.get("claudeAiOauth", {})
    access_token = oauth.get("accessToken")
    if not access_token:
        return None

    # The login file carries an expiry (epoch ms); skip a stale token.
    expires_at = oauth.get("expiresAt", 0)
    if expires_at and expires_at < time.time() * 1000:
        logger.debug("On-disk OAuth token expired; ignoring")
        return None

    return access_token


def usage_request_headers(token: str) -> dict[str, str]:
    """Headers for a GET against the OAuth usage endpoint."""
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "anthropic-beta": OAUTH_BETA_HEADER,
        "User-Agent": CLAUDE_CODE_USER_AGENT,
    }
