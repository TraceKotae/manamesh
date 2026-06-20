import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from api.router import router
from bot.matrix_bot import MatrixBot
from config import Settings
from db.database import Database
from vault.indexer import VaultIndexer

logger = logging.getLogger(__name__)


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stdout,
    )


def build_indexers(vault_profiles) -> dict[str, VaultIndexer]:
    """Per-profile FTS indexers, skipping read_only profiles. A read_only
    profile (e.g. the infra config mirror) has no FTS slice — the worker's
    agent explores the repo directly with Read/Glob/Grep — so it gets no
    indexer and no second clone (which would need a token + secret exclusion)."""
    indexers: dict[str, VaultIndexer] = {}
    for profile in vault_profiles:
        if profile.read_only:
            continue
        indexers[profile.id] = VaultIndexer(
            vault_id=profile.id,
            git_url=profile.git_url,
            local_path=str(profile.index_path),
        )
    return indexers


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings

    # Database
    db = Database(settings.db_path)
    await db.init()
    app.state.db = db
    logger.info("Database initialized at %s", settings.db_path)

    # Stale-job recovery: sweep any jobs left in 'processing' state by a
    # previous worker run. Each gets one of two outcomes:
    #   - retry_count < JOB_MAX_AUTO_RETRIES: requeued (status reset to
    #     'pending', retry_count++) so the next polling pass picks it up
    #   - else: marked failed; the bot will post a "please resend"
    #     notification in the corresponding vault's room once it's done
    #     joining its configured rooms (see MatrixBot._drain_startup_reaped_failures)
    # Always set the attribute first so a sweep crash leaves the bot
    # with a sane empty list rather than AttributeError on access.
    app.state.startup_reaped_failures = []
    try:
        requeued, failed = await db.reap_stale_processing_jobs(
            settings.job_max_auto_retries
        )
        if requeued:
            logger.info(
                "Startup sweep: requeued %d stale processing job(s): %s",
                len(requeued), [j.id for j in requeued],
            )
        if failed:
            logger.warning(
                "Startup sweep: failed %d job(s) after %d retries: %s",
                len(failed), settings.job_max_auto_retries,
                [j.id for j in failed],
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

    # Per-profile indexer: clone the vault, reindex into the FTS5 slice for that
    # profile. Sequential — see plan §"Reindex policy". read_only profiles are
    # skipped (build_indexers) — they have no FTS slice.
    indexers = build_indexers(vault_profiles)
    if settings.vault_reindex_on_startup:
        for vault_id, indexer in indexers.items():
            try:
                await indexer.clone_or_pull()
                await indexer.reindex(db)
            except Exception:
                logger.exception(
                    "Vault indexing failed for profile %s (continuing anyway)",
                    vault_id,
                )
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
    except Exception:
        logger.exception("Matrix bot failed to start (API still available)")
        app.state.bot = None

    # Ensure audio directory exists
    os.makedirs(settings.audio_path, exist_ok=True)

    yield

    # Shutdown
    if cleanup_task:
        cleanup_task.cancel()
        try:
            await cleanup_task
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
    return app


if __name__ == "__main__":
    settings = Settings()
    setup_logging(settings.log_level)
    app = create_app(settings)
    uvicorn.run(app, host=settings.api_host, port=settings.api_port)
