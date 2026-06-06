# 8. GitOps / deploy: monorepo → self-hosted runner pull + autoUpgrade heartbeat

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-06 — host deploy is **pull-only** per ADR-0018 (`nixos-rebuild` every 5 min, 06:00–24:00 UTC, against a flake-checked `deploy` branch). The 5-min pull subsumes the runner→host push, so it is **dropped**: the runner builds images + applies Terraform + fast-forwards `deploy` after `nix flake check`, and **does not push or SSH to hosts** (no `hosts:22`, no deploy key).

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
