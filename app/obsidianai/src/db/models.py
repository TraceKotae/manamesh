from dataclasses import dataclass

from tts_models import DEFAULT_MODEL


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
    # The model that reads this room's English / German answers aloud (ADR-0087 as amended
    # 2026-11-06): a tts_models.VOICES key, stamped from the orchestrator's spawn defaults at room
    # creation and changed in place by !tts-eng / !tts-ger. None = tts_models.DEFAULT_MODEL —
    # every room from before the commands.
    tts_model_en: str | None = None
    tts_model_de: str | None = None

    def tts_models(self) -> dict[str, str]:
        """The model that reads each language's answers here, the default for one never set."""
        return {"en": self.tts_model_en or DEFAULT_MODEL, "de": self.tts_model_de or DEFAULT_MODEL}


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
