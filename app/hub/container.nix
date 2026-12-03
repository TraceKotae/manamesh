# app/hub — hub.manamesh.org, the wall/desk dashboard (ADR-0062), as the estate's TENTH
# lane-1 service (ADR-0080, [[service-shape-migrate-hub]]): an nspawn NixOS container — no
# image, no sidecar container, no state of its own. Inside ONE netns live three ordinary
# systemd units — nginx (the wildcard terminator serving the hand-rolled home screen from
# the store, four host file-contract JSON feeds, the Pi-Gatus estate rollup, and the page's
# two WRITE routes with their bearers stapled on server-side, exactly as the pod's
# config/nginx.conf did — plus, since 2026-09-27, a third with no bearer at all, to a unix
# socket only this container can see: imagegen's end-the-session verb), the NetBird client (the SAME mesh peer `hub` the pod carried —
# identity seeded once from the pod's nb-state volume, so the A-record, the Gatus row and
# the peer's seats on srv_acc_agendactl/srv_acc_updatectl/srv_acc_gatus_tcp never noticed),
# and resolved. Inbound stays acc_hub -> scar_hub:443 (netbird/policies.tf) — the ACL is
# the boundary, unchanged: Daniel's seats and the wall panel.
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD — two things:
#
#   ⭐ THE GAMES INCLUDE-TEMPLATE, TWICE. Each bearer (agenda-control's close verb,
#   update-control's press verb) is a sops template rendered INSIDE the container by its own
#   age identity, owned by nginx's user (uid 60 — master, `-t` pre-start and reload all run
#   as it), `include`d by exactly one location. Two independent routes, two templates — the
#   games mechanism generalises by count with no new machinery. The store holds two paths
#   and never a token; nginx's own $variables are substituted by nothing; a rotation
#   re-renders and RELOADS nginx (sops-nix reloadUnits) — the pod needed a hand restart.
#   ⚠ Neither token may contain a literal `$` (nginx expands variables in a
#   proxy_set_header value); both are url-safe random — keep that at rotation.
#   ⚠ ENCRYPTED TWICE, FOR GOOD: both tokens stay host-decrypted too — agenda-control.nix
#   and update-control.nix read them as the daemons' token_file — so a rotation edits the
#   container envelope AND the host one (the games/obsidianai precedent; headers say so).
#
#   ⭐ THE FIRST WRITABLE HOST CONTRACT TO CROSS THE BOUNDARY. Every page view appends one
#   byte to /srv/demand/<feed>.log and the host collectors read the file's MTIME as "someone
#   is watching" (hosts/msa2/hub-demand.nix). The pod's nginx master wrote those files as
#   root; the NixOS nginx runs as uid 60, and hub-demand.nix's pod-era comment predicted
#   this exact breakage ("if that ever changes, this mode is the thing that breaks"). So the
#   contract changes hands in the same MR: dir + logs owned by the static nginx uid on BOTH
#   sides (config.ids.uids.nginx — the tls.nix group precedent), the logs pre-created
#   by tmpfiles so no root-side creator (`hub-demand poke` on a fresh box) can ever hand
#   nginx a file it cannot open. Ownership lives with the gate in hub-demand.nix; the
#   bind and the access_log lines live here; checks.hub-invariants pins both halves.
#
# What ELSE changed shape, none of it new mechanism:
#   * The home screen (./site) is served STRAIGHT FROM THE STORE — a container sees the
#     host's /nix/store read-only, no bind. The page's self-reload keys on a CONTENT hash
#     (site/app.js pageHash, adapted 2026-08-22 precisely because store mtimes flatten
#     ETags), so wall delivery of a merged PR is unchanged by the move.
#   * The read feeds stay read-only directory binds of the host file-contracts
#     (hoststats / omada-stats / agenda-stats / board-stats — dir binds, never file binds:
#     the writers replace latest.json by atomic rename). Their trees were measured
#     world-readable for a uid-60 reader before this shipped (0644 under 0755, 2026-08-30 —
#     the games map rule).
#   * The /api surface stays an explicit allowlist: five static JSON reads, one static
#     picture read (a print's camera still, since 2026-10-23), two camera reads on a
#     socket (the cameras live, since 2026-10-24), one Gatus proxy, three
#     POST-only writes — /v1/* on the daemons stays unreachable from browsers,
#     the close route's id regex stays QUOTED (nginx eats `{4,48}` outside quotes) and
#     belt-and-braces beside the daemon's own check.
#   * NO Gatus config change: hub's row (200 on / + cert-expiry) probes the same door of
#     the same peer. Gatus probes `/`, never /api/* — a probe on an /api route would
#     manufacture phantom demand and pin the collectors on (README §demand).
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.246.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12
#     (dndlog .255 … games .247), while docker's pool grows UP from 172.16.0.0. The shared
#     NAT masquerades it out the uplink for the NetBird control plane and relays; the
#     proxies' own hops (both daemons on msa2's wt0, Gatus on the Pi) ride wt0, never the
#     cable.
#   * container name == peer name: `hub` is 3 characters.
#   * the door is open on wt0 ONLY (ADR-0080's cable rule) — the host's MANAMESH-VETH
#     denies the cable anyway; this keeps the container honest on its own.
#   * an ORDINARY live-switch landing (vault measured it) — one that would restart dhcpcd or udevd
#     stages by itself and owes the host a reboot (modules/deploy-pull.nix, its switch refusal).
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark
#     sysctl mirror the docker sidecar's requirements 1:1.
#   * nixpkgs.pkgs = host pkgs — mandatory (the nested-eval RAM tax); per-container
#     stateVersion is mandatory (nixpkgs data-loss trap).
#   * TLS: the host wildcard bind-mounted RO, read by the NON-root inner nginx via the
#     acme `group = "nginx"` pattern (hosts/msa2/tls.nix; uid/gid 60 is static in
#     nixpkgs); in-place renewal is picked up by the path unit at the bottom of this file
#     (ADR-0080 rule 3).
#
# OPS, from msa2:
#   systemctl -M hub list-units --state=failed        # what hosts_msa2 reads
#   journalctl -M hub -u nginx -n 20                  # the dashboard's own log
#   systemctl -M hub reload nginx                     # what the cert path unit runs
#   machinectl shell hub /run/current-system/sw/bin/ls -l /run/secrets/rendered
{ config, pkgs, sops-nix, estate-lib, ... }:

let
  # The estate's page rule (modules/nginx-page-revalidate.nix), bound from the HOST's config.
  pageRule = config.manamesh.nginxPageRevalidate;
  # Its refusal of a path read two ways (modules/nginx-ambiguous-paths.nix): each vhost's first line.
  pathRule = config.manamesh.nginxAmbiguousPaths;

  # The home screen: index.html + app.css + app.js + the framed pages + the Plex subsets —
  # a store path (ADR-0058: no build step, no upstream, no update lane). tools/ lives
  # beside it in app/hub and is dev-only, never served.
  site = ./site;

  # The two write daemons on msa2's OWN stable wt0 mesh IP — host services with no scar_
  # peer and no DNS name, reached over the mesh under srv_acc_agendactl / srv_acc_updatectl,
  # where the peer `hub` is a peers-managed member (netbird/groups.tf). Literal IPs: no
  # resolver, no DNS (the games /api precedent).
  agendaControl = "100.94.12.253:8721";
  updateControl = "100.94.12.253:8722";

  # The third write daemon is not on the mesh at all ([[imagegen-wall-release]]): imagegen-control
  # listens on a unix socket systemd owns in this directory, mounted into this container and
  # nowhere else (hosts/msa2/imagegen-control.nix) — the socket is the capability, so no bearer.
  imagegenControl = config.manamesh.imagegenControl.socketDir;

  # The 3D printers' camera stills ([[printer-camera-on-wall]]): bambu-stats keeps the one each
  # print's lane draws here, in RAM (hosts/msa2/bambu-stats.nix), and the print face names it.
  stills = config.manamesh.bambuStats.stillsDir;

  # The printers' cameras live ([[printer-camera-hub-stream]]): bambu-cams holds one connection to each
  # camera on probepi for every viewer, on a unix socket systemd owns in this directory, mounted into
  # this container and nowhere else (hosts/msa2/bambu-cams.nix) — the socket is the capability, as for
  # the imagegen release.
  cams = config.manamesh.bambuCams.socketDir;

  # EVERY write route carries it ([[hub-write-origin-guard]]; checks.hub-invariants reds a POST-only
  # location without it). A write reaches a daemon only from this page's own origin: nginx adds what the daemon trusts,
  # so where the request came from is the one thing left to check (imagegen's supervisor checks
  # the same — app/imagegen/supervisor/app.py, origin_ok). A browser sends `Origin` on every POST,
  # same-origin included, and the page is these routes' only client — so an exact comparison
  # refuses another site, the estate's other *.manamesh.org pages (same-site to a browser),
  # `null`, and a missing Origin alike. Exact, never a regex: gixy, which the config's build runs,
  # refuses one that matches the empty origin (the first build of this route, 2026-09-27).
  crossSiteGuard = ''
    if ($http_origin != "https://hub.manamesh.org") { return 403; }
  '';

  # The estate rollup's upstream: Gatus on the watch-tower, plain HTTP over the mesh
  # (scar_hub is source-listed on srv_acc_gatus_tcp; the app/status precedent).
  gatusPi = "100.94.182.150:8080";

  # Defense-in-depth even inside WireGuard (ADR-0006) — the pod's header set, verbatim.
  headers = ''
    add_header Strict-Transport-Security "max-age=15768000; includeSubDomains" always;
    add_header X-Content-Type-Options            "nosniff"     always;
    add_header X-Frame-Options                    "SAMEORIGIN"  always;
    add_header X-Robots-Tag                       "noindex, nofollow" always;
    add_header X-Manamesh-Pod                     "hub"         always;
  '';
in
{
  containers.hub = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.246.1";
    localAddress = "172.31.246.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      "/etc/tls" = { hostPath = "/var/lib/acme/manamesh.org"; isReadOnly = true; };
      # The data cards' file-contracts — host timers write them, this container only
      # reads. Directory mounts (not file mounts): all three writers replace latest.json
      # by atomic tmp+rename, and a bind-mounted FILE would pin the replaced inode
      # forever. Same /srv/data/* paths as the pod, so the vhost config carries over 1:1.
      "/srv/data/host" = { hostPath = "/var/lib/hoststats"; isReadOnly = true; };
      "/srv/data/omada" = { hostPath = "/var/lib/omada-stats"; isReadOnly = true; };
      "/srv/data/agenda" = { hostPath = "/var/lib/agenda-stats"; isReadOnly = true; };
      # The board page's two payloads share one directory and one collector
      # (hosts/msa2/board-stats.nix): latest.json is the board, closed.json the chronicle
      # of closed tasks a [[wiki-link]] reaches into.
      "/srv/data/board" = { hostPath = "/var/lib/board-stats"; isReadOnly = true; };
      # The printers' stills — grayscale pictures from inside the house, kept in RAM while a
      # print's lane is on the wall. tmpfiles makes the directory at boot before this container
      # starts, and a switch re-runs it before restarting anything (bambu-stats.nix).
      "/srv/data/stills" = { hostPath = stills; isReadOnly = true; };
      # ⭐ The ONE writable mount, and the only one this container will ever need: nginx
      # appends a byte per /api/* request and the host collectors read the mtimes
      # (hosts/msa2/hub-demand.nix — which also owns the dir+logs for the inner uid 60).
      # Nothing in it is ever parsed, executed, or served.
      "/srv/demand" = { hostPath = "/var/lib/hub-demand"; isReadOnly = false; };
      # The imagegen release socket's directory, READ-ONLY: connecting to a unix socket writes
      # nothing to the mount (imagegen's own nginx reaches its supervisor the same way). A
      # directory, never the socket file: systemd could re-create the socket, and a bound file
      # would keep pointing at the old one.
      "${imagegenControl}" = { hostPath = imagegenControl; isReadOnly = true; };
      # The cameras' socket directory, read-only for the same reason; tmpfiles makes it before the
      # container starts, at boot and at a switch (bambu-cams.nix).
      "${cams}" = { hostPath = cams; isReadOnly = true; };
      # The container's own age identity (hub-age-seed below). A long-lived KEY, not a
      # rotating secret — which is why a file bind is right here and wrong for the tokens.
      "/var/lib/sops-age" = { hostPath = "/var/lib/hub-age"; isReadOnly = true; };
    };

    # netbird enrollment/connect happens after start (the unit doesn't wait on it), but
    # first boot of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { config, lib, ... }: {
      imports = [ sops-nix.nixosModules.sops "${estate-lib}/own-resolver.nix" ../../modules/own-resolver.nix ];

      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per
      # naive container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      # Matches the other nine containers and the host (modules/base.nix): this container
      # inherits the pod's netbird identity, written in the 25.11 era. Never change it
      # after first boot.
      system.stateVersion = "25.11";

      # The peer name — the netbird client reports the system hostname, so the peer, its
      # DNS label (hub.), its mesh IP, its Gatus row and its seats on the two -ctl groups
      # keep their names.
      networking.hostName = "hub";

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

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the seed unit
      # on the host and this module can never drift apart on the path. No setup key: the
      # identity is SEEDED from the pod's volume once (hub-nb-migrate below), which is why
      # sops.secrets."hub_nb_setup_key" retired with the pod.
      services.netbird.clients.hub = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-hub";
        logLevel = "warn"; # modules/netbird-host.nix, "The level"
      };

      # ⭐ sops INSIDE the container, with the container's own age identity — the games
      # mechanism, twice. `owner = "nginx"` because the NixOS nginx unit — master, `-t`
      # pre-start and reload alike — runs as that user; reloadUnits is sops-nix's own
      # content-change trigger, so a rotated token reloads nginx with no watcher of ours.
      sops = {
        age.keyFile = "/var/lib/sops-age/keys.txt";
        defaultSopsFile = ./secrets-container.yaml;
        secrets.agenda_control_token = { };
        secrets.update_control_token = { };
        templates."agenda-token.part" = {
          content = ''proxy_set_header Authorization "Bearer ${config.sops.placeholder.agenda_control_token}";'';
          owner = "nginx";
          mode = "0400";
          reloadUnits = [ "nginx.service" ];
        };
        templates."update-token.part" = {
          content = ''proxy_set_header Authorization "Bearer ${config.sops.placeholder.update_control_token}";'';
          owner = "nginx";
          mode = "0400";
          reloadUnits = [ "nginx.service" ];
        };
      };

      # Mirror of the retired app/hub/config/nginx.conf — the route allowlist (nine since the
      # imagegen release joined it, ten since the printers' stills did, twelve since their cameras) and
      # the plaintext bounce. No recommendedProxySettings: the pod set no proxy headers
      # and neither daemon nor Gatus wants any.
      services.nginx = {
        enable = true;
        # pages are always re-asked, whatever the app says (modules/nginx-page-revalidate.nix)
        appendHttpConfig = "include ${pageRule};";

        # ── demand ─────────────────────────────────────────────────────────────────
        # The collectors run only while someone is looking (hosts/msa2/hub-demand.nix):
        # each /api/* location appends to its own file under /srv/demand and the host
        # reads the MTIME. The format is deliberately EMPTY — one newline per request: a
        # byte is all mtime needs, and it keeps request lines (paths, user agents) out of
        # a directory the host reads. hub-demand truncates past 64 kB in place — never
        # deletes, or nginx would write to an unlinked inode and every collector would
        # conclude forever that nobody is watching.
        commonHttpConfig = ''log_format demand "";'';

        virtualHosts."hub.manamesh.org" = {
          onlySSL = true;
          http2 = true;
          sslCertificate = "/etc/tls/fullchain.pem";
          sslCertificateKey = "/etc/tls/key.pem";
          root = "${site}";
          extraConfig = ''
            include ${pathRule}/refuse-ambiguous-paths.conf;
            ${headers}
            # Strict same-origin CSP: the page is ours and written to match — separate
            # .css/.js, no inline handlers, no externals. frame-src admits exactly the two
            # framed estate surfaces (/games.html and /status.html render them under hub
            # chrome — the kiosk-has-no-back-button answer); each page's own CSP
            # reciprocally frame-ancestors-allows this origin. `font-src 'self'` admits
            # site/fonts/*.woff2 only — without the word the browser never even requests
            # them and the wall silently drops to DejaVu. `connect-src` admits two addresses
            # beside this origin, both loopback ports of the browser's OWN machine: 8734,
            # where the wall's box answers for its screen (architecture/wallbee's
            # kiosk-screen), and 8735, where it starts the estate's shutdown (its
            # estate-off-button; ADR-0026). site/wall.js, which every page loads, names both,
            # and tools/check.py --static holds the two lists to each other. The pages'
            # scripts are the only code that runs here (`script-src 'self'`) and they ask
            # those ports on the wall alone, so for every other viewer the words admit
            # requests nothing sends. Measured 2026-11-11: with `connect-src 'self'` alone
            # the browser refuses the request before it leaves.
            add_header Content-Security-Policy "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self' http://127.0.0.1:8734 http://127.0.0.1:8735; frame-src https://games.manamesh.org https://status.manamesh.org; base-uri 'none'; form-action 'none'; frame-ancestors 'self'" always;
            index index.html;
          '';

          # The msa2 vitals/job board — /var/lib/hoststats/latest.json (demand-gated host
          # timer). `expires -1` (NOT add_header — a location-level add_header would drop
          # ALL inherited security headers) = revalidate every poll.
          locations."= /api/host".extraConfig = ''
            access_log /srv/demand/host.log demand;
            alias /srv/data/host/latest.json;
            types { } default_type application/json;
            expires -1;
          '';

          # The Omada network card — /var/lib/omada-stats/latest.json.
          locations."= /api/omada".extraConfig = ''
            access_log /srv/demand/omada.log demand;
            alias /srv/data/omada/latest.json;
            types { } default_type application/json;
            expires -1;
          '';

          # The agenda page's feed — /var/lib/agenda-stats/latest.json. Its access_log
          # also fires a .path unit on the host, so opening the agenda page fetches the
          # day at once rather than waiting out a timer — and the page, answered with the
          # snapshot from before that run, looks again 2, 4 and 8 s later (agenda.js).
          locations."= /api/agenda".extraConfig = ''
            access_log /srv/demand/agenda.log demand;
            alias /srv/data/agenda/latest.json;
            types { } default_type application/json;
            expires -1;
          '';

          # The board page's feed — /var/lib/board-stats/latest.json, the estate's own
          # task queue read out of the deploy checkout every host already keeps. Its
          # access_log fires a .path unit on the host, so opening the board page reads the
          # queue at once — and the page, answered with the board from before that run, looks
          # again 2, 4 and 8 s later (board.js).
          locations."= /api/board".extraConfig = ''
            access_log /srv/demand/board.log demand;
            alias /srv/data/board/latest.json;
            types { } default_type application/json;
            expires -1;
          '';

          # The chronicle behind it — every closed task, 9.1 MB on 2026-12-03, fetched ONCE
          # and only when a [[wiki-link]] reaches a closed task. It logs demand to the SAME
          # board.log on purpose: one feed, one TTL, one collector, so following a link
          # can never find the collector gated off by a board nobody polled recently.
          # The collector leaves this file untouched until a closed task changes, so its
          # ETag holds and msa2 does not write it again at every read.
          locations."= /api/board/closed".extraConfig = ''
            access_log /srv/demand/board.log demand;
            alias /srv/data/board/closed.json;
            types { } default_type application/json;
            expires -1;
          '';

          # ── the ONE task-close write route (ADR-0067) ─────────────────────────────
          # Close a task from the wall -> agenda-control on msa2's wt0, which closes it
          # in Todoist and then rings taskmesh-sync. The rendered agenda-token.part
          # injects the bearer SERVER-SIDE: the browser never holds a credential, and
          # this container holds no SaaS token — the Todoist token lives only on msa2.
          # POST-only and shape-constrained here as well as in the daemon: the id regex
          # is the nginx half of a belt-and-braces pair — a crafted id must never be
          # interpolated into the upstream path. The daemon re-checks and is the
          # authority (it rejects, never sanitizes).
          # ⭐ QUOTED regex, and it must stay quoted: nginx treats `{`/`}` as block
          # delimiters, so an unquoted `{4,48}` quantifier fails the config parse.
          locations."~ \"^/api/tasks/(?<ac_task>[A-Za-z0-9_-]{4,48})/close$\"" = {
            proxyPass = "http://${agendaControl}/v1/tasks/$ac_task/close";
            extraConfig = ''
              if ($request_method != POST) { return 405; }
              ${crossSiteGuard}
              include ${config.sops.templates."agenda-token.part".path};
              proxy_connect_timeout 5s;
              proxy_read_timeout    20s;
            '';
          };

          # ── the second write route: start a part of the press (ADR-0102) ──────────
          # The wall's menu starts a part here -> update-control on msa2's wt0, which asks
          # that part for its own answer and starts its unit, or answers 409 with the part's
          # own reason for the row that was tapped. The part is one digit of three, and after
          # it only an update's run — `/api/press/2/start/20261121T200028Z`, part 2 started on
          # the update its row showed — and nothing else is taken: the close route's
          # belt-and-braces pair. The daemon holds the same list and is the authority (only
          # part 2 takes a run there). The rendered update-token.part injects the bearer
          # server-side, agenda's twin. ⚠ The regex MUST stay quoted, as above, and
          # checks.hub-invariants (flake.nix, `pressName`) holds this name and the upstream
          # below word for word: the three change together, or the gate is red.
          # Until 2026-11-15 this was `= /api/update/press`, the old press's one button.
          locations."~ \"^/api/press/(?<press_part>[1-3])/start(?<press_update>/[0-9]{8}T[0-9]{6}Z)?$\"" = {
            proxyPass = "http://${updateControl}/v1/parts/$press_part/start$press_update";
            extraConfig = ''
              if ($request_method != POST) { return 405; }
              ${crossSiteGuard}
              include ${config.sops.templates."update-token.part".path};
              proxy_connect_timeout 5s;
              proxy_read_timeout    20s;
            '';
          };

          # ── the third write route: end imagegen's session ([[imagegen-wall-release]]) ──
          # One fixed path, no body, no bearer: the socket is the capability, reachable from
          # this container alone. It carries the cross-site guard from its first commit.
          locations."= /api/imagegen/release" = {
            proxyPass = "http://unix:${imagegenControl}/release.sock:/v1/release";
            extraConfig = ''
              if ($request_method != POST) { return 405; }
              ${crossSiteGuard}
              proxy_connect_timeout 5s;
              proxy_read_timeout    20s;
            '';
          };

          # A print's camera still ([[printer-camera-on-wall]]) — the one picture route. A name is
          # the printer's and the epoch it was taken (bambu-stats STILL_NAME, app.js STILL_NAME —
          # bambu-stats' suite holds the three equal), so it never names another picture and the
          # browser may keep it an hour; the regex is QUOTED, as the close route's is. No demand
          # byte: bambu-stats is never demand-gated, and the page asks for a still only while it
          # draws a print. A name it does not hold is a 404, which the page says.
          locations."~ \"^/api/still/(?<still>[a-z0-9]{1,16}-[0-9]{9,11}\\.jpg)$\"".extraConfig = ''
            alias /srv/data/stills/$still;
            types { } default_type image/jpeg;
            expires 1h;
          '';

          # The printers' cameras live ([[printer-camera-hub-stream]], ADR-0093's amendment #8): the list,
          # and one camera's records until the page lets go — bambu-cams on its socket, which holds one
          # connection to each camera on probepi however many watch. Reads, so GET alone; no demand
          # byte, since no collector waits on them and bambu-cams lets a camera go by itself. A camera
          # is a stream: nginx must hand each record on as it comes (no buffering), and wait longer
          # than bambu-cams can go quiet — while a camera opens it says so at least every 70 s.
          locations."= /api/cams" = {
            proxyPass = "http://unix:${cams}/cams.sock:/cams";
            extraConfig = ''
              limit_except GET { deny all; }
              proxy_connect_timeout 5s;
              proxy_read_timeout    20s;
              expires -1;
            '';
          };
          locations."~ \"^/api/cams/(?<cam>[a-z0-9]{1,16})$\"" = {
            proxyPass = "http://unix:${cams}/cams.sock:/cams/$cam";
            extraConfig = ''
              limit_except GET { deny all; }
              proxy_buffering off;
              proxy_connect_timeout 5s;
              proxy_read_timeout    90s;
            '';
          };

          # The estate rollup — Gatus on the Pi, plain HTTP over the mesh. Statuses
          # only: the full Gatus UI stays status.manamesh.org's job.
          locations."= /api/estate" = {
            proxyPass = "http://${gatusPi}/api/v1/endpoints/statuses$is_args$args";
            extraConfig = ''
              proxy_connect_timeout 5s;
              proxy_read_timeout    10s;
              expires -1;
            '';
          };

          # The home screen itself, plus the framed pages. `expires -1` = revalidate
          # every load; delivery of a merged PR rides app.js's content-hash self-reload.
          locations."/".extraConfig = ''
            try_files $uri $uri/ =404;
            expires -1;
          '';
        };

        # Mesh-only; no ACME http-01 here (the wildcard is DNS-01 on msa2). Bounce
        # plaintext to https.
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

      # ⭐ The demand dir must be writable FOR THE NGINX UNIT, not merely mounted writable:
      # nixpkgs' nginx runs under ProtectSystem=strict, which presents the entire tree
      # read-only to the service except its whitelisted paths — so the writable bind alone
      # got `open() "/srv/demand/agenda.log" failed (30: Read-only file system)` at the
      # cutover (measured 2026-08-30 20:08Z: ~35 min dark, the first failed lane-1 landing;
      # the uid-60 ownership half was right and the mount half was right — the sandbox was
      # the third half nobody asked). ReadWritePaths lines are additive in systemd, so this
      # composes with whatever the module sets. checks.hub-invariants pins it.
      systemd.services.nginx.serviceConfig.ReadWritePaths = [ "/srv/demand" ];

      # The mesh ACL is the real boundary (ADR-0004/0013); this is the inner firewall not
      # getting in the way of wt0 inbound — and ONLY wt0 (ADR-0080's cable rule).
      networking.firewall.interfaces.wt0.allowedTCPPorts = [ 80 443 ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [{ name = "hub"; subnet = "172.31.246.0/24"; }];

  # The container's age identity, staged from msa2's sops into the tree the container
  # bind-mounts. IDEMPOTENT and permanent rather than a one-shot shim: if this key is ever
  # lost the container cannot decrypt, nginx's `-t` fails on the missing includes and the
  # dashboard will not start — so it self-heals on every boot instead of needing a human
  # to remember a procedure.
  #
  # This is a copy of a LONG-LIVED KEY, not of a rotating secret — the distinction that
  # makes it acceptable here and unacceptable for the tokens. The key's home of record is
  # secrets/hosts/msa2-hub-ctr.yaml; it decrypts exactly ONE file
  # (app/hub/secrets-container.yaml), so its blast radius is those two bearers.
  sops.secrets."hub_ctr_age_key" = {
    sopsFile = ../../secrets/hosts/msa2-hub-ctr.yaml;
    key = "age_key";
    mode = "0400";
  };
  systemd.services.hub-age-seed = {
    description = "Stage hub's container age identity (sops -> container tree)";
    wantedBy = [ "multi-user.target" ];
    before = [ "container@hub.service" ];
    serviceConfig.Type = "oneshot";
    serviceConfig.RemainAfterExit = true;
    script = ''
      set -euo pipefail
      install -d -m 0700 -o root -g root /var/lib/hub-age
      install -m 0400 -o root -g root \
        ${config.sops.secrets."hub_ctr_age_key".path} \
        /var/lib/hub-age/keys.txt.new
      mv -f /var/lib/hub-age/keys.txt.new /var/lib/hub-age/keys.txt
    '';
  };

  # Reload the container's nginx when the wildcard renews in place (~day 60) — the games
  # pattern, verbatim: the acme renew service runs as the unprivileged `acme` user, so a
  # ROOT path-watcher fires the reload, and `systemctl -M` replaces the pod era's
  # `docker exec hub-nginx nginx -s reload` (ADR-0080 rule 3). Moved here from
  # hosts/msa2/services.nix with the migration: the reload path ships with the shape.
  # ⚠ The unit NAME predates the migration — a journal read must scope -b (the reused-name
  # lesson: the docker-era runs show as this unit's history).
  systemd.paths.hub-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.hub-cert-reload = {
    description = "Reload the hub dashboard's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.systemd}/bin/systemctl -M hub reload nginx || true
    '';
  };

  # The one-time migration shim (seeded config.json from the pod volume's default.json —
  # the dndlog/…/games procedure, verbatim) did its job at the cutover on 2026-08-30
  # 20:08:49 UTC and was removed in the task's close-out MR — journal: "seeded netbird
  # identity from manamesh-hub_nb-state"; the volume's default.json and the container's
  # config.json compared byte-identical (2014 B), and the peer came up at the SAME
  # 100.94.76.1, so the A-record, the Gatus row and the seats on srv_acc_agendactl /
  # srv_acc_updatectl never moved. A full `systemctl restart container@hub` then brought
  # wt0 back at that address in ~5 s (one 5-second front-door tick, the games number).
  # The identity's live home is /var/lib/nixos-containers/hub/var/lib/netbird-hub/config.json.
  # The pod's `manamesh-hub_nb-state` docker volume is GONE too (Daniel's call, 2026-08-30) —
  # proven in the credential-move order every earlier container used: `cmp` IDENTICAL
  # (2014 B) immediately before, no container mounting it, deleted 21:10:12 UTC, then a full
  # `systemctl restart container@hub` brought wt0 back at the SAME 100.94.76.1 with the
  # front door answering 200 one second after the restart returned, no fallback copy in
  # existence and 0 failed inner units. If the identity is ever lost, the fallback is a
  # fresh enrolment (README).
}
