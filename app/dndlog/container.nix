# app/dndlog — the PLAYER-facing campaign sites, as the estate's FIRST lane-1 service
# (ADR-0080, [[nspawn-first-container]]): an nspawn NixOS container, no image, no sidecar
# container. Inside ONE netns live three ordinary systemd units — nginx (serves
# /var/lib/sites/dndlog READ-ONLY; the recording pipeline's publish job writes it, so
# content updates never touch this container), the NetBird client (the SAME mesh peer
# `dndlog` the docker pod carried — identity seeded from the pod's nb-state volume by
# the one-time migrate unit below), and resolved (netbird needs it; also the fix for
# nspawn's host-resolv.conf-is-garbage gotcha). Inbound stays acc_dndlog ->
# scar_dndlog:443 (netbird/policies.tf) — the ACL is the boundary, unchanged.
#
# Lane-1 mold notes (first user — [[nspawn-first-container]] holds the proofs; tts is
# the designated second migration and the mold extraction happens THERE, not here):
#   * veth 172.31.255.0/24 — TOP of ADR-0063's 172.16/12 so docker's pool allocator
#     (grows from 172.16.0.0 upward, /24 at a time) can't collide, and container-egress's
#     MANAMESH-LAN fence (keyed on source 172.16/12, hooked via DOCKER-USER which docker
#     jumps ALL forwarded traffic through) covers this container with no new rules.
#     Egress exists for the NetBird control plane/relays; the fence denying LAN is
#     re-proven from inside the container as part of the spike.
#   * container name <= 11 chars (veth IFNAMSIZ) — "dndlog" fits.
#   * the FIRST lane-1 container on a host flips boot.enableContainers, which adds
#     ve-*/vb-* to dhcpcd's deny list — a dhcpcd.conf change, so a LIVE switch would
#     restart dhcpcd (the 2026-08-22 outage's exact mechanism, reachable even without
#     networking.nat; measured at the pin, nixos-containers.nix:1192). This landing
#     therefore ships REBOOT-LANED (deploy-pull's stage-only marker in the squash
#     message); every later container finds ve-* already denied and live-switches fine.
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark
#     sysctl (netns-scoped) mirror the docker sidecar's requirements 1:1.
#   * nixpkgs.pkgs = host pkgs — mandatory from container one (the nested-eval RAM tax).
#   * per-container stateVersion is mandatory (nixpkgs data-loss trap).
#   * TLS: the host wildcard bind-mounted RO, exactly like the pod did; renewal is
#     picked up on container restart (parity with today's pods — no reload hook exists).
{ config, lib, pkgs, ... }:

{
  containers.dndlog = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.255.1";
    localAddress = "172.31.255.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      "/var/lib/sites/dndlog" = { hostPath = "/var/lib/sites/dndlog"; isReadOnly = true; };
      "/etc/tls" = { hostPath = "/var/lib/acme/manamesh.org"; isReadOnly = true; };
    };

    # netbird enrollment/connect happens after start (the unit doesn't wait on it), but
    # first boot of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { lib, ... }: {
      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per
      # naive container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      system.stateVersion = "25.11";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS
      # integration wants.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;

      # Kernel WG fwmark routing — netns-scoped, mirrors the sidecar's compose sysctl.
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the
      # migrate unit on the host and this module can never drift apart on the path.
      # No setup key here: the identity is SEEDED (config.json) — see dndlog-nb-migrate.
      services.netbird.clients.dndlog = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-dndlog";
      };

      # Mirror of the retired app/dndlog/config/nginx.conf, 1:1:
      # 443 = the site (Quartz emits extensionless links -> the $uri.html fallback);
      # 80 = redirect; /healthz on both. Same X-Manamesh-Pod header the Gatus-side
      # expectations and curl habits know.
      services.nginx = {
        enable = true;
        virtualHosts."dndlog.manamesh.org" = {
          onlySSL = true;
          http2 = true;
          sslCertificate = "/etc/tls/fullchain.pem";
          sslCertificateKey = "/etc/tls/key.pem";
          root = "/var/lib/sites/dndlog";
          extraConfig = ''
            add_header X-Manamesh-Pod "dndlog" always;
            index index.html;
          '';
          locations."= /healthz".extraConfig = ''
            add_header Content-Type text/plain;
            return 200 "ok\n";
          '';
          locations."/".extraConfig = ''
            try_files $uri $uri.html $uri/ =404;
          '';
        };
        virtualHosts."http-redirect" = {
          serverName = "_";
          default = true;
          listen = [ { addr = "0.0.0.0"; port = 80; } ];
          extraConfig = ''add_header X-Manamesh-Pod "dndlog" always;'';
          locations."= /healthz".extraConfig = ''
            add_header Content-Type text/plain;
            return 200 "ok\n";
          '';
          locations."/".extraConfig = ''
            return 301 https://dndlog.manamesh.org$request_uri;
          '';
        };
      };

      # The mesh ACL is the real boundary (ADR-0004/0013); this is just the inner
      # firewall not getting in the way of wt0 inbound.
      networking.firewall.allowedTCPPorts = [ 80 443 ];
    };
  };

  # Egress NAT for the veth — the netbird control plane/relays and nothing the
  # MANAMESH-LAN fence denies (see header). docker's MASQUERADE only covers its own
  # bridge subnets, so the container's /24 needs its own — and it must NOT be
  # `networking.nat`: that option's internalInterfaces feeds dhcpcd's config, and the
  # 2026-08-22 landing measured what a live switch does then — dhcpcd restarts, its
  # stop deletes enp3s0's address AND the default route, and msa2 sat dark ~75 min
  # ([[nspawn-first-container]] Log). Same job, container-egress.nix's mold instead:
  # idempotent own-chain rules in a oneshot unit, touching neither dhcpcd nor the
  # firewall unit.
  #
  # dockerd sets ip_forward too, but lane 1 has no docker in it — the container's
  # egress must not silently depend on another runtime's daemon flag.
  boot.kernel.sysctl."net.ipv4.ip_forward" = true;

  systemd.services.dndlog-container-nat = {
    description = "veth egress for the dndlog container (own-chain NAT, never networking.nat)";
    wantedBy = [ "multi-user.target" ];
    before = [ "container@dndlog.service" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
    };
    path = [ pkgs.iptables ];
    script = ''
      set -eu

      # nat: the veth /24 out the WAN NIC — rebuilt atomically, hooked exactly once
      # (-C is the idempotence test; docker restarts don't flush built-in chains, so
      # no partOf coupling is needed — unlike DOCKER-USER, POSTROUTING is ours to keep).
      iptables -t nat -N MANAMESH-CTR-NAT 2>/dev/null || iptables -t nat -F MANAMESH-CTR-NAT
      iptables -t nat -A MANAMESH-CTR-NAT -s 172.31.255.0/24 -o enp3s0 \
        -m comment --comment "manamesh: dndlog container egress" -j MASQUERADE
      iptables -t nat -C POSTROUTING -j MANAMESH-CTR-NAT 2>/dev/null \
        || iptables -t nat -A POSTROUTING -j MANAMESH-CTR-NAT

      # filter: explicit forward accepts for the veth. msa2's FORWARD policy is ACCEPT
      # today (measured 2026-08-23), so these are insurance against a future docker
      # flipping it to DROP — a quiet way for the peer to die. APPENDED (-A), never
      # inserted: DOCKER-USER (the MANAMESH-LAN fence, ADR-0068) sits first in FORWARD
      # and must keep denying this /24's reach into private space before anything here
      # accepts (fence continuity is proof 2's extra leg).
      iptables -N MANAMESH-CTR-FWD 2>/dev/null || iptables -F MANAMESH-CTR-FWD
      iptables -A MANAMESH-CTR-FWD -i ve-dndlog \
        -m comment --comment "manamesh: dndlog container egress" -j ACCEPT
      iptables -A MANAMESH-CTR-FWD -o ve-dndlog -m conntrack --ctstate RELATED,ESTABLISHED \
        -m comment --comment "manamesh: dndlog container return path" -j ACCEPT
      iptables -C FORWARD -j MANAMESH-CTR-FWD 2>/dev/null \
        || iptables -A FORWARD -j MANAMESH-CTR-FWD
    '';
    # Unhook on stop so a rollback generation without this unit leaves no orphaned
    # rules — the container-egress honesty pattern.
    preStop = ''
      iptables -t nat -D POSTROUTING -j MANAMESH-CTR-NAT 2>/dev/null || true
      iptables -t nat -F MANAMESH-CTR-NAT 2>/dev/null || true
      iptables -t nat -X MANAMESH-CTR-NAT 2>/dev/null || true
      iptables -D FORWARD -j MANAMESH-CTR-FWD 2>/dev/null || true
      iptables -F MANAMESH-CTR-FWD 2>/dev/null || true
      iptables -X MANAMESH-CTR-FWD 2>/dev/null || true
    '';
  };

  # Reload the container's nginx when the wildcard renews in place (~day 60) — the
  # nextcloud-cert-reload pattern, lane-1 form: the acme renew service runs as the
  # unprivileged `acme` user, so a ROOT path-watcher fires the reload; `systemctl -M`
  # replaces the pod era's `docker exec`. (rule 3: the TLS reload path ships with the
  # migration.)
  systemd.paths.dndlog-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.dndlog-cert-reload = {
    description = "Reload dndlog's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.systemd}/bin/systemctl -M dndlog reload nginx || true
    '';
  };

  # ONE-TIME migration shim ([[nspawn-first-container]] proof 1): seed the container's
  # netbird identity from the retired docker pod's nb-state volume, so the peer (and
  # its mesh IP — which netbird/dns.tf's A-record and the Gatus probe resolve through)
  # survives the runtime move with NO re-enrollment. The docker volume's 0.77 profile
  # layout maps onto the module client's single-config layout as default.json ->
  # config.json; state.json is runtime state and deliberately NOT copied. Inert once
  # config.json exists (or once the volume is gone) — REMOVE when the task closes.
  systemd.services.dndlog-nb-migrate = {
    description = "one-time: seed dndlog container netbird identity from the docker pod volume";
    before = [ "container@dndlog.service" ];
    wantedBy = [ "container@dndlog.service" ];
    unitConfig.ConditionPathExists = [
      "!/var/lib/nixos-containers/dndlog/var/lib/netbird-dndlog/config.json"
      "/var/lib/docker/volumes/manamesh-dndlog_nb-state/_data/default.json"
    ];
    serviceConfig.Type = "oneshot";
    script = ''
      install -D -m 0600 \
        /var/lib/docker/volumes/manamesh-dndlog_nb-state/_data/default.json \
        /var/lib/nixos-containers/dndlog/var/lib/netbird-dndlog/config.json
      echo "seeded netbird identity from manamesh-dndlog_nb-state"
    '';
  };
}
