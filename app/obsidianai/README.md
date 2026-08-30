---
consumes: [matrix, whisper, gitlab, claude-usage, tts, ntfy]
---

# app/obsidianai — the agentic Matrix→Claude-Code vault assistant

Phase 8's last service line (ADR-0030, `docs/plan-phase8-obsidianai.md`): the
bee1-era personal assistant, faithfully re-platformed onto the estate. Daniel
chats — text and **voice** — into Matrix and an agent drives its **own** Claude
Code CLI over his Obsidian vaults (read/write `[[wikilinked]]` notes, guarded
web research, plan mode, Todoist), commits, and the existing Quartz pipeline
publishes the result.

## Class — a mesh-CLIENT pod with one probe door (the app/dnd-worker shape)

A NetBird `sidecar` (peer `obsidianai`) + a `worker` sharing its netns
(`network_mode: service:sidecar`). **No nginx, no DNS record, no TLS.** Exactly ONE
inbound grant exists — `srv_acc_monitor -> scar_obsidianai:8100` (`netbird/policies.tf`,
`srv_acc_monitor_obsidianai_tcp`): Gatus probes `/api/health` on the sidecar's mesh IP
since the 2026-07-22 hygiene round. (This file said "identity-only, no inbound policy"
until 2026-08-30 — stale from that day.) Everything else is outbound — the bot reaches out: to `scar_matrix:443`
(client API + media + admin API), `scar_whisper:8000`, `scar_gitlab:443` — and,
since 2026-08-27, `scar_ntfy:443` via `srv_acc_ntfy`, for the recording scanner's
subscription on the `obsidianai-scan` topic ([[recording-pipeline-pokes]]:
a push to a content repo's `main` wakes the scan instead of the next full hour).
The pod `extra_hosts`-pins `matrix.manamesh.org` / `gitlab.manamesh.org` /
`ntfy.manamesh.org` to their sidecars' mesh IPs (pods have no mesh DNS, ADR-0025);
TLS still verifies the public names against the wildcard.

**The enqueue poke** (`worker/recording_scan.py`, ADR-0038 amendment 2026-08-27):
the git-as-queue scanner no longer sleeps to the next full hour — it holds a
`GET …/obsidianai-scan/json` stream open and scans the moment a message arrives;
the hourly grid tick remains as the reconciler. The message is never read (a poke
carries zero capability — `modules/deploy-poke.nix`), `since=<last message id>`
replays anything published inside a reconnect gap, and seen ids never trigger
twice. The subscription publishes its own state to `/data/recording-scan/poke.json`
(schema `scan-poke/v1`: `connected`, `connected_since`, `last_poke`, `failures`,
`last_error`, rewritten on every keepalive so `updated` is a liveness stamp); msa2's
`recording-stats` reads it host-side and is the dead-man for the whole
hook → ntfy → subscriber chain: a job-file minutes old that nothing heard about or
enqueued becomes a named `degraded` note on the wall — the hourly fallback would
otherwise make a dead fast path look like a slow day. Knobs:
`RECORDING_SCAN_POKE_URL` (empty = grid only), `RECORDING_SCAN_POKE_STATE`.

Unlike `app/claude` (single-shot, no-tools, sonnet-floored, FIFO — a *pipeline*
door), obsidianai is **agentic**: tools, `--resume` sessions, plan mode, opus at
the assistant's discretion. The two pods share one OAuth token but never one
runtime (ADR-0030).

## The runtime loop

Two standing **orchestrator rooms** Daniel messages — **daily** and **dnd** —
each a vault profile with its own Matrix Space:

```
orchestrator room msg ─▶ create_room job ─▶ Claude extracts {title,context}
        │                      bot (admin API) creates a PRIVATE ephemeral
        │                      room in that profile's Space ─▶ ask_claude job
        ▼
ephemeral room msg ─▶ ask_claude (resume that room's Claude Code session)
        ├─ voice? download mxc ─▶ whisper ─▶ anti-halluc + Haiku echo "🎤 …"
        ├─ pre-flight `git ls-remote`; `git pull --ff-only`; re-link ro mounts
        ├─ build context (turn 1: search-extract + FTS5 notes; resume: changed paths)
        ├─ run Claude Code: cwd=vault clone, --allowedTools, --resume, plan mode, opus
        ├─ worker commits + pushes (ai/conflict-* on race); reindex FTS5
        └─ reply with 📝/✏️ [[note]] + 🔗 published-url footers
```

**Two serial worker lanes behind one SQLite job queue** drive it (ADR-0055):
the transcription lane (`transcribe`+`create_room` — whisper echo, workspace
creation; never usage-gated) keeps draining while the usage-gated claude lane
runs everything else, so a voice message transcribes even mid-way through a
multi-hour recording job. Offline-tolerant: messages queue when the worker is
down, drain FIFO per lane. The 30-day ephemeral-room cleanup and `!end` (purge
the room, drop the CLI transcript, keep `memory/`) are kept verbatim. The
worker commits and pushes — Claude is told not to.

### Repository / room map

| Room (Space) | Repo | Access | Publishes |
|---|---|---|---|
| **daily** | `campaigns/obsidianbuddy` (new, seeded) | rw | `vault.manamesh.org/buddy/` |
| **daily** | `manamesh/manamesh` (the monorepo mirror) | **ro** mount → `obsidianbuddy/_infra/` — sparse, secret-excluded, never pushes/publishes (ADR-0034) | (none — config cross-reference) |
| **dnd** | `campaigns/avernus-dm-vault` (live) | rw — `content/`,`plans/`,`scenes/`,`brainstorms/` | `vault.manamesh.org/avernus-dm/` |
| **dnd** | `campaigns/descent-into-avernus` (live) | **ro** mount → `avernus-dm-vault/_player/` | (players: `dndlog/avernus/`) |
| **infra** | `campaigns/manamesh-vault` (new) | rw — infra brainstorms & architecture notes | `vault.manamesh.org/infra/` |
| **infra** | `manamesh/manamesh` (the monorepo mirror) | **ro** mount → `manamesh-vault/_config/` — sparse, secret-excluded, never pushes/publishes (ADR-0034) | (none — config cross-reference) |

The worker clones/pulls/pushes the vaults itself (faithful to the original; not
via CI). Each push to a repo's `main` touching `vault/**` triggers the existing
publish job — obsidianai's edits auto-publish with no new machinery. **Pirates
is out of scope**: the recording pipeline's `session-analysis/` in the DM vault
already covers it, and that subtree is disjoint from obsidianai's prep subtrees.

## Deliberate ADR-0030 exceptions

1. **`@obsidianai` is a second Synapse admin** (ephemeral-room lifecycle —
   create / kick / purge via the admin API), amending ADR-0029: the only admins
   are now the service principals `@svc-admin` + `@obsidianai`; humans stay
   unprivileged. `locked: true` is the kill switch.
2. **Shared OAuth token** — the same `claude setup-token` the `app/claude` pod
   uses (`config.sops.placeholder."claude_code_oauth_token"`), amending
   ADR-0027 to "the token lives only in the estate's AI pods, never in a CI
   variable, git, or the Nix store".
3. **Co-writes `avernus-dm-vault`** with the recording pipeline — subtree split
   (`session-analysis/` vs the prep subtrees) + `ai/conflict-*` on a push race
   keep them apart; a genuine same-file race surfaces as a conflict branch,
   never a clobber.
4. **Bot rooms are unencrypted** (the bot has no olm) — exactly the use
   ADR-0029's E2EE-default-off protects.

## Secrets it needs (sops → pod env)

- `CLAUDE_CODE_OAUTH_TOKEN` — the SHARED subscription token (also app/claude);
  passed through to the `claude` subprocess. Renewal ~2027-06.
- `OBSIDIANAI_GITLAB_TOKEN` — the vault **write** token. Injected into the git
  remote URL **at call time** (`worker/vault/git_ops.py`), never embedded in the
  YAML `git_url` and never persisted into a clone's `.git/config`; scrubbed from
  any git stderr by `sanitize_git_error`.
- `OBSIDIANAI_INFRA_GITLAB_TOKEN` — the **read-only** token for the `infra`
  profile (`read_repository` + Reporter on `manamesh/manamesh`); selected
  per-profile via `git_token_env` and injected at call time exactly like the
  write token (ADR-0034). Cannot push; the agent subprocess never sees it.
- the Matrix bot password (`m.login.password` → access token) and the NetBird
  setup key.
- `OBSIDIANAI_TODOIST_TOKEN` (optional) — the `todoist` wrapper.

The web-research SSRF guard is **`safe-curl`** (root-owned, the `claude` user
runs but cannot modify it): a domain allowlist + an IP denylist that refuses the
private / loopback / link-local / **`100.64.0.0/10` (the NetBird mesh / CGNAT)**
ranges — so the agent's fetches can never reach estate services. That mesh block
is load-bearing; the hermetic test suite gates it.

## Build & ops

- **Image**: pipeline-built (pytest gate → rootless BuildKit →
  `registry.manamesh.org/manamesh/manamesh/obsidianai:<short-sha>`,
  `.gitlab-ci.yml`); digest pinned in `compose.yaml` (two-PR cadence). The CLI
  version is pinned in the Dockerfile (its print-mode flags are the contract).
  The pytest gate runs `cd app/obsidianai/src && PYTHONPATH=.:worker python -m
  pytest tests/ -q`.
- **State**: the SQLite job/conversation/FTS5 DB + the CLI `--resume` session
  files on `/var/lib/obsidianai` (msa2 NVMe, uid 1000, never NFS — ADR-0014);
  the `claude-state` volume + the netbird identity in `nb-state`.
- **Backup**: state is **Kopia-exempt** — it is reconstructible (the vaults are
  the durable record, in git; CLI sessions are ephemeral by design). The vault
  *content* is backed up as the `campaigns/*` repos already are
  (whisper/livekit precedent, onboarding §10).
- **Diagnostics / recovery / token renewals / co-write coordination / the kill
  switch**: see `runbook.md` (written at close-out, P5) and
  ADR-0030.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (git)
<!-- graph:end -->
