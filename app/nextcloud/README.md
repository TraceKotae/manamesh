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

## First boot

On the first `up`, the app entrypoint rsyncs the code into the empty `/var/www/html` and runs
`occ maintenance:install` against the DB (minutes). `docker compose up -d` does **not** block on
this, so the systemd switch stays fast; nginx may return 5xx for ~1–3 min on the **first deploy
only** (self-heals once php-fpm serves). Later boots find `version.php` and skip straight to serving.
Watch with `docker logs -f nextcloud-app`.

## Image pinning (ADR-0010) — CUSTOM image since ADR-0036

`app`/`cron` no longer run upstream `nextcloud:fpm` directly: they run an in-house
`registry.manamesh.org/manamesh/manamesh/nextcloud:<sha>@sha256:…` built from `app/nextcloud/Dockerfile`
(a thin `FROM nextcloud:34-fpm` + **ffmpeg**, for video previews — ADR-0036). Consequences for upgrades:

- **The Nextcloud VERSION now lives in the Dockerfile `FROM` digest**, not in `compose.yaml`. Renovate
  bumps that `FROM` (its `dockerfile` manager); `separateMultipleMajor` still splits a multi-major
  catch-up into per-major PRs — **merge the lowest major first** (the entrypoint hard-refuses a >1-major
  jump on a data-ful upgrade, e.g. 33 → 34 → 35). *(A fresh install with no data can target any major
  directly — the step rule is only for data-preserving upgrades.)*
- **The compose digests are pin-bot-maintained** (ADR-0031, `PIN_MAP["nextcloud"]`): a `FROM` bump
  rebuilds the image and the bot opens `pin/nextcloud` rewriting **both** the `app` and `cron` image
  lines in one pass — so they always share the **same** digest (a version skew between them re-triggers
  the upgrade path). Don't hand-edit one line.
- ffmpeg is the ONLY addition — deliberately **no** ghostscript (no PDF previews) and **no** libreoffice
  (no office previews). Preview *config* (providers incl. video, on-demand) lives in
  `hosts/msa2/nextcloud-previews.nix`. See ADR-0036.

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
- The nas-resident Kopia client and the stop/snapshot/start window itself are **Phase 9**; this pod
  only guarantees the service ships **backup-isolated**.

### Pre-34-upgrade rollback artifacts — TRANSIENT (remove once 34 is proven stable)

Before the **33 → 34** in-place upgrade (2026-06-19, #244) a Kopia-independent rollback pair was
parked on **`msa2:/root`** (first-line fast restore; Kopia stays the last resort): two
`nextcloud-pre34-*.sql.gz` DB dumps + `nextcloud-pre34-html-*.tar.gz` (the `html` tree — code +
`config/config.php` + apps; the DB dump alone can't roll back a major, see above). **Keep ~a few
days, then delete** once 34 is stable. Restore = re-pin the old digest, untar `html`, then
`zcat … | psql` with the pg18 client (the dump wraps in pg18 `\restrict`/`\unrestrict`).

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
