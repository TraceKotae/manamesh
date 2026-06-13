CREATE TABLE IF NOT EXISTS _migrations (
    name TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE conversations (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    matrix_thread_id TEXT
);

CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    role TEXT NOT NULL,
    content_text TEXT,
    audio_path TEXT,
    transcription TEXT,
    tts_audio_path TEXT,
    vault_context TEXT,
    vault_changes TEXT,
    timestamp TEXT NOT NULL,
    matrix_event_id TEXT
);

CREATE TABLE jobs (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    message_id TEXT REFERENCES messages(id),
    type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    payload TEXT NOT NULL,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    picked_up_at TEXT,
    completed_at TEXT
);

CREATE VIRTUAL TABLE vault_index USING fts5(
    path,
    title,
    content,
    tags
);

CREATE TABLE worker_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
