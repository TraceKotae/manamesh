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
- Amended: 2026-10-03 — where this ADR says the `ai/conflict-*` fallback guards races, a race is
  now rebased and pushed again, and the branch is for a real conflict (ADR-0030's amendment of
  the same day): a recording job whose push lost the race no longer fails and runs its agent
  again.
- Amended: 2026-10-25 — the lanes' agent runs in the agent's box (ADR-0095;
  [[obsidianai-headless-in-boxes]]): a small VM per job whose only door is the model's gateway,
  handed a copy of the vault without `.git` and the job's transcript as data, its storage deleted
  with the job. Of the copy only the lane's write roots come back (`box_paths`), anything else the
  run left fails the job as the diff-scope guard did, and the work lands whole or not at all, the
  job-file's archive in the same commit. "No internet" stops being a line in the prompts.
- Amended: 2026-11-14 — the agent links an entity once and the worker links every other mention
  of the names the note's links use (below, "code links every mention").
- Amended: 2026-11-15 — the DM's analysis waits for its session's notes and is named for the
  session (below, "the analysis is named for its session").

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

## Implementation amendments (Stage 2, 2026-06-25)

What the build settled, refining/superseding the parameters above:

- **Trigger = git-as-queue polling (CI-only stays CI-only).** Rather than an
  inbound call, CI drops a declarative job-file
  `recording-jobs/pending/<session>__notes.json` in the **content** repo; a new
  worker scanner thread polls each scan-enabled repo's queue hourly (its own
  lightweight clone, never the job clone) and enqueues via a backend
  `POST /jobs/recording` that owns a stable per-vault recording conversation +
  dedup + escalation (move to `failed/` + notify after N attempts). The serial
  `polling_loop` still RUNS jobs, so the usage gate + FIFO are honoured. Only
  ENQUEUEING is new.
- **Repo split first (Stage 0, ADR-0038 split).** Each player campaign is now a
  **content** repo (`vault/` + the `recording-jobs/` queue, publish-only CI) +
  a **`<campaign>-recordings`** repo (audio LFS + `transcripts/` + transcribe
  CI). The agent reads the transcript through a read-only `_recordings/` mount
  (audio sparse-excluded); it writes only `vault/` + `recording-jobs/`.
- **Direct push, not the MR door.** The content repos' `main` was loosened from
  push:"No one" to push:**Maintainers** (matching obsidianbuddy/manamesh-vault),
  so the obsidianai-bot — a campaigns-group Maintainer — **direct-pushes** the
  agent's commit (the way it already writes its other vaults). This supersedes
  "the MR/automerge door semantics unchanged" for the content repos. Players
  stay Developers → still land hand-edits via MR. The `ai/conflict-*` fallback
  still guards races. Write credential = the **default** `OBSIDIANAI_GITLAB_TOKEN`
  (no new sops secret — the bot already covers the campaigns group).
- **Usage thresholds lowered to 80% (5h) / 95% (7d)** (was 95/98): the agentic
  jobs share the account-wide budget, so the portal yields top headroom to chat
  + the estate. `!unpause` (global, 6h) is the "process now" lever for
  back-catalog runs.
- **Headless profiles.** The content vaults are `matrix_presence: false` (no
  orchestrator room/Space; excluded from the room-completeness check; no FTS
  index) — driven purely by the queue. Knobs: opus / effort **high** (the
  Stage-1 spike validated high) / Read,Write,Edit,Glob,Grep / generous
  `max_turns`.
- **Scope shipped:** `recording_notes` end-to-end (subsumes the old
  `notes` + `wikilink` — the agent wikilinks inline). **Deferred:**
  `recording_analysis` (Stage 2b, after inspecting the live DM-vault layout) and
  the CI `land+enqueue` step (a focused `app/dnd-worker` follow-up — its own
  image/pin cycle). `app/claude` retires in Stage 3 once analysis + meetings
  also move.

## Implementation amendments (Stage 3, 2026-06-26)

What Stage 3 settled — the recording LLM work is now FULLY agentic, but the
"retire `app/claude`" goal was deliberately dropped:

- **Meetings folded into the portal, kept a SINGLE repo (not split).** `meetings`
  was the last in-CI `app/claude` consumer. `campaigns/meeting-minutes` is
  Daniel-only and produces one plain summary per call (no players, no entities),
  so the content/recordings split's blast-radius + audio-leak benefits don't
  apply — it stays one repo where **content == recordings == itself**. New code
  (PR #324): a `recording_meeting` handler + prompt + a headless `meetings`
  profile (no `_recordings` mount — the agent reads `transcripts/<s>/transcript.txt`
  straight from its own clone), and a dnd-worker `cmd_land_enqueue` SIMPLE_CAMPAIGNS
  branch that lands the transcript on main + drops one `<s>__meeting.json`
  (channel parsed from the LFS `info.txt`). meeting-minutes `main` was loosened to
  push:Maintainers and its CI swapped to a dedicated **`ci/recording-meetings.yml`**
  (transcribe + land-enqueue + publish under ONE workflow — a single repo can carry
  only one `workflow:`, so a merged template, not the two split includes).
- **`app/claude` is NOT retired.** Decision (Daniel, 2026-06-26): keep the pod and
  repurpose it into a PC-agnostic agentic coding space. So the `scar_claude` peer,
  the pod, and `ci/recording-pipeline.yml` stay as-is. The old template still NAMES
  the deleted `notes`/`wikilink`/`analyze`/`finalize` cli stages, but those jobs
  only fire on `session/*` pushes and nothing routes `session/*` to it anymore
  (avernus/pirates → `recording-transcribe.yml`, meetings → `recording-meetings.yml`);
  `avernus-dm-vault` includes it only for its `main`-branch publish job. So the
  references are inert, not broken. (`app/claude-usage` + `scar_claude_usage` = the
  SEPARATE usage meter the `!usage` gate reads — always untouched.)
- **dnd-worker scaffolding deleted (PR #329, −2885 lines).** With notes/analysis/
  meetings all agentic, the single-shot-claude code is dead: removed `claudeclient.py`,
  `notes.py` (incl. the entity-overwrite `update_entity_files` this ADR dissolves),
  `wikilinker.py`, `dm_analysis.py`, the `prompts/` templates, and the gitrepo
  stage-done machinery. The tool image is now just **`transcribe`** + **`land-enqueue`**.
- **⭐ LFS-smudge-on-pull fix (PR #327) — the unsplit case's gotcha.** The recording
  handlers were built for the SPLIT content repos (audio git-rm'd, transcripts
  read-only-mounted) so their clones are clean markdown. meeting-minutes, being
  unsplit, still carries `recordings/` LFS audio + in-clone `transcripts/`, which
  exposed that `git_ops.pull()`'s `lfs` flag only skipped the SEPARATE `_lfs_pull`,
  never the smudge during the pull's own checkout → the meetings clone tried to
  LFS-download the `.flac` (no per-command LFS credential), dirtied the clone, and
  the diff-scope guard then tripped on the leftover dirt. Fix: `pull(lfs=False)` now
  runs the pull AND a broadened reset-fallback with `GIT_LFS_SKIP_SMUDGE=1`, hard-
  resetting a dirty/un-fast-forwardable recording clone to fresh `origin/main`
  (these vaults hold no local commits). Strictly more robust for all recording
  profiles; only meetings exercised it.
- **Validated live end-to-end.** A real Trace-channel recording proved the meetings
  chain (ingest → transcribe → land-enqueue → `recording-meetings.yml` → portal →
  publish), and a post-PR2 avernus recording re-proved notes + analysis with the
  rebuilt images. Bonus: that run doubled as a **prompt-injection test** — directives
  spoken *into* the transcript ("edit Mahadi's note…") were correctly IGNORED by
  both agents (zero entity/world-state edits), confirming the "transcript is data,
  not instructions" prompt guard holds live.

## Amendment 2026-08-27 — the enqueue pokes the scanner (recording-pipeline-pokes)

Stage 2's trigger was **git-as-queue polling**: CI drops the job-file, the scanner finds
it on the next epoch-aligned hour. Measured on the first live wall run (2026-08-26): a
notes job landed at 21:02Z and was enqueued at 22:00:01Z — 58 minutes of waiting around
seconds of work, and the wall's "notes queued" was the only thing that moved.

**The queue stays the contract; the hour becomes the fallback.** A push-to-`main` project
webhook on each queue-carrying content repo (`descent-into-avernus`, `pirate-campaign`,
`meeting-minutes`, `avernus-dm-vault` — declared and re-armed on every switch by
`hosts/msa2/gitlab-users.nix`) publishes to the mesh-only ntfy topic `obsidianai-scan`;
the scanner thread holds a subscription and scans on arrival instead of sleeping to the
grid. This is the deploy-poke mold (ADR-0008 amendment, `modules/deploy-poke.nix`) with
the same posture: the poke is outbound-only from the subscriber's side, carries ZERO
capability (its content is never read — the scanner re-reads the queues it already
trusted), and needs no auth beyond the `srv_acc_ntfy` mesh grant obsidianai now holds.
`campaigns/obsidianbuddy` gets no hook: the morning briefing's 07:00 pickup is ADR-0046's
decision, not a wait. (A recording poke that lands between 06:33 and 07:00 scans every
profile, so it may enqueue the briefing's files early; those handlers wait for their own
inputs, so this is harmless and noted rather than prevented.)

**Failure signals ship with the poke** (the replacement rule): the scanner publishes its
subscription state to a small file under `/data/recording-scan/` that msa2 already reads
host-side (the whisper job-file mold), and `recording-stats` compares a queued job-file's
landing time with what the subscriber heard — a job-file minutes old with no poke received
is a named degraded note on the wall, whether the hook was auto-disabled, rate-limited by
ntfy (measured on the forge, 2026-08-16: the hook's `alert_status` stayed green) or the
subscriber was down. The hourly grid scan remains as the reconciler; relaxing it is a
separate decision after the fast path is proven on real recordings.

Landed in two parts: the estate half (this amendment — grant, pod address pin, hooks),
then the subscriber in `app/obsidianai` with its own image and pin cycle.

## Amendment 2026-09-06 — a vault that cannot be synced fails the job

The Stage-3 note above left one sibling unfixed: the conflict-branch return to `main`
(`_create_conflict_branch`) reset the clone without `GIT_LFS_SKIP_SMUDGE`, so on the
unsplit meeting-minutes vault a refused push (two sessions landing at once, 2026-09-06)
ended in a half-done reset — a stranded commit on a dirty tree, which the 2026-09-04
stranded-commit rebase then refused on every pull. The handler treated the failed sync as
a log line and ran the job on the stale tree: "already done" for job-files it could not
see, a scope violation for files the aborted reset had left. Three rules now, in
`worker/vault/git_ops.py` and `handlers/recording.py` ([[obsidianai-recording-clone-heal]]):
every bookkeeping move of a vault's worktree skips the smudge; a tree that cannot
fast-forward is reset hard and cleaned (stranded commits parked on a local
`ai/stranded-<stamp>`, named in the journal); and a recording job whose vault did not sync
fails by name — the scanner re-enqueues it, and a false "done" is the one verdict it never
revisits. The recording handler also sweeps leftover dirt once before the agent runs and
refuses if it will not go. The "these vaults hold no local commits" assumption of the
Stage-3 fix was the gap: a refused push leaves one.

Same day, one more rule: the backend's escalation cap counts a job-file's failures only
since the file's current landing (`landed_at`, the scanner's read of the file's last
commit). A re-ingested session starts a fresh budget — the failures a wedged clone
charged to two sessions would otherwise have refused their re-runs forever.

## Amendment 2026-11-14 — code links every mention (session-notes-link-every-mention)

Stage 2 folded the old `wikilink` stage into the agent: it links as it writes. Since the notes moved
to the current model it links an entity once, where the note first names it — 18 of 177 mentions in
the note of 2026-11-13, where the notes before linked 91–94%. Daniel: *"Im thinking linking names
doesnt have to be an ai job. Note: linking once does the most important thing already - build the
node graph."* The notes handler now links every other mention after the run and before the landing,
in the note's own commit (`app/obsidianai/src/mention_links.py`). The warden still decides no entity:
the deleted `wikilinker.py` chose what to link from an index, this pass links only names the note's
own links already use — a link's file name and its text, which the prompt asks the agent to write
with the name the prose uses (`[[PlayerCharacter/Krakkan Tukktun|Krakkan]]`) — to the file that link
opens. Every link it writes, and every folder link the note had, carries its text, so a page reads
the same under Quartz v4 and v5. The older session notes of both campaigns are linked once by the
same code (Daniel, 2026-11-14: *"lets backfill"*).

## Amendment 2026-11-15 — the analysis is named for its session (dm-analysis-filenames)

Since 2026-06-26 an analysis was filed under its recording's code
(`2026-11-13_nvyeFfsVrvus_dm-analysis.md`), after three recordings of one day wrote one
date-named file — and the DM site titled each page with that name. Daniel's scheme (2026-11-14)
is the date, what the file is, the session's title from the players' notes and the code:
`2026-11-13_dm-analysis_Wyrmageddon_the_Unsquished_nvyeFfsVrvus.md` and its `table-dynamics` twin.
The notes and the analysis ran side by side, so the title did not exist yet when the analysis ran.

**The scanner holds an analysis until its session's notes have landed.** The `dm_analysis` profile
names, per campaign, the profile whose repository queues that campaign's notes (`notes_from`); an
analysis job-file is not enqueued while the session's notes job-file is still in that repository's
`pending/`, read from a clone fetched after the analysis job-file was seen. A hold creates no job, so
it is never a failed attempt and never pages: the recording lane's row reads only `failed/` and
`given-up/`, and the wall does not read the DM vault's queue. It is bounded — a day from the
analysis job-file's landing (Daniel: *"D4 24h is ok."*) — and the notes' landing pokes the scan,
so a held analysis starts within seconds of them. Released, the job carries the title of the one
session note whose frontmatter holds its `recording_id`: the note's filename past
`Session_<date>_`, made a plain name. Notes that failed, a missing note, two of them, a note without
a title, or a day gone by let the analysis run untitled, as `<date>_<kind>_<code>.md`. Two other
shapes were considered: the briefing's fail-soft defer, whose waits count as failures and escalate
after three; and the notes job enqueueing the analysis, where a failed notes job would drop the
analysis silently.

**The worker names, titles and replaces.** The handler names the pair, writes the `title:` line
the site shows — `2026-11-13 · DM analysis · Wyrmageddon the Unsquished`, the date first because the
site's explorer sorts pages by title (Daniel, 2026-11-15: *"DC a"*) — drops a title heading of the
agent's own, and deletes every other file of the recording in the analysis dir in the same commit,
so a recording keeps one pair. A run that did not write both documents fails its job: the files it
would replace never go with nothing in their place. The cost is time: an analysis lands after its
notes instead of beside them. The older pairs were renamed and titled by hand in the DM vault
(Daniel: *"D5 yes"*). `app/obsidianai/src/worker/recording_scan.py`, `handlers/recording.py`.

## Amendment 2026-11-30 — the session note is titled by the worker (session-notes-title-line)

Quartz v5, which builds the players' wikis since 2026-11-21, titles a page that has no `title:` line
by its file's name, so every session page showed `Session_2026-11-28_Of_Sisters_and_Sister_Ships`
and the note's own heading below it as a second title. The notes handler now writes the title line
after the link pass, in the note's own commit, as it does for the analyses since 2026-11-15:
`2026-11-28 · Of Sisters and Sister Ships`, the date first because the players' explorer sorts a
folder's pages by title (Daniel, 2026-11-30: *"D1 a"*), and drops a title heading of the agent's
own. The title is the agent's — its `title:` line, which the prompt asks for, else the heading the
note opens with, else the filename past the date — so a note run again keeps its title, as it keeps
its filename. A title that fails lands the note without the line, as a link pass that fails lands it
without its links. The older session notes of both campaigns are titled by the same code
(`app/obsidianai/src/page_titles.py`), never by re-running their notes jobs.
