{
  # nas `tank` — 2×8TB IronWolf mirror for bulk / NFS data (ADR-0014). Disks pinned
  # by stable by-id (never /dev/sdX, which can renumber). This file is imported by the
  # nas nixosConfiguration (→ generates the fileSystems that mount /tank) AND exposed
  # as flake diskoConfigurations.tank-nas, so `disko --mode … --flake .#tank-nas`
  # creates ONLY these two disks — the boot NVMe is untouched.
  #
  # recordsize=1M suits large bulk files; DBs are NEVER here (they live on msa2 NVMe).
  # lz4 is near-free on this weak CPU and auto-skips already-compressed media.
  disko.devices = {
    disk = {
      tank0 = {
        type = "disk";
        device = "/dev/disk/by-id/ata-ST8000VN004-3CP101_WP02TH74";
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
        device = "/dev/disk/by-id/ata-ST8000VN004-3CP101_WWZB2WSN";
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
        recordsize = "1M";
        atime = "off";
        xattr = "sa";
        acltype = "posixacl";
        "com.sun:auto-snapshot" = "false";
      };
      mountpoint = "/tank";
    };
  };
}
