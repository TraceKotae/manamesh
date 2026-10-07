# 19. NetBird from nixpkgs-unstable via overlay, CLI-only

- Status: Accepted — **amended 2026-08-26 (Daniel): the overlay also carries `claude-code`**
  ([[service-shape-migrate-claude-usage]]). Same reasoning, second package: at one and the
  same lockfile nixos-26.05 shipped claude-code 2.1.223 while unstable shipped 2.1.238 and
  npm 2.1.241 — a stable channel is too far behind for a tool that moves daily, and the
  three Claude-CLI services (claude-usage now; claude and obsidianai when they follow
  onto the lane-1 mold) need the current CLI. The overlay stays by-name: two packages,
  never the channel. `claude-code` is unfree; `hosts/msa2/configuration.nix` allows
  exactly that name (the first unfree package in any host closure — the same binary the
  docker pod installed from npm, so only the eval gate is new).
  **Amended 2026-10-07 (Daniel): a library crosses as a recipe, never as a built package**
  — the amendment at the end ([[whisper-decoder-release-set]]).
- Date: 2026-06-07
- Deciders: Daniel

## Context

`nixos-25.11` ships NetBird **0.60.2**; upstream is ~**0.72**. That lag is too large for a security-critical, fast-moving mesh client (relay/ICE improvements, fixes). nixmain already runs unstable's netbird (0.71.4); a version split across the fleet risks subtle interop differences.

## Decision

Overlay **only** `netbird` (not `netbird-ui`) from a dedicated `nixpkgs-unstable` flake input — kept **independent** (no `follows`, so it tracks the real unstable channel) — applied to every host:

```nix
fromUnstable = _final: prev: {
  inherit (import nixpkgs-unstable { inherit (prev) system config; }) netbird claude-code;
};
```

(`claude-code` joined 2026-08-26 — see Status. `config` is inherited from the host's
`nixpkgs.config`, so the host's `allowUnfreePredicate` governs this import too.)

Keep the stable NixOS `services.netbird` module; set **`services.netbird.ui.enable = false`** (CLI-only) in `modules/netbird-host.nix` — the stable module's GUI wrapper does a `--replace-fail` on a path that unstable `netbird-ui` doesn't ship, so building the UI fails. Headless hosts don't need it anyway.

## Consequences

- All hosts run a current netbird (**0.71.4**), matching nixmain.
- One extra flake input to track; `netbird` (and since 2026-08-26 `claude-code`) follow unstable's cadence — bumps arrive via the press's `nix flake update` on the lock (ADR-0073; Renovate retired) and are reviewed like any change.
- Stable-module + unstable-package skew is possible, but the CLI/service surface is stable across these versions and is exercised by the Phase 2 gate; the one known breakage (ui wrapper) is handled.
- Upgrades are **state-compatible** — verified live: 0.60.2 → 0.71.4 reconnected with no re-enrollment (no setup key consumed), via a detached `switch-to-configuration test` (auto-reverts on power-cycle) then profile-set + `boot`.

## Alternatives considered

- **Stay on 25.11 netbird (0.60.2)** — rejected: too far behind upstream for the mesh's core client.
- **Track nixpkgs-unstable for the whole system** — rejected: unnecessary churn/risk across everything to get one fresh package.
- **Build netbird from source / its own flake** — rejected: an unstable overlay is simpler and cache-backed.

## Amendment (2026-10-07): a library crosses as a recipe, never as a built package ([[whisper-decoder-release-set]])

The overlay hands two kinds of thing from unstable to the release's package set, and until
this day it handed both the same way. A **program** — `netbird`, `claude-code`, `ntfy-sh` —
is taken built: it runs as its own process and brings its own libc, so nothing of the
release's links it. A **library** is loaded into a process the release built, and a library
built in another package set is built against that set's glibc.

`ctranslate2` (ADR-0084) is a library: the release's python binding loads it. It was taken
built — `unstable.ctranslate2.override { … }` — and that held from 2026-09-09 only because
both sets shipped glibc 2.42. Measured 2026-10-07: unstable `7dd199b0` ships glibc 2.44 and
gcc 16.2.0, the release `2efa67fd` glibc 2.42 and gcc 15.3.0. The binding's import check
failed with `GLIBC_2.43' not found (required by …/libctranslate2.so.4)`, and the press of
17:20Z stopped red at its gate with nothing touched.

**Decision (Daniel, 2026-10-07: *"A it is"*).** A library takes unstable's **recipe** and is
built here:

```nix
ctranslate2 = prev.callPackage "${nixpkgs-unstable}/pkgs/by-name/ct/ctranslate2/package.nix" { … };
```

Its version and its options are unstable's; its compiler, its glibc and its dependencies —
ROCm among them — are the release's. "By name, never the channel" stands: one more name,
taken as an expression instead of as a build.

Weighed and not taken: the whole whisper python environment from unstable — sound, since
one set then builds everything in the process, but it moves whisper to python 3.14, fastapi
0.141 and a decoder compiled by gcc 16 in one step, and it answers [[apps-from-unstable]]'s
question for one service ahead of that session; and holding the unstable input back for one
press — the fix would still be owed before the next.

Consequences. The decoder stops moving with unstable's toolchain: it moves when the recipe
does, or the release's own dependencies. The ROCm closure it brings — 2.6 GiB to fetch — is
therefore no longer downloaded again at every toolchain merge in unstable. ROCm is 7.2.3 in
both sets on this day, so the version the card runs did not change with the decision. The
failure signals are the gate's, each a red with nothing touched: the binding's import
check, and an evaluation or compile error by name when unstable's recipe asks for something
the release does not have. No check walks the overlay for a library taken built; the rule
is written at the overlay in `flake.nix`, where the next name is added.
