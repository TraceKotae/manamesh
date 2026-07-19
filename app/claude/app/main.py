"""Claude-as-a-service — a thin FastAPI queue around the claude CLI.

Phase 8 item 2 (docs/plan-phase8-recording-pipeline.md, P0): every pipeline
stage that needs an LLM consumes THIS pod instead of holding credentials. The
1-year CLAUDE_CODE_OAUTH_TOKEN lives here (sops -> container env) and NOWHERE
else — never a GitLab CI variable.

Concurrency model is app/whisper's, verbatim: exactly ONE generation runs at a
time; further requests QUEUE in arrival order (asyncio.Lock is FIFO-fair); the
blocking subprocess call runs on a dedicated single-thread executor so the
event loop — and /health — stays responsive for the whole job. The FIFO queue
IS the usage gate: when the subscription's 5h window is exhausted, the queue
head HOLDS before dispatch (app/usage.py) and everything behind it waits, the
exact semantics of whisper's busy queue. Requires --workers 1 (Dockerfile CMD):
the queue lives in-process.

Model policy (Daniel, ratified): the floor is claude-sonnet-4-6 at effort
"high". Enforced HERE, server-side — claude-opus-4-8 at any effort, sonnet only
at high/max, anything else is a 400. The model is pinned per-call via the
CLI --model flag (env-based pinning proved unreliable historically) and the
response carries the model id the CLI actually used (modelUsage metadata);
a startup selftest asserts a real opus-4-8 round-trip and /health reports it.
"""

import asyncio
import json
import logging
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import usage

logger = logging.getLogger("claude-api")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

# ---------------------------------------------------------------------------
# Configuration from environment
# ---------------------------------------------------------------------------
CLAUDE_CLI = os.getenv("CLAUDE_CLI", "claude")
# Defaults match the heaviest consumer (session notes): quality ceiling.
CLAUDE_MODEL_DEFAULT = os.getenv("CLAUDE_MODEL_DEFAULT", "claude-opus-4-8")
CLAUDE_EFFORT_DEFAULT = os.getenv("CLAUDE_EFFORT_DEFAULT", "max")
# Per-request wall clock for one CLI run; requests may lower it, or raise it
# up to the hard cap (a generation is minutes, never hours — the cap exists so
# a wedged CLI can't hold the queue forever).
CLAUDE_TIMEOUT = int(os.getenv("CLAUDE_TIMEOUT", "3600"))
CLAUDE_TIMEOUT_MAX = int(os.getenv("CLAUDE_TIMEOUT_MAX", "7200"))
SELFTEST_ENABLED = os.getenv("CLAUDE_SELFTEST", "true").lower() in ("true", "1", "yes")
SELFTEST_TIMEOUT = int(os.getenv("CLAUDE_SELFTEST_TIMEOUT", "300"))
# Re-prove the credential on a slow cadence. Startup-only was a FALSE GREEN:
# /health.selftest kept reporting the verdict from the last pod start, so a token
# that died mid-life (exactly how the claude-usage login failed on 2026-07-18)
# would never surface — the pod can run for weeks. 24h (Daniel) = one tiny
# generation a day, which is noise against the subscription.
SELFTEST_INTERVAL = int(os.getenv("CLAUDE_SELFTEST_INTERVAL", "86400"))

# The policy table: model id -> efforts allowed by the floor (Daniel: "never
# below Sonnet at default (high) effort"). Aliases keep call sites readable.
MODEL_ALIASES = {
    "opus": "claude-opus-4-8",
    "sonnet": "claude-sonnet-4-6",
}
ALLOWED_MODELS = {
    "claude-opus-4-8": {"low", "medium", "high", "max"},
    "claude-sonnet-4-6": {"high", "max"},
}
VALID_EFFORTS = {"low", "medium", "high", "max"}

# One job at a time, FIFO (the whisper pattern — see module docstring).
_generate_lock = asyncio.Lock()
_generate_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="claude")
_inflight = 0

# Startup selftest result, surfaced in /health. status: pending|pass|fail|off.
_selftest: dict = {"status": "pending" if SELFTEST_ENABLED else "off"}


class GenerateRequest(BaseModel):
    prompt: str
    model: str = CLAUDE_MODEL_DEFAULT
    effort: str = CLAUDE_EFFORT_DEFAULT
    timeout: Optional[int] = None


# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------

def resolve_model(model: str) -> str:
    """Map aliases to canonical ids; pass canonical ids through unchanged."""
    return MODEL_ALIASES.get(model.strip().lower(), model.strip())


def check_policy(model: str, effort: str) -> Optional[str]:
    """Return an error string when (model, effort) violates the floor, else None."""
    if effort not in VALID_EFFORTS:
        return f"unknown effort '{effort}' (valid: {sorted(VALID_EFFORTS)})"
    allowed = ALLOWED_MODELS.get(model)
    if allowed is None:
        return (
            f"model '{model}' is not allowed; the floor is claude-sonnet-4-6 "
            f"at effort 'high' (allowed: {sorted(ALLOWED_MODELS)})"
        )
    if effort not in allowed:
        return (
            f"effort '{effort}' is below the floor for {model} "
            f"(allowed: {sorted(allowed)})"
        )
    return None


# ---------------------------------------------------------------------------
# The blocking part — runs on the dedicated single-thread executor
# ---------------------------------------------------------------------------

def _build_cmd(model: str, effort: str) -> list[str]:
    # Prompt arrives on STDIN (transcripts exceed ARG_MAX as an argument).
    # --output-format json gives one parseable result object incl. the model
    # actually used; bypassPermissions because print-mode runs headless in a
    # throwaway container (no tools are requested by any caller anyway).
    return [
        CLAUDE_CLI,
        "-p",
        "--output-format", "json",
        "--model", model,
        "--effort", effort,
        "--permission-mode", "bypassPermissions",
    ]


def _run_claude(prompt: str, model: str, effort: str, timeout: int) -> dict:
    """Run one claude CLI generation. Pure sync; never call on the event loop.

    Returns the parsed result JSON; raises ClaudeError on any failure with the
    most useful message we can extract (limit errors carry the reset time).
    """
    cmd = _build_cmd(model, effort)
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ClaudeError(504, f"claude CLI exceeded {timeout}s")
    except FileNotFoundError:
        raise ClaudeError(500, f"claude CLI not found at '{CLAUDE_CLI}'")
    elapsed = time.monotonic() - t0

    stdout, stderr = proc.stdout or "", proc.stderr or ""
    if proc.returncode != 0:
        detail = (stderr.strip() or stdout.strip())[-2000:]
        # Window exhaustion surfaces as a CLI error mentioning the usage limit;
        # the message carries the reset time — forward it verbatim so a failed
        # pipeline job tells the operator exactly when to retry (the designed
        # fail-fast fallback when the usage endpoint can't pre-gate).
        if "limit" in detail.lower():
            raise ClaudeError(503, f"claude usage window: {detail}")
        raise ClaudeError(502, f"claude CLI exit {proc.returncode}: {detail}")

    try:
        result = json.loads(stdout)
    except json.JSONDecodeError:
        raise ClaudeError(502, f"claude CLI returned non-JSON: {stdout[:500]!r}")

    if result.get("is_error"):
        raise ClaudeError(502, f"claude reported an error: {result.get('result', '')[:2000]}")

    result["_elapsed_s"] = round(elapsed, 1)
    return result


class ClaudeError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message
        super().__init__(message)


def model_used(result: dict, requested: str) -> str:
    """The model id the CLI actually ran, from result metadata.

    modelUsage keys carry the real ids; a tiny helper model may appear next to
    the main one, so prefer the requested id when present, else the heaviest
    entry by output tokens.
    """
    mu = result.get("modelUsage") or {}
    for mid in mu:
        if mid.startswith(requested):
            return mid
    if mu:
        return max(mu, key=lambda m: (mu[m] or {}).get("outputTokens", 0))
    return result.get("model", "unknown")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    usage.start_background_poll()
    task = (
        asyncio.get_running_loop().create_task(_selftest_loop())
        if SELFTEST_ENABLED
        else None
    )
    yield
    if task:
        task.cancel()
    _generate_executor.shutdown(wait=False, cancel_futures=True)


async def _selftest_loop():
    """Run the selftest at startup, then every SELFTEST_INTERVAL forever.

    The interval is what makes /health.selftest a CURRENT verdict rather than a
    fossil from the last pod start — see SELFTEST_INTERVAL. Failures are recorded
    in _selftest, never raised, so this task cannot die and silently freeze the
    verdict (which would recreate the very false-green it exists to remove).
    """
    while True:
        await _run_selftest()
        await asyncio.sleep(SELFTEST_INTERVAL)


async def _run_selftest():
    """One tiny real opus-4-8 round-trip; result lands in /health.

    Proves token + CLI flags + model pinning end-to-end — the P0 gate reads this.
    Runs through the same lock as real work, so an early request simply queues
    behind it (and it in turn waits out a running generation).

    status:
      pass     — the CLI ran and the pinned model answered.
      limited  — the usage window is exhausted (ClaudeError 503). NOT a failure:
                 you cannot be told "you hit your limit" without having
                 authenticated first, so this PROVES the credential is alive.
                 Kept distinct so the Gatus probe does not page "Claude is down"
                 when Daniel has merely burned through a 5h window.
      fail     — anything else: dead token, CLI drift, wrong model, timeout.
    """
    global _selftest
    checked_at = time.time()
    try:
        async with _generate_lock:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(
                _generate_executor,
                _run_claude,
                "Reply with exactly: ok",
                "claude-opus-4-8",
                "max",
                SELFTEST_TIMEOUT,
            )
        used = model_used(result, "claude-opus-4-8")
        if used.startswith("claude-opus-4-8"):
            _selftest = {"status": "pass", "model": used}
            logger.info("selftest PASS: model=%s", used)
        else:
            _selftest = {"status": "fail", "model": used,
                         "detail": "CLI ran a different model than pinned"}
            logger.error("selftest FAIL: pinned opus-4-8, CLI used %s", used)
    except ClaudeError as e:
        if e.status == 503:
            _selftest = {"status": "limited", "detail": e.message}
            logger.warning("selftest LIMITED (credential alive): %s", e.message)
        else:
            _selftest = {"status": "fail", "detail": e.message}
            logger.error("selftest FAIL: %s", e.message)
    except Exception as e:  # never let the selftest kill the service
        _selftest = {"status": "fail", "detail": repr(e)}
        logger.exception("selftest FAIL (unexpected)")
    _selftest["checked_at"] = checked_at


app = FastAPI(title="claude-api", lifespan=lifespan)


@app.get("/health")
async def health():
    busy = _generate_lock.locked()
    return {
        "status": "ok",
        "busy": busy,
        # Requests waiting behind the running one (the runner itself is `busy`).
        "queue_depth": max(0, _inflight - (1 if busy else 0)),
        "window": usage.snapshot(),
        "selftest": _selftest_report(),
    }


def _selftest_report() -> dict:
    """_selftest plus its age, so a consumer can reject a STALE verdict.

    `status` alone is not enough: if the selftest loop ever stopped, the last
    verdict would sit there reading `pass` forever — the same false green that
    startup-only produced. The Gatus probe therefore asserts freshness
    (`age_s`) alongside `status`.
    """
    report = dict(_selftest)
    checked_at = report.get("checked_at")
    report["age_s"] = int(time.time() - checked_at) if checked_at else None
    return report


@app.get("/v1/models")
async def models():
    return {
        "data": [
            {"id": mid, "object": "model", "efforts": sorted(efforts)}
            for mid, efforts in ALLOWED_MODELS.items()
        ]
    }


@app.post("/v1/generate")
async def generate(request: Request, body: GenerateRequest):
    global _inflight

    model = resolve_model(body.model)
    err = check_policy(model, body.effort)
    if err:
        return JSONResponse({"error": err}, status_code=400)

    if not body.prompt.strip():
        return JSONResponse({"error": "prompt is empty"}, status_code=400)

    timeout = min(body.timeout or CLAUDE_TIMEOUT, CLAUDE_TIMEOUT_MAX)

    _inflight += 1
    queued_at = time.monotonic()
    try:
        async with _generate_lock:
            # The client may have hung up while queued — don't burn a window
            # slot on a job nobody is waiting for.
            if await request.is_disconnected():
                logger.info("client disconnected while queued, skipping")
                return JSONResponse({"error": "client disconnected"}, status_code=499)

            # The usage gate: the queue head holds here while the 5h window is
            # exhausted (whisper's busy semantics, server-side). Fail-open by
            # design — when the endpoint can't be read the CLI error path above
            # is the fail-fast fallback.
            await usage.hold_until_clear()

            waited = time.monotonic() - queued_at
            logger.info(
                "Generating (model=%s effort=%s prompt=%d chars, queued %.1fs)",
                model, body.effort, len(body.prompt), waited,
            )

            loop = asyncio.get_running_loop()
            try:
                result = await loop.run_in_executor(
                    _generate_executor,
                    _run_claude, body.prompt, model, body.effort, timeout,
                )
            except ClaudeError as e:
                logger.error("generation failed: %s", e.message)
                return JSONResponse({"error": e.message}, status_code=e.status)

            used = model_used(result, model)
            logger.info(
                "Generation complete: model=%s %.1fs, %d chars",
                used, result.get("_elapsed_s", 0), len(result.get("result") or ""),
            )
            return {
                "text": result.get("result", ""),
                "model": used,
                "duration_s": result.get("_elapsed_s"),
                "session_id": result.get("session_id"),
                "usage": result.get("usage"),
            }
    finally:
        _inflight -= 1
