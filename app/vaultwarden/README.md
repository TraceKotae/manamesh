# app/vaultwarden — password manager (Vaultwarden)

**Vaultwarden** (Rust, Bitwarden-compatible) replacing web-only bitwarden.com: in-house custody,
mesh-only, in-house TLS, Kopia-backed. The Bitwarden desktop / mobile / browser clients stay — they
just point at `https://vaultwarden.manamesh.org` as the self-hosted server URL.

## Shape
H2S pod (the ntfy/n8n class): **sidecar + app + nginx**, one shared netns (ADR-0003). Only nginx is
mesh-reachable on `wt0:443` (`acc_vaultwarden -> :443`). **SQLite** backend — no DB container, no DB
secret; all state under `/data` -> `/var/lib/vaultwarden` on msa2 NVMe (ADR-0014). Nothing on the NAS.

- `compose.yaml` — the three containers (upstream `vaultwarden/server`, digest-pinned;
  manual bumps until the one-press update job lands — ADR-0073).
- `config/nginx.conf` — TLS terminator + WebSocket upgrade for the `/notifications/hub` live-sync.
- `secrets.yaml` (sops) — `vaultwarden_nb_setup_key` only.

## Access (mesh)
`acc_vaultwarden -> scar_vaultwarden:443` (acc_baseline posture). **Daniel's devices ONLY** (nixmain,
daniel-pixel6, winmain, nixsurfer) — it holds every credential he has; friends NEVER (the acc_n8n /
acc_vault posture). The Pixel is in from birth (mobile autofill is the point). Distinct from
`acc_vault` / `scar_vault` (the private Quartz *site*) — do not conflate.

## Secrets & posture
- Two secrets: `vaultwarden_nb_setup_key` (sidecar enrolment) + `vaultwarden_smtp_password` (the Mailgun
  sender). The DB itself has no password (SQLite).
- **Mobile push OFF** (`PUSH_ENABLED=false`): no `push.bitwarden.com` relay, no bitwarden.com
  installation id — on-ethos. The app syncs on open / interval instead of instant push.
- **/admin DISABLED** (`ADMIN_TOKEN` unset): smaller surface; not needed for a solo declarative vault.
  To enable later: `docker run --rm --entrypoint /vaultwarden vaultwarden/server:<ver> hash`, store the
  Argon2 PHC string as a sops `vaultwarden_admin_token`, and pass it via an EnvironmentFile — NEVER
  inline in compose (the `$` in the PHC string would need `$$` escaping).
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
Kopia source `root@msa2:/var/lib/vaultwarden`, nightly **04:00 UTC**, stop -> snapshot -> start (the
pod is down during the snapshot, so SQLite is quiesced = consistent). Tiny tree. Restore drill: restore
`/data` to scratch, point a throwaway Vaultwarden at it, unlock with the master password.
