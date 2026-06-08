{ ... }:
# msa2 — Ryzen 9 / 2TB NVMe. Hosts every service pod (ADR-0016).
{
  imports = [
    ./services.nix
    ./storage.nix # NFS mount of the NAS tank over the mesh (ADR-0014)
  ];

  networking.hostName = "msa2";
  disko.devices.disk.main.device = "/dev/nvme0n1";

  # Storage health gate (ADR-0014): the NAS tank automount must survive a deploy.
  manamesh.deployPull.extraHealthChecks = "systemctl is-active --quiet tank.automount";
}
