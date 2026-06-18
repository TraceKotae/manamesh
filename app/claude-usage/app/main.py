"""claude-usage — the estate's Claude subscription-usage meter (mesh service).

GET /usage   -> the account-wide 5h/7d usage % (cached, raw); consumers apply
                their own thresholds.
GET /healthz -> 200 when the OAuth credential is valid, 503 when it has expired
                and needs re-seeding (the Gatus alert signal).
GET /livez   -> 200 while the process is up (Docker healthcheck / liveness).

Single uvicorn worker is load-bearing: the usage cache + the refresh lock live
in-process, and concurrent workers would race the CLI-owned token refresh.
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response

from .usage import REFRESH_FLOOR, UsageCache

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)

cache = UsageCache()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Block startup on one fetch so the service only serves once it has a verdict
    # (no cold-start /healthz flap), then refresh on the slow baseline floor.
    try:
        await asyncio.to_thread(cache.refresh)
    except Exception:
        logger.exception("initial usage refresh failed")

    async def _floor():
        while True:
            await asyncio.sleep(REFRESH_FLOOR)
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
    if cache.healthy():
        return Response(status_code=200, content="ok")
    return Response(status_code=503, content="reauth_required")


@app.get("/livez")
async def livez():
    return Response(status_code=200, content="ok")
