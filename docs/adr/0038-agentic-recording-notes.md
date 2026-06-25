# 38. Agentic recording notes via the obsidianai job portal

- Status: Accepted
- Date: 2026-06-24
- Deciders: Daniel
- Plan: `docs/plan-agentic-recording-notes.md` (the implementation roadmap)
- Motivating defect: `docs/pipeline-entity-overwrite-bug.md`
- Amends: 0027 (the recording pipeline's AI boundary moves from the single-shot
  `app/claude` generate pod to the agentic portal; the generate pod retires),
  0030 (obsidianai generalises from "the Matrix assistant" into the estate's
  repo-jobs portal, of which the assistant and the recording pipeline are both
  clients)

## Context

The recording pipeline's `notes` stage carries a silent data-loss bug
(`docs/pipeline-entity-overwrite-bug.md`, verified and hermetically reproduced
2026-06-24): the set of entity files the model is **shown** (filtered by literal
transcript substring) is not a superset of the files the harness **overwrites**
(whatever the model emits, driven by the *unfiltered* name index), so a
hand-edited entity file can be replaced by content generated without the model
ever seeing it. It is a structural symptom of a split-brain design: the model
decides *content*, the harness decides *which files to write*, and the two use
different keys.

That split is baked into the architecture ADR-0027 chose: the LLM stages
(`notes` / `wikilink` / `analyze`) call **`app/claude`**, a single-shot,
no-tools, FIFO *generate* pod; the harness (`app/dnd-worker`) then parses a JSON
entity contract and writes files from inline templates with bespoke overwrite
logic (`parse_response`, `filter_entities_for_prompt`, `build_entity_index`,
`generate_entity_markdown`, `update_entity_files`, all of `wikilinker.py`). The
bug is one consequence; the brittle scaffolding is the other.

Two estate facts make a structural fix cheap rather than a rewrite:

1. **The recording pipeline is the sole consumer of the `app/claude` generate
   pod** (confirmed 2026-06-24: only `app/dnd-worker`'s `notes`/`dm_analysis`/
   `wikilinker` reach `CLAUDE_URL`; every other hit is the pod's own startup
   selftest and a `ci/diagnostics.yml` healthcheck).
2. **obsidianai (ADR-0030) is already a generic agentic repo-jobs portal** — a
   SQLite job queue + a handler registry + `VaultProfile` repo descriptors +
   `git_ops` (clone/commit/push, `ai/conflict-*` on a race) + a usage gate
   against the `claude-usage` mesh meter + a `taxonomy: "dnd"` entity-index path
   + Quartz publish. It already clones, edits, commits, and publishes the very
   campaign vaults this pipeline writes.

## Decision

**The recording pipeline's content stages become agentic Claude-Code jobs on the
obsidianai portal.** A job hands the agent the transcript and the campaign vault
as its working directory; the agent reads the relevant files and edits the
session note and entity files in place; the worker commits the diff. Because the
agent reads a file before editing it, the shown-set is a superset of the
written-set *by construction* — the overwrite bug cannot occur. This applies to
**both D&D session pipelines** (avernus = DM-mode, pirates = player-mode), which
share the same code.

**The boundary:** CI keeps **transcription** (deterministic, heavy,
whisper-bound, per-track checkpointed — not agent work) and **enqueues** the
notes job. The portal owns the agentic content work: `notes` (with `wikilink`
folded in — the agent links as it writes) and `analyze` (a second job targeting
the DM vault).

Settled parameters (decided with Daniel 2026-06-24):

- **Serial worker, unchanged.** No per-vault concurrency. Recording jobs share
  the assistant's one FIFO queue; head-of-line blocking (the assistant is
  unresponsive while a session bakes) is accepted — "I'll know I just played a
  session and jobs are running."
- **Automerge.** The agent's commit pushes to `main` and the existing Quartz
  publish fires; no human review gate. The sites are friends-facing and low
  stakes ("if the AI produces garbage it's funny, not a disaster").
- **Usage: the existing gate only.** The portal's `UsageGate` (5h ≥ 95% / 7d ≥
  98%, checked at job-claim) already covers recording jobs, since each is a queue
  job. No separate low-water threshold. Nothing throttles *mid-session* — the
  only runaway lever is `max_turns` / the per-job timeout, left high (quality >
  tokens).
- **The agent works on `main`.** CI lands the transcript on `main` first (it
  lives under `transcripts/`, outside `vault/`, so it does not trip publish); the
  agent pulls `main`, edits `vault/`, and pushes. The `session/*` branch shrinks
  to pure transcription staging.
- **Tools: Read / Write / Edit (+ Glob / Grep to navigate).** No `Bash`, no
  deletes. A harness **diff-scope guard** rejects any change outside `vault/`
  before committing — the harness stops being the *writer* and becomes the
  *warden*.
- **Change manifest in the artifact.** The agent appends a "Session changes /
  files touched" footer into the published `session.md` itself, mirroring how the
  assistant reports its changes to Matrix.

**`app/claude` (the generate pod) retires** once the stages cut over.

## Consequences

- The overwrite bug *class* is dissolved, not guarded. Players (or anyone) can
  hand-edit entity files and the pipeline will always read-then-merge — the
  keystone the bug doc was blocking.
- Deletes the dnd-worker scaffolding (`parse_response`,
  `filter_entities_for_prompt`, `build_entity_index`, `generate_entity_markdown`,
  `update_entity_files`'s overwrite logic, `wikilinker.py`). The estate keeps
  **one** Claude runtime (the portal) instead of two.
- **Head-of-line blocking** is the accepted cost: a running recording job (high
  `max_turns`, opus) makes the daily/dnd/infra bots silent until it finishes or
  times out; a back-catalog re-run mutes the assistant for the duration. The
  cheap, still-serial escape hatch — if it ever bites — is a queue priority
  column (interactive jumps ahead of queued batch), not concurrency.
- A **hung** recording job blocks the queue up to its (long) timeout, so the
  recording-job timeout is the one knob to set deliberately. A *failed* job is
  bounded (handler `try/except` → `fail_job`, subprocess timeout, `retry_count`).
- The DM-vault **co-write race** (ADR-0030 exception 3) becomes trivial: two
  portal jobs never run at once, so `ai/conflict-*` only ever guards external /
  CI pushes.
- Unchanged: the host-side ingest, transcription, the session-branch checkpoint,
  the MR/automerge door semantics, and the Quartz publish path.
- Out of scope: the `meetings` pipeline (flat summary, no entities) keeps the CI
  generate path for now; it can later become a `freeform`-taxonomy portal job,
  at which point the generate pod's retirement completes for it too.
