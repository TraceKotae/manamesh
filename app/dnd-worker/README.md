# app/dnd-worker — the recording-pipeline tool image

Phase 8 item 2 (docs/plan-phase8-recording-pipeline.md): this image carries
every stage of the Craig→Quartz pipeline. CI jobs from
`ci/recording-pipeline.yml` run it on the `manamesh-pipeline` runner lane
inside a campaign-repo checkout:

    python -m app.cli {transcribe|notes|wikilink|analyze|finalize}

It is also still the Phase-7 drop-folder **watcher pod** (`python -m app.main`,
the image CMD) until P3.4 retires that pod — the pipeline supersedes it.
Image is pipeline-built (pytest gate → rootless BuildKit →
`registry.manamesh.org/manamesh/manamesh/dnd-worker:<short-sha>`); the digest
is pinned in the CI template (stages) and `compose.yaml` (watcher).

## The stage contract (the repo is the checkpoint store)

One CI job = one stage on a `session/<date>_<id>` branch. Every stage moves to
the branch TIP first (GitLab checks out the pipeline SHA; earlier stages have
pushed since), checks whether its artifact/commit already exists, does only
the missing work, and pushes `-o ci.skip` via `CAMPAIGNS_BOT_TOKEN` (the
runner's CI_JOB_TOKEN cannot push). A cancelled/retried job redoes at most the
one track or LLM call that was in flight.

| Stage | does | skip-when | commit subject |
|---|---|---|---|
| `transcribe` | targeted LFS pull (audio, never raw.dat) → one whisper POST per track → per-track JSON checkpoint → merge+corrections+collapse | `transcripts/<s>/transcript.txt` committed; per track: its `tracks/<track>.json` | `transcribe(<s>): …` |
| `notes` | transcript → session notes + entity files (fable/max) — or a meeting summary for `CAMPAIGN=meetings` (channel from info.txt) | `notes(<s>):` commit on this run | `notes(<s>): <title> + N entities` |
| `wikilink` | additive `[[Category/Name]]` pass (sonnet/high) over exactly the files the notes commit touched — separate commit so a `git revert` undoes an over-eager linker | `wikilink(<s>):` commit; skipped entirely for meetings | `wikilink(<s>): linked N file(s)` |
| `analyze` | DM/player analysis + table dynamics (fable/max) → avernus-dm-vault via `analysis/*` branch + MR + immediate merge | both files already in the vault; `ANALYSIS_MODE` ∉ {dm,player} | `analysis(<campaign> <s>): …` |
| `finalize` | MR `session/*` → main, immediate `PUT /merge` (≤6×5s retry around GitLab's async-mergeability 405 race); conflict ⇒ job fails ⇒ Mailgun email | MR already merged | *(merge commit, unskipped — triggers publish)* |

"Stage commit on this run" is bounded by the session's **ingest commit**
(`session <s>: …`): a deliberate re-ingest (delete the remote branch, drop the
folder again) starts a fresh window, while committed transcripts still
short-circuit transcription — delete `transcripts/<s>/` on main first to force
a re-transcribe.

Environment (set by the template + per-repo stub + GitLab): `CI_COMMIT_BRANCH`
(the job id), `CAMPAIGN` (avernus|pirates|meetings), `ANALYSIS_MODE`
(dm|player|none), `CAMPAIGNS_BOT_TOKEN` (group CI var, masked),
`WHISPER_URL`/`CLAUDE_URL` (manamesh-ci aliases). Model/effort assignments and
timeouts live in `app/config.py` (env-overridable); the model FLOOR is the
claude pod's, server-side.

## Code shape

- `app/whisperclient.py` / `app/claudeclient.py` — **generic** estate-service
  clients (zero D&D imports, liftable as-is): long-poll POST, retry semantics.
  claudeclient never retries 503 — that is the usage window, and the failure
  message carries the reset time.
- `app/transcribe.py` — the D&D layer: whisper parameter contract,
  corrections, 5-pass repetition collapse, chronological per-speaker merge.
  Pure functions ported **verbatim** from the old worker; `test_transcribe.py`
  is the old suite, acting as the compatibility oracle.
- `app/notes.py` / `app/wikilinker.py` / `app/dm_analysis.py` — ports of the
  old processing-service (prompt assembly incl. prev-3-sessions context +
  entity index, response parsing, entity templates), re-rooted at `vault/`
  (the imported-repo layout). A campaign repo's own
  `prompts/session-notes-prompt.txt` overrides the baked default
  (`app/prompts/`) — that's where the player→character maps live.
- `app/gitrepo.py` / `app/glapi.py` — checkpoint-git plumbing and the MR
  create/merge door. Writes embed the bot token in the URL: the runner's
  `url.<job-token>.insteadOf` rewrite (gitlab-runner 19) silently replaces
  any clean host URL — credential helpers never get asked — and CI_JOB_TOKEN
  cannot push. Confined to the throwaway job container; the CI variable is
  masked in logs.
- `app/cli.py` — the stage entrypoints wiring it all together.
- `app/main.py` — the Phase-7 drop-folder watcher (unchanged; retires P3.4).

## The legacy folder contract (watcher pod, until P3.4)

`DATA_DIR` (`/data` ← `/var/lib/dnd-worker` on msa2): a Craig-cooked session
folder appearing in `Inbox/` is the job; `transcript.txt` is written into the
folder, which then moves to `Processed/` (`Failed/` + error.log on give-up;
`mv` back to retry). Quiescence-gated pickup, checkpoint-per-stage resume.
Superseded by recording-ingest (hosts/msa2) + this pipeline: sessions now land
in campaign repos as `session/*` branches, audio as LFS.

## Backup (ADR-0011 / onboarding §10)

`/var/lib/dnd-worker` holds transient Phase-7 gate-test data — **exempt**, and
the pod retires at P3.4. The durable artifacts (audio, transcripts, notes)
live in the campaign repos on /tank/gitlab under the existing GitLab Kopia
coverage; /tank/recordings is a staging window (app/craig README).
