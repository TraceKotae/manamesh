"""Generic client for the estate's claude pod (app/claude) — deliberately free
of any D&D imports, the app/whisperclient shape for the same reason: the next
consumer lifts it as-is.

The server queues busy requests FIFO and holds the POST open (whisper
semantics), including through its server-side usage gate — so there is nothing
to route around and the read timeout must absorb queue + gate + generation.
Client-side failure modes:

  400  the model floor or a malformed request — permanent, never retry.
  503  the subscription's 5h usage window — the message carries the reset
       time; retrying inside the job would just hold a runner slot for hours,
       so it FAILS the job and the operator (or a later catch-up run) retries
       after the reset. PermanentGenerationError's loud sibling.
  5xx / dropped connection — transient (a claude pod deploy aborts in-flight
       long-polls); re-POSTing re-queues the same work, idempotently.
"""

import logging
import time
from dataclasses import dataclass

import requests

logger = logging.getLogger(__name__)


@dataclass
class GenerateResult:
    """One completed generation."""
    text: str
    model: str
    duration_s: float


class GenerationError(Exception):
    """Base: this prompt could not be generated."""


class PermanentGenerationError(GenerationError):
    """The server rejected the request (400) — retrying cannot help."""


class UsageWindowError(GenerationError):
    """The 5h usage window is exhausted (503) — message carries the reset time."""


class RetriesExhaustedError(GenerationError):
    """Transient failures (connection drop / 5xx) outlasted the retry budget."""


def generate(
    prompt: str,
    *,
    url: str,
    model: str,
    effort: str,
    gen_timeout: int = 3600,
    read_timeout: int = 27000,
    retries: int = 3,
    backoff: int = 120,
) -> GenerateResult:
    """POST one prompt, long-poll the result, retry transient failures.

    `gen_timeout` is the SERVER-side wall clock for the CLI run (the pod caps
    it); `read_timeout` is the client socket budget around the whole long-poll
    (queue + usage gate + generation).
    """
    payload = {"prompt": prompt, "model": model, "effort": effort, "timeout": gen_timeout}
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = requests.post(url, json=payload, timeout=read_timeout)
        except requests.RequestException as e:
            last_error = e
            logger.warning(
                f"Attempt {attempt}/{retries} (model={model}): connection failed ({e})"
            )
        else:
            if response.status_code == 200:
                body = response.json()
                result = GenerateResult(
                    text=body.get("text", ""),
                    model=body.get("model", "unknown"),
                    duration_s=body.get("duration_s") or 0.0,
                )
                logger.info(
                    f"Generation complete: model={result.model} "
                    f"{result.duration_s:.1f}s, {len(result.text)} chars"
                )
                return result
            detail = _error_detail(response)
            if response.status_code == 400:
                raise PermanentGenerationError(f"HTTP 400: {detail}")
            if response.status_code == 503:
                raise UsageWindowError(detail)
            last_error = RuntimeError(f"HTTP {response.status_code}: {detail}")
            logger.warning(f"Attempt {attempt}/{retries} (model={model}): {last_error}")
        if attempt < retries:
            time.sleep(backoff)
    raise RetriesExhaustedError(
        f"gave up after {retries} attempts (model={model})"
    ) from last_error


def _error_detail(response) -> str:
    """The server's {"error": ...} body, falling back to raw text."""
    try:
        return response.json().get("error", response.text[:500])
    except ValueError:
        return response.text[:500]
