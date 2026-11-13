# 77. buildpi — the native aarch64 builder on the freed Pi 5

- Status: Accepted — decided by Daniel 2026-08-20 ([[githubpi-aarch64-builder]] Log:
  "Shape 2 in one go", full NixOS, own repo, rejected Raspberry-Pi-OS-permanent).
  **Retired 2026-11-13:** buildpi powered off once no Pi 5 was left, and its dispatch lane left
  msa2 ([[pi-consolidation]] #8; [0078](0078-pi-lane-prebuilt-systems.md)'s amendment of that date).
- Amended by: [0078](0078-pi-lane-prebuilt-systems.md) (2026-08-21) — buildpi's role
  widens from passive ssh-ng build target to the **Pi lane's orchestrator**: it clones,
  evals and builds every aarch64 host's system itself; msa2 pulls, roots and serves the
  result (signing unchanged). The dispatch lane this ADR built stays as the transport
  msa2 pulls over, and as the backstop path for derivation-level builds.
- Date: 2026-08-21
- Deciders: Daniel
- Amends: [0074](0074-aarch64-builder-and-cache.md) (decision 2's *"msa2 becomes the
  aarch64 builder, by binfmt emulation"* is demoted to backstop — the native box is the
  builder; decision 5's vendor-alignment hold on Pi rev moves releases once this box
  proves the perturbed chain end-to-end), [0060](0060-estate-nix-build-cache.md)
  (`nixcache-build`'s aarch64 targets move to the native lane; **msa2 stays the sole
  signer** — buildpi signs nothing)
- Anchors: [0062](0062-wallpi-wall-display-host.md) (the Pi-5 vendor-kernel + NVMe mold
  this ports, and the commissioning lane), [0076](0076-watch-tower-watchpi.md) (the
  imperative-box exception this must not re-open),
  [0070](0070-self-hosted-forge-for-architecture-repos.md) §4 (standalone repo on the
  forge), [0013](0013-access-control-model.md) (the msa2 -> buildpi:22 grant's shape)

## Context

ADR-0074 made msa2 the aarch64 builder by binfmt emulation and immediately narrowed it:
emulated builds run test suites under qemu-user, which is not a faithful CPU, so msa2
builds **derivations, never toplevels** — and the perturbed Rust chain (jemalloc 16K
pages re-derives rustc and dependents at every vendor rev) stayed effectively
unbuildable in-estate. Decision 5's guard therefore **holds the Pis at vendor-aligned
revs**: the update press may only move wallpi/forgepi to revs the vendor cachix has
built. The named exit was always a native builder.

The hardware freed itself: ADR-0076 moved the watch-tower off `githubpi` (Pi 5, 8 GB,
NVMe HAT) onto watchpi. The retire landed 2026-08-20 (manamesh !301); the box is off,
intact, and wanted for exactly this.

**Shape decision (Daniel, 2026-08-20).** Raspberry-Pi-OS-permanent ("the builder is just
nix-on-any-Linux") was considered and rejected: apt is an out-of-band update lane, and
ADR-0076 just retired the estate's last deliberately imperative box. The builder is a
full NixOS host in the estate mold — standalone repo `architecture/buildpi` on the
forge, vendor `nixos-raspberrypi` kernel, NVMe root, self-update with the
substitute-only gate, health-publisher row, reaper slot. RPi-OS-on-SD survives only as
the commissioning waypoint (the ADR-0062 lane: boot SD, build the image natively on the
box, `dd` to NVMe).

## Decision

1. **The ex-githubpi Pi 5 enrolls fresh as peer `buildpi`** — host-class
   (`host_buildpi` + `hosts`), standalone repo `architecture/buildpi`, the
   wallpi/forgepi mold. The old `GitHubPi` peer record is deleted at enrollment.
2. **msa2 dispatches aarch64 builds to it over ssh-ng** (`nix.buildMachines`): a new
   `srv_acc_buildpi_ssh_tcp` policy grants `host_msa2 -> host_buildpi:22`, bounded on
   buildpi by a dedicated non-wheel build user. The build *product* still flows through
   msa2: **msa2 remains the only cache signer and harmonia the only server (ADR-0060
   unchanged)** — buildpi holds no signing key, and nothing substitutes from buildpi
   directly.
3. **buildpi builds toplevels and test suites natively** — the two things ADR-0074
   forbade under emulation. Its first proof burden is the perturbed Rust chain at a
   current vendor-unaligned rev.
4. **msa2's binfmt lane is demoted to backstop, not retired.** The emulation machinery
   stays configured but stops being any target's primary lane; it covers builder
   downtime. A capability kept as backstop keeps its failure signal: `nixcache-build`
   records WHICH lane built each target.
5. **ADR-0074 decision 5 (the alignment hold) releases only on proof**, not on
   enrollment: the press may move Pi revs freely once a vendor-unaligned rev has been
   built by buildpi, published by harmonia, and substituted by a Pi gate. Until that
   run exists, the hold stands.
   *RELEASED 2026-08-22 03:04Z: wallpi landed nixpkgs 5880666 — the rev the probe
   held on — via the ADR-0078 lane (buildpi built, harmonia served, wallpi
   substituted and switched). The probe machinery was deleted the same night with
   the last Pi cutover.*
6. **buildpi consumes `srv_acc_nixcache` and `srv_acc_forge`** (both peers-managed,
   post-enrollment MR): harmonia substitution for its own converge glue, forge pull for
   self-update. Its own vendor bootstrap substitutes `nixos-raspberrypi.cachix.org` at
   an aligned rev — after bootstrap the box can rebuild its own perturbed chain, closing
   the loop the vendor cache previously closed.

## Consequences

- The estate can move Pi revs without waiting for the vendor's lock to catch up — the
  press's alignment check becomes a fast-path, not a veto (release per decision 5's
  proof, [[update-one-press]]).
- Hours-long rustc builds now live on a box whose only job is building: a wedged or
  thermally-throttled builder reds its own health row and delays cache warmth, nothing
  else. The failure channel (watchpi) and the build load never share hardware again —
  the [[githubpi-aarch64-builder]] opening constraint.
- One more self-updating NixOS Pi: the fleet's converge cost grows by one
  substitute-only gate, and buildpi's own updates ride the same press as every Pi repo.
- 26.05 → 26.11 release-branch changes still wait for nvmd/vendor branch availability
  (ADR-0074's rule returns in full force there); the builder shortens every wait inside
  a branch, not the branch jump itself.
