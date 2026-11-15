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

  # A landing never restarts the pool's import unit. NixOS names every dataset's mount in that
  # unit (`Before=`) and makes each mount require it, so declaring ONE more dataset changes the
  # unit — and the switch stops and starts a changed unit, which takes every mount of the pool down
  # with it: systemd unmounts each dataset, the busy ones refuse and an idle one really goes, until
  # the unit is started again. [Measured on nas, 2026-09-17 16:54:30Z, when tank/imagegen's
  # declaration landed: "stopping the following units: … zfs-import-tank.service", nine unmounts
  # tried, eight refused with "target is busy", tank/manyfold unmounted and mounted again two
  # seconds later.] What that can cost is inferred, not seen: a pod on msa2 that binds a folder of
  # an idle dataset inside those two seconds meets the bare mountpoint, and docker makes the folder
  # it misses — in the pool's root, under the mount that returns. The import is a one-shot that stays
  # "active (exited)", so leaving it alone loses nothing: a new dataset's mount is started by
  # local-fs.target as before, and a boot runs the new unit. The switch reads the flag off the NEW
  # unit (switch-to-configuration-ng, handle_modified_unit), so it holds from the landing that
  # brings it. Both storage hosts name their pool `tank` (hosts/<host>/tank.nix).
  systemd.services.zfs-import-tank.restartIfChanged = false;

  # Integrity hygiene (scrub/self-heal the mirror), NOT off-host durability — that
  # is Kopia (ADR-0011). Monthly is ample for a 2-disk mirror. The pool check reds a pool whose
  # last scrub finished more than 65 days ago (modules/pool-health-check.nix, Daniel's 65): one
  # missed month stays green and a second reds, so a change of interval here moves that limit too.
  services.zfs.autoScrub = {
    enable = true;
    interval = "monthly";
  };
}
