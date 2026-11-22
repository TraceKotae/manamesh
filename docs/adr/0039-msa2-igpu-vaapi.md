# 39. msa2 integrated GPU (Radeon 610M) as a shared VAAPI host capability

- Status: Accepted (amended by 0082 — the deferred discrete GPU arrived 2026-09-05; the
  transcoder choice it left open is settled below, **for this iGPU**, and the 610M's
  retirement is therefore off the table)
- Date: 2026-06-26
- Deciders: Daniel
- Amended 2026-08-31 ([[service-shape-migrate-jellyfin]], ADR-0080): the per-consumer
  opt-in contract gains its **lane-1 form** — an nspawn container opts in with
  `allowedDevices` + a `/dev/dri` bind on the container (the `container@`
  unit is `DevicePolicy=closed`), `hardware.graphics.enable` INSIDE (the Mesa/VAAPI
  userspace — a bare node gives "no VA display", measured), and `render`-group membership
  (gid 303, the static id on both sides of the boundary). The pod form (compose
  `devices:` + `group_add: 303`) remains for lane-2 consumers. First lane-1 consumer:
  jellyfin (`app/jellyfin/container.nix`), proven by a real VAAPI encode in the jfspike
  spike before the service moved.
- **Amended 2026-09-05** ([[jellyfin-gpu-device-pin]], ADR-0082 open decision 2 —
  Daniel's call): **this iGPU is the estate's video transcoder, and stays.** With a
  32 GB R9700 in the box the question was live, and the answer is that a 2-CU VCN 3.1.2
  engine is more than enough for Jellyfin's work — exactly the capability this ADR bought —
  and a media server has no business waking a 300 W compute card on every restart, which it
  did. Three consequences the original text did not have:
  1. **A consumer names its GPU by PCI address, never by number** —
     `/dev/dri/by-path/pci-0000:01:00.0-render` is this iGPU. The card's arrival took
     `renderD128` from it and silently moved Jellyfin onto the R9700 for a day, with nothing
     red: both are valid nodes and both transcode. systemd `stat()`s a `DeviceAllow` path so
     it follows the symlink (measured, with a negative control) — no udev rule or resolver is
     needed, and `flake.nix`'s `gpu-device-by-path` check now refuses a number estate-wide.
  2. **The lane-1 contract has three halves, not two.** Besides `allowedDevices` and the
     `/dev/dri` bind, a service module may write a *second* `DeviceAllow` onto its own unit
     inside the container from an option of its own — `services.jellyfin`'s
     `hardwareAcceleration.device` does. Spell the node once and let both halves read it.
  3. **The pod form cannot choose a GPU.** `devices: [ /dev/dri:/dev/dri ]` passes the whole
     directory, so a pod consumer gets both cards. With two GPUs in the box that is a real
     difference: a pod that wants only the iGPU maps the single by-path node, or moves to
     lane 1. It matters first for [[nextcloud-previews]].
  Retiring the 610M in BIOS — which ADR-0082 had left waiting on this choice — is therefore
  **not happening**: it is the transcoder. See that ADR for what that costs.
- **Amended 2026-11-22** ([[jellyfin-docker]]): jellyfin, the lane-1 form's first consumer, is a
  pod again, and its grant is the pod form at its narrowest — the iGPU's by-path node alone, in
  compose's long syntax (ADR-0083 decision 1), plus `group_add: 303`; the VAAPI userspace is the
  image's own (jellyfin-ffmpeg's libva and Mesa's radeonsi driver), not the host's. One fact the
  pod form needs that neither earlier form showed, measured on msa2 that day: **inside, the node
  must also exist under its kernel name.** libdrm, under libva, takes a node for a render node
  only when `/dev/dri/<the name sysfs gives it>` exists, so the iGPU mapped in as `renderD128`
  while the host calls it `renderD129` opened no VA display at all, and under its own name it
  decoded and encoded. That name is probe order, so it is resolved from the by-path link at each
  start and never written down; the by-path name goes in beside it for the consumer's own config
  (`app/jellyfin/compose.yaml`). The lane-1 form keeps no consumer and stays as written for the
  next one.

## Context

msa2 — the Ryzen 9 9955HX mini-workstation that runs every service pod (ADR-0016) — has an
integrated AMD GPU: "Granite Ridge" / Radeon 610M, an RDNA2 2-CU part at PCI `1002:13c0`, whose
VCN 3.1.2 media engine can do hardware video transcoding. It is currently dark. The `amdgpu` driver
auto-loads and matches the device, but a headless msa2 ships no firmware
(`hardware.enableRedistributableFirmware` is off; `/run/current-system/firmware` is empty), so the
driver cannot initialise the GPU — there is no `/dev/dri`, and nothing on the estate has ever done
hardware video (Whisper transcribes on pinned CPU cores; Nextcloud's preview ffmpeg, ADR-0036, is
CPU-only).

A media server (Jellyfin) is the near-term driver. Hardware transcode lets it both rescue
incompatible codecs and — more important on a mesh — *down-scale a stream to fit msa2's home upload*
for a remote viewer, work that is heavy in software (especially 4K/HEVC with HDR tone-mapping) and
would compete for cores the estate uses elsewhere. But the render node is a generic host capability,
not a Jellyfin feature: once it exists, Nextcloud previews and any future media work can use it too.
So the decision is recorded on its own, decoupled from any single service.

## Decision

Enable the iGPU as a **shared host capability on msa2 only**, in a dedicated `hosts/msa2/igpu.nix`:

- `hardware.enableRedistributableFirmware = true` — installs `linux-firmware`. The pinned snapshot
  (20260519) contains the exact blobs this iGPU requests; verified present before merge:
  `gc_10_3_6_*`, `vcn_3_1_2`, `dcn_3_1_6_dmcub`, `sdma_5_2_*`, `psp_13_0_5_*`.
- `hardware.graphics.enable = true` — the Mesa `radeonsi` VAAPI userspace and the `/dev/dri` udev /
  `render`-group plumbing.
- `libva-utils` in `systemPackages` for `vainfo` (bring-up validation + future diagnosis).

This is host-level **by necessity** — GPU firmware and the kernel DRM driver can only live on the
host; a container cannot carry them. It is **not** a host-installed *service*: it adds only inert
firmware, a userspace library, and a device node — no daemon, no network surface, no routing layer —
so it does not erode the "msa2 runs services only as pods" posture (cf. ADR-0037). The capability
**grants nothing to containers by itself**: a pod that wants the iGPU must additionally pass
`devices: [ /dev/dri ]` and join the `render` group in its own compose, tracked per service.

Capability matrix (RDNA2 / VCN 3.1.2): **HEVC + H.264 decode and encode; VP9 + AV1 decode only.**
No AV1 *encode* — that needs RDNA3+ or a discrete card (e.g. Intel Arc), which remains the only
reason to add a dGPU later.

## Consequences

- **Bind happens on boot.** amdgpu is already loaded, so a plain `switch` installs the firmware but
  will not rebind the driver. The render node appears after the next reboot of msa2 (or a manual
  `modprobe -r amdgpu && modprobe amdgpu`, possible only because the driver currently holds zero
  devices). Rebooting msa2 restarts every pod (~3 min estate blip).
- **Boot-hang caveat (Granite Ridge).** A known bug (Ubuntu #2126854 and corroborating
  Proxmox/Arch reports) is that `1002:13c0` is a *phantom* VGA device on some Ryzen 9000 boards:
  with firmware present, amdgpu init times out and the machine **freezes on boot**. msa2 is a
  Minisforum MS-A2, where the iGPU is real and drives the physical display outputs (other MS-A2
  owners run it under Linux), so a clean init is expected — but msa2 runs the whole estate and a
  boot hang needs console recovery. Mitigation: before this lands as permanent boot config, the
  firmware load is proven **live** on msa2 (realise `linux-firmware`, point the kernel firmware path
  at it, `modprobe` the driver, confirm `/dev/dri`), so the reboot is known-safe. If a future
  kernel/firmware bump regresses, boot the previous NixOS generation (firmware-less = the current
  known-good state).
- **Validation gate.** `vainfo --display drm --device /dev/dri/by-path/pci-0000:01:00.0-render`
  must list the VLD (decode) and EncSlice (encode) entrypoints for H.264/HEVC. That is the gate
  for declaring the capability live. (Written `renderD128` until 2026-09-05, when that number
  became the discrete card — the by-path name is the one that keeps meaning this GPU. Re-run
  with the R9700 present: H264 + HEVC + HEVC10 VLD *and* EncSlice, VP9 + AV1 decode — unchanged.)
- Adds `linux-firmware` (all redistributable blobs, a few hundred MB) to msa2's closure — inert; the
  only driver that was firmware-starved, and therefore the only one affected, is amdgpu.
- No mesh, DNS, secret, or backup surface — purely a host hardware-enablement change.

## Alternatives considered

- **Leave it CPU-only.** Rejected: the Ryzen 9 can software-transcode a few 1080p streams, but 4K
  HEVC/HDR is marginal in real time and burns cores the estate uses elsewhere; the iGPU is free
  capacity already in the box.
- **Scope the firmware to just amdgpu** (a `linux-firmware` override / `hardware.firmware`).
  Rejected as premature optimisation: `enableRedistributableFirmware` is the idiomatic, low-surprise
  option and the extra blobs are inert. Revisit only if closure size ever matters.
- **Add a discrete GPU (Intel Arc).** Deferred: the only thing the built-in VCN cannot do is AV1
  *encode*. Revisit if AV1 encode or much heavier parallel 4K throughput is wanted; until then a
  dGPU adds cost, power, and a PCIe/driver surface for no needed capability.
- **Enable the iGPU on other hosts.** N/A: only msa2 has this iGPU and runs the pods; nas/kopia/Pi
  stay firmware-minimal.
