# 19. NetBird from nixpkgs-unstable via overlay, CLI-only

- Status: Accepted
- Date: 2026-06-07
- Deciders: Daniel

## Context

`nixos-25.11` ships NetBird **0.60.2**; upstream is ~**0.72**. That lag is too large for a security-critical, fast-moving mesh client (relay/ICE improvements, fixes). nixmain already runs unstable's netbird (0.71.4); a version split across the fleet risks subtle interop differences.

## Decision

Overlay **only** `netbird` (not `netbird-ui`) from a dedicated `nixpkgs-unstable` flake input — kept **independent** (no `follows`, so it tracks the real unstable channel) — applied to every host:

```nix
netbirdFromUnstable = _final: prev: {
  inherit (import nixpkgs-unstable { inherit (prev) system config; }) netbird;
};
```

Keep the stable NixOS `services.netbird` module; set **`services.netbird.ui.enable = false`** (CLI-only) in `modules/netbird-host.nix` — the stable module's GUI wrapper does a `--replace-fail` on a path that unstable `netbird-ui` doesn't ship, so building the UI fails. Headless hosts don't need it anyway.

## Consequences

- All hosts run a current netbird (**0.71.4**), matching nixmain.
- One extra flake input to track; `netbird` follows unstable's cadence — bumps arrive via `nix flake update` / Renovate on the lock and are reviewed like any change.
- Stable-module + unstable-package skew is possible, but the CLI/service surface is stable across these versions and is exercised by the Phase 2 gate; the one known breakage (ui wrapper) is handled.
- Upgrades are **state-compatible** — verified live: 0.60.2 → 0.71.4 reconnected with no re-enrollment (no setup key consumed), via a detached `switch-to-configuration test` (auto-reverts on power-cycle) then profile-set + `boot`.

## Alternatives considered

- **Stay on 25.11 netbird (0.60.2)** — rejected: too far behind upstream for the mesh's core client.
- **Track nixpkgs-unstable for the whole system** — rejected: unnecessary churn/risk across everything to get one fresh package.
- **Build netbird from source / its own flake** — rejected: an unstable overlay is simpler and cache-backed.
