# 99. The Pi 5s leave their vendor: nixpkgs' newest kernel, booted from the NVMe by a loader of the estate's

- Status: Accepted — Daniel's calls of 2026-11-06 and 11-07, in session 9 of [[kernel-tracks]], on the
  agent's proposals (the goal's Briefing carries his words): the boot, *"ok so nvme direct is the current
  favourite"*; the loader built for the estate and not offered upstream, *"thats what we will do"*; the
  line, *"latest it is"*; the timing, *"yes lets start before 26.11"*. Open, his to name before buildpi
  moves: the fan's driver — *"not sure if i want software or RP1 PWM driver yet"*.
- Date: 2026-11-07
- Deciders: Daniel
- Amended: 2026-11-07, the same day — **not carried out.** The three Pi 5s retire instead
  ([[pi-consolidation]]) and stay as they are until each one leaves — Daniel: *"the pis will remain
  untouched until the cutover since work there would be discareded in a few days"*. What this record
  amends stands as before while a Pi 5 runs, and [[kernel-tracks]]' sessions 10–15 are dropped.
- Amends: [0097](0097-which-kernel-each-box-runs.md) decision 3 (the Pi 5s on their vendor's `main`),
  [0062](0062-wallpi-wall-display-host.md) (its platform choices: the vendor kernel, its loader, its
  cache), [0074](0074-aarch64-builder-and-cache.md) decisions 3 and 6 (trusting the vendor's cache until
  the exit; watching for the exit)
- Anchors: [0078](0078-pi-lane-prebuilt-systems.md) (buildpi builds every Pi's system; its vendor-input
  amendment retires with this), [0096](0096-estate-lib-shared-code-imported.md) (code the repos share),
  [0021](0021-reboot-required-updates-orchestration.md) (a kernel lands by a reboot, behind one try)

## Context

wallpi, buildpi and forgepi build from `nvmd/nixos-raspberrypi`, a community flake one person
maintains. It gives them their kernel (Raspberry Pi's fork, 16K pages), the loader that writes each
generation onto the NVMe's boot partition and that tryboot wraps, `config.txt`, a jemalloc override for
16K pages, and a cache whose key the three trust. Read and measured 2026-11-06 (the goal's Briefing
holds how):

- Its `main` carries 6.18.34, 26 point releases behind; its last release is of 08-01, and the fix for
  CVE-2026-98432 sits on `develop` only. The 16K override makes buildpi compile the Rust toolchain on
  every larger press, about three hours ([[pi5-toolchain-off-cache]]).
- When the estate moves to 26.11, the press holds every repo whose vendor input sits on another release
  (`vendor_release_mismatch`). nvmd followed 26.05 38 days after its release and has stated no plan for
  26.11; 26.05's support ends 2026-12-31.
- 26.11 opens no way off. Its notes carry no line on the Pi; nixpkgs removed its Raspberry Pi kernels in
  September and its Pi loader long ago. U-Boot 2026.10 has the Pi 5's PCIe driver but cannot read an
  NVMe without two unmerged patches and a config change, and reads no USB on a Pi 5 at all.
  nixos-hardware boots a Pi 5 only through U-Boot.
- nixpkgs' own kernel now carries these boards: the one watchpi boots, built by Hydra. Its 6.18 enables
  the NVMe link, RP1's Ethernet and USB, the onboard Wi-Fi, HDMI and the watchdog on both chip
  revisions; the GPU comes in 7.1 and the temperature sensor in 7.4; no line yet drives the fan or sets
  the firmware's tryboot flag. On it, buildpi's system builds 373 derivations against 440 today, none
  of them a toolchain or a kernel.

## Decision

1. **The Pi 5s run nixpkgs' `linuxPackages_latest`**, on ADR-0097's rule for msa2: something on them
   needs a newer line — wallpi's GPU, the temperature sensor — and Pi 5 support still arrives release
   by release. The press moves it with no hand; a new line lands through each box's one try. Pages are
   4K, and the jemalloc override goes.
2. **They keep booting straight from the NVMe.** The firmware loads `config.txt`, kernel, initrd and
   device tree from the NVMe's boot partition: no U-Boot, no second medium. Each generation carries
   nixpkgs' device tree for its chip (wallpi's is D0) with the estate's overlays applied in it, so a
   setting such as forgepi's Gen 1 link moves out of `config.txt` and into the generation.
3. **The loader becomes the estate's**: nvmd's (MIT) copied in and trimmed to what the boxes use, tryboot
   still wrapping it. It is not offered upstream.
4. **tryboot stays.** On nixpkgs' kernel a small module of the estate's sets the firmware's tryboot flag
   at reboot, shaped after the upstream series that adds it (Herburger's v5, 2026-10), so it retires when
   that series reaches the line the boxes run. It builds against Hydra's kernel headers, with no kernel
   compiled.
5. **The fans stay regulated, never at full speed.** A device-tree overlay of the estate's describes the
   fan, and the temperature sensor until 7.4 does; the kernel's software PWM or the posted RP1 PWM driver,
   carried like the tryboot module, drives it. Which of the two is Daniel's to name.
6. **One box at a time, before the estate moves to 26.11:** buildpi, then wallpi, then forgepi. Then nvmd
   leaves every repo, the press and the docs, and the Pi 5s take 26.11 with the rest.

## Consequences

- Kernel fixes reach the Pi 5s with the press, as on the other boxes. The Rust-chain compile, the vendor
  cache's key, the press's hold on their input and `vendor_locked` leave the estate with nvmd.
- The estate owns boot code nobody upstream maintains: the loader, and one or two small kernel modules
  until upstream carries them. A module that fails to build on a new line fails buildpi's build, and the
  boxes stay on the system they run. One that builds but sets no flag leaves the trial unbooted: the box
  stays on its committed generation, and `tried_systems` says so.
- The first boot of nixpkgs' kernel needs none of the module: the vendor kernel it replaces arms that
  trial, so it falls back like any other.
- On `latest` the one try catches a line that fails to boot or fails health; a regression that shows
  later, such as forgepi's drive or Wi-Fi after hours, stays until the next landing or a hand.
- Gone with Raspberry Pi's kernel: the dtparams `config.txt` could set, and the boot arguments Raspberry
  Pi's device tree adds.
- Not covered, as today: a hang before PID 1 is a hand at the plug.

## Alternatives considered

- **nvmd's `main`, as it was.** Stale, the toolchain compile, and held on 26.05 at the 26.11 move.
- **nvmd's `develop`.** A newer kernel, but breakages land before they are built (its #273), and the
  same hold.
- **nixpkgs' kernel through U-Boot**, with nixpkgs' own loader and watchpi's one try. U-Boot reads the
  NVMe only with two carried patches, or needs `/boot` on an SD card — Daniel: *"im just not very
  trusting of the sd card lifespan"* — and a USB stick it cannot read at all on a Pi 5.
- **Raspberry Pi's kernel, built by the estate.** Fan, temperature, GPU and tryboot work today, at a
  kernel compile on buildpi for every update and its releases tracked by hand.
- **The loader offered to nixos-hardware**, where the gap is real. Upstream needs the general version and
  its maintainer: *"I really dont feel like maintaining external PRs / MRs though."*
- **A UEFI firmware for the Pi 5.** Another community port: the original is archived, its fork
  ACPI-first.
