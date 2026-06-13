"""Usage-gated job processing.

Checks Claude Code subscription utilization via the Anthropic OAuth API
and pauses job processing when thresholds are exceeded. The gate is
checked once per pending job, with results cached for 5 minutes.

An override file at /data/usage-unpause (written by the !unpause bot
command) bypasses gating for 6 hours when the user explicitly wants to
consume extra credits.
"""

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

CREDENTIALS_PATH = Path.home() / ".claude" / ".credentials.json"
USAGE_API_URL = "https://api.anthropic.com/api/oauth/usage"
UNPAUSE_FILE = Path("/data/usage-unpause")

# Thresholds (utilization percentage)
THRESHOLD_5H = 95
THRESHOLD_7D = 98

# Cache duration in seconds
CACHE_TTL = 300  # 5 minutes


def _format_reset_delta(resets_at: str) -> str:
    """Convert an ISO reset timestamp to 'Xh Ym'."""
    try:
        reset_dt = datetime.fromisoformat(resets_at)
        delta = reset_dt - datetime.now(timezone.utc)
        total_seconds = max(0, int(delta.total_seconds()))
        hours, remainder = divmod(total_seconds, 3600)
        minutes = remainder // 60
        if hours > 0:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"
    except (ValueError, TypeError):
        return "unknown"


class UsageGate:
    """Checks Claude Code usage and gates job processing."""

    def __init__(self, client):
        self._client = client
        self._cached: dict | None = None
        self._cached_at: float = 0
        self._paused: bool = False

    def _is_override_active(self) -> bool:
        """Check if the !unpause override is currently active."""
        try:
            if not UNPAUSE_FILE.exists():
                return False
            expires_str = UNPAUSE_FILE.read_text().strip()
            expires = datetime.fromisoformat(expires_str)
            return datetime.now(timezone.utc) < expires
        except (ValueError, OSError):
            return False

    def _fetch_usage(self) -> dict | None:
        """Call the usage API. Returns the parsed response or None on failure."""
        try:
            raw = CREDENTIALS_PATH.read_text()
            creds = json.loads(raw)
            oauth = creds.get("claudeAiOauth", {})
        except (FileNotFoundError, json.JSONDecodeError):
            logger.warning("Cannot read OAuth credentials for usage check")
            return None

        access_token = oauth.get("accessToken")
        if not access_token:
            return None

        expires_at = oauth.get("expiresAt", 0)
        now_ms = time.time() * 1000
        if expires_at < now_ms:
            logger.debug("OAuth token expired, skipping usage check")
            return None

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-code/2.1.91",
        }
        try:
            resp = requests.get(USAGE_API_URL, headers=headers, timeout=10)
            if resp.status_code != 200:
                logger.warning("Usage API returned %d", resp.status_code)
                return None
            return resp.json()
        except requests.RequestException:
            logger.warning("Usage API call failed", exc_info=True)
            return None

    def _get_usage(self) -> dict | None:
        """Return cached usage data, refreshing if stale."""
        now = time.time()
        if self._cached is not None and (now - self._cached_at) < CACHE_TTL:
            return self._cached
        data = self._fetch_usage()
        if data is not None:
            self._cached = data
            self._cached_at = now
        return self._cached

    def allows_processing(self) -> bool:
        """Return True if the worker should claim and process jobs.

        Fail-open: returns True if usage data is unavailable.
        """
        if self._is_override_active():
            if self._paused:
                self._paused = False
                logger.info("Usage override active, resuming jobs")
                self._client.send_notification(
                    "Usage override active. Processing queued jobs."
                )
            return True

        data = self._get_usage()
        if data is None:
            # Fail open — can't check, let jobs through
            return True

        # Evaluate thresholds
        reasons = []
        five_hour = data.get("five_hour")
        if five_hour and (five_hour.get("utilization") or 0) >= THRESHOLD_5H:
            reset = _format_reset_delta(five_hour.get("resets_at", ""))
            reasons.append(
                f"5-hour at {five_hour['utilization']:.0f}% (resets in {reset})"
            )

        seven_day = data.get("seven_day")
        if seven_day and (seven_day.get("utilization") or 0) >= THRESHOLD_7D:
            reset = _format_reset_delta(seven_day.get("resets_at", ""))
            reasons.append(
                f"7-day at {seven_day['utilization']:.0f}% (resets in {reset})"
            )

        if reasons:
            if not self._paused:
                self._paused = True
                reason_str = "; ".join(reasons)
                logger.warning("Usage gate paused: %s", reason_str)
                self._client.send_notification(
                    f"Usage paused: {reason_str}. "
                    "Jobs are queued and will resume automatically. "
                    "Send `!unpause` to override for 6h."
                )
            return False

        # Below thresholds — resume if previously paused
        if self._paused:
            self._paused = False
            logger.info("Usage below thresholds, resuming jobs")
            self._client.send_notification(
                "Usage resumed. Processing queued jobs."
            )
        return True
