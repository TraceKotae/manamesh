{ ... }:
# nas — weak-but-1G-capable CPU, 2×8TB Ironwolf. Storage box: serves NFS over the
# overlay and runs the host-NetBird agent only — no service pods (ADR-0014/0016).
{
  imports = [
    ../../modules/storage-zfs.nix # ZFS module + hostId (ADR-0014)
    ./tank.nix                    # the 2×8TB `tank` mirror (disko) → mounts /tank
    ./nfs.nix                     # NFSv4.2 export of /tank to msa2 (ADR-0014)
  ];

  networking.hostName = "nas";
  disko.devices.disk.main.device = "/dev/nvme0n1";

  # Stagger GitOps switches so a build-passing-but-runtime-broken deploy can't take
  # all three hosts down at once (ADR-0018). msa2=0, nas=90, kopia=180.
  manamesh.deployPull.splaySeconds = 90;

  # Storage health gate (ADR-0014): if a deploy fails to import/mount the tank mirror,
  # roll back rather than leave the NFS server brain-dead.
  manamesh.deployPull.extraHealthChecks = "zpool list -H tank >/dev/null; mountpoint -q /tank";
}
