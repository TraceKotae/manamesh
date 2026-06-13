-- Orchestrator rooms: ephemeral room tracking, Claude Code session
-- persistence, room lifecycle management, and cleanup tracking.
-- All columns nullable so pre-existing rows get NULLs safely.

-- matrix_room_id: the ephemeral Matrix room bound to this conversation.
-- NULL for conversations created before this migration and for the brief
-- window between conversation creation and room creation.
-- Distinct from vault_profiles matrix_room_id (the orchestrator room).
ALTER TABLE conversations ADD COLUMN matrix_room_id TEXT;

-- claude_session_id: UUID for Claude Code --session-id / --resume.
-- NULL means the next ask_claude job starts a fresh session.
ALTER TABLE conversations ADD COLUMN claude_session_id TEXT;

-- room_title: human-readable title from Opus extraction.
-- Used in Matrix room name and !status listing.
ALTER TABLE conversations ADD COLUMN room_title TEXT;

-- cleanup_warned_at: ISO8601 timestamp of when the inactivity warning
-- was posted to the orchestrator room. NULL means not warned yet.
-- Cleared when the conversation receives a new message.
ALTER TABLE conversations ADD COLUMN cleanup_warned_at TEXT;

CREATE INDEX IF NOT EXISTS idx_conversations_room
  ON conversations(matrix_room_id);

CREATE INDEX IF NOT EXISTS idx_conversations_status_updated
  ON conversations(status, updated_at)
