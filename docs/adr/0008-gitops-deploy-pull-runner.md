# 8. GitOps / deploy: monorepo → self-hosted runner pull + autoUpgrade heartbeat

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-06 — host deploy is **pull-only** per ADR-0018 (`nixos-rebuild` every 5 min, 06:00–24:00 UTC, against a flake-checked `deploy` branch). The 5-min pull subsumes the runner→host push, so it is **dropped**: the runner builds images + applies Terraform + fast-forwards `deploy` after `nix flake check`, and **does not push or SSH to hosts** (no `hosts:22`, no deploy key).
- Amended: 2026-08-09 — the pull is **event-triggered, still pull-only** (`modules/deploy-poke.nix`). A `deploy`-push webhook on the forge publishes to a mesh-only ntfy topic; each host holds a long-lived `ntfy subscribe` and starts its own pull unit on arrival. **Nothing about the pull model changes**: hosts remain outbound-only with no inbound port and nothing listening, and FF-only verify → build → health-check → auto-rollback are untouched. A subscription is not an inbound path — the host dials out to listen exactly as it dials out to fetch — so the "no inbound deploy path" property this ADR exists to protect is intact. The **poke carries zero capability**: its content is never read, so the worst a publisher can do is cause an early pull of a branch that still has to fast-forward and still has to pass the same health checks (the topic is unauthenticated by design; the mesh policy is the gate). The timer survives as the **fallback, relaxed 5 → 30 min** (Daniel, 2026-08-09) and still excludes 03:00–06:00 UTC — **the poke honours that window too**, or it would have silently repealed it. Only the estate forge can now make a merge converge in seconds; GitHub never could, which is why this waited for ADR-0070.
- Amended: 2026-08-12 — the poke shape gained a **second lane, not a second deploy path** ([[hub-ci-poke]]): pipeline/job webhooks on both GitLab instances publish to mesh-only `manamesh-ci-poke`, and msa2's subscription starts the `ci-stats` collector (debounced ~5s, `hosts/msa2/ci-stats.nix`) with `OnSuccess=` chaining the hoststats relay — a pipeline state change reaches the wall in seconds, and the 60s collector timer stays the fallback. Same zero-capability posture: content never read, topic unauthenticated, the mesh policy the gate. Deliberately **no quiet-hours guard** on this lane: the collector's `ExecCondition` demand gate already turns a nobody-watching poke into a clean skip, and a refresh is a handful of conditional reads, not a rebuild — there is no backup window to protect. The pull loop is untouched.

- Amended: 2026-08-13 — the apply gained a **pre-switch hook**, and with it a third outcome ([[gitlab-pod-lane]] PR 3, `manamesh.deployPull.preSwitchHook`). The loop's safety layers all assume a switch is *reversible*: build-then-activate is atomic, activation failure rolls back, an unhealthy host rolls back. A **data migration is not reversible** — the old generation's pod would come back to a new schema — so a change that opens that door has to be proven *before* it opens. The hook runs after the build and image pre-pull, before any `boot`/`switch`, and answers three ways instead of two: **proceed**, **refuse** (quarantine, as any failed apply), or **defer** — do not switch, do not quarantine, retry on the next tick, and report a **named red** `deploy_<host>` (`preflight-deferred-<reason>`) meanwhile. Defer exists because the estate's compute host must be able to say "not yet" (migrations still draining, a pod mid-restart, a backup that failed) without pausing every deploy on the box until a human arrives; it is bounded by the hook (msa2 quarantines on the third deferral of the same sha). What does **not** change: hosts are still pull-only, the hook is host-local with no inbound path, and it can only ever *withhold* a switch — never perform one. msa2 is the only host with a door today (gitlab-ee); nas and kopia leave the hook null.
- Amended: 2026-09-10 — **every account ssh can log into lingers**, asserted at build ([[deploy-switch-session-race]], `modules/deploy-pull.nix`). The live switch runs user activation for every user logind lists and fails with status 4 when one's manager is being torn down. Without linger every ssh login starts and stops a manager, so each login is a window, and the loop's rollback-then-quarantine turned two harmless landings into stalls (kopia 2026-08-23; msa2 2026-09-06, two hours with no deploys estate-wide). Linger removes the window at its cause. Retrying a status-4 switch instead of quarantining it was rejected: switch-to-configuration uses the same code for failed units, so the retry would also retry real breakage.

## Context

Everything is driven by pushing the monorepo. Two distinct things deploy: NixOS host configuration (behind the mesh, no public inbound) and NetBird configuration (NetBird's cloud API, reachable from anywhere). We want push-to-deploy immediacy without opening an inbound deploy path on the hosts.

## Decision

- **Hosts pull; NetBird is applied by a runner.** A **self-hosted CI runner that is a mesh peer** receives jobs **outbound** from the forge on merge to `main`, then (a) triggers each host to `nixos-rebuild switch --flake .#<host>` — run locally per-host, or driven over the mesh via SSH (`deploy-rs`/`colmena`) — and (b) runs `terraform apply` against NetBird's API. **No inbound deploy port** is ever opened on a host.
- **`system.autoUpgrade` heartbeat.** Each host also pulls and rebuilds on a timer, as a self-healing fallback that catches missed pushes and applies merged updates if the runner was down.
- **Ad-hoc:** a manual `deploy-rs`/`colmena` push from the admin workstation (on the mesh) when immediacy is wanted by hand.
- **Terraform state stays in-house** (a mesh-internal backend), so neither config nor state leaves our hardware.

## Consequences

- Push-to-deploy immediacy with **zero inbound** on the hosts and no deploy credentials on an internet-facing surface.
- The split matches reachability: the only thing applied from CI to "the cloud" is NetBird (its cloud API); the mesh-internal hosts pull/apply themselves.
- The same runner can later host GitLab runners.
- Requires operating a self-hosted runner as a mesh peer (a small always-on component). Accepted.
- Convergence is eventual on the timer path and immediate on the runner path; the timer is the floor, the runner is the fast path.

## Alternatives considered

- **CI pushes directly to hosts** — needs CI to reach the mesh and hold deploy creds; rejected for the inbound/credential surface.
- **Pure pull on a timer only** — simplest, but no fast path; the hybrid keeps the timer as a fallback and adds the runner for immediacy.
