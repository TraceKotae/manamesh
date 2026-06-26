# Plan — Agentic recording notes on the obsidianai job portal

**Status: ratified, not yet built.** This doc binds the agreed architecture;
`docs/adr/0038-agentic-recording-notes.md` is the decision record and
`docs/pipeline-entity-overwrite-bug.md` the motivating defect. A build session
enters plan mode against this doc and resumes at the first unpassed gate. Rough
by design — per-stage mechanics get planned in the stage; the decisions here are
settled (Daniel, 2026-06-24).

## What and why (one paragraph)

The recording pipeline's `notes` stage silently overwrites hand-edited entity
files because the harness, not the model, decides which files to write — and on a
different key than the one that decides what the model is shown
(`pipeline-entity-overwrite-bug.md`). Instead of guarding that asymmetry, we
remove it: hand the campaign vault to an **agent** that reads-then-edits in
place, and commit its diff. obsidianai is already a generic agentic repo-jobs
portal (job queue + `VaultProfile`s + handler registry + `git_ops` + usage gate +
`dnd` entity-index + Quartz publish) that already writes these exact vaults, so
the recording notes stage becomes a profile + a handler + a system prompt — and
the `app/claude` generate pod (whose only consumer is this pipeline) retires.

## Settled architecture (decision register)

1. **Agentic content stages on the obsidianai portal.** `notes` (wikilink folded
   in) and `analyze` become Claude-Code jobs; the agent reads + edits in place,
   the worker commits the diff. Read-before-write makes the overwrite bug
   structurally impossible.
2. **CI keeps transcription; the portal owns content.** Transcription is
   deterministic/heavy/whisper-bound/checkpointed — it stays in CI. CI enqueues
   the notes job (fire-and-forget: "notes show up eventually").
3. **Serial worker, unchanged.** No per-vault concurrency. Head-of-line blocking
   accepted.
4. **Automerge.** Agent pushes `main` → existing publish fires. No human gate.
5. **Usage: existing 95/98 gate at job-claim only.** No 10% threshold; nothing
   throttles mid-session. `max_turns`/timeout left high (quality > tokens).
6. **Agent works on `main`.** CI lands the transcript on `main` first (under
   `transcripts/`, outside `vault/`, so no spurious publish); the `session/*`
   branch is pure transcription staging.
7. **Tools = Read/Write/Edit (+ Glob/Grep).** No Bash, no delete. A harness
   **diff-scope guard** rejects any change outside `vault/` before commit.
8. **Change manifest in `session.md`.** The agent appends a "Session changes"
   footer into the published note.
9. **Both D&D pipelines move together** (avernus DM-mode, pirates player-mode —
   same code). `meetings` stays on the CI generate path for now (out of scope).
10. **`app/claude` generate pod retires** at cutover.

> **Superseded (Stage 3, 2026-06-26 — see ADR-0038's Stage-3 amendment):**
> `meetings` DID move (folded into the portal as the single-repo `recording_meeting`
> case), but item 10 was DROPPED — `app/claude` is **kept**, to be repurposed into a
> PC-agnostic agentic coding space. All recording LLM work is agentic; the pod simply
> no longer has a recording consumer.

## Target flow

```
recording-ingest (msa2) ─▶ session/<date>_<id>  (audio LFS)        [unchanged]
GitLab CI:
  transcribe   flacs → per-track checkpoints → transcript.txt      [unchanged]
  land+enqueue merge transcript-only to main (no publish: outside vault/)
               → POST recording_notes job to the portal API; CI ends
obsidianai portal (serial worker, claims the job):
  pull main → run Claude Code (cwd = campaign vault clone, RWE+Glob/Grep,
              system prompt = recording-notes contract, opus/max, high max_turns)
              → agent reads transcript + vault, edits vault/Sessions + vault/<Cat>/
  diff-scope guard (reject changes outside vault/) → commit_and_push main
  → existing Quartz publish fires
  analyze: a second job (recording_analysis) → DM vault, same shape
```

## Phases & gates

### Stage 0 — Spike: prove it works (no production wiring)
The validation Daniel asked for: re-transcribe an existing recording, against a
**scratch clone** (never live `main`), on a **single-writer player vault**
(`descent-into-avernus` or `pirate-campaign` — NOT `avernus-dm-vault`, which is
dual-written by the assistant and so can't cleanly attribute output).

- Add a `recording_notes` handler + a player-vault `VaultProfile` pointed at a
  throwaway clone; draft the recording-notes system prompt.
- Pick one already-published session; reuse its committed transcript.
- **Plant a distinctive hand-edit** on an entity the session references
  *obliquely* (name NOT a literal transcript substring) — the exact bug case.
- Run the job manually.
- Port `/tmp/repro_entity_bug.py` (the bug repro written during analysis) into
  the suite as the seed regression test, now asserting the agentic path.

**Gate:** (a) the planted hand-edit survives / is merged (read-then-merge — bug
gone); (b) `session.md` + entity quality ≥ the currently-published version;
(c) turns/tokens/wall-clock captured and a back-catalog re-run extrapolated and
acceptable. Pass ⇒ Stage 1.

### Stage 1 — Portal plumbing (minimal)
- `worker/handlers/recording_notes.py`: pull `main` → assemble prompt (system
  prompt + transcript + the `dnd` entity index that already exists) → run Claude
  Code → diff-scope guard → `commit_and_push`. The handler **owns its own system
  prompt** (a vault can host multiple job types, so prompt ≠ `profile.system_prompt_file`).
- `config/vault-profiles.yaml`: profiles for `descent-into-avernus` +
  `pirate-campaign` (`taxonomy: dnd`, `quartz_slug: avernus`/`pirates`,
  `model: opus`, `effort: max`, high `max_turns`, `allowed_tools: Read,Write,Edit,Glob,Grep`).
- `worker/claude/prompts/recording_notes.md`: the agent contract — character
  maps, entity conventions (`vault/<Category>/<Name>.md`), read-before-edit +
  merge-don't-clobber, wikilink as you write, the `session.md` change-manifest
  footer, no preamble.
- Per-job subprocess timeout (raise the assistant's 30-min `CLAUDE_TIMEOUT` for
  recording jobs).
- The diff-scope guard (reject staged paths outside `vault/`).

**Gate:** the spike's flow runs end-to-end through the real queue against a
scratch clone; estate green.

### Stage 2 — Wire the trigger + fold/move
- `ci/recording-pipeline.yml`: after `transcribe`, merge the transcript to `main`
  and POST a `recording_notes` job to the portal API; **delete** the `notes`,
  `wikilink`, `analyze` CI stages.
- Fold `wikilink` into the notes agent (it links as it writes).
- Move `analyze` to a `recording_analysis` handler/job targeting the DM vault
  (same agentic shape; writes `vault/session-analysis/...`).
- Keep `transcribe` + the transcript merge + `publish` in CI.

**Gate:** a real (or re-transcribed) session flows ingest → CI transcribe →
portal notes → automerge → publish, hands-off; analysis lands in the DM vault.

### Stage 3 — Cutover + cleanup
- Flip `avernus` + `pirates` to the agentic path; verify on the next real session
  (or a re-transcribe).
- Delete the dnd-worker scaffolding (`parse_response`, `filter_entities_for_prompt`,
  `build_entity_index`, `generate_entity_markdown`, `update_entity_files`'s
  overwrite logic, `wikilinker.py`; trim `notes.py`/`dm_analysis.py`).
- ~~**Retire `app/claude`**~~ — **DROPPED (Stage 3):** the pod is kept (Daniel
  repurposes it into a PC-agnostic agentic coding space). The `CLAUDE_URL` config +
  the `ci/diagnostics.yml` healthcheck + `ci/recording-pipeline.yml` therefore stay;
  the template's dead stage jobs are inert (nothing routes `session/*` to it).
- Update ADR-0027 cross-references; refresh `docs/runbook-phase8-campaigns.md`.

**Gate (as achieved Stage 3):** scaffolding gone (dnd-worker is `transcribe` +
`land-enqueue` only), all three campaigns (avernus, pirates, meetings) live on the
portal, estate green. `app/claude` retained by decision.

## File-level change list

- **Add:** `app/obsidianai/src/worker/handlers/recording_notes.py` (+ `recording_analysis`);
  `app/obsidianai/src/worker/claude/prompts/recording_notes.md` (+ analysis prompt);
  profiles in `app/obsidianai/config/vault-profiles.yaml`; the diff-scope guard
  (in the handler or `worker/vault/git_ops.py`); tests (seeded from the repro).
- **Change:** `ci/recording-pipeline.yml` (drop content stages, add transcript-merge
  + enqueue); the portal's job-type registry (`worker/main.py` `HANDLERS`); the
  obsidianai API/`Bee1Client` to accept an externally-POSTed job (CI is a new
  enqueuer); compose env if a new token passthrough is needed (see open #1).
- **Delete:** `app/claude/**`; `app/dnd-worker` content modules + `CLAUDE_URL`
  config/clients.

## Open sub-decisions (resolve in the stage, not blocking)

1. **Write token for the player vaults.** The portal's global write token
   (`OBSIDIANAI_GITLAB_TOKEN`) currently writes `avernus-dm-vault` /
   `obsidianbuddy` / `manamesh-vault` and only *reads* `descent-into-avernus`.
   The recording jobs need *write* to `descent-into-avernus` + `pirate-campaign`.
   Cleanest: add a `git_token_env` to `VaultProfile` (mirrors `ReadOnlyMount`) and
   point the recording profiles at the existing **`CAMPAIGNS_BOT_TOKEN`**, which
   already has write to every campaign repo — no new GitLab grant. Alternative:
   grant `obsidianai-bot` write to the two player repos and reuse the global
   token (broader bot reach).
2. **`analyze` shape.** Its own handler with its own prompt against the DM vault
   profile (recommended), vs a dedicated `dnd_analysis` profile. Handler-owns-
   prompt keeps one profile per repo.
3. **Transcript hand-off.** Agent reads it from `main` (work-on-main, chosen) — so
   the only payload is `{vault_id, session, date, recording_id}`; the agent reads
   `transcripts/<session>/transcript.txt` from its cwd.

## Unchanged

Host-side `recording-ingest`, whisper transcription + corrections + collapse, the
session-branch checkpoint model, the MR/automerge door, and the Quartz publish
path all stay. Only the AI content stages and their runtime change.

## Out of scope

The `meetings` summary pipeline (no entities) keeps the CI generate path for now.
Per-vault concurrency / queue priority (the still-serial escape hatch) is noted
in ADR-0038 but not built unless head-of-line blocking is felt.
