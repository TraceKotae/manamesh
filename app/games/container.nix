# app/games — games.manamesh.org + map.manamesh.org, the friend-facing games dashboard
# (ADR-0045, ADR-0058), as the estate's NINTH lane-1 service (ADR-0080,
# [[service-shape-migrate-games]]): an nspawn NixOS container — no image, no sidecar container,
# no state of its own. Inside ONE netns live three ordinary systemd units — nginx (the wildcard
# terminator that serves the hand-rolled dashboard, the BlueMap world map and the Minecraft pack
# manifest, and proxies the page's two /api routes to games-control with the bearer stapled on
# server-side, exactly as the pod's config/nginx.conf did), the NetBird client (the SAME mesh
# peer `games` the pod carried — identity seeded once from the pod's nb-state volume, so the
# A-records for games. and map., and the peer's seat on srv_acc_gamesctl, never noticed), and
# resolved. Inbound stays acc_games -> scar_games:443 (netbird/policies.tf) — the ACL is the
# boundary, unchanged: Daniel's gaming devices, the friends at the table, and the wall panel.
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD — one thing, and it is the whole reason games went
# before hub (which has the same trick twice):
#
#   ⭐ A SECRET THAT IS ONE LINE OF NGINX CONFIG. The pod stapled the games-control bearer onto
#   its /api proxy by a feature of the vendor image's entrypoint: envsubst over ONE template
#   file, deliberately never over the main config, so nginx's own $variables could not be eaten.
#   services.nginx has no such trick — and needs none. The line is a sops TEMPLATE rendered
#   INSIDE the container (vaultwarden's shape: the container's own age identity decrypts its own
#   envelope), owned by the web server's user, and the vhost simply `include`s it by path. The
#   config that lives in the nix store holds the path and nothing else; nginx's variables are
#   never substituted by anything, so the "only the one-liner" discipline stops being a rule to
#   keep and becomes a shape that cannot break. A rotated token re-renders the line and RELOADS
#   nginx (sops-nix's own reloadUnits) — the pod needed a hand restart.
#   Two facts this rests on, both measured 2026-08-30 rather than assumed:
#     * the NixOS nginx unit runs as `nginx` (uid 60) — its master, its `-t` pre-start AND its
#       reload — so the rendered line is chowned to that user (sops-nix `owner`), and
#       tests/sops-in-container.nix S5 pins that an owner-set template is readable by its owner;
#     * build-time validation is gixy (a linter), not `nginx -t`: an `include` of a path that
#       exists only at runtime passes the build, and `nginx -t` at start reads the real file.
#   ⚠ The token must not contain a literal `$` — nginx expands variables in a proxy_set_header
#   value, rendered or not. Ours is url-safe random; keep it that way at rotation.
#   ⚠ ENCRYPTED TWICE, FOR GOOD. The same bearer stays in app/games/secrets.yaml, decrypted
#   host-side: games-control.nix reads it as the daemon's token_file and kestra's reaper holds
#   its base64 copy — both permanent consumers. A rotation therefore edits BOTH envelopes
#   (the obsidianai/kestra Google-pair precedent); both files' headers say so.
#
# What ELSE changed shape, none of it new mechanism:
#   * The dashboard (./site) and the Minecraft pack (../minecraft/pack) are served STRAIGHT FROM
#     THE STORE — a container sees the host's /nix/store read-only, so neither needs a bind.
#     The pod served a store copy of its own app dir and needed an env-file hop
#     (`MC_PACK_DIR`) to reach a path outside it (the #431 quarantine); that hop is gone.
#     ⚠ "Served from the store" is NOT "moves with the press": MINECRAFT TAKES NO AUTOMATED
#     UPDATES BY DECISION — the pack, its mods and the server pin move only by a deliberate PR
#     (update-guide.md's moved-by-hand list; app/minecraft/README.md). This file changes where
#     the manifest is served from, never how it moves; a merged pack PR changes the path here,
#     nginx inside restarts at the converge, and friends' launchers see the new manifest on the
#     next launch — exactly as before.
#   * The BlueMap world map is a read-only bind of /var/lib/games/minecraft-map, which the MC pod
#     writes as uid 846. The pod's nginx read it as ROOT; this one reads as uid 60, so the tree's
#     permissions were measured before this was written: 154,888 entries, every one of them
#     world-readable (`-rw-rw-r--` files under 0755 dirs, 2026-08-30) — no group trick needed.
#   * The container hangs off `manamesh.games.enable` exactly as the pod did (the whole config
#     below is under one mkIf — the first CONDITIONAL container): off-mode removes the dashboard
#     with the game pods and only the daemon's /healthz stays up, the drilled ADR-0045 shape. The
#     container's tree under /var/lib/nixos-containers/games — the netbird identity in it —
#     survives an off flip, as the pod's volume did.
#   * NO Gatus row, by decision older than this migration (ADR-0045): the dashboard is unprobed
#     so the off-mode flip is a one-line PR with zero alert churn; the daemon's /healthz is the
#     probed surface. The lane-1 inner-unit sweep adds what the pod never had: a failed inner
#     nginx or netbird unit reds hosts_msa2 (`games-inner-N-failed`). The cutover receipt is a
#     read through the front door from the session's workstation at every tick across the
#     switch — `/api/servers` answering 200 IS the token proof, since the daemon 403s a call
#     without the bearer (games_control.py).
#
# Three things must survive the move VERBATIM, and checks.games-invariants pins them:
#   * the strict CSP with `frame-ancestors` for the hub's games.html frame (the kiosk has no back
#     button) and `font-src 'self'` (or the five Plex subsets are blocked silently — #745);
#   * the two-route /api allow-list with its named captures, aimed at the daemon by IP —
#     /v1/reap and /v1/entities stay unreachable from browsers;
#   * the map's serving rules from the #446 finding: `gzip_static always`, an empty 204 for
#     not-yet-rendered tiles, and NO try_files on the map host (it 404s before gzip_static can
#     serve the .gz-only files BlueMap writes).
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.247.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12 (dndlog
#     .255 … status .248), while docker's pool grows UP from 172.16.0.0. Same /12 on purpose:
#     container-egress's MANAMESH-LAN fence keys on source 172.16/12 and covers this container
#     with no new rule; the shared NAT masquerades it out the uplink for the NetBird control
#     plane and the relays. The proxy's own hop to the daemon rides wt0, never the cable.
#   * container name == peer name: `games` is 5 characters.
#   * the door is open on wt0 ONLY (ADR-0080's cable rule) — the host's MANAMESH-VETH denies the
#     cable anyway; this keeps the container honest on its own.
#   * an ORDINARY live-switch landing (vault measured it) — one that would restart dhcpcd or udevd
#     stages by itself and owes the host a reboot (modules/deploy-pull.nix, its switch refusal).
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark sysctl
#     mirror the docker sidecar's requirements 1:1.
#   * nixpkgs.pkgs = host pkgs — mandatory (the nested-eval RAM tax); per-container
#     stateVersion is mandatory (nixpkgs data-loss trap).
#   * TLS: the host wildcard bind-mounted RO, read by a NON-root inner nginx via the acme
#     `group = "nginx"` pattern (hosts/msa2/tls.nix; uid/gid 60 is static in nixpkgs); in-place
#     renewal is picked up by the path unit at the bottom of this file (ADR-0080 rule 3).
#
# OPS, from msa2:
#   systemctl -M games list-units --state=failed       # what hosts_msa2 reads
#   journalctl -M games -u nginx -n 20                  # the dashboard's own log
#   systemctl -M games reload nginx                     # what the cert path unit runs
#   systemctl -M games status sops-nix                  # (if present) the in-container render
{ config, lib, pkgs, sops-nix, estate-lib, ... }:

let
  cfg = config.manamesh.games;

  # The estate's page rule (modules/nginx-page-revalidate.nix), bound from the HOST's config.
  pageRule = config.manamesh.nginxPageRevalidate;
  # Its refusal of a path read two ways (modules/nginx-ambiguous-paths.nix): each vhost's first line.
  pathRule = config.manamesh.nginxAmbiguousPaths;

  # The dashboard: index.html + app.css + app.js + favicon.svg + the five Plex subsets — a store
  # path (ADR-0058: no build step, no upstream, no update lane).
  site = ./site;

  # The Minecraft pack manifest, served at /pack/ — the SAME packwiz directory the server
  # installs from (app/minecraft/onboarding.md). See the header: this path moves only by a
  # deliberate pack PR; minecraft takes no automated updates.
  pack = ../minecraft/pack;

  # games-control on msa2's OWN stable wt0 mesh IP (games-control.nix) — a host service with no
  # scar_ peer and no DNS name, reached over the mesh under srv_acc_gamesctl, where the peer
  # `games` is a peers-managed member (netbird/groups.tf). Literal IP: no resolver, no DNS.
  gamesControl = "100.94.12.253:8720";

  # Defense-in-depth even inside WireGuard (ADR-0006) — the pod's header set, verbatim.
  headers = ''
    add_header Strict-Transport-Security "max-age=15768000; includeSubDomains" always;
    add_header X-Content-Type-Options            "nosniff"     always;
    add_header X-Frame-Options                    "SAMEORIGIN"  always;
    add_header X-Robots-Tag                       "noindex, nofollow" always;
    add_header X-Manamesh-Pod                     "games"       always;
  '';
in
{
  # Everything games-shaped hangs off the platform's master switch, like the pods do
  # (games-control.nix): `manamesh.games.enable = false` is the one-line reclaim PR.
  config = lib.mkIf cfg.enable {
    containers.games = {
      autoStart = true;
      privateNetwork = true;
      hostAddress = "172.31.247.1";
      localAddress = "172.31.247.2";
      enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

      bindMounts = {
        "/etc/tls" = { hostPath = "/var/lib/acme/manamesh.org"; isReadOnly = true; };
        # BlueMap's webapp + tiles + live JSON, written by the MC pod (846) into a shared HOST
        # dir; a host-path share, not a mesh hop (no policy), and the map outlives the
        # manual-start server. World-readable — measured, see the header.
        "/srv/mc-map" = { hostPath = "/var/lib/games/minecraft-map"; isReadOnly = true; };
        # The container's own age identity (see games-age-seed below). A long-lived KEY, not a
        # rotating secret — which is why a file bind is right here and wrong for the token.
        "/var/lib/sops-age" = { hostPath = "/var/lib/games-age"; isReadOnly = true; };
      };

      # netbird enrollment/connect happens after start (the unit doesn't wait on it), but
      # first boot of the inner system is more than the 1-min nspawn default.
      timeoutStartSec = "3min";

      config = { config, lib, ... }: {
        imports = [ sops-nix.nixosModules.sops "${estate-lib}/own-resolver.nix" ../../modules/own-resolver.nix ];

        # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per
        # naive container). Captured from the OUTER module scope on purpose.
        nixpkgs.pkgs = pkgs;
        # Matches the other eight containers and the host (modules/base.nix): this container
        # inherits the pod's netbird identity, written in the 25.11 era. Never change it after
        # first boot.
        system.stateVersion = "25.11";

        # The peer name — the netbird client reports the system hostname, so the peer, its DNS
        # labels (games., map.), its mesh IP and its seat on srv_acc_gamesctl keep their names.
        networking.hostName = "games";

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
        # identity is SEEDED from the pod's volume once (games-nb-migrate below), which is why
        # sops.secrets."games_nb_setup_key" retired with the pod.
        services.netbird.clients.games = {
          port = 51820;
          interface = "wt0";
          dir.baseName = "netbird-games";
          logLevel = "warn"; # modules/netbird-host.nix, "The level"
        };

        # ⭐ sops INSIDE the container, with the container's own age identity. The rendered
        # line never exists on msa2 as such (msa2 holds the token for the daemon, not for
        # nginx). `owner = "nginx"` because the NixOS nginx unit — master, `-t` pre-start and
        # reload alike — runs as that user; reloadUnits is sops-nix's own content-change
        # trigger, so a rotated token reloads nginx with no watcher of our own.
        sops = {
          age.keyFile = "/var/lib/sops-age/keys.txt";
          defaultSopsFile = ./secrets-container.yaml;
          secrets.games_control_token = { };
          templates."games-token.part" = {
            content = ''proxy_set_header Authorization "Bearer ${config.sops.placeholder.games_control_token}";'';
            owner = "nginx";
            mode = "0400";
            reloadUnits = [ "nginx.service" ];
          };
        };

        # Mirror of the retired app/games/config/nginx.conf, 1:1 — the games host, the map
        # host, the plaintext bounce. No recommendedProxySettings: the pod set no proxy headers
        # on /api and the daemon wants none.
        services.nginx = {
          enable = true;
          # pages are always re-asked, whatever the app says (modules/nginx-page-revalidate.nix)
          appendHttpConfig = "include ${pageRule};";

          virtualHosts."games.manamesh.org" = {
            onlySSL = true;
            http2 = true;
            sslCertificate = "/etc/tls/fullchain.pem";
            sslCertificateKey = "/etc/tls/key.pem";
            root = "${site}";
            extraConfig = ''
              include ${pathRule}/refuse-ambiguous-paths.conf;
              ${headers}
              # The CSP can be strict because the page is ours and written to match: same-origin
              # everything, separate .css/.js files, no inline handlers, no external assets.
              # frame-ancestors additionally admits the hub (ADR-0062): the wall panel renders
              # this page inside hub.manamesh.org's /games.html iframe (the kiosk browser has no
              # back button — hub chrome is the navigation). X-Frame-Options above stays
              # SAMEORIGIN: browsers ignore XFO when frame-ancestors is present, so the pair =
              # modern allow-list + legacy same-origin fallback. `font-src 'self'` is
              # LOAD-BEARING: under `default-src 'none'` the browser blocks the five Plex
              # subsets SILENTLY and the panel falls back to DejaVu (#745).
              add_header Content-Security-Policy "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self' https://hub.manamesh.org" always;
              index index.html;
            '';

            # The page's /api/* -> games-control as an EXPLICIT two-route allowlist mirroring the
            # daemon's own posture: the status list and the start/stop verbs, NOTHING else —
            # /v1/reap is deliberately unreachable from browsers. The rendered games-token.part
            # injects the Authorization header; the daemon stays the authority on allowlist,
            # license exclusivity (409) and the 60 s per-server cooldown (429).
            locations."= /api/servers" = {
              proxyPass = "http://${gamesControl}/v1/servers";
              extraConfig = ''
                include ${config.sops.templates."games-token.part".path};
                proxy_connect_timeout 5s;
                proxy_read_timeout    15s;
              '';
            };
            locations."~ ^/api/servers/(?<gc_name>[a-z0-9-]+)/(?<gc_verb>start|stop)$" = {
              proxyPass = "http://${gamesControl}/v1/servers/$gc_name/$gc_verb";
              # Only the page's own origin may start or stop a server — the hub's rule for its write
              # routes ([[hub-write-origin-guard]]), here since 2026-11-30, when
              # [[nginx-path-rules-estate]]'s read found it missing. nginx adds the bearer, so where the
              # request came from is the one thing left to check; a browser sends `Origin` on every POST,
              # same-origin included, and the page — framed on the wall too, where its origin is still
              # this one — is the route's only client (site/app.js). Exact, never a regex: gixy refuses
              # one that matches the empty origin. checks.games-invariants reds a POST-only route without it.
              extraConfig = ''
                if ($request_method != POST) { return 405; }
                if ($http_origin != "https://games.manamesh.org") { return 403; }
                include ${config.sops.templates."games-token.part".path};
                proxy_connect_timeout 5s;
                proxy_read_timeout    15s;
              '';
            };

            # The Minecraft pack manifest (ADR-0045 cycle 2): friends' launchers (packwiz-installer
            # pre-launch hook) and curious humans fetch the git-pinned pack from here. `expires -1`
            # (Expires + Cache-Control: no-cache) so a merged pack PR is visible on the very next
            # launch; deliberately NOT add_header (a location-level add_header would drop ALL
            # inherited security headers).
            locations."/pack/" = {
              alias = "${pack}/";
              extraConfig = "expires -1;";
            };

            # The dashboard itself. `expires -1` = revalidate every load — a merged dashboard PR
            # must be live on the next reload, never behind a stale cached shell.
            locations."/".extraConfig = ''
              try_files $uri $uri/ =404;
              expires -1;
            '';
          };

          # map.manamesh.org — the BlueMap world map (ADR-0045 cycle 2), served EXTERNAL-STATIC
          # from the shared host dir the MC pod renders into. No proxy, no live coupling: the map
          # (incl. the players/markers JSON BlueMap writes on an interval) works while the server
          # sleeps — friends browse the world, get hyped, and start it from games.manamesh.org.
          virtualHosts."map.manamesh.org" = {
            onlySSL = true;
            http2 = true;
            sslCertificate = "/etc/tls/fullchain.pem";
            sslCertificateKey = "/etc/tls/key.pem";
            root = "/srv/mc-map";
            extraConfig = ''
              include ${pathRule}/refuse-ambiguous-paths.conf;
              ${headers}
              # BlueMap writes hires tiles PRE-GZIPPED (.prbm.gz) — serve them as-is (the official
              # external-webserver guidance; `always` = even to no-gzip clients, which don't exist
              # here).
              gzip_static always;
            '';
            # Not-yet-rendered tiles must 204 (empty), not 404 — the webapp treats 404 as an error.
            locations."~* ^/maps/[^/]*/tiles/".extraConfig = "error_page 404 = @empty;";
            locations."@empty".extraConfig = "return 204;";
            # ⭐ NO try_files here: try_files checks the EXACT filename and 404s BEFORE gzip_static
            # can serve the .gz variant — BlueMap stores textures.json (and hires tiles) gzip-ONLY
            # (textures.json.gz), so try_files broke every map load ("error trying to load this
            # map!", the #446 first-load finding). The plain static handler + gzip_static compose
            # correctly and real misses still 404 (or 204 via the tiles location above).
            locations."/" = { };
          };

          # Mesh-only; no ACME http-01 here (the wildcard is DNS-01 on msa2). Bounce plaintext for
          # both names — $host keeps games. and map. each on their own door.
          virtualHosts."http-redirect" = {
            serverName = "_";
            default = true;
            listen = [
              { addr = "0.0.0.0"; port = 80; }
              { addr = "[::]"; port = 80; }
            ];
            extraConfig = "include ${pathRule}/refuse-ambiguous-paths.conf;";
            locations."/".extraConfig = ''
              return 301 https://$host$request_uri;
            '';
          };
        };

        # The mesh ACL is the real boundary (ADR-0004/0013); this is the inner firewall not
        # getting in the way of wt0 inbound — and ONLY wt0 (ADR-0080's cable rule).
        networking.firewall.interfaces.wt0.allowedTCPPorts = [ 80 443 ];
      };
    };

    # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
    manamesh.containerNat.members = [{ name = "games"; subnet = "172.31.247.0/24"; }];

    # The container's age identity, staged from msa2's sops into the tree the container
    # bind-mounts. IDEMPOTENT and permanent rather than a one-shot shim: if this key is ever
    # lost the container cannot decrypt, nginx's `-t` fails on the missing include and the
    # dashboard will not start — so it self-heals on every boot instead of needing a human to
    # remember a procedure.
    #
    # This is a copy of a LONG-LIVED KEY, not of a rotating secret — the distinction that makes
    # it acceptable here and unacceptable for the token. The key's home of record is
    # secrets/hosts/msa2-games-ctr.yaml; it decrypts exactly ONE secret
    # (app/games/secrets-container.yaml), so its blast radius is that file alone.
    sops.secrets."games_ctr_age_key" = {
      sopsFile = ../../secrets/hosts/msa2-games-ctr.yaml;
      key = "age_key";
      mode = "0400";
    };
    systemd.services.games-age-seed = {
      description = "Stage games' container age identity (sops -> container tree)";
      wantedBy = [ "multi-user.target" ];
      before = [ "container@games.service" ];
      serviceConfig.Type = "oneshot";
      serviceConfig.RemainAfterExit = true;
      script = ''
        set -euo pipefail
        install -d -m 0700 -o root -g root /var/lib/games-age
        install -m 0400 -o root -g root \
          ${config.sops.secrets."games_ctr_age_key".path} \
          /var/lib/games-age/keys.txt.new
        mv -f /var/lib/games-age/keys.txt.new /var/lib/games-age/keys.txt
      '';
    };

    # Reload the container's nginx when the wildcard renews in place (~day 60) — the
    # vault-cert-reload pattern, lane-1 form: the acme renew service runs as the unprivileged
    # `acme` user, so a ROOT path-watcher fires the reload, and `systemctl -M` replaces the pod
    # era's `docker exec games-nginx nginx -s reload` (ADR-0080 rule 3). Moved here from
    # hosts/msa2/services.nix with the migration: the reload path ships with the shape.
    systemd.paths.games-cert-reload = {
      wantedBy = [ "multi-user.target" ];
      pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
    };
    systemd.services.games-cert-reload = {
      description = "Reload games' nginx on *.manamesh.org renewal";
      serviceConfig.Type = "oneshot";
      script = ''
        ${pkgs.systemd}/bin/systemctl -M games reload nginx || true
      '';
    };

    # The one-time migration shim (seeded config.json from the pod volume's default.json — the
    # dndlog/vault/claude-usage/vaultwarden/claude/obsidianai/exit/status procedure, verbatim) did
    # its job at the cutover on 2026-08-30 18:56:50 UTC and was removed in the task's close-out MR
    # — journal: "seeded netbird identity from manamesh-games_nb-state"; the volume's default.json
    # and the container's config.json compared byte-identical (2018 B), and the peer came up at the
    # SAME 100.94.12.149, so both A-records and the peer's seat on srv_acc_gamesctl never moved. A
    # full `systemctl restart container@games` then brought wt0 back at that address in ~3 s with
    # the shim's conditions false. The identity's live home is
    # /var/lib/nixos-containers/games/var/lib/netbird-games/config.json.
    #
    # The pod's `manamesh-games_nb-state` docker volume is GONE too (Daniel's call, 2026-08-30) —
    # it held a byte-identical duplicate of that key and nothing read it. Proven in the
    # credential-move order every earlier container used: `cmp` IDENTICAL (2018 B) immediately
    # before, no container mounting it, deleted 19:12:26 UTC, then a full
    # `systemctl restart container@games` brought wt0 back at the SAME 100.94.12.149 in ~3 s with
    # no fallback copy in existence (three inner units active, 0 failed, the front door 200 on all
    # three doors). If the identity is ever lost, the fallback is a fresh enrolment (README).
  };
}
