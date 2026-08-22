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
  # bridge subnets, so the container's /24 needs this.
  networking.nat = {
    enable = true;
    externalInterface = "enp3s0";
    internalInterfaces = [ "ve-dndlog" ];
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
