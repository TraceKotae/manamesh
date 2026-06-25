"""Usage-gated job processing.

Queries the estate ``claude-usage`` mesh service (GET ${CLAUDE_USAGE_URL}/usage)
for the account-wide 5h/7d Claude subscription utilization and pauses job
processing when thresholds are exceeded; checked once per pending job, cached
for 5 minutes. (claude-usage holds the user:profile OAuth login the estate
setup-token lacks; obsidianai just reads the number over the mesh.)

Fail-open: if claude-usage is unreachable or reports the credential unavailable
(ok:false), jobs run. An override file at /data/usage-unpause (written by the
!unpause bot command) bypasses gating for 6 hours.
"""

import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

UNPAUSE_FILE = Path("/data/usage-unpause")

# Thresholds (utilization percentage). Lowered for ADR-0038: agentic recording
# jobs share this serial FIFO + the account-wide subscription budget, so the
# portal yields the top headroom (5h: 80, 7d: 95) to leave room for interactive
# chat + the rest of the estate. `!unpause` (global, 6h) is the "process now"
# override for back-catalog runs.
THRESHOLD_5H = 80
THRESHOLD_7D = 95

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

    def __init__(self, client, claude_usage_url: str = ""):
        self._client = client
        self._claude_usage_url = claude_usage_url.rstrip("/")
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
        """Fetch usage from the claude-usage mesh service. Returns its body
        (five_hour/seven_day/...) on success, or None on any failure or when
        the credential is unavailable (ok:false) — the gate then fails open."""
        if not self._claude_usage_url:
            logger.warning("CLAUDE_USAGE_URL not set — usage gate fails open")
            return None
        try:
            resp = requests.get(f"{self._claude_usage_url}/usage", timeout=10)
            if resp.status_code != 200:
                logger.warning("claude-usage returned %d", resp.status_code)
                return None
            body = resp.json()
        except requests.RequestException:
            logger.warning("claude-usage request failed", exc_info=True)
            return None
        if not body.get("ok"):
            logger.warning("claude-usage usage unavailable: %s", body.get("error"))
            return None
        return body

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
