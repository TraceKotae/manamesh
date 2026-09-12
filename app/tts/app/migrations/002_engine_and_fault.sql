-- Which engine rendered a job, and — when it failed — whose fault that was.
--
-- ADR-0085 §5 (amended 2026-09-12): the portal routes on the job's `model` and a refusal FAILS
-- the job. Both columns exist because of that sentence:
--
--   * `engine` is written at CLAIM, not at completion, so a row that is still `processing`
--     already says where the job went. The wall ([[gpu-work-on-the-wall]]) and anyone reading
--     "why does today's briefing sound different" want exactly this.
--   * `fault` is the class the handler assigned — engine | caller | portal — and it is what
--     makes the lane alarm able to red on an engine fault without paging Daniel about a
--     client's typo (hosts/msa2/tts-lane-check). NULL on every job that did not fail.
--
-- Both nullable with no default: every row that predates this migration is honestly unknown
-- rather than retroactively attributed to Kokoro.
ALTER TABLE jobs ADD COLUMN engine TEXT;
ALTER TABLE jobs ADD COLUMN fault  TEXT;

-- The alarm's question is "did an engine-fault job fail recently", which is a scan of the
-- failures — a handful of rows on this queue, but the index costs nothing and says what is
-- asked.
CREATE INDEX IF NOT EXISTS idx_jobs_status_completed ON jobs(status, completed_at);
