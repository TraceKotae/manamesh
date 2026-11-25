---
consumes: [kestra]
---

# app/nextcloud — Nextcloud (Phase 6)

The **first service deployed entirely through the GitOps loop** (merge → `flake-check` → FF
`deploy` → msa2 pulls; no hand-deploy) and the first true **multi-container shared-netns pod**. The
stack is in `compose.yaml`; the host wiring is in `hosts/msa2/services.nix`.

- Reachable mesh-only: `https://nextcloud.manamesh.org`, browser-trusted via the in-house LE
  `*.manamesh.org` wildcard (ADR-0006/0012 — a dedicated nginx terminates TLS and fastcgi-proxies
  php-fpm on loopback; the standard H2S shape, unlike GitLab's bundled-nginx monolith).
- **Pod shape (ADR-0003):** `sidecar + db (postgres) + redis + app (nextcloud-fpm) + nginx + cron`.
  All non-sidecar containers join the sidecar's **single** netns (`network_mode: service:sidecar`)
  and talk over `127.0.0.1` — postgres `:5432`, redis `:6379`, php-fpm `:9000`, nginx `:443`.
- **Storage (ADR-0014):** DB + Nextcloud code/`config`/apps on **msa2 NVMe** (`/var/lib/nextcloud`);
  bulk user data on the **NAS** over NFS (`/tank/nextcloud`), relocated out of the web tree via
  `NEXTCLOUD_DATA_DIR=/data`. DB never on NFS.

## Access (ADR-0013) — two disjoint paths

- **General / web** → `acc_nextcloud → :443`: the web UI, sync clients, WebDAV/CalDAV/CardDAV. The
  Nextcloud **application-admin user** (`admin`) logs in here too — that is an *app* role.
- **Box / infra admin** → the existing `admin → hosts:22`: SSH to msa2 for `occ`, pod lifecycle,
  `docker exec`. Being in `acc_nextcloud` grants **no** box access, and `admin` grants **no**
  Nextcloud web role (nixmain happens to hold both).

## A device's login, made by the admin

A person's device normally gets its login from the person: the desktop app's browser sign-in, or
an app password they make under their own login (the Yoga's is bound to the e-mail she signed in
with). When that cannot wait, the box admin makes one for the device on msa2, without the person's
password and without a reset:
`docker exec -u 33 nextcloud-app php occ user:auth-tokens:add -n --name <device> <uid>`. It prints
the password once, on its last line — pipe it to the device, never to a screen. Made without the
login password, it fails at whatever needs that password; nothing here does (encryption is off). It
also leaves the person a notification, *App-Passwort erstellt*, which their desktop app shows again
at every start until it is dismissed in the app's activity screen or under the web's bell — closing
the desktop's own pop-up does not dismiss it (`occ notification:delete` reaches only notifications
it generated itself). The
person sees it in their security settings under its name and can revoke it there — with
*Widerrufen*. The same menu's *Gerät löschen* is Nextcloud's remote wipe: it marks the token for the
device to delete its data the next time it connects (`type` 2 in the list), and
`occ user:auth-tokens:delete` then refuses it without `--cancel-wipe`, which deletes it and cancels
the wipe — four of margaret's went that way at megbook's handover ([[meglaptop-decommission]]). The
admin uses `occ user:auth-tokens:list <uid>` and `occ user:auth-tokens:delete <uid> <id>`. First
used for megbook until its handover (megbook ADR-0004).

## First boot

On the first `up`, the app entrypoint rsyncs the code into the empty `/var/www/html` and runs
`occ maintenance:install` against the DB (minutes). `docker compose up -d` does **not** block on
this, so the systemd switch stays fast; nginx may return 5xx for ~1–3 min on the **first deploy
only** (self-heals once php-fpm serves). Later boots find `version.php` and skip straight to serving.
Watch with `docker logs -f nextcloud-app`.

## Image pinning (ADR-0010) — STORE-BUILT since 2026-09-01 (ADR-0075)

`app`/`cron` run a store-built image: the vendor `nextcloud:<major>-fpm` base (the recipe's
`trackedTag`) at a pinned digest plus a nix customisation layer adding **ffmpeg** (video previews —
ADR-0036) and the ADR-0064 hook. The recipe is **`app/nextcloud/image.nix`** — the estate's first
vendor-base + nix-layer body — loaded by the pod unit and interpolated into compose as
`${NEXTCLOUD_IMAGE}`. The Dockerfile, its CI build lane and the pod's registry credentials
(`DOCKER_CONFIG`) are gone with it ([[service-shape-migrate-nextcloud]]).
Consequences for upgrades:

- **The Nextcloud VERSION lives in the recipe's base digest** (tracked tag `<major>-fpm`; the recipe
  header carries the exact prefetch command). Majors walk one at a time — **the lowest major first**
  (the entrypoint hard-refuses a >1-major jump on a data-ful upgrade, e.g. 33 → 34 → 35). *(A fresh
  install with no data can target any major directly — the step rule is only for data-preserving
  upgrades.)* **The press moves it, within the major and across it** ([[press-recipe-versions]]
  part 2 and [[nextcloud-major-picker]], both 2026-09-03): every press re-resolves `<major>-fpm`
  (the version from the image's `NEXTCLOUD_VERSION`), and the recipe's `majors = "hop"` rider takes
  `<major+1>-fpm` the press it exists — one hop per press by construction (N+2 is never asked
  about), the `trackedTag` line moved with the three pin lines, the receipt naming
  `major hop 34 → 35`. Two holds by name: the base's non-Env config drifting from what `image.nix`
  restates (a major often changes it — restate by hand, the next press hops) and an unreadable
  successor probe. A hand MR is gated by `ci/nextcloud-upgrade-ticket.sh` (no skip, no downgrade,
  trackedTag major = pin major; the seeded matrix proves its teeth every run). **The rollback net is
  the kopia PAIR** the press's ladder takes before the reboot (§Backup below), never a hand-parked
  dump: restore the same night's snapshots of both sources and re-pin the previous recipe. The
  press's Gatus drain is bounded at 30 min; the first real hop, 34 → 35 on 2026-09-23, upgraded
  in 20 s (maintenance on → off in Nextcloud's own log, ~25 s from the entrypoint's `Upgrading`
  line), and a move inside 35 took 8 s ([[nextcloud-first-major-hop]]).
- **`app` and `cron` share one variable by construction** — the old keep-both-digests-in-lockstep
  rule (a skew re-triggers the upgrade path) is structural now; there is no second line to forget.
- ffmpeg is the ONLY package addition (nixpkgs **`ffmpeg-headless`**, which moves with every press) —
  deliberately **no** ghostscript (no PDF previews) and **no** libreoffice (no office previews).
  Preview *config* (providers incl. video, on-demand) lives in `hosts/msa2/nextcloud-previews.nix`.
  See ADR-0036.
- The image also ships **one entrypoint hook** (`hooks/before-starting/`, an input of `image.nix`;
  the store file mode carries the exec bit, so `run_path` can never silently skip it) — see below.

## The webhook mesh-delivery hook (ADR-0064)

`hooks/before-starting/10-webhook-local-address.sh` patches one line into
`apps/webhook_listeners/lib/BackgroundJobs/WebhookCall.php`, adding the per-request
`'nextcloud' => ['allow_local_address' => true]` option to the delivery call.

**Why it must exist:** Nextcloud's HTTP client refuses "local" destinations, and
`OC\Net\IpAddressClassifier` counts `100.64.0.0/10` — the CGNAT block the whole NetBird mesh lives in
— as local. Unpatched, every delivery to `kestra.manamesh.org` dies *inside the client* with
`LocalServerException: … violates local access rules`, so the media-rescan doorbell never rings.
Measured on live NC 34.0.2.1 (2026-08-02), then re-measured patched: the POST reaches kestra-nginx
from the pod's mesh IP.

**Why not the global flag:** `allow_local_remote_servers` is the only *other* escape in
`OC\Security\RemoteHostValidator` — Nextcloud has **no** per-host outbound allowlist (unlike GitLab's
`outbound_local_requests_whitelist`, which ADR-0047 used for the same problem; confirmed against the
NC 34 admin manual and the shipped source). `trusted_domains` / `trusted_proxies` / `trusted_servers`
are all *inbound* controls and are irrelevant here. Flipping the global flag would open every local
address — the LAN, the omada gateway, every sibling pod — to every HTTP client in the instance,
including user-supplied URLs. One narrow grant beats one broad one.

**Why a runtime hook rather than a build-time `RUN sed`:** the tree that executes is the persistent
`/var/www/html` bind mount, not the image's `/usr/src/nextcloud`. The entrypoint rsyncs src → html on
install and on every version upgrade, which would silently revert a baked patch at the next major.
`before-starting` runs *after* that rsync on every container start, so the patch re-applies itself.

**Operational notes:**

- The `cron` container never runs the hook (its entrypoint is `/cron.sh`, no hook support) — and it
  is the container that actually delivers webhooks. It doesn't need to: both mount the same
  `/var/lib/nextcloud/html`, so patching from `app` patches the code `cron` runs.
- **Failure is NON-FATAL, and alarmed elsewhere.** If a future Nextcloud reshapes the call, the hook
  logs a `FAILED:` line and exits **0** — Nextcloud starts and serves. The alarm is Gatus
  `services_nextcloud-webhook-patch`, pushed by the `nextcloud-webhooks` reconciler, which quotes the
  hook's own message so the email names the anchor that moved. A patch that produces unparseable PHP
  is never installed — the work happens on a temp copy gated by `php -l`, then an atomic `mv`.
- **Why not fail the start** (it did until 2026-08-02): it buys nothing. `compose up -d` returns once
  containers are *started* and the app container is `restart: unless-stopped`, so a refusing hook just
  crash-loops; the deploy health check only asserts sshd + netbird + the tank mount, so nothing rolls
  back. And the entrypoint's upgrade path runs *before* `before-starting`, so on a major the DB is
  already migrated — re-pinning the old image would face a newer schema. Serve, and shout.
- **After an NC major upgrade, check for it:** `docker logs nextcloud-app | grep adr0064` should say
  `applied` or `already applied`. It is also the first thing to check if media rescans go quiet.
- **The patch fails Nextcloud's code integrity check, by design.** It changes a file of an app
  Nextcloud ships and signs, so the check lists `webhook_listeners` →
  `lib/BackgroundJobs/WebhookCall.php` as `INVALID_HASH`, and the admin overview says *"Some files
  have not passed the integrity check"*. Since 35.0.2 a daily job re-runs the check and emails the
  admins whenever its result changes (*"The code integrity check result has changed"*) — first on
  2026-10-18, and again at any later change, an upstream edit of that file included. For the first
  minutes after an upgrade the stored result reads clean: the upgrade's own check runs before this
  hook, and the daily job re-checks at the next cron pass. To confirm the patch is the only entry,
  read the stored result — `docker exec -u 33 nextcloud-app php occ config:app:get core
  oc.integritycheck.checker` (`occ integrity:check-*` re-runs the check and replaces it) — and
  diff the live file against the image's copy: `docker exec nextcloud-app diff
  /usr/src/nextcloud/apps/webhook_listeners/lib/BackgroundJobs/WebhookCall.php
  /var/www/html/apps/webhook_listeners/lib/BackgroundJobs/WebhookCall.php` must print the one
  inserted line and nothing else. Nothing on the estate reads the result yet
  ([[nextcloud-integrity-own-patch]]).
- **On a version move the reconcilers WAIT, and none of them can fail the switch** (2026-09-03,
  [[nextcloud-webhook-readiness-defer]], from the 2026-08-17 outage recorded in
  [[nextcloud-upgrade-rollback-door]]). `nextcloud-webhooks` re-runs whenever the pod's declared
  images change (`manamesh.pods.nextcloud.images` in `hosts/msa2/services.nix` — not a file path;
  the compose file stopped carrying the version on 2026-09-01), and all three reconcilers
  (`nextcloud-users`, `nextcloud-previews`, `nextcloud-webhooks`) run ONE shared readiness wait,
  `hosts/msa2/nextcloud-ready.nix`, which waits up to 600 s for
  `occ status` to report installed **and** out of maintenance **and** no DB upgrade pending —
  `installed` alone is true DURING `occ upgrade`, which is how the old check failed the unit
  mid-upgrade, failed the switch, and had deploy-pull roll back onto already-migrated data —
  **and** its `version` to equal the image's own `/usr/src/nextcloud/version.php`: while the
  image copies a new version in, it keeps the old `version.php` until last and turns maintenance
  on only afterwards, so for those seconds the other three fields describe the OLD install
  (2026-09-23, 34 → 35: two reconcilers started inside that window and failed —
  [[nextcloud-ready-version-window]]; at the next move, 35.0.0 → 35.0.1 on 2026-09-25, all
  three held through the upgrade and ran 2 s after it). The wait is silent while it waits, so
  a clean move shows only in the timing. Past the budget it **defers**: a `DEFER:` line naming
  what was not ready, exit 0, the Gatus tile untouched, and a re-run at the next switch that
  changes the unit or at boot. Two things still fail the unit, because they are defects, not
  timing: an image version that cannot be read while `occ` reads ready (`FAIL:` — the gate could
  no longer tell a version move from ready), and a declared event class the image does not ship.
  Every branch runs at build against a stub `occ` (`checks.nextcloud-ready-tests`). **Drill** (the
  defer branch, fired on purpose): `docker exec -u 33 nextcloud-app php occ maintenance:mode --on`;
  a runtime drop-in `/run/systemd/system/nextcloud-webhooks.service.d/drill.conf` with
  `[Service]` / `Environment=NC_READY_WAIT_S=10`, `systemctl daemon-reload`,
  `systemctl restart nextcloud-webhooks`; read the `DEFER:` line and `active (exited)`;
  `--off`, remove the drop-in, `daemon-reload`, restart once more and read the converged line.

## Files written behind Nextcloud's back — the rings (ADR-0094)

Some of the Local external storages get files from things other than Nextcloud. Nextcloud's index
never learns of such a file and no ETag changes, and `filesystem_check_changes 1` re-checks a folder
only when a client *lists* it. The web UI and rclone list what they open, so they always see such a
file; the desktop client does not — it polls the root's ETag every ~30 s and walks down only when that
changed `[measured 2026-10-18]`, so the file never reaches a synced folder until something else
changes the storage.

So such a storage **rings**: its writer's own event on msa2 starts `nextcloud-ring-<storage>`, which
shallow-scans every folder of the storage whose mtime moved since its last walk. The ETags move up to
the root, and the desktop client fetches the file on its next poll, about half a minute after it
landed. A backstop runs the same walk 15 minutes after the last run of any kind, for a ring dropped
while a walk ran and a write nothing rang for. It is one module,
[`hosts/msa2/nextcloud-ring.nix`](../../hosts/msa2/nextcloud-ring.nix): a storage is one entry there
— its root on msa2, its folder as Nextcloud names it, and what rings it.

| Storage | Nextcloud folder | What rings it |
|---|---|---|
| Imagegen | `/Imagegen` (daniel) | the imagegen supervisor's receipt, appended when a prompt or a session ends |
| Media | `/Media` (admin, daniel) | an entry landing in, or leaving, the root, `Youtube`, `Movies`, `audiobooks` or `briefings` — YTPTube, tts, ytqueue-prune, ytqueue-automove (the root into `Youtube`), a file dropped on msa2 |
| Edgewalk CI | `/Edgewalk CI` (daniel) | `edgewalk-archive-one` writing `/var/lib/edgewalk-ci-ring/archived` once a pipeline's binaries have all landed; the retention prune finishing |
| Recordings | `/recordings/craig-recordings` (admin, daniel) | each `recording-ingest` run finishing — a cook's `.poke` starts one, its timer another every 15 minutes |

A ring watches what msa2 itself does: a writer on msa2 reaches the tank through msa2's own NFS client,
so its kernel raises the event. **What nas changes by itself raises nothing on msa2** — its tmpfiles
rule that ages the briefings out after 30 days is the one such writer today — and reaches Nextcloud
by the backstop, within a quarter hour. **YTPTube's scratch, `Media/.ytptube-tmp`, is never walked**
(`skipDirs`): what lies there is half-written. Nextcloud 35 has no setting that hides a folder
(`excluded_directories` is gone, and `forbidden_filenames` makes the Local storage throw on the name
rather than skip it), and a client that lists the folder still makes Nextcloud re-check it one level
deep: when a walk scans Media's root, the folder's ETag moves with it, and Daniel's client listed it
straight after the first walk on 2026-11-15 — so a download in progress there could reach a synced
disk that way. A desktop client is clear of it by leaving `Media/.ytptube-tmp` out of its selective
sync. Daniel's own client leaves `recordings/` out, so Recordings rings for the web UI's sake only —
it is cheap.

**A file shares the client's queue.** The client fetches what one poll found one file at a time, so a
small file waits behind whatever else that poll found: on 2026-11-15 a 42-byte test file in
`Media/Movies` was in the index a second after it was written and on the client's list 39 s later,
and then waited behind a pipeline's 700 MB of edgewalk binaries.

**Watching it:** the Gatus row **`nextcloud-ring`** judges every storage's ring at once and names the
one that is not well: `<storage>-failed-<N>m-<Nextcloud's words>` (telling Nextcloud has failed for
20 minutes), `<storage>-deferred-<N>m-…` (Nextcloud or the tank not there to be told for two hours),
`<storage>-silent-<N>m` (no run for an hour). It is not an outage: Nextcloud serves, and the web UI
sees every file. Each ring's record is `/var/lib/nextcloud-ring/<storage>/state.json` on msa2, its
journal holds a failed scan's whole answer (`journalctl -u nextcloud-ring-<storage>`), and
`systemctl start nextcloud-ring-<storage>` runs a walk by hand.

**A walk that fails ends cleanly.** A failure the walk can name — a scan Nextcloud refuses, a folder
it cannot read — goes into its record with exit 0, and the ring's row judges it after the grace a
backstop needs. A failed unit would also red `hosts_msa2`'s failed-units count on its next push, an
alarm about the alarm: the 2026-11-15 drill, made with a failing `ExecStartPre`, reddened the host row
three minutes in and paged twice. Only a run that cannot say how it ended — killed, crashed, timed
out — fails its unit.

**Drilling the row red** — it pages, so pick the moment. Make one ring's walk fail its own way with a
runtime drop-in, which the next boot forgets, and set a timer that takes it back by itself should
the session die. Recordings is the ring to drill: no client syncs it, and the web UI sees its files
regardless.

```sh
# on msa2, as root
systemd-run --on-active=45min --unit=nextcloud-ring-drill-undo sh -c \
  'rm -rf /run/systemd/system/nextcloud-ring-recordings.service.d; systemctl daemon-reload; systemctl start nextcloud-ring-recordings'
mkdir -p /run/systemd/system/nextcloud-ring-recordings.service.d
printf '[Service]\nExecStart=\nExecStart=/run/current-system/sw/bin/sh -c "echo failed 0 drill > /var/lib/nextcloud-ring/recordings/outcome"\n' \
  > /run/systemd/system/nextcloud-ring-recordings.service.d/drill.conf
systemctl daemon-reload && systemctl start nextcloud-ring-recordings
```

The record says `failed drill` at once, the unit stays clean and so does `hosts_msa2`; the row stays
green for the 20 minutes a backstop gets to clear it, then the reporter's next push reds it as
`recordings-failed-<N>m-drill`, and email and ntfy carry the description. Measured on 2026-11-15 (with
a failing `ExecStartPre`, which also failed the unit): started 18:17:22Z, the row red at 18:39:39Z,
22 minutes, and ntfy carried the page with its description in the same second. Undo early with
`systemctl start nextcloud-ring-drill-undo.service; systemctl stop nextcloud-ring-drill-undo.timer`;
the record says `ok`, and the row is green again on the next push.

**Renaming a storage, or moving it to another user, means changing its `ncPath` in the module** — the
scans fail until it matches, and the row reds after 20 minutes. A storage made later by hand
(`occ files_external:create`) whose files come from outside Nextcloud needs its entry too.

## Backup (ADR-0011 / onboarding §10) — LIVE 2026-06-14 (#185, `docs/runbook-backups.md`)

Backup-isolated by construction — **two distinct, different-host Kopia sources** (per-source
retention can't cross-evict because they're on different hosts):

| Source | Path | Holds |
|---|---|---|
| `root@msa2:/var/lib/nextcloud` | msa2 **NVMe** | Postgres DB (`db/`) + `html/config/config.php` + apps |
| `root@nas:/tank/nextcloud`     | NAS **NFS**, snapshotted by the **nas-resident** Kopia client (no msa2 hop) | bulk user data |

- **`html/config/config.php` is the must-keep** within the msa2 source: it holds the `instanceid`,
  `passwordsalt`, and `secret` — **the DB alone is not restorable without them.**
- **The two sources are a restore PAIR**, not independent: restore the *same night's* snapshots of
  both. The ADR-0011 stop → snapshot → start orchestration quiesces the whole pod before snapping
  both, so they stay consistent (critical if server-side encryption is ever enabled — its keys live
  under the NAS data source while their metadata lives in the DB).
- **Redis is backup-exempt** — pure in-memory transactional file-locking + cache, fully
  reconstructible; nothing to snapshot (deliberate exclusion per ADR-0011).
- ⚠ **The `cron` container is killed, not stopped — a named, accepted risk (2026-09-05).**
  Its PID 1 is `busybox crond`, which installs no signal handlers, and a PID 1 never
  receives a signal it has no handler for. So it cannot be stopped gracefully by any
  mechanism and is declared `stop_signal: SIGKILL` in `compose.yaml` rather than made to
  wait out a leash it can never satisfy. crond fires `php -f cron.php` every 300 s and a
  pass measured **508 ms**, so roughly **0.2 %** of stops — including the 03:05 backup —
  land inside one; Nextcloud re-runs an interrupted background job, so the cost is a
  repeated job, never a torn write. The `app` and `db` containers, which hold everything
  the snapshot is *for*, do stop cleanly (php-fpm 0.06 s, postgres 0.08 s, measured).
- The nas-resident Kopia client and the stop/snapshot/start window itself are **Phase 9**; this pod
  only guarantees the service ships **backup-isolated**.

## Mail (outbound) — Mailgun SMTP

Transactional mail (password resets, shares, activity digests, calendar reminders) goes out via
**Mailgun EU** as `nextcloud@mg.manamesh.org` — the gitlab shape, under the ADR-0023 public
SPF/DKIM/DMARC for `mg.manamesh.org` (`dns/mailgun.tf`): `smtp.eu.mailgun.org:587` + STARTTLS,
authenticated with a **dedicated SMTP credential** (revocable in Mailgun without touching
gitlab's). The password is sops-carried as `nextcloud_smtp_password` (`secrets.yaml` → the
`nextcloud-app.env` template in `hosts/msa2/services.nix` → compose `${NEXTCLOUD_SMTP_PASSWORD}`).

Mechanics: the image's `config/smtp.config.php` overlay maps `SMTP_*`/`MAIL_*` env → `mail_*`
config. It activates only when `SMTP_HOST` + `MAIL_FROM_ADDRESS` + `MAIL_DOMAIN` are ALL set and
reads `getenv()` **per process** — so the SMTP block sits on BOTH `app` and `cron` (background
jobs send the digest/reminder mail). Unlike redis/DB (persisted into `config.php` by the
installer), mail config exists ONLY through this overlay: drop the env and mail silently
unconfigures. The overlay's port fallback maps any truthy `SMTP_SECURE` to 465, so `SMTP_PORT=587`
stays explicit.

Smoke test (from msa2, after a deploy that touches this): set the admin's address once, then send
the welcome mail —
`docker exec -u 33 nextcloud-app php occ user:setting admin settings email <addr>`, then
`docker exec -u 33 nextcloud-app php occ user:welcome admin`.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (files)
<!-- graph:end -->
