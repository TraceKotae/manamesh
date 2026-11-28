{ pkgs, ... }:
# msa2's integrated GPU as a SHARED host capability — a /dev/dri render node + VAAPI, available to
# any pod that opts in (Jellyfin transcode, Nextcloud's preview ffmpeg, future media work). ADR-0039.
#
# The hardware: AMD "Granite Ridge" iGPU (Radeon 610M, RDNA2 2-CU, PCI 1002:13c0) built into the
# Ryzen 9 9955HX. Its VCN 3.1.2 media engine does HEVC + H.264 decode AND encode, plus VP9 + AV1
# decode — but NO AV1 encode (that needs RDNA3+/a discrete card — since 2026-09-05 the box has one,
# dgpu.nix / ADR-0082). THIS is the estate's transcoder, decided 2026-09-05 and not by default:
# jellyfin binds it by PCI address and the R9700 is denied to it, so a media server can no
# longer wake the big card ([[jellyfin-gpu-device-pin]]; ADR-0039 §Amendment). The 610M
# therefore never leaves the box.
#
# Why two options is all it takes: amdgpu already auto-loads and matches the device, but a headless
# msa2 ships NO firmware, so the driver can't initialise the GPU and there is no /dev/dri.
#   - enableRedistributableFirmware installs linux-firmware, incl. the verified gc_10_3_6 /
#     vcn_3_1_2 / dcn_3_1_6 / psp_13_0_5 blobs this iGPU requests (pinned snapshot 20260519).
#   - hardware.graphics.enable adds the Mesa radeonsi VAAPI userspace + the /dev/dri udev / render
#     group plumbing.
#
# BIND HAPPENS ON BOOT: amdgpu is already loaded, so a plain `switch` won't rebind it — the render
# node appears after the next reboot (or a manual `modprobe -r amdgpu && modprobe amdgpu`, possible
# only because the driver currently holds zero devices). See ADR-0039 for the bring-up procedure and
# the Granite-Ridge boot-hang caveat.
#
# HOST-ONLY: this grants nothing to containers by itself. The opt-in contract (ADR-0039) has a
# form per lane: a POD names this node by PCI address in compose's long syntax (`source:` the
# by-path name, `target:` its kernel name, which the pod's unit resolves before each start —
# `renderNodes` in modules/service-pod.nix; a number there is probe order) + `group_add` of the
# render gid, and brings its own
# VA userspace in its image — app/jellyfin/compose.yaml is the exemplar since 2026-11-22; never
# `/dev/dri:/dev/dri`, which hands a pod both GPUs. A LANE-1 CONTAINER needs `allowedDevices` + a
# `/dev/dri` bind on the container, `hardware.graphics.enable` INSIDE (the Mesa/VAAPI userspace),
# and render-group membership for its service user (app/jellyfin/container.nix was the exemplar
# until 2026-11-22; ADR-0039's 2026-08-31 amendment keeps the form).
#
# NAME THE DEVICE BY PCI ADDRESS, never by number: `/dev/dri/by-path/pci-0000:01:00.0-render` is
# this iGPU, `pci-0000:06:00.0-render` the R9700. renderD<n>/card<n> are probe order, and the
# card's arrival moved them under a live grant (ADR-0082 decision 4; flake.nix's
# `gpu-device-by-path` check now refuses a number in any unit, inside a container or out).
# ⚠ THE POD FORM CANNOT DO THIS. `devices: [ /dev/dri:/dev/dri ]` passes the whole directory, so
# a pod consumer gets BOTH GPUs and cannot pick one — with two cards in the box that is a real
# difference, not a formality. A pod that wants only the iGPU names the node it wants
# (compose LONG syntax: `- source: /dev/dri/by-path/…-render` + `target:` + `permissions:` —
# the short `a:b` form cannot carry a source with colons in it, and a BDF is full of them;
# measured 2026-09-06, ADR-0083 decision 1) or moves to lane 1; it matters first for
# [[nextcloud-previews]].
{
  hardware.enableRedistributableFirmware = true;
  hardware.graphics.enable = true;

  # `vainfo` — validate the render node post-reboot (decode/encode entrypoints) and future diagnosis.
  environment.systemPackages = [ pkgs.libva-utils ];
}
