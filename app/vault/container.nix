# app/vault — Daniel's PRIVATE vault sites, as the estate's SECOND lane-1 service
# (ADR-0080, [[service-shape-migrate-vault]]): an nspawn NixOS container, no image, no
# sidecar container. Inside ONE netns live three ordinary systemd units — nginx (serves
# /var/lib/sites/vault READ-ONLY; the recording pipeline's publish job writes it, so
# content updates never touch this container), the NetBird client (the SAME mesh peer
# `vault` the docker pod carried — identity seeded once from the pod's nb-state volume
# at the migration), and resolved (netbird needs it; also the fix for nspawn's
# host-resolv.conf-is-garbage gotcha). Inbound stays acc_vault -> scar_vault:443
# (netbird/policies.tf) — the ACL is the boundary, unchanged, and it is Daniel's devices
# ONLY. The player-facing twin is app/dndlog; the two audiences are disjoint by design.
#
# The static-site mold, now extracted from TWO members rather than generalised from one
# (ADR-0080's stated reason for migrating vault second). What the twins share, and where
# the shared thing LIVES:
#   * the veth egress rules — hosts/msa2/container-nat.nix, ONE unit for every member.
#     This file contributes `manamesh.containerNat.members` and nothing else. It is not
#     a per-service unit on purpose: read that file's header, the second copy of
#     dndlog's unit would have flushed the first one's MASQUERADE rule on every start.
#   * the wildcard cert — bind-mounted RO from the host's ACME store, read by a NON-root
#     inner nginx via the acme `group = "nginx"` pattern (hosts/msa2/tls.nix; uid/gid 60
#     is static in nixpkgs ids.nix, so host group == every container's nginx group).
#   * the content — /var/lib/sites/<svc>, written by pipeline-lane CI jobs, RO here.
#   * failure visibility — msa2's health publisher sweeps every machine's inner failed
#     units (`machinectl list` -> `systemctl -M`), so vault joins it by existing.
# What differs per member: the peer name, the ACL group, and the veth /24.
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.254.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12
#     (dndlog holds .255), while docker's pool allocator grows UP from 172.16.0.0 a /24
#     at a time (allocated through 172.16.24.0/24 on 2026-08-23). Same /12 on purpose:
#     container-egress's MANAMESH-LAN fence keys on source 172.16/12 and covers this
#     container with no new rule.
#   * container name <= 11 chars (veth IFNAMSIZ) — "vault" fits, and container-nat.nix
#     asserts it rather than trusting it.
#   * this is an ORDINARY live-switch landing, unlike dndlog's: the FIRST container on a
#     host flips boot.enableContainers and thereby dhcpcd's deny list, which is why that
#     one shipped reboot-laned. msa2's dhcpcd config already carries `ve-* vb-*`
#     (measured 2026-08-23 — read it from `systemctl show dhcpcd -p ExecStart --value`,
#     NOT /etc/dhcpcd.conf, which does not exist on this box). A landing that would restart
#     dhcpcd or udevd stages by itself and owes the host a reboot (modules/deploy-pull.nix, its switch refusal).
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark
#     sysctl (netns-scoped) mirror the docker sidecar's requirements 1:1.
#   * nixpkgs.pkgs = host pkgs — mandatory from container one (the nested-eval RAM tax).
#   * per-container stateVersion is mandatory (nixpkgs data-loss trap).
#   * TLS: the host wildcard bind-mounted RO, exactly like the pod did; in-place renewal
#     is picked up by the path-unit reload at the bottom of this file (rule 3).
{ config, lib, pkgs, estate-lib, ... }:

let
  # The estate's page rule (modules/nginx-page-revalidate.nix), bound from the HOST's config.
  pageRule = config.manamesh.nginxPageRevalidate;
  # Its refusal of a path read two ways (modules/nginx-ambiguous-paths.nix): each vhost's first line.
  pathRule = config.manamesh.nginxAmbiguousPaths;
in
{
  containers.vault = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.254.1";
    localAddress = "172.31.254.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      "/var/lib/sites/vault" = { hostPath = "/var/lib/sites/vault"; isReadOnly = true; };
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
      # Matches dndlog and the host (modules/base.nix), deliberately and not by copy:
      # this container inherits state written in the 25.11 era (the pod's netbird
      # identity), and nothing it runs — nginx, netbird, resolved — has a stateful
      # default that differs at 26.05. Never change it after first boot.
      system.stateVersion = "25.11";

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

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the migrate
      # unit on the host and this module can never drift apart on the path. No setup key
      # here: the identity is SEEDED (config.json) — see vault-nb-migrate below.
      services.netbird.clients.vault = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-vault";
        logLevel = "warn"; # modules/netbird-host.nix, "The level"
      };

      # Mirror of the retired app/vault/config/nginx.conf, 1:1:
      # 443 = the sites (Quartz emits extensionless links -> the $uri.html fallback);
      # 80 = redirect; /healthz on both. Same X-Manamesh-Pod header the Gatus-side
      # expectations and curl habits know.
      services.nginx = {
        enable = true;
        # pages are always re-asked, whatever the app says (modules/nginx-page-revalidate.nix)
        appendHttpConfig = "include ${pageRule};";
        virtualHosts."vault.manamesh.org" = {
          onlySSL = true;
          http2 = true;
          sslCertificate = "/etc/tls/fullchain.pem";
          sslCertificateKey = "/etc/tls/key.pem";
          root = "/var/lib/sites/vault";
          extraConfig = ''
            include ${pathRule}/refuse-ambiguous-paths.conf;
            add_header X-Manamesh-Pod "vault" always;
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
          extraConfig = ''
            include ${pathRule}/refuse-ambiguous-paths.conf;
            add_header X-Manamesh-Pod "vault" always;
          '';
          locations."= /healthz".extraConfig = ''
            add_header Content-Type text/plain;
            return 200 "ok\n";
          '';
          locations."/".extraConfig = ''
            return 301 https://vault.manamesh.org$request_uri;
          '';
        };
      };

      # The mesh ACL is the real boundary (ADR-0004/0013); this is just the inner
      # firewall not getting in the way of wt0 inbound.
      networking.firewall.allowedTCPPorts = [ 80 443 ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [{ name = "vault"; subnet = "172.31.254.0/24"; }];

  # Reload the container's nginx when the wildcard renews in place (~day 60) — the
  # nextcloud-cert-reload pattern, lane-1 form: the acme renew service runs as the
  # unprivileged `acme` user, so a ROOT path-watcher fires the reload; `systemctl -M`
  # replaces the pod era's `docker exec`. (rule 3: the TLS reload path ships with the
  # migration.)
  systemd.paths.vault-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.vault-cert-reload = {
    description = "Reload vault's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.systemd}/bin/systemctl -M vault reload nginx || true
    '';
  };

  # The one-time migration shim (seeded config.json from the pod volume's default.json)
  # did its job on 2026-08-23 20:39:08 CEST — journal: "seeded netbird identity from
  # manamesh-vault_nb-state" — and is removed with the task's close. The identity's live
  # home is /var/lib/nixos-containers/vault/var/lib/netbird-vault/config.json.
  #
  # The pod's `manamesh-vault_nb-state` docker volume is GONE too (Daniel's call,
  # 2026-08-23) — it held a byte-identical duplicate of that key and nothing read it
  # once the shim was removed. Proven in that order, per the credential-move rule: the
  # container had already run 20+ min purely off its own state dir (the volume was never
  # mounted into it), and after the delete a full `systemctl restart container@vault`
  # brought wt0 back at the SAME 100.94.123.23 in ~5 s with no fallback copy in
  # existence. If this dir is ever lost, the fallback is a fresh enrollment (new one-off
  # key in netbird/setup-keys.tf; the A-record follows the new peer via tofu).
}
