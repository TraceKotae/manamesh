# 30. obsidianai: agentic Matrix→Claude-Code vault assistant

- Status: Accepted
- Date: 2026-06-13
- Deciders: Daniel
- Amends: 0027 (the Claude-token boundary), 0029 (the @svc-admin sole-admin rule)
- Amended: 2026-07-22 — startup vault indexing no longer races the NetBird sidecar: the clone+reindex moved out of `lifespan` into a task that waits on the bot's first successful sync (`main.index_vaults_after_first_sync`, bounded retries) — the vault-index sibling of the orchestrator-room race fix, closing the last KNOWN-DEFERRED entry from 2026-06-20.
- Amended: 2026-07-26 — ADR-0055: the single serial worker loop becomes two serial lanes over the one queue (transcription: `transcribe`+`create_room`, ungated; claude: everything else, usage-gated), so voice messages transcribe while a multi-hour agentic job runs.
- Amended: 2026-08-30 — the Decision's "**no inbound policy** — `scar_obsidianai` is identity-only" has been false since the 2026-07-22 Gatus hygiene round: `srv_acc_monitor -> scar_obsidianai:8100` (`netbird/policies.tf`, `srv_acc_monitor_obsidianai_tcp`) probes `/api/health` on the sidecar's mesh IP — the pod's one inbound door, read by the `obsidianai` Gatus row. Recorded while opening session 6 of [[estate-nix-native]], which moves the shape itself into an ADR-0080 lane-1 container (that amendment ships with the container, per ADR-0073's Migration rule).
- Amended: 2026-09-04 — **the agent stands in the repo's `vault/`, not at the clone root** (`content_subdir` on the chat profiles, schema-required wherever `quartz_render` is true): the Decision's "content moved under `vault/`" had been true of the repos and false of the agent's cwd, so obsidianbuddy grew a second tree beside the published one and every reply link carried a spurious `vault/` segment. And "`ai/conflict-*` on a push race" is now exactly that — a push GitLab **refuses**; a push that cannot **reach** GitLab keeps the commit on local `main` and the next request or worker start delivers it (`app/obsidianai/README.md` §Two push failures; measured 2026-09-04 against a press-time gitlab outage).
- Amended: 2026-08-30 — **the shape is an ADR-0080 lane-1 container** ([[service-shape-migrate-obsidianai]]): `app/obsidianai/container.nix` replaces the pod — no image, no sidecar container, no Dockerfile, no CI lane, no npm pin (the CLI is nixpkgs-unstable's `claude-code`, ADR-0019; the Python env is nixpkgs' at the flake pin). The Decision's "one egress/client pod" and "own Claude Code runtime … Dockerfile per app/claude … `~/.claude` state volume" read historically; what survives unchanged: one netns, the same peer `obsidianai` (identity carried, never re-enrolled), the same `/data` state tree, the shared OAuth token (now decrypted INSIDE the container from `secrets-container.yaml`, alongside the seven other secrets), the two serial lanes (as two systemd units tied both ways — `units-tie.nix`), the guard scripts (store programs now), the pinned mesh addresses (`networking.hosts` for the three public names), the Synapse-admin bot, unencrypted rooms, the Kopia exemption.
- Amended: 2026-10-03 — **a push that loses the race for `main` is put on top of it, and `ai/conflict-*` is for what cannot be** ([[obsidianai-push-rebase]], Daniel: more writers are coming to a vault's `main` — SilverBullet's worker, his own Obsidian merges). The Decision's "`ai/conflict-*` on a push race" parked every lost race on a branch for a human to merge, conflict or not; now the worker fetches, rebases and pushes again, three times at most, and branches the work off only when both sides changed the same lines, when `main` keeps moving, or when GitLab itself refuses the push — which is never retried. The rebase is computed in git's object store and the clone moves once, so a conflict or a restart cannot leave it half-rebased. Under Consequences, "a genuine same-file race surfaces as a conflict branch, never a clobber" holds as written; "the `ai/conflict-*` branch-on-race keep them apart" does not. With it, one rule for LFS: no git command the worker runs downloads an LFS file (the download has no credential here — the token rides on the command's URL), and the content comes from `git lfs pull` with the token, in the vaults that want it. Both in `app/obsidianai/README.md`, "A push that does not land" and "LFS files come through one door".
- Amended: 2026-10-24 — **the Research room's agent runs in the agent's box, not in this container** ([ADR-0095](0095-obsidianai-agent-box.md), its §2, §4 and §6 built for one room in session 22 of [[obsidianai-agent-sandbox]]; Daniel: *"research first, sure. Other rooms folow"*). A profile with `box_paths` hands each run's copy of its repository to a small VM on msa2 and commits, path by path, only the regular files the copy brings back under those paths; its fetches go through squid, not safe-curl, and its reply's fetched lines come from squid's log; its conversation's transcript lives in that conversation's storage on msa2, which `!end` and the 30-day cleanup have deleted through the worker. The other rooms and the recording lanes keep this ADR's shape until they move; `!endall` closes a vault's open workspaces from its main room. `app/obsidianai/README.md`, "The Research room runs in the agent's box".

## Context

The last open Phase-8 service line ("Remaining Python services", `implementation-checklist.md`): **obsidianai**, the bee1-era personal assistant, reimplemented on the estate. Its job: Daniel chats — text and **voice** — into Matrix and an agent drives **Claude Code** over his Obsidian vaults (read/write `[[wikilinked]]` notes, guarded web research, plan mode, Todoist), commits, and publishes a Quartz site. ADR-0029 named it ("obsidianai inherits a ready surface … the bot lands as its own account/appservice PR when its phase comes") and chose E2EE-default-off partly to leave it unobstructed; the Phase-7 handover wrote `whisperclient.py` "free of any D&D imports so the next consumer (obsidianai) can lift it as-is". With Matrix live (ADR-0029), the dependency is satisfied.

The original ran on Tailscale + Unraid (mid-flight to a Talos/K8s cutover) — all of which the estate replaces: NetBird mesh (ADR-0002/0004), NixOS service-pods (ADR-0003/0016), the upgraded whisper server (ADR-0027 Phase-7 reconstruction), and the Quartz→`/var/lib/sites` publish path (ADR-0027). This is a **faithful reimplementation, re-platformed** — not a backup restore. The backed-up code (`…/ManahelmEnd/gitlab-backup/Daniel/obsidianai.git`, app under `bee1/`) and vault content (`obsidianbuddy.git`) are the source of truth for behaviour and seed data.

The shaping tension, resolved with Daniel: the original is **agentic** Claude Code (tools, `--resume` sessions, plan mode, opus). The estate's `app/claude` pod (ADR-0027 P0) is deliberately the opposite — single-shot, no-tools, sonnet-floored, FIFO — *for the pipeline*. obsidianai therefore does **not** consume that pod for its agentic work; it runs its **own** Claude Code CLI. Ratified: faithful-agentic; **own runtime sharing the one OAuth token** (no second credential); two orchestrator rooms (daily, dnd) spawning ephemeral rooms; three vault repos; obsidianbuddy restored as seed; pirates out of scope; **@obsidianai a Synapse admin** (room lifecycle).

## Decision

**One egress/client pod, `app/obsidianai/`** (the `app/dnd-worker` shape, ADR-0003/0016): a NetBird `sidecar` (peer `obsidianai`) + a `worker` sharing its netns (`network_mode: service:sidecar`). No nginx, no DNS record, no TLS, **no inbound policy** — `scar_obsidianai` is identity-only (the gitlab-runner / dnd-worker precedent). Nothing reaches the bot; the bot reaches out.

**Own Claude Code runtime, one shared token.** The worker runs the pinned `@anthropic-ai/claude-code` CLI itself (Dockerfile per `app/claude`: `python:3.12-alpine` + node, uid 1000, `~/.claude` state volume), as an **agent** — `--allowedTools` (Read/Write/Edit/Glob/Grep/WebSearch + the root-owned `safe-curl`/`todoist` wrappers), `--resume` per ephemeral room, plan mode, opus at the assistant's discretion (the `app/claude` sonnet floor is a *pipeline* policy, not obsidianai's). It reads the **same** `claude_code_oauth_token` the `app/claude` pod uses, via `config.sops.placeholder."claude_code_oauth_token"` (declared from `app/claude/secrets.yaml`) — one secret, one renewal (~2027-06), two consumers. **This amends ADR-0027's "the token enters ONLY this pod"** to: the token lives only in the estate's AI pods (`app/claude`, `app/obsidianai`), **never in a CI variable, git, or the Nix store** — the property that mattered (CI never holds the credential) is preserved.

**Two orchestrator rooms → ephemeral rooms.** Two standing rooms Daniel messages — **daily** and **dnd** — each a vault profile with its own Matrix Space. A message there → an extraction call names a topic → the bot **creates a private ephemeral room** in that Space and the conversation continues there as a resumable Claude Code session; further messages `--resume` it. The 30-day ephemeral-room cleanup and `!end` (purge the room, drop the CLI transcript, keep `memory/`) are kept verbatim. Voice messages download from the media repo → whisper → app-side anti-hallucination + a Haiku "display-cleanup" echo. A **serial worker behind a SQLite job queue** (offline-tolerant — messages queue when the worker is down, drain FIFO) drives it; per-room FTS5 retrieval feeds first-turn context, changed-paths feed resumes. The worker commits and pushes (Claude is told not to); the result reply carries `📝/✏️ [[note]]` + `🔗 <published url>` footers.

**Three vault repos, in the `campaigns/` group** (reusing the ADR-0027 publish plumbing — the cross-project `include`, the `pipeline` runner lane, the `/var/lib/sites` rw mount):
- **`obsidianbuddy`** — daily, read-write, **new**, seeded from the backup with content moved under `vault/`; publishes `vault.manamesh.org/buddy/`.
- **`avernus-dm-vault`** — dnd, read-write, **already live** (the pipeline's `analyze` stage writes `session-analysis/` here). obsidianai writes the DM-prep subtrees (`content/`, `plans/`, `scenes/`, `brainstorms/`); publishes `vault.manamesh.org/avernus-dm/`.
- **`descent-into-avernus`** — dnd, **read-only**, mounted at `avernus-dm-vault/_player/` so the DM assistant sees player canon without editing it; already published to players at `dndlog.manamesh.org/avernus/`.

The worker clones/pulls/pushes these itself (faithful to the original; not via CI) over `srv_acc_gitlab → scar_gitlab:443`, the write token injected at runtime, `ai/conflict-*` on a push race. Each push to a repo's `main` touching `vault/**` triggers the existing publish job — obsidianai's edits auto-publish with no new machinery. **Pirates is out of scope**: the pipeline's `session-analysis` in the DM vault already covers it; obsidianai owns no pirate responsibility.

**Whisper: the queue replaced the picker.** The upgraded server is FIFO and never declines (ADR-0027 Phase-7), so the original's dual-endpoint health-check failover is deleted; obsidianai lifts `app/dnd-worker/app/whisperclient.py` and adds the voice-UX layer (app-side hallucination filtering + the Haiku cleanup echo). Reach is `srv_acc_whisper → scar_whisper:8000`, **re-added** — retired with the dnd-worker peer in ADR-0027 against exactly this "a future mesh consumer re-adds it" note.

**Mesh grants** (ADR-0013, `netbird/`): identity `scar_obsidianai`; the worker's setup key `auto_groups = [scar_obsidianai, srv_acc_matrix, srv_acc_whisper, srv_acc_gitlab]`. Two attribute-less machine groups + one-way policies are (re)added: `srv_acc_matrix → scar_matrix:443` (the bot's client-API + media + admin-API reach — the lk-jwt `srv_acc_livekit` pattern, seeded by `auto_groups`, no `peers`) and `srv_acc_whisper → scar_whisper:8000`. **Pods have no mesh DNS** (ADR-0025): the pod `extra_hosts`-pins `matrix.manamesh.org` and `gitlab.manamesh.org` to their sidecars' stable mesh IPs; TLS still verifies the names against the wildcard (the lk-jwt / dnd-worker precedent).

**@obsidianai is a Synapse admin service account.** Ephemeral-room lifecycle — create, kick on cleanup, purge — runs through the admin API, so the bot must be admin. This **amends ADR-0029's "humans stay unprivileged; @svc-admin is the only admin"** to: the only admins are *service principals* — `@svc-admin` (account management) and `@obsidianai` (room lifecycle); humans remain unprivileged. Like `@svc-admin` it is a sops-password service account (the contract's "passwords never managed" is a *human* rule; both service principals carry sops passwords), created by `hosts/msa2/matrix-users.nix` (which gains a per-user `admin` flag), and the worker logs in (`m.login.password`) for its access token. `locked: true` remains the kill switch. Rooms stay **unencrypted** — the bot has no olm; this is exactly the use ADR-0029's E2EE-default-off protects.

**Storage & backup.** Worker state — the SQLite job/conversation/FTS5 DB and the CLI session files — on msa2 NVMe (`/var/lib/obsidianai`, uid 1000 via tmpfiles, never NFS — ADR-0014). It is **reconstructible** (the vaults are the durable record, in git; CLI sessions are ephemeral by design) → **Kopia-exempt with a one-line note** (the whisper/livekit precedent, onboarding §10). The vault *content* is backed up as the campaign repos already are.

## Consequences

- **Onboarding shape:** one PR adds the three mesh objects + the setup key + the `matrix-users.nix` admin entry; one PR builds the image; one pins+enables the pod. The GitOps-boundary operator handoffs: create the `obsidianbuddy` GitLab project + seed push + bot membership/token (the `runbook-phase8-campaigns.md` §P2 pattern), set the sops values, create the two orchestrator rooms + Spaces, and run the live test.
- **Co-write coordination:** obsidianai and the recording pipeline both push `avernus-dm-vault/main`. Subtree separation (`session-analysis/` vs the prep subtrees) + the `ai/conflict-*` branch-on-race keep them apart, and both correctly trigger publish. A genuine same-file race surfaces as a conflict branch, never a clobber.
- **A second admin credential now exists.** It is non-human, sops-resident, locked-flippable, and scoped to its function — but it is real privilege; the runbook documents its recovery and the kill switch.
- **The assistant draws on the same Claude subscription as the pipeline.** Each is FIFO-serial within itself but independent of the other; the `app/claude` usage gate is fail-open today (the setup-token can't read the usage endpoint — ADR-0027), so cross-consumer coordination is best-effort. Acceptable: interactive use is bursty and human-paced.
- **`netbird/policies.tf` is also touched by the parallel gitlab-accounts work** — whichever merges second rebases.
- obsidianai's `dm_avernus` profile is the original's minus the session-analysis the pipeline now owns: the assistant is the *prep/brainstorm* surface on the same vault, the pipeline the *record* surface.

## Alternatives considered

- **Single-shot pipeline (consume `app/claude`, worker orchestrates the writes)** — rejected by Daniel: it discards the agentic exploration that was the original's whole value (Claude reading the vault and deciding what to link/update), and `app/claude` is single-shot regardless — no tools, no `--resume` (the model is not the constraint: post-#142 it defaults to opus; the agentic *loop* is what it lacks).
- **Extend `app/claude` into an agentic door** — rejected: it would mount the vaults into the pipeline's Claude pod and let long interactive sessions contend with pipeline stages on its single FIFO slot; two runtimes sharing one token is cleaner than one runtime serving two very different lifecycles.
- **A second, dedicated OAuth token** — rejected: unnecessary; one `claude setup-token` serves both pods, halving renewal toil, and the CI-isolation property is unaffected.
- **A full appservice registration** instead of a bot account — rejected: it adds `app_service_config_files`, a rendered registration, an inbound transaction route, and a reverse mesh policy — breaking the no-inbound client-pod shape — for nothing a `/sync` bot lacks at this scale (the simple-bot path is viable precisely because rooms are unencrypted).
- **Pirates in obsidianai's scope** — declined: the pipeline's DM-vault session-analysis already covers the pirate campaign; a pirate DM vault would duplicate it.
- **Keeping the dual-whisper failover** — dropped: the server's FIFO queue (ADR-0027) made the health-check picker dead weight.

## Amendment (2026-09-16): the tool list is `--tools`, checked against what the CLI offers

The Decision's `--allowedTools` curated nothing in this runner: it has passed the list under
`--permission-mode bypassPermissions` since the port (2026-06-13), and in that mode allow rules
decide nothing (measured on claude-code 2.1.270, 2026-09-15: every lane, the email briefing
included, was offered every built-in tool, and 30 days of retained transcripts show the lanes
using Bash and WebFetch they were never meant to have). Since 2026-09-16
([[obsidianai-lane-tools]]):

- **Each run is offered exactly the tools its vault profile names** — the profile's `tools`,
  passed as `--tools`. A profile that names none is offered none, and the retired
  `allowed_tools` key is refused. The sets are Daniel's: the chat rooms (daily, dnd, infra) Bash,
  Read, Write, Edit, Glob, Grep, WebSearch and WebFetch; the recording lanes the same without
  the web; the email briefing Read, Write, Edit, Glob and Grep; the one-turn calls (a room's
  title, a chat's search terms, the voice echo) and the briefing's speech script nothing.
- **Every run reads its own offer.** The CLI's init event lists the tools the run was offered,
  and a run whose list differs from its request fails.
- **The gate reads it too.** `obsidianai-tests` runs the CLI the worker runs, logged out, and
  checks each shipped profile's offer, so a press that moves claude-code to a version where the
  flag means something else is refused before it lands.
- **Bash is offered whole** — `--tools` names tools, not commands — so the `safe-curl` and
  `todoist` patterns left the list. Where Bash is offered, fetching only through safe-curl (the
  rooms) and working offline (the recording lanes) are prompt rules, since curl, git and ffmpeg
  are on the worker's PATH; a Bash sandbox is the open suggestion that would make them more
  ([[obsidianai-agent-limits]]).

## Amendment (2026-09-16): no auto-memory

The CLI's auto-memory kept notes for the daily room outside the vault and git, loaded them into
every session of that lane, and filed brainstorming as decisions. It is off for every run
([[obsidianai-auto-memory-off]]): the runner sets `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, which beats
any settings file (measured on claude-code 2.1.270), and fails a run whose init event names a
memory directory; the gate checks the same on the worker's CLI; the container removes any
`memory/` directory under `~/.claude/projects` at start. The 13 notes it held were deleted, not
migrated (Daniel: *"automemory off - without migrating"*, *"Delete the existing memory files."*).
The vault stays the assistant's only memory.
