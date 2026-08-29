# app/vaultwarden — password manager (Vaultwarden)

**Vaultwarden** (Rust, Bitwarden-compatible) replacing web-only bitwarden.com: in-house custody,
mesh-only, in-house TLS, Kopia-backed. The Bitwarden desktop / mobile / browser clients stay — they
just point at `https://vaultwarden.manamesh.org` as the self-hosted server URL.

## Shape
**Lane-1 nspawn container** (ADR-0080) since 2026-08-29 — no image, no sidecar container, no digest.
Four ordinary systemd units share one netns: `vaultwarden` (the nixpkgs module, SQLite), `nginx` (the
wildcard terminator), the NetBird client (peer `vaultwarden`, unchanged) and `resolved`. Only nginx is
mesh-reachable on `wt0:443` (`acc_vaultwarden -> :443`). All state is `/var/lib/vaultwarden` on msa2
NVMe (ADR-0014), bind-mounted at the **same path** inside. Nothing on the NAS.

The version is the package set's, so it moves on every press — the pod's hand-typed
`vaultwarden/server:1.37.1@sha256:…` is gone.

- `container.nix` — the whole service. Read its header before changing anything: it records the two
  firsts this migration paid, and why each is shaped the way it is.
- `secrets-container.yaml` (sops) — `vaultwarden_smtp_password`, decrypted **inside** the container by
  its own age identity. Not readable by msa2.
- `secrets.yaml` (sops) — the pod-era file. `vaultwarden_nb_setup_key` is retired with the sidecar
  (the identity is seeded, not enrolled); the SMTP key here is superseded by the file above.

### Two things this service is the precedent for
1. **State that already existed.** uid/gid **1300** is PINNED, in the container *and* in
   `hosts/msa2/services.nix` tmpfiles — keep them in lockstep (the jellyfin/kestra rule). The nixpkgs
   module declares its user `isSystemUser` with no uid, i.e. a DYNAMIC allocation, and a bind mount
   carries raw numbers across the boundary: measured 2026-08-29, an unpinned container took 997/995,
   which on msa2 is **sshd** / systemd-coredump. Because the path is identical inside and out, the
   migration was a **chown, never a copy** — nothing ever read the vault.
2. **The first secret inside a container, and it is sops.** sops-nix runs *in* the container and
   decrypts with the container's own age identity, so the SMTP password is never rendered on msa2.
   ⚠ Do NOT bind-mount anything under `/run/secrets`: sops swaps a generation symlink and a bind mount
   resolves its source once, so the container would read a rotated-away credential forever with
   nothing red. systemd credentials were measured and do **not** work here — `EnvironmentFile` cannot
   read one. `tests/` pins both properties.

## Access (mesh)
`acc_vaultwarden -> scar_vaultwarden:443` (acc_baseline posture). **Daniel's devices ONLY** (nixmain,
daniel-pixel6, winmain, nixsurfer) — it holds every credential he has; friends NEVER (the acc_n8n /
acc_vault posture). The Pixel is in from birth (mobile autofill is the point). Distinct from
`acc_vault` / `scar_vault` (the private Quartz *site*) — do not conflate.

## Secrets & posture
- One live secret: `vaultwarden_smtp_password` (the Mailgun sender), in
  `secrets-container.yaml` and decrypted inside the container. The DB itself has no password (SQLite).
  `vaultwarden_nb_setup_key` retired with the sidecar — a lane-1 peer's identity is seeded, not enrolled.
- **Mobile push OFF** (`PUSH_ENABLED=false`): no `push.bitwarden.com` relay, no bitwarden.com
  installation id — on-ethos. The app syncs on open / interval instead of instant push.
- **/admin DISABLED** (`ADMIN_TOKEN` unset): smaller surface; not needed for a solo declarative vault.
  To enable later: `nix run nixpkgs#vaultwarden -- hash`, store the Argon2 PHC string as a sops key in
  `secrets-container.yaml`, and add it to the container's sops template — never inline in the module
  (it would land world-readable in the nix store).
- **SMTP WIRED** (Mailgun EU `smtp.eu.mailgun.org:587` STARTTLS, a dedicated `vaultwarden@mg.manamesh.org`
  credential): powers new-device-login alerts and **Emergency Access** invites. Emergency Access also
  needs a *grantee* account on this server, so it's opt-in; the written master password stays primary.
- **The master password is the irreplaceable key.** Vault blobs are encrypted client-side; backups
  protect against *server* loss, never against forgetting the master password (no recovery — same as
  bitwarden.com). Mitigate: a written master password in a physical safe + emergency access.

## Bootstrap (one-time)
1. Point a Bitwarden client at `https://vaultwarden.manamesh.org`, register the account.
2. Export the bitwarden.com vault (JSON — plaintext, on a trusted device, delete after) and
   Import -> Bitwarden (json).
3. Flip `SIGNUPS_ALLOWED` to `false` (1-line PR) — the page was only ever reachable by Daniel's
   devices (default-deny), so the open window is safe.

## Backup (ADR-0011)
Kopia source `root@msa2:/var/lib/vaultwarden`, nightly **03:42 UTC**, stop -> snapshot -> start. Since
the lane-1 migration the unit stopped is `container@vaultwarden.service`, not a pod — the Kopia wrapper
resolves both dialects (`serviceUnitsFor`, `hosts/msa2/backups.nix`) and a build-time assertion refuses
any job that resolves to neither. That matters more here than anywhere: the wrapper *tolerates* a
missing unit as a "cold snapshot", which for a running container would mean snapshotting a live
WAL-mode SQLite while reporting success. Tiny tree. Restore drill: restore `/var/lib/vaultwarden` to
scratch, point a throwaway Vaultwarden at it, unlock with the master password.
