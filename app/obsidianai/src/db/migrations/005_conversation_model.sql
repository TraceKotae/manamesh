-- ADR-0051: per-room model selection. NULL = pre-feature room (treated as
-- "fable", the spawn default). New rooms are stamped at creation from the
-- orchestrator's spawn default and updated in place by the !model command.
-- NOTE: the migration runner naively splits statements on the semicolon
-- character, so comments in this file must never contain one.
ALTER TABLE conversations ADD COLUMN model TEXT;
