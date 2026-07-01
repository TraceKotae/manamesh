-- The job queue. Source-agnostic: `target` says where the artifact lands, `payload` (JSON)
-- carries the request ({text, voice, format, model}). `type` defaults to 'tts' but the table
-- itself is engine-agnostic — a future handler reuses it unchanged (ADR-0043).
CREATE TABLE IF NOT EXISTS jobs (
    id            TEXT PRIMARY KEY,
    type          TEXT NOT NULL DEFAULT 'tts',
    status        TEXT NOT NULL DEFAULT 'pending',   -- pending | processing | done | failed
    target        TEXT NOT NULL,
    payload       TEXT NOT NULL,                      -- JSON: {text, voice, format, model}
    artifact_path TEXT,
    error         TEXT,
    retry_count   INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    picked_up_at  TEXT,
    completed_at  TEXT
);

-- Covers the FIFO claim probe (WHERE status='pending' ORDER BY created_at ASC).
CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at);
