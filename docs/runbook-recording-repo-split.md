# Runbook — campaign content/pipeline repo split (ADR-0038, Stage 0)

One-shot GitLab-side migration that splits each PLAYER campaign into a **content**
repo (the publishable `vault/` + the `recording-jobs/` queue; agent- and
player-editable) and a **`-recordings`** repo (LFS audio + `transcripts/` + the
transcribe CI). The agentic recording pipeline (ADR-0038, `docs/plan-agentic-recording-notes.md`)
builds on this shape. Git/Nix declare the rest (the templates, the ingest); this doc
is the live-repo state, recoverable by re-running.

**Principles**
- The **content repo keeps its name** (`descent-into-avernus`, `pirate-campaign`) — so
  player access, the published-site URL, and obsidianai's `_player` mount need NO
  repoint.
- **`vault/` stays the content root** — the repos are already there (the P2.3 import did
  `git mv content vault`); Quartz already builds `vault/`. No `content/` rename.
- **Non-disruptive**: `git rm -r recordings/ transcripts/` on the content repo (NOT
  `git filter-repo` — a history rewrite would force every player to re-clone). Old audio
  stays as harmless LFS pointers in history (prunable later if ever worth it).
- The **`-recordings` repo seeds light**: the current `transcripts/` (small — lets the
  agent re-note the back-catalog) + the transcribe stub. Historical AUDIO is left in the
  content repo's history (insurance, ADR-0027) — not migrated. New audio accumulates in
  `-recordings` going forward.
- **`avernus-dm-vault` and `meeting-minutes` are NOT split here** — the DM vault is
  already content-only, and meetings was folded into the portal in **Stage 3** as the
  SINGLE-repo case (content == recordings == `meeting-minutes`, no split: it's
  Daniel-only with one plain summary, so the split's benefits don't apply). Stage 3
  swapped meeting-minutes' CI to `ci/recording-meetings.yml` (transcribe +
  land-enqueue + publish in one workflow) + loosened its `main` to push:Maintainers +
  added its `recording-jobs/` queue — see ADR-0038's Stage-3 amendment. (`app/claude`
  itself was NOT retired — Daniel keeps it to repurpose; the old
  `ci/recording-pipeline.yml` stays, its dead stage jobs inert.)

**Notes-gap.** Between this split and Stage 2 (portal path live), new sessions are
*transcribed* but not auto-noted. Run this when no session is imminent; re-note any gap
session by enqueuing it once the portal path is up.

PAT: mint the short-lived admin PAT on msa2 exactly as in
`docs/runbook-phase8-campaigns.md` (`/tmp/glpat`, 0600, never printed).
`API=https://gitlab.manamesh.org/api/v4`, `PAT=$(cat /tmp/glpat)`, `GID`=campaigns group
id, in every call. Push auth = the campaigns group token (`https://oauth2:<token>@…`).

## Ordered steps (the order is load-bearing)

For each player campaign `C` ∈ { descent-into-avernus, pirate-campaign } (CAMPAIGN
`avernus` / `pirates`):

**A. Create the `-recordings` project (empty).** The group token, the `CAMPAIGNS_BOT_TOKEN`
CI var, and the job-token allowlist to `manamesh/manamesh` are all GROUP-level — the new
repo inherits them.
```
curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/projects" \
  --data "name=$C-recordings&namespace_id=$GID&visibility=private&initialize_with_readme=false"
curl -XPUT  -H "PRIVATE-TOKEN: $PAT" "$API/projects/campaigns%2F$C-recordings" \
  --data "build_timeout=259200&only_allow_merge_if_pipeline_succeeds=false&merge_method=merge"
```

**B. Seed `-recordings`** (from nixmain, a `/tmp` worktree — NEVER inside the Nextcloud
tree). The content repo still has `transcripts/` at this point (D removes it later):
```
GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 https://oauth2:<token>@gitlab.manamesh.org/campaigns/$C.git /tmp/$C
mkdir /tmp/$C-recordings && cd /tmp/$C-recordings && git init -b main
cp -a /tmp/$C/transcripts . 2>/dev/null || true
printf 'recordings/** filter=lfs diff=lfs merge=lfs -text\n' > .gitattributes
cat > .gitlab-ci.yml <<'YML'
include:
  project: manamesh/manamesh
  ref: main
  file: ci/recording-transcribe.yml
variables:
  CAMPAIGN: avernus      # <-- avernus | pirates
YML
git add -A
git -c user.name=split -c user.email=split@msa2 commit -m "seed $C-recordings (transcripts + transcribe CI; ADR-0038 split)"
git push https://oauth2:<token>@gitlab.manamesh.org/campaigns/$C-recordings.git HEAD:main
```
(`-recordings` is an internal ops repo — leave `main` unprotected; only the bot + CI
touch it, and `session/*` is unprotected as before.)

**C. Land the monorepo PR** (this branch) — new `ci/recording-transcribe.yml` +
`ci/recording-publish.yml`, and the `hosts/msa2/recording-ingest.nix` repoint
(→ `$C-recordings`). **Merge only after A+B** (an ingest tick before the repos exist is a
benign no-op — folder stays, retries). After merge: `systemctl start gitlab-mirror.service`
on msa2 so campaign `include:`s resolve the new templates; deploy-pull applies the ingest
repoint (~5 min).

**D. Switch the content repo to publish-only + drop the audio** (per campaign, via an MR —
`main` is protected). The push touches no `vault/**`, so it does not trip publish:
```
# in a /tmp clone of $C, on a branch:
cat > .gitlab-ci.yml <<'YML'
include:
  project: manamesh/manamesh
  ref: main
  file: ci/recording-publish.yml
variables:
  SLUG: avernus          # unchanged per-repo values (avernus/pirates -> dndlog)
  SITE: dndlog
  CAMPAIGN: avernus
YML
git rm -r recordings transcripts
git commit -am "split: drop recordings/transcripts (now in $C-recordings) + publish-only CI (ADR-0038)"
# push branch -> MR -> merge to main
```

**E. Verify**
- Drop a test session for `C` → lands as `session/*` on **`$C-recordings`** → `transcribe`
  runs there → `transcripts/<s>/transcript.txt` committed.
- Push a trivial `vault/` edit on the **content** repo → `publish` builds → `dndlog/<SLUG>`
  updates.
- The content repo working tree has no `recordings/` / `transcripts/`.

## The `recording-jobs/` queue whitelist (ADR-0038 Stage 2 — load-bearing on a new repo)

The content repos use an **ignore-all-then-whitelist** `.gitignore` (`*` + `!*/`, then an
explicit `!` per tracked path). The git-as-queue (`recording-jobs/pending|done|failed/`)
is **outside `vault/`**, so the whitelist MUST admit it or the queue silently breaks:
```
!recording-jobs/
!recording-jobs/**
```
Two commit paths write the queue and BOTH mishandle an un-whitelisted `recording-jobs/`:
- **CI land+enqueue** (`app/dnd-worker/app/cli.py::cmd_land_enqueue`) `git add`s the
  explicitly-named `pending/<s>__notes.json` → an ignored explicit path **exits 1**, so the
  stage *crashes* on a cryptic "paths are ignored" (not obviously a .gitignore problem).
- **Portal commit** (`app/obsidianai/.../git_ops.py::commit_and_push`) does `git add .` →
  an ignored NEW file is **silently skipped**, so the `pending→done` archive copy never
  commits (idempotency still holds — the file leaves `pending/` — but the audit trail is
  lost with no error).

⚠️ Both paths are masked in two ways that hide this in testing: the **commits API bypasses
`.gitignore`** (so seeding a job-file via `glab api … /repository/commits` works regardless),
and clean bare test repos have no `.gitignore` at all. It only bites a real freshly-split
repo. (This was caught live on 2026-06-25 and the two live repos were fixed in place.)

**Hardening backstop (so the whitelist is defense-in-depth, not the only thing standing):**
both paths now **force-stage** the queue — `cmd_land_enqueue` calls `gitrepo.commit(…,
force=True)` and asserts the job-file is tracked afterwards (else `StageError` naming this
whitelist); `commit_and_push(force_paths=("recording-jobs",))` force-adds the archive. So a
forgotten whitelist no longer breaks enqueue — but **keep the whitelist anyway**: it's the
clean state, keeps the files visible to normal `git status`/`add`, and is what step D / a new
content repo should ship. `vault/` is deliberately NOT force-staged (it has intentionally
ignored sub-paths like `.obsidian/workspace.json`).

Verify on any content repo: `git -C <clone> check-ignore -v recording-jobs/pending/x.json`
should exit **1** (not ignored).

## Rollback
Revert the monorepo PR (ingest points back at `$C`; content repos keep their old CI stub
if D not yet done). The `-recordings` repos can be left dormant or deleted. D's `git rm`
is a normal revertible commit. Nothing here rewrites history.

## Follow-ups
- Add `ci/recording-transcribe.yml` to the CI **pin-bot PIN_MAP** for `dnd-worker` (so
  re-pins keep it current; ADR-0031).
- Stage 2 adds the `land+enqueue` step to `recording-transcribe.yml`, the content-repo
  `recording-jobs/` queue, and the portal profiles/handler/scanner.
- Per-campaign analysis (`ANALYSIS_MODE`) is confirmed against the live stubs in Stage 2
  (the 2026-06-12 bootstrap had avernus=`dm`, pirates=`none`).
