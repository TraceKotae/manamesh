{ config, pkgs, lib, estate-lib, ... }:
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
  # dhcpcd takes every interface it is not told to leave, and docker makes a host-side veth for
  # each container: on msa2 it asked every one for a lease, an IPv6 router and a 169.254 address,
  # and segfaulted (ipv6nd_expire) seconds after one went away — at each of the mesh canary's
  # five-minute restarts ([[dhcpcd-veth-segfault-loop]]). NixOS's own modules deny the interfaces
  # they make this way (netbird's wt0, the containers' ve-*); docker's does not, and docker's
  # bridges dhcpcd never took. ⚠ A change to this list would restart dhcpcd on a live switch, so
  # it stages by itself and owes each host it changes a reboot (deploy-pull's switch refusal).
  networking.dhcpcd.denyInterfaces = lib.mkIf config.virtualisation.docker.enable [ "veth*" ];

  services.openssh = {
    enable = true;
    settings.PasswordAuthentication = false;
    # NixOS's default is yes: PAM's keyboard-interactive is the second password door, shut
    # before root's console password (below) gave it anything to ask for. The five box
    # repos set the same.
    settings.KbdInteractiveAuthentication = false;
    settings.PermitRootLogin = "prohibit-password";
    # A mesh door (below) — the module's default opens it on every interface.
    openFirewall = false;
  };
  # ⭐ A host takes the mesh's port from the LAN and nothing else (ADR-0068 amendment #6).
  # What it took before were the firewall module's defaults — sshd and ping on every
  # interface, beside the mesh's udp/51820 (netbird-host.nix) — chosen by nobody. With no
  # LAN door left, an admin reaches a host over the mesh or at its console (Daniel,
  # 2026-10-14). Mesh traffic never meets nixos-fw: NetBird puts `-i wt0 -j ACCEPT` at the
  # head of INPUT at runtime and filters with an nftables manager of its own, so the wt0
  # line is the fallback the other mesh doors carry (nas's nfs.nix, kopia.nix), not a
  # second boundary.
  # The gate walks every host's rendered firewall and reds on any other LAN-side accept
  # (flake check host-lan-accept-test, base/test_lan_accept.py).
  networking.firewall.allowPing = false;
  networking.firewall.interfaces.wt0.allowedTCPPorts = config.services.openssh.ports;
  # ⭐ What a host forwards: nothing a rule does not allow (ADR-0068 #11). FORWARD's policy is
  # DROP in both families, so a packet from the LAN that no rule claims is dropped, not handed
  # on — on msa2 that was a new connection from the LAN to a lane-1 container's cable. What
  # should cross has an accept of its own: docker's chains for the pods, MANAMESH-VETH-FWD for
  # the cables (hosts/msa2/container-nat.nix), NetBird's two wt0 lines for the mesh. nas and
  # kopia forward nothing and start from the refusal the day they do. The firewall sets it at
  # every start and reload, and nothing restores ACCEPT on a stop, so a host fails closed; the
  # gate walks it in every host's rendered firewall, and msa2 reads every box's back.
  networking.firewall.extraCommands = ''
    ip46tables -P FORWARD DROP
  '';
  # The two admin stations (ADR-0089). Both keys are passphrase-less by design: NixMain's disk is
  # plain, and nixsurfer's key lives inside a store only a YubiKey touch opens (its own ADR-0022),
  # so what guards each is the machine, not a typed secret. Revoking a lost Surface is deleting its
  # line in ./admin-keys.nix plus its peer — no manamesh secret is re-keyed, because nixsurfer
  # decrypts with the YubiKey and never became a sops recipient. The installer stick
  # (tools/installer-stick.nix) reads the same file.
  users.users.root.openssh.authorizedKeys.keys = import ./admin-keys.nix;
  # root LINGERS ([[deploy-switch-session-race]]). Agents log in here all day — msa2's root
  # manager started 158 times on 2026-09-08 — and every one-shot login starts and tears down
  # user@0.service; a switch that lands inside a teardown fails its user activation (status
  # 4) and the apply quarantines a sha that was never at fault (msa2, 2026-09-06: a docs-only
  # commit, no deploys estate-wide for two hours). A lingering manager never tears down.
  # Cost, measured on nas's lingering reboottrigger: ~14 MB and one D-Bus broker.
  # modules/deploy-pull.nix asserts this for every account ssh can log into.
  users.users.root.linger = true;

  # ⭐ The physical way in (Daniel, 2026-10-14 — ADR-0068 #8; nixci's shape, ADR-0070 §7).
  # With no LAN door left, a host whose mesh is down is reached at its keyboard: root logs
  # in at the console with a password and nowhere else — sshd refuses every password
  # (above). Rescue and emergency mode ask for the same password, where a locked root left
  # them a dead end. Each host's yescrypt hash is its own sops file, named in its
  # configuration.nix (secrets/hosts/<host>-console.yaml) and rendered before users exist;
  # the passphrases are Daniel's, one per host, and never enter this repo. kopia has no
  # display: a graphics card slotted in when it is needed shows the same login.
  # Users are immutable because only then does a declared password reach an account that
  # already exists — with mutableUsers on, update-users-groups.pl keeps the shadow entry it
  # finds and gives a declared hash to new accounts alone, so root would stay locked.
  users.mutableUsers = false;
  sops.secrets.root-password-hash.neededForUsers = true;
  users.users.root.hashedPasswordFile = config.sops.secrets.root-password-hash.path;
  # The gate reds a host that loses the way in or opens a password door: each term is a
  # knob a later change could flip without seeing what it costs.
  assertions = [
    {
      assertion =
        config.console.enable
        && !config.users.mutableUsers
        && config.sops.secrets.root-password-hash.neededForUsers
        && config.users.users.root.hashedPasswordFile == config.sops.secrets.root-password-hash.path;
      message = "${config.networking.hostName}: root keeps its console password (modules/base.nix, ADR-0068 #8) — console.enable, users.mutableUsers = false, and root's hashedPasswordFile from the neededForUsers secret root-password-hash.";
    }
    {
      assertion =
        !config.services.openssh.settings.PasswordAuthentication
        && !config.services.openssh.settings.KbdInteractiveAuthentication
        && builtins.elem config.services.openssh.settings.PermitRootLogin [ "prohibit-password" "no" ];
      message = "${config.networking.hostName}: sshd refuses every password (modules/base.nix, ADR-0068 #8) — PasswordAuthentication and KbdInteractiveAuthentication false, PermitRootLogin prohibit-password or no.";
    }
  ];

  nix.settings.experimental-features = [ "nix-command" "flakes" ];
  # The settings every estate Nix runs with, one copy in estate-lib (ADR-0096's amendment of
  # 2026-11-10, [[nix-http2-off]]): HTTP/2 off, so each download from cache.nixos.org gets a
  # connection of its own instead of all of them waiting behind one that can crawl.
  # And strict reverse-path filtering on the host and in every lane-1 container it declares, which
  # NixOS 26.11 would otherwise make loose (ADR-0068's amendment #13, Daniel: "keep strict").
  # And a unit that a timer starts every 15 minutes or more often — msa2's hub collectors and
  # reporters, each box's health publisher — runs without systemd's lines about each run that goes
  # well, while every line about one that fails stays, and so does what the unit prints itself
  # ([[reduce-log-noise]], estate-lib's quiet-timers.nix says what stays and where a unit's runs are read).
  # And the estate's garbage collector, below, whose module and script live in estate-lib
  # ([[estate-lib-gc]]).
  imports = [ "${estate-lib}/nix-settings.nix" "${estate-lib}/reverse-path.nix" "${estate-lib}/quiet-timers.nix"
              "${estate-lib}/estate-gc.nix" ];
  environment.systemPackages = with pkgs; [ git vim ];
  time.timeZone = "Europe/Berlin";
  system.stateVersion = "25.11";

  # ⭐ Every Python unit narrates unbuffered ([[press-stop-pods-batch]], 2026-09-06). A
  # Python process whose stdout is the journal (a pipe, never a tty) block-buffers it:
  # lines land at exit or every 8 KB, all stamped at the flush, and a unit killed before
  # it exits loses everything since the last one. Measured on msa2: the whole persistent
  # press journal held ZERO `5.2-stop-pods` lines across every full press, and seven
  # `4-staged` polls 30 s apart carried one timestamp — the ladder's durable record ended
  # wherever the buffer happened to fill, because msa2's own 5.8 reboot killed the
  # narrator with the rest unflushed. Fixed for the CLASS, in the manager's own config,
  # so no Python unit — present or future, on any host — can inherit the defect.
  #
  # ⚠ NOT `systemd.globalEnvironment`, which reads like the option for this: nixpkgs
  # merges it into EVERY unit's own `Environment=` lines (nixos/lib/systemd-lib.nix,
  # `env = cfg.globalEnvironment // def.environment`), so the switch that landed it would
  # have rewritten every unit file on every host and restarted them all — dhcpcd and the
  # mesh included, the config-knob restart-footprint trap (what a knob restarts).
  # `DefaultEnvironment` in system.conf is the manager's, re-read on the daemon-reload every
  # switch already does, and changes no unit file. Cost: one write syscall per line, on
  # narrators that write a few hundred lines an hour.
  systemd.settings.Manager.DefaultEnvironment = "PYTHONUNBUFFERED=1";

  # Every host joins the mesh on the infra plane (ADR-0004); each host's own
  # one-off setup key sits at this path (interim — sops in Phase 3).
  manamesh.netbirdHost.enable = true;

  # Every host looks names up through a resolver of its own (ADR-0105): unbound behind resolved,
  # NetBird's names alone keeping a public fallback, a line in the deploy health check (estate-lib's
  # own-resolver.nix, with this repo's addresses in modules/own-resolver.nix). msa2 from 2026-11-30;
  # nas and kopia from ADR-0105's amendment of 2026-12-01, where the module turned resolved on too.
  manamesh.ownResolver.enable = true;
  # The mesh's zone, which resolved sends to NetBird, so no probe name of the row mesh_relays may be
  # in it — handed to the facts nas and kopia write (estate-lib's mesh-relay-facts.nix) and to msa2's
  # look (hosts/msa2/mesh-relay-reporter.nix); estate-lib names no estate domain.
  manamesh.meshRelayFacts.meshZones = [ "manamesh.org" ];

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

  # Weekly GC, one clock fleet-wide (ADR-0079; estate-lib's estate-gc.nix): 90d + always
  # current-plus-one for nix generations, then the store; msa2 adds the docker image prune
  # in its own config. Before this, only msa2 GC'd at all — nas/kopia had accumulated every
  # generation since June. No push: the receipt reaches the wall through hoststats and
  # nas's and kopia's hubstats.
  manamesh.estateGc.enable = true;

  # sops-nix: each host decrypts its own secrets unattended using its SSH host key
  # (converted to an age identity); recipients live in the root .sops.yaml (ADR-0009).
  sops.age.sshKeyPaths = [ "/etc/ssh/ssh_host_ed25519_key" ];
}
