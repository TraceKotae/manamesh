{ ... }:
# kopia — weak CPU, ECC RAM, 2×8TB. Backup target: hosts the Kopia repo and runs
# the host-NetBird agent only — no service pods (ADR-0011/0016).
{
  networking.hostName = "kopia";
  disko.devices.disk.main.device = "/dev/nvme0n1";
}
