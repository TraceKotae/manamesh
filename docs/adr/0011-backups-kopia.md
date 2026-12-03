# 11. Backups with Kopia: graceful stop/start snapshots, msa2-orchestrated

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-08 — per-service **source isolation** (hard constraint + prune gate); Kopia as a **scheduled-availability** repo (RTC-wake 03:00 / idle-then-sleep); **staggered concurrent** stop/start. See the Amendment section.
- Amended: 2026-07-03 — ADR-0045: the wrapper restores **prior state** (never resurrects a deliberately-stopped manual-start pod; tolerates absent units). See the note under *Method*.
- Amended: 2026-07-22 — the (regenerable) Nextcloud **preview cache is excluded** from the nightly source (`--add-ignore '/appdata_*/preview'`, `hosts/kopia/kopia.nix`), shrinking the tree-walk that dominates the nightly. See the note under *Gate evidence*.
- Amended: 2026-09-18 — the Nextcloud **trash bin is excluded** from the same source (`--add-ignore '/*/files_trashbin'`): a delete moves a file there for 180 days, so tidying a backup-exempt external storage was copying it into a backed-up path. Same note.
- Amended: 2026-12-02 — every snapshot **says how far it is while it runs**, read from kopia's own progress line — the one way kopia's CLI tells it — against the source's snapshot before, for the wall (Daniel's calls in [[hub-wall-redesign]] #3). See the Amendment (2026-12-02) section.
- Amended: 2026-12-03 — **the forge's snapshot on forgebee says it too**, msa2 reading it over a door forgebee serves it alone, and the helper lives in estate-lib (Daniel's calls in [[hub-wall-redesign]] #4). See the Amendment's Addition (2026-12-03).

## Context

The `kopia` host (capable-enough CPU, ECC RAM, 2×8TB) is the dedicated backup **repository**, reached over the mesh (ADR-0004). We back up service data and databases with restore confidence. Two shaping facts: the NAS is otherwise an NFS server only (it does no compute), and Nextcloud's data set on the NAS is far too large to relay through msa2 for backup.

## Decision

- **Repository on the kopia host** (ECC guards long-term integrity). Clients connect over the mesh and push client-side-encrypted, deduplicated blobs; the kopia box only ever stores opaque data.
- **Method: graceful stop → snapshot → start (no cold dumps).** For each service: `docker compose down` → Kopia snapshot of that service's data + database volumes → `docker compose up`. The service is cleanly quiesced, so on-disk state (DB files included) is consistent without per-engine dump logic. This is the procedure for **all** services unless genuinely impossible — in which case that service falls back to a hot/online method, recorded per-service.

  > **Amended 2026-07-03 (ADR-0045):** "start" means **restore PRIOR state**, not start
  > unconditionally — the wrapper captures which pod units were active before stopping and the
  > exit trap restarts only those. A manual-start game pod that the idle reaper (or the off-mode
  > flip) stopped is never resurrected by the backup window; an absent unit (off-mode removed
  > it) is tolerated and its frozen tree still snapshots. Always-on services are active at
  > capture time, so their behavior is unchanged.
- **Window: 03:00–07:00 UTC**, accepting the brief outage ("blip") each stop/start causes.
- **Orchestration by msa2.** msa2 owns all service lifecycles, so it drives the window: pod down → snapshot(s) → pod up, service by service.
- **Data paths:**
  - *Most services* — msa2 is the Kopia client: databases (msa2 NVMe) and modestly-sized data are snapshotted by msa2 → kopia box.
  - *Nextcloud (exception)* — its bulk data lives on the NAS and is **too large to hop through msa2**, so a **Kopia client runs on the NAS** and snapshots that data **directly NAS → kopia box**. msa2 still orchestrates: it stops the Nextcloud pod, triggers the NAS-side snapshot over the mesh (alongside the msa2-side DB snapshot), and restarts the pod only once both complete.
- **Retention & verification:** a GFS-style policy (exact counts set at implementation) plus periodic `kopia snapshot verify` and occasional test restores.

## Amendment (2026-06-08): source isolation + scheduled-availability repo

Tightened **before any service is onboarded**, so each service is built backup-isolated from day one and the Phase-9 orchestrator is held to it.

### Per-service source isolation — non-negotiable

Each service is snapshotted from its own stable path(s), yielding a **distinct Kopia source** (`user@host:/path`) per service. Retention is **per-source**: one global GFS default that every source inherits, with a per-service override **only** when a service needs a different duration; a service's multiple sources (e.g. GitLab's NVMe repos+DB and its NAS registry) share **one** retention. **Never snapshot two services through a shared or reused path/source** — Kopia's per-source "keep newest N" lets the last-run service evict the others (the n8n/Nextcloud failure mode). **Gate: pruning one service's source must leave another's intact.**

### Backup by default; exclusions are explicit

Every **stateful** service gets a source. A service is exempt **only** if it is genuinely stateless (e.g. Whisper, LiveKit) or its state is fully reconstructible from git — and the exemption is **recorded in `app/<svc>/`**, never silent. Onboarding §10 forces the per-service decision.

### Kopia is a scheduled-availability repo (off most of the day)

The kopia box wakes on **RTC at 03:00 UTC**, runs the window's backups, then **powers itself off** — saving energy and, as a bonus, keeping the repository **air-gapped** from the live hosts the rest of the day (a compromised host can't reach what isn't powered on).

- **Wake is declarative:** on shutdown the box sets the next 03:00 alarm via `rtcwake` and `poweroff`s — the schedule lives in Nix, not BIOS.
- **Idle-then-sleep (Phase 10 — built last, after orchestration exists):** from **07:00 UTC** a watcher checks every 15 min and powers off only on **sustained** idle — averaged across the interval and held for **≥2 consecutive checks**, so a brief lull between services can't cut a run. Primary signal is **Kopia's own active-session/upload state** (authoritative); inbound on `wt0:51515` + `tank` disk activity are the backstop. (CPU is *not* a useful signal — the server only stores blobs; the clients do the crypto.) **No tight uptime ceiling** — the first full snapshot is long, by design.
- The orchestrator (msa2) **waits for kopia to be reachable** and is **resumable**: a missed or partial night simply continues next window — never half-state.

### Orchestration: staggered, concurrent, stop/start

msa2 starts each service's backup on a **fixed cron-style stagger** (Nextcloud 03:05, GitLab 03:10, …) with **no completion-tracking**. Snapshots to distinct sources **run concurrently** — safe by the isolation rule above. Accepted costs: several services briefly **down at once** during overlaps, and shared P2P bandwidth (concurrency **interleaves**, it doesn't speed up). Method stays **stop → snapshot → start** (no per-engine dump logic). The `zfs snapshot`→upload-while-live optimisation for large bulk is available but **not adopted now** — first measure the real outage by hand (start one backup, time it; the steady-state *incremental* outage matters as much as the first full).

## Consequences

- Consistent backups of every service with **no per-engine dump logic** — stop/start yields a clean on-disk state. Simple and uniform.
- Heavy crypto/dedup runs on the reading client; for Nextcloud that is the NAS (acceptable: incremental snapshots keep steady-state light; the **first full snapshot** is CPU/time-heavy and may need a one-off extended window, and compression can be lowered for already-incompressible media).
- The NAS keeps its "NFS-only in normal operation" character; the lone Kopia client there exists solely because the data size forbids the msa2 hop.
- A short, scheduled outage per service each night. Explicitly accepted.
- Requires an orchestrator on msa2 that sequences stop → snapshot(s) → start within the window and coordinates the NAS-side run for Nextcloud.
- 3-2-1 is reachable later by adding an off-site Kopia target (also over the mesh).

## Implementation (Phase 9 — backups, 2026-06-14, #185 — ops: `docs/runbook-backups.md`)

The backup half of Phase 9, built + initially populated + gated by hand. (Observability is
a parallel workstream; Phase 10 idle-shutdown stays last.)

- **Client connect (`modules/kopia-client.nix`):** a `kopia-mesh` wrapper (connect-if-needed)
  on msa2 + nas. Pinned by the server's **mesh IP `100.94.4.51`** + cert fingerprint —
  **IP-pinned, no DNS in the backup path** (Daniel's call): keeps the hardened nas (no mesh
  DNS) unchanged and matches the already-IP-pinned nas↔msa2 NFS link. Repo identity is the
  OS `root@<host>` → distinct sources `root@msa2:…` / `root@nas:…`.
- **Orchestrator (`hosts/msa2/backups.nix`) + job table (`modules/backup-jobs.nix`):**
  per-service `kopia-backup-<svc>` oneshot — **trap-guarded** stop → snapshot msa2 source(s)
  → (if nas sources) trigger the nas snapshot over SSH and wait → **always** restart the pod
  (exit nonzero on failure for alerting). Staggered nightly timers gated by
  `manamesh.backups.enable`, no `Persistent`.
- **nas-resident side (`hosts/nas/backups.nix`):** `kopia-backup-nas-<svc>` units +
  a least-privilege **forced-command** trigger (`kopiatrigger` user, allowlist + scoped
  sudo — the `reaper-target.nix` shape). New mesh grant `srv_acc_nas_ssh` (`host_msa2 →
  host_nas:22`).
- **Retention (`hosts/kopia/kopia.nix`), declarative + global:** latest 10 / daily 7 /
  weekly 4 / monthly 24 / **annual 4** (hourly 0). annual=4 preserves a ~3-year-old restore
  point across the calendar-year boundary (Daniel's requirement).
- **Initial population (full-outage, Daniel's choice — no live-seed exception):** measured
  first-full stop→snapshot→start outages — craig 22s · n8n 12s · matrix 19s · foundry 42s ·
  gitlab 199s (16.2G nas, ~92 MB/s) · nextcloud 1h56m (716G logical nas, ~90 MB/s). The
  **steady-state nightly incremental**, measured under realistic conditions (both boxes
  rebooted → cold NAS ARC; warm on-disk kopia cache): **nextcloud ~8m43s** — tree-walk bound
  (stat-ing the millions of small preview-cache files), NOT hash/upload (~15 MB with no
  churn); small services are seconds. So the nightly window's dominant cost is Nextcloud's
  ~9–15 min, well within 03:00–07:00 UTC.

  > **Amended 2026-07-22:** the preview cache (`appdata_*/preview`, ADR-0036) is now
  > **excluded** from the `root@nas:/tank/nextcloud` source — a per-source
  > `--add-ignore '/appdata_*/preview'` in `hosts/kopia/kopia.nix` (the DistantHorizons
  > idiom). It is a pure regenerable cache (re-renders on demand) and was the bulk of the
  > tree-walk above, so the nightly shrinks rather than grows as previews accumulate.
  > Zero restore risk: after a restore, Nextcloud simply re-renders previews.

  > **Amended 2026-09-18:** the **trash bin** (`/<uid>/files_trashbin`) is excluded from the
  > same source — a second `--add-ignore` beside the preview rule. A Nextcloud delete does not
  > unlink: it moves the file into that tree for `trashbin_retention_obligation` days
  > ('auto, 180'), and external storages are trashed like any other (only federated shares are
  > exempt), so tidying a storage deliberately kept out of every backup — `tank/imagegen`'s
  > pictures — copied them into a backed-up path. 70 G of standing trash the day this landed.
  > The restore cost is narrow and named: a file created AND deleted between two nightlies was
  > never in a snapshot; anything older than a day is still in the snapshots taken while it
  > lived under `files/`, which is where a restore looks.
- **Gate evidence (backup half):** all sources seeded; n8n **test-restore** clean (exact
  tree); **isolation gate** — pruning craig left n8n untouched; `snapshot verify` 0 errors;
  **failure path** — an induced snapshot failure still restarts the pod + exits nonzero;
  forced-command rejects an unknown service. Pods verified healthy after every restart.

### Pre-flight reachability wait (2026-06-25)

Each `kopia-backup-<svc>` now **waits (bounded ~4 min, pod left UP) for `kopia-mesh repository
status` to succeed BEFORE stop→snapshot→start** — finally implementing the amendment's
"orchestrator waits for kopia to be reachable, resumable" clause (left unbuilt in #185 since the
box stays 24/7). Motivation: a daily ~1–2 min **WAN drop at ~04:00 UTC** (the line/ISP, not the
estate — the idle kopia box sees the same NetBird Signal/Management/Relay storm; it is **not** the
router's 4:30-Berlin reboot = 02:30 UTC, which shows zero disruption) collapsed the mesh and
failed **vaultwarden's 04:00 slot every night** (2026-06-23..25, `no route to host`). One failed
unit lit BOTH `backups_nightly` (the reporter) and `hosts_msa2` (the failed-unit count) with no
real downtime. Fix: the pre-flight wait (rides out the blip with the service still up) **plus**
moving vaultwarden **04:00→03:42 UTC** (a clear mid-window gap). A genuine (>~4 min) outage still
exits nonzero → observability alerts (ADR-0033).

## Amendment (2026-12-02): a snapshot says how far it is while it runs

Deciders: Daniel, in session #3 of [[hub-wall-redesign]] ([[kopia-backup-progress]]), on the agent's
plan: *"1. ok 2. ok"*. Read before the call, in kopia 0.23.1 (the hosts' version): its CLI reports
progress as one human line on stderr, rewritten in place, and only with `--progress`, which is on by
default only at a terminal; no other progress leaves the CLI — the machine-readable one is kopia
server's task API. Measured before it: nextcloud's snapshot on nas runs 2m45s–4m9s a night, with the
service stopped, and the wall said only that it ran.

- **Every snapshot goes through `kopia-snapshot`** (estate-lib's `kopia-snapshot.sh` since the Addition
  below, built by `modules/kopia-client.nix`), on msa2 and on nas, and every job writes the step it is on — asking the
  backup box, stopping, snapshotting, waiting on another box's own snapshot, starting. msa2's go to
  `/run/kopia-progress`, nas's to `/tank/.hubstats/kopia-progress`, which msa2's hoststats reads over
  the mount it already has; it hands each running backup's row on the hub's feed what its job says
  (`hosts/msa2/hoststats/hoststats.py`, `backup_reading`).
- **kopia's human line is read** (Daniel: *"1. ok"*) — a departure from reading a tool only through an
  interface it keeps stable, named before it was built: human output changes when its makers like, and
  the press moves kopia. The departure is held at both ends. The gate's `kopia-progress` check runs
  the hosts' own kopia through the helper and the collector's own reader and holds what the line says
  to kopia's own summary of the snapshot it made, so a kopia that words the line differently reds the
  gate before any box runs it; on the box, a snapshot that has left no line the reader knows is
  `unread`, said in the feed's `degraded`, never a number.
- **How far counts files** (Daniel: *"2. ok"*): the files and links kopia has gone through — hashed
  plus found cached, both in its line — of the files and links in the source's snapshot before, kopia's
  own record (`snapshot list`, about a second inside the window). Not kopia's own percent: with
  `--progress`, kopia's default estimate walks the whole tree a second time while the service is
  stopped, and its `rough` estimate, from the filesystem's counts, read 1.78 TB where kopia counts
  1.56 TB on `/tank/nextcloud` (its ignored previews and trash, compression); the helper asks for
  `rough` so that nothing is walked twice, and uses none of it. Files and not bytes: kopia prints
  bytes to one decimal of their unit, and on `/tank/nextcloud` the files follow the walk's time where
  bytes do not (`daniel/files/Backups`: 51 % of the files, 60 % of the time, 15 % of the bytes).
- **The snapshot never depends on it.** kopia writes its stderr to a file and never through a pipe — a
  Go program ends when its stderr pipe breaks unless it handles SIGPIPE, and kopia does not, so a
  reader that died would have killed the backup; a file that cannot be written leaves the snapshot to
  run as before, unmeasured; the count before is bounded to 30 s; the job's exit is kopia's. kopia's
  own lines still reach the journal, its progress line once, at the end, as a sentence.

### Addition (2026-12-03): forgebee's half, over a door of its own

Deciders: Daniel, in session #4 of [[hub-wall-redesign]] ([[kopia-backup-progress]]), on the agent's
plan: *"D1 A / D2 yes / D3 as recommended"*. Measured before it: the forge's job on forgebee ran two
minutes on 2026-12-03 — the mesh's states 2 s, the pod's stop 14 s, `/var/lib/gitlab` 80 s, the identity
2 s, the pod's start 19 s — while the wall said `on forgebee` for all of it; the count to measure
against, 77,696 files and links, is one `snapshot list` of 1.7 s away on forgebee.

- **forgebee takes the forge's three snapshots through the same helper**, one file at a time as before,
  and writes its own steps — stopping the forge, starting it again — to `/run/kopia-progress` on
  forgebee (forgebee repo `modules/kopia-backup.nix`). So the helper lives in estate-lib
  (`kopia-snapshot.sh`, `kopia-snapshot.nix`), with the half of the gate's check that holds it, which
  each repo runs with its own kopia and its own backup units; the `kopia-progress` check here keeps
  hoststats' half, reading the very runs estate-lib's half made (ADR-0096; Daniel: *"D3 as
  recommended"* — the helper alone, the client's own switch staying [[estate-lib-kopia-client]]'s).
- **msa2 reads forgebee's half over a door of its own** (Daniel: *"D1 A"*): forgebee serves the job's
  state whole and the last 4 KiB of kopia's log, read-only on its wt0:8736, and nothing else, and
  netbird's `srv_acc_forgebee_backup_tcp` lets msa2 alone reach it. Not the facts door msa2 already
  reads on 8733, which serves the firewall from a module queued to move to estate-lib; not the
  trigger's SSH channel, which would make the backup's own path a relay; and no polling over SSH, a
  login every five seconds. A read that times out, is refused, or answers anything but the file or
  404 is `unread`, named in `degraded`; 404 is a box that has not begun.
- **forgebee's own stop and start show on the row** (Daniel: *"D2 yes"*): `stopping forge`, then the
  fill on `forgebee · /var/lib/gitlab · 2 of 3`, then `starting forge`; `on forgebee` only before
  forgebee's first word, or where its half cannot be read.

## Alternatives considered

- **Cold logical dumps (`pg_dump`, etc.) before snapshot** (previous draft) — superseded: stop/start gives whole-stack consistency (DB + app state) without engine-specific tooling, at the cost of a short outage we accept.
- **Routing Nextcloud's data through msa2** — rejected: doubles the transfer of a very large data set and bottlenecks on msa2; a NAS-resident client backs it up directly.
- **Filesystem/ZFS snapshots only** — fast and local but not off-host; complementary at best.
- **Restic / Borg** — comparable; Kopia chosen for its repository model, dedup, and built-in verification.
