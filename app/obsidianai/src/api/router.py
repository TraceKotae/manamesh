import json
import logging
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse

from api.schemas import (
    ConversationResponse,
    HealthResponse,
    JobAnswerRequest,
    JobCompleteRequest,
    JobFailRequest,
    JobResponse,
    MessageCreate,
    MessageResponse,
    NotifyAudioRequest,
    NotifyRequest,
    RecordingJobCreate,
    RecordingJobResult,
    VaultSearchResult,
)
from bot.help import render_help
from note_links import page_url, space_url
from vault_profiles import get_profile_by_id

logger = logging.getLogger(__name__)

router = APIRouter()
# The one route the mesh reaches (main.create_probe_app); the backend serves it too, on loopback.
health_router = APIRouter()

# Recording job types (ADR-0038/0046). These run headless (no Matrix
# conversation): the scanner enqueues them via POST /jobs/recording and they
# complete silently (the briefing handlers do their own room delivery).
_RECORDING_JOB_TYPES = {
    "recording_notes", "recording_analysis", "recording_meeting",
    "email_digest", "briefing_assemble",
}

# The volume the worker and the backend share inside the container: the only place a job
# may hand the backend a file to post (the briefing's audio, an answer read aloud).
_SHARED_DATA = "/data/"

# Under an answer posted while its run stays open (ADR-0095 §7): a command the agent left running holds
# the run, and the rest of it comes with the job's end.
_HELD_NOTE = ("\u23f3 A command it started is still running. The rest of this run's answer, and what "
              "it wrote, come when it ends.")


def _db(request: Request):
    return request.app.state.db


def _bot(request: Request):
    return request.app.state.bot


def _vault_profiles(request: Request):
    """Returns the configured vault profiles list, or [] if the app
    state doesn't have one (test fixtures that don't bother)."""
    return getattr(request.app.state, "vault_profiles", []) or []


def _room_for_vault(request: Request, vault_id: str) -> str | None:
    """Resolve the orchestrator room ID for a vault."""
    profiles = _vault_profiles(request)
    profile = get_profile_by_id(profiles, vault_id)
    return profile.matrix_room_id if profile else None


async def _room_for_job(request: Request, job) -> str | None:
    """Resolve the Matrix room to send a response to.

    For jobs with a conversation that has a matrix_room_id (ephemeral
    room), use that. Otherwise fall back to the profile's orchestrator
    room.
    """
    db = _db(request)
    conv = await db.get_conversation(job.conversation_id)
    if conv and conv.matrix_room_id:
        return conv.matrix_room_id
    return _room_for_vault(request, job.vault_id)


async def _safe_redact(bot, event_id: str | None, room_id: str | None) -> None:
    """Redact a Matrix message, swallowing errors. No-op if any arg is None."""
    if not bot or not event_id or not room_id:
        return
    try:
        await bot.redact_message(event_id, room_id)
    except Exception:
        logger.warning("Failed to redact ack message %s", event_id)


async def _redact_waiting_line(bot, job, room_id: str | None) -> None:
    """The line that told a room its message waited behind another conversation's run
    (bot/waiting.py) goes with the ⏳ when the answer comes (Daniel, 2026-10-29: "I actually
    think we can remove them however once we get an answer? similar how the ack emojis are
    handled.")."""
    await _safe_redact(bot, json.loads(job.payload).get("wait_event_id"), room_id)


# --- Jobs ---


@router.get("/jobs/pending")
async def get_pending_job(
    request: Request,
    types: str | None = None,
    vaults: str | None = None,
    not_vaults: str | None = None,
    free_repositories: bool = False,
) -> JobResponse | None:
    """Oldest pending job. `types` (comma-separated) restricts the claim to
    one worker lane's job types (ADR-0055); omitted keeps the global FIFO.
    `vaults` / `not_vaults` (comma-separated) split the claude lane between the
    boxed rooms' loops and the container's, and `free_repositories` passes over a
    job whose repository has a run of the lane open — each vault's repository read
    from the profiles here (ADR-0095 §7; Database.get_pending_job)."""
    def _list(raw: str | None) -> list[str] | None:
        return [v for v in raw.split(",") if v] if raw is not None else None

    type_list = [t for t in types.split(",") if t] if types else None
    repositories = ({p.id: p.repository for p in _vault_profiles(request)}
                    if free_repositories else None)
    job = await _db(request).get_pending_job(
        type_list, vaults=_list(vaults), not_vaults=_list(not_vaults),
        repositories=repositories,
    )
    if job is None:
        return Response(status_code=204)
    return _job_to_response(job)


@router.post("/jobs/{job_id}/claim")
async def claim_job(job_id: str, request: Request) -> dict:
    job = await _db(request).get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    success = await _db(request).claim_job(job_id)
    if not success:
        raise HTTPException(status_code=409, detail="Job already claimed")
    return {"claimed": True}


@router.post("/jobs/{job_id}/complete")
async def complete_job(
    job_id: str, body: JobCompleteRequest, request: Request
) -> dict:
    db = _db(request)
    job = await db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    success = await db.complete_job(job_id, body.result)
    if not success:
        raise HTTPException(status_code=409, detail="Job not in processing state")

    bot = _bot(request)
    ack_event_id = json.loads(job.payload).get("ack_event_id")

    if job.type == "create_room":
        await _complete_create_room(job, body, request, db, bot, ack_event_id)
    elif job.type == "transcribe":
        await _complete_transcribe(job, body, request, db, bot, ack_event_id)
    elif job.type in _RECORDING_JOB_TYPES:
        _complete_recording(job, body)
    elif job.type == "speak_reply":
        await _complete_speak_reply(job, body, request, bot)
    else:
        await _complete_ask_claude(job, body, request, db, bot, ack_event_id)

    return {"completed": True}


def _complete_recording(job, body) -> None:
    """Recording jobs complete SILENTLY — the campaign vaults are headless
    (no Matrix room) and the published site updating is the user-facing signal.
    The change manifest is the agent's commit. Just log."""
    result = body.result or {}
    changes = result.get("changes") or []
    logger.info(
        "Recording job %s (%s) complete for vault %s: status=%s, %d change(s)",
        job.id, job.type, job.vault_id, result.get("status"), len(changes),
    )


async def _complete_create_room(job, body, request, db, bot, ack_event_id) -> None:
    """Handle completion of a create_room job: create the Matrix room and chain
    a follow-up ask_claude job."""
    orchestrator_room = _room_for_vault(request, job.vault_id)

    if body.result.get("rejected"):
        await _safe_redact(bot, ack_event_id, orchestrator_room)
        if bot and orchestrator_room:
            await bot.send_message(
                "I couldn't make out what you said. Could you try again?",
                orchestrator_room,
            )
        return

    title = body.result.get("title", "Untitled")
    context = body.result.get("context", "")
    sender = body.result.get("sender")
    mode = body.result.get("mode")
    attachments = body.result.get("attachments")

    if not bot or not sender:
        return

    # Room naming: {display_name} -- #{n} -- {title}
    active_count = await db.count_active_rooms_for_vault(job.vault_id)
    profile = get_profile_by_id(_vault_profiles(request), job.vault_id)
    display_name = profile.display_name if profile else job.vault_id
    room_name = f"{display_name} \u2014 #{active_count + 1} \u2014 {title}"

    ephemeral_room_id = await bot.create_ephemeral_room(
        profile, room_name, sender,
    )
    if ephemeral_room_id is None:
        await _safe_redact(bot, ack_event_id, orchestrator_room)
        if orchestrator_room:
            await bot.send_message(
                "Sorry, I couldn't create the workspace room.",
                orchestrator_room,
            )
        return

    session_id = str(uuid.uuid4())
    await db.update_conversation_room(
        job.conversation_id, ephemeral_room_id, title, session_id,
    )
    bot.register_ephemeral_room(ephemeral_room_id, job.vault_id)

    await _safe_redact(bot, ack_event_id, orchestrator_room)

    if orchestrator_room:
        await bot.send_message(
            f"Workspace created: **{title}**", orchestrator_room,
        )

    # The room's first message is its command list (bot/help.py). Best-effort: a failed
    # send costs the list, never the workspace or the answer chained below.
    try:
        await bot.send_message(
            render_help(is_orchestrator=False), ephemeral_room_id,
        )
    except Exception:
        logger.warning("Failed to send the command list to %s", ephemeral_room_id)

    # Display voice transcription in the new ephemeral room
    display_text = body.result.get("display_transcription")
    if display_text:
        try:
            await bot.send_message(
                f'\U0001f3a4 *"{display_text}"*', ephemeral_room_id,
            )
        except Exception:
            logger.warning("Failed to send transcription display")

    # Create follow-up ask_claude job
    followup_payload = {"text": context}
    if mode:
        followup_payload["mode"] = mode
    if attachments:
        followup_payload["attachments"] = attachments
    ack_event_id_2 = await bot.send_message("\u23f3", ephemeral_room_id)
    followup_payload["ack_event_id"] = ack_event_id_2

    await db.create_job(
        conversation_id=job.conversation_id,
        job_type="ask_claude",
        payload=followup_payload,
        message_id=job.message_id,
        vault_id=job.vault_id,
    )


async def _complete_transcribe(job, body, request, db, bot, ack_event_id) -> None:
    """Handle completion of a transcribe job: display transcription and chain
    a follow-up ask_claude job."""
    room_id = await _room_for_job(request, job)

    if body.result.get("rejected"):
        await _safe_redact(bot, ack_event_id, room_id)
        if bot:
            await bot.send_message(
                "I couldn't make out what you said. Could you try again?",
                room_id,
            )
        return

    if not body.result.get("transcription"):
        return

    # Display the transcription in the room
    display_text = body.result.get(
        "display_transcription", body.result["transcription"]
    )
    if bot:
        try:
            await bot.send_message(
                f'\U0001f3a4 *"{display_text}"*', room_id,
            )
        except Exception:
            logger.warning("Failed to send transcription display")

    followup_payload = {"text": body.result["transcription"]}
    if ack_event_id:
        followup_payload["ack_event_id"] = ack_event_id
    await db.create_job(
        conversation_id=job.conversation_id,
        job_type="ask_claude",
        payload=followup_payload,
        message_id=job.message_id,
        vault_id=job.vault_id,
    )


async def _complete_ask_claude(job, body, request, db, bot, ack_event_id) -> None:
    """Handle completion of an ask_claude job: store message, format response,
    send to Matrix."""
    room_id = await _room_for_job(request, job)
    await _safe_redact(bot, ack_event_id, room_id)
    await _redact_waiting_line(bot, job, room_id)

    response_text = body.result.get("response_text", "")
    vault_changes = body.result.get("vault_changes")
    vault_context = body.result.get("vault_context_used")

    if not response_text:
        return

    assistant_msg = await db.create_message(
        conversation_id=job.conversation_id,
        role="assistant",
        content_text=response_text,
        vault_changes=vault_changes,
        vault_context=vault_context,
        vault_id=job.vault_id,
    )

    message = _format_ask_claude_message(
        response_text, body.result, request, job.vault_id
    )

    if bot:
        try:
            await bot.send_message(message, room_id)
        except Exception:
            logger.exception("Failed to send Matrix message for job %s", job.id)

    # ADR-0087: a room whose answers are read aloud gets a speech job behind the text. It
    # runs in the speech lane, so it never delays the next answer; the footers stay text.
    #
    # The job carries the message that STARTED the chain, as transcribe, create_room and this
    # answer's own job do — not the assistant message it reads. That id is the chain's identity:
    # the wall keys a message's strip on it, so the speech walks on as that strip's last station
    # instead of spawning a strip of its own ([[hub-oai-speak-stage]], hosts/msa2/hoststats).
    #
    # `changed` is how many files the run changed: the footers that name them are never read,
    # and the speech ends on that count in one sentence ([[obsidianai-spoken-answers]]).
    await _queue_speech(db, job, response_text, len(vault_changes or []))


async def _queue_speech(db, job, text: str, changed: int) -> None:
    """A speech job behind an answer, in a room whose answers are read aloud (ADR-0087). It
    carries the model the room reads each language with (!tts-eng / !tts-ger, the amendment of
    2026-11-06), as the room had them when the answer was posted: the language is told only once
    the worker has the text it will speak."""
    conv = await db.get_conversation(job.conversation_id)
    if conv is not None and conv.tts:
        await db.create_job(
            conversation_id=job.conversation_id,
            job_type="speak_reply",
            payload={"text": text, "changed": changed, "models": conv.tts_models()},
            message_id=job.message_id,
            vault_id=job.vault_id,
        )


async def _complete_speak_reply(job, body, request, bot) -> None:
    """Post an answer read aloud (ADR-0087) into its room as a voice message, then delete
    the file the worker dropped for it. A result without audio (nothing speakable) posts
    nothing; a failed post is logged, like a failed text post. When the listening version
    could not be written, the answer was read as written, and one line under the voice
    message says so — a line of text, because a voice message's own caption is its `body`,
    which a client's player need not show."""
    result = body.result or {}
    audio_path = result.get("audio_path")
    if not audio_path:
        logger.info("speak_reply %s posted nothing: %s", job.id, result.get("skipped"))
        return
    path = os.path.realpath(audio_path)
    if not path.startswith(_SHARED_DATA):
        logger.error("speak_reply %s: audio outside %s refused: %s", job.id, _SHARED_DATA, path)
        return
    try:
        room_id = await _room_for_job(request, job)
        if bot and room_id:
            sent = await bot.send_audio(path, room_id, "\U0001f50a The answer above, read aloud")
            if not sent:
                logger.error("speak_reply %s: the voice message was not posted", job.id)
            elif result.get("listening_error"):
                await bot.send_message(
                    "\U0001f508 Read as written: the listening version failed — "
                    f"{_excerpt(result['listening_error'])}", room_id)
    except Exception:
        logger.exception("speak_reply %s: posting the voice message failed", job.id)
    finally:
        try:
            os.remove(path)
        except OSError:
            logger.warning("speak_reply %s: could not delete %s", job.id, path)


def _format_ask_claude_message(
    response_text: str, result: dict, request: Request, vault_id: str
) -> str:
    """Format the Matrix message for an ask_claude response, including
    vault change footers, fetched URL footers, and plan approval prompts."""
    message = response_text
    vault_changes = result.get("vault_changes")

    if vault_changes:
        quartz_url_prefix = space = ""
        settings = request.app.state.settings
        if settings.quartz_base_url and vault_id:
            profile = get_profile_by_id(_vault_profiles(request), vault_id)
            if profile:
                quartz_url_prefix = profile.site_url(settings.quartz_base_url)
                space = profile.space_url(settings.silverbullet_spaces)

        message += "\n\n"
        for change in vault_changes:
            action = change.get("action", "modified")
            path = change.get("path", "")
            if change.get("outside_vault"):
                # Written beside the vault (the clone root — publish stub, theme,
                # queues), never published: say so instead of linking a page that
                # does not exist.
                message += (
                    f"\u26a0\ufe0f {action.title()} outside the vault "
                    f"(not published): {path}\n"
                )
                continue
            icon = {"create": "\U0001f4dd", "modify": "\u270f\ufe0f"}.get(
                action, "\U0001f4c1"
            )
            name = path.rsplit("/", 1)[-1].replace(".md", "") if path else ""
            message += f"{icon} {action.title()}: [[{name}]]\n"
            message += f"\U0001f4c1 Location: {path}\n"
            if (
                quartz_url_prefix
                and path.endswith(".md")
                and action != "delete"
            ):
                # The page's own address, not the path: the site lowercases it and
                # writes a dash for every space (note_links.py). Behind it, where the
                # vault has a SilverBullet space, the note's page there — as an answer's
                # own links have it.
                edit = space_url(space, path) if space else None
                message += (f"\U0001f517 [{path[:-3]}]({page_url(quartz_url_prefix, path)})"
                            + (f" ([edit]({edit}))" if edit else "") + "\n")

    fetched_urls = result.get("fetched_urls")
    if fetched_urls:
        if not vault_changes:
            message += "\n"
        for item in fetched_urls:
            # Squid's line as {url, refused}, or {unread} when its log could not be read; a string
            # was a line of safe-curl's log, from a run in the container before the cutover.
            if isinstance(item, dict):
                if item.get("unread"):
                    message += "\U0001f310 Fetched: unread — squid's log could not be read\n"
                elif item.get("refused"):
                    message += f"\u26d4 Refused: `{item.get('url')}`\n"
                else:
                    message += f"\U0001f310 Fetched: `{item.get('url')}`\n"
            else:
                message += f"\U0001f310 Fetched: `{item}`\n"

    if result.get("plan_file"):
        message += (
            "\n---\n*Reply \"do it\" to execute this plan, "
            "or describe changes you'd like.*"
        )

    # ADR-0051: every reply in a Fable room carries the scoped Fable week %
    # (the number the 95% forced-fallback gates on). The worker supplies the
    # facts (fable_room / fable_forced / fable_week_pct); this stays the one
    # place reply presentation lives. An opus room gets no footer.
    if result.get("fable_room"):
        pct = result.get("fable_week_pct")
        pct_str = f"{pct:.0f}%" if isinstance(pct, (int, float)) else "unknown"
        if result.get("fable_forced"):
            message += (
                f"\n\n⚡ Fable week: {pct_str} — running on Opus "
                f"until the window resets"
            )
        else:
            message += f"\n\n⚡ Fable week: {pct_str}"

    return message


@router.post("/jobs/{job_id}/fail")
async def fail_job(job_id: str, body: JobFailRequest, request: Request) -> dict:
    db = _db(request)
    job = await db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    success = await db.fail_job(job_id, body.error)
    if not success:
        raise HTTPException(status_code=409, detail="Job not in processing state")

    room_id = await _room_for_job(request, job)
    bot = _bot(request)
    ack_event_id = json.loads(job.payload).get("ack_event_id")
    await _safe_redact(bot, ack_event_id, room_id)
    await _redact_waiting_line(bot, job, room_id)

    # Headless recording jobs have no room (room_id is None): a failure stays in
    # recording-jobs/pending/ and the scanner re-enqueues / escalates, so there
    # is no per-failure Matrix message to send here.
    if bot and room_id:
        if job.type == "speak_reply":
            # The answer's text is already in the room: say only what did not happen.
            text = f"\U0001f507 Couldn't read that answer aloud: {_excerpt(body.error)}"
        else:
            text = f"Sorry, I ran into an error: {body.error}"
        try:
            await bot.send_message(text, room_id)
        except Exception:
            logger.exception("Failed to send failure notification for job %s", job_id)

    return {"failed": True}


@router.post("/jobs/{job_id}/answer")
async def post_answer(job_id: str, body: JobAnswerRequest, request: Request) -> dict:
    """An answer of a run that stays open (ADR-0095 §7): a boxed room's agent answered, and a command it
    left running holds the run for one more turn once it is over — so the worker posts this answer now
    and the rest with the job's end. The room gets it under a line that says so and the ⏳ goes; the
    conversation keeps it, and a room whose answers are read aloud gets it read. `posted` says whether
    the room got it: when it did not, nothing is kept, and the worker sends it with the job's end."""
    db = _db(request)
    job = await db.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.type != "ask_claude" or job.status != "processing":
        raise HTTPException(status_code=409, detail="Not an answer of a run that is still open")
    text = body.text.strip()
    room_id = await _room_for_job(request, job)
    bot = _bot(request)
    if not text or not bot or not room_id:
        return {"posted": False}
    try:
        await bot.send_message(f"{text}\n\n{_HELD_NOTE}", room_id)
    except Exception:
        logger.exception("Failed to send the answer job %s posted while its run stays open", job.id)
        return {"posted": False}
    await _safe_redact(bot, json.loads(job.payload).get("ack_event_id"), room_id)
    await _redact_waiting_line(bot, job, room_id)
    await db.create_message(
        conversation_id=job.conversation_id,
        role="assistant",
        content_text=text,
        vault_id=job.vault_id,
    )
    await _queue_speech(db, job, text, 0)
    return {"posted": True}


@router.post("/jobs/recording")
async def create_recording_job(
    body: RecordingJobCreate, request: Request
) -> RecordingJobResult:
    """Enqueue a recording job for a content vault's pending job-file (the
    ADR-0038 git-as-queue trigger). The worker's scanner calls this once per
    `recording-jobs/pending/*.json` it sees. The backend owns the policy:

      - dedup: if an active (pending|processing) job already exists for this
        job-file, return "exists" (don't double-enqueue);
      - escalation: if it has already FAILED recording_max_attempts times,
        return "escalated" (the scanner then moves the file to failed/ and
        notifies); otherwise
      - create the job against the stable per-vault recording conversation.
    """
    if body.job_type not in _RECORDING_JOB_TYPES:
        raise HTTPException(
            status_code=400, detail=f"not a recording job type: {body.job_type!r}"
        )
    job_file = body.payload.get("job_file")
    if not job_file:
        raise HTTPException(status_code=400, detail="payload.job_file is required")

    db = _db(request)
    counts = await db.count_recording_jobs_by_file(
        body.vault_id, body.job_type, job_file
    )
    if counts["active"] > 0:
        return RecordingJobResult(status="exists", failed_attempts=counts["failed"])

    # Escalation counts failures only since the file's CURRENT landing (the scanner
    # passes `landed_at`, the job-file's last commit): a re-ingested session gets a
    # fresh budget. Measured 2026-09-06 — three failures that were a wedged clone's
    # refused two re-runs forever under the all-time count ([[meetings-retranscribe]]).
    landed_at = body.payload.get("landed_at")
    if isinstance(landed_at, (int, float)) and not isinstance(landed_at, bool):
        since = datetime.fromtimestamp(int(landed_at), tz=timezone.utc).isoformat()
        counts = await db.count_recording_jobs_by_file(
            body.vault_id, body.job_type, job_file, since=since
        )

    max_attempts = request.app.state.settings.recording_max_attempts
    if counts["failed"] >= max_attempts:
        return RecordingJobResult(
            status="escalated", failed_attempts=counts["failed"]
        )

    conv = await db.get_or_create_recording_conversation(body.vault_id)
    job = await db.create_job(
        conversation_id=conv.id,
        job_type=body.job_type,
        payload=body.payload,
        vault_id=body.vault_id,
    )
    logger.info(
        "Enqueued %s job %s for vault %s (%s)",
        body.job_type, job.id, body.vault_id, job_file,
    )
    return RecordingJobResult(
        status="created", job_id=job.id, failed_attempts=counts["failed"]
    )


# --- Conversations ---


@router.get("/conversations/{conv_id}")
async def get_conversation(conv_id: str, request: Request) -> ConversationResponse:
    db = _db(request)
    conv = await db.get_conversation(conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = await db.get_conversation_messages(conv_id)
    last_turn = await db.get_last_turn_result(conv_id) or {}
    parked = last_turn.get("parked")
    return ConversationResponse(
        id=conv.id,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        status=conv.status,
        vault_id=conv.vault_id,
        claude_session_id=conv.claude_session_id,
        model=conv.model,
        last_turn_parked=parked if isinstance(parked, dict) else None,
        messages=[
            MessageResponse(
                id=m.id,
                conversation_id=m.conversation_id,
                role=m.role,
                content_text=m.content_text,
                timestamp=m.timestamp,
                matrix_event_id=m.matrix_event_id,
                vault_id=m.vault_id,
            )
            for m in messages
        ],
    )


# --- Messages ---


@router.post("/messages")
async def create_message(body: MessageCreate, request: Request) -> MessageResponse:
    db = _db(request)
    conv = await db.get_conversation(body.conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    msg = await db.create_message(
        conversation_id=body.conversation_id,
        role=body.role,
        content_text=body.content_text,
        vault_context=body.vault_context,
        vault_changes=body.vault_changes,
        matrix_event_id=body.matrix_event_id,
        vault_id=body.vault_id or conv.vault_id,
    )
    return MessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content_text=msg.content_text,
        timestamp=msg.timestamp,
        matrix_event_id=msg.matrix_event_id,
        vault_id=msg.vault_id,
    )


# --- Vault ---


@router.get("/vault/search")
async def search_vault(
    q: str, request: Request, vault_id: str | None = None
) -> list[VaultSearchResult]:
    """Search the FTS5 vault index. If `vault_id` is omitted the search
    spans all vaults (preserves legacy behavior); if given, results are
    scoped to that vault. The worker passes the active job's vault_id."""
    results = await _db(request).vault_search(q, vault_id=vault_id)
    return [VaultSearchResult(**r) for r in results]


@router.post("/vault/reindex")
async def reindex_vault(
    request: Request, vault_id: str | None = None
) -> dict:
    """Reindex one vault (if `vault_id` given) or all vaults (default)."""
    indexers: dict = getattr(request.app.state, "indexers", None) or {}
    if not indexers:
        raise HTTPException(status_code=503, detail="Indexer not available")

    if vault_id is not None:
        indexer = indexers.get(vault_id)
        if indexer is None:
            raise HTTPException(
                status_code=404, detail=f"Unknown vault_id: {vault_id}"
            )
        targets = [indexer]
    else:
        targets = list(indexers.values())

    try:
        for indexer in targets:
            await indexer.clone_or_pull()
            await indexer.reindex(_db(request))
        return {"reindexed": True, "count": len(targets)}
    except Exception as e:
        logger.exception("Reindex failed")
        raise HTTPException(status_code=500, detail=str(e))


# --- Audio ---


@router.get("/audio/{filename}")
async def get_audio(filename: str, request: Request):
    audio_path = request.app.state.settings.audio_path
    file_path = os.path.join(audio_path, filename)
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="Audio file not found")
    return FileResponse(file_path, media_type="audio/ogg")


@router.post("/audio")
async def upload_audio(request: Request):
    raise HTTPException(status_code=501, detail="Audio upload not implemented yet")


# --- Health ---


@health_router.get("/health")
async def health(request: Request) -> HealthResponse:
    db = _db(request)
    settings = request.app.state.settings
    worker_online = await db.is_worker_online(settings.worker_heartbeat_timeout)
    pending = await db.count_pending_jobs()
    return HealthResponse(
        status="ok",
        worker_online=worker_online,
        pending_jobs=pending,
    )


# --- Worker heartbeat ---


@router.post("/worker/heartbeat")
async def worker_heartbeat(request: Request) -> dict:
    await _db(request).set_worker_state(
        "last_heartbeat_at", datetime.now(timezone.utc).isoformat()
    )
    return {"ok": True}


# --- Notifications ---


def _resolve_notify_rooms(
    request: Request, room_ids: list[str] | None, vault_ids: list[str] | None
) -> list[str]:
    """Rooms for a notification: explicit room_ids win; else vault_ids map to
    those profiles' orchestrator rooms (headless jobs targeting e.g. 'daily' —
    ADR-0046); else every orchestrator room. Headless profiles have no room
    and drop out silently either way."""
    if room_ids is not None:
        return room_ids
    profiles = _vault_profiles(request)
    if vault_ids is not None:
        return [
            p.matrix_room_id for p in profiles
            if p.id in vault_ids and p.matrix_room_id
        ]
    return [p.matrix_room_id for p in profiles if p.matrix_room_id]


@router.post("/notify")
async def send_notification(body: NotifyRequest, request: Request) -> dict:
    """Send a message to orchestrator rooms. room_ids > vault_ids > all."""
    bot = _bot(request)
    if not bot:
        raise HTTPException(status_code=503, detail="Bot not available")
    for room_id in _resolve_notify_rooms(request, body.room_ids, body.vault_ids):
        try:
            await bot.send_message(body.message, room_id)
        except Exception:
            logger.exception("Failed to notify room %s", room_id)
    return {"ok": True}


@router.post("/notify-audio")
async def send_audio_notification(
    body: NotifyAudioRequest, request: Request
) -> dict:
    """Post an audio file as an m.audio message to orchestrator rooms — the
    spoken morning briefing (ADR-0046). The file must sit on the shared /data
    volume (worker and backend share the container filesystem); ok=false when
    nothing could be sent, so callers can treat audio as best-effort."""
    bot = _bot(request)
    if not bot:
        raise HTTPException(status_code=503, detail="Bot not available")
    path = os.path.realpath(body.file_path)
    if not path.startswith(_SHARED_DATA):
        raise HTTPException(status_code=400, detail="file_path must be under /data")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="no such audio file")
    sent = 0
    for room_id in _resolve_notify_rooms(request, body.room_ids, body.vault_ids):
        try:
            if await bot.send_audio(path, room_id, body.description):
                sent += 1
        except Exception:
            logger.exception("Failed to send audio to room %s", room_id)
    return {"ok": sent > 0, "sent": sent}


# --- Helpers ---


def _excerpt(error: str | None, limit: int = 200) -> str:
    """An error's first line, sized for a sentence in a chat message."""
    lines = (error or "").strip().splitlines()
    first = lines[0].strip() if lines else "unknown error"
    return first if len(first) <= limit else first[: limit - 1] + "\u2026"


def _job_to_response(job) -> JobResponse:
    return JobResponse(
        id=job.id,
        conversation_id=job.conversation_id,
        message_id=job.message_id,
        type=job.type,
        status=job.status,
        payload=json.loads(job.payload),
        result=json.loads(job.result) if job.result else None,
        error=job.error,
        created_at=job.created_at,
        picked_up_at=job.picked_up_at,
        completed_at=job.completed_at,
        vault_id=job.vault_id,
    )
