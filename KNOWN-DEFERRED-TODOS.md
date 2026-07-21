# Known Deferred TODOs

Intentionally-deferred work — known issues we've **decided not to fix yet**, captured with
enough context to pick up cold in a fresh session. This is not a tracker for unknowns;
every entry is a deliberate deferral. Remove an entry once it's fixed (fold the detail
into the PR / runbook).

---

## obsidianai — vault FTS index races the NetBird sidecar at startup

- **Logged:** 2026-06-20
- **Severity:** low — degraded search context, self-limiting; NOT an outage.
- **Same bug class as:** PR #259, which fixed the *orchestrator-room* version of this race.
  This is its *vault-index* sibling, deliberately left out of #259 to keep that PR focused.
  Background: memory `mesh-pod-startup-race`, and the 2026-06-20 field lesson in
  `docs/runbook-obsidianai.md`.

**Symptom.** On every obsidianai pod (re)start, two tracebacks appear in
`docker logs obsidianai`:
`vault/indexer.py:47 clone_or_pull` → `git pull --ff-only … gitlab.manamesh.org … Could
not connect … after 1 ms` — one per vault profile (`daily`, `dnd`).

**Root cause.** `main.lifespan` runs the per-profile vault indexer
(`indexer.clone_or_pull()` then `reindex()`, `app/obsidianai/src/main.py` ≈L81–98) as a
**one-shot, best-effort** step **before the NetBird sidecar has finished peering** — the
exact window that used to strand the orchestrator rooms. The failure is caught ("Vault
indexing failed for profile … (continuing anyway)"), so the bot still starts, but the
FTS5 search index is **not rebuilt this boot** and stays stale until the next clean
restart that wins the race.

**Why it's only "low".** The *worker* re-`git pull`s the full vault per job
(`worker_vault_path`), and the index clone persists from the prior boot, so the agent
still reads current notes — only the bot's FTS context pre-selection (the "N context
notes" it injects) is stale. No messages are dropped.

**Fix options (decide in the follow-up session).**
1. **Retry until success** — mirror the orchestrator-room fix
   (`MatrixBot._provision_orchestrator_rooms` in `app/obsidianai/src/bot/matrix_bot.py`).
   Indexing isn't on the bot's sync task, so it needs its own retry/deferral wrapper.
2. **Defer indexing to after proven connectivity** — kick it from `sync_forever` (after the
   first successful sync) or a background task instead of from `lifespan`. Cleanest robust fix.
3. **Entrypoint mesh-gate** — `app/obsidianai/src/entrypoint.sh` curl-waits for
   `gitlab.manamesh.org` / `matrix.manamesh.org:443` before `python main.py`. Simplest and
   also de-noises first-boot logs, but a fixed timeout doesn't eliminate the one-shot flaw
   the way a retry does → treat as defense-in-depth on top of 1 or 2, not a replacement.

**Pointers.** `app/obsidianai/src/main.py` (lifespan indexer loop) ·
`app/obsidianai/src/vault/indexer.py` (`clone_or_pull`, `reindex`) ·
`app/obsidianai/src/bot/matrix_bot.py` (`_provision_orchestrator_rooms` — the precedent) ·
`docs/runbook-obsidianai.md` (2026-06-20 field lesson).

---

## Nextcloud preview cache inflates the nightly Kopia tree-walk

- **Logged:** 2026-06-22
- **Severity:** low — a backup-window efficiency cost, not correctness; nothing is at risk.
- **Trigger:** ADR-0036 turned on server-side previews (images + video, on-demand). Previews cache
  under `/tank/nextcloud/appdata_*/preview` — the **nas-resident** Kopia source.

**Why deferred.** The preview cache is a pure, **regenerable** cache (re-renders on demand), yet it
lands in the NAS Kopia source and adds to the nightly small-file **tree-walk** that ADR-0011 /
`docs/runbook-backups.md` already call the *dominant* nightly cost (~8–9 min, tree-walk-bound, not
hash/upload). On-demand keeps the cache to only-viewed files, so it isn't urgent — but excluding it is
the single highest-leverage backup tidy-up and would *shrink* the existing nightly, not just hold the
line.

**The fix (decide in the follow-up session).** A per-source Kopia exclude on the nas-resident client:
`kopia policy set /tank/nextcloud --add-ignore '/appdata_*/preview'` — declaratively via the
`hosts/kopia/kopia.nix` `policy set` idiom; the nextcloud snapshot itself is defined in
`hosts/nas/backups.nix`. Zero data risk (regenerable). Amend `docs/adr/0011-backups-kopia.md` +
`docs/runbook-backups.md` with the exclusion when done.

**Pointers.** `hosts/nas/backups.nix` (nextcloud snapshot source) · `hosts/kopia/kopia.nix` (`policy
set` idiom) · `docs/adr/0011-backups-kopia.md` (tree-walk-is-dominant note) · ADR-0036 / memory
`nextcloud-previews`.

---

## edgewalk-archive can fail systemically and SILENTLY

- **Logged:** 2026-07-20
- **Severity:** medium — no data loss (GitLab holds every artifact), but a *systemic* archive
  failure is invisible for hours. It hid a real ~5 h outage today (the uid/permission break,
  #543/#544) and would hide the next one exactly the same way.

**Why it's silent (all three verified).** (1) The `up_linux/up_windows/up_android` tasks in
`app/kestra-flows/edgewalk-archive-one.yaml` are `allowFailure: true` — correct for *"one
expired artifact must not abort the batch"*, but it can't tell that from *"every write is
denied"*; both end the execution **WARNING**. (2) The flow's `errors:` → `matrix-notify`
handler only fires on **FAILED** — there were 0 FAILED executions across the entire outage
(1106 SUCCESS / 103 WARNING / 0 FAILED). (3) Gatus only probes kestra `/ping`, which stayed
200 throughout. Same blind spot as the gmail-sort episode (memory `kestra`).

**The fix (decide in the follow-up session).** Copy the **taskmesh** pattern (ADR-0044): the
flow's final task POSTs `success|failure` to a Gatus **push** endpoint guarded by a heartbeat
dead-man's-switch. Its own config comment states the case — *"one signal covers everything
silent: kestra down, the flow broken or unscheduled, gitlab unreachable."* Needs a push token
(sops, mirroring `taskmesh_gatus_push_token`) + a `scar_kestra` grant like #404.

**Design note — do NOT just drop `allowFailure`.** `dl_*` is also `allowFailure`, so a benign
expired artifact would leave `outputs.dl_x.uri` undefined and cascade into a hard failure —
trading silent-when-broken for noisy-when-fine. Assert the **end state** (did the expected
files land in the destination folder?) and push *that* verdict. A `dl_*` failure is benign
(artifact gone, nothing to do); an `up_*` failure never is (we have the bytes and can't store
them).

**Pointers.** `app/kestra-flows/edgewalk-archive-one.yaml` (the flow) ·
`control/rpi5/gatus/config.yaml` ~L404 (the taskmesh push+DMS precedent) · ADR-0044 (push
pattern) · ADR-0047 (the archive) · memory `kestra`.

---

## Large-image digest bumps can time out the 5-minute pod-start

- **Logged:** 2026-07-20
- **Severity:** low–medium — self-inflicted quarantine on any digest bump to a large image
  (>~4 GB), recoverable by pre-pull but a trap for anyone who doesn't know the recipe.

**Root cause.** `docker compose up` pulls a changed image **during** pod start, inside
systemd `TimeoutStartUSec=5min` on the pod unit. kokoro-fastapi-cpu is **5.4 GB**; its
`:latest` digest bump (#527) couldn't pull in time → pod-start timed out → activation exit 4
→ rollback + quarantine of a perfectly good image. This is the **one** quarantine class a
same-SHA re-deploy fixes (pre-pull, then clear the quarantine — layers are cached, pod start
is instant). The manual recipe is now in `update-guide.md`; this entry is about removing the
trap entirely.

**Fix options (decide in the follow-up session).**
1. **Pre-pull step in the deploy** before `switch-to-configuration` (`modules/deploy-pull.nix`
   or `modules/service-pod.nix`) — pull the compose's images first so the switch never races a
   cold pull. Cleanest; benefits every service; no per-pod tuning.
2. **Raise `TimeoutStartSec`** for the known-large-image pods (tts/kokoro, whisper, jellyfin,
   foundry, gitlab). Blunter, per-pod, and still races if the connection is slow enough.
3. **Status quo** — always pre-pull by hand for a large-image bump (documented in
   `update-guide.md`). Cheapest; relies on memory.

Option 1 is the right long-term answer.

**Pointers.** `update-guide.md` (§"Large images: pre-pull before you merge") ·
`modules/deploy-pull.nix` (the switch path) · `modules/service-pod.nix` (pod
`TimeoutStartSec`) · ADR-0021 (staging) · memory `deploy-loop-pod-verification`.

---

## dnd-worker's python base image has no single-service refresh vehicle

- **Logged:** 2026-07-20
- **Severity:** low — image drift only; no functional issue. dnd-worker runs, just on an older
  python base than the other pipeline services that got refreshed.

**Why deferred.** Its base only refreshes when *something* touches `app/dnd-worker`'s build
inputs to trigger the GitLab rebuild + pin. There's no pending honest change to ride, and
manufacturing a filler commit to force the rebuild was **explicitly declined** (Daniel, no
scaffolding — memory `daniel-working-style`). Renovate can't propose it either: the running
image is a mesh-registry digest (pin-bot territory, not Renovate — ADR-0031), and the base
`FROM` bump needs a Dockerfile-touching change that isn't currently warranted on its own.

**The fix.** Fold the base refresh into the **next legitimate dnd-worker change** (any
Dockerfile/`app/**` edit rebuilds it and the pin-bot carries the new digest), or raise a
deliberate base-bump PR if/when the drift becomes worth a standalone rebuild. Do **not** create
a no-op commit purely to trigger it.

**Pointers.** `app/dnd-worker/Dockerfile` (the `FROM`) · ADR-0031 (rebuild/pin cadence) ·
memory `image-pinbot-and-opus`, `daniel-working-style`.

---

## Mullvad IPv6 exit fix (#514) is applied but not empirically verified

- **Logged:** 2026-07-20
- **Severity:** verification-pending, not a deferred fix. The change is **merged and applied**
  (`netbird/routes.tf`, `network_id … -v6` suffix so `::/0` counts as an independent exit node
  per netbird 0.74.2 `SetExclusiveExitNode` / PR #6640). What's outstanding is confirming it
  actually stops the leak.

**Why it needs Daniel, not a session.** Route *selection* is client-side and keyed to the old
network id, so each exit consumer must toggle the exit node **off then on once** to pick up the
renamed route: on the **phone** and on **nixsurfer** (the two `acc_exit` peers). ⚠️ not on the
phone *while* relying on that tunnel. Then `netbird status -d` on each should show the IPv6
default route going through the exit, with no clearnet IPv6 leak.

**Pointers.** `netbird/routes.tf` (the `-v6` route) · #514 · memory `mullvad-exit-node`
(⭐⭐ mesh pushes NO DNS; IPv6 exit is the open verification).

---

## Staged reboots have no off-host visibility (reboot-round Increment A)

- **Logged:** 2026-07-21 (ADR-0049 session; design agreed, deliberately deferred)
- **Severity:** low-and-dormant — the 2026-07-21 reaper drill cleared all staged debt, so
  nothing is staged *today*; the next flake.lock kernel-triad bump (t2) re-creates it.

**Gap.** An ADR-0021-staged host reports `success` to `deploy_<host>` (staged IS healthy),
so a "reboot pending for N days" state is invisible off-host and can silently age. Agreed
design, not yet built: track `staged_since` (the staged file's mtime resets on every
restage — needs a first-staged marker), push a `reboot_<host>` Gatus signal with a ~24h
grace window, and write the reboot-round runbook (whole-estate event: stop ALL pods —
Daniel's simplification; t0/t1 structurally cannot stage a reboot; the reaper is the
proven vehicle, drill-validated 2026-07-21 including the msa2→nas→kopia NFS ordering).

**Pointers.** ADR-0021 · ADR-0049 · `control/rpi3-reaper/reaper-mission.sh` · memory
`update-automation-adr-0049` (drill timeline).

---

## taskmesh-sync can zombie and starve its own schedule

- **Logged:** 2026-07-21
- **Severity:** medium — it already happened: a sync hung RUNNING from 2026-07-20T22:00Z,
  and Kestra does not evaluate a Schedule trigger while its execution runs → ~17h of no
  syncs. The 4h DMS paged at 07:41 and went unnoticed until the reaper drill.

**Fix (decided, not built).** Task-level `timeout` on taskmesh-sync's network tasks (a
hung SaaS call must never hold the slot forever) + `recoverMissedSchedules: NONE`
(reconcile flows gain nothing from replaying missed ticks — the #546 principle, already
applied to update-train). Recovery verb, hard-won: kill is
`DELETE /api/v1/executions/<id>/kill` (POST 404s); the trigger fires itself seconds later.

**Pointers.** `app/kestra-flows/taskmesh-sync.yaml` · memory `update-automation-adr-0049`
(zombie post-mortem) · memory `kestra`.

---

## kopia is not a deploy-reporter (deploy_kopia absent by design)

- **Logged:** 2026-07-21 (#551 scope cut)
- **Severity:** low — kopia's actual job is covered by `backups_nightly`; only its
  deploy-loop verdict (quarantine/staged) is invisible off-host.

**Why deferred.** The Gatus push token rides `gatus-push.yaml`, whose `.sops.yaml` rules
exclude the kopia host — enabling `manamesh.deployPull.reportToGatus` there without the
re-key would break its deploy. Fix = re-key `gatus-push.yaml` for kopia, flip the flag,
add a `deploy_kopia` external endpoint (7h, the msa2/nas shape).

**Pointers.** `modules/deploy-pull.nix` (`reportToGatus`) · `.sops.yaml` ·
`control/rpi5/gatus/config.yaml` §deploy · #551 PR comment.
