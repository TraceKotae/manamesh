{ config, lib, ... }:
# ZFS enablement for the storage hosts (nas, kopia) — ADR-0014. Imported only by
# those two; msa2 stays single-disk (no ZFS). The data mirrors themselves are
# described per-host in hosts/<host>/tank.nix (disko) and exposed as the flake
# outputs diskoConfigurations.tank-<host>, so the ONE-TIME create touches only the
# data disks (sda/sdb), never the boot NVMe. This module is the shared substrate:
# the ZFS kernel module, a unique hostId, and scrub hygiene.
let
  # REQUIRED by ZFS and must be unique per host (it is recorded in the pool at
  # create/import; a mismatch forces manual import). Derived from each machine-id,
  # which is already distinct — keep these fixed for the life of the host.
  hostIds = {
    nas = "45d480db";
    kopia = "feb543dc";
  };
in {
  boot.supportedFilesystems.zfs = true;
  boot.zfs.forceImportRoot = false; # not root-on-zfs; never force-import the rootfs pool

  networking.hostId = hostIds.${config.networking.hostName};

  # Single mounter for the data pool (ADR-0014). disko emits fstab/`zfsutil` mount
  # units for every declared dataset (tank, tank/<svc>), and systemd orders them by
  # path nesting. NixOS ALSO ships `zfs-mount.service` (`zfs mount -a`), which mounts
  # the same canmount=on datasets — the two race at boot. When `zfs mount -a` wins,
  # the fstab `tank.mount` hits "dataset is busy", fails, and takes down local-fs.target
  # → emergency mode (nas, 2026-06-11: a kernel/ZFS bump's reboot tipped the latent race).
  # Disabling the generic mounter leaves the deterministic per-dataset units as the only
  # mounter. Every dataset must be declared in tank.nix (it already is) — a live-created
  # but undeclared dataset would no longer auto-mount, which matches the create-then-declare
  # onboarding flow (new-service-onboarding.md §3).
  systemd.services.zfs-mount.enable = false;

  # Integrity hygiene (scrub/self-heal the mirror), NOT off-host durability — that
  # is Kopia (ADR-0011). Monthly is ample for a 2-disk mirror.
  services.zfs.autoScrub = {
    enable = true;
    interval = "monthly";
  };
}
