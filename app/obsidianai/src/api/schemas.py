from pydantic import BaseModel


# --- Jobs ---

class JobResponse(BaseModel):
    id: str
    conversation_id: str
    message_id: str | None = None
    type: str
    status: str
    payload: dict
    result: dict | None = None
    error: str | None = None
    created_at: str
    picked_up_at: str | None = None
    completed_at: str | None = None
    vault_id: str = "daily"


class JobCompleteRequest(BaseModel):
    result: dict


class JobFailRequest(BaseModel):
    error: str


class JobAnswerRequest(BaseModel):
    text: str


# Recording jobs (ADR-0038): the worker's git-as-queue scanner POSTs one of
# these per pending job-file; the backend owns the conversation + dedup +
# escalation and replies with the outcome.
class RecordingJobCreate(BaseModel):
    vault_id: str
    job_type: str         # recording_notes | recording_analysis | recording_meeting
    payload: dict         # {session, date, recording_id, campaign, transcript_path, job_file}


class RecordingJobResult(BaseModel):
    status: str           # created | exists | escalated
    job_id: str | None = None
    failed_attempts: int = 0


# --- Messages ---

class MessageCreate(BaseModel):
    conversation_id: str
    role: str
    content_text: str | None = None
    vault_context: list | None = None
    vault_changes: list | None = None
    matrix_event_id: str | None = None
    vault_id: str = "daily"


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content_text: str | None = None
    timestamp: str
    matrix_event_id: str | None = None
    vault_id: str = "daily"


# --- Conversations ---

class ConversationResponse(BaseModel):
    id: str
    created_at: str
    updated_at: str
    status: str
    vault_id: str = "daily"
    claude_session_id: str | None = None
    # "fable" | "opus" | None (ADR-0051): the room's chosen model; None =
    # pre-feature room (the worker treats it as "fable").
    model: str | None = None
    messages: list[MessageResponse] = []
    # The work of the conversation's last finished turn that did not go onto main — its branch, its
    # files and what the room was told (the job's result, `parked`) — or None. The next turn's prompt
    # carries it (claude/prompt.py), so the agent knows.
    last_turn_parked: dict | None = None


# --- Vault ---

class VaultSearchResult(BaseModel):
    path: str
    title: str
    snippet: str
    rank: float


# --- Health ---

class HealthResponse(BaseModel):
    status: str
    worker_online: bool
    pending_jobs: int


# --- Notifications ---

class NotifyRequest(BaseModel):
    message: str
    room_ids: list[str] | None = None
    # Resolve rooms by profile id instead (e.g. ["daily"]) — lets a HEADLESS
    # job target a specific orchestrator room without knowing Matrix ids
    # (the briefing ping, ADR-0046). room_ids wins if both are given.
    vault_ids: list[str] | None = None


class NotifyAudioRequest(BaseModel):
    """Post an audio file as an m.audio message (the spoken morning briefing,
    ADR-0046). file_path must live on the shared /data volume."""
    file_path: str
    description: str = ""
    room_ids: list[str] | None = None
    vault_ids: list[str] | None = None
