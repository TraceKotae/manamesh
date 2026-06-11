# Handover — Phase 8 item 2 build, resume at P3

Written 2026-06-12 at the P2/P3 boundary (compaction point). The build plans
are `docs/plan-phase8-recording-pipeline.md` (architecture, BINDING) and
`~/.claude/plans/crispy-moseying-umbrella.md` (execution sequence, approved).
Convention: resume at the first unpassed gate — **that is P3**. P0/P1/P2 are
DONE with gates passed (PRs #76–#84, all merged, estate green, `main` =
`deploy` = `2a22c92d`).

## What is LIVE (do not rebuild)

- **app/claude** (P0): `http://claude:8200` from any CI job (alias on
  `manamesh-ci`); from msa2 via the sidecar's bridge IP. Contract:
  `POST /v1/generate {prompt, model, effort, timeout?}` long-poll →
  `{text, model, duration_s, session_id, usage}`; aliases `fable`/`sonnet`;
  floor server-side (fable any effort, sonnet high|max, else 400); 503 =
  usage window with reset time in the message (usage endpoint is 403 for
  setup-tokens → gate permanently fail-open, CLI error IS the handling);
  `GET /health` carries `selftest` (startup fable-5 round-trip) — currently
  `pass`. Image `claude:e6f446f5`, CLI pinned 2.1.170. Manual diagnostic:
  `claude:gate` job on any web/api-source pipeline.
- **Runner lanes** (P1): build lane (untagged, serial) + `manamesh-pipeline`
  lane (`tags: [pipeline]`, run_untagged=false, 72h max, mounts
  `/var/lib/sites:rw`, network_mode manamesh-ci). `lane:pipeline-probe` /
  `lane:build-probe` manual jobs prove the split any time. whisper reachable
  from jobs at `http://whisper:8000` (alias).
- **manamesh-ci network**: HOST-owned oneshot `docker-network-manamesh-ci`;
  every joining pod's compose uses `external: true` + unit `after/wants`.
- **campaigns/ group** (P2): 4 repos with FULL history, `vault/` layout,
  `recordings/** filter=lfs` (catches raw.dat; info.txt also LFS — fine),
  include-stub CI pointing at `ci/recording-pipeline.yml` (mirror), per-repo
  vars ALREADY SET: avernus(dm/avernus/dndlog), pirates(none/pirates/dndlog),
  meetings(none/meetings/vault), avernus-dm(none/avernus-dm/vault, publish-
  only). main protected push=0/merge=40. develop retired. Settings:
  build_timeout=259200, only_allow_merge_if_pipeline_succeeds=false.
  Bot = campaigns group token, Maintainer, api+write_repository: sops
  `gitlab_campaigns_token` (app/gitlab/secrets.yaml) + group CI var
  `CAMPAIGNS_BOT_TOKEN` (masked, NOT protected). Bot reads the monorepo via
  GROUP SHARE @Reporter (project bots can't be members); job-token
  groups_allowlist includes campaigns (numeric project id 3 needed on POST).
- **recording-ingest** (P2): msa2 timer, 5 min. Scan → quiescence (mtime
  >10 min) → route by channel substring (avernus/pirate/else→meeting-minutes)
  → push `session/<date>_<id>` → verify → DELETE share folder. Hardened:
  per-session isolation, staged-nothing alarm, tick always exits 0 —
  lingering folder on the Nextcloud share = THE alarm. Manual door:
  `craig-recordings/manual/<channel-hint>/<YYYY-MM-DD>_<id>/`.
- **Queued for P3 catch-up**: `session/2026-06-11_S6OOm4jpj9zN` on
  meeting-minutes (the real Trace recording — becomes the first pipeline
  output).

## P3 scope (next session)

**P3.1 (PR)** — evolve `app/dnd-worker` into the pipeline tool image
(the watcher pod keeps running until P3.4; pod restarts at the switch with
its old pinned image — harmless, it's idle):
- Dockerfile: + `git git-lfs` (apt), keep uid 1000 + watcher CMD.
- `app/cli.py`: `python -m app.cli {transcribe|notes|wikilink|analyze|finalize}`,
  stage-skips-if-artifact-exists (repo = checkpoint store).
- `app/claudeclient.py`: ollama.py ported to HTTP against `http://claude:8200`
  (long-poll, generous read timeout ≥ 3700s, retries; 503 → fail with the
  reset-time message).
- `app/notes.py` / `app/wikilinker.py` / `app/dm_analysis.py`: ports from
  the ManahelmEnd backup (`…/Backups/ManahelmEnd/gitlab-backup/Daniel/
  dnddiscordtranscriptionpipeline.git`, dir `processing-service/`): prompt
  placeholders `{{transcript}} {{campaign}} {{date}} {{speaker_count}}
  {existing_content} {entity_index}`, prev-3-sessions context, entity index
  walks `vault/<Category>/*.md`, notes → `vault/sessions/<date>.md` +
  entity-JSON block → entity files (templates/), wikilinker = SEPARATE
  commit (sonnet/high), dm_analysis honors ANALYSIS_MODE (dm|player|none) →
  clones avernus-dm-vault, writes `vault/session-analysis/<campaign>/
  <date>_{dm-analysis,table-dynamics}.md`, branch + API-merge.
- `app/prompts/` + `app/templates/`: defaults baked from the backup's
  `prompts/` + `templates/`; repo-local `prompts/` OVERRIDES (the old
  `load_prompt_template(repo_path)` behavior — avernus+pirates carry their
  own with player→character maps; obs-session prompt ported but unwired).
- `app/transcribe.py`: per-track checkpoint awareness (skip tracks whose
  `transcripts/<session>/<track>.txt` exists). Filename tolerance for
  `<n>-<user>.flac` AND `_0` suffix already in parse_speaker_from_filename.
- Tests extended hermetically; the existing oracle untouched.
- Wait for `dnd-worker:build`, record digest (poll:
  `DOCKER_CONFIG=/run/secrets/rendered/docker docker manifest inspect -v
  registry.manamesh.org/manamesh/manamesh/dnd-worker:<8-char-sha>` on msa2).

**P3.2 (PR)** — replace the stub `ci/recording-pipeline.yml` with the real
template:
- `workflow: rules`: `$CI_COMMIT_BRANCH =~ /^session\//` + `== "main"`
  (main is jobless until P4 ⇒ no pipelines created — verified GitLab
  behavior).
- ALL jobs: `tags: [pipeline]`, `image:` tool digest, variables
  `GIT_LFS_SKIP_SMUDGE: "1"` (the image HAS git-lfs — without it checkout
  smudges ALL historical audio).
- Stages pull the branch TIP first (`git fetch origin $BRANCH && reset`) —
  GitLab checks out the pipeline SHA, earlier stages have pushed since.
- Checkpoint pushes: `git push -o ci.skip` with
  `https://oauth2:$CAMPAIGNS_BOT_TOKEN@gitlab.manamesh.org/...` (CI_JOB_TOKEN
  cannot push). NEVER commit-message [skip ci] on pipeline commits (squash/
  merge inheritance) — push-option only.
- `transcribe`: targeted `git lfs pull --include "recordings/<session>/*.flac"`,
  per-track POST `http://whisper:8000/v1/audio/transcriptions` (multipart,
  verbose_json — whisperclient.py does this), per-track checkpoint commit,
  merge+corrections+collapse → `transcripts/<session>/`; `retry: 2`;
  `timeout: 70h`.
- `notes` (fable/max) → `wikilink` (sonnet/high, own commit) → `analysis`
  (rules: `$ANALYSIS_MODE == "dm"`) → `finalize`: create MR
  (`remove_source_branch=false` — deleting the branch cancels this very
  pipeline) then **PUT /merge with RETRY (~6×5s): the immediate PUT 405s on
  the async mergeability race — verified live 2026-06-12**. Merge commit
  unskipped (triggers P4 publish later). Conflict ⇒ 4xx after retries ⇒ job
  fails ⇒ Mailgun email (GitLab SMTP live).
- Lint pre-merge: `POST /projects/manamesh%2Fmanamesh/ci/lint`.

**P3.3** — catch-up: trigger pipelines on queued `session/*` branches.
API (admin PAT at msa2:`/tmp/glpat`, expires 2026-06-18, api scope):
`POST /projects/campaigns%2Fmeeting-minutes/pipeline?ref=session/...` —
or the bot token (has api on campaigns). Job-play pattern as in P0/P1 gates.

**P3.4 (PR, after gate)** — `manamesh.pods.dnd-worker.enable = false`
(comment: image lives on as the pipeline tool; keep sops/tmpfiles for P5 tidy).

**P3 GATE**: one real session end-to-end zero-manual (Trace catch-up counts);
mid-transcribe cancel + retry redoes ≤1 track; forced failure → Mailgun email
arrives; meeting-minutes runs with dnd-only stages skipped; an avernus session
lands analysis in avernus-dm-vault. Estate green.

## Operational crib (hard-won this session)

- **Cadence per PR**: branch off origin/main → PR → checks (~1 min) →
  squash-merge → `git push origin main:deploy` → `ssh root@100.94.12.253
  'systemctl start manamesh-deploy-pull.service'` → poll
  `/var/lib/manamesh/repo` HEAD → verify → force mirror
  (`systemctl start gitlab-mirror.service`) when GitLab needs the commit.
- **Idle-window rule**: edits under app/whisper|claude|gitlab-runner restart
  that pod at the switch (kills long-polls/jobs) — check `/health busy:false`
  + no `runner-*` containers first. app/dnd-worker edits only bounce the idle
  watcher (harmless).
- **sops on nixmain**: `export SOPS_AGE_KEY=$(sudo nix run nixpkgs#ssh-to-age
  -- -private-key -i /etc/ssh/ssh_host_ed25519_key)` then
  `nix develop -c sops --config .sops.yaml decrypt|encrypt …`. Always
  round-trip-verify lengths. glrt/PAT-class tokens contain DOTS — capture
  with jq, never `grep -o "[A-Za-z0-9_-]*"`.
- **GitLab API from msa2**: `PAT=$(cat /tmp/glpat)`; pipelines/jobs/play/
  trace as used in the P0/P1 gates. Web/api-source pipelines make
  `rules:changes` true ⇒ idempotent rebuild jobs run — harmless noise.
- **New-repo gotcha**: whitelist-style .gitignores must admit
  `recordings/`+`transcripts/` (fixed in avernus+pirates; minutes/dm-vault
  have plain ones).
- Estate check: `systemctl --failed` ×3 hosts + no quarantine + pods up.
- P5 will: revoke leftovers, ADR-0027, checklist item-2 tick, README/memory
  sync, dnd-worker sops/tmpfiles tidy, #67 note amendment, calendar notes
  (campaigns token 2027-06, claude token ~2027-06).
