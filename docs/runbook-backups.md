# Runbook — Kopia backups (Phase 9, ADR-0011)

Operational guide for the estate's off-host backups. Architecture is ADR-0011; this is the
"how do I…" companion. **The repo is on the kopia box; clients push client-side-encrypted,
deduplicated blobs over the mesh.** kopia 0.23.0.

## What is backed up (per-service isolated sources)

Each path is its own Kopia source `root@<host>:/path` (the source-isolation gate — never
reuse a path across services). Defined once in `modules/backup-jobs.nix`.

| Service | `root@msa2:` (NVMe) | `root@nas:` (tank, nas-resident client) |
|---|---|---|
| nextcloud | `/var/lib/nextcloud` | `/tank/nextcloud` |
| gitlab | `/var/lib/gitlab` | `/tank/gitlab` |
| matrix | `/var/lib/matrix` | `/tank/matrix` |
| n8n | `/var/lib/n8n` | — |
| craig | `/var/lib/craig` | — |
| foundryvtt | `/var/lib/foundry/avernus` + `/var/lib/foundry/pirates` | — |

Multi-source services (nextcloud/gitlab/matrix) are a **restore pair** captured in ONE
pod-stopped window (the DB on msa2 references blobs/media on the nas).

**Exempt** (no source, recorded in `app/<svc>/README.md`): claude, dndlog, dnd-worker,
gitlab-runner, hello, livekit, obsidianai, vault, whisper.

## How it runs

- **Method:** ADR-0011 graceful **stop → snapshot → start**. The msa2 orchestrator
  (`hosts/msa2/backups.nix`) per service: `trap restart-pod EXIT` → stop the pod →
  `kopia-mesh snapshot create` the msa2 source(s) → if the service has nas sources, SSH to
  the NAS forced-command trigger and **wait** (`--wait`, blocks) → the trap restarts the
  pod. **The pod ALWAYS comes back, even if a snapshot fails** (the unit then exits nonzero
  so observability alerts).
- **Schedule:** one staggered `kopia-backup-<svc>.timer` per service (03:05–03:55 UTC),
  concurrent, no completion-tracking BETWEEN services (ADR-0011 amendment). Armed by
  `manamesh.backups.enable` (msa2). **No `Persistent`** — a missed night waits for the next
  window, never fires midday.
- **nas side** (`hosts/nas/backups.nix`): msa2 stops the pod, then triggers
  `kopia-backup-nas-<svc>.service` over SSH. The trigger is least-privilege: a
  `kopiatrigger` user whose key forces one dispatch script (allowlist + scoped sudo —
  mirrors `modules/reaper-target.nix`). The NAS snapshots `/tank/<svc>` **directly**
  nas → kopia (no msa2 hop — the data is too large).
- **Client connect:** the `kopia-mesh` wrapper (`modules/kopia-client.nix`) connects
  on demand (idempotent) to `https://100.94.4.51:51515`, pinned by the server cert
  fingerprint. Repo identity = OS `root@<host>` → `root@msa2` / `root@nas`. **IP-pinned, no
  DNS in the backup path** (re-pin if kopia re-enrolls — like `hosts/nas/nfs.nix`).

## Retention (declarative, global on the server — `hosts/kopia/kopia.nix`)

`latest 10 / daily 7 / weekly 4 / monthly 24 / annual 4` (hourly 0). **annual 4** keeps a
~3-year-old restore point across the calendar-year boundary (Daniel's requirement). Every
source inherits this. Maintenance (hourly quick / daily full, on the server) GCs the
expired snapshots' unreferenced blobs.

## Run a backup by hand

```sh
# on msa2 — one service (blocks until done; stops+restarts the pod):
systemctl start kopia-backup-<svc>.service        # nextcloud|gitlab|matrix|n8n|craig|foundryvtt
journalctl -u kopia-backup-<svc>.service -f       # watch
# async (long ones, e.g. nextcloud ~2h): add --no-block, then poll is-active.
```

**For long/supervised runs, pause deploy-pull first** so a deploy can't `up` a pod
mid-snapshot (the GitLab CE→EE cutover idiom):
```sh
for h in msa2 nas kopia.manamesh.org; do ssh root@$h systemctl stop manamesh-deploy-pull.timer; done
# … run the backup, verify the pod is back healthy …
for h in msa2 nas kopia.manamesh.org; do ssh root@$h systemctl start manamesh-deploy-pull.timer; done
```

## Inspect

```sh
# A CLIENT sees only ITS OWN sources (kopia server-mode per-user visibility):
ssh root@msa2 'kopia-mesh snapshot list root@msa2:/var/lib/nextcloud'
ssh root@nas  'kopia-mesh snapshot list --all'        # nas sources

# FULL repo inventory — query the SERVER (it has all sources):
ssh root@kopia.manamesh.org 'KBIN=$(ls -d /nix/store/*-kopia-*/bin/kopia|head -1); \
  KOPIA_CONFIG_PATH=/var/lib/kopia/repository.config KOPIA_CACHE_DIRECTORY=/var/lib/kopia/cache \
  $KBIN snapshot list --all'
```

## Restore  ⭐ (the reason this exists)

A snapshot's **root id** is the `k…` token in `snapshot list`. Run restores from the host
that owns the source (msa2 for NVMe sources, nas for `/tank` sources).

```sh
# pick the latest root id:
sid=$(kopia-mesh snapshot list root@msa2:/var/lib/n8n | grep -oE 'k[0-9a-f]{30,}' | tail -1)

# whole source to a scratch dir (verifies every block as it restores):
kopia-mesh restore "$sid" /tmp/restore-n8n

# a single file/subtree:
kopia-mesh restore "$sid/data/config" /tmp/restore-config
```

**Disaster recovery of a whole service (overwrite live):**
```sh
systemctl stop manamesh-pod-<svc>.service          # quiesce
kopia-mesh restore "$sid" /var/lib/<svc>           # nas sources: restore into /tank/<svc> ON the nas
# fix ownership if needed (see app/<svc> tmpfiles, e.g. db = uid 70, nextcloud html = 33)
systemctl start manamesh-pod-<svc>.service
# verify the service responds (occ status / curl / psql) — NOT just unit-active.
```
For a multi-source service restore the **same night's** msa2 + nas snapshots (the restore
pair). Always restore to a scratch dir and inspect before overwriting live.

## Verify integrity

```sh
# on the server (sees all): sample-read content + check all referenced objects exist
ssh root@kopia.manamesh.org 'KBIN=$(ls -d /nix/store/*-kopia-*/bin/kopia|head -1); \
  KOPIA_CONFIG_PATH=/var/lib/kopia/repository.config KOPIA_CACHE_DIRECTORY=/var/lib/kopia/cache \
  $KBIN snapshot verify --verify-files-percent=3'
```

## Measured outages (initial population, 2026-06-14 — ADR-0011 "measure the real outage")

**First-FULL** stop→snapshot→start, by hand: craig 22s · n8n 12s · matrix 19s · foundry 42s ·
gitlab 199s (16.2G nas, ~92 MB/s) · **nextcloud 1h 56m** (716G logical nas, ~90 MB/s).

**Nightly incremental — measured under realistic conditions** (both boxes rebooted → cold
NAS ARC = disk reads like a real night; kopia client cache persists on-disk = warm, as
nightly): **nextcloud ~8m 43s** (nas snapshot 8m13s + pod stop/start). With no churn only
~15 MB uploaded — so the outage is almost entirely the **tree-walk** (stat-ing the millions
of small preview/thumbnail files), NOT hashing/upload. Real nights add a little for actual
user changes (hash+upload of new files), so budget **~9–15 min**. The small services'
nightlies are seconds. This is the ADR-0011 "steady-state incremental outage" figure.

## Gotchas

- **A client can't see another client's snapshots** (server-mode isolates per user) — this
  is by design; use the server for the full view.
- **kopia box is always-on for now.** The RTC-wake / idle-shutdown (ADR-0011 amendment) is
  **Phase 10, not yet built** — so backups land whenever they run; no wake coordination yet.
- **Re-pin on re-enroll:** the kopia mesh IP (`modules/kopia-client.nix`), the nas mesh IP +
  host key (`hosts/msa2/backups.nix`) — same idiom as `nfs.nix` / deploy-pull host keys.
- **Deploy during the window:** timers have no `Persistent` and the window is short; a deploy
  that changes a pod mid-snapshot is rare but possible — for long/manual runs, pause
  deploy-pull (above).
