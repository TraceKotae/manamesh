"""The usage gate — the old pipeline's usage_gate.py made server-side.

The subscription has a rolling 5h window; the undocumented oauth usage
endpoint reports its utilization. Phase 7's worker polled it CLIENT-side
before each LLM call; here the single FIFO queue head holds instead
(main.generate calls hold_until_clear() under the lock), so every consumer
gets the gate for free and none ever needs the token.

FAIL-OPEN by design: the endpoint is undocumented and may not accept the
long-lived setup-token (P0 open question). Any read failure logs once per
state change and lets work proceed — the CLI itself then fails fast on a
truly exhausted window, and main._run_claude forwards that error WITH the
reset time (the designed fallback). A broken probe must never wedge the
pipeline.
"""

import asyncio
import logging
import os
import time
from typing import Optional

import httpx

logger = logging.getLogger("claude-usage")

USAGE_URL = os.getenv("CLAUDE_USAGE_URL", "https://api.anthropic.com/api/oauth/usage")
# Hold new work while the window sits at/above this utilization (percent).
THRESHOLD = float(os.getenv("CLAUDE_USAGE_THRESHOLD", "80"))
# Background snapshot cadence (keeps /health's window field current).
POLL = float(os.getenv("CLAUDE_USAGE_POLL", "900"))
# Re-check cadence while the queue head is held on an exhausted window.
HOLD_POLL = float(os.getenv("CLAUDE_USAGE_HOLD_POLL", "300"))
# Safety valve: never hold longer than this (then proceed and let the CLI
# fail fast if the window is genuinely still shut). 18000s = one full window.
MAX_WAIT = float(os.getenv("CLAUDE_USAGE_MAX_WAIT", "18000"))

# Last known window state, surfaced in /health. gate is one of:
#   unknown   — never successfully read
#   ok        — utilization below threshold at last read
#   exhausted — at/above threshold; queue head holds
#   fail-open — endpoint unreadable (401/404/timeout/…); not gating
_state: dict = {"gate": "unknown"}
_last_log_gate: Optional[str] = None


def snapshot() -> dict:
    return dict(_state)


def _token() -> Optional[str]:
    return os.getenv("CLAUDE_CODE_OAUTH_TOKEN")


async def _fetch() -> Optional[dict]:
    """One read of the usage endpoint. Returns {"utilization": float,
    "resets_at": ...} or None on ANY failure (fail-open)."""
    token = _token()
    if not token:
        return None
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(
                USAGE_URL,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                    "anthropic-beta": "oauth-2025-04-20",
                    "User-Agent": "manamesh-claude-pod/1.0",
                },
            )
        if resp.status_code != 200:
            _log_gate_change("fail-open", f"usage endpoint HTTP {resp.status_code}")
            return None
        five_hour = (resp.json() or {}).get("five_hour") or {}
        utilization = five_hour.get("utilization")
        if utilization is None:
            _log_gate_change("fail-open", "usage response missing five_hour.utilization")
            return None
        return {"utilization": float(utilization), "resets_at": five_hour.get("resets_at")}
    except Exception as e:
        _log_gate_change("fail-open", f"usage endpoint unreadable: {e!r}")
        return None


def _log_gate_change(gate: str, detail: str = "") -> None:
    """Log only when the gate STATE changes — a dead endpoint polled every
    15 min must not turn the journal into noise."""
    global _last_log_gate
    if gate != _last_log_gate:
        logger.warning("usage gate -> %s %s", gate, f"({detail})" if detail else "")
        _last_log_gate = gate


def _update_state(data: Optional[dict]) -> None:
    if data is None:
        _state.update({"gate": "fail-open", "checked_at": time.time()})
        return
    gate = "exhausted" if data["utilization"] >= THRESHOLD else "ok"
    _state.update(
        {
            "gate": gate,
            "utilization": data["utilization"],
            "resets_at": data.get("resets_at"),
            "checked_at": time.time(),
        }
    )
    if gate == "ok":
        global _last_log_gate
        _last_log_gate = "ok"  # reset change-tracking quietly


async def hold_until_clear() -> None:
    """Block while the window is exhausted; the FIFO queue head calls this
    under the lock, so everything behind it waits in arrival order."""
    start = time.monotonic()
    while True:
        data = await _fetch()
        _update_state(data)
        if data is None:
            return  # fail-open: the CLI's own limit error is the backstop
        if data["utilization"] < THRESHOLD:
            return
        waited = time.monotonic() - start
        if waited > MAX_WAIT:
            logger.warning(
                "usage gate held %.0fs (> max %.0fs) — proceeding, the CLI "
                "will fail fast if the window is still shut", waited, MAX_WAIT,
            )
            return
        _log_gate_change(
            "exhausted",
            f"{data['utilization']:.0f}%% >= {THRESHOLD:.0f}%%, resets_at={data.get('resets_at')}",
        )
        await asyncio.sleep(HOLD_POLL)


def start_background_poll() -> None:
    """Keep /health's window field current even when the queue is idle."""

    async def _loop():
        while True:
            _update_state(await _fetch())
            await asyncio.sleep(POLL)

    asyncio.get_running_loop().create_task(_loop())
