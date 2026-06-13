# Plan — obsidianai (Phase 8, ADR-0030)

The execution plan for the agentic Matrix→Claude-Code vault assistant. Decision record: **ADR-0030**. Recipe: `new-service-onboarding.md`. Ops (written at close-out): `docs/runbook-obsidianai.md`.

**Shape:** a pure mesh-CLIENT pod (the `app/dnd-worker` twin) — sidecar + worker, no nginx/DNS/TLS, no inbound policy. **Faithful** to the bee1-era original (`…/ManahelmEnd/gitlab-backup/Daniel/obsidianai.git`, app under `bee1/`); re-platformed onto NetBird + NixOS pods + the upgraded whisper + the Quartz publish path.

## The runtime loop (what the worker does)

```
orchestrator room msg ─▶ create_room job ─▶ Claude extracts {title,context}
        │                                          │
        │                          bot (admin API) creates a PRIVATE ephemeral
        │                          room in that profile's Space ─▶ ask_claude job
        ▼
ephemeral room msg ─▶ ask_claude (resume that room's Claude Code session)
        │
        ├─ voice? download mxc ─▶ whisper ─▶ anti-halluc + Haiku echo "🎤 …"
        ├─ pre-flight `git ls-remote`; `git pull --ff-only`; re-link ro mounts
        ├─ build context (turn 1: search-extract + FTS5 notes; resume: changed paths)
        ├─ run Claude Code: cwd=vault clone, --allowedTools, --resume, plan mode, opus
        ├─ worker commits+pushes (ai/conflict-* on race); reindex FTS5
        └─ reply with 📝/✏️ [[note]] + 🔗 published-url footers
```
Serial worker + SQLite job queue (offline-tolerant). 30-day ephemeral cleanup + `!end` (purge room, drop CLI transcript, keep `memory/`) kept verbatim. `safe-curl` allowlist + TRUST-BOUNDARIES prompt + PAT scrubbing kept.

## Repository / room map

| Room (Space) | Repo | Access | Publishes |
|---|---|---|---|
| **daily** | `obsidianbuddy` (NEW, seeded) | rw | `vault.manamesh.org/buddy/` |
| **dnd** | `avernus-dm-vault` (live) | rw — `content/`,`plans/`,`scenes/`,`brainstorms/` | `vault.manamesh.org/avernus-dm/` |
| **dnd** | `descent-into-avernus` (live) | **ro** mount → `avernus-dm-vault/_player/` | (players: `dndlog/avernus/`) |

Pirates: **out of scope** (the pipeline's `session-analysis` covers it). The pipeline writes `avernus-dm-vault/session-analysis/`; obsidianai writes the prep subtrees — disjoint.

## Deliberate exceptions (ADR-0030)

1. **@obsidianai = a 2nd Synapse admin** (room lifecycle) — amends ADR-0029 (admins are now the service principals `@svc-admin` + `@obsidianai`; humans stay unprivileged).
2. **Shared OAuth token** via `config.sops.placeholder."claude_code_oauth_token"` — amends ADR-0027 ("AI pods only, never CI/git/store").
3. **Co-writing `avernus-dm-vault`** with the pipeline — subtree split + `ai/conflict-*`.
4. **Bot rooms unencrypted** (no olm) — aligns ADR-0029 E2EE-default-off.

## Division of labour

I author every in-repo artifact; the operator does the GitOps-boundary actions and I pause at each:
- **GitLab (runtime state):** create `obsidianbuddy` in `campaigns/`; push the restructured seed; bot membership on the 3 repos (Maintainer on the two writables, Reporter on `descent-into-avernus`); an `obsidianai` write token; job-token allowlist if needed (`runbook-phase8-campaigns.md` §P2.2–2.3).
- **sops:** set the secret **values** (`obsidianai_nb_setup_key`, `matrix_obsidianai_password`, `obsidianai_gitlab_token`, `obsidianai_todoist_token`) + `sops updatekeys`.
- **Matrix:** create the **daily** and **dnd** orchestrator rooms + their Spaces, invite `@obsidianai`, capture the IDs into config.
- **Merges** (the loop deploys; the Pi applies tofu on merge) + the **live E2E**.

## Phases (each ends at an estate gate — verify services after every switch, the deploy-loop lesson)

### P0 — Decision record ✅
- [x] `docs/adr/0030-obsidianai-assistant.md` + this plan; README + ADR-0027/0029 "amended by 0030" notes.
- **Gate:** docs merged.

### P1 — Vault repo + publish (output half, bot-independent)
- [ ] `app/obsidianai/seed/restructure.sh` — clone `obsidianbuddy.git`, `git mv` root content under `vault/`, leave a commit; operator pushes the result to the new `campaigns/obsidianbuddy`.
- [ ] The repo's `.gitlab-ci.yml` (committed under `app/obsidianai/seed/obsidianbuddy.gitlab-ci.yml` for the operator to drop in): `include` `manamesh/manamesh ci/recording-pipeline.yml`, vars `CAMPAIGN: obsidianbuddy / ANALYSIS_MODE: none / SLUG: buddy / SITE: vault` (publish-only; session stages are `session/*`-gated).
- [ ] `sites/landing/profiles-vault.yaml` — add a `buddy` card (`quartz_slug: buddy`).
- **Gate:** `vault.manamesh.org/buddy/` serves the restored vault; `/avernus-dm/` + `/avernus/` unchanged; estate green.

### P2 — Mesh identity + Matrix admin account
- [ ] `netbird/groups.tf` — `scar_obsidianai`; re-add `srv_acc_whisper`; add `srv_acc_matrix` (attribute-less).
- [ ] `netbird/policies.tf` — re-add `srv_acc_whisper_tcp → scar_whisper:8000`; add `srv_acc_matrix_tcp → scar_matrix:443` (no posture).
- [ ] `netbird/setup-keys.tf` — key `obsidianai`, `auto_groups = [scar_obsidianai, srv_acc_matrix, srv_acc_whisper, srv_acc_gitlab]`.
- [ ] `hosts/msa2/matrix-users.nix` — `obsidianai = { …; enabled = true; admin = true; }`; driver gains a per-user `admin` flag (`u.get("admin", False)`) and, for the bot, sets the sops password on create (the @svc-admin precedent).
- [ ] `app/obsidianai/secrets.yaml` — structure for `matrix_obsidianai_password` (+ the rest, filled in P4).
- **Gate:** `@obsidianai` converges as **admin**, logs in over the mesh; `tofu plan` idempotent.

### P3 — Worker image (build only; two-PR cadence)
- [ ] `app/obsidianai/src/app/…` — port `bee1/`, adapting: drop Tailscale + the dual-whisper failover; **own Claude Code CLI**; manamesh repo paths (operate on `vault/`; `_player/` ro mount = `descent-into-avernus/vault/`); clean config (git URLs token-injected from env, no embedded PAT). Lift `whisperclient.py`. Keep safe-curl/todoist/plan-mode/usage-gate/FTS5.
- [ ] `app/obsidianai/Dockerfile` — mirror `app/claude/Dockerfile` (alpine + node + `@anthropic-ai/claude-code@<pin>`, uid 1000, `~/.claude` volume) + python deps.
- [ ] `app/obsidianai/src/app/test_*.py` — hermetic pytest for the pure functions.
- [ ] `app/obsidianai/.gitlab-ci.yml` — pytest gate → rootless BuildKit → registry (the `app/dnd-worker` pattern).
- **Gate:** CI builds + pushes `obsidianai:<sha>`; pod not yet enabled.

### P4 — Pod pin + enable (the E2E gate)
- [ ] `app/obsidianai/compose.yaml` — sidecar + worker, `extra_hosts` (matrix/gitlab → mesh IPs), `/var/lib/obsidianai` state, shared `CLAUDE_CODE_OAUTH_TOKEN` env, no `ports:`; pin the worker digest.
- [ ] `app/obsidianai/secrets.yaml` — nb key + gitlab token + todoist token (+ matrix password).
- [ ] `hosts/msa2/services.nix` — `sops.secrets`/`sops.templates."obsidianai-pod.env"` (NB key + the shared `claude_code_oauth_token` placeholder + gitlab/todoist), `manamesh.pods.obsidianai`, tmpfiles `/var/lib/obsidianai` (uid 1000), Kopia **exempt-with-note**.
- [ ] `app/obsidianai/config/…` — vault-profile config (room/Space IDs, repo URLs, slugs, ro mounts) — non-secret, committed; IDs filled by the operator.
- **Gate (E2E):** voice → **daily** room → ephemeral room spawns → whisper transcript → agentic Claude writes a note into `obsidianbuddy` → worker pushes → live at `vault.manamesh.org/buddy/` → bot replies with the link; **dnd** room writes `avernus-dm-vault` while reading `_player/`; an out-group peer is denied; estate green after every switch.

### P5 — Close-out
- [ ] `docs/runbook-obsidianai.md` (rooms, cleanup, token renewals, co-write coordination, recovery, kill switch).
- [ ] Tick `implementation-checklist.md` line 107; update memory with the gate result.

## Verification

- Per-phase gates above; the **P4 E2E** is the proof. Re-check the estate is green after every switch (deploy-loop rollback/quarantine + the tmpfiles-perms lesson).
- Pre-merge local: `nix flake check` (or per-host `nix eval … toplevel`), `pytest` (worker), `tofu validate`/`plan` (netbird), `docker compose config` (pod).
- Out-group denial per onboarding §9.4 (a peer not in `srv_acc_matrix`/`srv_acc_whisper`).
