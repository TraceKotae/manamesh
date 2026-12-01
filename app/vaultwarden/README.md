# app/vaultwarden — password manager (Vaultwarden, ADR-0035)

**Vaultwarden** (Rust, Bitwarden-compatible) replacing web-only bitwarden.com: in-house custody,
mesh-only, in-house TLS, Kopia-backed. The Bitwarden desktop / mobile / browser clients stay — they
just point at `https://vaultwarden.manamesh.org` as the self-hosted server URL.

## Shape

Since 2026-11-25 a **docker pod** on the image Vaultwarden's maker publishes (`compose.yaml`,
ADR-0080's 2026-11-14 amendment, ADR-0035's of 2026-11-25, [[vaultwarden-docker]]): sidecar +
vaultwarden + nginx in the sidecar's one netns, as it was until 2026-08-29; a lane-1 nspawn container
in between ([[service-shape-migrate-vaultwarden]]), whose version was the hosts' package set's — on its
own image, a NixOS release upgrade no longer touches the vault. Only nginx is inbound on `wt0:443`
(`acc_vaultwarden -> :443`); vaultwarden binds `127.0.0.1:8080`, loopback only, as uid 1300. All state
is `/var/lib/vaultwarden` on msa2 NVMe (ADR-0014), bound at the image's `/data`. Nothing on the NAS.

- `compose.yaml` — the pod; its header says what came over from the container.
- `config/nginx.conf` — the front door: the container's rendered server, line for line.
- `image.nix` — the official image as a recipe.
- `secrets.yaml` (sops) — `vaultwarden_smtp_password`, which msa2 renders into the pod's env file
  (`hosts/msa2/services.nix`). Its other key, `vaultwarden_nb_setup_key`, is the one-off key the first
  pod enrolled with in June, read by nothing since: the identity is carried, never enrolled.

## Version — the official image, moved by the press

`vaultwarden/server` from Docker Hub, its plain tags (the Debian build, not `-alpine`), as a recipe:
**1.37.4** at the move, the version the container ran — so the cutover changed the runtime and nothing
else — and **1.37.5** the same day, by hand, for its two security fixes, behind a snapshot taken just
before ([[vaultwarden-docker]]'s Log). The press's walker moves it on every run within the version-tag
class (`*.*.*`, majors included — `update-guide.md` §Vendor recipes). The web vault is the one the image
bundles; the container served nixpkgs' build of it.

**A new minor can migrate the database when it first starts** — 1.37.5 adds one migration to 1.37.4's
57 (measured on a restored copy, 2026-11-25) — and an older image is not promised to read a newer
schema. So the deploy loop's rollback is no way back past one; see «The way back».

## The mesh identity

The pod carries the **same peer `vaultwarden`** the container and the first pod held: at the move,
`vaultwarden-identity-carry` (`modules/identity-carry.nix`) copied the container's `config.json` into the
sidecar's `nb-state` volume as `default.json`, before the pod's first start, and does nothing at every
start since. The DNS record (`netbird/dns.tf`), the Gatus row and `acc_vaultwarden`'s grant all key on
the name. The container's copy stays in its tree, for a revert, until its leftovers' session
([[docker-lane-migration]] #7). If the identity is ever lost, recovery is a fresh enrolment: taint the
one-off key in `netbird/setup-keys.tf`, apply, and hand the pod the new key once; the A-record follows
the new peer via tofu, and the Gatus row keys on the name, so it follows too.

## Access (mesh)

`acc_vaultwarden -> scar_vaultwarden:443` (acc_baseline posture). **Daniel's devices ONLY** (nixmain,
daniel-pixel11pro, daniel-pixel6 until it retires, winmain, nixsurfer) — it holds every credential he has; friends NEVER (the acc_n8n /
acc_vault posture). The Pixel is in from birth (mobile autofill is the point). Distinct from
`acc_vault` / `scar_vault` (the private Quartz *site*) — do not conflate.

## Secrets & posture

- One live secret: `vaultwarden_smtp_password` (the Mailgun sender). msa2 decrypts it from `secrets.yaml`
  with its own key and renders `SMTP_PASSWORD=…` into the env file compose interpolates — root-only in
  `/run/secrets`, and in the app container's environment (ADR-0080's lane-2 rule: never a bind of a path
  sops manages). In the container era it was decrypted inside, by an age key of the container's own, and
  never existed on msa2; that property went with the move (ADR-0035's amendment). The DB itself has no
  password (SQLite).
- **Mobile push OFF** (`PUSH_ENABLED=false`): no `push.bitwarden.com` relay, no bitwarden.com
  installation id — on-ethos. The app syncs on open / interval instead of instant push.
- **/admin DISABLED** (`ADMIN_TOKEN` unset; `checks.vaultwarden-invariants` refuses one in compose or in
  the env file): smaller surface; not needed for a solo declarative vault. To enable later: `nix run
  nixpkgs#vaultwarden -- hash`, store the Argon2 PHC string as a sops key in `secrets.yaml`, add it to the
  `vaultwarden-app.env` template and to the check — never inline in compose.
- **SMTP WIRED** (Mailgun EU `smtp.eu.mailgun.org:587` STARTTLS, a dedicated `vaultwarden@mg.manamesh.org`
  credential): powers new-device-login alerts and **Emergency Access** invites. Emergency Access also
  needs a *grantee* account on this server, so it's opt-in; the written master password stays primary.
- **The master password is the irreplaceable key.** Vault blobs are encrypted client-side; backups
  protect against *server* loss, never against forgetting the master password (no recovery — same as
  bitwarden.com). Mitigate: a written master password in a physical safe + emergency access.

## Backup (ADR-0011)

Kopia source `root@msa2:/var/lib/vaultwarden`, nightly **03:42 UTC**, stop -> snapshot -> start: the unit
stopped is `manamesh-pod-vaultwarden.service` since the move (`container@vaultwarden.service` in the
container era) — the Kopia wrapper resolves either (`serviceUnitsFor`, `hosts/msa2/backups.nix`), a
build-time assertion refuses a job that resolves to neither, and `checks.vaultwarden-invariants` holds the
pod's. That matters more here than anywhere: the wrapper *tolerates* a missing unit as a "cold snapshot",
which for a running vault would snapshot a live WAL-mode SQLite while reporting success. Tiny tree
(2.3 MB, 147 files at the move).

**Restore drill**, as run at the move (2026-11-25, snapshot `kd716d9d…`): restore into a root-only
scratch folder on msa2 (`kopia-mesh restore <id> <dir>`, `docs/runbook-backups.md` «Restore»), `PRAGMA
integrity_check` on `db.sqlite3`, then run the image on the copy with no network — `docker run --network
none --user 1300:1300 -v <dir>:/data …` with compose's settings — until it is healthy and `/alive` answers.
Only Daniel can take the last step, unlocking with the master password. Delete the copy after: it holds
the JWT key (`rsa_key.pem`).

## Signal

The `vaultwarden` row on Gatus probes `https://vaultwarden.manamesh.org/alive` through the front door.
Inside msa2, docker's health check on `vaultwarden-app` (the image's own `/healthcheck.sh`, which asks
`/alive`) turns a hung vault into `vaultwarden-app-unhealthy` on `hosts_msa2`, and a container that keeps
dying at start into `vaultwarden-app-restarting` (or the sidecar's or nginx's) —
`hosts/msa2/container-health-check.nix`. That took over from the container's inner-unit sweep at the move;
a pod that fails to start fails its unit, which `hosts_msa2` counts.

## Ops, from msa2

```
docker ps --filter name=vaultwarden-          # the three containers, the app's health in its status
docker logs --tail 20 vaultwarden-app         # the vault's own log
docker exec vaultwarden-nginx nginx -s reload # what the cert path unit runs
systemctl status manamesh-pod-vaultwarden     # the pod's unit; vaultwarden-identity-carry runs before it
```

## The way back

**From the move** (the same 1.37.4 in both shapes, no migration): a revert of the move brings the lane-1
container back on its own identity, which stays in its tree (`/var/lib/nixos-containers/vaultwarden`),
and on the same `/var/lib/vaultwarden`, still owned by 1300; its age key's staged copy stays in
`/var/lib/vaultwarden-age`, and the revert brings back the files the key opens. Their removal waits for
Daniel's go, in the containers' leftovers session ([[docker-lane-migration]] #7).

**From a version that migrated the database**: the snapshot taken before it, restored under a stopped
pod, then the revert of the recipe — the restore first, or the newer image would migrate the restored tree
again:

```sh
# on msa2
systemctl stop manamesh-pod-vaultwarden
mv /var/lib/vaultwarden /var/lib/vaultwarden.after-move
kopia-mesh restore <snapshot id> /var/lib/vaultwarden
chown -R 1300:1300 /var/lib/vaultwarden && chmod 0700 /var/lib/vaultwarden
# land the revert of the recipe; start the pod if its switch left it stopped
```

## Bootstrap (one-time, done 2026-06-21)

1. Point a Bitwarden client at `https://vaultwarden.manamesh.org`, register the account.
2. Export the bitwarden.com vault (JSON — plaintext, on a trusted device, delete after) and
   Import -> Bitwarden (json).
3. Flip `SIGNUPS_ALLOWED` to `false` (1-line PR) — the page was only ever reachable by Daniel's
   devices (default-deny), so the open window was safe.
