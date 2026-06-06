{ pkgs, lib, ... }:
# Minimal "blank NixOS box" baseline (post-OpenZiti). Interim — the real repo layout
# follows the new ADRs. Entry is the daniel@mainpc SSH key; NetBird is layered on later.
{
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;
  # Broad enough to boot standard UEFI mini-PCs off NVMe/SATA/USB.
  boot.initrd.availableKernelModules = [
    "nvme" "ahci" "xhci_pci" "ehci_pci" "usbhid" "usb_storage" "sd_mod" "sr_mod" "rtsx_pci_sdmmc"
  ];

  networking.useDHCP = lib.mkDefault true;

  services.openssh = {
    enable = true;
    settings.PasswordAuthentication = false;
    settings.PermitRootLogin = "prohibit-password";
  };
  users.users.root.openssh.authorizedKeys.keys = [
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILBnQGQv6COYBStsceXIwuGEFytR/IL8XRC/S0iMISAC daniel@mainpc"
  ];

  nix.settings.experimental-features = [ "nix-command" "flakes" ];
  environment.systemPackages = with pkgs; [ git vim ];
  time.timeZone = "Europe/Berlin";
  system.stateVersion = "25.11";
}
