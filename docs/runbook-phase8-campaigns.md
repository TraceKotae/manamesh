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
| `prompts/` | ensure present (avernus/pirates carry their own with the player→character mapping; minutes uses the tool image's default meeting prompt). |

**Per-repo variables** (set once in each stub; campaign repos never need
touching again):

| repo | CAMPAIGN | ANALYSIS_MODE | SLUG | SITE |
|---|---|---|---|---|
| descent-into-avernus | avernus | dm | avernus | dndlog |
| pirate-campaign | pirates | none | pirates | dndlog |
| meeting-minutes | meetings | none | meetings | vault |
| avernus-dm-vault | — (publish-only) | none | avernus-dm | vault |

Push: `git push https://oauth2:<token>@gitlab.manamesh.org/campaigns/<repo>.git <picked>:main`
Then protect: `curl -XPOST -H "PRIVATE-TOKEN: $PAT" "$API/projects/campaigns%2F<repo>/protected_branches" --data "name=main&push_access_level=0&merge_access_level=40"`
(push: no one — the bot MERGES via MR, never direct-pushes main; session/*
stays unprotected.)

Verify per repo: fresh `GIT_LFS_SKIP_SMUDGE=1` clone → old notes under
`vault/`, full history beneath the migration commit, stub CI present.

## Ingest routing (context for P2.4 — lives in hosts/msa2/recording-ingest.nix)

Channel-name substring → repo: `*avernus*` → descent-into-avernus,
`*pirate*` → pirate-campaign, anything else → meeting-minutes. Manual
Nextcloud drops use `craig/manual/<channel-hint>/<YYYY-MM-DD>_<id>/` and ride
the same routing (quiescence gate: newest mtime > 10 min).
