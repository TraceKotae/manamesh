-- Multi-vault refactor phase 0: add vault_id column to all per-vault tables.
-- Existing rows default to 'daily' (the implicit single vault that obsidianai
-- has been running with up to this point). New rows should pass vault_id
-- explicitly once phase 1 lands. Phase 0 keeps the default everywhere so the
-- existing daily bot continues working unchanged.
-- Note on comment style: the migration runner splits SQL on the semicolon
-- character, so comments must not contain semicolons.

ALTER TABLE conversations ADD COLUMN vault_id TEXT NOT NULL DEFAULT 'daily';
ALTER TABLE messages ADD COLUMN vault_id TEXT NOT NULL DEFAULT 'daily';
ALTER TABLE jobs ADD COLUMN vault_id TEXT NOT NULL DEFAULT 'daily';

CREATE INDEX IF NOT EXISTS idx_conversations_vault ON conversations(vault_id, status);
CREATE INDEX IF NOT EXISTS idx_jobs_vault ON jobs(vault_id, status);

-- FTS5 virtual tables cannot have columns added via ALTER, so the table is
-- recreated. The shadow tables that back the FTS5 index are renamed in lock
-- step by ALTER TABLE RENAME, which FTS5 supports.
ALTER TABLE vault_index RENAME TO vault_index_old;

CREATE VIRTUAL TABLE vault_index USING fts5(
    vault_id UNINDEXED,
    path,
    title,
    content,
    tags
);

INSERT INTO vault_index (vault_id, path, title, content, tags)
  SELECT 'daily', path, title, content, tags FROM vault_index_old;

DROP TABLE vault_index_old;
