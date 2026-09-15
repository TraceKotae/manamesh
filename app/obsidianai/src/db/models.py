from dataclasses import dataclass


@dataclass
class Conversation:
    id: str
    created_at: str
    updated_at: str
    status: str  # active | done
    matrix_thread_id: str | None = None
    vault_id: str = "daily"
    matrix_room_id: str | None = None
    claude_session_id: str | None = None
    room_title: str | None = None
    cleanup_warned_at: str | None = None
    # "fable" | "opus" | None (ADR-0051). Stamped from the orchestrator's spawn
    # default at room creation, changed in place by !model; None = pre-feature
    # room, treated as "fable" (the historical floating default).
    model: str | None = None
    # Answers read aloud (ADR-0087). Stamped from the orchestrator's spawn default at room
    # creation, changed in place by !tts; False for every room from before the feature.
    tts: bool = False


@dataclass
class Message:
    id: str
    conversation_id: str
    role: str  # user | assistant
    content_text: str | None
    timestamp: str
    audio_path: str | None = None
    transcription: str | None = None
    tts_audio_path: str | None = None
    vault_context: str | None = None  # JSON string
    vault_changes: str | None = None  # JSON string
    matrix_event_id: str | None = None
    vault_id: str = "daily"


@dataclass
class Job:
    id: str
    conversation_id: str
    type: str  # a worker/main.py HANDLERS key (ask_claude, transcribe, speak_reply, ...)
    status: str  # pending | processing | done | failed
    payload: str  # JSON string
    created_at: str
    message_id: str | None = None
    result: str | None = None  # JSON string
    error: str | None = None
    picked_up_at: str | None = None
    completed_at: str | None = None
    vault_id: str = "daily"
    retry_count: int = 0
