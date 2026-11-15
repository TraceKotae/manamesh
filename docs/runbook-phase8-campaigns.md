# Runbook — campaign repos bootstrap + import (Phase 8 item 2, P2.2/P2.3)

One-shot GitLab-side state that the recording pipeline
(`docs/plan-phase8-recording-pipeline.md`) builds on. Everything here is
runtime state on the GitLab pod (like craig's Discord-portal config): created
once, documented here, recoverable by re-running. Git/Nix declare everything
else (the template, the ingest, the runners).

All API calls run **from msa2** (it reaches `gitlab.manamesh.org` via
`srv_acc_gitlab`) with a short-lived **admin PAT** kept at `/tmp/glpat`,
0600, never printed:

```bash
# mint (rails console boots ~40s):
ssh root@msa2 'umask 077; docker exec -i gitlab gitlab-rails runner - > /tmp/glpat <<RUBY
u = User.find_by_username("root")
t = u.personal_access_tokens.create!(name: "phase8-bootstrap", scopes: ["api"], expires_at: 7.days.from_now)
puts t.token
RUBY'
# revoke when P2 closes:
ssh root@msa2 'PAT=$(cat /tmp/glpat); curl -s -XDELETE -H "PRIVATE-TOKEN: $PAT" \
  https://gitlab.manamesh.org/api/v4/personal_access_tokens/self; rm /tmp/glpat'
```

## P2.2 — bootstrap (ordered; the order matters)

`API=https://gitlab.manamesh.org/api/v4`, `PAT=$(cat /tmp/glpat)` in every call.

1. **Group** `campaigns` (private):
   `curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/groups" --data "name=campaigns&path=campaigns&visibility=private"` → note the group `id` (GID).
2. **Four empty projects** (NO readme — the import pushes full history):
   for `descent-into-avernus pirate-campaign meeting-minutes avernus-dm-vault`:
   `curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/projects" --data "name=<repo>&namespace_id=$GID&visibility=private&initialize_with_readme=false"`
3. **Group access token** = the pipeline's bot identity (Maintainer: pushes
   session/* + checkpoints, opens/merges MRs, pushes dm-vault analysis):
   `curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/groups/$GID/access_tokens" --data "name=campaigns-bot&scopes[]=api&scopes[]=write_repository&access_level=40&expires_at=<+12 months>"`
   → token printed ONCE → `/tmp` → sops `gitlab_campaigns_token` (same file as
   `gitlab_mirror_token`; P2.4 wires it) → **calendar: renew in 12 months**.
4. **Group CI variable** so pipeline jobs can push checkpoints (CI_JOB_TOKEN
   cannot push) and call the API:
   `curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/groups/$GID/variables" --data "key=CAMPAIGNS_BOT_TOKEN&value=<token>&masked=true&protected=false"`
   **masked yes, protected NO** — session/* branches are unprotected refs.
5. **Bot user → Reporter on manamesh/manamesh** (the cross-project `include:`
   resolves as the pipeline user — the bot that pushed the session branch):
   `BOT_UID=$(curl -H "PRIVATE-TOKEN: <group token>" "$API/user" | …id…)`,
   then `curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/projects/manamesh%2Fmanamesh/members" --data "user_id=$BOT_UID&access_level=20"`.
6. **Job-token allowlist**: campaign jobs pull the tool image from
   `registry.manamesh.org/manamesh/manamesh/*` with `CI_JOB_TOKEN`, which is
   denied cross-project unless allowlisted:
   `curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/projects/manamesh%2Fmanamesh/job_token_scope/groups_allowlist" --data "target_group_id=$GID"`
7. **Per-project settings** (each of the 4):
   `curl -XPUT -H "PRIVATE-TOKEN: $PAT" "$API/projects/campaigns%2F<repo>" --data "build_timeout=259200&only_allow_merge_if_pipeline_succeeds=false&merge_method=merge"`
   - `build_timeout=259200` — effective job timeout is min(project, runner);
     the default 1h would kill a 20h transcribe.
   - `only_allow_merge_if_pipeline_succeeds=false` — **load-bearing**: the
     finalize job merges its own MR while its own pipeline is still running.
8. **Protect main only AFTER each import push** (P2.3) — protection first
   would bounce the history push.

## P2.3 — import the four repos (from nixmain; single push each)

Backups: `…/Backups/ManahelmEnd/gitlab-backup/Daniel/<repo>.git` (bare).
Push auth: `https://oauth2:<group token>@gitlab.manamesh.org/campaigns/<repo>.git`.

Per repo: clone the bare backup locally (a /tmp worktree — NEVER inside the
Nextcloud tree), pick the new main, apply ONE migration commit, push once,
then protect main.

**Branch pick:** old default was `develop` on descent-into-avernus +
pirate-campaign (the old pipeline committed notes there). Take whichever of
main/develop is strictly ahead (`git log --left-right --count main...develop`);
if genuinely diverged, merge develop into main locally and Daniel eyeballs the
result. meeting-minutes + avernus-dm-vault are main-only.

**The migration commit** (message tagged `[skip ci]`, belt-and-braces over the
stub):

| change | detail |
|---|---|
| `vault/` layout | avernus/pirates: `git mv content vault` (`.obsidian` moves with it). minutes: root `*.md` → `vault/`. dm-vault: root vault files (`content/`→merge, `session-analysis/`, `plans/`, `scenes/`, `*.md`, `.obsidian`) → `vault/`. |
| `.gitattributes` | append `recordings/** filter=lfs diff=lfs merge=lfs -text` (audio lands OUTSIDE `vault/`; transcripts are plain git text). |
| `.gitlab-ci.yml` | replace the dead S3/Garage one with the include-stub (header of `ci/recording-pipeline.yml` shows the exact shape) + the per-repo variables below. |
| quartz | drop the submodule (`.gitmodules` + gitlink) — the publish stage fresh-clones Quartz v4.5.2; KEEP `quartz.config.ts` and `quartz-plugins/` as plain files. |
| `prompts/` | ensure present (avernus/pirates carry their own with the player→character mapping; minutes uses the tool image's default meeting prompt). Read by nothing since the agentic notes (ADR-0038), and deleted from avernus and pirates on 2026-11-13 (their MRs !11 and !15): the live rosters are obsidianai's — `docs/dnd-pipeline/README.md`, «Operating notes». |

**Per-repo variables** (set once in each stub; campaign repos never need
touching again):

| repo | CAMPAIGN | ANALYSIS_MODE | SLUG | SITE |
|---|---|---|---|---|
| descent-into-avernus | avernus | dm | avernus | dndlog |
| pirate-campaign | pirates | none | pirates | dndlog |
| meeting-minutes | meetings | none | meetings | vault |
| avernus-dm-vault | — (publish-only) | none | avernus-dm | vault |

Push: `git push https://oauth2:<token>@gitlab.manamesh.org/campaigns/<repo>.git <picked>:main`
Then protect: `curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/projects/campaigns%2F<repo>/protected_branches" --data "name=main&push_access_level=40&merge_access_level=40"`
(Maintainers push and merge `main`, no force-push — what all six campaign repos hold, read
2026-11-13, and the runbook follows it (Daniel). In the recordings repos `campaigns-bot` merges
each `session/*` branch by MR; in the content repos the pipeline's enqueue commits,
obsidianai's notes and Daniel's own edits are pushed to `main` directly. `session/*` stays
unprotected.)

Verify per repo: fresh `GIT_LFS_SKIP_SMUDGE=1` clone → old notes under
`vault/`, full history beneath the migration commit, stub CI present.

## Ingest routing (context for P2.4 — lives in hosts/msa2/recording-ingest.nix)

Channel-name substring → repo: `*avernus*` → descent-into-avernus,
`*pirate*` → pirate-campaign, anything else → meeting-minutes. Manual
Nextcloud drops use `craig/manual/<channel-hint>/<YYYY-MM-DD>_<id>/` and ride
the same routing (quiescence gate: newest mtime > 10 min).

**Scripted/preserved-mtime drops** (rsync/scp `-p`, `cp -a`): old mtimes make
the folder quiescent IMMEDIATELY — a tick firing mid-copy ingests a partial
session. Stage on the same filesystem first, then atomic-rename (the
exporter's own pattern):

    scp -rp <session-dir> root@msa2:/tank/recordings/.tmp/
    ssh root@msa2 'mv /tank/recordings/.tmp/<session-dir> \
        /tank/recordings/craig/manual/<channel-hint>/'

Human WebDAV drops trickle with FRESH mtimes — the quiescence gate covers
those; this staging dance is for tooling only.

### A test session, in and out again

For proving something on the wall or in the pipeline with a recording that is not one —
done once on 2026-10-06 ([[recording-finished-work]]'s Log has the run, minute by minute).
It runs the real pipeline, so it leaves a real session in `campaigns/meeting-minutes`
unless it is taken out again:

- **In.** A folder `<YYYY-MM-DD>_<id>` (letters and digits after the underscore) with
  the tracks as `<n>-<speaker>_0.flac` and an `info.txt` whose `Channel:` line names the
  note. Unpack it under `craig/manual/<hint>/` on msa2 with **fresh** mtimes
  (`tar xzmf - -C …`, the `m`): then it is a drop like a human's, the gate holds it ten
  minutes and the ingest timer collects it — up to 25 minutes in all, and the wall shows
  the wait. A hint that names no campaign routes to meeting-minutes, the lightest: one
  repo, no analysis job.
- **How long.** Two tracks of twelve seconds: transcription 15 s on the card, the notes
  job 10 s, the publish 8 s — the whole walk under a minute, most of it between two ticks
  of the wall's collector.
- **Out.** One new commit on the repo's `main` that removes what the session added, by
  hand from an admin station; nothing rewrites history. `git diff --stat <the tip before>
  origin/main` lists what it added — audio and `info.txt` under `recordings/<s>/`, the
  transcript and its per-track files under `transcripts/<s>/`, the note under `vault/`,
  the job-file under `recording-jobs/done/` — and after `git rm` the staged tree must
  equal the old tip's (`git diff --cached --stat <the tip before>` prints nothing).
  ⚠ **The commit's title must not carry the session's name.** recording-stats reads the
  title of a commit pushed to `main` to decide whose publish its pipeline is; a title
  naming the session ends that session a second time on the wall. The body may name it.
  The push publishes: the site is rebuilt without the note. Then `rmdir` the empty hint
  folder on the share.
- **What stays,** as for every session: its commits, its `session/<s>` branch and merged
  request, its LFS objects, and one closed job in obsidianai's queue.

## Pipeline operations (P3)

The template is `ci/recording-pipeline.yml` (mirror main resolves the
include at pipeline-creation time — force `systemctl start
gitlab-mirror.service` on msa2 after template merges). The ingest PUSH is the
trigger; branches pushed before the template went live need a manual kick:

    curl -X POST -H "PRIVATE-TOKEN: $PAT" \
      "$API/projects/campaigns%2F<repo>/pipeline?ref=session/<date>_<id>"

- **Job retries reuse the pipeline's original image pin.** After a tool-image
  re-pin, create a NEW pipeline (above) — do not retry jobs of a pipeline
  born under the old digest.
- A cancelled/failed `transcribe` resumes from its per-track checkpoint
  commits; to force a full re-transcribe of a merged session, delete BOTH
  `transcripts/<session>/` AND `recordings/<session>/` on main (one MR — main is
  protected), delete the remote `session/<session>` branch, then re-drop the
  session (unmark its id in the exporter's `exported.txt`, ownership preserved,
  while Craig still holds the raw files). Measured 2026-09-06 with only the
  transcripts deleted: the re-ingest commit was EMPTY (the audio's LFS pointers
  matched main byte for byte), and recording-ingest refused it with its
  whitelist alarm — "staged NOTHING … its .gitignore ignores recordings/" — which
  names the wrong cause for this shape; the folder stays on the share until both
  paths are gone. The re-created branch then carries its first run's MERGED MR
  under the same name: `land-enqueue` decides "already merged" by the branch tip
  being on main (since 2026-09-06 — before that it read the MR's state and left
  the fresh transcript on the branch). Stage-done markers are windowed by the
  ingest commit (app/dnd-worker/app/gitrepo.py docstring).
  **From the admin workstation** (2026-09-09, the card-lane proofs — four re-ingests in
  one afternoon): the local clone under `/mnt/games/repos/gitlab/<repo>` pushes with the
  keyring credential, and the same credential drives the API — it is an **OAuth token**,
  so send it as `Authorization: Bearer <token>` (`PRIVATE-TOKEN:` answers nulls, not an
  error); read it with `git credential fill` inline, never into a file. Daniel's user is
  Owner on the group, so the deletion MR merges by API at once
  (`PUT /projects/<id>/merge_requests/<iid>/merge` with `sha=`). Then delete the remote
  session branch, then unmark the id in the exporter's `exported.txt` on msa2 with
  `sed -i` as root (ownership 33:33 survives) — the exporter re-cooks within its next
  120 s sweep, ingest pokes at once, and `transcripts/<s>/` is back on main in ~4 min for
  a two-minute take. A re-run overwrites that day's note for the channel (the meeting
  handler writes one note per day and channel); check what it holds before re-running
  anything but a test take. A D&D session re-run this way replaces its session note
  (matched by `recording_id`) and its analysis pair, so check both for hand edits first;
  the 2026-11-13 Avernus session (2 h 49 min, seven tracks) took 55 min from the unmark to
  its analysis on the DM site on 2026-11-15 — whisper 15½, the notes 8, the analysis 26,
  which waits for them ([[dnd-pipeline-dress-rehearsal]]).
- **In-job pushes embed the bot token in the URL** — gitlab-runner 19 writes
  a `url.<job-token>.insteadOf=https://<host>` rewrite into every checkout,
  so credential helpers are never consulted and clean-URL pushes authenticate
  as CI_JOB_TOKEN (which cannot push). Host-side units keep the
  credential-helper pattern; the full why lives in gitrepo.py.
- Every `-o ci.skip` checkpoint push leaves a **"skipped" pipeline record** —
  cosmetic, but it drowns `pipelines?per_page=` listings and fools naive
  per-ref status polls (always filter `status != skipped`).

## Concurrent same-campaign branches conflict on entity files (by design)

Mass backfill (2026-06-12) forked five pirates `session/*` branches from one
main snapshot; each notes stage rewrites shared entity files, so after the
first merges the rest may genuinely conflict — finalize then fails with a
PERSISTENT 405 (≠ the transient mergeability race), the MR sits open as the
conflict gate, and the failure mail fires. Normal one-session-a-night
operation does not hit this.

Resolution (pipeline-native, no UI surgery): delete the conflicted remote
branch (auto-closes its MR), re-drop the session folder from the source
archive, **one at a time per campaign** — the fresh branch forks from the
NOW-current main, regenerates notes against the up-to-date entities, and
merges clean.

## Archive-only ingest (curated notes must survive)

For recordings whose notes are CURATED (hand-added content the audio does not
contain — e.g. the 2026-05-30 casino pair, whose cut-off recording lacks the
hand-written ending), never let the pipeline regenerate: it matches by
recording_id and REPLACES the note. Instead push an archive branch by hand
(host-side, ingest's helper pattern): `recordings/<s>/` (audio, LFS) +
`transcripts/<s>/transcript.txt` (the original transcript), commit subject
`session <s>: audio from #<channel> (manual archive -> recordings/<s>)`,
push `-o ci.skip` (NO pipeline is created), MR + immediate merge. Deliberate
regeneration later stays one `POST /pipeline?ref=session/<s>` away —
transcribe skips off the committed transcript, but notes WILL replace the
curated file; the archive commit body carries this warning in-repo.

## Failure-email wiring (one-shot, done 2026-06-12)

GitLab mails pipeline failures to the pipeline AUTHOR — for ingest-pushed
branches that is the campaigns bot, which has no inbox; the `watch`
notification level does NOT cover pipeline events. Daniel's own user
(id 2) is therefore Owner of the campaigns group with notification level
**custom + failed_pipeline + fixed_pipeline**:

    # as admin (PAT lacks sudo scope → one-shot impersonation token):
    POST /users/2/impersonation_tokens  name=...&scopes[]=api&expires_at=<+1d>
    PUT  /groups/9/notification_settings?level=custom&failed_pipeline=true&fixed_pipeline=true   (as Daniel)
    DELETE /users/2/impersonation_tokens/<id>   # revoke immediately

Root's notification address is a dead placeholder (@example.com) by design —
do not point estate mail at root.

Still delivering on 2026-10-07: a session pipeline failed on purpose in `meeting-minutes`
(#2061, 07:28Z, a drill) and GitLab's mail about it reached Daniel. That mail is one message
per failure. The state that stays until somebody acts is Gatus's `recording-lane` row
([`dnd-pipeline/README.md`](dnd-pipeline/README.md), "When the recording lane is red").
