import asyncio
import ipaddress
import logging
import os
import socket
import sys
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from api.router import health_router, router
from bot.matrix_bot import MatrixBot
from bot.waiting import waiting_loop
from config import Settings
from db.database import Database
from vault.indexer import VaultIndexer

logger = logging.getLogger(__name__)

# Job types the startup sweep never auto-retries: a caught job of one of these is failed
# outright, not requeued. A boxed chat answer (ask_claude) caught by a landing is gone with
# its box and is not run again — Daniel resends by hand, so a restart never spends the
# subscription twice (ADR-0095 §7; [[obsidianai-landing-reruns-boxed-answer]]).
NO_AUTO_RETRY_TYPES = frozenset({"ask_claude"})


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stdout,
    )


def build_indexers(vault_profiles) -> dict[str, VaultIndexer]:
    """Per-profile FTS indexers — one per CHAT profile, indexing its index_path
    clone. Headless recording vaults (matrix_presence=False, ADR-0038) are
    skipped: the FTS index only powers the bot's chat search, which they never
    use, and indexing them would mean a heavy (non-LFS-skipped) clone of the
    campaign content repo into the backend for nothing."""
    indexers: dict[str, VaultIndexer] = {}
    for profile in vault_profiles:
        if not profile.matrix_presence:
            continue
        indexers[profile.id] = VaultIndexer(
            vault_id=profile.id,
            git_url=profile.git_url,
            content_subdir=profile.content_subdir,
            local_path=str(profile.index_path),
        )
    return indexers


# Deferred-startup-index retry policy: the first sync proves the MESH is up,
# but gitlab itself may still be coming up behind its own sidecar on a
# whole-estate start — a few spaced attempts cover that window.
_VAULT_INDEX_RETRIES = 3
_VAULT_INDEX_RETRY_SECONDS = 60.0


async def index_vaults_after_first_sync(
    bot: MatrixBot,
    indexers: dict[str, VaultIndexer],
    db: Database,
    *,
    retries: int = _VAULT_INDEX_RETRIES,
    retry_delay: float = _VAULT_INDEX_RETRY_SECONDS,
) -> None:
    """Clone + reindex every profile's vault AFTER the bot's first successful
    sync — the vault-index sibling of the orchestrator-room race fix (see
    MatrixBot.sync_forever). Running this from lifespan lost the NetBird-
    sidecar race on every pod (re)start: one "Could not connect ... after 1 ms"
    traceback per profile, and the FTS index stayed stale until a restart that
    happened to win the race. A SyncResponse proves the sidecar has peered —
    the same gate gitlab.manamesh.org sits behind. Failure after the retries
    keeps the prior boot's index serving (degraded search context only, never
    an outage — the worker re-pulls the full vault per job regardless)."""
    await bot.first_sync.wait()
    for vault_id, indexer in indexers.items():
        for attempt in range(1, retries + 1):
            try:
                await indexer.clone_or_pull()
                await indexer.reindex(db)
                logger.info(
                    "Vault index refreshed for profile %s (attempt %d)",
                    vault_id, attempt,
                )
                break
            except Exception as exc:
                if attempt < retries:
                    logger.warning(
                        "Vault indexing failed for profile %s (attempt %d/%d): "
                        "%s — retrying in %.0fs",
                        vault_id, attempt, retries, exc, retry_delay,
                    )
                    await asyncio.sleep(retry_delay)
                else:
                    logger.exception(
                        "Vault indexing failed for profile %s after %d attempts "
                        "(continuing with the prior index)",
                        vault_id, retries,
                    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings

    # Database
    db = Database(settings.db_path)
    await db.init()
    app.state.db = db
    logger.info("Database initialized at %s", settings.db_path)

    # Stale-job recovery: sweep any jobs left in 'processing' state by a
    # previous worker run. Each gets one of three outcomes:
    #   - type in NO_AUTO_RETRY_TYPES (ask_claude): marked failed at once,
    #     never requeued — a boxed chat answer caught by a landing is not run
    #     again (the constant above says why).
    #   - retry_count < JOB_MAX_AUTO_RETRIES: requeued (status reset to
    #     'pending', retry_count++) so the next polling pass picks it up. A
    #     spoken answer (speak_reply) and the headless lanes keep this budget.
    #   - else: marked failed.
    # A failed job's room gets a "please resend" notification once the bot has
    # joined its rooms (see MatrixBot._drain_startup_reaped_failures).
    # Always set the attribute first so a sweep crash leaves the bot
    # with a sane empty list rather than AttributeError on access.
    app.state.startup_reaped_failures = []
    try:
        requeued, failed = await db.reap_stale_processing_jobs(
            settings.job_max_auto_retries,
            no_retry_types=NO_AUTO_RETRY_TYPES,
        )
        if requeued:
            logger.info(
                "Startup sweep: requeued %d stale processing job(s): %s",
                len(requeued), [j.id for j in requeued],
            )
        if failed:
            # Two ways a job lands in `failed`, logged apart so the journal reads true:
            # a no-retry type (ask_claude) is failed the moment it is caught, with no
            # retries behind it; everything else only after it exhausted the budget.
            by_policy = [j for j in failed if j.type in NO_AUTO_RETRY_TYPES]
            exhausted = [j for j in failed if j.type not in NO_AUTO_RETRY_TYPES]
            if by_policy:
                logger.warning(
                    "Startup sweep: failed %d caught job(s) not re-run by policy: %s",
                    len(by_policy), [j.id for j in by_policy],
                )
            if exhausted:
                logger.warning(
                    "Startup sweep: failed %d job(s) after %d retries: %s",
                    len(exhausted), settings.job_max_auto_retries,
                    [j.id for j in exhausted],
                )
        if not requeued and not failed:
            logger.info("Startup sweep: no stale processing jobs")
        app.state.startup_reaped_failures = failed
    except Exception:
        logger.exception(
            "Startup sweep failed — continuing with possibly-stale jobs in the DB"
        )

    # Load vault profiles (YAML or compat-shim from legacy env vars)
    vault_profiles = settings.get_vault_profiles()
    app.state.vault_profiles = vault_profiles
    logger.info(
        "Loaded %d vault profile(s): %s",
        len(vault_profiles),
        ", ".join(p.id for p in vault_profiles),
    )

    # Per-profile indexer: built here, but the clone + reindex is DEFERRED to
    # after the bot's first successful sync (index_vaults_after_first_sync) —
    # running it here lost the NetBird-sidecar race on every pod (re)start,
    # exactly like the orchestrator rooms used to. Sequential — see plan
    # §"Reindex policy".
    indexers = build_indexers(vault_profiles)
    app.state.indexers = indexers

    # Matrix bot — single instance, joined to all profile rooms.
    # Pass the startup-reaped failure list so the bot can post a
    # "please resend" notification in each affected room once its
    # initial sync completes (see _drain_startup_reaped_failures).
    bot = MatrixBot(
        settings, db, vault_profiles,
        startup_reaped_failures=app.state.startup_reaped_failures,
    )
    app.state.bot = bot
    bot_task = None
    cleanup_task = None
    waiting_task = None
    index_task = None
    try:
        await bot.start()
        # The orchestrator rooms + Spaces are self-provisioned by the sync loop
        # AFTER its first successful sync (MatrixBot._provision_orchestrator_rooms),
        # not here. Doing it here ran BEFORE the NetBird sidecar had peered: a
        # single failure left every profile.matrix_room_id == None for the whole
        # container lifetime and the bot silently dropped every orchestrator-room
        # message. sync_forever now provisions with proven connectivity + retry.
        bot_task = asyncio.create_task(bot.sync_forever())
        logger.info("Matrix bot started")

        # Periodic cleanup of stale ephemeral rooms
        async def _cleanup_loop():
            from bot.cleanup import run_cleanup
            # Initial delay to let the bot sync first
            await asyncio.sleep(60)
            while True:
                try:
                    await run_cleanup(
                        db, bot, vault_profiles,
                        stale_days=settings.room_stale_days,
                        warn_days=settings.room_warn_days,
                    )
                except Exception:
                    logger.exception("Cleanup task failed")
                await asyncio.sleep(86400)  # 24 hours

        cleanup_task = asyncio.create_task(_cleanup_loop())

        # A room's message held behind another conversation's run of its repository is told so in
        # its room, once (bot/waiting.py, ADR-0095 §7). After the bot's first sync, like the indexing.
        waiting_task = asyncio.create_task(waiting_loop(db, bot, vault_profiles))

        # Deferred startup indexing — blocks on bot.first_sync, so it can't
        # lose the sidecar race. Same setting gates it as the lifespan-time
        # indexing it replaces. (No bot ⇒ no proof-of-mesh ⇒ no reindex: the
        # degraded API-only mode serves the prior boot's index, as before.)
        if settings.vault_reindex_on_startup:
            index_task = asyncio.create_task(
                index_vaults_after_first_sync(bot, indexers, db)
            )
    except Exception:
        logger.exception("Matrix bot failed to start (API still available)")
        app.state.bot = None

    # Ensure audio directory exists
    os.makedirs(settings.audio_path, exist_ok=True)

    yield

    # Shutdown
    if index_task:
        index_task.cancel()
        try:
            await index_task
        except asyncio.CancelledError:
            pass
    if cleanup_task:
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass
    if waiting_task:
        waiting_task.cancel()
        try:
            await waiting_task
        except asyncio.CancelledError:
            pass
    if bot_task:
        bot_task.cancel()
        try:
            await bot_task
        except asyncio.CancelledError:
            pass
    await bot.close()
    await db.close()
    logger.info("Shutdown complete")


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = Settings()

    setup_logging(settings.log_level)

    app = FastAPI(title="ObsidianAI Backend", lifespan=lifespan)
    app.state.settings = settings
    app.include_router(router, prefix="/api")
    app.include_router(health_router, prefix="/api")
    return app


# --- Two sockets, one server ([[obsidianai-api-door-closed]], ADR-0030 amended 2026-10-25) ---
#
# The mesh reaches the api for one thing, Gatus's /api/health. Everything else — the worker's
# jobs, a conversation, a message, the vault search, the docs — answers the container's own
# loopback alone. One server listens on two sockets: the backend's, bound to loopback, and the
# probe's, on the port the mesh policy opens. Which app a connection reaches is decided by the
# local address the kernel accepted it on, which no client chooses, and every connection that
# is not the backend socket's reaches the probe — so a socket added later fails closed.


def create_probe_app(app: FastAPI) -> FastAPI:
    """What a connection on the probe's socket reaches: /api/health, and no other route, no docs,
    no schema. It shares the backend's state, so the health it reports is the backend's own."""
    probe = FastAPI(title="ObsidianAI health", docs_url=None, redoc_url=None, openapi_url=None)
    probe.state = app.state
    probe.include_router(health_router, prefix="/api")
    return probe


def by_socket(app: FastAPI, backend: tuple[str, int]):
    """The ASGI app the server runs: `app` for a connection accepted on `backend` (the backend
    socket's own address) and the probe for every other one; the lifespan is the backend's."""
    probe = create_probe_app(app)

    async def asgi(scope, receive, send):
        if scope["type"] == "lifespan" or tuple(scope.get("server") or ()) == backend:
            await app(scope, receive, send)
        else:
            await probe(scope, receive, send)

    return asgi


def _loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False  # a name, not an address: refused like any other


def listen(host: str, port: int) -> socket.socket:
    """A bound IPv4 socket for the server to listen on — uvicorn's own bind."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    return sock


def bind_sockets(settings) -> tuple[socket.socket, socket.socket]:
    """The backend's socket and the probe's. A backend address that is not loopback is refused
    before anything is bound: the backend's routes answer the container alone."""
    if not _loopback(settings.api_host):
        raise SystemExit(
            f"API_HOST={settings.api_host} is not a loopback address: the backend's routes "
            f"answer the container alone, and the mesh reaches the probe (PROBE_HOST, PROBE_PORT)")
    if settings.probe_port == settings.api_port:
        raise SystemExit(f"PROBE_PORT and API_PORT are both {settings.api_port}: "
                         f"the probe needs a socket of its own")
    return (listen(settings.api_host, settings.api_port),
            listen(settings.probe_host, settings.probe_port))


# --- The access log keeps the requests that failed ([[obsidianai-api-access-log]]) ---
#
# uvicorn writes a line for every request it answers, at info, and the worker's six loops each ask
# for a pending job every 2 s: in the day to 2026-11-29 11:15 UTC that was 259,984 lines, 60 MB,
# more than the rest of msa2's journal, and 12 of them a failure. A request that went well leaves
# no line; one that failed, a status of 400 or more, keeps it. A line this does not know as
# uvicorn's access line keeps it too, so a change in uvicorn's shape shows as noise, not silence.


def failed_requests_only(record: logging.LogRecord) -> bool:
    """The access log's filter: false, no line, for a request answered with a status below 400.
    uvicorn's own call passes (client, method, path, HTTP version, status) as the record's args."""
    args = record.args
    if isinstance(args, tuple) and len(args) == 5 and isinstance(args[4], int):
        return args[4] >= 400
    return True


def api_server(asgi, **config) -> uvicorn.Server:
    """The api's server: uvicorn's, its access log keeping only the requests that failed. The
    filter goes on after the Config, whose construction applies uvicorn's logging setup."""
    server = uvicorn.Server(uvicorn.Config(asgi, **config))
    logging.getLogger("uvicorn.access").addFilter(failed_requests_only)
    return server


if __name__ == "__main__":
    settings = Settings()
    setup_logging(settings.log_level)
    app = create_app(settings)
    backend, probe = bind_sockets(settings)
    logger.info("The backend answers on %s:%d, the probe on %s:%d (/api/health alone)",
                *backend.getsockname(), *probe.getsockname())
    # A bounded shutdown: what is still in flight after 20 s is cancelled rather than waited
    # for, so the api stops inside the container's 90 s even when a send cannot leave
    # ([[obsidianai-stop-hangs-on-matrix]]).
    server = api_server(by_socket(app, backend.getsockname()), timeout_graceful_shutdown=20)
    try:
        server.run(sockets=[backend, probe])
    except KeyboardInterrupt:
        pass
    if not server.started:
        sys.exit(3)  # uvicorn.run's own exit when the lifespan's startup failed
