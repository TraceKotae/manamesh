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
| craig | `/var/lib/craig` | — |
| foundryvtt | `/var/lib/foundry/avernus` + `/var/lib/foundry/pirates` | — |
| vaultwarden | `/var/lib/vaultwarden` | — |

Multi-source services (nextcloud/gitlab/matrix) are a **restore pair** captured in ONE
pod-stopped window (the DB on msa2 references blobs/media on the nas).

**forge** is forgebee-resident: one job, three `root@forgebee:` sources — the mesh's two
Terraform states (`/run/kopia-backup-forgebee-forge/applier-states`, copied under the applier's
lock before the pod stops), then, with the pod stopped, `/var/lib/gitlab` and the forge's mesh
identity (`/var/lib/docker/volumes/manamesh-forge_nb-state/_data`). The order a restore follows,
and the states' own restore, are forgebee's README («The forge», «The mesh's Terraform»).

**gatus** is wallbee-resident, the forge's shape: one job, one `root@wallbee:` source — the
watch-tower's mesh identity, the sidecar's volume in Gatus's pod
(`/var/lib/docker/volumes/manamesh-gatus_nb-state/_data`), the peer `watchpi` at the address every
box pushes to. It is taken **while the pod runs** (Daniel: *"identity only"*): the identity is
`default.json`, which the sidecar writes when it enrolls and not after, and Gatus's history is not
backed up. wallbee's client is estate-lib's `kopia-client.nix`; its unit refuses, by name, a volume
docker does not know or one without a non-empty `default.json`, so kopia keeps its last good copy.
The restore is wallbee's `app/gatus/README.md`, «If the disk is lost». Proven 2026-11-12: the first
snapshot (`k89d3ef0…`, 5.8 KB) restored into `/run` on wallbee, all four files equal to the live
ones by sha256 ([[watchtower-identity-backup]]).

**Exempt** (no source, recorded in `app/<svc>/README.md`): claude, dndlog, dnd-worker,
gitlab-runner, hello, livekit, obsidianai, vault, whisper.

## How it runs

- **Method:** ADR-0011 graceful **stop → snapshot → start**. The msa2 orchestrator
  (`hosts/msa2/backups.nix`) per service: **pre-flight wait** until `kopia-mesh repository status`
  succeeds (rides out a transient mesh/WAN blip with the service still UP; bounded ~4 min, else skip
  the window) → `trap restart EXIT` → stop the service's unit(s) →
  snapshot the msa2 source(s) through `kopia-snapshot` → if the service has nas sources, SSH to
  the NAS forced-command trigger and **wait** (`--wait`, blocks) → the trap restarts them.
  **The service ALWAYS comes back, even if a snapshot fails** (the unit then exits nonzero
  so observability alerts). Each step, and how far each snapshot is, is written as it goes
  (*How far a running backup is*, below).
- **Which unit gets stopped — BOTH dialects** (ADR-0080 rule 4, `serviceUnitsFor`): a lane-2
  service is its `manamesh-pod-<svc>`, a lane-1 service is its `container@<svc>`, and
  foundryvtt maps over its *enabled* instances. This matters because the wrapper deliberately
  **tolerates a unit that does not exist** and calls it a cold snapshot — right for an
  off-mode game pod, and a lie for a lane-1 service, whose container is running while its pod
  unit is gone: the snapshot would run against a live SQLite, exit 0 and stay green. A
  build-time assertion refuses any msa2-resident job (one with `msa2Paths`) whose service is
  neither a declared pod nor a declared container, so the next lane-1 migration fails the
  gate instead of quietly snapshotting live. Jobs with no `msa2Paths` are resident elsewhere
  (`forge` snapshots forgebee-side and does its own stop/start) and are exempt.
  ⚠ If a container's NAME differs from its service name (the 11-char veth limit forced
  `claude-usage` → `claudeusage`), the **job key must match the container name** — the
  assertion is what turns that mismatch into a build failure rather than a silent live
  snapshot.
- **Schedule:** one staggered `kopia-backup-<svc>.timer` per service (03:05–03:55 UTC; plus
  vaultwarden at **03:42**), concurrent, no completion-tracking BETWEEN services (ADR-0011
  amendment). Armed by `manamesh.backups.enable` (msa2). **No `Persistent`** — a missed night
  waits for the next window, never fires midday. Slots deliberately avoid ~04:00 UTC (see the
  WAN-blip gotcha below).
- **The press's part 3 starts the same units** before it reboots anything (ADR-0102 decision 8;
  [[press-takes-its-snapshots]]; `hosts/msa2/press/README.md`, «A run of part 3»). It first
  asks the repo the jobs' own pre-flight question and stops nothing when it gets no answer; then
  it stops every service through `manamesh-stop-pods`, so each job finds its service down,
  snapshots it cold and starts nothing — ntfy's, which the stop keeps up, stops and restarts the
  pager itself and goes first and alone; the others start 20 s apart. **The forge's job is not
  taken by part 3**: forgebee's own reboot unit takes that snapshot in its own turn. A job whose
  start does not return 0, or whose stamp is not newer than its start, stops the press before any
  reboot; the job's unit stays failed and pages through `hosts_msa2`, and `backups_nightly` reds at
  07:10. The nightly timers stay until [[press-takes-the-backups]] switches them off.
- **nas side** (`hosts/nas/backups.nix`): msa2 stops the pod, then triggers
  `kopia-backup-nas-<svc>.service` over SSH. The trigger is least-privilege: a
  `kopiatrigger` user whose key forces one dispatch script (allowlist + scoped sudo —
  the shape of the estate's shutdown user, estate-lib's `estate-off.nix`). The NAS snapshots `/tank/<svc>` **directly**
  nas → kopia (no msa2 hop — the data is too large).
- **Client connect:** the `kopia-mesh` wrapper (`modules/kopia-client.nix`) connects
  on demand (idempotent) to `https://100.94.4.51:51515`, pinned by the server cert
  fingerprint. Repo identity = OS `root@<host>` → `root@msa2` / `root@nas`. **IP-pinned, no
  DNS in the backup path** (re-pin if kopia re-enrolls — like `hosts/nas/nfs.nix`). forgebee runs
  an adapted copy of this module, and wallbee estate-lib's `kopia-client.nix`, which takes the
  address and the fingerprint from the box and hands kopia the password through its environment.

## Retention (declarative, global on the server — `hosts/kopia/kopia.nix`)

`latest 10 / daily 7 / weekly 4 / monthly 24 / annual 4` (hourly 0). **annual 4** keeps a
~3-year-old restore point across the calendar-year boundary (Daniel's requirement). Every
source inherits this. Maintenance (hourly quick / daily full, on the server) GCs the
expired snapshots' unreferenced blobs.

## Run a backup by hand

```sh
# on msa2 — one service (blocks until done; stops+restarts the pod):
systemctl start kopia-backup-<svc>.service        # nextcloud|gitlab|matrix|craig|foundryvtt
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

## How far a running backup is

Every job writes the step it is on, and every snapshot — on msa2, on nas and on forgebee — kopia's own
progress beside it, through `kopia-snapshot` (estate-lib's `kopia-snapshot.sh`; [[kopia-backup-progress]],
ADR-0011's amendment of 2026-12-02 and its addition of 2026-12-03). The wall's backup row reads it
through hoststats. By hand, on msa2:

```sh
cat /run/kopia-progress/<svc>.json                             # the step; for a snapshot, where and the count before
tr '\r' '\n' < /run/kopia-progress/<svc>.log | tail -n 1       # kopia's last progress line
cat /tank/.hubstats/kopia-progress/<svc>.json                  # nas's snapshot, as nas writes it on its tank
tr '\r' '\n' < /tank/.hubstats/kopia-progress/<svc>.log | tail -n 1
curl -s http://100.94.200.1:8736/forge.json                    # the forge's job, as forgebee serves it
curl -s http://100.94.200.1:8736/forge.log | tr '\r' '\n' | tail -n 1
jq '.timers[] | select(.unit == "kopia-backup-<svc>.timer") | .backup' /var/lib/hoststats/latest.json
```

- **forgebee's half** is the forge's job, which forgebee's own unit takes: it writes to
  `/run/kopia-progress/forge.{json,log}` on forgebee, and forgebee serves the two read-only on its
  wt0:8736 — the state whole, the log's last 4 KiB, a file not there 404, nothing else — to msa2
  alone (netbird `srv_acc_forgebee_backup_tcp`; forgebee repo `modules/kopia-backup.nix`). Only msa2
  reaches that port: from an admin station, read the files on forgebee itself.

- **The step** is `ask` (the pre-flight wait for the backup box), `stop`, `snapshot`, `away` (the box
  in `box` takes its own snapshot now — nas, forgebee, wallbee) or `start`. A step older than the run's
  start is an earlier run's, and hoststats leaves it unsaid. Where msa2 reads the box's own half — nas's
  and forgebee's — the row carries the box's word in place of `away`: its snapshot, and forgebee's own
  `stop` and `start` of the forge, with its `host`. wallbee's half is not read: it takes under a second.
- **How far** is the files and links kopia has gone through — `hashed` plus `cached` in its line —
  over `before`, the files and links of the source's snapshot before (`snapshot list`; a symlink counts
  among the files in kopia's line and apart in a summary, so `before` sums the two). A tree that grew
  overnight fills to the whole before its snapshot ends. `before` is null for a source's first
  snapshot: nothing to measure against.
- **The journal** keeps kopia's own lines, and at each snapshot's end one sentence for its progress
  line: `==> 326730 files and links gone through (52 hashed, 326678 cached), 1.1 GB uploaded — the
  snapshot before held 326730`.
- **`unread`** on the feed, named in the attention pane's feeds row, is a read that could not look: the
  count before could not be listed or read, the progress file could not be written, the tank did not
  answer within 2 s, forgebee's door did not answer within 2 s or answered anything but the file or a
  404, or a snapshot a minute old has left no line hoststats knows — the last means kopia words its line
  differently now, which the `kopia-progress` checks of manamesh's and forgebee's gates exist to catch
  first.
- **A job's first run can miss nas's half for up to a minute** — as built, by Daniel's call
  (2026-12-02: *"keep it as documented"*). nas's two files for a job are made by its first run with
  `kopia-snapshot`, and later runs only rewrite them. While msa2 waits on nas, hoststats looks for
  the job's file; if it looks before nas has made it, msa2's NFS client remembers that the name does
  not exist and answers so without asking nas until it checks the folder again — measured
  2026-12-02: 45–61 s after nas made the file. Meanwhile the row reads `on nas` and orbits, never a
  number. A file that exists is read fresh at every open, its rewrites seen within the writer's own
  second (measured), so it comes back only for a new job with nas sources, or files deleted from
  `/tank/.hubstats/kopia-progress`. nas reboots and msa2 reboots do not bring it back: the files are
  on the tank's disks. Not fixed on purpose: placeholder files made at nas's boot, or a `/tank` mount
  that remembers no missing name (every service's reads on msa2), would each cost more than a
  first run's minute.
- **None of it can fail a backup**: kopia writes to a file, never a pipe (a Go program dies on a broken
  stderr pipe); a file it cannot write leaves the snapshot to run without `--progress`; the exit is
  kopia's. `--progress-estimation-type=rough` keeps kopia's own estimate from walking the tree a second
  time inside the window — its percent is not used.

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
sid=$(kopia-mesh snapshot list root@msa2:/var/lib/craig | grep -oE 'k[0-9a-f]{30,}' | tail -1)

# whole source to a scratch dir (verifies every block as it restores):
kopia-mesh restore "$sid" /tmp/restore-craig

# a single file/subtree:
kopia-mesh restore "$sid/db" /tmp/restore-craig-db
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

Since 2026-07-22 the **preview cache is excluded** from the nextcloud source
(`--add-ignore '/appdata_*/preview'` on `root@nas:/tank/nextcloud`, set declaratively in
`hosts/kopia/kopia.nix`): it is regenerable cache and was the bulk of that tree-walk, so
expect the nextcloud nightly to come in **under** the figures above and stay flat as
previews accumulate. Restores just re-render previews on demand.

Since 2026-09-18 the **trash bin is excluded** too (`--add-ignore '/*/files_trashbin'`, same
file, same source): a Nextcloud delete moves the file to `/tank/nextcloud/<uid>/files_trashbin`
for 180 days rather than unlinking it, so tidying an external storage that is deliberately
backup-exempt — `tank/imagegen`'s pictures — was putting those files in the nightly. 70 G of
standing trash when it landed. **A trashed file is still on the tank**: excluding it from the
backup frees backup space, never disk — emptying the trash is what frees the pool.

## Monitoring (the Gatus seam — ADR-0033)

Backup health is surfaced to Gatus on the Pi. msa2's `backup-reporter` unit
(`hosts/msa2/backup-reporter.nix`) runs **once per night at 07:10 UTC** (just outside the
03:00–07:00 Gatus maintenance mute, so a failure pages) and POSTs to the `backups_nightly`
external-endpoint:

- any `kopia-backup-<svc>` left in `failed` state → `success=false&error=<svc>,` → **email + ntfy**;
- backups not running at all (msa2 down / reporter wedged → no push) → the endpoint's **26h
  heartbeat** trips (the dead-man's-switch).

Check it on `status.manamesh.org` (group **backups**), or hand-run it and watch the push:

```sh
# on msa2:
systemctl start backup-reporter.service
journalctl -u backup-reporter.service -n 20 --no-pager
```

The finer "did each service actually *run* tonight?" check is deliberately deferred (simplicity)
— the heartbeat already covers a whole skipped night; add per-service timestamp checks to the
reporter only if a single timer is ever seen to silently miss.

## Gotchas

- **A client can't see another client's snapshots** (server-mode isolates per user) — this
  is by design; use the server for the full view.
- **kopia box is always-on for now.** The RTC-wake / idle-shutdown (ADR-0011 amendment) is
  **Phase 10, not yet built** — so backups land whenever they run; no wake coordination yet.
- **Re-pin on re-enroll:** the kopia mesh IP (`modules/kopia-client.nix`, and the copies in
  forgebee's and wallbee's repos), the nas, forgebee and wallbee mesh IPs + host keys
  (`hosts/msa2/backups.nix`) — same idiom as `nfs.nix` / deploy-pull host keys.
- **Deploy during the window:** timers have no `Persistent` and the window is short; a deploy
  that changes a pod mid-snapshot is rare but possible — for long/manual runs, pause
  deploy-pull (above).
- **Daily WAN blip vs the mesh-pinned repo (2026-06-25).** The home internet drops for ~1–2 min
  at fixed times (observed ~03:30 and a reliable **~04:00 UTC** — the line/ISP, *not* the estate:
  the idle kopia box sees the same NetBird Signal/Management/Relay storm; it is **not** the
  router's 4:30-Berlin reboot = 02:30 UTC, which shows zero disruption). Because the repo is
  mesh-IP-pinned, a `kopia-mesh` connect landing in the blip gets `no route to host` and the unit
  fails — which lit BOTH `backups_nightly` (the reporter) and `hosts_msa2` (the failed-unit count)
  with no actual service downtime. Mitigations: slots avoid ~04:00 UTC (vaultwarden moved
  04:00→03:42) and a **pre-flight reachability wait** rides out a transient blip; a real (>~4 min)
  outage still fails the unit. Clear a stuck failure by hand once the line is back:
  `systemctl start kopia-backup-<svc>` then `systemctl start health-publisher backup-reporter`.
  *(2026-11-21: kopia's NetBird log shows no such drop near 04:00 UTC from 2026-11-15 to 11-21.
  And the controller seems to keep UTC+1 all year, so its 04:30 restart of the router and the
  switch ran at 03:30 UTC in summer as in winter — inside the slots, and a likely source of the
  ~03:30 drop. It runs at 07:15 since that day: `control/lan/README.md`, «Changing it».)*

## Coverage audit (verified 2026-06-14 — `docker inspect` + snapshot-content listing)

Confirmed the state is at the snapshotted **bind-mount** paths, not in an un-snapshotted
named volume (the failure mode of "snapshot ran, but it was an empty dir"):

- **Databases are all bind-mounts under the snapshotted paths** → really in the snapshots:
  nextcloud `db/` postgres 383M · gitlab bundled postgres `data/postgresql/data/` 505M
  (holds **both** `gitlabhq_production` **and** the `registry` metadata DB) · matrix `db/` 79M ·
  n8n `db/` 72M · craig `db/` (v3's, from empty). All snapshotted pod-stopped = clean.
- **Must-keeps present:** gitlab `config/gitlab-secrets.json` (decrypts the DB + registry),
  nextcloud `html/config/config.php` (instanceid).
- **Container registry = two parts on two sources, one window** (GitLab 19 metadata DB is
  on): blobs `/tank/gitlab/registry` (15.85 G, NAS) + the `registry` DB in the bundled
  postgres (msa2). Captured together → restore the same night's gitlab pair = registry intact.
- **NAS bulk has real content:** `/tank/nextcloud` 732 G (per-user dirs), `/tank/gitlab` 17 G
  (registry/lfs/artifacts/packages/uploads), `/tank/matrix` media.

### NOT backed up — verified reconstructible (deliberate, not silent loss)
`nb-state` (every sidecar = mesh identity → re-enroll from the sops setup key — but the forge's,
which nas, kopia and nixci pin by address, is in the forge's job, and the watch-tower's, which every
box pushes to, is the `gatus` job: either re-enrolled would move) · `claude-state`,
matrix `rendered`, livekit `lk-config` (Claude runtime / config-render, derived from sops+git) ·
craig-redis + gitlab-runner cache (ephemeral) · `/var/lib/craig-rec` (Craig's raw recordings and cooks, expired by the app itself) · `/var/lib/obsidianai` (vault working copies —
the real state is the git repos, which ARE backed up) · whisper model-cache (re-pullable).

### Out-of-scope DR deps (NOT data, but needed for a bare-metal rebuild)
Each host's `ssh_host_ed25519_key` = its sops age identity (a from-scratch host gets a new key
→ re-key secrets with the YubiKeys/admin set + re-enroll). Not in the Kopia repo by design; the
path to true 3-2-1 later. The mesh's Terraform states are in it, with the forge's job (above).
