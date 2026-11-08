import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from db.models import Conversation, Job, Message
from tts_models import DEFAULT_MODEL

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

# The column that holds a room's model for each language (migration 007). A fixed map, so a
# language that is not one of these is a KeyError and never part of an UPDATE's text.
_TTS_MODEL_COLUMN = {"en": "tts_model_en", "de": "tts_model_de"}


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self.db: aiosqlite.Connection | None = None

    async def init(self) -> None:
        self.db = await aiosqlite.connect(self.db_path)
        self.db.row_factory = aiosqlite.Row
        await self.db.execute("PRAGMA journal_mode=WAL")
        await self.db.execute("PRAGMA foreign_keys=ON")
        await self._run_migrations()

    async def close(self) -> None:
        if self.db:
            await self.db.close()

    # --- Migration runner ---

    async def _run_migrations(self) -> None:
        await self.db.execute(
            "CREATE TABLE IF NOT EXISTS _migrations ("
            "name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        await self.db.commit()

        applied = {
            row["name"]
            for row in await self.db.execute_fetchall("SELECT name FROM _migrations")
        }

        for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if sql_file.name in applied:
                continue
            logger.info("Applying migration: %s", sql_file.name)
            sql = sql_file.read_text()
            # Split on semicolons to handle multiple statements
            for statement in sql.split(";"):
                statement = statement.strip()
                if statement and not statement.startswith("CREATE TABLE IF NOT EXISTS _migrations"):
                    await self.db.execute(statement)
            await self.db.execute(
                "INSERT INTO _migrations (name, applied_at) VALUES (?, ?)",
                (sql_file.name, _now()),
            )
            await self.db.commit()

    # --- Conversations ---

    async def create_conversation(
        self,
        vault_id: str = "daily",
        matrix_room_id: str | None = None,
        model: str | None = None,
        tts: bool = False,
        tts_model_en: str | None = None,
        tts_model_de: str | None = None,
    ) -> Conversation:
        conv = Conversation(
            id=_uuid(),
            created_at=_now(),
            updated_at=_now(),
            status="active",
            vault_id=vault_id,
            matrix_room_id=matrix_room_id,
            model=model,
            tts=tts,
            tts_model_en=tts_model_en,
            tts_model_de=tts_model_de,
        )
        await self.db.execute(
            "INSERT INTO conversations "
            "(id, created_at, updated_at, status, vault_id, matrix_room_id, model, tts, "
            "tts_model_en, tts_model_de) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (conv.id, conv.created_at, conv.updated_at, conv.status,
             conv.vault_id, conv.matrix_room_id, conv.model, int(conv.tts),
             conv.tts_model_en, conv.tts_model_de),
        )
        await self.db.commit()
        return conv

    async def get_or_create_recording_conversation(
        self, vault_id: str
    ) -> Conversation:
        """Stable, per-vault conversation that owns all recording jobs for a
        vault. jobs.conversation_id is NOT NULL + FK to conversations(id), but
        recording jobs (ADR-0038) have no Matrix conversation — so we keep ONE
        deterministic row per recording vault (id `rec-<vault_id>`) and reuse
        it for every enqueue, rather than littering the table with a fresh
        conversation per job. The row carries no matrix_room_id (headless)."""
        conv_id = f"rec-{vault_id}"
        existing = await self.get_conversation(conv_id)
        if existing is not None:
            return existing
        now = _now()
        await self.db.execute(
            "INSERT OR IGNORE INTO conversations "
            "(id, created_at, updated_at, status, vault_id, matrix_room_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (conv_id, now, now, "active", vault_id, None),
        )
        await self.db.commit()
        return await self.get_conversation(conv_id)

    async def count_recording_jobs_by_file(
        self, vault_id: str, job_type: str, job_file: str, since: str | None = None
    ) -> dict:
        """Count jobs for a recording job-file, grouped by lifecycle state.

        Returns {'active': N, 'failed': N, 'done': N} where 'active' =
        pending + processing. The job-file path
        (`recording-jobs/pending/<session>__<type>.json`) is unique per
        (session, type) and lives in the payload, so it is the authoritative
        dedup + escalation key for POST /jobs/recording. `since` (an ISO
        timestamp, the file's current landing) scopes the count to jobs created
        from then on — a re-landed file starts a fresh attempt budget."""
        sql = ("SELECT status, COUNT(*) AS c FROM jobs "
               "WHERE vault_id=? AND type=? "
               "AND json_extract(payload, '$.job_file')=? ")
        args: list = [vault_id, job_type, job_file]
        if since:
            sql += "AND created_at >= ? "
            args.append(since)
        rows = await self.db.execute_fetchall(sql + "GROUP BY status", tuple(args))
        counts = {r["status"]: r["c"] for r in rows}
        return {
            "active": counts.get("pending", 0) + counts.get("processing", 0),
            "failed": counts.get("failed", 0),
            "done": counts.get("done", 0),
        }

    async def get_active_conversation(
        self, vault_id: str = "daily"
    ) -> Conversation | None:
        row = await self.db.execute_fetchall(
            "SELECT * FROM conversations WHERE status='active' AND vault_id=? "
            "ORDER BY created_at DESC LIMIT 1",
            (vault_id,),
        )
        return _row_to_conversation(row[0]) if row else None

    async def get_conversation(self, conv_id: str) -> Conversation | None:
        row = await self.db.execute_fetchall(
            "SELECT * FROM conversations WHERE id=?", (conv_id,)
        )
        return _row_to_conversation(row[0]) if row else None

    async def archive_conversation(self, conv_id: str) -> None:
        await self.db.execute(
            "UPDATE conversations SET status='done', updated_at=? WHERE id=?",
            (_now(), conv_id),
        )
        await self.db.commit()

    # --- Ephemeral room queries ---

    async def get_conversation_by_room(
        self, matrix_room_id: str
    ) -> Conversation | None:
        """Get the active conversation for an ephemeral room."""
        rows = await self.db.execute_fetchall(
            "SELECT * FROM conversations WHERE matrix_room_id=? AND status='active' "
            "ORDER BY created_at DESC LIMIT 1",
            (matrix_room_id,),
        )
        return _row_to_conversation(rows[0]) if rows else None

    async def get_active_rooms_for_vault(
        self, vault_id: str
    ) -> list[Conversation]:
        """All active conversations with a matrix_room_id for a vault.
        Used by !status and the ephemeral room cache loader."""
        rows = await self.db.execute_fetchall(
            "SELECT * FROM conversations WHERE vault_id=? AND status='active' "
            "AND matrix_room_id IS NOT NULL ORDER BY updated_at DESC",
            (vault_id,),
        )
        return [_row_to_conversation(r) for r in rows]

    async def count_active_rooms_for_vault(self, vault_id: str) -> int:
        """Count active ephemeral rooms for room naming."""
        rows = await self.db.execute_fetchall(
            "SELECT COUNT(*) as cnt FROM conversations "
            "WHERE vault_id=? AND status='active' AND matrix_room_id IS NOT NULL",
            (vault_id,),
        )
        return rows[0]["cnt"]

    async def get_all_conversations_for_room(
        self, matrix_room_id: str
    ) -> list[Conversation]:
        """All conversations (active and done) for a room. For cascade delete."""
        rows = await self.db.execute_fetchall(
            "SELECT * FROM conversations WHERE matrix_room_id=?",
            (matrix_room_id,),
        )
        return [_row_to_conversation(r) for r in rows]

    # --- Session management ---

    async def update_conversation_room(
        self,
        conv_id: str,
        matrix_room_id: str,
        room_title: str,
        claude_session_id: str,
    ) -> None:
        """Set room details after the Matrix room is created."""
        await self.db.execute(
            "UPDATE conversations SET matrix_room_id=?, room_title=?, "
            "claude_session_id=?, updated_at=? WHERE id=?",
            (matrix_room_id, room_title, claude_session_id, _now(), conv_id),
        )
        await self.db.commit()

    async def clear_session(self, conv_id: str) -> None:
        """Clear claude_session_id so the next ask_claude job starts fresh."""
        await self.db.execute(
            "UPDATE conversations SET claude_session_id=NULL, updated_at=? "
            "WHERE id=?",
            (_now(), conv_id),
        )
        await self.db.commit()

    async def touch_conversation(self, conv_id: str) -> None:
        """Bump updated_at and clear cleanup_warned_at (resets inactivity clock)."""
        await self.db.execute(
            "UPDATE conversations SET updated_at=?, cleanup_warned_at=NULL "
            "WHERE id=?",
            (_now(), conv_id),
        )
        await self.db.commit()

    # --- Model selection (ADR-0051) ---

    async def set_conversation_model(self, conv_id: str, model: str) -> None:
        """Room-scoped !model: switch THIS room's model in place."""
        await self.db.execute(
            "UPDATE conversations SET model=?, updated_at=? WHERE id=?",
            (model, _now(), conv_id),
        )
        await self.db.commit()

    async def get_spawn_model(self, vault_id: str) -> str:
        """The orchestrator room's sticky spawn default — the model stamped
        onto each NEWLY spawned workspace of this vault. "fable" until the
        first !model command (the historical floating default). Lives in the
        worker_state KV so it survives restarts without a schema change."""
        value = await self.get_worker_state(f"spawn_model:{vault_id}")
        return value or "fable"

    async def set_spawn_model(self, vault_id: str, model: str) -> None:
        await self.set_worker_state(f"spawn_model:{vault_id}", model)

    # --- Answers read aloud (ADR-0087) ---

    async def set_conversation_tts(self, conv_id: str, on: bool) -> None:
        """Room-scoped !tts: read THIS room's answers aloud, or stop."""
        await self.db.execute(
            "UPDATE conversations SET tts=?, updated_at=? WHERE id=?",
            (int(on), _now(), conv_id),
        )
        await self.db.commit()

    async def get_spawn_tts(self, vault_id: str) -> bool:
        """The orchestrator room's sticky spawn default for reading answers aloud —
        the spawn_model shape, in the same worker_state KV. Off until the first !tts."""
        return await self.get_worker_state(f"spawn_tts:{vault_id}") == "on"

    async def set_spawn_tts(self, vault_id: str, on: bool) -> None:
        await self.set_worker_state(f"spawn_tts:{vault_id}", "on" if on else "off")

    # --- The model that reads answers aloud, per language (ADR-0087 as amended 2026-11-06) ---

    async def set_conversation_tts_model(self, conv_id: str, language: str, model: str) -> None:
        """Room-scoped !tts-eng / !tts-ger: the model that reads THIS room's answers in
        `language` ("en" or "de")."""
        await self.db.execute(
            f"UPDATE conversations SET {_TTS_MODEL_COLUMN[language]}=?, updated_at=? WHERE id=?",
            (model, _now(), conv_id),
        )
        await self.db.commit()

    async def get_spawn_tts_model(self, vault_id: str, language: str) -> str:
        """The orchestrator room's sticky spawn default for the model that reads `language` —
        the spawn_model shape, in the same worker_state KV. The default model until the first
        !tts-eng / !tts-ger in that main room."""
        value = await self.get_worker_state(_spawn_tts_model_key(vault_id, language))
        return value or DEFAULT_MODEL

    async def set_spawn_tts_model(self, vault_id: str, language: str, model: str) -> None:
        await self.set_worker_state(_spawn_tts_model_key(vault_id, language), model)

    # --- Cleanup ---

    async def delete_conversation_cascade(self, conv_id: str) -> None:
        """Hard-delete a conversation, its messages, and its jobs."""
        await self.db.execute(
            "DELETE FROM jobs WHERE conversation_id=?", (conv_id,)
        )
        await self.db.execute(
            "DELETE FROM messages WHERE conversation_id=?", (conv_id,)
        )
        await self.db.execute(
            "DELETE FROM conversations WHERE id=?", (conv_id,)
        )
        await self.db.commit()

    async def get_stale_rooms(
        self, stale_days: int = 30, warn_days: int = 23
    ) -> tuple[list[Conversation], list[Conversation]]:
        """Find rooms needing warnings and rooms needing deletion.
        Returns (to_warn, to_delete)."""
        from datetime import timedelta
        now = datetime.now(timezone.utc)
        warn_cutoff = (now - timedelta(days=warn_days)).isoformat()
        delete_cutoff = (now - timedelta(days=stale_days)).isoformat()

        warn_rows = await self.db.execute_fetchall(
            "SELECT * FROM conversations WHERE status='active' "
            "AND matrix_room_id IS NOT NULL "
            "AND updated_at < ? AND cleanup_warned_at IS NULL",
            (warn_cutoff,),
        )
        delete_rows = await self.db.execute_fetchall(
            "SELECT * FROM conversations WHERE status='active' "
            "AND matrix_room_id IS NOT NULL AND updated_at < ?",
            (delete_cutoff,),
        )
        return (
            [_row_to_conversation(r) for r in warn_rows],
            [_row_to_conversation(r) for r in delete_rows],
        )

    async def mark_cleanup_warned(self, conv_id: str) -> None:
        """Record that the cleanup warning was sent."""
        await self.db.execute(
            "UPDATE conversations SET cleanup_warned_at=? WHERE id=?",
            (_now(), conv_id),
        )
        await self.db.commit()

    # --- Messages ---

    async def create_message(
        self,
        conversation_id: str,
        role: str,
        content_text: str | None = None,
        audio_path: str | None = None,
        transcription: str | None = None,
        vault_context: list | None = None,
        vault_changes: list | None = None,
        matrix_event_id: str | None = None,
        vault_id: str = "daily",
    ) -> Message:
        msg = Message(
            id=_uuid(),
            conversation_id=conversation_id,
            role=role,
            content_text=content_text,
            timestamp=_now(),
            audio_path=audio_path,
            transcription=transcription,
            vault_context=json.dumps(vault_context) if vault_context else None,
            vault_changes=json.dumps(vault_changes) if vault_changes else None,
            matrix_event_id=matrix_event_id,
            vault_id=vault_id,
        )
        await self.db.execute(
            "INSERT INTO messages "
            "(id, conversation_id, role, content_text, audio_path, transcription, "
            "tts_audio_path, vault_context, vault_changes, timestamp, matrix_event_id, "
            "vault_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                msg.id, msg.conversation_id, msg.role, msg.content_text,
                msg.audio_path, msg.transcription, msg.tts_audio_path,
                msg.vault_context, msg.vault_changes, msg.timestamp,
                msg.matrix_event_id, msg.vault_id,
            ),
        )
        await self.db.commit()
        return msg

    async def get_conversation_messages(
        self, conversation_id: str, limit: int = 20
    ) -> list[Message]:
        rows = await self.db.execute_fetchall(
            "SELECT * FROM messages WHERE conversation_id=? "
            "ORDER BY timestamp DESC LIMIT ?",
            (conversation_id, limit),
        )
        # Return in chronological order
        return [_row_to_message(r) for r in reversed(rows)]

    # --- Jobs ---

    async def create_job(
        self,
        conversation_id: str,
        job_type: str,
        payload: dict,
        message_id: str | None = None,
        vault_id: str = "daily",
    ) -> Job:
        job = Job(
            id=_uuid(),
            conversation_id=conversation_id,
            type=job_type,
            status="pending",
            payload=json.dumps(payload),
            created_at=_now(),
            message_id=message_id,
            vault_id=vault_id,
        )
        await self.db.execute(
            "INSERT INTO jobs "
            "(id, conversation_id, message_id, type, status, payload, created_at, "
            "vault_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (job.id, job.conversation_id, job.message_id, job.type,
             job.status, job.payload, job.created_at, job.vault_id),
        )
        await self.db.commit()
        return job

    async def get_pending_job(
        self,
        types: list[str] | None = None,
        vaults: list[str] | None = None,
        not_vaults: list[str] | None = None,
        repositories: dict[str, str] | None = None,
    ) -> Job | None:
        """Oldest pending job, optionally restricted to the given job types.

        Each worker lane polls with its own type set (ADR-0055), so the
        transcription lane drains FIFO among its own jobs instead of queueing
        behind a multi-hour claude-lane job. No filter = the global FIFO.

        The claude lane's loops split it by vault (ADR-0095 §7): the boxed rooms'
        loops ask for `vaults`, the container's loop for every other (`not_vaults`;
        an empty `vaults` matches nothing). `repositories` — each vault's repository
        (VaultProfile.repository) — passes over a job whose repository has a job of
        these same types running: one run at a time per repository, whichever profile
        writes it, so a run starts from what the one before it wrote. Its own
        conversation's and its own vault's count whatever the map says, and a speech
        job is another lane's and holds nothing here. The check and the pick are one
        statement, so a claim landing between them cannot let a second run of one
        repository through; and ties go by the row's order, so two loops asking at once
        are offered the same job, not two of one repository.
        """
        where = ["j.status='pending'"]
        args: list = []
        head = ""
        if repositories:
            # the map as a table the statement reads (dict order: one row per vault)
            head = ("WITH repo(vault_id, repository) AS (VALUES "
                    + ", ".join("(?, ?)" for _ in repositories) + ") ")
            for vault_id, repository in repositories.items():
                args += [vault_id, repository]
        if types:
            where.append(f"j.type IN ({','.join('?' * len(types))})")
            args += types
        if vaults is not None:
            if not vaults:
                return None
            where.append(f"j.vault_id IN ({','.join('?' * len(vaults))})")
            args += vaults
        if not_vaults:
            where.append(f"j.vault_id NOT IN ({','.join('?' * len(not_vaults))})")
            args += not_vaults
        if repositories is not None:
            same = "p.conversation_id=j.conversation_id OR p.vault_id=j.vault_id"
            if repositories:
                same += (" OR p.vault_id IN (SELECT b.vault_id FROM repo a JOIN repo b "
                         "ON a.repository=b.repository WHERE a.vault_id=j.vault_id)")
            busy = f"SELECT 1 FROM jobs p WHERE p.status='processing' AND ({same})"
            if types:
                busy += f" AND p.type IN ({','.join('?' * len(types))})"
                args += types
            where.append(f"NOT EXISTS ({busy})")
        rows = await self.db.execute_fetchall(
            f"{head}SELECT j.* FROM jobs j WHERE {' AND '.join(where)} "
            "ORDER BY j.created_at ASC, j.rowid ASC LIMIT 1",
            tuple(args),
        )
        return _row_to_job(rows[0]) if rows else None

    async def get_jobs(self, status: str, types: list[str] | None = None) -> list[Job]:
        """Every job in `status`, of `types` when given, oldest first."""
        sql = "SELECT * FROM jobs WHERE status=?"
        args: list = [status]
        if types:
            sql += f" AND type IN ({','.join('?' * len(types))})"
            args += types
        rows = await self.db.execute_fetchall(sql + " ORDER BY created_at ASC, rowid ASC", tuple(args))
        return [_row_to_job(r) for r in rows]

    async def mark_waiting_told(self, job_id: str, event_id: str | None) -> None:
        """A held message's room was told what it waits behind (bot/waiting.py): the line's event,
        in the job's payload beside its ⏳ ack, for the answer to take away with it. "" when the
        line could not be sent — told all the same, once."""
        await self.db.execute(
            "UPDATE jobs SET payload=json_set(payload, '$.wait_event_id', ?) WHERE id=?",
            (event_id or "", job_id),
        )
        await self.db.commit()

    async def get_last_turn_result(self, conversation_id: str) -> dict | None:
        """The result of a conversation's last finished turn — its newest ask_claude job that is
        done or failed (a failed one has none) — or None."""
        rows = await self.db.execute_fetchall(
            "SELECT result FROM jobs WHERE conversation_id=? AND type='ask_claude' "
            "AND status IN ('done', 'failed') ORDER BY completed_at DESC, rowid DESC LIMIT 1",
            (conversation_id,),
        )
        if not rows or not rows[0]["result"]:
            return None
        try:
            result = json.loads(rows[0]["result"])
        except ValueError:
            return None
        return result if isinstance(result, dict) else None

    async def claim_job(self, job_id: str) -> bool:
        cursor = await self.db.execute(
            "UPDATE jobs SET status='processing', picked_up_at=? "
            "WHERE id=? AND status='pending'",
            (_now(), job_id),
        )
        await self.db.commit()
        return cursor.rowcount == 1

    async def complete_job(self, job_id: str, result: dict) -> bool:
        cursor = await self.db.execute(
            "UPDATE jobs SET status='done', result=?, completed_at=? "
            "WHERE id=? AND status='processing'",
            (json.dumps(result), _now(), job_id),
        )
        await self.db.commit()
        return cursor.rowcount == 1

    async def fail_job(self, job_id: str, error: str) -> bool:
        cursor = await self.db.execute(
            "UPDATE jobs SET status='failed', error=?, completed_at=? "
            "WHERE id=? AND status='processing'",
            (error, _now(), job_id),
        )
        await self.db.commit()
        return cursor.rowcount == 1

    async def reap_stale_processing_jobs(
        self, max_retries: int, no_retry_types: frozenset[str] = frozenset()
    ) -> tuple[list[Job], list[Job]]:
        """Recover jobs stuck in 'processing' state from a previous worker run.

        Called once at bee1 backend startup (from main.lifespan), before
        the bot starts sending messages. For each row with status='processing':
          - If its type is in `no_retry_types`: mark failed at once, never
            requeued, whatever its retry_count. A boxed chat answer (ask_claude)
            caught by a landing is not run again (Daniel 2026-10-03, 2026-11-08;
            ADR-0095 §7): since the cutover its run is in a box the worker's death
            does not kill, so the run is already gone, and re-running it spends the
            subscription a second time on an answer Daniel resends himself
            ([[obsidianai-landing-reruns-boxed-answer]]).
          - Else if retry_count < max_retries: increment retry_count, reset
            status to 'pending', clear picked_up_at. Returned in the first
            list so the worker's polling loop will pick it up again.
          - Else: mark status='failed' with a clear error message and
            set completed_at. A failed job is returned in the second list so the
            bot drainer can post a "please resend" notification in the job's own
            Matrix room.

        Note on the audio file lifecycle: when a transcribe job hits the
        retry cap and is marked failed, its `.ogg` at /data/audio/<uuid>.ogg
        is NOT cleaned up by this method. Audio orphaning at the retry cap
        is an explicit non-goal of this fix — same behavior as the existing
        fail_job path.

        The caller is responsible for all logging and notifications. This
        method only mutates rows and returns the changes.
        """
        rows = await self.db.execute_fetchall(
            "SELECT * FROM jobs WHERE status='processing' ORDER BY created_at ASC"
        )
        requeued: list[Job] = []
        failed: list[Job] = []
        for row in rows:
            job = _row_to_job(row)
            if job.type not in no_retry_types and job.retry_count < max_retries:
                await self.db.execute(
                    "UPDATE jobs SET status='pending', "
                    "retry_count=retry_count+1, picked_up_at=NULL "
                    "WHERE id=?",
                    (job.id,),
                )
                job.status = "pending"
                job.retry_count += 1
                job.picked_up_at = None
                requeued.append(job)
            else:
                if job.type in no_retry_types:
                    error_msg = (
                        "the assistant was restarted before this answer finished; "
                        "it is not run again — send the message to try again"
                    )
                else:
                    error_msg = (
                        f"worker restarted mid-job after {job.retry_count} "
                        f"auto-retries; resend to try again"
                    )
                completed_at = _now()
                await self.db.execute(
                    "UPDATE jobs SET status='failed', error=?, completed_at=? "
                    "WHERE id=?",
                    (error_msg, completed_at, job.id),
                )
                job.status = "failed"
                job.error = error_msg
                job.completed_at = completed_at
                failed.append(job)
        await self.db.commit()
        return requeued, failed

    async def get_job(self, job_id: str) -> Job | None:
        rows = await self.db.execute_fetchall(
            "SELECT * FROM jobs WHERE id=?", (job_id,)
        )
        return _row_to_job(rows[0]) if rows else None

    async def count_pending_jobs(self, vault_id: str | None = None) -> int:
        if vault_id is None:
            rows = await self.db.execute_fetchall(
                "SELECT COUNT(*) as cnt FROM jobs WHERE status='pending'"
            )
        else:
            rows = await self.db.execute_fetchall(
                "SELECT COUNT(*) as cnt FROM jobs WHERE status='pending' AND vault_id=?",
                (vault_id,),
            )
        return rows[0]["cnt"]

    # --- Worker state ---

    async def set_worker_state(self, key: str, value: str) -> None:
        await self.db.execute(
            "INSERT INTO worker_state (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        await self.db.commit()

    async def get_worker_state(self, key: str) -> str | None:
        rows = await self.db.execute_fetchall(
            "SELECT value FROM worker_state WHERE key=?", (key,)
        )
        return rows[0]["value"] if rows else None

    async def is_worker_online(self, timeout: int = 60) -> bool:
        last_hb = await self.get_worker_state("last_heartbeat_at")
        if not last_hb:
            return False
        last_dt = datetime.fromisoformat(last_hb)
        now_dt = datetime.now(timezone.utc)
        return (now_dt - last_dt).total_seconds() < timeout

    # --- Vault index ---

    async def vault_index_clear(self, vault_id: str | None = None) -> None:
        """Clear FTS5 vault index. If vault_id is None, clears all vaults
        (legacy behavior). If a vault_id is given, only that vault's rows
        are removed."""
        if vault_id is None:
            await self.db.execute("DELETE FROM vault_index")
        else:
            await self.db.execute(
                "DELETE FROM vault_index WHERE vault_id=?", (vault_id,)
            )
        await self.db.commit()

    async def vault_index_add(
        self,
        path: str,
        title: str,
        content: str,
        tags: str,
        vault_id: str = "daily",
    ) -> None:
        await self.db.execute(
            "INSERT INTO vault_index (vault_id, path, title, content, tags) "
            "VALUES (?, ?, ?, ?, ?)",
            (vault_id, path, title, content, tags),
        )

    async def vault_index_commit(self) -> None:
        await self.db.commit()

    async def vault_search(
        self, query: str, limit: int = 10, vault_id: str | None = None
    ) -> list[dict]:
        """FTS5 search across the vault index.

        If vault_id is None, searches across all vaults (legacy behavior).
        If a vault_id is given, results are scoped to that vault only.
        """
        # Sanitize: keep only alphanumeric words, skip FTS5 operators
        fts5_operators = {"AND", "OR", "NOT", "NEAR"}
        words = []
        for word in query.split():
            cleaned = "".join(c for c in word if c.isalnum())
            if cleaned and cleaned.upper() not in fts5_operators:
                words.append(cleaned)
        if not words:
            return []
        fts_query = " OR ".join(words)
        if vault_id is None:
            rows = await self.db.execute_fetchall(
                "SELECT path, title, "
                "snippet(vault_index, 2, '>>>', '<<<', '...', 32) as snippet, "
                "rank FROM vault_index WHERE vault_index MATCH ? "
                "ORDER BY rank LIMIT ?",
                (fts_query, limit),
            )
        else:
            rows = await self.db.execute_fetchall(
                "SELECT path, title, "
                "snippet(vault_index, 2, '>>>', '<<<', '...', 32) as snippet, "
                "rank FROM vault_index WHERE vault_index MATCH ? AND vault_id=? "
                "ORDER BY rank LIMIT ?",
                (fts_query, vault_id, limit),
            )
        return [dict(r) for r in rows]


# --- Helpers ---

def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _spawn_tts_model_key(vault_id: str, language: str) -> str:
    """worker_state's key for a main room's spawn default of the model reading `language` —
    the rooms' two languages alone, so a typo never writes a key nothing reads."""
    if language not in _TTS_MODEL_COLUMN:
        raise KeyError(f"no speech model setting for language {language!r}")
    return f"spawn_tts_model_{language}:{vault_id}"


def _row_to_conversation(row: aiosqlite.Row) -> Conversation:
    return Conversation(
        id=row["id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        status=row["status"],
        matrix_thread_id=row["matrix_thread_id"],
        vault_id=row["vault_id"],
        matrix_room_id=row["matrix_room_id"],
        claude_session_id=row["claude_session_id"],
        room_title=row["room_title"],
        cleanup_warned_at=row["cleanup_warned_at"],
        model=row["model"],
        tts=bool(row["tts"]),
        tts_model_en=row["tts_model_en"],
        tts_model_de=row["tts_model_de"],
    )


def _row_to_message(row: aiosqlite.Row) -> Message:
    return Message(
        id=row["id"],
        conversation_id=row["conversation_id"],
        role=row["role"],
        content_text=row["content_text"],
        timestamp=row["timestamp"],
        audio_path=row["audio_path"],
        transcription=row["transcription"],
        tts_audio_path=row["tts_audio_path"],
        vault_context=row["vault_context"],
        vault_changes=row["vault_changes"],
        matrix_event_id=row["matrix_event_id"],
        vault_id=row["vault_id"],
    )


def _row_to_job(row: aiosqlite.Row) -> Job:
    return Job(
        id=row["id"],
        conversation_id=row["conversation_id"],
        type=row["type"],
        status=row["status"],
        payload=row["payload"],
        created_at=row["created_at"],
        message_id=row["message_id"],
        result=row["result"],
        error=row["error"],
        picked_up_at=row["picked_up_at"],
        completed_at=row["completed_at"],
        vault_id=row["vault_id"],
        retry_count=row["retry_count"],
    )
