"""The job queue — a small SQLite (WAL) table with a race-safe claim and reap-on-startup.

This is the generic, engine-agnostic core. The mechanics (the guarded `UPDATE ... WHERE
status='pending'` claim, reap-stale-on-startup, numbered SQL migrations) are oriented on the
obsidianai processor (ADR-0030/0038) — but kept to the minimum a one-lane portal needs; the
two-process HTTP split / heartbeat / dedup that obsidianai layers on top are deliberately not
here (ADR-0043: the simplest reusable portal)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _uuid() -> str:
    return str(uuid.uuid4())


class Database:
    """One connection, single-writer — enough for the serial worker + the API handlers."""

    def __init__(self, path: str):
        self._path = path
        self._db: aiosqlite.Connection | None = None

    async def init(self) -> None:
        Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self._path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.execute("PRAGMA foreign_keys=ON")
        await self._run_migrations()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()

    async def _run_migrations(self) -> None:
        """Apply every unapplied migrations/*.sql in name order, recording each. Numbered SQL
        + a bookkeeping table — the obsidianai mechanic; trivial and future-proof."""
        await self._db.execute(
            "CREATE TABLE IF NOT EXISTS _migrations "
            "(name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        await self._db.commit()
        cur = await self._db.execute("SELECT name FROM _migrations")
        applied = {row["name"] for row in await cur.fetchall()}
        for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if sql_file.name in applied:
                continue
            await self._db.executescript(sql_file.read_text())
            await self._db.execute(
                "INSERT INTO _migrations (name, applied_at) VALUES (?, ?)",
                (sql_file.name, _now()),
            )
            await self._db.commit()

    # --- job lifecycle ----------------------------------------------------------------

    async def create_job(self, *, text: str, voice, target: str, fmt, model, filename=None) -> str:
        job_id = _uuid()
        payload = json.dumps(
            {"text": text, "voice": voice, "format": fmt, "model": model, "filename": filename}
        )
        await self._db.execute(
            "INSERT INTO jobs (id, status, target, payload, created_at) "
            "VALUES (?, 'pending', ?, ?, ?)",
            (job_id, target, payload, _now()),
        )
        await self._db.commit()
        return job_id

    async def get_pending_job(self) -> aiosqlite.Row | None:
        cur = await self._db.execute(
            "SELECT * FROM jobs WHERE status='pending' ORDER BY created_at ASC LIMIT 1"
        )
        return await cur.fetchone()

    async def claim_job(self, job_id: str, engine: str | None = None) -> bool:
        """Race-safe claim: the guarded UPDATE flips exactly one pending row to processing.

        `engine` is written HERE rather than at completion (migration 002), so a row that is
        still `processing` already says which engine is rendering it — which is what the lane
        alarm and the wall need while the job is in flight, not after."""
        cur = await self._db.execute(
            "UPDATE jobs SET status='processing', picked_up_at=?, engine=? "
            "WHERE id=? AND status='pending'",
            (_now(), engine, job_id),
        )
        await self._db.commit()
        return cur.rowcount == 1

    async def complete_job(self, job_id: str, artifact_path: str,
                           engine: str | None = None) -> bool:
        """`engine` is re-stated on success because the claim wrote the engine the job was
        ROUTED to, and this writes the one that actually produced the bytes. They are the same
        today — nothing reroutes mid-job, by decision (ADR-0085 §5: no automatic fallback) —
        and that is exactly why it is cheap to keep honest here rather than assumed."""
        cur = await self._db.execute(
            "UPDATE jobs SET status='done', artifact_path=?, completed_at=?, "
            "engine=COALESCE(?, engine) WHERE id=? AND status='processing'",
            (artifact_path, _now(), engine, job_id),
        )
        await self._db.commit()
        return cur.rowcount == 1

    async def fail_job(self, job_id: str, error: str, fault: str | None = None) -> bool:
        """`fault` is the handler's class — engine | caller | portal (handler.SynthFailed).
        It is what lets the lane alarm red on an engine fault and stay quiet about a client's
        typo (hosts/msa2/tts-lane-check); NULL means nobody classified it."""
        cur = await self._db.execute(
            "UPDATE jobs SET status='failed', error=?, fault=?, completed_at=? "
            "WHERE id=? AND status='processing'",
            (error, fault, _now(), job_id),
        )
        await self._db.commit()
        return cur.rowcount == 1

    async def reap_stale_processing_jobs(self, max_retries: int) -> tuple[int, int]:
        """Startup recovery: a job left 'processing' by a crash is requeued (until it has been
        retried max_retries times, then failed). Returns (requeued, failed)."""
        cur = await self._db.execute(
            "SELECT id, retry_count FROM jobs WHERE status='processing' ORDER BY created_at ASC"
        )
        requeued = failed = 0
        for row in await cur.fetchall():
            if row["retry_count"] < max_retries:
                await self._db.execute(
                    "UPDATE jobs SET status='pending', retry_count=retry_count+1, "
                    "picked_up_at=NULL WHERE id=?",
                    (row["id"],),
                )
                requeued += 1
            else:
                await self._db.execute(
                    "UPDATE jobs SET status='failed', error=?, completed_at=? WHERE id=?",
                    ("exceeded max retries after interruption", _now(), row["id"]),
                )
                failed += 1
        await self._db.commit()
        return requeued, failed

    async def get_job(self, job_id: str) -> aiosqlite.Row | None:
        cur = await self._db.execute("SELECT * FROM jobs WHERE id=?", (job_id,))
        return await cur.fetchone()

    async def count_pending(self) -> int:
        cur = await self._db.execute("SELECT COUNT(*) AS n FROM jobs WHERE status='pending'")
        row = await cur.fetchone()
        return int(row["n"])
