# app/exit — the Mullvad exit node (ADR-0037) as the estate's SEVENTH lane-1 service
# ([[service-shape-migrate-exit]]): an nspawn NixOS container — no image, no sidecar container,
# no registry, no CI lane. Inside ONE netns live the NetBird client (the SAME mesh peer `exit`
# the pod carried — identity seeded once from the pod's nb-state volume, because
# netbird/routes.tf binds the 0.0.0.0/0 + ::/0 routes to this peer BY NAME and Gatus holds its
# IP by value), resolved, and the egress that egress.nix declares: the Mullvad tunnel, the
# steering rule, SNAT, the kill switch and the handshake watchdog. Inbound is ICMP only —
# acc_exit's routing-peer reachability and srv_acc_monitor's liveness ping — so there is no
# service port and nothing to open on wt0.
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD (the static, application and secret molds are
# copied, not re-derived; egress.nix holds the egress itself and the VM test that proves it):
#   ⭐ 1. A MESH CLIENT THAT FORWARDS. Six containers were mesh ENDPOINTS; this one is a routing
#      peer — other devices' internet traffic arrives on its wt0 and must leave through a second
#      tunnel. Forwarding and a LOOSE reverse-path filter are owned by egress.nix (§5 there says
#      why strict, the NixOS default, would drop both directions — a check the docker pod never
#      had, because a docker netns has no NixOS firewall).
#   ⭐ 2. A SECOND WIREGUARD TUNNEL IN THE SAME NETNS, DECLARED. The pod's entrypoint ran
#      `ip link add … type wireguard; wg set …` by hand; here it is `networking.wireguard`
#      (nixpkgs' module) with the private key read from a FILE — a sops path decrypted inside
#      the container by its own age identity (the vaultwarden/claude/obsidianai shape, one key).
#      A re-minted key restarts the tunnel unit through sops-nix's restartUnits; nothing of ours
#      watches for it. The three server values stay git-visible, verbatim from compose.
#   ⭐ 3. POLICY ROUTING + NAT + A KILL SWITCH INSIDE A CONTAINER — `networking.nftables.tables`
#      (the first lane-1 guest on the nftables backend) and a rule unit that waits for nothing.
#   ⭐ 4. THE FAILURE SIGNAL THE POD NEVER HAD. The image's HEALTHCHECK answered "handshake in
#      the last 180 s?" to nobody (measured 2026-08-30: nothing read it; Gatus had no row). The
#      same question now FAILS an inner unit every minute it is false, and msa2's health
#      publisher already counts inner failed units: hosts_msa2 reds `exit-inner-1-failed`.
#      Gatus's `exit` row (icmp, MR A) is the other half — the peer answering at all.
#   ⭐ 5. IPv6 THROUGH THE EXIT, FOR THE FIRST TIME. The pod's netns had
#      net.ipv6.conf.all.forwarding=0 (docker's read-only /proc/sys refused the entrypoint's
#      write; measured 2026-08-30), so devices' v6 was dropped at the exit — "fails closed", as
#      the README said, but by accident. A container's /proc/sys/net is writable and egress.nix
#      turns it on (Daniel's call, 2026-08-30 — ADR-0037's stated intent; the VM test's T3 and
#      T5 prove v6 forwards through the tunnel and is dropped without it).
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.249.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12 (dndlog
#     .255, vault .254, claudeusage .253, vaultwarden .252, claude .251, obsidianai .250); the
#     shared NAT masquerades it out the uplink for the NetBird control plane, the relays, and the
#     Mullvad handshake itself. Devices' FORWARDED traffic never touches the cable: it leaves
#     inside mlv0, which rides the cable as WireGuard UDP toward Mullvad.
#   * container name == peer name: `exit` is 4 characters.
#   * an ORDINARY live-switch landing — still read `switch-to-configuration dry-activate`'s
#     would-restart list before merging; dhcpcd or udevd there means stop and redesign.
#     `boot.kernelModules` gaining `wireguard` restarts systemd-modules-load (the module is
#     already loaded on msa2 — netbird's own wt0 is kernel WireGuard); that one is expected.
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark sysctl
#     for netbird's wt0, and the HOST's `wireguard` module for mlv0 — the guest cannot modprobe.
#   * nixpkgs.pkgs = host pkgs — mandatory (the nested-eval RAM tax); per-container stateVersion.
#   * hand-run commands inside: `systemd-run -M exit --collect …` with ABSOLUTE paths, or the
#     failed transient unit pages hosts_msa2 ([[health-publisher-transient-units]]).
#
# OPS, from msa2:
#   systemctl -M exit list-units --state=failed          # what hosts_msa2 reads
#   journalctl -M exit -u exit-tunnel-watch -n 5         # the watchdog's last verdicts
#   systemd-run -M exit --collect -qP /run/current-system/sw/bin/wg show mlv0   # handshake, transfer
#   systemd-run -M exit --collect -qP /run/current-system/sw/bin/nft list table inet exit  # drop counter
#   systemd-run -M exit --collect -qP /run/current-system/sw/bin/ip rule        # the steering rules
# Swap the Mullvad server: edit the three peer values below, merge — the tunnel unit restarts.
{ config, lib, pkgs, sops-nix, ... }:
{
  containers.exit = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.249.1";
    localAddress = "172.31.249.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client (and mlv0)

    bindMounts = {
      # The container's own age identity (exit-age-seed below). A long-lived KEY, not a rotating
      # secret — which is why a file bind is right here and wrong for the Mullvad key itself.
      "/var/lib/sops-age" = { hostPath = "/var/lib/exit-age"; isReadOnly = true; };
    };

    # netbird enrollment/connect happens after start (the units don't wait on it), but first
    # boot of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { config, lib, ... }: {
      imports = [ sops-nix.nixosModules.sops ./egress.nix ];

      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per naive
      # container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      # Matches the other six containers and the host (modules/base.nix): this container
      # inherits the pod's netbird identity, written in the 25.11 era. Never change it after
      # first boot.
      system.stateVersion = "25.11";

      # The peer name — the netbird client reports the system hostname, so the peer, its mesh
      # IP, the routes bound to it by name and the Gatus row all keep the address they had.
      networking.hostName = "exit";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS integration
      # wants. The exit itself resolves nothing for anyone: the mesh pushes NO resolver to
      # acc_exit devices (ADR-0037, amended 2026-07-14), so a device's DNS rides the tunnel like
      # any other forwarded packet.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;

      # Kernel WG fwmark routing for netbird's wt0 — netns-scoped, mirrors the sidecar's
      # compose sysctl. (Forwarding and rpfilter are egress.nix's.)
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit — and the ROUTING PEER. State dir pinned explicitly
      # so the seed unit on the host and this module can never drift apart on the path. No
      # setup key: the identity is SEEDED from the pod's volume once (exit-nb-migrate below),
      # which is why sops.secrets."exit_nb_setup_key" retired with the pod. The routes this
      # peer serves are the server's business (netbird/routes.tf); the client just forwards.
      services.netbird.clients.exit = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-exit";
      };

      # ⭐ sops INSIDE the container, with the container's own age identity: the ONE secret, the
      # Mullvad WireGuard private key, read as a file by the tunnel unit. restartUnits is
      # sops-nix's own content-change trigger — a re-minted key (mullvad.net → sops) restarts
      # the tunnel with no watcher of ours.
      sops = {
        age.keyFile = "/var/lib/sops-age/keys.txt";
        defaultSopsFile = ./secrets-container.yaml;
        secrets.exit_mullvad_private_key = {
          mode = "0400";
          restartUnits = [ "wireguard-mlv0.service" ];
        };
      };

      # ⭐ The egress (egress.nix): the tunnel, the steering rule, SNAT + the kill switch, the
      # watchdog, forwarding + loose rpfilter. Non-secret server selection — git-visible by
      # design, verbatim from the retired compose.yaml: Gothenburg se-got-wg-001.
      manamesh.exit = {
        privateKeyFile = config.sops.secrets.exit_mullvad_private_key.path;
        peer.publicKey = "5JMPeO7gXIbR5CnUa/NPNK4L5GqUnreF0/Bozai4pl4=";
        peer.endpoint = "185.213.154.66:51819";
        addresses = [ "10.71.60.216/32" "fc00:bbbb:bbbb:bb01::8:3cd7/128" ];
        meshInterface = "wt0"; # == services.netbird.clients.exit.interface (checks.exit-invariants)
        handshakeMaxAge = 180; # the retired HEALTHCHECK's number
        ipv6Forwarding = true; # ⭐ 5 in the header — Daniel's call, 2026-08-30
      };
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [{ name = "exit"; subnet = "172.31.249.0/24"; }];

  # mlv0 is a kernel WireGuard interface created INSIDE the container, and a guest cannot load
  # kernel modules (nspawn drops CAP_SYS_MODULE; nixpkgs' wireguard module skips its modprobe
  # under boot.isContainer). msa2 has the module loaded today only because netbird's own wt0 is
  # kernel WireGuard — declared here so the exit never silently depends on that.
  boot.kernelModules = [ "wireguard" ];

  # The container's age identity, staged from msa2's sops into the tree the container
  # bind-mounts. IDEMPOTENT and permanent rather than a one-shot shim: if this key is ever lost
  # the container cannot decrypt and the tunnel will not come up, so it self-heals on every boot
  # instead of needing a human to remember a procedure. Home of record:
  # secrets/hosts/msa2-exit-ctr.yaml; it decrypts exactly ONE file
  # (app/exit/secrets-container.yaml), so its blast radius is that file alone.
  sops.secrets."exit_ctr_age_key" = {
    sopsFile = ../../secrets/hosts/msa2-exit-ctr.yaml;
    key = "age_key";
    mode = "0400";
  };
  systemd.services.exit-age-seed = {
    description = "Stage exit's container age identity (sops -> container tree)";
    wantedBy = [ "multi-user.target" ];
    before = [ "container@exit.service" ];
    serviceConfig.Type = "oneshot";
    serviceConfig.RemainAfterExit = true;
    script = ''
      set -euo pipefail
      install -d -m 0700 -o root -g root /var/lib/exit-age
      install -m 0400 -o root -g root \
        ${config.sops.secrets."exit_ctr_age_key".path} \
        /var/lib/exit-age/keys.txt.new
      mv -f /var/lib/exit-age/keys.txt.new /var/lib/exit-age/keys.txt
    '';
  };

  # ONE-TIME migration shim (the dndlog/vault/claude-usage/vaultwarden/claude/obsidianai
  # procedure): seed the container's netbird identity from the pod's nb-state volume, so the
  # peer carries over without re-enrolment — which here is not merely convenient: the exit's
  # two default routes are bound to THIS peer (netbird/routes.tf's by-name lookup would re-bind
  # a fresh peer only at the next reconcile, and devices would have no internet in between).
  # Both conditions must hold: the container has no config.json yet, and the pod's volume
  # still exists. Removed in the task's close-out MR once the receipt is in the journal
  # ("seeded netbird identity from manamesh-exit_nb-state"); the volume is deleted only after
  # the same-IP proof (the credential-move rule).
  systemd.services.exit-nb-migrate = {
    description = "one-time: seed exit container netbird identity from the docker pod volume";
    wantedBy = [ "multi-user.target" ];
    before = [ "container@exit.service" ];
    unitConfig.ConditionPathExists = [
      "!/var/lib/nixos-containers/exit/var/lib/netbird-exit/config.json"
      "/var/lib/docker/volumes/manamesh-exit_nb-state/_data/default.json"
    ];
    serviceConfig.Type = "oneshot";
    script = ''
      install -D -m 0600 \
        /var/lib/docker/volumes/manamesh-exit_nb-state/_data/default.json \
        /var/lib/nixos-containers/exit/var/lib/netbird-exit/config.json
      echo "seeded netbird identity from manamesh-exit_nb-state"
    '';
  };
}
