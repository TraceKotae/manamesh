{ ... }:
# msa2 mounts the NAS `tank` over the mesh (ADR-0014). NFSv4.2; `nconnect` opens
# several TCP flows so storage isn't bottlenecked on a single WireGuard-pinned
# crypto core. The mount is an automount gated on the NetBird client: boot never
# blocks on the mesh, and the first access (a pod bind-mount, a backup run) brings
# it up. nas is the v4 pseudo-root (fsid=0), so the device is `nas:/`.
{
  fileSystems."/tank" = {
    device = "100.94.1.94:/"; # nas mesh IP, NFSv4 pseudo-root
    fsType = "nfs";
    options = [
      "nfsvers=4.2"
      "nconnect=8"        # parallel TCP flows across crypto cores (ADR-0014)
      "hard"              # never silently drop writes; retry until the server returns
      "noatime"
      "_netdev"
      "x-systemd.automount"
      "x-systemd.idle-timeout=600"
      "x-systemd.mount-timeout=30"
      "x-systemd.requires=netbird-mesh.service"
      "x-systemd.after=netbird-mesh.service"
    ];
  };
}
