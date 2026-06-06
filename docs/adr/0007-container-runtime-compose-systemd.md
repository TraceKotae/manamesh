# 7. Container runtime: plain compose run by a NixOS systemd module

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-06 — restarts are stack-level, never per-container

## Context

All hosts run NixOS declaratively; all services are dockerized. The repo convention is a self-contained `app/<svc>/` folder holding *everything* for a service, and the guiding values are "simple for the admin," "no scaffolding," and "prefer artifacts we can actually test." We must choose how NixOS runs the containers.

## Decision

Each service's `app/<svc>/compose.yaml` is the **real, runnable source of truth** — `docker compose up` works standalone for testing. A small reusable NixOS module (`modules/service-pod.nix`) runs that compose file as a **systemd unit**, wiring in the bind-mounts (NAS data, the wildcard cert), the NetBird sidecar, startup ordering, and restart policy. Each host enables the services it runs with a one-line entry.

## Consequences

- The compose file is portable and **directly testable in isolation** — matching "test its function" and "no scaffolding" (no code-generation step).
- Each service folder is self-contained; the host config stays a thin list of "what runs here."
- Lifecycle, dependencies, and mounts remain declarative and managed by systemd/NixOS.
- Nix doesn't introspect the compose contents (no Nix-level type-checking of the compose). Accepted — the trade is simplicity and testability.
- Pod startup ordering (sidecar before app) needs care; the module encodes it once.
- The unit manages the **whole compose stack** as one unit; lifecycle actions (including restarts) are **stack-level, never a single container** — the shared netns (ADR-0003) makes per-container restarts unsafe.

## Alternatives considered

- **compose2nix** (generate NixOS services from compose) — keeps compose authoring but adds a codegen step; rejected to avoid scaffolding now, reconsider if Nix-native lifecycle control is wanted.
- **arion** (compose written in Nix) — most "pure Nix," but the folder would hold a Nix file instead of a portable `compose.yaml`; rejected against the folder/testability convention.
- **`virtualisation.oci-containers`** — native but expresses containers in Nix, not compose; same departure as arion.
