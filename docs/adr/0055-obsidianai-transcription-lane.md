# 55. obsidianai: the transcription lane no longer waits for the claude lane

- Status: Accepted
- Date: 2026-07-26
- Deciders: Daniel
- Amends: 0030 (the single serial worker loop becomes two serial lanes)

## Context

The obsidianai worker (ADR-0030) ran ONE serial loop over the SQLite job queue: every job type —
voice transcription, workspace creation, chat turns, the multi-hour agentic recording jobs
(ADR-0038), the briefing jobs (ADR-0046) — drained through a single global FIFO. That made the
cheap, latency-sensitive steps hostage to the expensive ones: while a `recording_notes` agent runs
(up to the 4h `recording_job_timeout`), a voice message sent to an orchestrator or ephemeral room
got no transcription echo, no workspace room, no acknowledgement of any kind until the agent
finished. The same starvation applied while the usage gate paused the queue — transcription
(estate-local Whisper, no meaningful subscription cost) waited on a Claude budget it barely spends.

Per-vault/per-repository parallelisation of the claude work itself was discussed earlier and
rejected (Daniel, 2026-07-26): one claude queue is fine — only the transcription step must stop
waiting.

## Decision

> **Amended 2026-09-15 by [ADR-0087](0087-obsidianai-answers-read-aloud.md): a third lane,
> speech** — `speak_reply`, a workspace answer read aloud, in its own serial loop with no usage
> gate, because a render can wait long for the card and work that needs no card should not wait
> behind it. The card itself stays sequential: a render and a transcription still take turns
> there, whichever lane submitted them. The rule below
> holds for it too: the opt-in lanes live in `worker/lanes.py`, and every other job type lands
> in the claude lane by construction.

Split the worker into **two serial lanes over the one SQLite queue**, selected by job type at claim
time. No schema change; `GET /jobs/pending` gains an optional comma-separated `types` filter
(`Database.get_pending_job(types)` — a `type IN (...)` clause), and each lane polls with its own
type set.

- **Transcription lane** (new daemon thread, own `Bee1Client`): `transcribe` + `create_room` — the
  two types whose work is Whisper transcription plus small bounded one-shots (the Haiku display
  echo, the Opus title/context extraction). FIFO among themselves, **no usage gate**: whisper is
  estate-local, and the one-shots are negligible and fail soft (raw transcript / naive title) if the
  account is truly exhausted. "Whatever is easier" on the gate — Daniel; ungated is both easier and
  strictly better UX.
- **Claude lane** (the existing loop, unchanged semantics): everything else — `ask_claude`,
  `recording_notes`, `recording_analysis`, `recording_meeting`, `email_digest`,
  `briefing_assemble`. Defined as the complement of the transcription lane over the handler
  registry, so **new job types land here by construction** (the transcription lane is opt-in). The
  usage gate, FIFO ordering (same-session `ask_claude` chains stay serial; `email_digest` completes
  before `briefing_assemble` is enqueued), and the retry/escalation semantics are untouched.

The chained flow is unchanged: a completed `transcribe`/`create_room` still enqueues its follow-up
`ask_claude`, which queues in the claude lane. Decoupled is the *feedback* (🎤 echo, workspace
room), not the answer.

## Consequences

- A voice message transcribes and echoes within Whisper time even while a recording agent holds the
  claude lane for hours, and even while the usage gate is paused; orchestrator messages open their
  workspace room promptly. The Claude reply still arrives when the claude lane gets there.
- Up to two jobs can be `processing` when the pod dies; the existing startup sweep
  (`reap_stale_processing_jobs`) already handles any number.
- Up to two `claude` CLI processes can run concurrently (a lane one-shot beside a claude-lane
  agent) — same class of concurrency as two interactive sessions; the runner builds a fresh env per
  call and the one-shots are stateless (`-p`, no `--resume`).
- The whisper keep-alive `requests.Session` stays single-threaded (only the transcription lane's
  thread uses it); the lanes use separate `Bee1Client` sessions.
- Worker logs carry the lane: `Picked up job … (type=…, vault=…, lane=…)`.

## Alternatives considered

- **Per-vault/per-repo parallel claude lanes** — rejected: explicitly not wanted (one claude queue);
  would multiply concurrent agents contending for the shared subscription budget and interleave
  same-vault git pushes for near-zero benefit.
- **A separate transcription service/queue** — rejected: the split is a `WHERE type IN (...)` clause
  away; a second queue adds moving parts for nothing.
- **Gating the transcription lane too** — rejected: it would reintroduce the pointless wait on an
  estate-local service; the lane's API spend is two bounded one-shots that already fail soft.
- **Priority ordering instead of lanes** (transcribe jobs jump the queue) — rejected: a priority
  field can't preempt an already-running 4h agent job, which is the whole starvation.
