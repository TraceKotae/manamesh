# 74. aarch64 hosts: what a builder and a cache actually buy

- Status: Accepted — decided by Daniel across the 2026-08-17 design session, against
  measurements taken in that session rather than recalled.
- Date: 2026-08-17
- Deciders: Daniel
- Amended by: [0077](0077-buildpi-native-aarch64-builder.md) (2026-08-21) — **decision 2's
  emulated builder is demoted to backstop**: the freed Pi 5 returns as `buildpi`, a native
  aarch64 builder that may build toplevels and test suites (what emulation forbade), with
  msa2 still the sole cache signer. **Decision 5's alignment hold releases on buildpi's
  proof** (a vendor-unaligned rev built natively, served by harmonia, substituted by a Pi
  gate) — until that run exists the hold stands.
- Amended by: [0078](0078-pi-lane-prebuilt-systems.md) (2026-08-21, the same evening) —
  **decision 5's hold retires per host as each Pi cuts over to the prebuilt lane**:
  buildpi evals + builds every aarch64 host's complete system ahead of the consumer, so
  the press stops probing alignment for cutover hosts and the vendor cachix stops being
  the thing a Pi rev waits on. The emulation backstop (decision 2 as narrowed) is
  unchanged.
- Amended by: [0099](0099-pi5s-leave-their-vendor.md) (2026-11-07) — **decision 6's exit is taken, by the
  estate's own route rather than NixOS's**: the Pi 5s move to nixpkgs' kernel with a loader of the
  estate's, so decision 3's trust in the vendor's cache retires with nvmd.
- Amended by: [0102](0102-the-press-in-three-parts.md) (2026-11-11) — **decision 1 is replaced: the
  estate mirrors.** Its ground was relayed peers, and since 2026-10-15 the direct lane reaches every
  estate network (ADR-0004). What harmonia serves from cache.nixos.org keeps cache.nixos.org's
  signature beside msa2's (tested 2026-11-11 with a store that trusts that key alone), so a
  mirrored package is still upstream's to vouch for — which answers the entry under *Rejected, with
  reasons* below. A design, not yet built.
- **RELEASED: 2026-08-22 03:04Z — the decision-5 release proof ran.** wallpi landed
  nixpkgs 5880666 (the exact rev the probe HELD both Pis on, 2026-08-21 08:42Z
  receipt) entirely through the lane: buildpi built the rev's system (the perturbed
  Rust chain already native in its store from the ADR-0077 commissioning run — store
  dedup made the feared hours-class build a ~50-min glue pass), msa2 fetched and
  served, wallpi substituted and switched. forgepi cut over the same night; the
  alignment probe and its press machinery were deleted with that flip (ADR-0078
  decision 7).
- Revised: 2026-08-18, at the decision-4 landing — **decision 5 fired on its first live
  test, and alignment is narrower than written.** The vendor overlay re-derives its
  perturbed subtree (the Rust chain and dependents) at EVERY nixpkgs rev, and the vendor
  cachix holds it only at the vendor's own lock rev — so "the vendor cache still serves
  the perturbed subgraph at identical hashes" (decision 4) is true only at vendor-aligned
  revs. wallpi's gate refused the misaligned branch tip exactly as decision 5 asks
  (offender: perturbed rustc-1.95.0; the clean one was Hydra-cached — measured); the hold
  is at the newest aligned rev (0dd31db). Consequences carried into the repos: the update
  press's four-repo resolve must alignment-check Pi revs before opening their MRs
  ([[update-one-press]]), and the Pi gates' count backstop moved 200 → 500, because a
  decoupled rev move legitimately rehashes the entire glue set (364/390 measured, zero
  heavy names). One more measured gift: the decoupled kernel configfile is BIT-IDENTICAL
  across branch revs (stdenv invariance extends to the drv), so harmonia's one artifact
  serves every aligned rev.
- Revised: 2026-08-18 — **decision 2 narrows: the builder builds derivations, never toplevels.**
  Emulation runs every package's test suite and qemu-user is not a faithful CPU. See
  §"Revision 2026-08-18".
- Revised: 2026-08-17, later the same day — **decision 4 gains a prerequisite and moves
  behind decisions 1–2.** Its *"measured cost: zero"* came from a frontier walk that
  under-counted; the real `nix build --dry-run` — the command the Pis' own gate runs —
  found what the walk missed. See §"What decoupling actually costs".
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
   target registry. Its product is the ceiling above — not speed, not trust. It builds
   **specific derivations, never a toplevel** (see the revision below). msa2 carries
   `nixos-raspberrypi.cachix.org` as a **per-target substituter**; without it msa2 would
   build the kernel emulated, which this ADR explicitly does not want.
3. **`trustCaches` stays `true` on both Pis.** Self-sufficiency would mean building
   jemalloc-16k, the Rust toolchain and the kernel under qemu; the nvmd exit retires the
   question for free, so pre-paying it buys an interval, not an outcome.
4. **Both Pis take the estate's nixpkgs** (`nixosSystem { nixpkgs = <estate's>; }`) — **after
   1–2 have landed**, see §"What decoupling actually costs". The vendor cache still serves the
   perturbed subgraph at identical hashes, but not quite all of it: one derivation class is
   left that nobody has built, and it is the estate's builder that must supply it. What this
   buys is a userland that is no longer frozen at whenever the vendor last bumped their lock.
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

### What decoupling actually costs — and why it waits for the builder

Measured 2026-08-17 with `nix build --dry-run` against both live Pi configs, on one
fresh-store basis, carrying both of the Pis' substituters:

| | derivations built | download | unpacked |
|---|---|---|---|
| wallpi today | 367 | 2.6 GiB | 7.1 GiB |
| wallpi decoupled | 364 | **3.5 GiB** | **11.2 GiB** |
| forgepi today | 393 | 2.3 GiB | 6.0 GiB |
| forgepi decoupled | 390 | **3.1 GiB** | **10.1 GiB** |

Decision 4's *"measured cost: zero"* came from a frontier walk, which stops descending at the
first cache hit and therefore never sees what a locally-built parent would have pulled in. It
under-counted glue on both sides, and it missed this entirely.

nixpkgs' `nixos/modules/config/sysctl.nix` builds `55-nixos-aslr-entropy.conf`
unconditionally — no option guards it — by grepping the kernel's `.config` for
`CONFIG_ARCH_MMAP_RND_BITS_MAX`. Today that file is served **only** by
`nixos-raspberrypi.cachix.org`; `cache.nixos.org` 404s it. The vendor's CI built it, because
it is *their* stdenv against *their* kernel. Decoupled it becomes the **estate's** stdenv
against the **vendor's** kernel — a combination nobody has ever built. The Pi must make it,
which drags in `linux-config` and `kernel-intermediate-config` (cached nowhere at all, on
either cache) and with them a gcc/rustc/bindgen/pahole toolchain: **+0.9 GiB download and
+4.1 GiB of store, on every stdenv move**, to produce one line of text.

The Pis' substitute-only gate refuses it, correctly — `linux-config` matches the kernel
tripwire and none of its exemptions.

**This is §"What survives" arriving as a bill rather than an argument.** The ceiling was
argued from a browser flag; here it is the first derivation the estate actually needs and
nobody else has. Decision 4 is therefore ordered behind 1–2: msa2 builds the combination,
harmonia serves it, and only then do the Pi flakes move. The other order was available and
was rejected (Daniel, 2026-08-17) — it would have meant exempting a kernel-class name from a
gate whose whole job is catching kernel-class names, and paying a recurring toolchain
download to route around a builder the estate had already decided to build.

⚠ **The landing carries a race, expected rather than discovered.** Both clocks are 15 min:
the Pis' self-update and msa2's `nixcache-build` (`:07/15`). A decoupling commit reaching a
Pi repo's `main` can be picked up before msa2 has produced and published the new paths; the
gate then refuses, safely, keeping the current generation, and passes on a later tick. On
forgepi a refusal reds `hosts_forgepi`. Land it just after a confirmed publish, or expect a
page and know what it means.

### Revision 2026-08-18: the builder builds derivations, not toplevels

The first live run failed, and the failure was structural rather than incidental. binfmt
makes msa2 build aarch64 derivations **natively**, so `doCheck` stays on and every package's
test suite executes under qemu-user — which is not a faithful CPU. `zram-generator`'s Rust
tests die with `panic in a function that cannot unwind` (unwinding across an FFI boundary),
and both Pi toplevels failed on it identically. A real cross-build would skip those tests but
yields different store paths, useless for a cache the Pis fetch from; "native under emulation"
is the only shape that helps, and inheriting every test suite is its price.

Disabling tests per offending package was tried and **withdrawn the same night**: the class is
unbounded, and each fix makes the Pi's binaries *less* tested than they are today, since the
Pi builds and tests them fine natively (Daniel, 2026-08-18).

So decision 2 narrows to what §"What survives" actually argued for. **The Pis build their own
toplevels** — which is simply what they already do: 13–16 glue derivations per converge,
measured across 30 days of forgepi's journal. msa2 supplies only derivations no cache on earth
has, and today that is **one per Pi**: the vendor kernel's `configfile`. It is the estate's
stdenv against the vendor's kernel, a combination the vendor's CI never builds (wrong nixpkgs)
and Hydra never builds (does not know the vendor kernel exists).

Verified end to end 2026-08-18: built emulated on msa2 in a single pass, served by harmonia
with an estate signature, **404 on both public caches**. That is the ceiling removed, on a real
path, which is what this ADR claimed and had not yet shown.

The economics of that one path are the point. A Pi building it must first fetch a whole
gcc/rustc/bindgen toolchain — **+0.9 GiB on every stdenv move** — purely to generate a text
file. Fetching the *output* costs a few KB, and the other two uncached paths in that closure
(the ASLR sysctl conf, a grep over this file; and `raspberrypi-utils`, a small C build) are
then cheap for the Pi itself. None of the three has a test suite, which is exactly why
emulation is adequate here and was not adequate for a toplevel.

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
