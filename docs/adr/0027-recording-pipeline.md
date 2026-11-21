# 27. The recording pipeline: Craig → campaign repos → published sites

- Status: Accepted
- Date: 2026-06-12
- Deciders: Daniel
- Plan: `docs/plan-phase8-recording-pipeline.md` (the ratified architecture this ADR
  records post-build); runbook: `docs/runbook-phase8-campaigns.md`
- Amended by: 0030 (the Claude-token boundary now spans the estate's AI pods —
  `app/claude` + `app/obsidianai` share the one token; CI still never holds it)
- Amended by: 0084 (2026-09-09 — the whisper call no longer forces `language=de`, and
  transcription runs on the R9700 with the CPU as the loud fallback)

## Context

The old transcription pipeline (dnddiscordtranscriptionpipeline: n8n + Nextcloud
job files + a long-running processor on a pet host) died with the ManahelmEnd
estate. Phase 7/8 rebuilt its substrate as estate primitives — whisper pod,
Craig + universal exporter onto `/tank/recordings`, the in-house GitLab with a
build runner — and the Phase-7 dnd-worker proved the transcription contract as
a drop-folder watcher. What remained was the production shape: how sessions
become notes and published sites with **zero manual steps**, durable artifacts,
and the LLM notes stage (the single biggest value step — never cut) inside the
estate's security model (mesh-only, P2P encryption, no third-party TLS).

## Decision

**GitLab CI is the pipeline engine.** One template in the monorepo mirror
(`ci/recording-pipeline.yml`), included cross-project by four campaign repos
(`campaigns/` group) that carry only identity variables (CAMPAIGN /
ANALYSIS_MODE / SLUG / SITE). Jobs run on a SECOND instance-runner lane
(`manamesh-pipeline`: `run_untagged=false`, 72h timeouts, `concurrent = 2` with
`limit = 1` per lane — amends the #67 serialization note) in the dnd-worker
image, which lives on as the **pipeline tool image** (`python -m app.cli
{transcribe|notes|wikilink|analyze|finalize}`) after P3.4 retired the watcher
pod. Jobs reach whisper and the claude pod by docker-DNS alias on the
host-owned `manamesh-ci` network — no mesh policies for S2S consumers.

**Campaign repos are the durable artifact store.** Audio lives as git-LFS
(`recordings/** filter=lfs` — covers `raw.dat`, the opus original, kept as
cheap insurance), transcripts and notes as plain git, `vault/` as the
Quartz+Obsidian root with recordings/transcripts deliberately OUTSIDE it
(published sites can never leak them). `/tank/recordings` is reclassified from
archive to **staging window**: the host-side `recording-ingest` timer (msa2)
routes cooked sessions by channel substring, pushes `session/<date>_<id>`
branches (the push IS the trigger), verifies the remote ref, then deletes the
share folder — a lingering folder is the stuck-state alarm. Manual drops ride
the same door (`craig/manual/<channel-hint>/…`, mtime-quiescence-gated).

**The session branch is the unit of work and the record.** The repo is the
checkpoint store: per-track commits + stage-marker subjects (windowed by the
ingest commit — deliberate re-ingest starts fresh) make every stage
crash/cancel-resumable at ≤1 track. Stage pushes carry `-o ci.skip`; `finalize`
creates the MR and immediately merges it via API (retrying GitLab's async-
mergeability 405 race) — the MR is the session record and the conflict gate
(a real conflict leaves it open and mails Daniel: author-only pipeline mail
means his user holds custom failed+fixed-pipeline notifications on the group).
The merge commit is deliberately unskipped: it triggers `publish`.

**The claude pod is the AI boundary.** All LLM stages (notes fable/max,
wikilinker sonnet/high as its own revertable commit, DM analysis fable/max into
avernus-dm-vault via its own branch+MR) consume `app/claude` — a whisper-shaped
FIFO queue around the CLI holding the 1-year `CLAUDE_CODE_OAUTH_TOKEN` in sops
and NOWHERE else (never a CI variable). The model floor (sonnet-4-6 @ high) is
enforced server-side; the usage gate fails open (the endpoint rejects
setup-tokens) and a 503 fails the job carrying the reset time.

**Publishing is write-to-webroot, never deploy.** `publish` builds `vault/`
with a fresh pinned Quartz v4.5.2 (repo config/layout overlaid; repo
`quartz-plugins/` are transformer plugins vendored INTO
`quartz/plugins/transformers/`; the pipeline OWNS `baseUrl` by sed — repo
configs carried tailscale-era hardcodes) and rsyncs into `/var/lib/sites/
$SITE/$SLUG/` through the pipeline lane's rw mount. Two hello-class H2S pods
serve those trees RO under the wildcard, **path-routed under one name per
audience** (reversing the earlier "no landing-pages renderer" cut — the
`sites/landing` generator is its port): `dndlog.manamesh.org` (players:
avernus, pirates; `acc_dndlog`, members appended per reviewed PR) and
`vault.manamesh.org` (Daniel ONLY: avernus-dm, meetings; `acc_vault`).
Analyses never touch dndlog. Sites are backup-exempt derivations; the repos
(on /tank/gitlab, existing Kopia coverage) are the durable home.

## Consequences

- A Craig recording becomes published notes with no manual step; every
  intermediate is a reviewable commit/MR, and "regenerate" is a deliberate
  pipeline re-trigger. The whole back-catalog (14 sessions, 20¼ h of audio)
  was backfilled through the front door in one afternoon (whisper ≈ 5.4×
  realtime aggregate; dense speech ≈ 3.6×, floor 1.6×).
- Concurrent same-campaign branches conflict on regenerated entity files —
  the conflict gate catches it; resolution is delete-branch + sequential
  re-drop (runbook). Normal one-session cadence never forks concurrently.
- Sessions whose notes carry hand-added content the audio lacks (the casino
  pair) use **archive-only ingest** (ci.skip branch: audio + original
  transcript, no regeneration) — recorded in the runbook and the archive
  commits themselves.
- In-job git writes must embed the bot token in the URL: gitlab-runner 19
  injects a `url.<job-token>.insteadOf` rewrite into every checkout that
  silently defeats credential helpers (`app/dnd-worker/app/gitrepo.py`).
- Renewals (~2026-06 mints, 12-month lifetimes): `gitlab_campaigns_token`
  (group bot) and the claude pod's OAuth token come due **~2027-06** —
  re-mint, re-encrypt sops, restart the consumers.
- The dnd-worker mesh identity was retired same-day (2026-06-12, follow-up
  PR): `scar_dnd_worker`, `srv_acc_whisper` + its policy, the spent key and
  the output removed from terraform FIRST (the by-name peer data-lookup must
  leave the code before the peer leaves the mesh, or reconcile breaks), then
  the offline peer deleted via API. Nothing consumes whisper over the mesh —
  a future mesh consumer re-adds a srv_acc group+policy with its own identity.

## Addendum 2026-06-13 — Fable 5 → Opus 4.8

Anthropic removed access to Claude Fable 5. The two LLM stages that ran on it —
session `notes` and DM/player `analysis` — were repointed to **`claude-opus-4-8`**
at the same effort (**max**): the `app/claude` pod's `fable` alias became `opus`,
its default model is now `claude-opus-4-8`, and the consumer assignments in
`app/dnd-worker/app/config.py` follow. Unchanged: the **Sonnet-4-6 @ high floor**,
the wikilinker (`claude-sonnet-4-6` @ high), Opus being floor-exempt (any effort,
mirroring how Fable was treated), and the startup selftest (a one-shot
`claude-opus-4-8` round-trip at `max`). The Decision/stage text above records the
original 2026-06-12 build on Fable 5 and is left as the historical record.

## Amendment 2026-08-27 — the exporter pokes ingest (recording-pipeline-pokes)

`recording-ingest` was a 5-minute timer behind a 10-minute quiescence gate: a cooked
folder waited up to fifteen minutes to be noticed (measured 2026-08-26 on the first
wall-visible run: quiet at 20:53:44Z, collected 20:57:32Z, the bar "almost full" the
whole time). Craig's cooks arrive by atomic rename, so the gate never protected them —
it existed for the manual WebDAV door, where files trickle.

**The exporter now says when a cook is whole, and ingest listens.** The exporter writes
a `.complete` marker inside its tmpdir before the atomic rename (the marker arrives with
the folder, never ahead of it) and then writes the share-root flag
`/tank/recordings/craig/.poke`. On msa2 a systemd path unit (`PathChanged` on that flag,
`RequiresMountsFor` the share) starts `recording-ingest.service` at once, and the tick
ingests marker-bearing folders without the settle wait; the marker never reaches the
campaign repo. Manual drops carry no marker and keep the 10-minute rule; the 5-minute
timer stays as the fallback until the poke is proven on real recordings. No mesh work:
the exporter container and the host share one kernel, so the NFS client raises the
inotify event for the container's own write. The flag's content is never read (the
zero-capability poke posture of the ADR-0008 amendment).

**Failure signal:** a path unit that cannot arm lands in `failed` and msa2's health
publisher counts it; a watch that silently never fires is the shape the estate has been
bitten by (a unit `active (waiting)` for weeks), so the landing fires it once on purpose
and `recording-stats` compares a marker-bearing folder's age with the ingest service's
last start — a cook older than a minute that no ingest run followed is a named
`degraded` note, and the timer collects it.

**Relaxed 2026-08-27 (recording-pokes-relax-fallbacks).** With the poke proven on real
recordings and drilled suppressed — path unit stopped, the flag written, the timer tick
at 13:20:58Z collected the marked cook without the settle wait; the collector's
`ingest poke MISSED` note proven on a marker-bearing drill folder with both units
stopped — the fallback timer moved from 5 to 15 minutes (the deploy-poke precedent).
The manual door's bound is now 10 min quiet + ≤15 min, and the wall's ingest cell
glides to the timer's next fire ([[recording-ingest-eta-honest]]), so the longer wait
is never a silent one. The notes scanner's hourly grid was deliberately NOT relaxed:
an N-hourly epoch grid lands on 07:00 only for N ∈ {1, 7}, and ADR-0046's morning
briefing pickup rides that tick — five `git fetch`es an hour are the cheaper side of
that trade.

## Amendment 2026-10-07 — a session stuck for good is announced (recording-failure-unannounced)

A transcription that failed after its retries left one trace: a red pipeline in the campaign
repo. Since 2026-10-06 the wall shows it red for three minutes — Daniel's rule for every lane
— and only while somebody looks. The notes leg had a lasting half already, a job-file in
`recording-jobs/failed/` and one Matrix message, drawn by the same on-demand collector. So a
session could sit without its transcript or its notes with nothing on the estate saying so.

**One Gatus row says it, and stays red until somebody acts** (Daniel, 2026-10-07: a Gatus row
from a reporter on msa2 that covers a notes job moved to `failed/` as well; the publish leg is
not in it). `services_recording-lane` is pushed every five minutes by `recording-lane-reporter`
on msa2 — ADR-0033's host push in the tts-lane mold, its verdict in
`hosts/msa2/recording-lane-check`. It has a timer of its own because the wall's collector runs
only while the wall is watched.

**It asks each stage for the mark it leaves, not the pipeline list for its history.** A session
walks branch → transcript on main → job-file → notes. Stuck is: a session branch that never
merged, with no pipeline still walking; a transcript that landed with no job-file anywhere in
its queue, its pipeline having failed in `land-enqueue`; a job-file in `failed/`. Each stays
true however old it is, which "until somebody acts" needs — a list of failed pipelines is a
page that old rows fall off.

**Cleared by the act, read from the same places:** a re-run that passes; the job-file leaving
`failed/`; the session branch being deleted; or a file named for the session in the queue
repo's `recording-jobs/given-up/`, so that giving a session up never requires deleting its
audio. That last gesture was the agent's proposal and is Daniel's decision: asked whether it
is the one he wants, after both drills of 2026-10-07 had used it, he answered *"yes to all,
working as intended"*.

**Failure signals.** A GitLab that cannot be read is neither fine nor a stuck session: the
reporter pushes nothing, and the row's heartbeat — 36 minutes, since a press takes GitLab away
for a quarter of an hour — is the bound. A checker that crashes pushes red by name. The string
the row carries names a campaign, a session id and one of a fixed set of words, never a
channel, a note or an error text, because it travels to ntfy and through Mailgun (ADR-0023).

**Not covered:** the publish leg (the task `publish-refusal-unseen`), a job-file that waits in
`pending/`, and a pipeline that never leaves `pending`. Reading the row and clearing it:
`docs/dnd-pipeline/README.md`, "When the recording lane is red".

## Amendment 2026-10-07 — audio that comes back as nothing fails the transcription (transcribe-audio-comes-back-empty)

For four days in September 2026 the tool image handed whisper an LFS pointer instead of each
track. whisper answered 200 with `duration: 0.0` and no segments, the stage wrote a one-byte
transcript, the notes said nothing was said, and every step was green. The pointer is refused
before whisper since 2026-09-06; whatever else makes a real track come back as nothing would
have passed the same way.

**The symptom is refused now, not only its one known cause** (Daniel, 2026-10-07: *"I want the
guard where a track that holds real audio comes back empty fails the job"*). A track larger
than an empty container — 4096 bytes — whose answer has no segments and no length fails the
`transcribe` job, naming the track, before its checkpoint is written, so GitLab's retries ask
whisper again. The session it leaves is the recording lane's row to announce.

**A recording nobody spoke in is not a fault** (Daniel, the same day: *"nothing was said is
probably the best"*). Craig leaves a 65-byte empty track for it; that comes back as 0.0 s too,
keeps its empty transcript and gets its note, as before. What tells the two apart is what was
stored, never what came back.

## Amendment 2026-11-21 — what Craig's exporter has not delivered holds the row red too (craig-exporter-give-up-red)

The row of 2026-10-07 starts at the session branch, so it saw nothing before the share. Craig's
exporter gave a recording up for good — a cook that failed three times, a cook kitchen refused,
raw files gone before the cook — and said so only in its journal and its state file. Quieter
still, a recording it kept retrying left Craig's seven days with no mark at all, and one the bot
cut short (killed or crashed under it) lost its database row at the bot's next start while its
raw files stayed on disk, a row the exporter would never ask about.

**The lane's first stage is Craig's exporter, on the same row** (Daniel, 2026-11-21: *"D1 a)"*,
*"D2 a)"*). A recording is owed when it is not archived onto the share two hours after it ended —
after it was found, for one Craig cut short — and the exporter writes what it owes at every sweep
that could read Craig's database and its folder of raw recordings. The reporter reads that list on
msa2's disk: one token per recording, `craig:<session>:<why>`, and `craig:exporter-stalled` for a
list two hours old, because an exporter that does not sweep writes no list.

**Cleared by an act** (*"D3 a)"*): archived after the exporter's `retry`, or its `give-up`, which
keeps the raw files until Craig's expiry. Never by the expiry itself — that is when the loss
becomes permanent.

**A recording Craig cut short is cooked like any other** (Daniel, the same day: *"Cook it like any
other"*): kitchen cooks from the raw files alone, so it reaches the pipeline as its own session,
and an evening restarted after a crash gives two sets of notes.

**Failure signals.** A list that cannot be read, or holds a line the checker does not read, is
unread, like a GitLab that does not answer: nothing is pushed, and the heartbeat bounds it. The
words the exporter writes are its own; the checker holds their shape, and its suite holds them to
the runbook's table. Every way is fired in the build (`checks.craig-exporter`,
`checks.recording-lane-check-tests`); the drill that fires the live row is in
`hosts/msa2/recording-lane-reporter.nix`, and the acts are `docs/dnd-pipeline/README.md`, "When
the recording lane is red".
