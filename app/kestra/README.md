# app/kestra — Kestra workflow orchestration

Kestra on the manamesh estate — declarative workflow orchestration that **replaces the unused,
non-declarative n8n** (ADR-0041). Flows are YAML in git, pushed into the running server on each deploy;
the runtime database is disposable. H2S pod; the stack is in `compose.yaml`, host wiring in
`hosts/msa2/services.nix`.

- Reachable mesh-only: `https://kestra.manamesh.org`, browser-trusted via the in-house LE
  `*.manamesh.org` wildcard (ADR-0006/0012 — a dedicated nginx terminates TLS and reverse-proxies Kestra
  on loopback, WebSocket/SSE-aware for the UI's live log + topology streams).
- **Pod shape (ADR-0003):** `sidecar + db (postgres 18) + app (kestra) + nginx` (+ a rootless-podman
  `exec` sidecar added in cycle 2b — see *Execution sandbox*). All non-sidecar containers join the
  sidecar's **single** netns (`network_mode: service:sidecar`) and talk over `127.0.0.1` — postgres
  `:5432`, kestra `:8080`, nginx `:443`.
- **`server standalone`:** executor + scheduler + worker + indexer in one JVM. Runs as the image's
  default **uid 1001 (kestra)** — non-root; we do not take the upstream compose's `user: root` (we have
  no in-app docker runner to justify it).
- **Why Postgres:** in standalone mode Kestra uses the DB as **both repository AND queue** (JDBC) — it is
  write-heavy and must survive the unclean restarts this estate sees (deploy switches, WAN blips). H2 is
  dev-only.
- **Storage (ADR-0014):** DB on **msa2 NVMe** (`/var/lib/kestra/db`); Kestra's local internal storage
  (task outputs/artifacts) on **NVMe** too (`/var/lib/kestra/storage`). Nothing on the NAS. DB never on
  NFS.

## Access (ADR-0013) — Daniel-only, two disjoint paths

Kestra holds Daniel's automation flows and references his secrets, so the web UI is **Daniel's devices
only** (the `acc_vault` posture, not a friend-facing service).

- **Web / API** → `acc_kestra → :443`: the Kestra UI, REST API, and **mesh-internal** webhook triggers.
  The basic-auth login is an *app* role.
- **Box / infra admin** → the existing `admin → hosts:22`. Being in `acc_kestra` grants **no** box access
  (ADR-0013).
- **Outbound mesh reach: per-flow, on demand.** Kestra starts with **no** outbound grant; reaching an
  estate pod (matrix/nextcloud/gitlab) is an additive `scar_kestra → srv_acc_*` grant in `netbird/`,
  added when a flow needs it. Pure egress to the public internet works with no grant.
- **Zero public ingress:** `kestra.manamesh.org` is a NetBird-internal record, no host port is published,
  and **webhook triggers are mesh-internal only** — never expose a Kestra webhook publicly; land external
  events via an on-mesh service or a polling trigger.

## GitOps — flows are git, pushed on deploy

Flow YAML lives in **`app/kestra-flows/`** (a Nix store path *separate* from this pod — the
`manamesh.pods` `restartTriggers` cover the whole pod folder, so co-locating flows would bounce
Kestra+Postgres on every flow edit). On each `nixos-rebuild switch` the `manamesh-kestra-flows` oneshot
(hosts/msa2/services.nix) upserts the directory into the `manamesh` namespace over loopback:

```
kestra flow namespace update manamesh <flows> --server http://127.0.0.1:8080 --user "<user>:<pass>"
```

Prune-by-default makes the git directory the source of truth (the UI is read-only/dev). The oneshot
retries until the API answers and stays **out** of the deploy health gate — a sync hiccup must not
quarantine a good generation. A CI `kestra flow validate` job rejects bad flows at PR time.

## Execution sandbox (cycle 2b, ADR-0041)

Script tasks run in a **NON-privileged rootless Podman** sidecar (spike-proven 2026-06-27): `--user
podman`, `seccomp=unconfined` + `/dev/fuse`, NO `--privileged`/`SYS_ADMIN`. It serves a Docker-compat API
socket on a shared volume; Kestra's Docker task runner dispatches each script task to a fresh, pinned,
auto-removed, capped, **no-egress-by-default** container. A task's root maps to an unprivileged host uid
(never root), and the daemon itself is unprivileged — so a breakout of *either* is not msa2 root
(stronger than ADR-0017's socket-holding CI runner). Native plugin tasks (HTTP/log/notify/…) need no
runner at all and are the common case. **No host docker socket, ever.**

## Secrets (sops) + the encryption key

Secrets arrive at runtime from sops via EnvironmentFiles (`hosts/msa2/services.nix`) — never in the Nix
store, never in Kestra's KV store. `kestra-app.env` provides three vars that docker-compose interpolates
into `KESTRA_CONFIGURATION` (`${VAR}`, the n8n `${N8N_DB_PASSWORD}` pattern — NOT Kestra's `KESTRA_SERVER_*`
overrides, which are unreliable for basicAuth, [kestra#8711](https://github.com/kestra-io/kestra/issues/8711)):

- `kestra_postgres_password` → `KESTRA_DB_PASSWORD` → `datasources.postgres.password`.
- `kestra_basic_auth_password` → `KESTRA_BASIC_AUTH_PASSWORD` → `kestra.server.basicAuth.password`.
  ⭐ Kestra 1.x enforces a password policy: **≥8 chars, ≥1 uppercase, ≥1 digit**. A lowercase-only / hex
  value is silently rejected (the admin user is never created) and **every** request 401s — generate an
  alphanumeric password that includes an uppercase letter and a digit.
- `kestra_encryption_secret_key` → `KESTRA_ENCRYPTION_SECRETKEY` → `kestra.encryption.secret-key` (base64
  32, `openssl rand -base64 32`). Required for `SECRET`-typed flow in/outputs; the **must-keep companion**
  to any DB snapshot (rotating it orphans encrypted state). Flow tokens are added as `SECRET_<NAME>` on demand.

`kestra_nb_setup_key` → `KESTRA`'s sidecar mesh enrollment (`kestra-nb.env`).

## First boot

On the first `up`, Kestra connects to the empty Postgres, runs its migrations, and serves the UI behind
basic-auth at `https://kestra.manamesh.org`. `docker compose up -d` does not block on the JVM boot; nginx
may briefly 5xx until Kestra is listening (self-heals). Watch with `docker logs -f kestra-app`.

## Image pinning (ADR-0010)

All images pinned by digest. Kestra is `v1.3.25@sha256:2289a0cd…` — the default (all-plugins) image
(`-no-plugins` is the lean variant). Renovate bumps it forward; Kestra migrations are forward-only and run
automatically on a version bump. Postgres, nginx and the NetBird sidecar share the estate-wide pinned
digests.

## No backup — state is disposable (ADR-0041)

Unlike n8n, Kestra has **no Kopia source**. Flows are in git (`app/kestra-flows/`) and secrets in sops;
the DB holds only execution history + trigger watermarks. Disaster recovery is **redeploy + re-push**, not
restore (losing watermarks costs at worst a few duplicate/missed scheduled runs). Kestra is deliberately
absent from `modules/backup-jobs.nix` — which also avoids a nightly source that could trip the WAN-blip
dead-man's-switch.
