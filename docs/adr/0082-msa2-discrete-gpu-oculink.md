# 82. msa2 gains a discrete GPU: Radeon AI PRO R9700 over OCuLink, the kernel-only host posture

- Status: Accepted (amended twice on 2026-09-05: decision 3 changed from "driver default" to `amdgpu.runpm=1` after measurement, and **open decision 2 settled — the iGPU is the transcoder, the R9700 is denied to Jellyfin, and the 610M is never retired** (see the amendment section); the operating knowledge lives in [`hosts/msa2/dgpu.md`](../../hosts/msa2/dgpu.md); **amended 2026-09-06 by [0083](0083-gpu-consumer-shape.md)**, which answers open decision 3 for every workload) — the card was chosen by Daniel on 2026-08-31 (the research and the
  reasoning live in his vault, `hobbies/Server/msa2-gpu-selection.md`), installed and
  proven on 2026-09-05. The three decisions this ADR leaves open are named at the end and
  carry their own tasks under the [[msa2-gpu]] goal.
- Date: 2026-09-05
- Deciders: Daniel
- Amends: [0039](0039-msa2-igpu-vaapi.md) (its "add a discrete GPU — deferred" alternative
  is now taken, for a wider reason than the AV1 encode it named)
- Anchors: [0080](0080-two-lane-service-shapes.md) (the userspace lives in the consumer; the
  host carries what a kernel needs), [0021](0021-reboot-required-updates-orchestration.md)
  (a kernel-parameter change waits for a boot)

## Context

msa2 runs every service on the estate. Until today its only GPU was the Ryzen's built-in
Radeon 610M: a two-compute-unit video transcoder, fine for Jellyfin, useless for the work
Daniel wants next — image and video generation without model-size limits, and eventually
speech models that run slowly on CPU today. The machine is a 1.78 L Minisforum MS-A2 with one
PCIe slot that can feed a card 75 W and no more, so a capable GPU cannot live inside it.

The route chosen is external: the slot carries a Minisforum EOP4A adapter, an OCuLink cable
leads to a DEG1 dock with its own 750 W supply, and the dock holds an ASUS Turbo Radeon AI
PRO R9700 with 32 GB. Why this card and not an NVIDIA one is the vault's story in short: on
external PCIe, NVIDIA's current generation hard-locks the host the moment a compute workload
allocates memory, with no driver escape, while AMD's known problems on this attachment
degrade to a kernel parameter. On the box that runs the whole estate, the failure-mode
asymmetry decided it.

## Decision

1. **The card is a host capability like the iGPU, not a service.** `hosts/msa2/dgpu.nix`
   declares it. The kernel driver (amdgpu, in-tree) and the firmware set
   (`hardware.enableRedistributableFirmware`, already on for the iGPU) are the whole host
   side. **No ROCm, HIP or PyTorch userspace is installed on the host**: every workload
   brings its own inside its container, the same way jellyfin carries its VAAPI userspace
   (ADR-0039's lane-1 form, ADR-0080). The one diagnostic tool on the host is `rocm-smi`,
   mirroring igpu.nix's `vainfo`.
2. **OverDrive is enabled** (`amdgpu.ppfeaturemask=0xfff7ffff`: the running kernel's default
   with only bit 14 added) because RDNA4 offers fan control only through that interface, and
   the card's blower is audible at its firmware idle curve. The curve itself is the next
   session's work ([[msa2-gpu-fan-control]]); this ADR only opens the door.
3. **Runtime power management stays on, forced to BACO (`amdgpu.runpm=1`) since
   2026-09-05 — the decision that made the card quiet.** The card suspends within seconds of
   idle and wakes on demand; every wake in the bring-up worked. What that sleep *is* was
   corrected the same day: amdgpu logs "Using BOCO" because the BIOS declares `_PR3` on the
   card's switch, but the platform's D3cold template is switched off in the ACPI tables (the
   power-resource lists are renamed `XPR*` and the slot method `M241` is undefined), so BOCO
   degrades to a plain **D3hot** — the SMU keeps running while the card sleeps and the blower
   holds its 30 % floor. The one quiet fan state ever heard on the card was "SMU not running";
   BACO ("bus active, chip off", the SMU powers the die down itself) is the only software route
   left to it, and the kernel offers exactly this override. Verdict, measured the same evening:
   dmesg "Forcing BACO for runtime pm"; asleep, the blower drops **well under its 30 % floor**
   and the link idles at Gen1; wakes take milliseconds plus a firmware re-init, with zero PCIe errors; the load
   curve is unchanged. Daniel, at the rack: "good idle volume". The research's other candidates
   (`amdgpu.runpm=0`, `pcie_aspm=off`) stay *not applied*.
   ⚠ Corrections by Daniel: **the card never powers off** (2026-09-05) — "chip off" is a
   low-power mode; and **the blower never stops** (2026-09-06) — it spins on while the card
   sleeps, under 30 %, very quiet, at a speed nothing can read (hwmon is EBUSY until it wakes).
   The "0 rpm" first recorded here was a tachometer read taken on the next wake. See
   [`hosts/msa2/dgpu.md`](../../hosts/msa2/dgpu.md).
4. **Consumers bind a GPU by its by-path name, never by `renderD<n>`.** The card's arrival
   flipped the enumeration order and the card numbering differed between two consecutive
   boots (see Consequences).

## Measurements (2026-09-05, msa2, kernel 6.18.49, linux-firmware 20260810, Mesa 26.1.8)

| Fact | Value |
|---|---|
| Device | `1002:7551`, ASUS `1043:0626`, VBIOS 115-G287BP00-100, at `0000:06:00.0` |
| Path | root port `00:01.1` (hidden while the slot was empty) → the card's own PCIe switch `04:00.0` / `05:00.0` → GPU |
| Link | **Gen4 x4, 16 GT/s** at the root port on both boots; the card's internal link is Gen5 x16 |
| VRAM | 32624 MiB ready; 32 GiB BAR mapped, so the BIOS's Re-Size BAR is effective |
| Firmware | MES 0x91 (the research's floor was 0x8b), SMU 104.79.0, VCN 5 (ENC 1.13 / DEC 9), DCN 4.0.1 |
| BIOS (read before the first boot) | PCIe/GFX lanes x8, Above 4G on, Re-Size BAR enabled; Primary Video changed PEG → IGD so the console stays on the box's HDMI |
| ROCm 7.2.3 | `rocminfo`: gfx1201 "AMD Radeon AI PRO R9700", 64 CUs, 2350 MHz, 31.9 GiB |
| PyTorch 2.11 / HIP 7.2 | matmul vs CPU max diff 1.1e-4; fp32 11.9 TFLOPS, fp16 87.8, bf16 87.3 on 4096³; 24 GiB allocated and filled |
| VAAPI on the card | H264, HEVC and **AV1** decode + encode — the gap ADR-0039 named is closed on this device |
| Power | sleeps in D3hot (amdgpu says BOCO; the platform's D3cold is switched off in ACPI); 10 W package awake-idle; 94 W right after the matmuls; junction 29–36 °C |
| Fan at awake-idle | 30 % duty, ~1950 rpm (blower) — the reason for decision 2 |
| PCIe correctable errors | 15 across the first boot's session, **all within 0.2 s of a wake** (link retrain); 0 at the second boot's init; 0 during a 24 GiB upload and the matmuls; no uncorrectable, no link-down |
| Dock | forced mode survives its own mains loss; the card powers up when the host POSTs; no button press needed (Daniel, measured on a plug-pull) |

## Consequences

- **Enumeration order flipped, and it is not stable.** With the card in, the R9700 took
  `renderD128` and the iGPU moved to `renderD129`, and `card0`/`card1` swapped between the two
  boots of the day. Jellyfin's device grant names `renderD128`, so **Jellyfin transcodes on the
  R9700 today by accident** — it works, the card has every entrypoint the iGPU has and AV1
  encode on top, but nobody chose it. Fixing the binding and choosing the transcoder is
  [[jellyfin-gpu-device-pin]]. *(Resolved the same day — see the amendment below.)*
- **The iGPU stays for now.** AMD documents that ROCm may crash when an AMD iGPU is
  enumerable beside the compute card; nothing of the sort was observed in the bring-up
  (rocminfo lists both agents, torch used the R9700 by explicit selection). Retiring the 610M
  in BIOS waits until the R9700 is the transcoder on purpose and proven under a real stream.
  *(Superseded the same day: the R9700 is NOT the transcoder — see the amendment below, which
  makes "stays" permanent and turns this caveat into a standing condition.)*
- **A kernel-parameter change waits for a boot.** The deploy loop live-switches
  `dgpu.nix` (nothing in kernel/initrd/kernel-modules changes), the new command line applies at
  the next reboot, and until then `booted-system` ≠ `current-system`. The fan-control session
  owns that reboot.
- **Idle cost is small.** The card sleeps between uses (D3hot today; BACO under the
  `runpm=1` experiment); the dock's supply and the card's standby are what remain at the wall. Measure it against `power.nix`'s Shelly plug
  before quoting a number.
- **One residual unknown about power cuts.** A simultaneous mains loss to dock and host was
  not tested: whether msa2 returns is the BIOS AC Loss setting, and whether the dock is ready
  by the time msa2 enumerates PCIe is a race not yet run. *(Run 2026-10-16: msa2 does not
  start by itself when mains returns, so the race does not arise —
  [`hosts/msa2/dgpu.md`](../../hosts/msa2/dgpu.md), "After a power cut".)*
- **The old heuristics for "eGPU trouble" are recorded as candidates, not defaults.**
  `amdgpu.runpm=0` and `pcie_aspm=off` go in only on evidence: a wake that fails, or
  correctable errors appearing under load rather than at retrain. Both are one-line changes
  to `dgpu.nix` plus a reboot.
- **A power cut while the card sleeps is survivable; a wake while the dock is unpowered is
  not.** Measured 2026-09-05: with the card asleep, the dock lost and regained mains and the
  kernel noticed nothing — the link retrained by itself and the next wake re-posted the card
  like any other wake (full compute proof after). A wake attempted *while* the dock was
  unpowered failed cleanly in 5 s (runtime error, nothing else affected) — but every
  driver-level recovery is worse than the fault: unbind/bind wedged amdgpu in an unkillable
  probe loop (config space blank, the driver read all-ones and took the card for a virtual
  function), the following `systemctl reboot` hung in `device_shutdown` behind the wedged
  device, and the SP5100 watchdog is stopped by the kernel's reboot notifier one step earlier,
  so only a hard power cycle ended it (17 min estate outage). Rule: nothing wakes the card
  unless the dock is powered and the link is up; recovery from a violated rule is a reboot,
  never unbind, rebind, remove or rescan — and a sysfs `remove` followed by a power cycle
  needs a host POST to bring the card back (measured; the root port has no PERST# control).

## Alternatives considered

- **An internal card** — every 70 W workstation card is dual-slot and the slot is a 75 W
  single-slot bay with poor airflow; rejected in the vault's research.
- **An x8 external link** (SlimSAS/MCIO) — no off-the-shelf dock, unproven on this board, and
  32 GB removes most of what bandwidth would buy (offload happens rarely). Revisit only if
  video generation becomes transfer-bound with models over 32 GB.
- **NVIDIA** — faster for the workloads, cheaper at 16 GB, and hard-locks the host over
  external PCIe under CUDA allocation (open upstream issues, no proprietary-driver escape).
  Flip-back trigger: those issues closing in an official driver release.
- **ROCm on the host** (`hardware.amdgpu.opencl`, a system PyTorch) — rejected: it would put
  a large, fast-moving userspace on the always-on host for no consumer that needs it there;
  the lane rule keeps it inside each container.
- **Applying the research's kernel parameters up front** — rejected in favour of measuring;
  both turned out unnecessary on this box.
- **A fan-control daemon (LACT, CoreCtrl)** — a persistent daemon on msa2 for a handful of
  sysfs writes is more than the host posture wants; the curve will be a one-shot unit in the
  `power.nix` mold. LACT stays the fallback if the OverDrive knobs prove to need re-applying
  after every runtime resume.

## Amendment 2026-09-05 — the transcoder is the iGPU, and the 610M is never retired

Open decision 2, decided by Daniel and landed by [[jellyfin-gpu-device-pin]]: **Jellyfin
transcodes on the integrated Radeon 610M**, bound as
`/dev/dri/by-path/pci-0000:01:00.0-render`, and **the R9700 is denied to it**. The iGPU is more
than enough for that work (ADR-0039 bought it for exactly this), and a media server has no
business waking a 300 W compute card — which it did, on every restart (measured: `Started`
21:09:49Z, SMU resumed 21:09:56Z). A `DevicePolicy=closed` container that is not granted a node
cannot open it, so that stops.

What this buys is the access fact: a media server no longer wakes a compute card on every
restart. It does not change what idle costs — the card never powers off either way (fans under
30 %, decision 3's correction). The choice itself rests on the iGPU being *enough*.

Three consequences that outlive the decision:

- **Nothing on the estate can open this card.** No container is granted it, and the host carries
  only `rocm-smi`. Decision 3's workload will be the first grant, and it will be a deliberate one
  — which is the posture this ADR wanted anyway. It also means the card's idle behaviour is now
  a property of the configuration rather than of what happens not to probe it.
- **The 610M's BIOS retirement is off the table permanently**, not deferred. It is the
  transcoder. So AMD's "ROCm may crash when an AMD iGPU is enumerable" caveat becomes a
  **standing condition** of every compute workload on this box rather than something a BIOS
  toggle could remove later. Nothing of the sort was seen in bring-up; decision 3 must watch for
  it under a long workload, and the escape hatch is now per-process (`HIP_VISIBLE_DEVICES` /
  `ROCR_VISIBLE_DEVICES`), not per-machine.
- **Decision 4 gained teeth.** "Bind by the by-path name" was prose that nothing enforced; the
  R9700's arrival broke a live grant precisely because of that. `flake.nix`'s
  `gpu-device-by-path` check now refuses a `renderD<n>`/`card<n>` in the rendered `DeviceAllow`
  of any unit, on any host, inside a container or out — and refuses an empty inventory too, so a
  check that stopped looking reds instead of passing. The mechanism it rests on was measured, not
  assumed: systemd `stat()`s a `DeviceAllow` path and therefore follows the symlink, proven with
  a negative control and through the real unit-file parser (`hosts/msa2/dgpu.md` rule 2).

The comparison transcode this decision's task originally wanted was made optional by the call
itself: with the iGPU chosen on grounds of "enough, and let the card sleep", a benchmark showing
the R9700 is faster would not have changed it. What *was* re-measured is that the iGPU still
offers H264 + HEVC + HEVC10 encode with the card present — i.e. the full set jellyfin declares.

## Open decisions (each a task under [[msa2-gpu]])

1. ~~The fan curve, zero-RPM and whether the card should stay awake for it~~ — **decided
   2026-09-05**: `amdgpu.runpm=1` (BACO), not a curve ([[msa2-gpu-fan-control]]; see the status
   line's amendment and `hosts/msa2/dgpu.md`).
2. ~~Which GPU transcodes, and the by-path binding~~ — **decided 2026-09-05**: the iGPU, bound
   by PCI address; the amendment above ([[jellyfin-gpu-device-pin]]).
3. ~~The first compute workload's shape (lane, image, device grant)~~ — **answered
   2026-09-06 for every workload by [0083](0083-gpu-consumer-shape.md)**: the grant is the
   by-path render node plus `/dev/kfd` and nothing else, in one of three lane dialects; the
   hold, the fallback, the contention rule, the watch and where weights live are decided
   there. *Which* workload goes first, and what it runs, stays open — it belongs to
   [[transcription-future]] and [[tts-future]], not here.
