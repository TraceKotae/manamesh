# 35. Vaultwarden: a self-hosted password manager on the mesh

- Status: Accepted
- Date: 2026-06-21
- Deciders: Daniel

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
