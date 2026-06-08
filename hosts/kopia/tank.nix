{
  # kopia `tank` — 2×8TB IronWolf mirror holding the Kopia repository (ADR-0011/0014).
  # ECC RAM + scrubbable ZFS guard long-term backup integrity. Disks pinned by stable
  # by-id. Imported by the kopia nixosConfiguration (→ mounts /tank and /tank/kopia)
  # AND exposed as flake diskoConfigurations.tank-kopia (create touches only sda/sdb).
  #
  # The repo holds opaque, client-encrypted, already-compressed Kopia blobs — so lz4
  # just auto-skips them; recordsize=1M suits the large pack files.
  disko.devices = {
    disk = {
      tank0 = {
        type = "disk";
        device = "/dev/disk/by-id/ata-ST8000VN004-3CP101_WWZA5TZ2";
        content = {
          type = "gpt";
          partitions.zfs = {
            size = "100%";
            content = { type = "zfs"; pool = "tank"; };
          };
        };
      };
      tank1 = {
        type = "disk";
        device = "/dev/disk/by-id/ata-ST8000VN004-3CP101_WWZA4KTP";
        content = {
          type = "gpt";
          partitions.zfs = {
            size = "100%";
            content = { type = "zfs"; pool = "tank"; };
          };
        };
      };
    };
    zpool.tank = {
      type = "zpool";
      mode = "mirror";
      options.ashift = "12";
      rootFsOptions = {
        compression = "lz4";
        atime = "off";
        xattr = "sa";
        acltype = "posixacl";
        "com.sun:auto-snapshot" = "false";
      };
      mountpoint = "/tank";
      datasets.kopia = {
        type = "zfs_fs";
        mountpoint = "/tank/kopia";
        options.recordsize = "1M";
      };
    };
  };
}
