{ ... }:
# nas — weak-but-1G-capable CPU, 2×8TB Ironwolf. Storage box: serves NFS over the
# overlay and runs the host-NetBird agent only — no service pods (ADR-0014/0016).
{
  networking.hostName = "nas";
  disko.devices.disk.main.device = "/dev/nvme0n1";
}
