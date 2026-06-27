# 41. Kestra: declarative workflow orchestration on the mesh

- Status: Accepted
- Date: 2026-06-27
- Deciders: Daniel

## Context

`n8n` (Phase 6/8) went live but was never configured, and its model runs against the estate grain:
workflows are built in a GUI and live as mutable Postgres state, never in git. That model already cost a
data-loss event — the old Manahelm n8n's 23 workflows / 17 credentials were unrecoverable because their
definitions and encryption key lived outside git/sops. Daniel wants the opposite: automation whose source
of truth is the repo.

The deciding requirement is **safe task execution**. A workflow engine must run arbitrary scripts; the two
obvious ways are both unacceptable here:

- Kestra's in-process (`Process`) runner executes scripts *inside* the engine — they would see its
  filesystem and every injected `SECRET_`. No isolation.
- The usual Docker task runner mounts the host's docker socket — a task breakout is root on msa2.

The estate already answered the analogous problem for GitLab CI (ADR-0017): a trusted agent holds the
capability, untrusted code runs in unprivileged, socket-free, rootless containers; ADR-0017 names the
deferred next tier as "a dedicated rootless dockerd for the executor." This ADR cashes that — and a
2026-06-27 spike on msa2 found a posture *stronger* than dockerd: a fully NON-privileged rootless-podman
daemon (dind needed `--privileged`; podman as the `podman` user needs neither `--privileged` nor
`SYS_ADMIN`).

n8n's removal is handled separately (Daniel, in parallel); this ADR adds Kestra greenfield alongside it
(fresh mesh identity + DNS, not reusing n8n's).

## Decision

**Kestra OSS `server standalone`** as an H2S pod (`app/kestra/`: sidecar + Postgres + app + nginx + a
rootless-podman execution sidecar), live at `kestra.manamesh.org`. Key choices:

- **Postgres, not H2.** In standalone/JDBC mode Kestra uses the database as both repository AND queue —
  write-heavy, and it must survive the unclean restarts this estate sees (deploy switches, WAN blips). H2
  is dev-only.
- **Mesh-only, Daniel's devices ONLY** (`acc_kestra -> scar_kestra:443`, acc_baseline posture): nixmain,
  daniel-pixel6, nixsurfer. The acc_vault posture (it holds his automation + secret references), NEVER
  friend-facing. App basic-auth is defense-in-depth behind the mesh. Webhook triggers are **mesh-internal
  only** — never exposed publicly; external events are landed via an on-mesh service or a polling trigger.
- **GitOps, flows pushed on deploy.** Flow YAML lives in `app/kestra-flows/` — a *separate* Nix store path
  from the pod (the `manamesh.pods` `restartTriggers=[src]` would otherwise bounce the whole stack on
  every flow edit). A systemd oneshot upserts them into the running Kestra over loopback
  (`kestra flow namespace update … --user …`; prune-by-default => git is the source of truth, the UI is
  read-only/dev). It retries until the API answers and stays OUT of the deploy health gate (a sync hiccup
  must not quarantine a good generation). A CI `flow validate` job rejects bad flows at PR time.
- **Execution sandbox = rootless Podman, NON-privileged** (spike-proven 2026-06-27). A podman sidecar
  (`quay.io/podman/stable`, `--user podman`, `--security-opt seccomp=unconfined`, `--device /dev/fuse`
  (+`/dev/net/tun`) — the buildkit-rootless posture, NO `--privileged`, NO `SYS_ADMIN`) serves a
  Docker-compat API socket on a shared volume. Kestra's Docker task runner dispatches each script task to
  a fresh, pinned, auto-removed, cpu/memory-capped, no-egress-by-default container. Proven: task-root maps
  to an unprivileged host uid (never root) AND the daemon itself is unprivileged — so a compromise of
  *either* the task or the exec daemon is not msa2 root. This is strictly stronger than ADR-0017's
  socket-holding agent. Native plugin tasks (HTTP/notify/templating) need no runner at all and are the
  common case. No host change required (msa2 already has unprivileged userns, cgroup-v2, `/dev/fuse`, the
  `reaper` subuid range).
- **Secrets in sops, never Kestra's KV store** (`kestra_nb_setup_key`, `kestra_postgres_password`,
  `kestra_basic_auth_password`, `kestra_encryption_secret_key`). Flow-referenced tokens render as
  `SECRET_<NAME>` env on demand; non-secret config rides in `KESTRA_CONFIGURATION`.
- **Disposable state => NO Kopia backup.** Flows are in git and secrets in sops; the DB holds only
  execution history + trigger watermarks. DR is redeploy + re-push, not restore — so Kestra is
  deliberately absent from `modules/backup-jobs.nix` (which also avoids a nightly source that could trip
  the WAN-blip dead-man's-switch). Losing watermarks on a rebuild costs at worst a few duplicate/missed
  scheduled runs.
- **Rollout** via the reusable 3-gated-cycle (tofu identity -> nix pod -> tofu DNS), with execution staged
  after the control plane so the platform can go live independently of the sandbox.

## Consequences

- Automation moves in-house and declarative: flows reviewed by PR, reconstructable from git + sops; the
  one non-declarative wart (n8n) is retired (parallel).
- Task execution is **more** isolated than the estate's existing CI: both the broker (exec daemon) and the
  workload (tasks) run unprivileged, unlike ADR-0017's root-equivalent runner agent.
- DB loss is non-fatal (no backup); the trade is lost execution history + a few catch-up runs after a
  rebuild.
- The exec daemon maps task-root onto `reaper` (uid 1000) by default; a dedicated `kestra-exec` host
  uid+subuid range (so a breakout owns nothing) is an optional hardening, deferred to the execution
  increment.
- Webhook triggers cannot serve public events (mesh-internal only) — accepted for zero public ingress.
- Per-flow outbound mesh grants (matrix/nextcloud/gitlab) are added on demand, not up front; an `@kestra`
  Matrix bot is minted only when a flow first needs it.
