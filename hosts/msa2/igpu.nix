{ pkgs, ... }:
# msa2's integrated GPU as a SHARED host capability — a /dev/dri render node + VAAPI, available to
# any pod that opts in (Jellyfin transcode, Nextcloud's preview ffmpeg, future media work). ADR-0039.
#
# The hardware: AMD "Granite Ridge" iGPU (Radeon 610M, RDNA2 2-CU, PCI 1002:13c0) built into the
# Ryzen 9 9955HX. Its VCN 3.1.2 media engine does HEVC + H.264 decode AND encode, plus VP9 + AV1
# decode — but NO AV1 encode (that needs RDNA3+/a discrete card — since 2026-09-05 the box has one,
# dgpu.nix / ADR-0082; which GPU transcodes is [[jellyfin-gpu-device-pin]]).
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
# form per lane: a POD needs `devices: [ /dev/dri:/dev/dri ]` + `group_add` of the render gid in
# its own compose; a LANE-1 CONTAINER needs `allowedDevices` (renderD128) + a `/dev/dri` bind on
# the container, `hardware.graphics.enable` INSIDE (the Mesa/VAAPI userspace), and render-group
# membership for its service user — app/jellyfin/container.nix is the exemplar.
{
  hardware.enableRedistributableFirmware = true;
  hardware.graphics.enable = true;

  # `vainfo` — validate the render node post-reboot (decode/encode entrypoints) and future diagnosis.
  environment.systemPackages = [ pkgs.libva-utils ];
}
