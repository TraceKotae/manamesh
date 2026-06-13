# Plan — Phase 8 item 2: the recording pipeline (Craig → Quartz), on GitLab CI

**BUILT — all gates passed 2026-06-12** (P0–P5, #76–#105 + the backfill; ADR-0027
is the post-build record, `docs/runbook-phase8-campaigns.md` the ops manual).
Kept as the ratified decision register; deviations are documented in ADR-0027
("intent-preserving" calls: immediate-API-merge for MWPS, landing renderer
reversal, archive-only ingest for curated-note sessions).

Ratified with Daniel 2026-06-11/12 across the Craig close-out session. This doc
BINDS the agreed architecture; build sessions enter plan mode against it and
resume at the first unpassed gate (the implementation-checklist convention).
Rough by design — mechanics get planned per phase, decisions here are settled.

## The ratified architecture (decision register)

1. **GitLab CI IS the pipeline engine** (Daniel's pivot — supersedes the
   daemon-worker promotion plan and the checklist item-2 wording). Every run is
   a visible pipeline with per-stage retry; failure emails ride the #66 Mailgun
   SMTP. ADR-0020 untouched: this is an app workflow, never the deploy path.
   GitLab down ⇒ recordings queue on the share, catch up later.
2. **Audio lives in the campaign repos via git LFS** (Daniel; accepted repo
   growth ≈ a few GB/month). LFS objects land on /tank/gitlab (existing Kopia
   source). Players get recordings with the repo — the Nextcloud mount is
   admin+daniel-scoped, so the repo is the player-facing home.
3. **Transcript lives in git ONLY** — Phase 7's transcript-into-share-folder
   behavior retires with the drop-folder worker.
4. **Delete from the share once landed in GitLab** (Daniel). `/tank/recordings`
   is reclassified archive → **staging** (Kopia declaration reversed to exempt;
   the campaign repos are the durable home, covered by the existing gitlab
   sources). A stuck push = folder visibly stuck in Nextcloud.
5. **The Nextcloud mount stays** — "no mesh access needed, upload can't fail":
   it is the manual-ingest door (a hand-dropped session folder routes like a
   Craig cook) and the staging window.
6. **Ingest = host-side scanner on msa2** (gitlab-mirror unit pattern), NOT the
   craig exporter ("Craig is Craig" holds; msa2's existing `srv_acc_gitlab`
   grant covers git+LFS push; routing-map changes never restart the craig pod).
   Routing by channel name: contains `avernus` → descent-into-avernus,
   `pirate` → pirate-campaign, else → meeting-minutes (the old
   CHANNEL_CAMPAIGN_MAP, fallback included); map = config in this monorepo.
7. **Branching: per-session branches + auto-MR; develop is RETIRED.** Ingest
   pushes `session/<YYYY-MM-DD>_<id>` off main; ONE pipeline runs all stages on
   that branch (each stage pulls the branch tip, commits its artifact with
   ci.skip; per-track transcript checkpoint commits make a runner restart lose
   one track, not 20 h); pipeline end auto-opens an MR with
   **merge-when-pipeline-succeeds on EVERY repo** (Daniel: auto-merge for
   everything). The MR is the session record + the conflict gate (wikilinker
   vs. concurrent vault edits ⇒ merge stops, email, human resolves). Publish
   runs on main ⇒ the sites only ever show merged state.
8. **Separate campaign repos, ONE pipeline template** in this monorepo
   (campaign repos `include: project: manamesh/manamesh` from the mirror +
   ~5 lines of vars: CAMPAIGN, flags). Audience/visibility = repo membership;
   each vault opens standalone in Obsidian.
9. **Repo layout hides pipeline artifacts** (Daniel: raw audio + raw transcript
   yield little value rendered): `vault/` = the Quartz AND Obsidian root;
   `recordings/`, `transcripts/`, manifest live OUTSIDE it. Notes land in
   `vault/sessions/`.
10. **app/claude — Claude-as-a-service pod** (Daniel: "everything could just
    consume claudes ai"; whisper-pattern S2S). The 1-year
    CLAUDE_CODE_OAUTH_TOKEN lives in sops ON THE POD — never a GitLab CI
    variable. FIFO queue serializes all Claude use; the old usage_gate becomes
    server-side (window exhausted ⇒ requests held, like whisper's busy queue).
    CI jobs reach it via a `manamesh-ci` network alias (the #22 trick — no
    mesh policy); future mesh consumers get a srv_acc policy when they exist.
11. **Models** (verified 2026-06-12 on Fable 5; Opus 4.8 since 2026-06-13 —
    Fable access removed): notes + dm_analysis = `claude-opus-4-8` at effort
    **max**; wikilinker = `claude-sonnet-4-6`.
    **FLOOR (Daniel): never below Sonnet at default (high) effort** — the pod
    enforces the floor server-side. Model pinned via the `--model` CLI flag
    (deterministic; env vars proved unreliable historically); effort via pod
    settings with the /effort-in-prompt trick as tested fallback; **the pod
    self-verifies model+effort at startup** (`claude -p --output-format json`
    reports the model used).
12. **Quartz hosting:** campaign sites path-routed under ONE public FQDN —
    `dndlog.manamesh.org/avernus/`, `/pirates/` — with **ONE reusable
    landing page at `dndlog.manamesh.org`** (Daniel; supersedes both the
    subdomain-routing idea and the old "no landing-pages renderer" cut).
    Port source = `landing-pages.git` (ManahelmEnd backup): profiles.yaml +
    template.html + per-site pictures + render.py. Same template instanced for
    the **private pod** (`vault.manamesh.org`: avernus-dm, meetings).
    Single-label FQDNs ⇒ the existing `*.manamesh.org` wildcard covers
    everything, NO cert change. Publish writes built sites to
    `/var/lib/sites/<site>/` (msa2 NVMe) via a pipeline-runner mount; pods
    serve RO bind-mounts ⇒ content updates need no pod restart and no deploy.
    Sites = derived artifacts ⇒ backup-exempt.
13. **Repos import from the ManahelmEnd bare backups WITH full history**
    (descent-into-avernus, pirate-campaign, meeting-minutes,
    avernus-dm-vault — the dm_analysis target), into a `campaigns/` GitLab
    group (group token = the bot identity; protected main; bot pushes only
    session/*). One migration commit each: vault/ layout + lfs attributes +
    the include-stub CI file.
14. **ADR-0027** records all of this (and the share-staging reversal +
    campaign-repos-are-GitLab-primary + the runner-lane amendment to #67).

Out of scope (later items): LiveKit, Foundry, Synapse/obsidianai; friend
onboarding to acc_dndlog beyond the group's existence.

## Phases & gates

### P0 — app/claude: the AI service pod
Pipeline-built image (claude-code CLI + thin FastAPI queue wrapper — port the
queue shape from app/whisper, the prompt mechanics from the old ollama.py /
claudecode-stack); sops secrets (token); sidecar (scar_claude identity-only)
joining `manamesh-ci` with alias `claude`; FIFO queue; usage-gate-as-queue
(verify the oauth usage endpoint accepts the setup-token — fallback: fail-fast
with reset time in the error); model/effort policy + Sonnet/high floor
enforced server-side; startup selftest asserts the model.
**Gate:** a CI job and msa2 both get a real Fable-5 response with the model id
verified from CLI JSON metadata; a below-floor request is rejected; /health
shows queue depth + window state; estate green.

### P1 — pipeline substrate: runner lane + aliases + sites mount
Second `[[runners]]` entry tagged `pipeline` (global concurrent=2, limit 1 per
lane — 20 h transcribes never block image builds; amends #67's intent),
long job timeout (72 h-class), mounts `/var/lib/sites:rw` into its jobs;
whisper compose joins `manamesh-ci` with alias `whisper` (one pod restart);
`/var/lib/sites` tmpfiles.
**Gate:** a `pipeline`-tagged test job reaches whisper + claude via aliases and
writes /var/lib/sites, while a simultaneous build-lane job runs UNBLOCKED
(the lane split proven); whisper still serves its mesh consumers.

### P2 — campaign repos + ingest (the share becomes staging)
Import the 4 bare repos (full history) into `campaigns/`; per-repo migration
commit (vault/ layout, `recordings/** filter=lfs`, include-stub
.gitlab-ci.yml, CAMPAIGN var); group access token (sops); protected main;
auto-merge settings. Ingest timer on msa2 (`hosts/msa2/`, OnActiveSec):
scan → route → session branch (shallow clone + LFS push over srv_acc_gitlab)
→ verify remote → DELETE share folder; state file + repo-existence guard;
routing map in the monorepo. Reverse the /tank/recordings backup declaration
(craig README + checklist note).
**Gate:** a real Craig session lands as `session/<date>_<id>` in the RIGHT
repo (LFS audio + manifest, history intact above it) and the share folder is
gone; a Nextcloud-hand-dropped folder ingests too; an unmapped channel routes
to meeting-minutes; old notes still present in each imported repo.

### P3 — the pipeline template: transcribe + notes + auto-merge
`ci/recording-pipeline.yml` in the monorepo (included from the mirror).
Transcribe job: tool image reusing the oracle-tested Phase-7 code verbatim
(whisperclient.py + transcribe.py grown a CLI entrypoint; tolerate both
`<n>-<user>.flac` and bee1's `_0` suffix), GIT_LFS_SKIP_SMUDGE + targeted
`lfs pull`, per-track POSTs to whisper via alias, per-track checkpoint
commits (ci.skip), merge/corrections/collapse → `transcripts/<session>/`.
Notes stage: claude pod (Fable max; prompts ported from the old prompts/ +
ollama.py) → `vault/sessions/<date>.md` + entities; wikilinker (Sonnet);
dm_analysis (CAMPAIGN==avernus only → pushes to avernus-dm-vault via the
group token). Every stage skips if its artifact exists (repo = checkpoint
store). MR auto-open + merge-when-pipeline-succeeds; conflict ⇒ email.
The Phase-7 drop-folder worker pod retires here (enable=false; its image
lives on as the transcribe tool).
**Gate:** one real session runs session-branch → transcript → Fable notes →
auto-merged to main with ZERO manual steps; a mid-transcribe job kill resumes
losing ≤1 track; a forced failure produces the Mailgun email; meeting-minutes
runs the same template with dnd-only stages skipped.

### P4 — publish: Quartz + the reusable landing + two H2S pods
Quartz build stage on main → site → rsync to `/var/lib/sites/<site>/`.
Landing: port landing-pages.git (template.html + profiles.yaml + pictures +
render.py) as the ONE reusable generator; instance 1 = dndlog (links + images
for avernus, pirates), instance 2 = private (avernus-dm, meetings).
Two pods: `app/dndlog` (acc_dndlog — friends) + `app/vault` (Daniel-only),
hello-pattern nginx + wildcard, DNS records, path-routed sites (Quartz
baseURL subpaths).
**Gate:** merge on a campaign main ⇒ the site updates at
`dndlog.manamesh.org/<campaign>/` with NO deploy and NO pod restart; the
landing shows both campaigns with pictures; private sites resolve+serve for
Daniel and connect-fail for an out-group peer; meeting-minutes renders only
on the private pod.

### P5 — ADR-0027 + close-out
ADR-0027 (engine, LFS, session-branch/auto-merge, staging reversal, claude
pod + token boundary, GitLab-primary campaign repos, runner lanes); checklist
item-2 tick with gate evidence; README/memory sync; #67 note amended.
**Gate (= the item's end-to-end criterion):** a fresh Craig recording session
becomes reviewed-and-published session notes at dndlog.manamesh.org with no
manual step; estate green after every switch.

## Open for plan mode (deliberately NOT decided here)
- claude pod API contract (endpoint shape, streaming vs long-poll, system/
  prompt fields) + exact queue/timeout numbers; usage-endpoint compat result.
- Transcribe tool: evolve dnd-worker image vs sibling image (same source).
- Landing generator placement (monorepo app/ config vs its own tiny repo) and
  whether CI builds it per-publish or it's near-static.
- GitLab import mechanics (project import vs push of the bare repo), group
  layout, per-repo Quartz config sharing.
- Job timeout / runner concurrency exact values; LFS clone tuning.
- Manual-drop folder convention details (naming guidance surfaced in the
  Nextcloud mount README).
