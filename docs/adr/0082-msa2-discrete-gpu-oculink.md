# 82. msa2 gains a discrete GPU: Radeon AI PRO R9700 over OCuLink, the kernel-only host posture

- Status: Accepted — the card was chosen by Daniel on 2026-08-31 (the research and the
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
3. **Runtime power management stays at the driver's default.** The card enters D3cold within
   seconds of idle and wakes on demand; every wake in the bring-up worked. The research's
   candidate parameters (`amdgpu.runpm=0`, `pcie_aspm=off`) are recorded as *not applied*, with
   the measured reason below, and the conditions that would reopen them.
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
| Power | D3cold at idle (BOCO); 10 W package awake-idle; 94 W right after the matmuls; junction 29–36 °C |
| Fan at awake-idle | 30 % duty, ~1950 rpm (blower) — the reason for decision 2 |
| PCIe correctable errors | 15 across the first boot's session, **all within 0.2 s of a D3cold wake** (link retrain); 0 at the second boot's init; 0 during a 24 GiB upload and the matmuls; no uncorrectable, no link-down |
| Dock | forced mode survives its own mains loss; the card powers up when the host POSTs; no button press needed (Daniel, measured on a plug-pull) |

## Consequences

- **Enumeration order flipped, and it is not stable.** With the card in, the R9700 took
  `renderD128` and the iGPU moved to `renderD129`, and `card0`/`card1` swapped between the two
  boots of the day. Jellyfin's device grant names `renderD128`, so **Jellyfin transcodes on the
  R9700 today by accident** — it works, the card has every entrypoint the iGPU has and AV1
  encode on top, but nobody chose it. Fixing the binding and choosing the transcoder is
  [[jellyfin-gpu-device-pin]].
- **The iGPU stays for now.** AMD documents that ROCm may crash when an AMD iGPU is
  enumerable beside the compute card; nothing of the sort was observed in the bring-up
  (rocminfo lists both agents, torch used the R9700 by explicit selection). Retiring the 610M
  in BIOS waits until the R9700 is the transcoder on purpose and proven under a real stream.
- **A kernel-parameter change waits for a boot.** The deploy loop live-switches
  `dgpu.nix` (nothing in kernel/initrd/kernel-modules changes), the new command line applies at
  the next reboot, and until then `booted-system` ≠ `current-system`. The fan-control session
  owns that reboot.
- **Idle cost is small.** The card sleeps in D3cold between uses; the dock's supply and the
  card's standby are what remain at the wall. Measure it against `power.nix`'s Shelly plug
  before quoting a number.
- **One residual unknown about power cuts.** A simultaneous mains loss to dock and host was
  not tested: whether msa2 returns is the BIOS AC Loss setting, and whether the dock is ready
  by the time msa2 enumerates PCIe is a race not yet run.
- **The old heuristics for "eGPU trouble" are recorded as candidates, not defaults.**
  `amdgpu.runpm=0` and `pcie_aspm=off` go in only on evidence: a wake that fails, or
  correctable errors appearing under load rather than at retrain. Both are one-line changes
  to `dgpu.nix` plus a reboot.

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

## Open decisions (each a task under [[msa2-gpu]])

1. The fan curve, zero-RPM and whether the card should stay awake for it —
   [[msa2-gpu-fan-control]].
2. Which GPU transcodes, and the by-path binding — [[jellyfin-gpu-device-pin]].
3. The first compute workload's shape (ComfyUI or its successor; lane, image, device grant)
   — [[gpu-workload-service]].
