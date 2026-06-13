-- Stale-job recovery: add retry_count so the bee1 backend startup sweep
-- can bound automatic retries of jobs left wedged in the processing
-- state by a previous worker run. The sweep lives in main.py lifespan
-- and uses Database.reap_stale_processing_jobs to either requeue or
-- mark failed each stale row, capping retries at JOB_MAX_AUTO_RETRIES.
-- Note on comment style: the migration runner splits SQL on the
-- semicolon character, so comments must not contain semicolons.

ALTER TABLE jobs ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0;
