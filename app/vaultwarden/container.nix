# app/vaultwarden — the password vault, as the estate's FOURTH lane-1 service and its
# FIRST STATEFUL one (ADR-0080, [[service-shape-migrate-vaultwarden]]): an nspawn NixOS
# container, no image, no sidecar container, no digest to type. Inside ONE netns live four
# ordinary systemd units — vaultwarden itself (services.vaultwarden, sqlite), nginx (the
# wildcard terminator the pod's `config/nginx.conf` used to be), the NetBird client (the
# SAME mesh peer `vaultwarden` the pod carried), and resolved. Inbound stays
# acc_vaultwarden -> scar_vaultwarden:443 (netbird/policies.tf) — the ACL is the boundary,
# unchanged, and it is Daniel's devices ONLY.
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD — two firsts, both measured before they were
# written (the receipts are in the task's Log):
#
#   ⭐ 1. STATE THAT ALREADY EXISTS, AND THE UID THAT OWNS IT.
#   The pod ran vaultwarden as ROOT (image default) and left /var/lib/vaultwarden as
#   `0700 root root`. This module runs it as `users.users.vaultwarden`, which upstream
#   declares `isSystemUser` with NO uid — a DYNAMIC allocation. Measured 2026-08-29 in a
#   VM: the container allocated uid 997 / gid 995, and since a bind mount carries raw
#   NUMBERS across the boundary, that tree would appear on msa2 as owned by **sshd**
#   (msa2's uid 997) and group systemd-coredump (gid 995). The 0700 parent still gates it,
#   but the vault's db and JWT key would sit inside another service's uid, invisibly, and
#   a later rebuild could shift the allocation and silently mismatch the tree.
#   So the uid is PINNED — 1300, on the estate's 100-step convention (reaper 1000,
#   kestra-exec 1100, jellyfin 1200), verified free on msa2. Keep it in lockstep with the
#   tmpfiles lines in hosts/msa2/services.nix, exactly as jellyfin and kestra are.
#   Also measured, and why no data ever moves: the module's DATA_FOLDER is
#   /var/lib/vaultwarden and the host tree is /var/lib/vaultwarden, so the bind makes the
#   path BYTE-IDENTICAL. The migration is a chown, never a copy — nothing reads the vault.
#   systemd's StateDirectory chowns the tree through the bind RECURSIVELY (measured), and
#   ROOT can still read a 1300-owned tree afterwards, so a rollback to the pod generation
#   reads exactly what this wrote.
#
#   ⭐ 2. THE FIRST SECRET INSIDE A CONTAINER, AND IT IS SOPS — NOT A COPY UNIT.
#   ADR-0073 rule 2 stated this problem and never built it. The estate convention
#   (.sops.yaml's own header, modules/base.nix) is that a thing needing a secret
#   unattended becomes a sops RECIPIENT, so that is what this container is: sops-nix runs
#   INSIDE, decrypts app/vaultwarden/secrets-container.yaml with the container's own age
#   identity at activation, renders its own template, and services.vaultwarden's
#   `environmentFile` reads it as an ordinary path. The SMTP password is therefore never
#   rendered on msa2 at all.
#   Two routes were measured and REJECTED, so a later session need not re-derive them:
#     * systemd credentials (--load-credential through nspawn). The transport WORKS — it
#       even re-reads through the sops generation symlink on restart — but `EnvironmentFile`
#       CANNOT read a credential, in either spelling (`%d/<id>` or the literal
#       /run/credentials/<unit>/<id>). That is fatal here, because EnvironmentFile is this
#       module's entire config surface, and it is why 0 of nixpkgs' 141 LoadCredential
#       modules do it.
#     * a host copy-unit + bind mount. It works, but it is hand-rolled machinery that
#       exists nowhere else in this estate.
#   ⚠ A bind mount of anything under /run/secrets is the trap in BOTH directions: sops
#   swaps a generation symlink (/run/secrets -> /run/secrets.d/N) and `mount --bind`
#   resolves its source ONCE, so the container would read a rotated-away credential
#   forever with nothing red. Do not reach for it in the next migration either.
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.252.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12
#     (dndlog .255, vault .254, claudeusage .253), while docker's pool grows UP from
#     172.16.0.0. Same /12 on purpose: container-egress's MANAMESH-LAN fence keys on
#     source 172.16/12 and covers this container with no new rule.
#   * container name <= 11 chars (veth IFNAMSIZ). "vaultwarden" is EXACTLY 11, so unlike
#     claude-usage the container name and the peer name are the same string here.
#   * an ORDINARY live-switch landing — still read `switch-to-configuration dry-activate`'s
#     would-restart list before merging; dhcpcd or udevd there means stop and redesign.
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark
#     sysctl mirror the docker sidecar's requirements 1:1.
#   * nixpkgs.pkgs = host pkgs — mandatory from container one (the nested-eval RAM tax).
#   * per-container stateVersion is mandatory (nixpkgs data-loss trap).
#   * TLS: the host wildcard bind-mounted RO, exactly like the pod did; in-place renewal is
#     picked up by the path unit at the bottom of this file (ADR-0080 rule 3).
{ config, lib, pkgs, sops-nix, ... }:

let
  # The estate's page rule (modules/nginx-page-revalidate.nix), bound from the HOST's config.
  pageRule = config.manamesh.nginxPageRevalidate;
in
{
  containers.vaultwarden = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.252.1";
    localAddress = "172.31.252.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      # The vault itself. Same path inside and out, so the pod's db.sqlite3 IS this
      # module's db.sqlite3 — no copy, and a rollback reads what this wrote.
      "/var/lib/vaultwarden" = { hostPath = "/var/lib/vaultwarden"; isReadOnly = false; };
      "/etc/tls" = { hostPath = "/var/lib/acme/manamesh.org"; isReadOnly = true; };
      # The container's own age identity (see vaultwarden-age-seed below). A long-lived
      # KEY, not a rotating secret — which is why a file bind is right here and wrong for
      # the SMTP password.
      "/var/lib/sops-age" = { hostPath = "/var/lib/vaultwarden-age"; isReadOnly = true; };
    };

    # netbird enrollment/connect happens after start (the unit doesn't wait on it), but
    # first boot of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { config, lib, ... }: {
      imports = [ sops-nix.nixosModules.sops ];

      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per
      # naive container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      # Matches dndlog, vault, claudeusage and the host (modules/base.nix): this container
      # inherits state written in the 25.11 era (the pod's netbird identity, the vault
      # tree). Never change it after first boot.
      system.stateVersion = "25.11";

      # The peer name — the netbird client reports the system hostname, so the peer, its
      # DNS label, its mesh IP and the Gatus row all keep the names they had.
      networking.hostName = "vaultwarden";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS
      # integration wants.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;

      # Kernel WG fwmark routing — netns-scoped, mirrors the sidecar's compose sysctl.
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the seed unit
      # on the host and this module can never drift apart on the path. No setup key: the
      # identity is SEEDED from the pod's volume once (the dndlog/vault/claude-usage
      # procedure), which is why sops.secrets."vaultwarden_nb_setup_key" is retired with
      # the pod.
      services.netbird.clients.vaultwarden = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-vaultwarden";
      };

      # ⭐ The pinned uid — see the header. NOT an allocation: this number lands on the
      # host's bind-mounted tree, and hosts/msa2/services.nix pre-owns the tree to match.
      users.groups.vaultwarden.gid = 1300;
      users.users.vaultwarden = {
        uid = 1300;
        group = "vaultwarden";
        isSystemUser = true;
        description = "vaultwarden (the password vault; owns /var/lib/vaultwarden)";
      };

      # ⭐ sops INSIDE the container, with the container's own age identity. The rendered
      # template never exists on msa2 — measured. restartUnits is sops-nix's own
      # content-change trigger (it compares old and new bytes), so a rotated SMTP password
      # restarts the service that reads it with no watcher of our own.
      sops = {
        age.keyFile = "/var/lib/sops-age/keys.txt";
        defaultSopsFile = ./secrets-container.yaml;
        secrets.vaultwarden_smtp_password = { };
        templates."vaultwarden-app.env" = {
          content = "SMTP_PASSWORD=${config.sops.placeholder.vaultwarden_smtp_password}";
          restartUnits = [ "vaultwarden.service" ];
        };
      };

      # The pod's `app` service, 1:1. Every value is the compose file's, and the two that
      # are NOT are called out:
      #   * the image's 1.37.1 becomes the package set's 1.37.2 — a patch AHEAD, and
      #     measured to run ZERO migrations against this db (all 56 are already applied),
      #     so a rollback to the pod is schema-safe.
      #   * ADMIN_TOKEN stays deliberately UNSET -> /admin disabled.
      services.vaultwarden = {
        enable = true;
        dbBackend = "sqlite";
        # NOT configureNginx: that option force-SSLs the vhost with per-host ACME, where
        # this estate terminates ONE bind-mounted wildcard (ADR-0006). The vhost below is
        # the pod's config/nginx.conf, translated and measured.
        config = {
          DOMAIN = "https://vaultwarden.manamesh.org"; # WebAuthn/2FA origin + Send URLs
          ROCKET_ADDRESS = "127.0.0.1"; # loopback only; reachable solely via the sibling nginx
          ROCKET_PORT = 8080;
          SIGNUPS_ALLOWED = false; # CLOSED 2026-06-21 — Daniel's account exists
          PUSH_ENABLED = false; # no push.bitwarden.com relay (on-ethos)
          SHOW_PASSWORD_HINT = false; # don't leak which emails exist
          # --- SMTP (Mailgun EU, STARTTLS) — new-device alerts + Emergency Access ---
          SMTP_HOST = "smtp.eu.mailgun.org";
          SMTP_PORT = 587;
          SMTP_SECURITY = "starttls";
          SMTP_FROM = "vaultwarden@mg.manamesh.org";
          SMTP_FROM_NAME = "manamesh Vaultwarden";
          SMTP_USERNAME = "vaultwarden@mg.manamesh.org";
        };
        # SMTP_PASSWORD, decrypted in-container. A plain path — which is the whole reason
        # the systemd-credential route was rejected (EnvironmentFile cannot read one).
        environmentFile = [ config.sops.templates."vaultwarden-app.env".path ];
      };

      # Mirror of the retired app/vaultwarden/config/nginx.conf. Measured before it was
      # written: TLS terminates, /alive answers, every pod-era header survives, :80
      # redirects, and the websocket + body-limit mechanisms are DECLARED in the rendered
      # config (a real SignalR handshake is the flaky way to ask the same question).
      services.nginx = {
        enable = true;
        # The live-sync channel: /notifications/hub is a WebSocket on the SAME port since
        # vaultwarden 1.29 (no legacy :3012).
        appendHttpConfig = ''
          # pages are always re-asked, whatever the app says (modules/nginx-page-revalidate.nix)
          include ${pageRule};
          map $http_upgrade $connection_upgrade {
              default upgrade;
              # nginx's empty-string key, written with the Nix escape (three quotes)
              # because two quote characters would close this indented string.
              '''      close;
          }
        '';
        upstreams.vaultwarden_app.servers."127.0.0.1:8080" = { };

        virtualHosts."vaultwarden.manamesh.org" = {
          onlySSL = true;
          http2 = true;
          sslCertificate = "/etc/tls/fullchain.pem";
          sslCertificateKey = "/etc/tls/key.pem";
          extraConfig = ''
            # Defense-in-depth even inside WireGuard (ADR-0006).
            add_header Strict-Transport-Security "max-age=15768000; includeSubDomains" always;
            add_header X-Content-Type-Options            "nosniff"     always;
            add_header X-Frame-Options                   "SAMEORIGIN"  always;
            add_header X-Robots-Tag                      "noindex, nofollow" always;
            add_header X-Manamesh-Pod                    "vaultwarden" always;

            # Vault attachments + Sends.
            client_max_body_size 525M;

            proxy_http_version 1.1;
            proxy_set_header Host              $host;
            proxy_set_header X-Real-IP         $remote_addr;
            proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto https;
            proxy_set_header Upgrade           $http_upgrade;
            proxy_set_header Connection        $connection_upgrade;

            # The /notifications/hub WebSocket streams — never spool or cut it.
            proxy_buffering         off;
            proxy_request_buffering off;
            proxy_read_timeout      3600s;
            proxy_send_timeout      3600s;
          '';
          locations."/".proxyPass = "http://vaultwarden_app";
        };

        # Mesh-only; no ACME http-01 here (the wildcard is DNS-01 on msa2). Bounce plaintext.
        virtualHosts."http-redirect" = {
          serverName = "_";
          default = true;
          listen = [{ addr = "0.0.0.0"; port = 80; }];
          locations."/".extraConfig = ''
            return 301 https://vaultwarden.manamesh.org$request_uri;
          '';
        };
      };

      # The mesh ACL is the real boundary (ADR-0004/0013); this is just the inner firewall
      # not getting in the way of wt0 inbound.
      networking.firewall.allowedTCPPorts = [ 80 443 ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [{ name = "vaultwarden"; subnet = "172.31.252.0/24"; }];

  # The container's age identity, staged from msa2's sops into the tree the container
  # bind-mounts. IDEMPOTENT and permanent rather than a one-shot shim: if this key is ever
  # lost the container cannot decrypt and the vault will not start, so it self-heals on
  # every boot instead of needing a human to remember a procedure.
  #
  # This is a copy of a LONG-LIVED KEY, not of a rotating secret — the distinction that
  # makes it acceptable here and unacceptable for SMTP_PASSWORD. The key's home of record
  # is secrets/hosts/msa2-vaultwarden-ctr.yaml; it decrypts exactly ONE secret
  # (app/vaultwarden/secrets-container.yaml), so its blast radius is that file alone.
  sops.secrets."vaultwarden_ctr_age_key" = {
    sopsFile = ../../secrets/hosts/msa2-vaultwarden-ctr.yaml;
    key = "age_key";
    mode = "0400";
  };
  systemd.services.vaultwarden-age-seed = {
    description = "Stage vaultwarden's container age identity (sops -> container tree)";
    wantedBy = [ "multi-user.target" ];
    before = [ "container@vaultwarden.service" ];
    serviceConfig.Type = "oneshot";
    serviceConfig.RemainAfterExit = true;
    script = ''
      set -euo pipefail
      install -d -m 0700 -o root -g root /var/lib/vaultwarden-age
      install -m 0400 -o root -g root \
        ${config.sops.secrets."vaultwarden_ctr_age_key".path} \
        /var/lib/vaultwarden-age/keys.txt.new
      mv -f /var/lib/vaultwarden-age/keys.txt.new /var/lib/vaultwarden-age/keys.txt
    '';
  };

  # Reload the container's nginx when the wildcard renews in place (~day 60) — the
  # vault-cert-reload pattern, lane-1 form: the acme renew service runs as the
  # unprivileged `acme` user, so a ROOT path-watcher fires the reload, and
  # `systemctl -M` replaces the pod era's `docker exec` (ADR-0080 rule 3).
  systemd.paths.vaultwarden-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.vaultwarden-cert-reload = {
    description = "Reload vaultwarden's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.systemd}/bin/systemctl -M vaultwarden reload nginx || true
    '';
  };

  # The one-time migration shim (seeded config.json from the pod volume's default.json —
  # the dndlog/vault/claude-usage procedure, verbatim) did its job on 2026-08-29 22:28:14
  # CEST — journal: "seeded netbird identity from manamesh-vaultwarden_nb-state" — and is
  # removed with the task's close. The identity's live home is
  # /var/lib/nixos-containers/vaultwarden/var/lib/netbird-vaultwarden/config.json.
  #
  # The pod's `manamesh-vaultwarden_nb-state` docker volume is GONE too (Daniel's call,
  # 2026-08-29). Proven in that order, per the credential-move rule: `cmp` reported the
  # volume's default.json BYTE-IDENTICAL to the container's config.json (2018 bytes) and
  # no container had it mounted, then after the delete a full
  # `systemctl restart container@vaultwarden` brought wt0 back at the SAME
  # 100.94.242.103 with no fallback copy in existence, all three inner units active and
  # /alive answering.
  #
  # If this dir is ever lost, the fallback is a fresh enrolment (taint the one-off key in
  # netbird/setup-keys.tf, apply, hand the container the new key once); the A-record
  # follows the new peer via tofu, and the Gatus row keys on the NAME, so it follows too.
}
