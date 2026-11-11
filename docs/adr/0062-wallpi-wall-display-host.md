# 62. wallpi: Raspberry Pi 5 wall-display host (aarch64, standalone repo)

- Status: Accepted
- Date: 2026-08-01
- Deciders: Daniel
- Amended by: [ADR-0099](0099-pi5s-leave-their-vendor.md) (2026-11-07) — the platform choices below give
  way: nixpkgs' kernel in place of the vendor's, the estate's own copy of the firmware-direct loader, and
  no vendor cache. The boot itself (firmware-direct from the NVMe, generations under `os_prefix`) stays.
- Amended by: [ADR-0074](0074-aarch64-builder-and-cache.md) (2026-08-17) — two lines below
  are superseded. The *"deliberately not `follows`-overridden"* rule on the vendor's nixpkgs
  is permitted for a **branch-local** rev change and returns in full at a release-branch
  change (0074 §"Amendment to ADR-0062"); it is ordered behind the estate builder, because
  the estate's stdenv against the vendor's kernel is a combination no cache holds
  (0074 §"What decoupling actually costs"). And *"wallpi consumes no estate cache (msa2's
  harmonia serves x86_64 paths only — ADR-0060 explicitly not extended)"* is retired: ADR-0060
  makes no statement about architecture at all, and 0074 gives both Pis the estate cache for
  exactly what nobody else serves.

## Context

A wall-mounted display needs a driver box: **wallpi**, a Raspberry Pi 5 (4 GB,
256 GB NVMe behind the M.2 HAT), the estate's first aarch64 NixOS host. Two
structural facts collide with "just add a fourth host":

- The manamesh flake is x86_64 by construction — `mkHost` hardcodes the system,
  the shared modules assume systemd-boot/ESP + service pods, and
  `checks.x86_64-linux` deliberately **builds** every host toplevel on the nixci
  runner (ADR-0018/0020). An aarch64 host in-flake either loses that build gate
  or breaks the runner.
- Pi 5 boot support is not in nixpkgs 26.05 (no `linux_rpi5`), and the generic
  U-Boot/extlinux chain **cannot boot a Pi 5 from NVMe** (released U-Boot through
  v2026.07 lacks the NVMe/PCIe support; fix patches unmerged as of 2026-07).

The estate precedent for every non-core machine (nixsurfer, nixci, meglaptop) is
a standalone repo consuming manamesh only for mesh identity (ADR-0057 §1).

## Decision

**wallpi = standalone repo `TraceKotae/wallpi`** (the nixci shape: own flake,
sops-in-repo secrets per the ADR-0009 model, unattended self-update timer,
reaper-target copy, cloud eval-only flake-check on ubuntu-latest), with only its
**mesh identity here**: `host_wallpi` + `hosts` via a one-off setup key
(`setup_key_wallpi` output) — zero policy edits, the ADR-0057 §6 dividend.

Platform choices, verified at pin time:

- **nvmd/nixos-raspberrypi, `nixos-26.05` branch** (matches the estate release;
  their `main` still locks 25.11). *Superseded 2026-08-28 ([[pi-vendor-input-on-press]],
  Daniel's call): the input tracks the vendor's **`main`** — `nixos-26.05` turned out to
  be a one-day cut (2026-07-07, no commit since; nvmd keeps no release branches) while
  `main` moved to nixpkgs 26.05 that same day and is the line their README says to
  follow. The reboot machinery this choice pre-dated (tryboot, self-reboot, round 2) is
  what makes a moving kernel input safe; wallpi first, forgepi/buildpi in session 8.* Its nixpkgs is deliberately **not**
  `follows`-overridden: the vendor-kernel derivations must stay identical to what
  the project's CI pushed to `nixos-raspberrypi.cachix.org`, or a 4 GB Pi ends up
  compiling 6.18 itself (kernel narinfo presence in that cache was verified for
  the pinned rev before flashing).
- **Vendor kernel 6.18.x, 16K pages** + the project's `page-size-16k` jemalloc
  overlay (mainline still has no RP1 Ethernet/USB; V3D wants the vendor kernel).
- **Firmware-direct generational bootloader** (`boot.loader.raspberry-pi.bootloader
  = "kernel"`): the EEPROM reads config.txt/kernel/initrd off the NVMe's FAT
  partition natively; generations under `FIRMWARE:/nixos/<gen>/`, `os_prefix`
  selects. No boot menu — rollback is `nixos-rebuild switch --rollback`, editing
  `os_prefix` from another machine, or the EEPROM falling through to the RPi OS
  rescue SD that stays in the slot (`BOOT_ORDER=0xf416`: NVMe → SD → USB).
- **Commissioning**: image built ON the Pi under the RPi OS SD system, `dd` to
  NVMe, wallpi's pre-generated ssh host key staged into the root fs before first
  boot (sops decrypts from boot 1 — the nixci `--extra-files` trick, image
  edition). No nixos-anywhere: kexec is broken on Pi kernels.
- **Self-update free-phase** (`*:09/15 UTC`): opened as *"wallpi consumes no estate
  cache"* — **retired 2026-08-18** ([[pi-nixcache-consumers]], per the 0074 amendment
  above): wallpi is now in `srv_acc_nixcache` and carries msa2's harmonia as an extra
  substituter, for exactly the derivation class no public cache serves. The phase
  reasoning is moot anyway — the builder is summoned, never polled, since ADR-0060
  §Revision 2026-08-18, so there is no phase to lock against. :09 still stays clear
  of the deploy-pull :00/5 herd. A no-change tick is a bare `git fetch` — no nix
  eval, negligible CPU.
- **Substitute-only unattended updates**: before switching, the self-update lane
  dry-runs the new toplevel and **refuses** any switch that would locally build
  kernel/toolchain/monster-lib-class derivations or more than trivial config
  glue (>25 drvs). Refusal keeps the running generation and retries next tick —
  caches are soft-required for *updates* and never a runtime dependency; the
  Pi builds real software only when a human does it deliberately by hand.

## Consequences

- Core hosts, CI and the update train are untouched; manamesh gains only tofu
  identity + this ADR.
- wallpi has no estate-side build gate: the cloud check evaluates, and the build
  gate is the Pi's own atomic `nixos-rebuild switch` + generation rollback + SD
  fallback. Accepted for a display appliance.
- New external dependency: the nixos-raspberrypi Cachix for kernel bumps. A miss
  cannot start a build — the substitute-only gate refuses the switch and the
  wallpi-self-update journal names the offending derivations; the fix is always
  re-pin (or an attended decision), never letting the Pi compile.
- "The Pi" in estate prose keeps meaning the rpi5 control box (GitHubPi); wallpi
  is a **host-class** peer (in `hosts`: admin SSH, mesh DNS, Gatus-push route,
  reaper-eligible), not a `control/` device.
- Deferred, tracked in KNOWN-DEFERRED-TODOS: Gatus probes/pushes for wallpi,
  `wallpi.manamesh.org` DNS record, reaper TARGETS entry (next patch window),
  Renovate on the wallpi repo, and the kiosk/dashboard phase itself (which will
  bring the `acc_*` grants for whatever the display reads).

## Verification (as built, 2026-08-01 — the ADR-0057 post-facto section pattern)

Commissioned the same day; every claim above exercised live:

- Image built ON the Pi (RPi OS + Nix, `trusted-users` required for the Cachix),
  `dd` → NVMe at ~95 MB/s, EEPROM flashed + verified (`0xf416`, `PCIE_PROBE=1`;
  note `rpi-eeprom-config --apply` re-bases onto the apt package's default
  EEPROM image — a harmless downgrade from a newer running build). First boot
  ~20 s to sshd; root auto-grew 3.3 G → 234 G on the NVMe.
- Boot-1 unattended bring-up all worked: sops via the flash-staged host key,
  NetBird enrolled from the sops'd one-off key (peer `100.94.250.63`), mesh DNS
  + `admin → hosts:22` live, Wi-Fi associated (SpareWiFi is its own subnet,
  192.168.35.x). nixmain↔wallpi punches P2P; githubpi↔wallpi rides the relay
  (192.168.0.x↔192.168.8.x cross-subnet) — acceptable for heartbeat traffic.
- GitOps lane proven end-to-end: an empty probe commit converged unattended at
  the next `:09/15` tick — journal: *"13 glue derivations build locally"*.
  Generations stack under `FIRMWARE:/nixos/` (`1-default` … `3-default`).
- **Deltas vs. the decision text** (the gate's maiden run refused its own first
  converge — a false positive that usefully proved refusal is harmless: the
  running generation was untouched):
  - `initrd-linux_rpi-*` and `*-modules(-shrunk)` are host-specific ASSEMBLY
    derivations — exempt glue, not kernel compiles (the compile drv is the bare
    `linux_rpi-bcm2712-*`).
  - Glue budget 25 → **200** (measured: variant switch 77, empty commit 13; a
    full lock bump legitimately runs 100–300; an unsubstituted world is 1000+).
  - Gate changes deploy through the OLD gate — a falsely-refusing gate wedges
    the unattended lane; recovery is one attended `nixos-rebuild switch` (used
    exactly once, at commissioning).
- Measured costs on the 4 GB Pi: no-change tick = bare `git fetch`; changed-rev
  tick ≈ 11 s CPU for eval + dry-run; cache-hit converge = downloads only.
- Re-pin check that actually works: query the kernel narinfo on the Cachix for
  HTTP 200. A `nix build --dry-run` as an untrusted user silently drops extra
  substituters and reports a false "will be built" (bitten on nixmain).

## Alternatives considered

- **In-repo fourth host** — parameterize `mkHost`, gate x86 modules, accept an
  unbuilt (eval-only) closure in CI or put aarch64 binfmt on nixci. Heavier,
  touches the sacred core for a leaf appliance, and still yields no real build
  gate. Rejected.
- **nixos-hardware `raspberry-pi/5` + mainline/generic image** — no binary cache
  for its vendor-kernel pin, U-Boot chain can't NVMe-boot, mainline lacks RP1
  Ethernet/USB. Rejected.
- **Pi 5 UEFI port + the stock x86-style boot stack** — the port died 2025-02.
  Rejected.
- **Raspberry Pi OS + imperative setup (the `control/` pattern)** — wallpi is an
  estate *host* (declarative, self-updating, sops, mesh DNS consumer), not an
  off-estate control device; ADR-0020's "one non-NixOS box" exception stays
  exceptional. Rejected.

## Amendment 2026-11-11 — the wall moves to wallbee, and its screen can be switched off

Daniel, 2026-11-07, in [[pi-consolidation]]: *"We can just add a button to the dashboard that turns
off the hdmi / screen. The wall+forge beelink can then run through the night."*; then, on which
box, *"yes, the wall on beelink2."*; and on 2026-11-11, asked whether the button should also work
from his other seats: *"just the wall for now"*.

- **The box.** The wall's display is driven by `wallbee`, a Beelink MINI-S13 (x86, nixci's mold)
  in a repo of its own, `architecture/wallbee` on the forge — the standalone shape this ADR chose
  for wallpi, kept. What this ADR decided for a Pi 5 — the vendor's kernel, the firmware-direct
  loader, the substitute-only self-update — is wallpi's alone and ends with that box.
- **The screen has an off state.** Since 2026-08-22 the wall was on, or its box was unplugged
  (wallpi `modules/kiosk.nix`; `app/hub/README.md`, §demand). On wallbee a button on the dashboard
  turns the screen off and a touch turns it on, and the box itself runs through the night — which
  is why its Gatus row has a heartbeat where wallpi's has none ([[wallbee-updates-itself]]). The
  button acts at the wall alone.
- **The mesh.** wallbee's host holds the three doors wallpi's holds for the kiosk — `acc_hub`,
  `acc_status`, `acc_games` — from this date, beside wallpi's.
- **Until the panel moves, wallpi is the wall.** The kiosk and the button are built and proven on
  wallbee first ([[pi-consolidation]] #21); the panel moves after (#3), and wallpi retires then.
- **The panel moved that evening and stays.** It went onto wallbee for #21's proof, and Daniel
  kept it there — *"yes the panel stays there."* — and powered wallpi off. wallbee is the wall;
  what is left of wallpi is its retirement (#3).
- **As built** (#21, the same day, on the wall's own panel): the switch is a small program on
  wallbee's loopback that the hub's page asks — no door on the mesh, msa2 not in its path — and
  any input wakes the screen with no help from the page. How it works and how it is read is the
  two front doors': `architecture/wallbee`'s README, «The wall», and
  [`app/hub/README.md`](../../app/hub/README.md), «the wall's screen».
