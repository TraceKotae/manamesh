# 35. Vaultwarden: a self-hosted password manager on the mesh

- Status: Accepted
- Date: 2026-06-21
- Deciders: Daniel
- Amended: 2026-11-25 — **the vault runs its official image in a pod again** ([[vaultwarden-docker]],
  [[docker-lane-migration]] #4; ADR-0080's amendments of 2026-11-14 and 2026-11-23). From 2026-08-29 it
  was a lane-1 container ([[service-shape-migrate-vaultwarden]], ADR-0080), whose version was the hosts'
  package set's, so every NixOS release bump changed the vault with the hosts; on `vaultwarden/server`
  from Docker Hub (`app/vaultwarden/image.nix`, the press's version-tag class) a release upgrade no
  longer touches it. What the vault is to this ADR does not change: the same peer `vaultwarden` — the
  container's identity carried into the sidecar's volume before the pod's first start
  (`modules/identity-carry.nix`) — the same grant, Daniel's devices only, the same tree
  `/var/lib/vaultwarden` at the image's `/data` under the same uid 1300 (pinned in the container era, and
  the image's default is root), the same settings and the same front door. **One property does change:**
  the container decrypted the Mailgun password inside, with an age key of its own, so the plaintext never
  existed on msa2; the pod reads it from the env file msa2 renders from `app/vaultwarden/secrets.yaml`, as
  every pod's secret is rendered on its host (ADR-0080's lane-2 rule) — root-only in `/run/secrets` and in
  the app container's environment. The container's key and its file left the repo with the move. The
  container's inner-unit sweep gave way to docker's health check on the app, the image's own
  `/healthcheck.sh` (it asks `/alive`), whose `unhealthy` reds `hosts_msa2` by name; the `vaultwarden`
  Gatus row is unchanged. A new minor can migrate the database (1.37.5 adds one, measured on a restored
  copy), so going back past one is a Kopia restore, not the previous generation.

## Context

Daniel used Bitwarden on bitwarden.com (web only) — the last service still in third-party custody,
off-key against an otherwise fully self-hosted, mesh-only estate. The vault holds *every* credential
he has, so custody and exposure matter more here than for any other service. The goal: move the vault
in-house with the estate's standard shape (mesh-only, in-house TLS, GitOps, Kopia-backed) while
keeping the Bitwarden clients (desktop / mobile / browser extension) — which work unchanged against a
self-hosted server URL.

## Decision

**Vaultwarden** (Rust, Bitwarden-compatible API) as an H2S pod (`app/vaultwarden/`: sidecar + app +
nginx), live at `vaultwarden.manamesh.org`. Key choices:

- **SQLite, not the estate-standard Postgres.** At personal scale Vaultwarden recommends SQLite; a
  single `/data/db.sqlite3` gives a trivial `PRAGMA integrity_check` and an atomic
  stop→snapshot→start backup (ADR-0011). No DB container, no DB secret. Postgres is reserved for
  multi-user / HA, which a solo vault is not.
- **Mesh-only, Daniel's devices ONLY** (`acc_vaultwarden → scar_vaultwarden:443`, acc_baseline
  posture): nixmain, daniel-pixel6, winmain, nixsurfer. Friends NEVER. Distinct from `acc_vault` /
  `scar_vault` (the private Quartz *site*) — that name collision is why the service is `vaultwarden`
  everywhere (ADR-0013).
- **Mobile push OFF.** Bitwarden mobile push requires registering an installation id at bitwarden.com
  and relaying via push.bitwarden.com — a third-party touchpoint. Off; the app syncs on open /
  interval. (Vault contents never traverse the relay anyway; the *dependency* is the point.)
- **/admin panel disabled** (`ADMIN_TOKEN` unset): unneeded for a solo declarative vault, one less
  surface. Re-enablable later via an Argon2 hashed token passed through an EnvironmentFile.
- **The master password is the irreplaceable root key.** Vaultwarden has no WebAuthn-PRF passwordless
  decryption yet (an unbuilt upstream feature), so the YubiKeys serve as **WebAuthn 2FA** (local, no
  Yubico cloud) *on top of* the master password — not as the decryption key. Backups protect against
  *server* loss, NEVER against forgetting the master password (no recovery — same as bitwarden.com).
  Recovery rests on a written master password held offline and, optionally, Vaultwarden Emergency
  Access (needs SMTP + a grantee account).
- **Backups** (ADR-0011): nightly 04:00 UTC, `root@msa2:/var/lib/vaultwarden`, stop→snapshot→start
  (the pod-down window quiesces SQLite). Restore drill passed at rollout (restore + `integrity_check`
  ok, WAL checkpointed clean).
- **Rollout** via the reusable 3-gated-cycle pattern (tofu identity → nix pod → tofu DNS;
  PRs #280 / #281 / #282), each applied on the estate's own GitOps cadence.

## Consequences

- The vault is in-house, mesh-gated, and backed up; the last third-party-custody service is gone.
- The master password is a hard single point of failure for *recovery* — mitigated only by an offline
  copy (and optionally Emergency Access). Inherent to the Bitwarden model, not a Vaultwarden limit.
- Mobile lacks instant push (periodic sync only) — accepted for the no-third-party posture.
- Deferred, non-blocking: SMTP/Mailgun (→ Emergency Access + new-device-login alerts), the /admin
  panel, and an offsite encrypted-snapshot copy to a mesh peer (the same-site Kopia repo is the
  residual durability gap).
