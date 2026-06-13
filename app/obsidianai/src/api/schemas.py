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
    messages: list[MessageResponse] = []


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
