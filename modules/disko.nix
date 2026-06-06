{ lib, ... }:
# Single boot disk, GPT, ESP + ext4 root. No ZFS here — the data ZFS mirrors on
# nas/kopia arrive in Phase 4 (ADR-0014). `device` is set per host in
# hosts/<host>/configuration.nix. On nas/kopia this targets ONLY the boot SSD;
# the tank disks are handled separately.
{
  disko.devices.disk.main = {
    type = "disk";
    device = lib.mkDefault "/dev/nvme0n1";
    content = {
      type = "gpt";
      partitions = {
        ESP = {
          type = "EF00";
          size = "512M";
          content = { type = "filesystem"; format = "vfat"; mountpoint = "/boot"; mountOptions = [ "umask=0077" ]; };
        };
        root = {
          size = "100%";
          content = { type = "filesystem"; format = "ext4"; mountpoint = "/"; };
        };
      };
    };
  };
}
