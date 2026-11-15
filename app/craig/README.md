# app/craig — Craig, the Discord voice recorder (+ universal exporter)

How the image is built and updated lives in [`update-mechanism.md`](update-mechanism.md).

Self-hosted [CraigChat/craig](https://github.com/CraigChat/craig) (pinned
`b03e1f51`, see `image.nix`) serving any Discord guild the bot is invited to,
plus the estate's **universal recording archiver**. H2S class: the pod's nginx
terminates the wildcard on **`craig.manamesh.org`** (`acc_craig →
scar_craig:443`) — dashboard login, the bot's DM download links and manual
downloads all work for mesh members (mesh-only by design; non-mesh guild
members get recordings via whatever a mesh member exports/shares).

**Craig is Craig** (Daniel, 2026-06-11): the craig image is bog-standard
upstream + two substrate patches (NFS flock fds, see `image.nix`) — no campaign
logic, no pipeline knowledge. The one estate-specific departure lives in a
separate pod container, the exporter. Both images are **store-built** since
2026-09-01 (ADR-0075, `image.nix` + `exporter/image.nix` — no registry, no CI
build lane; [[service-shape-migrate-craig]]).

## The exporter (the Craig → pipelines seam)

`exporter/export-recordings.sh` polls Craig's Postgres for ended recordings
(2-min settle; every unexpired one, oldest first — the sweep took the 25 oldest
ended recordings of all time until 2026-09-06, when a burst of recordings filled
that window with exported ones and seven newer recordings sat invisible for twenty
minutes, no log line, nothing on the wall: [[craig-exporter-sweep-window]]), cooks
each via the pod-local download API (per-track FLAC, zip, dynaudnorm — the bee1
contract) and unpacks it atomically onto the recordings share:

    /tank/recordings/craig/<guild>/<channel>/<YYYY-MM-DD>_<id>/
        1-<speaker>.flac ...    one track per speaker
        info.txt                guild/channel/requester/start time
        raw.dat                 the raw multiplexed ogg

The exporter's history is the host journal — `journalctl CONTAINER_NAME=craig-exporter`
holds every `[<id>] archived -> …` line with its time. `docker logs craig-exporter`
starts at the container's last recreate, and a bare `journalctl -g <id>` drowns in
Craig's own per-packet debug lines for that recording.

**Every** recording, no selection — consumers select: Nextcloud mounts the
share's `craig/` subdir as external storage at **`/recordings/craig-recordings`**
(nested mount point; scoped to named users — the human view: browse, manage,
share — zero credentials, the mount is occ-declared config). Every
`recording-ingest` run rings Nextcloud when it finishes, so a lingering folder
and a removed one reach a syncing client by themselves (ADR-0094;
`app/nextcloud/README.md`, *Files written behind Nextcloud's back*). Future sources
(meeting recordings, …) get sibling mounts under `/recordings/` with their own
user scoping; the `.tmp` staging dir at the share root sits OUTSIDE every
mount. The Phase-8 dnd pipeline will watch its campaign channels' subtrees on
the share directly. The visible checkpoint between "Craig recorded it" and "a
pipeline consumed it" is *the folder is on Nextcloud* — and since Phase 8
item 2 the pipeline DOES consume it: `recording-ingest` (hosts/msa2/) routes
each session folder by channel-name substring (avernus → descent-into-avernus,
pirate → pirate-campaign, else → meeting-minutes), pushes it as a `session/*`
branch, and removes it from the share once the push is verified. Since
2026-08-27 the exporter also drops a `.complete` marker inside the folder (it
arrives with the atomic rename) and writes the share-root flag `craig/.poke`,
which msa2's `recording-ingest.path` watches — a cook is ingested within seconds
instead of waiting out the settle gate plus a timer tick (15 min since the relax)
([[recording-pipeline-pokes]], ADR-0027 amendment). The flag's content is never
read; the timer stays as the fallback.

**Manual ingest door:** drop a session folder onto the Nextcloud mount as
`craig-recordings/manual/<channel-hint>/<YYYY-MM-DD>_<some-id>/` (the
channel-hint segment drives the routing; the folder name must keep the
date_id shape). The ingest waits until the newest file is >10 min old, so a
trickling WebDAV upload can't be half-consumed (a hand-dropped folder carries no
`.complete` marker, so it always settles).

State: `exported.txt` (one id/line; `# reason` marks permanent skips —
expired rec files, rejected keys) plus target-folder existence. Transient
failures retry every sweep forever; a recording that vanishes from the share
while its rec files still exist (≤7d retention) gets re-exported unless its
id stays in the state file.

## Storage & backup (ADR-0011/0014, onboarding §10) — backup LIVE 2026-06-14 (#185, `docs/runbook-backups.md`)

| Path | What | Class |
|---|---|---|
| `/var/lib/craig/postgres` (msa2 NVMe) | accounts, recording metadata/keys | **declared Kopia source** — coordinated stop→snapshot→start (tiny; losing it kills download keys, not archives) |
| `/var/lib/craig/exporter` (msa2 NVMe) | exporter state file | rides with the postgres source |
| `/tank/craig` (NAS) | raw rec dir (`<id>.ogg.*`) | **exempt** — transient cache, Craig's cleanup task expires it (tier-0 default 168 h) |
| `/tank/recordings` (NAS) | the cooked **staging window** | **exempt** (reclassified Phase 8 item 2 / P2.4) — `recording-ingest` on msa2 pushes every completed session into its campaign repo (`session/<date>_<id>`, audio in LFS on /tank/gitlab = existing Kopia coverage) and then DELETES the folder. A folder that lingers on the Nextcloud share is the stuck-state alarm, not an archive. |

## Secrets (`secrets.yaml`, sops)

`discord_bot_token` (the only Discord credential — identity persists on the
guild; portal *Reset Token* if ever lost), `discord_app_id` + `client_id`
(public ids, kept together for one render), `client_secret`, `postgres_password`,
`jwt_secret` (stable → dashboard sessions survive restarts),
`craig_nb_setup_key`.

## App-side (not infra) config to re-apply on a from-scratch rebuild

- Discord portal: OAuth2 redirect URI `https://craig.manamesh.org/api/login`
  (the dashboard's only login path; APP_URI is set by the entrypoint).
- Nextcloud (DB-side, gate-applied 2026-06-11): `occ app:enable files_external`,
  then `occ files_external:create "/recordings/craig-recordings" local
  null::null -c datadir=/mnt/recordings/craig` +
  `occ files_external:option <id> filesystem_check_changes 1` +
  `occ files_external:applicable <id> --add-user admin --add-user daniel`
  (the bind of /tank/recordings into the nextcloud pod is declarative,
  app/nextcloud/compose.yaml). Per-mount sharing stays off until needed
  (`enable_sharing` option).
- Bot invite to a new guild: standard OAuth2 bot-invite URL with `client_id`
  — slash commands are registered globally by the entrypoint on every boot.

## Ops notes

- **After every deploy that touches this pod: verify the bot is online in
  Discord** — the deploy loop and even the container healthcheck (download
  app `/health`) cannot see Discord-side health (the bot has no HTTP).
  `docker exec craig pm2 status` / `pm2 logs bot` for a quick look.
- Boot is seconds (build is baked at image build — config render + prisma
  migrate + pm2; the bee1/talos shape re-ran the whole yarn build each start).
- A pod stop mid-recording: pm2 forwards SIGTERM, the bot finalizes the
  recording within the estate's stop leash (60 s — `modules/service-pod.nix`;
  the bot has measured 1.9 s on every stop pass in the journal). Cooks abort
  and the exporter re-cooks on its next sweep.
- The **exporter traps SIGTERM** (2026-09-05): as the container's PID 1 it used
  to be SIGKILLed at every stop, because a PID 1 receives only signals it has
  installed a handler for and bash installs none for SIGTERM. Nothing was lost
  then and nothing is now — `export_one` unpacks into `/recordings/.tmp/<id>`
  and lands it with an atomic `mv`, so a stop mid-cook costs that download and
  never a half-written folder in the archive — but it now leaves in ~0.1 s
  instead of burning the whole leash.
- nas-down classes apply (`/tank` bind-mounts): msa2 booting while nas is
  down leaves this pod failed until `ls /tank` + pod restart; a nas outage
  mid-recording loses that recording's tail — accepted, as on every prior
  deployment.
- Retention knob (if 7 days ever feels short): `rewardTiers[0]
  .downloadExpiryHours` via an entrypoint-rendered override in
  `apps/bot/config/local.js` — but the archive makes long rec retention
  mostly pointless.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (files)
<!-- graph:end -->
