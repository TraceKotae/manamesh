"""Usage-gated job processing.

Queries the estate ``claude-usage`` mesh service (GET ${CLAUDE_USAGE_URL}/usage)
for the account-wide 5h/7d Claude subscription utilization and pauses job
processing when thresholds are exceeded; checked once per pending job, cached
for 5 minutes. (claude-usage holds the user:profile OAuth login the estate
setup-token lacks; obsidianai just reads the number over the mesh.)

Fail-open: if claude-usage is unreachable or reports the credential unavailable
(ok:false), or the gate itself goes wrong, jobs run. An override file at
/data/usage-unpause (written by the !unpause bot command) bypasses gating for 6 hours.
"""

import functools
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

UNPAUSE_FILE = Path("/data/usage-unpause")

# The gate's last VERDICT, written for the wall ([[obsidianai-wall-card]]): /data is
# host-visible (/var/lib/obsidianai), so msa2's hoststats reads this the same way it
# reads the queue db — no new grant, no API change, and no re-derived thresholds
# host-side (the verdict is authored by the code that enforces it, override and
# fail-open included). Written only from allows_processing(), i.e. only while
# claude-lane work is pending — the one time the verdict means anything — so the
# reader treats a stale checked_at as "no verdict", never as "not gated".
VERDICT_FILE = Path("/data/usage-gate.json")

# Thresholds (utilization percentage). Lowered for ADR-0038: agentic recording
# jobs share the serial claude-lane FIFO + the account-wide subscription
# budget, so the portal yields the top headroom (5h: 80, 7d: 95) to leave room
# for interactive chat + the rest of the estate. `!unpause` (global, 6h) is
# the "process now" override for back-catalog runs. The gate pauses the claude
# lane only — the transcription lane runs ungated (ADR-0055).
#
# A threshold binds only a window the meter reports, and a plan without the limit reports none:
# Daniel's "ultra" plan has no five-hour limit, his "pro" plan has one, and he moves between them
# (2026-11-01), so `five_hour: null` is a normal state of the reply and comes and goes.
THRESHOLD_5H = 80
THRESHOLD_7D = 95

# Fable-first model policy (ADR-0050, thresholds + room commands ADR-0051):
# fable-flagged work (rooms on Fable, or floating defaults) runs Fable while
# its SCOPED weekly window has headroom, and is FORCE-switched to opus above
# the threshold — a model switch, not a pause; the account gates above still
# apply on top. Strictly > (Daniel). 95: the room commands make Fable use
# deliberate, so the auto-fallback is only the last-5% guard for Daniel's own
# interactive headroom, not a budget planner.
FABLE_MODEL = "claude-fable-5"
FALLBACK_MODEL = "opus"
FABLE_7D_THRESHOLD = 95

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


def _window(data: dict | None, key: str) -> dict:
    """One window of the meter's body, {} when it reports none (THRESHOLD_5H's note)."""
    window = (data or {}).get(key)
    return window if isinstance(window, dict) else {}


def _locked(method):
    """The gate's state — its cache, its pause and Fable flags, its verdict file — changed by one
    caller at a time: the claude lane's loops share one gate (ADR-0095 §7), and a crossing is said
    once."""
    @functools.wraps(method)
    def held(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return held


class UsageGate:
    """Checks Claude Code usage and gates job processing."""

    def __init__(self, client, claude_usage_url: str = ""):
        self._lock = threading.RLock()
        self._client = client
        self._claude_usage_url = claude_usage_url.rstrip("/")
        self._cached: dict | None = None
        self._cached_at: float = 0
        self._paused: bool = False
        self._fable_exhausted: bool = False
        self._last_verdict: dict | None = None
        self._verdict_written_at: float = 0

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

    def _write_verdict(self, gated: bool, *, tripped: list[str] | None = None,
                       override: bool = False, fail_open: bool = False,
                       data: dict | None = None) -> None:
        """Persist the decision just made, atomically, for the wall's reader.

        `resets_at` is the BINDING window's reset (soonest tripped one) as an
        epoch — the reader formats "resets in Xm" itself, so nothing here goes
        stale the way a pre-formatted string would. Re-written only when the
        verdict changes or a minute has passed (allows_processing runs per
        pending job); write failures are swallowed — the gate must never fail
        because its telemetry did.
        """
        def _ep(window):
            try:
                return int(datetime.fromisoformat(
                    _window(data, window).get("resets_at", "")).timestamp())
            except (ValueError, TypeError):
                return None

        try:
            resets = [e for w in (tripped or []) if (e := _ep(w)) is not None]
            verdict = {
                "gated": gated,
                "tripped": tripped or [],
                "resets_at": min(resets) if resets else None,
                "u5h": _window(data, "five_hour").get("utilization"),
                "u7d": _window(data, "seven_day").get("utilization"),
                "override": override,
                "fail_open": fail_open,
            }
            now = time.time()
            if verdict == self._last_verdict and now - self._verdict_written_at < 60:
                return
            tmp = f"{VERDICT_FILE}.tmp"
            with open(tmp, "w") as fh:
                json.dump({**verdict, "checked_at": int(now)}, fh)
            os.replace(tmp, VERDICT_FILE)
            self._last_verdict = verdict
            self._verdict_written_at = now
        except OSError:
            pass
        except Exception:
            logger.exception("The usage verdict could not be written; the gate's decision stands")

    @_locked
    def allows_processing(self) -> bool:
        """Return True if the worker should claim and process jobs.

        Fail-open: returns True if usage data is unavailable, and if the decision itself goes
        wrong. A gate that raises holds every job, which is the one thing it must never do: on
        2026-11-01 it held them for ten hours ([[obsidianai-usage-empty-window]]).
        """
        try:
            return self._decide()
        except Exception:
            logger.exception("The usage gate went wrong; failing open, jobs run")
            self._write_verdict(False, fail_open=True)
            return True

    def _decide(self) -> bool:
        if self._is_override_active():
            if self._paused:
                self._paused = False
                logger.info("Usage override active, resuming jobs")
                self._client.send_notification(
                    "Usage override active. Processing queued jobs."
                )
            self._write_verdict(False, override=True, data=self._cached)
            return True

        data = self._get_usage()
        if data is None:
            # Fail open — can't check, let jobs through
            self._write_verdict(False, fail_open=True)
            return True

        # Evaluate thresholds
        reasons = []
        tripped = []
        five_hour = _window(data, "five_hour")
        if (five_hour.get("utilization") or 0) >= THRESHOLD_5H:
            reset = _format_reset_delta(five_hour.get("resets_at", ""))
            reasons.append(
                f"5-hour at {five_hour['utilization']:.0f}% (resets in {reset})"
            )
            tripped.append("five_hour")

        seven_day = _window(data, "seven_day")
        if (seven_day.get("utilization") or 0) >= THRESHOLD_7D:
            reset = _format_reset_delta(seven_day.get("resets_at", ""))
            reasons.append(
                f"7-day at {seven_day['utilization']:.0f}% (resets in {reset})"
            )
            tripped.append("seven_day")

        self._write_verdict(bool(reasons), tripped=tripped, data=data)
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

    @_locked
    def fable_utilization(self) -> float | None:
        """Current scoped Fable-week utilization (%) from the cached meter
        body, or None when unknown — the number the room footer shows and
        pick_model gates on (ADR-0051)."""
        data = self._get_usage()
        fable = data.get("seven_day_fable") if data else None
        return fable.get("utilization") if fable else None

    @_locked
    def pick_model(self) -> str:
        """Model for fable-flagged work — a room on Fable, or a floating
        default (ADR-0050/0051): Fable while the scoped Fable week is at
        ≤{threshold}%, opus above (forced — user room choice does not bypass
        it). Shares the gate's cached meter body (one fetch serves both).

        Notified both ways (the pause/resume pattern): one Matrix message when
        crossing above the threshold, one when the window resets back under it.
        Blind (no meter body at all, or a meter without seven_day_fable) picks
        opus with only a log line — the safety valve can't run blind, jobs keep
        running regardless, and Gatus already owns the meter-down alert.
        """
        data = self._get_usage()
        fable = data.get("seven_day_fable") if data else None
        util = fable.get("utilization") if fable else None
        if util is None:
            logger.warning(
                "Fable usage unknown — fable-flagged jobs run %s", FALLBACK_MODEL
            )
            return FALLBACK_MODEL

        if util > FABLE_7D_THRESHOLD:
            if not self._fable_exhausted:
                self._fable_exhausted = True
                reset = _format_reset_delta(fable.get("resets_at", ""))
                logger.warning(
                    "Fable week at %.0f%% — fable-flagged jobs forced to %s",
                    util, FALLBACK_MODEL,
                )
                self._client.send_notification(
                    f"Fable week at {util:.0f}% (>{FABLE_7D_THRESHOLD}%). "
                    f"Fable rooms and floating jobs are forced to "
                    f"{FALLBACK_MODEL} until the window resets (in {reset}). "
                    f"The usual pause gates still apply."
                )
            return FALLBACK_MODEL

        if self._fable_exhausted:
            self._fable_exhausted = False
            logger.info(
                "Fable week at %.0f%% — fable-flagged jobs back on %s",
                util, FABLE_MODEL,
            )
            self._client.send_notification(
                f"Fable week back at {util:.0f}% "
                f"(≤{FABLE_7D_THRESHOLD}%). Fable rooms resume on Fable."
            )
        return FABLE_MODEL
