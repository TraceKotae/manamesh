-- ADR-0087: whether a room's answers are read aloud. 1 = on, 0 or NULL = text only (NULL is
-- every room from before the feature). Stamped at room creation from the main room's spawn
-- default and switched in place by the !tts command, the conversations.model shape (005).
-- NOTE: the migration runner naively splits statements on the semicolon character, so
-- comments in this file must never contain one.
ALTER TABLE conversations ADD COLUMN tts INTEGER
