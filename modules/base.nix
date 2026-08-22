{ pkgs, lib, ... }:
# Baseline shared by every manamesh host: boot, key-only SSH, Nix flakes, basics.
# Per-host hardware/hostname live in hosts/<host>/; service pods come from
# modules/service-pod.nix. (Entry is the daniel@mainpc SSH key; NetBird is layered
# on in Phase 2.)
{
  boot.loader.systemd-boot.enable = true;
  # Bound the ESP, not the rollback: estate-gc (below) governs which GENERATIONS
  # survive; this only caps how many get boot-menu entries (kernels+initrds are
  # copied onto the ESP per unique kernel — unbounded since June, nas/kopia
  # carry every generation ever). 20 menu entries is far deeper than any real
  # boot-time rollback; older retained generations stay switchable via nix-env.
  boot.loader.systemd-boot.configurationLimit = 20;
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

  # Every host joins the mesh on the infra plane (ADR-0004); each host's own
  # one-off setup key sits at this path (interim — sops in Phase 3).
  manamesh.netbirdHost.enable = true;

  # GitOps pull loop (ADR-0018): every host converges on the `deploy` branch.
  # OFF until the keyed bootstrap — flip to true ONLY once each host's read-only
  # GitHub deploy key is in secrets/hosts/<host>.yaml, or sops activation fails
  # (and an interim `nixos-rebuild --target-host` would break too). One-line switch.
  manamesh.deployPull.enable = true; # gitops loop live on all hosts (bootstrapped 2026-06-08)

  # The trigger half of the same loop (ADR-0008 amendment 2026-08-09): subscribe to the
  # forge's deploy poke so a merge converges in seconds instead of waiting out the timer.
  # Fleet-wide like the pull it starts — a host that missed the poke is not a special
  # case, it just converges on the fallback tick.
  manamesh.deployPoke.enable = true;

  # Weekly GC, one clock fleet-wide (ADR-0079): 90d + always current-plus-one for
  # nix generations, then the store; msa2 adds the docker image prune in its own
  # config. Before this, only msa2 GC'd at all — nas/kopia had accumulated every
  # generation since June.
  manamesh.estateGc.enable = true;

  # sops-nix: each host decrypts its own secrets unattended using its SSH host key
  # (converted to an age identity); recipients live in the root .sops.yaml (ADR-0009).
  sops.age.sshKeyPaths = [ "/etc/ssh/ssh_host_ed25519_key" ];
}
