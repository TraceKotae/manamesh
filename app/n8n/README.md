# app/n8n — n8n workflow automation

n8n on the manamesh estate, as a **fresh install** on the newest stable release. The old
Manahelm-cluster instance's workflows and credentials are deliberately **not** migrated (they
needed a rebuild anyway) — so there is no DB restore and no carried-over encryption key. H2S
pod; the stack is in `compose.yaml`, host wiring in `hosts/msa2/services.nix`.

- Reachable mesh-only: `https://n8n.manamesh.org`, browser-trusted via the in-house LE
  `*.manamesh.org` wildcard (ADR-0006/0012 — a dedicated nginx terminates TLS and
  reverse-proxies n8n on loopback, with WebSocket upgrade for the editor push channel).
- **Pod shape (ADR-0003):** `sidecar + db (postgres 18) + app (n8n) + nginx`. All non-sidecar
  containers join the sidecar's **single** netns (`network_mode: service:sidecar`) and talk
  over `127.0.0.1` — postgres `:5432`, n8n `:5678`, nginx `:443`.
- **Single-instance "regular" mode:** one n8n process is editor + webhook listener +
  scheduler. No queue/Redis, no separate workers. Task runners run **in-process**
  (`N8N_RUNNERS_ENABLED=true` → an internal broker on `127.0.0.1:5679`).
- **Storage (ADR-0014):** DB on **msa2 NVMe** (`/var/lib/n8n/db`); n8n's own state
  (`~/.n8n` → `/var/lib/n8n/data`: encryption-key config, installed community nodes,
  filesystem binary-data) on **NVMe** too. Nothing on the NAS. DB never on NFS.

## Access (ADR-0013) — Daniel-only, two disjoint paths

n8n is a personal automation backend that will hold Daniel's stored credentials, so the web UI
is **Daniel's devices only** (the `acc_vault` posture, not a friend-facing service).

- **Web / editor** → `acc_n8n → :443`: the n8n editor, REST API, and webhook endpoints. The
  n8n **owner** account logs in here — an *app* role.
- **Box / infra admin** → the existing `admin → hosts:22`: SSH to msa2 for `docker exec`, pod
  lifecycle. Being in `acc_n8n` grants **no** box access (ADR-0013).
- **Outbound mesh reach: Matrix is wired; others on demand.** A workflow reaches the **Matrix**
  Synapse API over the mesh — `n8n`'s sidecar is in `srv_acc_matrix → scar_matrix:443` and the
  zone distribution (see *Matrix integration* below). Reaching another estate pod (e.g.
  `nextcloud`) is the same additive grant in `netbird/`, added when a workflow needs it. Pure
  egress to the public internet (Gmail, Notion, …) already works with no grant.

## Matrix integration

A workflow can post to / read estate Matrix rooms as the **`@n8n` bot**:

- **Account** — `@n8n:matrix.manamesh.org` (display "n8n"), a **non-admin** service account,
  declarative in `hosts/msa2/matrix-users.nix` (the obsidianai-bot pattern, least-privilege:
  posting/reading needs no admin API). Created ensure-exists on the `matrix-users` activation.
- **Mesh + DNS** — `srv_acc_matrix → scar_matrix:443` (a declarative `peers` group shared with the
  obsidianai bot), and `srv_acc_matrix` sits in the `manamesh.org` zone so the sidecar resolves
  `matrix.manamesh.org` (`netbird/`).
- **Credential** — n8n's **`matrixApi`** credential: Homeserver `https://matrix.manamesh.org` + an
  **access token**. The token is **not** in sops / pod-env — n8n stores credentials encrypted in
  its own DB (so it rides the DB backup, not git); it's minted out-of-band and pasted into the
  credential in the n8n UI.
- **Runtime** — **invite `@n8n` to any room** it works in (a normal membership act; non-admin, so
  it can't self-add to others' rooms).

**Mint / re-mint the access token** (non-expiring; re-runnable any time): inside the
`matrix-synapse` container (the admin API is internal-only, reached via `docker exec`; the same
login the `matrix-users` unit uses), log in as `@svc-admin` (sops `matrix_svc_admin_password`) at
`POST http://127.0.0.1:8008/_matrix/client/v3/login`, then with that admin token
`POST /_synapse/admin/v1/users/@n8n:matrix.manamesh.org/login` → the response `access_token` is
`@n8n`'s. Paste it into the credential and shred any temp copy. *Verified 2026-06-13:* `@n8n`
created a room, posted, and read its own message back over the mesh from the n8n pod.

## Encryption key

n8n encrypts stored credentials with `N8N_ENCRYPTION_KEY`. We **pin a fresh random key** in
sops (`n8n_encryption_key`) rather than letting n8n generate an ephemeral one on first boot —
so the key is stable across pod restarts and data-dir loss, and lives in git (age-encrypted),
not only in the NVMe state dir. It is the **must-keep companion** to the DB backup below: once
credentials are saved, the database is not restorable-with-credentials without this key (the
parallel to Nextcloud's `config.php` secret). Rotating it would orphan all saved credentials.

## First boot

On the first `up`, n8n connects to the empty Postgres, runs its migrations to create the
schema, and serves the **owner-setup screen** at `https://n8n.manamesh.org` — create the owner
account there. `docker compose up -d` does not block on this; nginx may briefly 5xx on the very
first deploy until n8n is listening (self-heals). Watch with `docker logs -f n8n-app`.

## Image pinning (ADR-0010)

All images pinned by digest. n8n is `2.25.7@sha256:761374d4…` — the newest **stable** release
(the `2.26.x` tags are the `next`/pre-release channel; we track stable). Renovate bumps it
forward; n8n migrations are forward-only and run automatically on a version bump — merge per
major, don't skip across a known-breaking one. Postgres, nginx and the NetBird sidecar share
the estate-wide pinned digests.

## Backup (ADR-0011 / onboarding §10) — LIVE 2026-06-14 (#185, `docs/runbook-backups.md`)

One **isolated** Kopia source — n8n's entire state is on msa2 NVMe under one parent:

| Source | Path | Holds |
|---|---|---|
| `root@msa2:/var/lib/n8n` | msa2 **NVMe** | Postgres DB (`db/`) + n8n state (`data/`: encryption-key config, community nodes, fs binary-data) |

- **The `n8n_encryption_key` sops secret is the must-keep companion** to this source: the DB
  backup is not restorable-with-credentials without it (it lives in `app/n8n/secrets.yaml`,
  git, age-encrypted — so it travels with the repo, not this snapshot).
- **Method:** stop → snapshot → start, msa2-orchestrated in the nightly window (ADR-0011). DB +
  `data/` are one consistent source under one parent, so a single quiesced snapshot is atomic.
- Orchestration (stagger, retention, verify/restore) is **Phase 9**; this pod only guarantees
  it ships **backup-isolated** (its own path, never shared — the source-isolation gate).
