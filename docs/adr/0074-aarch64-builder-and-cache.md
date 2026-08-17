# 74. aarch64 hosts: what a builder and a cache actually buy

- Status: Accepted — decided by Daniel across the 2026-08-17 design session, against
  measurements taken in that session rather than recalled.
- Date: 2026-08-17
- Deciders: Daniel
- Amends: [0060](0060-estate-nix-build-cache.md) (the cache gains aarch64 consumers, and
  its purpose is narrowed: it serves what nobody else has),
  [0062](0062-wallpi-wall-display-host.md) (the *"NEVER `follows`-override its nixpkgs"*
  rule and *"wallpi consumes no estate cache"*),
  [0070](0070-self-hosted-forge-for-architecture-repos.md) §6 (*"msa2 is x86_64 and cannot
  build an aarch64 toplevel"*)
- Anchors: [0013](0013-access-control-model.md) (who may reach :5000),
  [0020](0020-gitops-engine-decoupled-deploy-path.md) (no part of the loop depends on a box
  it deploys), [0073](0073-service-shapes-nix-native.md) (rule 11's pre-touch build proof,
  and *"one nixpkgs revision across every repo"*)

## Context

The estate has two aarch64 NixOS hosts — `wallpi` (Pi 5, 4 GB) and `forgepi` (Pi 5, 8 GB) —
and no way to build for them. The standing intent was to fix that with a builder and a
cache. This ADR exists because working out *what those would buy* took four rounds of being
wrong, and the reasoning is worth more than the conclusion.

**Three jobs get conflated.** Serving (paths arrive over the mesh instead of the WAN),
producing (paths exist that no cache has), and proving (a closure is realisable before the
estate commits — ADR-0073 rule 11). They have different answers.

### What was measured (2026-08-17, live repos and caches)

A frontier walk over each host's toplevel derivation graph, classifying every needed path by
who can serve it:

| | forgepi | wallpi |
|---|---|---|
| derivations in graph | 3 065 | 4 708 |
| fetch — `cache.nixos.org` | 474 (2.36 GB) | 485 (2.25 GB) |
| fetch — `nixos-raspberrypi.cachix.org` | **18** (0.31 GB) | **18** (0.31 GB) |
| built locally on the Pi | 182 | 145 |

- **The vendor Cachix's entire contribution is 18 store paths / 0.31 GB**, the same 18 for
  both hosts. Dropping it costs **+30 derivations**, and they are toolchain-class: `rustc`,
  `cargo`, `clippy`, `cargo-auditable` and their bootstraps, `mdbook`, `git`, `bind`,
  `jemalloc`, plus `linux_rpi-bcm2712`, the `raspberrypi-*` firmware, `nixos-init`, `nsncd`,
  `switch-to-configuration`, `make-initrd-ng`.
- **The cause is `modules/raspberry-pi-5/page-size-16k.nix`**, which applies
  `jemalloc.override { pageSizeKiB = 16 }` because the Pi 5 kernel runs 16K pages. **rustc
  links jemalloc**, so the Rust toolchain re-derives and everything nixpkgs builds *in* Rust
  follows. It is correct, so it is not removable — only payable.
- **The perturbed subgraph is invariant across nixpkgs revisions.** `linux_rpi-bcm2712`,
  `nsncd`, `switch-to-configuration` and `nixos-init` are **hash-identical** at the vendor's
  lock (2026-07-04), the estate's lock (2026-08-14) and the channel HEAD (2026-08-17), and
  the vendor cache serves all three. It depends on the vendor's pinned kernel source and the
  stdenv, and a stable release branch does not move its toolchain.
- **Hydra serves the rest, including everything that moves.** chromium 150 → 151, mesa,
  ffmpeg, openssl and curl all changed during this branch's life and every new version is
  already built for aarch64. `nixos-26.05` is a *channel* branch: it advances only after the
  jobset builds, so a channel rev arrives with binaries by construction.

### What that kills

- **Speed.** The mesh peers that matter are relayed, so msa2 is not closer to a Pi than a
  CDN is. Routing a Hydra-served path through the estate is a loss, not a win.
- **Trust, for mirrored paths.** A substitution verifies a *signature*, never that the bytes
  match the derivation — nix cannot check that. So a trusted cache key means *whoever can
  sign under it may define the content of any store path*. msa2 fetching vendor bytes and
  re-signing them with its own key changes the signature, not who chose the bytes.
- **"The Pis stop compiling."** ADR-0062 already measured this: a changed-rev tick is ~11 s
  of eval, and the local glue budget is 200 *because* "a full lock bump legitimately runs
  100–300". Local glue is normal and cheap.

### What survives — the ceiling

`wallpi`'s own kiosk module shows the estate bending around the missing builder twice:

- `modules/kiosk.nix:46` imports the whole kiosk userland from a **clean** nixpkgs, because
  the vendor's global overlay produced hashes that *"exist in NO binary cache (verified
  2026-08-01: overlaid hashes 404 on both cache.nixos.org and the project Cachix)"*.
- `modules/kiosk.nix:97` passes browser flags on the invocation, **deliberately not**
  `chromium.override { commandLineArgs = … }`, because *"an override makes a new local
  wrapper drv whose name contains 'chromium' — the self-update gate's heavy-name tripwire"*.

The second is the sharp one: that override is a symlink wrapper with nothing to compile, and
it was still rejected. The real constraint is not *"a Pi cannot compile a browser"*. It is:

> **On an aarch64 host the estate may only use derivations someone else already built** — no
> override, no wrapper, no patch, no custom package, however cheap.

That is what a builder removes, and it is the only justification that survived. It also
bounds the builder's workload: glue plus whatever the estate chooses to customise, never the
kernel or the Rust chain, which keep coming from the vendor cache.

## Decision

1. **A cache serves what nobody else has.** The estate never mirrors a path `cache.nixos.org`
   already serves. Under relayed transport that is pure cost.
2. **msa2 becomes the aarch64 builder, by binfmt emulation**, extending `nixcache-build`'s
   target registry. Its product is the ceiling above — not speed, not trust. Because the
   kernel and Rust chain stay on the vendor cache, emulation is adequate for what is left.
   msa2 therefore carries `nixos-raspberrypi.cachix.org` as a **per-target substituter**;
   without it msa2 would build the kernel emulated, which this ADR explicitly does not want.
3. **`trustCaches` stays `true` on both Pis.** Self-sufficiency would mean building
   jemalloc-16k, the Rust toolchain and the kernel under qemu; the nvmd exit retires the
   question for free, so pre-paying it buys an interval, not an outcome.
4. **Both Pis take the estate's nixpkgs** (`nixosSystem { nixpkgs = <estate's>; }`). Measured
   cost: zero — the vendor cache still serves the perturbed subgraph at identical hashes, and
   local glue *drops* (forgepi 182 → 163, wallpi 145 → 126). What it buys is a userland that
   is no longer frozen at whenever the vendor last bumped their lock.
5. **When alignment breaks, hold — do not wedge.** The vendor cache matching an
   estate-chosen rev is a measured property, not a guarantee. Before a rev reaches a Pi, its
   availability is checked; a miss holds the host at its last good rev with a named reason,
   rather than letting its gate refuse in silence.
6. **The nvmd exit is a watched condition**, not an intention. The estate leaves when NixOS
   proper can NVMe-boot a Pi 5.

### Amendment to ADR-0062: the `follows`-override rule

Both Pi flakes carry *"NEVER `follows`-override its nixpkgs: that changes the vendor kernel
derivations and a 4 GB Pi ends up compiling 6.18 itself."* The risk is real but its premise
is **branch-local**: measured across three revisions of `nixos-26.05`, passing the estate's
nixpkgs leaves every vendor-built derivation hash-identical, because the branch's stdenv does
not move. Decision 4 is therefore permitted and decision 5 is its guard. The rule returns in
full force at a **release-branch change** (26.05 → 26.11), where the stdenv does move, every
vendor path rehashes, and the estate must wait for nvmd to publish the new branch. That wait
exists today too — coupling merely hides it.

## Consequences

- **The builder is an accelerator until it is used.** ADR-0060 invariant 1 holds — if msa2
  has not built, a Pi does exactly what it does today. The moment a config *relies* on the
  capability, a stale or failed builder becomes a refused converge for that host. So the
  failure signal is not optional: `nixcache-build` runs each target in a subshell and
  **always exits 0**, which makes a persistent aarch64 failure journal-only.
- **It fixes builds, not eval.** A weaker future aarch64 host (a Pi 3) still evaluates its
  own config locally, and on 1 GB that is the tighter constraint. Measure before adding one.
- **harmonia's advertised priority (30) beats `cache.nixos.org` (40)**, which would route
  everything through msa2 — the mirroring this ADR rejects. The Pis must prefer Hydra and
  fall through to harmonia, or the cache costs what it was built to avoid.
- **The ACL widens**: both Pis join `srv_acc_nixcache`. ADR-0060's warning stands unchanged —
  harmonia serves the whole store including private repo source trees, so fleet-owned
  machines only.
- **ADR-0073 rule 11 does not need this.** A Pi can realise its own toplevel without
  switching, which is nearly what its `eval + dry-run` self-update gate already does. The
  builder is not on the update mechanism's critical path, and the arc no longer treats it as
  step 1.

## Rejected, with reasons — do not re-derive

- **Mirroring Hydra-served paths through msa2** — relay is not faster than the CDN and
  re-signing changes nothing about who chose the bytes.
- **Cross-compilation (`pkgsCross`)** — different hashes from native, so *nothing*
  substitutes and everything builds, not just the 30.
- **A native aarch64 remote builder on an existing Pi** — wallpi has 4 GB, forgepi runs
  GitLab EE and is the highest-risk host, and either makes the deploy loop depend on a box it
  deploys (ADR-0020). `rpi5` is outside the cycle by ADR-0073 rule 9.
- **New aarch64 hardware** — spend and another host plus repo, for a dependency the estate
  intends to leave.
- **Dropping `trustCaches` now** — see decision 3.
