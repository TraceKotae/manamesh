"""claude-usage — the estate's Claude subscription-usage meter (mesh service).

GET /usage   -> the account-wide 5h/7d usage % (cached, raw); consumers apply
                their own thresholds.
GET /healthz -> 200 when the meter holds a reading and its login is not known dead,
                503 otherwise (the Gatus alert signal). The JSON body names the
                failure and WHEN it started: a dead login, which needs re-seeding,
                or no reading yet with nothing known of the login (`unreachable`,
                `http_<code>`, `unread`), which clears by itself — so the alert is
                not the opaque `[STATUS] (503) == 200` that read as "Claude is
                down", nor an expiry for a read that never reached Anthropic.
GET /livez   -> 200 while the process is up (Docker healthcheck / liveness).

Single uvicorn worker is load-bearing: the usage cache + the refresh lock live
in-process, and concurrent workers would race the CLI-owned token refresh.
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse

from .usage import REFRESH_FLOOR, REFRESH_RETRY, UsageCache

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)

cache = UsageCache()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Block startup on one fetch so the service only serves once it has tried
    # (no cold-start /healthz flap), then keep asking: every REFRESH_RETRY s while the
    # meter has no verdict — a start before the network gets no answer, and must clear by
    # itself once there is one (2026-11-30) — else on the slow baseline floor.
    try:
        await asyncio.to_thread(cache.refresh)
    except Exception:
        logger.exception("initial usage refresh failed")

    async def _floor():
        while True:
            await asyncio.sleep(REFRESH_RETRY if cache.awaiting_verdict() else REFRESH_FLOOR)
            try:
                await asyncio.to_thread(cache.refresh)
            except Exception:
                logger.exception("baseline usage refresh failed")

    task = asyncio.create_task(_floor())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="claude-usage", lifespan=lifespan)


@app.get("/usage")
async def usage():
    # Blocking HTTP + (rarely) a CLI refresh — off the event loop.
    return await asyncio.to_thread(cache.get)


@app.get("/healthz")
async def healthz():
    # JSON, not the old bare "ok"/"reauth_required" text: the Gatus alert showed
    # only `[STATUS] (503) == 200`, which reads as "the Claude pod died". The body
    # now names the failure, when it started, and what it costs — and Gatus asserts
    # `[BODY].status == ok` so the alert quotes the reason. Status codes are
    # UNCHANGED (200/503); the probe and the runbook both key on them.
    # Reads the credential file, so keep it off the event loop (the /usage rule).
    body = await asyncio.to_thread(cache.health)
    return JSONResponse(status_code=200 if body["status"] == "ok" else 503, content=body)


@app.get("/livez")
async def livez():
    return Response(status_code=200, content="ok")
