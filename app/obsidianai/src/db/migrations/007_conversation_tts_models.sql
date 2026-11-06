-- ADR-0087 as amended 2026-11-06: the speech model that reads a room's English and its German
-- answers aloud, a tts_models.VOICES key. NULL = tts_models.DEFAULT_MODEL (higgs), which is every
-- room from before the !tts-eng and !tts-ger commands. Stamped at room creation from the main
-- room's spawn defaults and switched in place by the commands, the conversations.model shape (005).
-- NOTE: the migration runner naively splits statements on the semicolon character, so
-- comments in this file must never contain one.
ALTER TABLE conversations ADD COLUMN tts_model_en TEXT;
ALTER TABLE conversations ADD COLUMN tts_model_de TEXT
