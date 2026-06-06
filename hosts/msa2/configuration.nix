{ ... }:
# msa2 — Ryzen 9 / 2TB NVMe. Hosts every service pod (ADR-0016).
{
  imports = [ ./services.nix ];

  networking.hostName = "msa2";
  disko.devices.disk.main.device = "/dev/nvme0n1";
}
