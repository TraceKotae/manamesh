---
consumes: [matrix, tts, gitlab, jellyfin, ntfy]
---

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

Script tasks (`io.kestra.plugin.scripts.*`) run in the **`exec`** sidecar — **NON-privileged rootless
Podman** (recipe spike-proven 2026-06-27) — not the worker JVM. `KESTRA_CONFIGURATION`'s
`plugins.defaults` makes the **Docker task runner** the default for script tasks via a **single
prefix-matched entry** — `type: io.kestra.plugin.scripts`, which Kestra applies to *every* `scripts.*` task
type (`shell.Script`, `shell.Commands`, `python.*`, `node.*`, …) so none slips through — pointed (via the
runner's `host` property) at the sidecar's Docker-compat API socket, so each task becomes a fresh, pinned,
auto-removed, **`--network none`** container. Native plugin tasks (HTTP/log/notify/…) need no runner and are the common
case. **No host docker socket, ever.**

> ⭐ **Prefix matching matters.** An earlier build enumerated only `python.Script` / `python.Commands` /
> `shell.Commands` and **missed `shell.Script`** — the UI's "Hello World" blueprint — which then fell
> through to the unconfigured Docker default (`unix:///dind/docker.sock`) and failed. The prefix form
> can't have that gap (proven live on a `shell.Script` task 2026-06-28). `forced` is left false: flow
> authors are trusted (Daniel / git-reviewed `manamesh` namespace), the sandbox guards against untrusted
> script *payloads*, and a flow that needs egress can override `networkMode` per-task.

The defence in depth:

- **Dedicated unprivileged identity.** The daemon runs as **uid 1100 (`kestra-exec`)** — a host user that
  owns *nothing else* on msa2 (`hosts/msa2/services.nix`). A task container's root (uid 0) maps to **host
  uid 1100**, never to root or to uid 1000, which owns other services' `0700` creds (the number the
  `reaper` login had until 2026-11-14). The daemon itself is unprivileged too — so a breakout of *either* the task or the daemon is not
  msa2 root (stronger than ADR-0017's socket-holding CI runner). The image only ships its own `podman`
  user, so `kestra-exec`'s passwd/group/subuid/subgid are injected (`config/exec/*`).
- **Non-privileged, but nested.** No `--privileged`, no `SYS_ADMIN`. `seccomp=unconfined` +
  `systempaths=unconfined` + `/dev/fuse` are only what the *nested* daemon needs to build user namespaces
  and mount a fresh procfs; the **task** containers it launches still get podman's default seccomp profile
  and capability set (`config/exec/containers.conf` clears the per-netns default sysctls a nested daemon
  can't write, and sets `log_driver = k8s-file` so Kestra's log-follow doesn't hang on podman's journald
  default, which the Docker-compat `/logs?follow` endpoint refuses to serve).
- **Off the mesh.** `exec` joins its own bridge, never the mesh netns; task containers get no network at
  all unless a flow overrides `networkMode` (which is what the bridge is still for — public egress, never
  the mesh). Since 2026-09-04 the sandbox **pulls nothing**: its one task image is loaded from the store
  (below), so the pull path that bridge once existed for is unused — whether to close it is a separate
  question nobody has needed to ask yet. The API socket is a unix socket on a shared host dir
  (`/var/lib/kestra/run`), group-gated to `kestra-exec` — kestra-app reaches it via `group_add: 1100`,
  nothing else can. **msa2's root can drive that socket with the plain `docker` CLI** (`docker -H
  unix://…/podman.sock`), which is exactly how the task image gets in.
- **Resource bound.** Per-task cgroup limits need delegation a nested rootless daemon lacks, so the whole
  `exec` container is capped (`mem_limit`) to bound total task memory (per-task limits = follow-up).

Two flows in `app/kestra-flows/` keep this honest: **`exec-smoke`** proves a script runs in the sandbox,
and **`exec-isolation-probe`** (same shape as the retired Actions runner-probe) exits non-zero if a task can reach the network,
Kestra's secret env, or the podman socket — so a green run is the isolation property holding. The breakout
uid → host 1100 is asserted host-side (a container only ever sees itself as uid 0).

## Matrix messaging (ADR-0041)

Flows can post to estate Matrix rooms as the **`@kestra`** bot — a **non-admin** Synapse service account
(`hosts/msa2/matrix-users.nix`, the obsidianai pattern; the retired n8n bot's successor). The token is the
Kestra secret **`MATRIX_TOKEN`** (sops `kestra_matrix_access_token`, base64, surfaced as the
`SECRET_MATRIX_TOKEN` env), minted out-of-band via the Synapse admin API — never in flow source or logs.

A flow reaches Synapse with a native **`io.kestra.plugin.core.http.Request`** task, which runs in the
**worker JVM** (the sidecar netns) and egresses over the mesh via the `srv_acc_matrix -> scar_matrix:443`
grant — **not** the `--network none` exec sandbox (that is only for script tasks). The wildcard is a real
Let's Encrypt cert (Cloudflare DNS-01), so plain `https://matrix.manamesh.org` verifies with no extra CA
config in the pod.

Reusable building block: **`app/kestra-flows/matrix-notify.yaml`** (`room` + `text` inputs; it `join`s then
sends). `room` **defaults to the estate Kestra notifications room** (`@kestra` already a member), so a
notification is just `text` — directly or as a subflow. To post in a different room, override `room` and
**invite `@kestra:matrix.manamesh.org`** there once (Matrix requires membership; the idempotent `join`
accepts the invite).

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

## Images (ADR-0075; lane 2 per ADR-0080)

All five members run store artifacts the pod unit `docker load`s: the shared estate recipes (sidecar,
postgres, nginx) plus two per-service `pullImage` recipes — **`image.nix`** (the engine,
`kestra/kestra` all-plugins; `-no-plugins` is the lean variant upstream) and **`exec-image.nix`**
(the podman sandbox — whose version is readable in the ref for the first time, via its OCI label).

**A sixth image runs inside the fifth: `task-images.nix`** — the image every *script task* executes in
(`localhost/kestra-task:exec`), and the one image here that is a nix BUILD rather than a vendor pin.
It is not a pod member, so the pod's loader never sees it: `manamesh-kestra-task-images.service`
(`hosts/msa2/kestra-task-images.nix`) streams it into the sandbox's own podman over the compat socket
at every converge — the `ci-images.nix` mold at a different socket. **Why it exists:** Kestra's Docker
task runner cannot PULL a `tag@digest` reference (docker-java sends `…@sha256:latest`), measured
2026-09-04 when the press moved the flows' python digest and every script task died; before that, the
digests worked only because the sandbox happened to hold them. Now the flows name a fixed tag
(`# loaded:`), the store owns the bytes, the version rides `flake.lock` on every press, and nothing
pulls. The unit's verdicts, and what reds when: its own header, plus `services_exec-heartbeat` — a
script task every 10 minutes behind a 25-minute dead-man, which is also this loader's consumer-side
signal and the press's `landingBar` for kestra.

**The engine pin has one source: `image.nix`.** Compose interpolates `${KESTRA_IMAGE}`, and the
flows-sync CLI (`hosts/msa2/services.nix`) derives its `docker run` ref from the same import — that
pairing cannot skew. The one deliberate **copy** is `ci/forge-gate.yml`'s kestra-validate job image
(the runner must pull from the registry, so it cannot read the store); the declared-pin lint and the
job's own first step both hold it to the recipe. A bump therefore moves **two files** — `image.nix`
and the gate job line — in one MR.

**What the press does with it** ([[press-recipe-versions]] parts 1 and 2, 2026-09-03): the sandbox
recipe moves on every run by quay's `latest`. **The engine is HELD on v1.3.37 and moved by hand since
2026-09-13**, until [[kestra-2-migration]] (Daniel's call; ADR-0065's 2026-09-13 amendment): the first
press after Kestra 2.0 shipped proposed v2.0.1, and 2.0's CLI has no `flow validate`, so the gate job
validated nothing — and the flow sync below runs the 1.3-deprecated `flow namespace update`, non-fatally.
Until that hold, the engine moved by its version tags with the gate job's copy in the same commit
(`lockstep`), majors included (Daniel, 2026-09-03), and point 6 waited for a green
`services_exec-heartbeat` stamped after the pods came up (`landingBar`), because Kestra migrations are
forward-only and run automatically on a version bump. The migration restores both.

## No backup — state is disposable (ADR-0041)

Unlike n8n, Kestra has **no Kopia source**. Flows are in git (`app/kestra-flows/`) and secrets in sops;
the DB holds only execution history + trigger watermarks. Disaster recovery is **redeploy + re-push**, not
restore (losing watermarks costs at worst a few duplicate/missed scheduled runs). Kestra is deliberately
absent from `modules/backup-jobs.nix` — which also avoids a nightly source that could trip the WAN-blip
dead-man's-switch.

<!-- graph:begin -->
## Estate graph

- Consumed by: [gitlab](../gitlab/README.md), [nextcloud](../nextcloud/README.md), [ytqueue](../ytqueue/README.md)
- Components: [kestra-flows](../kestra-flows/README.md), [taskmesh](../taskmesh/README.md)
<!-- graph:end -->
