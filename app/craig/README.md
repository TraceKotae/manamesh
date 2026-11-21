# app/craig — Craig, the Discord voice recorder (+ universal exporter)

Craig is the bot that records voice channels on Discord — the D&D sessions among them — as one
audio track per speaker. The estate runs Craig v3 exactly as its makers publish it, as a
ready-made image, and adds one thing of its own beside it: the exporter, which carries every
finished recording to the recordings share, where Nextcloud shows it and the pipeline picks it
up.

**Craig is Craig** (Daniel, 2026-06-11): upstream's image, unpatched — no campaign logic, no
pipeline knowledge. The one estate-specific departure lives in a separate container, the
exporter. Craig records for any Discord guild the bot is invited to; its download pages, on
**`craig.manamesh.org`**, are mesh-only by design (H2S class: the pod's nginx terminates the
wildcard, `acc_craig → scar_craig:443`), so a guild member off the mesh gets a recording from
whatever a mesh member exports or shares.

## What runs

One image, upstream's [`ghcr.io/craigchat/craig`](image.nix), runs as six containers
([`compose.yaml`](compose.yaml); upstream's `docker-compose.yml` is the model):

| container | what it does |
|---|---|
| `craig-migrate` | applies the database migrations at every start, then exits; every other app waits for it |
| `craig-bot` | the Discord bot: joins a voice channel and writes the raw recording; its control API (`127.0.0.1:9300`) answers the estate's health check |
| `craig-kitchen` | the cook: turns a raw recording into downloads (`:9000`, pod-internal); the exporter asks it directly |
| `craig-ferret` | the download page and its API (`:9100`), behind nginx |
| `craig-ennuizel` | feeds the in-browser editor the download page offers (`:9001`, `/api/ennuizel`) |
| `craig-tasks` | expiry: deletes raw recordings past their time |

Beside them: the NetBird sidecar, nginx ([`config/nginx.conf`](config/nginx.conf)), Postgres and
Redis (the estate's alpine recipes) and the exporter. **Not run:** upstream's dashboard and
webapp server (Daniel, 2026-11-21: *"D1 a) we drop it."*). The dashboard offers cloud-drive
uploads — third parties reading recordings, which the estate's posture rules out — Patreon and
the webapp switch; it alone needs `TOKEN_ENCRYPTION_KEYS`, and it could not share
`craig.manamesh.org` with ferret, since both claim `/`, `/api/health` and `/_app/`.

What a visitor sees: a recording's page is `https://craig.manamesh.org/rec/<id>?key=…`, the link
the bot sends by DM. `/` itself redirects to `https://craig.chat` (upstream's, hardcoded), which
is why the Gatus row asks `/api/health`. The bot's links to "the dashboard" go to upstream's
public one, `my.craig.chat`, as they did in v2.

## Settings

All in [`compose.yaml`](compose.yaml), `x-craig-env`: v2's value wherever v2 had one, and every
default that calls out off.

- **Limits are v2's**: `REWARD_TIERS_JSON` stays unset, because v3's built-in tiers are v2's —
  recordings stop after 6 h and expire after 168 h. Upstream's example value would give everyone
  720 h and every feature; the knob, if 7 days ever feels short, is that variable.
- **Nothing calls out**: `DISABLE_STATUS_CHECK=true` (craig.chat's maintenance notices, fetched
  unless set); Sentry, Plausible, RunPod transcription, the cloud drives, the system webhook and
  the maintainer's voice observatory (`VOICE_OBSERVATORY_TOKEN`) stay unset, which is off — the
  pinned build reads each only when set. The download page's Ennuizel option opens upstream's hosted editor,
  `ez.craig.horse`, in the visitor's browser, as v2's did; it streams the recording from this pod.
- **Behind one proxy**: ferret and the streamer take a visitor's address from nginx's
  `X-Forwarded-For` (`ADDRESS_HEADER`, `XFF_DEPTH=1`), so the recording API's rate limits are per
  mesh peer. A request straight to `127.0.0.1:9100` without that header fails on a rate-limited
  path — send one.
- `TASKS_TIMEZONE=UTC`, as v2's tasks ran; the bot syncs its slash commands at every start
  (upstream's launcher sets `BOT_SYNC_COMMANDS`).
- **The bot's control API is on, on loopback**: `BOT_CONTROL_HOST=127.0.0.1`,
  `BOT_CONTROL_PORT=9300`, `BOT_CONTROL_ALLOW_EVAL=false` — for the health check (below, *Ops
  notes*). On loopback it asks no token, and upstream refuses a host off loopback without one;
  any container in the pod can reach it, and its writes (restart a shard, a maintenance notice)
  are little beside the database password every app in the pod already holds.

The apps bind every interface whatever the container says (upstream's launcher pins `HOST`), so
in the pod's one netns kitchen, ferret and the streamer listen on the mesh interface too —
reachable only where a policy allows, and none does. Postgres, Redis and the bot's control API
bind loopback. Probed on 2026-11-21 from NixMain, which reaches craig's :443, and from nas: nothing
but :443 answers on craig's mesh address.

## How the image moves

`image.nix` pins upstream's image by digest and declares no tracked tag: upstream tags images by
branch name only (`master`, and one tag per feature branch), pushes no `:latest`, and names no
version anywhere — the build carries no labels, and the source commit appears only in its build
attestation. So it is **moved by hand**, by decision (Daniel, 2026-11-21: *"D5 a)"*; ADR-0075's
amendment of that day; [[craig-image-updates]]), and `update-guide.md`'s list of what is moved by
hand names it; nothing watches upstream for it yet ([[press-hand-moved-upstream]]).
A move is the recipe's TO BUMP BY HAND block, read against what upstream changed between the
two builds — `master` changed its own settings twice in November 2026, and an image that pulls
fine can carry such a change into a pod that does not start. A moved pin is also a new image to
load at the next start, inside the pod unit's 300 s: the first start on v3 (2026-11-21) took 24 s,
16 of them loading the image. Three of upstream's internals are
leaned on here, and the block names their files: kitchen's job API (the exporter), the bot's
control API (its health check) and how kitchen names a track (the D&D worker). Upstream
documents none of them and promises nothing; each has kept its shape since at least April 2025
(read 2026-11-21), and each is held to the pinned build by a stand-in in a check.

## The exporter (the Craig → pipelines seam)

`exporter/export-recordings.sh` reads every row of Craig's `Recording` table each sweep
and cooks the ones that have ended (2-min settle) and that Craig still holds (unexpired),
oldest first — never a window of them: the sweep took the 25 oldest ended recordings of all
time until 2026-09-06, when a burst of recordings filled that window with exported ones and
seven newer recordings sat invisible for twenty minutes, no log line, nothing on the wall
([[craig-exporter-sweep-window]]). Each is cooked in the pod (per-track FLAC, zip,
dynaudnorm — the bee1 contract) and unpacked atomically onto the recordings share:

    /tank/recordings/craig/<guild>/<channel>/<YYYY-MM-DD>_<id>/
        1-<speaker>.flac ...    one track per speaker
        info.txt                guild/channel/requester/start time
        raw.dat                 the raw multiplexed ogg

**The cook is kitchen's, asked directly** (Daniel, 2026-11-21: *"kitchen directly it is."*):
kitchen's own job API on `127.0.0.1:9000`, the one the download page and the bot use — `GET
/recordings/<id>` for a job of the exporter's kitchen still holds (a cook interrupted by an
exporter restart is gone on with, never started twice), else `POST /jobs` with `from:
"exporter"`; then `GET /jobs/<job>` every 5 s, for up to an hour per sweep; then the zip, read
from kitchen's `output/` (bound read-only at `/cooked`), tested, unpacked; then `DELETE
/jobs/<job>`, which removes the zip. No access key and no rate limit, and no clash with the
download page: the page only looks at jobs whose `from` is `download-page`, so a person cooking
there and the exporter never cancel each other. Kitchen forgets its jobs when it restarts and
expires them after a day; either way the next sweep simply cooks again. Upstream documents
this API no more than the page's — *How the image moves* says what holds it.

A track is named `<n>-<username>.flac`, the username with everything outside `[A-Za-z0-9]` made
`_`. v2 wrote `1-player1_0.flac` — its cook appended Discord's discriminator to every name, and
compared it with the number 0 where Discord sends the string "0" — and v3 writes
`1-player1.flac`. The D&D worker reads both the same (`app/dnd-worker`,
`parse_speaker_from_filename`; its tests read every name on the player roster in both shapes).

The exporter's history is the host journal — `journalctl CONTAINER_NAME=craig-exporter`
holds every `[<id>] archived -> …` line with its time. `docker logs craig-exporter`
starts at the container's last recreate.

**Every** recording, no selection — consumers select: Nextcloud mounts the
share's `craig/` subdir as external storage at **`/recordings/craig-recordings`**
(nested mount point; scoped to named users — the human view: browse, manage,
share — zero credentials, the mount is occ-declared config). Every
`recording-ingest` run rings Nextcloud when it finishes, so a lingering folder
and a removed one reach a syncing client by themselves (ADR-0094;
`app/nextcloud/README.md`, *Files written behind Nextcloud's back*). Future sources
(meeting recordings, …) get sibling mounts under `/recordings/` with their own
user scoping; the `.tmp` staging dir at the share root sits OUTSIDE every
mount. The visible checkpoint between "Craig recorded it" and "a pipeline consumed
it" is *the folder is on Nextcloud*: `recording-ingest` (hosts/msa2/) routes
each session folder by channel-name substring (avernus → descent-into-avernus,
pirate → pirate-campaign, else → meeting-minutes), pushes it as a `session/*`
branch, and removes it from the share once the push is verified. The exporter
also drops a `.complete` marker inside the folder (it arrives with the atomic
rename) and writes the share-root flag `craig/.poke`, which msa2's
`recording-ingest.path` watches — a cook is ingested within seconds instead of
waiting out the settle gate plus a timer tick ([[recording-pipeline-pokes]],
ADR-0027 amendment). The flag's content is never read; the timer stays as the
fallback.

**Manual ingest door:** drop a session folder onto the Nextcloud mount as
`craig-recordings/manual/<channel-hint>/<YYYY-MM-DD>_<some-id>/` (the
channel-hint segment drives the routing; the folder name must keep the
date_id shape). The ingest waits until the newest file is >10 min old, so a
trickling WebDAV upload can't be half-consumed (a hand-dropped folder carries no
`.complete` marker, so it always settles).

**A recording Craig cut short is cooked like any other** (Daniel, 2026-11-21: *"Cook it like
any other"*). When the bot starts, it deletes the database row of every recording that never
ended — the bot was killed or crashed under it — and DMs its owner that it "abruptly ended";
the raw files stay until their expiry (`checkForErroredRecordings` in the pinned build's
recorder). Kitchen needs only the files, so each sweep also takes every recording in `rec/`
that has audio, no row and no write for two minutes, dates it by its last write and cooks it.
It reaches the pipeline as its own session: an evening restarted after a crash gives two sets
of notes, one per part.

State, in `/var/lib/craig/exporter`: `exported.txt` (one id/line; `# reason`
marks permanent skips — expired rec files, a cook kitchen refuses, a cook given
up, a recording given up by hand) plus target-folder existence, `cook-failures.txt`
(`<id> <reason>`, one line per failed cook; an archived recording's lines go) and
`cut-short.txt` (`<id> <day> <epoch found>`, each recording Craig cut short, kept after
its files expire). Transient failures — kitchen away or restarting, a cook still
running, the share refusing — retry every sweep. A cook that **fails** (kitchen says
`error`, or its zip does not read back) is asked again until it has failed three
times, then the recording is given up with the last reason, so a cook that fails the
same way every time does not burn a CPU every two minutes. A recording that vanishes
from the share while its rec files still exist (≤7d retention) gets re-exported unless
its id stays in the state file.

**What the exporter has not delivered turns the recording lane red**
([[craig-exporter-give-up-red]]; Daniel, 2026-11-21: *"D1 a)"*, *"D2 a)"*, *"D3 a)"*). A
recording is owed when it is not archived two hours after it ended — two hours after it was
found, for one Craig cut short — whether it was given up, is still retried, or ran out of
Craig's seven days with no mark at all. The exporter writes `owed.txt` at the start and the
end of every sweep that could read the database and `rec/` — a sweep that could not writes
nothing, so the list ages — and msa2's recording-lane check turns `services_recording-lane`
red from it: `craig:<session>:<why>`, or `craig:exporter-stalled` once the list is two hours
old. The words, and the two acts that clear one, are the runbook's
([`docs/dnd-pipeline/README.md`](../../docs/dnd-pipeline/README.md), "When the recording lane
is red"): the script's own subcommands, run in the container so the state stays uid 33's —
`docker exec craig-exporter /export-recordings.sh retry <id>` (cooked again at the next
sweep) or `… give-up <id>` (owed no more; its raw files stay until Craig's expiry).

`checks.craig-exporter` fires every one of these ways in the build, on the image's
own tools, against a stand-in kitchen (`exporter/check.nix`, `tools/exporter_test.py`).

## Storage & backup (ADR-0011/0014, `docs/runbook-backups.md`)

| Path | What | Class |
|---|---|---|
| `/var/lib/craig/db` (msa2 NVMe) | v3's database: accounts, recording metadata and keys — begun empty with v3 (Daniel: *"if simply starting anew is easier we can do it"*) | **declared Kopia source** `/var/lib/craig` — coordinated stop→snapshot→start (tiny; losing it kills download keys, not archives) |
| `/var/lib/craig/exporter` (msa2 NVMe) | exporter state files (`exported.txt`, `cook-failures.txt`, `cut-short.txt`) and `owed.txt`, which the recording lane reads | rides the same source |
| `/var/lib/craig/postgres` (msa2 NVMe) | v2's database, read by nothing since v3 | rides the source until [[craig-rec-dataset-retire]] removes it |
| `/var/lib/craig-rec` (msa2 NVMe) | upstream's `/data`: `rec/` (raw `<id>.ogg.*`), `downloads/` and `output/` (cooks) | **exempt** — outside the source on purpose; tasks expire `rec/` after the tier's 168 h, kitchen its jobs after a day |
| `/tank/recordings` (NAS) | the cooked **staging window** | **exempt** — `recording-ingest` on msa2 pushes every completed session into its campaign repo (`session/<date>_<id>`, audio in LFS on /tank/gitlab = existing Kopia coverage) and then DELETES the folder. A folder that lingers on the Nextcloud share is the stuck-state alarm, not an archive. |
| `/tank/craig` (NAS) | v2's raw rec dir, empty and read by nothing since v3 | leaves nas with [[craig-rec-dataset-retire]] |

## Secrets (`secrets.yaml`, sops)

Rendered into `craig-pod.env` (`hosts/msa2/services.nix`), each handed only to the containers
that read it: `discord_bot_token` → `BOT_TOKEN`, the bot alone (the only Discord credential —
identity persists on the guild; portal *Reset Token* if ever lost); `discord_app_id` →
`BOT_APPLICATION_ID`; `postgres_password`, every app (upstream's entrypoint refuses to start one
without it); `craig_nb_setup_key`, the sidecar. The dropped dashboard's three keys —
`client_id`, `client_secret` and `jwt_secret` — left the file with the switchover to v3; a
revert of that landing brings them back with v2.

## App-side (not infra) config to re-apply on a from-scratch rebuild

- Discord portal: the bot and its token. The OAuth2 redirect URI
  `https://craig.manamesh.org/api/login` and the client secret were the dashboard's, unused
  since v3.
- Nextcloud (DB-side, gate-applied 2026-06-11): `occ app:enable files_external`,
  then `occ files_external:create "/recordings/craig-recordings" local
  null::null -c datadir=/mnt/recordings/craig` +
  `occ files_external:option <id> filesystem_check_changes 1` +
  `occ files_external:applicable <id> --add-user admin --add-user daniel`
  (the bind of /tank/recordings into the nextcloud pod is declarative,
  app/nextcloud/compose.yaml). Per-mount sharing stays off until needed
  (`enable_sharing` option).
- Bot invite to a new guild: the standard OAuth2 bot-invite URL with the application id;
  slash commands register globally at every bot start.

## Ops notes

- **The bot is watched by its own health check** (Daniel, 2026-11-21: *"keep it in docker,
  so b)"* — [[craig-bot-row]]). `config/bot-health.cjs`, run by the image's node every 30 s,
  asks the bot's control API for `/shards`: healthy when every shard Discord asked for is
  spawned, ready and connected. Three failures in a row (90 s, after a 120 s start) mark
  `craig-bot` unhealthy, and `hosts_msa2` turns red naming `craig-bot-unhealthy`, as it does for
  kitchen, ferret and the streamer, which carry upstream's checks
  (`hosts/msa2/container-health-check.nix`). Which shard and why: `docker inspect --format
  '{{json .State.Health}}' craig-bot`, one line per check. What it cannot see: a bot container
  that is **stopped** (docker runs no check then; a crash loop reads `restarting` and reds), a
  red while `hosts_msa2` is already red for something else (no new page), and a shard that says
  ready while Discord sends it nothing. `checks.craig-bot-health` fires every verdict in the
  build (`bot-health-check.nix`, `tools/bot_health_test.py`), and it was fired once on the live
  bot (2026-11-21): the shard's process frozen with `kill -STOP` read unhealthy 94 s later as
  `control API unread: TimeoutError` — upstream's ask of a shard waits 5 s, the check's own limit,
  so a frozen shard reads as an API that does not answer — and `hosts_msa2` named it; thawed, the
  shard resumed its Discord session within a second and read healthy 32 s later. Logs: `journalctl
  CONTAINER_NAME=craig-bot` (and `craig-kitchen`, `craig-ferret`, …).
- A burst of `Packet was dropped due to it being an empty packet` at debug in the bot's log, when a
  speaker starts talking, is no fault: the first v3 recording had 53 in its first second of speech,
  none after, and its track came out whole.
- A pod stop mid-recording: tini hands the bot the SIGTERM (`init: true`); upstream gives the
  bot 90 s to close a recording, and the estate's stop leash is 120 s (`modules/service-pod.nix`).
  Cooks abort and the exporter asks again on its next sweep.
- The **exporter traps SIGTERM**: as the container's PID 1 it would otherwise be SIGKILLed at
  every stop. Nothing is lost either way — `export_one` unpacks into `/recordings/.tmp/<id>` and
  lands it with an atomic `mv` — but it leaves within a second, even mid-wait on a cook
  (kitchen keeps cooking, and the next start goes on with the job), instead of burning the leash.
- nas-down: a recording no longer depends on nas — the raw files are on msa2's own disk. The
  exporter's `/tank/recordings` bind still does: msa2 booting while nas is down leaves this pod
  failed until `ls /tank` + pod restart, and the exporter catches up from there.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (files)
<!-- graph:end -->
