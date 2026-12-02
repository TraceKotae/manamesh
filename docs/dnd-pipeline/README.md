---
consumes: [craig (files), nextcloud (files), whisper (local), gitlab (git), gitlab-runner (ci), dnd-worker (ci), obsidianai (git), dndlog (files), vault (files)]
see-also: [quartz]
adr: [0027, 0038]
---

# The D&D recording pipeline — one home for the whole chain

A Discord session recorded by Craig becomes, without anyone touching it, a
transcript, AI-written session notes, and a published campaign website. This page
is the composite system's front door: the chain in one place, each hop's transport
named, and pointers to where every piece is documented in depth. No single service
"is" the pipeline — that is exactly why this home exists (the estate graph's
composite-system case, `docs/README.md` "The estate graph").

## The chain

1. **Craig records → the share** *(files)* — the craig pod's exporter cooks the
   recording and writes it to `/tank/recordings/craig/…` through a bind mount,
   atomic-rename safe (`app/craig/exporter/`, `app/craig/README.md`).
2. **Share → campaign repo** *(git over the mesh)* — `recording-ingest` on msa2
   (`hosts/msa2/recording-ingest.nix`, a host timer, not a container) waits for
   the folder to go quiet, routes it by channel, and pushes a `session/<date>_<id>`
   branch (audio on git-LFS) to `gitlab.manamesh.org/campaigns/…`, then
   verify-deletes the share copy. **Nextcloud never transports the automated
   path** — it is the human browse view over the same bytes, and the manual
   ingest door: a hand-dropped folder under `craig-recordings/manual/` routes
   like a Craig cook (`app/craig/README.md`).
3. **Push → transcribe job** *(ci)* — the push itself triggers CI on the
   `manamesh-pipeline` runner lane. Job containers sit on the local `manamesh-ci`
   docker network with **no mesh sidecar**: they reach whisper at
   `http://whisper:8000` and GitLab by docker-DNS alias, never over the mesh
   (`ci/recording-transcribe.yml`, `ci/recording-meetings.yml` for meetings;
   stage contract and checkpoint rules: `app/dnd-worker/README.md`). The tool image is
   a nix build that `hosts/msa2/ci-images.nix` docker-loads onto msa2 whenever docker lacks it —
   no registry in the path (`app/dnd-worker/image.nix`, [[ci-tool-images-nix]]).
4. **Land + enqueue** *(git)* — the transcript lands on main and a job-file drops
   into the content repo's `recording-jobs/pending/` — git as the queue.
5. **Agentic notes and the DM's analysis** *(git + egress)* — obsidianai's scanner
   polls the queue repos over the mesh and runs each job's Claude Code agent in a box
   of its own, handed a copy of the vault and the transcript, the model's gateway its
   only door (ADR-0095). The **notes** job writes the session note and merges the
   entities it touches into the content repo's `vault/`; the agent links each entity
   once, and the worker links every other mention of the names those links use before
   the note lands, and gives the note its title line — `2026-11-28 · Of Sisters and
   Sister Ships`, the page's one title (`app/obsidianai/README.md`). The **analysis** job —
   Avernus in the DM's mode, the pirates in the player's — writes two private
   documents into `avernus-dm-vault`'s `vault/session-analysis/`; in the DM's mode it
   first reads the session's plan and the vault's running notes, and says so when
   there is no plan. The analysis starts once its session's notes have landed — the
   scanner holds it while the notes' job-file is still queued, at most a day — and is
   named for the session: `<date>_<kind>_<Title>_<code>.md`, the title the players'
   session note carries, its page on the DM site titled
   `2026-11-13 · DM analysis · Wyrmageddon the Unsquished`; past the day, or with no
   titled note, it runs untitled. Each lands in one commit with its job-file archived
   (ADR-0038; `app/obsidianai/README.md`).
6. **Publish** *(files)* — the `vault/**` push fires `ci/recording-publish.yml`, whose
   job builds the repo with Quartz v5 on the store-built `quartz:ci` image
   (`app/quartz/README.md` — the map plugin in it) from the repo's own `quartz.config.yaml`,
   as both campaign repos are since 2026-11-21 ([[quartz-v5-campaign-sites]]).
   It fetches `vault/`'s own LFS files (images, PDFs — never the recordings), switches
   analytics off whatever the repo's settings say, builds the vault, refuses to publish if
   an LFS pointer or an analytics loader is left in the built site, and rsyncs the site
   into `/var/lib/sites/<site>/<slug>/`, which the dndlog/vault containers serve read-only —
   content updates never touch a pod (`app/dndlog/README.md`, `app/vault/README.md`).
   The meetings site is built by Quartz v5 since 2026-10-03: its job runs `quartz-publish`
   on the `quartz:ci` image (`app/quartz/README.md`), which also serves the site's fonts and
   libraries itself; every other site has followed it since 2026-11-21 ([[quartz-v5]]).

Channels: *(files)* = a shared filesystem hop, *(git)* = a repo push/poll,
*(local)* = the `manamesh-ci` docker network, *(ci)* = a GitLab CI trigger or the
runner lane itself, egress = plain internet through a pod's own netns.

## Deliberately NOT in the path

- The `app/claude` generate pod — retired from this chain by ADR-0038 (its
  `manamesh-ci` alias survives, unused by any live recording template);
  `ci/recording-pipeline.yml`, the pre-0038 template, is kept as record — still included
  by avernus-dm-vault, obsidianbuddy, manamesh-vault and research-de for its `publish` job
  (read 2026-09-03; research-de since 2026-09-24), its session stages dead.
- kestra and tts — no recording flows, no narration; nothing rides them today.

## When the recording lane is red

One Gatus row, `services_recording-lane`, says whether a recorded session is stuck for good:
it has stopped at a point where nothing is running any more, and it will get no transcript,
or no notes, until somebody acts. The wall shows a failed transcription red for three
minutes, and only while it is being watched; this row stays red, and pages by mail and ntfy,
until the session is re-run or given up. Every five minutes msa2 reads the list Craig's
exporter keeps of the recordings it has not delivered, and asks the campaigns GitLab about
the rest of the way (`hosts/msa2/recording-lane-reporter.nix`; the rules and what they cannot
see are the header of `hosts/msa2/recording-lane-check/recording_lane_check.py`; the
decisions are ADR-0027's amendments of 2026-10-07 and 2026-11-21). A failure in GitLab reaches
the row within about seven minutes: the reporter waits two minutes before it takes an ended
pipeline as final, and looks every five. GitLab itself also mails Daniel once when a session
pipeline fails ([`../runbook-phase8-campaigns.md`](../runbook-phase8-campaigns.md),
"Failure-email wiring"); that is a message, and this row is the state.

**A recording that never reached the share** is Craig's exporter's to deliver
([`../../app/craig/README.md`](../../app/craig/README.md), the exporter). It is owed when it
is not archived two hours after it ended — two hours after the exporter found it, for one
that Craig cut short — and its token is `craig:<session>:<what>`:

| `<what>` | What happened | Where to look |
|---|---|---|
| `cook-failed` | Kitchen's cook of it failed three times, and the exporter gave it up. | On msa2, `journalctl CONTAINER_NAME=craig-exporter`, then `CONTAINER_NAME=craig-kitchen`. |
| `cook-refused` | Kitchen refused to cook it at all — after an image move, its job API may have changed. | The exporter's journal; `app/craig/image.nix`, TO BUMP BY HAND. |
| `rec-missing` | Its raw files were gone before it could be cooked. The audio is lost. | The exporter's journal. |
| `not-archived` | No give-up, and still not on the share: the exporter keeps retrying (kitchen away, the share refusing), or Craig's seven days ran out with nothing archived. | The exporter's journal. |
| `errored` | Craig marked it errored, so it was never cooked. v3 never does (read at the pinned build). | Craig's database. |
| `skipped` | Given up for a reason this table has no word for. | `/var/lib/craig/exporter/exported.txt` on msa2. |
| `malformed-id` | The token is `craig:malformed-id`: a recording whose id is not Craig's shape, so it is named nowhere the alert travels. | `exported.txt`. |
| `exporter-stalled` | The token is `craig:exporter-stalled`: the exporter has not written its list for two hours. It is stopped or wedged, or cannot read Craig's database or its folder of raw recordings. | `docker ps -a --filter name=craig`, then the exporter's journal. |

Both acts that clear one run on msa2, and the id is the part of the session after the `_`:

- **Cook it again**: `docker exec craig-exporter /export-recordings.sh retry <id>`. The
  exporter forgets its marks and failed cooks, and the next sweep, within two minutes, cooks it
  again — while Craig still holds its raw files, for seven days. The token goes once it is
  archived. An archived recording is refused: the ingest has taken it off the share already.
- **Give it up**: `docker exec craig-exporter /export-recordings.sh give-up <id>`. It is owed
  no more and never cooked again; its raw files stay until Craig's seven days are over.

`craig:exporter-stalled` clears when the exporter writes its list again.

**Past the share**, a stuck session's token is `<campaign>:<session>:<what>`:

| `<what>` | What happened | Where to look |
|---|---|---|
| `transcribe-failed` | The transcription failed after GitLab's two retries, and the session branch never merged. | The `transcribe` job's log in the session's pipeline; it names the error. |
| `land-enqueue-failed` | The transcript could not be landed on main, or it landed and the job-file that asks for notes was never written: GitLab refused its push, could not be reached, or main moved under it four times in a row (a main that moved once is the job's own to retry). | The `land-enqueue` job's log. |
| `pipeline-failed` | The pipeline failed and none of its jobs says why. | The pipeline. |
| `canceled` | Somebody cancelled the pipeline and nothing ran after it. | — |
| `no-pipeline` | The branch was pushed and no pipeline ran for it within fifteen minutes. | The runner lane: `gitlab-runner-verify` on msa2, the `hosts_msa2` row. |
| `not-landed` | The pipeline passed and the branch is still not merged. | The `land-enqueue` job's log. |
| `notes-failed`, `analysis-failed` | obsidianai tried the job three times and moved its file to `recording-jobs/failed/`. | The worker's journal; `jobs` in obsidianai's database keeps each attempt's error. |

The row turns green again by itself, at the reporter's next look, once one of these is true:

- **The session was re-run and passed.** For a transcription: Retry on the failed job in
  GitLab, or the re-ingest in [`../runbook-phase8-campaigns.md`](../runbook-phase8-campaigns.md).
  For notes: move the file from `recording-jobs/failed/` back to `recording-jobs/pending/` on
  main; its failures are counted afresh from that commit (ADR-0038).
- **The session was given up, and keeps its audio.** A file named for the session,
  `recording-jobs/given-up/<date>_<id>`, with any content, on main of the repo that holds
  the queue — the campaign's content repo, and for meetings the one repo. For notes,
  deleting the file from `failed/` does the same.
- **The session branch was deleted.** If it never merged, that takes its audio with it.

**When GitLab or the exporter's list cannot be read, the row says nothing** — neither red nor
green — because a press takes GitLab away for a quarter of an hour, and a row that paged for
that would be ignored. If it lasts 36 minutes the row turns red as a missed heartbeat. The
reporter's journal on msa2 says which read failed, and which of its three answers every run
gave: `journalctl -u recording-lane-reporter`.

What the row does not see: a recording Craig never wrote a row or raw files for, a job-file
that waits in `pending/` (obsidianai down, the usage gate, a long queue — the wall names it
while it is watched), a pipeline that never leaves `pending`, and a publish that was refused
(the task `publish-refusal-unseen`).

## Holding a recording back

Nothing in the chain asks before it publishes: a recording made in a campaign's channel is on
that campaign's players' site within the hour, and the entity pages its notes touch are
rewritten with it. What reaches those pages then travels: every later notes run reads the vault
and can retell it — a character's secret from a 2026-04-11 recording of one player alone reached
the session note of 2026-11-28 that way ([[session-notes-keep-secrets]]). To keep one back — a
conversation the players are not to read yet — let it run and take its notes back off the site,
so that everything the chain makes of it is kept for the day it is folded in (Daniel,
2026-11-28):

1. **Let the session run.** Its audio and transcript land on main of its `-recordings` repo,
   which only Daniel and the campaign bots can read (both repos, measured 2026-11-28). Its notes
   land on the content repo's main and are on the site at once — for 54 s on 2026-11-28, until
   the revert below was published.
2. **Wait until the analysis is titled.** obsidianai's scanner reads the title from the players'
   session note when it releases the analysis, and logs
   `its notes have landed in <campaign>; titled '<Title>'` (`journalctl -M obsidianai` on msa2).
   A revert before that line leaves the analysis untitled.
3. **Revert the notes commit's `vault/` part, never the whole commit.** The same commit moves its
   job-file from `recording-jobs/pending/` to `done/`; a whole revert moves it back, and
   obsidianai writes the notes, and publishes them, again.
   `git diff --binary <notes>^ <notes> -- vault/ | git apply -R --index`, check that nothing
   outside `vault/` is staged and that `vault/` equals the notes commit's parent, and push to
   main: its publish takes the notes off the site. The repo's history keeps them, readable by
   its members — a player among them.
4. **A task on the board holds the release**, so the hold outlives the session that made it.

To fold it in, revert the revert — or, once the vault has moved under it, merge from the notes
commit by hand; it publishes like any session. A session note written before 2026-11-30 has no
title line: give it one in the same commit, by the code the notes handler uses
(`app/obsidianai/README.md`, "A session note carries its title line"). The DM's analysis lands in `avernus-dm-vault` in a
commit of the same shape, its job-file moved in it too: when the DM is not to read it yet either,
its `vault/` part is reverted the same way once it has landed, and folded in with the notes
(Daniel, 2026-11-28).
Ingest routes by channel, so a recording made in another campaign's channel sits in that
campaign's repo and would be written up with that campaign's roster, on its site: such a
recording goes in again through the manual door under its own campaign's name
(`app/craig/README.md`) first, and its first branch goes once the new one is verified.

**To stop one before anything runs** — while it is decided, say — cancel the session's pipeline
in its `-recordings` repo before `land-enqueue`. The audio stays on its `session/<date>_<id>`
branch, its only copy once ingest has cleared the share, so that branch is never deleted. A
cancelled session pages from the recording-lane row within about seven minutes unless a file
`recording-jobs/given-up/<date>_<id>` lies on main of the content repo (above), its text and
commit saying only that the recording is held. A new pipeline on the branch (the manual kick in
[`../runbook-phase8-campaigns.md`](../runbook-phase8-campaigns.md)) lets it run on; the marker
goes once the branch has merged.

## Operating notes

- End-to-end latency is no longer the portal's hourly scan: the exporter pokes ingest and
  the enqueue pokes the portal (`recording-pipeline-pokes`,
  landed 2026-08-27 — cook to obsidianai queue measured at 48 s; the timer (15 min) and the hourly
  scan remain as fallbacks, see `recording-pokes-relax-fallbacks`).
- **Who plays whom.** A transcript names each speaker by Discord username; the notes and the
  DM's analysis turn a username into a character from one roster, `_rosters.md` in obsidianai's
  prompts (`app/obsidianai/src/worker/claude/prompts/`), which both recording prompts take in at
  every job. A new player, or a new character, is one line there, under its campaign — a landing
  of this repo. A player who joins only now and then is marked a guest there, and the analysis
  does not read a guest's coming and going as a change at the table. The campaign repos' own
  `prompts/` folders, the old pipeline's and read by nothing since ADR-0038, were deleted on
  2026-11-13.
- **The prep the analysis reads.** One plan per session in `avernus-dm-vault`'s `vault/plans/`,
  named for the day the session is played, `session-<YYYY-MM-DD>.md` — the DM assistant writes
  it so. The analysis finds the plan by its recording's date alone: a plan named otherwise is not
  found, and the analysis says it had none.
- Campaign-repo bootstrap (groups, tokens, runners — one-shot GitLab-side state):
  [`../runbook-phase8-campaigns.md`](../runbook-phase8-campaigns.md).
- Decisions: ADR-0027 (the pipeline), ADR-0038 (agentic notes, the current
  shape); ADR-0027's in-CI LLM description is superseded by 0038's amendments.
