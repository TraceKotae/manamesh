# app/status — status.manamesh.org, the doorman in front of the estate's health dashboard
# (ADR-0033, Increment 4), as the estate's EIGHTH lane-1 service (ADR-0080,
# [[service-shape-migrate-status]]): an nspawn NixOS container — no image, no sidecar
# container, no state, no secret. Inside ONE netns live three ordinary systemd units — nginx
# (terminates the wildcard and passes everything through to Gatus on the watch-tower Pi over the
# mesh, exactly as the pod's config/nginx.conf did), the NetBird client (the SAME mesh peer
# `status` the pod carried — identity seeded once from the pod's nb-state volume at the
# migration, so `srv_acc_gatus_tcp`'s source, the A-record and the hub's frame never noticed),
# and resolved. Inbound stays acc_status -> scar_status:443 (netbird/policies.tf) — the ACL is
# the boundary, unchanged, and it is Daniel's devices ONLY.
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD: nothing — and that is its value. It is the vault
# mold (app/vault/container.nix) minus the content plus one proxyPass: the floor of the mold,
# the first container since claude-usage with no age identity and no bind besides the cert.
# What it SETTLES instead is the continuity proof for a service that is the window onto the
# monitor (Daniel's call, 2026-08-30 — the task's Log holds the reasoning): no Gatus row for
# the page. When Gatus is down a row cannot fire; when msa2 is down every msa2 row is already
# red; and the doorman broken with Gatus fine is what the lane-1 inner-unit sweep now catches —
# a failed inner nginx or netbird reds hosts_msa2 (`status-inner-1-failed`), a signal the pod
# never had. The cutover receipt is a read of the statuses API through the front door from the
# session's workstation at every tick across the switch.
#
# Three things must survive the move VERBATIM, and checks.status-invariants pins them:
#   * the frame-ancestors CSP — the hub's status.html frames this page for the wall; without
#     it the wall's status tile is a one-way door (app/hub/README.md, the kiosk has no back
#     button);
#   * the websocket upgrade — Gatus's auto-refreshing page rides one (`proxyWebsockets`
#     renders the same Upgrade/Connection pair the pod's map did);
#   * the upstream: the Pi's stable mesh IP on :8080 (no DNS record — a control node).
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.248.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12 (dndlog
#     .255 … exit .249), while docker's pool grows UP from 172.16.0.0. Same /12 on purpose:
#     container-egress's MANAMESH-LAN fence keys on source 172.16/12 and covers this container
#     with no new rule; the shared NAT masquerades it out the uplink for the NetBird control
#     plane and the relays. The proxy's own hop to the Pi rides wt0, never the cable.
#   * container name == peer name: `status` is 6 characters.
#   * the door is open on wt0 ONLY (ADR-0080's cable rule, claude's form) — the host's
#     MANAMESH-VETH denies the cable anyway; this keeps the container honest on its own.
#   * an ORDINARY live-switch landing (vault measured it) — one that would restart dhcpcd or udevd
#     stages by itself and owes the host a reboot (modules/deploy-pull.nix, its switch refusal).
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark sysctl
#     mirror the docker sidecar's requirements 1:1.
#   * nixpkgs.pkgs = host pkgs — mandatory (the nested-eval RAM tax); per-container
#     stateVersion is mandatory (nixpkgs data-loss trap).
#   * TLS: the host wildcard bind-mounted RO, read by a NON-root inner nginx via the acme
#     `group = "nginx"` pattern (hosts/msa2/tls.nix; uid/gid 60 is static in nixpkgs); in-place
#     renewal is picked up by the path unit at the bottom of this file (ADR-0080 rule 3).
#   * the front door is blind for the seconds between pod-down and container-up, so a landing
#     watcher reads the hub's /api/host relay, never status.manamesh.org; never during a press.
#
# OPS, from msa2:
#   systemctl -M status list-units --state=failed      # what hosts_msa2 reads
#   journalctl -M status -u nginx -n 20                 # the doorman's own log
#   systemctl -M status reload nginx                    # what the cert path unit runs
{ config, lib, pkgs, estate-lib, ... }:

let
  # The estate's page rule (modules/nginx-page-revalidate.nix), bound from the HOST's config.
  pageRule = config.manamesh.nginxPageRevalidate;
  # Its refusal of a path read two ways (modules/nginx-ambiguous-paths.nix): each vhost's first line.
  pathRule = config.manamesh.nginxAmbiguousPaths;
in
{
  containers.status = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.248.1";
    localAddress = "172.31.248.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      "/etc/tls" = { hostPath = "/var/lib/acme/manamesh.org"; isReadOnly = true; };
    };

    # netbird enrollment/connect happens after start (the unit doesn't wait on it), but
    # first boot of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { lib, ... }: {
      imports = [ "${estate-lib}/own-resolver.nix" ../../modules/own-resolver.nix ];
      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per
      # naive container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      # Matches the other seven containers and the host (modules/base.nix): this container
      # inherits the pod's netbird identity, written in the 25.11 era. Never change it after
      # first boot.
      system.stateVersion = "25.11";

      # The peer name — the netbird client reports the system hostname, so the peer, its DNS
      # label, its mesh IP and its seat on srv_acc_gatus_tcp all keep the names they had.
      networking.hostName = "status";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS
      # integration wants.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;
      # ...and resolved asks a resolver of the container's own, unbound on its loopback, with
      # NetBird's names alone keeping a public fallback (estate-lib's own-resolver.nix, ADR-0105):
      # the relay its client draws is drawn from the house's address.
      manamesh.ownResolver.enable = true;

      # Kernel WG fwmark routing — netns-scoped, mirrors the sidecar's compose sysctl.
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the seed unit on
      # the host and this module can never drift apart on the path. No setup key: the
      # identity is SEEDED from the pod's volume once (status-nb-migrate below), which is why
      # sops.secrets."status_nb_setup_key" retired with the pod.
      services.netbird.clients.status = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-status";
        logLevel = "warn"; # modules/netbird-host.nix, "The level"
      };

      # Mirror of the retired app/status/config/nginx.conf, 1:1: 443 = the pass-through to
      # Gatus on the Pi, the five headers plus the frame-ancestors CSP, the proxy headers, the
      # 120 s read timeout; 80 = redirect. The websocket pair (proxy_http_version 1.1 +
      # Upgrade/Connection on nixpkgs' own $connection_upgrade map) is what `proxyWebsockets`
      # renders — the pod carried its own copy of that map.
      services.nginx = {
        enable = true;
        # pages are always re-asked, whatever the app says (modules/nginx-page-revalidate.nix)
        appendHttpConfig = "include ${pageRule};";
        # watchpi's stable mesh IP (no DNS record — a control node; the whisper-IP precedent).
        # Reached over wt0 under srv_acc_gatus_tcp (scar_status -> frd_me_watchpi:8080).
        upstreams.gatus_pi.servers."100.94.182.150:8080" = { };

        virtualHosts."status.manamesh.org" = {
          onlySSL = true;
          http2 = true;
          sslCertificate = "/etc/tls/fullchain.pem";
          sslCertificateKey = "/etc/tls/key.pem";
          extraConfig = ''
            include ${pathRule}/refuse-ambiguous-paths.conf;
            add_header Strict-Transport-Security "max-age=15768000; includeSubDomains" always;
            add_header X-Content-Type-Options "nosniff"    always;
            add_header X-Frame-Options        "SAMEORIGIN" always;
            add_header X-Robots-Tag           "noindex, nofollow" always;
            add_header X-Manamesh-Pod         "status"     always;
            # frame-ancestors admits the hub so /status.html can render this under hub chrome —
            # the app/games pairing (ADR-0062). Without it the wall's `status` tile was a
            # ONE-WAY DOOR: the kiosk has no back button, so a tap stranded the panel here.
            # frame-ancestors ONLY, deliberately: Gatus is an upstream SPA that sends no CSP
            # of its own, so a full strict policy would put its assets at risk for nothing —
            # the mesh ACL is the auth story here, not the CSP. X-Frame-Options above stays
            # SAMEORIGIN: browsers ignore XFO when frame-ancestors is present, so the pair =
            # modern browsers honour this, older ones keep the stricter refusal.
            add_header Content-Security-Policy "frame-ancestors 'self' https://hub.manamesh.org" always;

            proxy_set_header Host              $host;
            proxy_set_header X-Real-IP         $remote_addr;
            proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto https;
            proxy_read_timeout 120s;
          '';
          locations."/" = {
            proxyPass = "http://gatus_pi";
            proxyWebsockets = true; # Gatus's auto-refreshing page
          };
        };

        # Mesh-only; no ACME http-01 here (the wildcard is DNS-01 on msa2). Bounce plaintext.
        virtualHosts."http-redirect" = {
          serverName = "_";
          default = true;
          listen = [ { addr = "0.0.0.0"; port = 80; } ];
          extraConfig = "include ${pathRule}/refuse-ambiguous-paths.conf;";
          locations."/".extraConfig = ''
            return 301 https://status.manamesh.org$request_uri;
          '';
        };
      };

      # The mesh ACL is the real boundary (ADR-0004/0013); this is the inner firewall not
      # getting in the way of wt0 inbound — and ONLY wt0 (ADR-0080's cable rule).
      networking.firewall.interfaces.wt0.allowedTCPPorts = [ 80 443 ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [{ name = "status"; subnet = "172.31.248.0/24"; }];

  # Reload the container's nginx when the wildcard renews in place (~day 60) — the
  # vault-cert-reload pattern, lane-1 form: the acme renew service runs as the unprivileged
  # `acme` user, so a ROOT path-watcher fires the reload, and `systemctl -M` replaces the pod
  # era's `docker exec status-nginx nginx -s reload` (ADR-0080 rule 3). Moved here from
  # hosts/msa2/services.nix with the migration: the reload path ships with the shape.
  systemd.paths.status-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.status-cert-reload = {
    description = "Reload status's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.systemd}/bin/systemctl -M status reload nginx || true
    '';
  };

  # The one-time migration shim (seeded config.json from the pod volume's default.json — the
  # dndlog/vault/claude-usage/vaultwarden/claude/obsidianai/exit procedure, verbatim) did its job
  # at the cutover on 2026-08-30 17:38:26 UTC and was removed in the task's close-out MR —
  # journal: "seeded netbird identity from manamesh-status_nb-state"; the volume's default.json
  # and the container's config.json compared byte-identical (2002 B), and the peer came up at the
  # SAME 100.94.179.6, so the A-record and the container's seat on srv_acc_gatus_tcp never moved.
  # A full `systemctl restart container@status` then brought wt0 back at that address in ~3 s
  # with the shim's conditions false. The identity's live home is
  # /var/lib/nixos-containers/status/var/lib/netbird-status/config.json.
  #
  # The pod's `manamesh-status_nb-state` docker volume is GONE too (Daniel's call, 2026-08-30) —
  # it held a byte-identical duplicate of that key and nothing read it. Proven in the
  # credential-move order every earlier container used: `cmp` IDENTICAL (2002 B) immediately
  # before, no container mounting it, deleted 17:54:30 UTC, then a full
  # `systemctl restart container@status` brought wt0 back at the SAME 100.94.179.6 with no
  # fallback copy in existence (three inner units active, 0 failed, the front door 200). If the
  # identity is ever lost, the fallback is a fresh enrolment (README).
}
