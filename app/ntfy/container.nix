# app/ntfy — ntfy, the estate's push notification server / pager (ADR-0033, Phase 9
# observability), as the estate's TWELFTH lane-1 service (ADR-0080,
# [[service-shape-migrate-ntfy]]): an nspawn NixOS container, no image, no sidecar
# container, no digest to type. Inside ONE netns live four ordinary systemd units — ntfy
# itself (services.ntfy-sh, SQLite cache + the empty auth db on the SAME /var/lib/ntfy tree
# the pod wrote), nginx (the wildcard terminator the pod's config/nginx.conf used to be),
# the NetBird client (the SAME mesh peer `ntfy`), and resolved. Inbound stays exactly the
# three grants netbird/ names, all :443: acc_ntfy (Daniel's devices — subscribe + publish),
# srv_acc_monitor (the Pi: Gatus's /v1/health probe and its alert publishes), srv_acc_ntfy
# (machine publishers AND the deploy-poke subscribers: kestra, nas, kopia, msa2, forge).
#
# ⚠ THE PEER AND ITS MESH IP ARE THE DESIGN, NOT A NICETY. 100.94.40.26 is hard-pinned in
# five files (hosts/nas/configuration.nix, hosts/kopia/configuration.nix,
# hosts/nas/pi-watchdog.nix, app/kestra/compose.yaml, app/obsidianai/container.nix — the
# task file's table, re-grepped 2026-08-31), and every DNS-name consumer keys on the peer.
# The identity seed below is what keeps all of them true with zero edits elsewhere.
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD — three things:
#
#   ⭐ 1. THE FIRST PACKAGE RIDING THE UNSTABLE INPUT. The flake tracks nixos-26.05, which
#   froze ntfy-sh at 2.26.0 while the pod ran v2.27.0 — a lane-1 move from stable would be
#   a minor DOWNGRADE on the estate's pager, against DBs the newer version wrote (2.27.0
#   ships schema-touching migrations). So `fromUnstable` (flake.nix — the netbird /
#   claude-code pattern, ADR-0019) gains ntfy-sh: the container lands at the pod's exact
#   2.27.0 and the pager then tracks upstream at lockfile cadence — matching the estate's
#   everything-autoupdates goal instead of freezing until 26.11. The subscribe CLI on
#   msa2/nas/kopia (deploy-poke, ci-stats) moves in lockstep — matched
#   client and server. checks.ntfy-invariants FLOORS the version at 2.27.0, so silently
#   losing the overlay line (falling back to stable's 2.26.0) reds the gate.
#
#   ⭐ 2. THE FIRST MODULE UNIT WITH DynamicUser=true MEETING THE PINNED-UID RULE. The
#   nixpkgs unit sets DynamicUser=true AND declares a uid-less `ntfy-sh` system user.
#   systemd.exec(5): "If a statically allocated user … of the configured name already
#   exists, it is used and no dynamic user/group is allocated" — so pinning uid/gid 1400
#   on the static user wins, and the vaultwarden number trap (997 = sshd on msa2) never
#   opens. But the uid is only ONE of DynamicUser's effects: its strict filesystem wall
#   held even against the module's own explicit ProtectSystem=full — MEASURED in
#   tests/ntfy-state-ownership.nix's first run, where the unit died in 184 ms with
#   "FATAL cannot create schema version table: attempt to write a readonly database" —
#   so the bind path needs the explicit ReadWritePaths door below (hub's session-10 fix
#   class, this time caught by the VM test before the estate saw it). The module's
#   StateDirectory=ntfy-sh points at /var/lib/private/ntfy-sh, which nothing here uses.
#   The write-path question is session 10's three-halves rule; the VM test is the proof,
#   not this comment.
#
#   ⭐ 3. THE FIRST CUTOVER THAT IS AN ACTUAL CHOWN. The pod ran ntfy as root (image
#   default) and left /var/lib/ntfy `0700 root root`; vaultwarden's tree was re-owned by
#   StateDirectory-through-the-bind, jellyfin's was pre-matched at 1200. Here
#   StateDirectory points elsewhere (⭐ 2), so the host tmpfiles `Z` line
#   (hosts/msa2/services.nix, in lockstep with the 1400 below) is the ONE mechanism that
#   re-owns the live tree — it runs in the switch's activation, after the pod stops and
#   before the container starts. Same path inside and out: nothing copies, and a rollback
#   to the pod generation reads what the container wrote (root reads a 1400-owned tree —
#   the vw-state-ownership measurement, re-proven for this unit in the VM test).
#
# THE CUTOVER IS PUSH-BLIND, NOT ALERT-BLIND (the task's precondition, sized per the goal
# Briefing from status's ~10 s): while the container replaces the pod, Gatus cannot push —
# but email (Mailgun, sent from the Pi) is the independent companion channel and stays
# live, and every estate subscriber unit already rides ntfy's nightly 03:24 backup bounce
# (kopia-backup-ntfy stops → snapshots → restarts it every night). The watch therefore
# runs from the session workstation against https://status.manamesh.org/api/v1/… (the
# side that does not depend on ntfy), with the window measured and recorded in the task.
#
# Lane-1 mold notes (the rules; measurements in [[nspawn-first-container]] and the mold
# members' own headers):
#   * veth 172.31.244.0/24 — allocated DOWNWARD (dndlog .255 … jellyfin .245, ntfy .244).
#   * "ntfy" is 4 chars — container name = peer name, no claude-usage split.
#   * uid 1400 is PINNED on both sides — this file and the tmpfiles d/Z pair in
#     hosts/msa2/services.nix move in lockstep (the jellyfin/kestra rule). 1400 continues
#     the 100-step convention (reaper 1000, kestra-exec 1100, jellyfin 1200,
#     vaultwarden 1300); verified free on live msa2 2026-08-31 (getent empty for both).
#   * No secret inside AT ALL: the only sops value the pod held was the NB setup key,
#     retired by identity seeding — no age identity, no envelope, no sops import.
#   * The kopia job (`ntfy` in modules/backup-jobs.nix, 03:24) needs no edit:
#     backups.nix's serviceUnitsFor speaks the container@ dialect and the job name equals
#     the container name, so its strandedJobs assertion passes by construction. The press
#     needs no edit either: its keep-up list already excludes `ntfy` in whichever dialect
#     it is declared (measured live by hub, the other keep-up member, since session 10).
#   * No inner unit waits for the network at start (the READY-deadlock rule): ntfy binds
#     loopback, nginx binds 0.0.0.0, netbird connects async after fork.
#
# OPS, from msa2:
#   systemctl -M ntfy list-units --state=failed      # what hosts_msa2's sweep reads
#   journalctl -M ntfy -u ntfy-sh -n 20              # the pager's own log
#   systemctl -M ntfy reload nginx                   # what the cert path unit runs
{ config, lib, pkgs, ... }:

let
  # The estate's page rule (modules/nginx-page-revalidate.nix), bound from the HOST's config.
  pageRule = config.manamesh.nginxPageRevalidate;

  # ⭐ THE DOOR RULE ([[poke-topics-fixed-body-row]]; ADR-0008 and ADR-0033 amended 2026-10-12; Daniel,
  # that day: "door rule is good then"). A topic that only carries pokes takes at most a poke: nginx
  # answers 413 to a publish whose body is larger than `pokeBytes` on EVERY address but the ones listed
  # in `pageDoors`, and ntfy never sees it. What it is for is one mistake — a GitLab webhook made by
  # hand, which sends the whole event as its body (commit texts, file names, authors' addresses, 2 to
  # 15 KB) to a topic every peer that reaches ntfy can read for twelve hours. A declared poke is 13 or
  # 15 bytes (hosts/msa2/gitlab-users.nix, forgebee's modules/forge-users.nix), a hand poke `go`.
  #   * It is default-deny by address: a topic nobody listed here is a poke topic.
  #   * ntfy's own limit is not touched (128K, below): one number for all of ntfy cannot sit between
  #     the press's own pages — 1.8 KB for the completion page of 2026-10-09, cut nowhere — and the
  #     smallest whole event read, 2.1 KB.
  #   * What it does NOT stop, each fired by checks.ntfy-door and said in its test: a publisher that
  #     writes ntfy's own JSON to the root names its topic inside the body, so the root's page fits any
  #     topic; and a message carried in the address or in a header has no body to measure. Neither is a
  #     webhook's event: GitLab sends that as the body, and to the root it lacks a topic (400).
  #   * A refused hook is backed off by GitLab — wanted for a hook made by hand. A DECLARED hook that
  #     lost its template would be refused too and its pokes stop until the accounts unit next runs
  #     (a boot, or a change to its list: it asserts the template and re-arms the hook); the
  #     subscribers' timers cover meanwhile. Before this rule that hook kept working and leaked.
  pokeBytes = 128;
  # The addresses that take a page — the phone's two topics, and the root, where Gatus's alerts arrive
  # as ntfy's JSON (control/watchpi/gatus/config.yaml: `url` with no topic in it). A publisher of
  # pages on any other address needs its address here first: checks.ntfy-door holds the four that
  # exist — the press, Gatus, the games reaper, nas's Pi watchdog — to this list.
  pageDoors = [ "/" "/manamesh-alerts" "/manamesh-update" ];
in
{
  containers.ntfy = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.244.1";
    localAddress = "172.31.244.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      # The message cache + (empty) auth db. Same path inside and out — the pod's tree IS
      # this module's tree (settings below point ntfy at the pod's own file names);
      # kopia's nightly job keeps working because backups.nix speaks the container@
      # dialect. Ownership: see ⭐ 3.
      "/var/lib/ntfy" = { hostPath = "/var/lib/ntfy"; isReadOnly = false; };
      "/etc/tls" = { hostPath = "/var/lib/acme/manamesh.org"; isReadOnly = true; };
    };

    # netbird enrollment/connect happens after start (the unit doesn't wait on it), but
    # first boot of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { config, lib, ... }: {
      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per
      # naive container). Captured from the OUTER module scope on purpose — which is also
      # what carries the fromUnstable overlay, so pkgs.ntfy-sh here IS 2.27.0 (⭐ 1).
      nixpkgs.pkgs = pkgs;
      # Matches the other eleven containers and the host (modules/base.nix): this
      # container inherits state written in the 25.11 era (the pod's netbird identity,
      # the message cache). Never change it after first boot.
      system.stateVersion = "25.11";

      # The peer name — the netbird client reports the system hostname, so the peer, its
      # DNS label, its mesh IP (100.94.40.26 — hard-pinned in five files, see the header)
      # and the Gatus row all keep the names they had.
      networking.hostName = "ntfy";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS
      # integration wants.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;

      # Kernel WG fwmark routing — netns-scoped, mirrors the sidecar's compose sysctl.
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the seed unit
      # on the host and this module can never drift apart on the path. No setup key: the
      # identity is SEEDED from the pod's volume once (ntfy-nb-migrate below), which is
      # why sops.secrets."ntfy_nb_setup_key" retired with the pod.
      services.netbird.clients.ntfy = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-ntfy";
      };

      # ⭐ The pinned uid — see ⭐ 2/3. NOT an allocation: the module declares the
      # `ntfy-sh` user uid-less and its unit sets DynamicUser=true; the static number
      # wins (systemd.exec(5)), lands on the host's bind-mounted tree, and
      # hosts/msa2/services.nix pre-owns the tree to match.
      users.groups.ntfy-sh.gid = 1400;
      users.users.ntfy-sh = { uid = 1400; isSystemUser = true; group = "ntfy-sh"; };

      # The pod's `app` service, 1:1 — same version (2.27.0 via fromUnstable = the pod's
      # exact tag, ⭐ 1), same tree, same bind port, and the retired config/server.yml
      # carried verbatim into settings. The module renders these to server.yml and runs
      # `ntfy serve -c` on it.
      services.ntfy-sh = {
        enable = true;
        settings = {
          # Public identity (behind the TLS-terminating nginx below — ADR-0006/0012).
          base-url = "https://ntfy.manamesh.org";

          # Loopback inside the netns; nginx (same netns) proxies wt0:443 -> here. NOT
          # :80 — nginx owns :80 (redirect) + :443. (Also the module default; declared
          # because nginx's upstream below must match it forever.)
          listen-http = "127.0.0.1:2586";

          # Trust the netns's nginx for X-Forwarded-* (real client IP, rate-limit
          # attribution).
          behind-proxy = true;

          # Durable state on NVMe (bind-mounted /var/lib/ntfy) — the POD's file names,
          # overriding the module's /var/lib/ntfy-sh defaults, so the migration reads
          # the same bytes. The cache is a rolling buffer of recently-published messages
          # (delivery retry / brief history); kopia-jobbed since 2026-08-18 for the
          # press's stop -> backup -> start-first window, not because it is precious.
          cache-file = "/var/lib/ntfy/cache.db";
          cache-duration = "12h";

          # No per-topic auth: the mesh (acc_ntfy + the two srv grants) is the boundary,
          # so unauthenticated reach == a trusted peer. The (empty) auth db exists only
          # so a per-user tightening is a later, purely additive change.
          auth-file = "/var/lib/ntfy/user.db";
          auth-default-access = "read-write";

          # Attachments stay OFF, as the pod had them (its server.yml never set this
          # key). The module would mkDefault a cache dir here, which ENABLES the
          # feature — an empty string keeps it off. checks.ntfy-invariants pins the
          # override; the VM test proves an upload is refused.
          attachment-cache-dir = "";

          # ⭐ 128K, not the 4K default — sized against two MEASURED boundaries, not
          # headroom for its own sake (32K 2026-08-09 deploy-event-poke; 128K 2026-08-12
          # hub-ci-poke). GitLab webhooks POST their whole JSON payload as the message
          # body, and ntfy rejects an over-limit body with HTTP 400 BEFORE it decides
          # what the message is (verified: 4000B -> 200, 4200B -> 400, and a `?message=`
          # override does NOT exempt the body). The failure ASYMMETRY sets the number:
          #   * a server-side 400 feeds GitLab's webhook AUTO-DISABLE — the silent
          #     fall-back-to-timer degradation the pokes exist to remove — so the cap
          #     sits far above any real payload (a one-commit push measured 3171 B; a
          #     pipeline event on a ~10-job gate is ~25K worst-realistic, ~5x margin);
          #   * past ~64K a message cannot reach an exec-style subscriber anyway
          #     (measured LIVE 2026-08-12: 50K delivered + exec'd, 70K and 100K
          #     published 200 but the ntfy CLI dropped them silently — its stream
          #     scanner's buffer, in front of the kernel's 128KiB-per-env-string exec
          #     cap, measured separately: 126K execs, 131.5K is E2BIG). That failure is
          #     CLIENT-side only — the message still publishes, the hook stays healthy,
          #     one poke is lost, the fallback timer covers.
          # The docs' FCM/APNS >4K warning is the relay path, unused here (no
          # upstream-base-url: Daniel's Android subscriber gets instant delivery from
          # this server directly, and no topic hashes leave to ntfy.sh — add the relay
          # only if an iOS subscriber ever needs it).
          # Since 2026-10-12 the reasoning above is history for the poke topics: no declared
          # webhook sends more than 15 bytes, and the door rule (this file's header) answers a
          # larger body there before ntfy sees it. The number stays (Daniel: "the char limit is
          # that high on purpose") and is what the page doors have.
          message-size-limit = "128K";

          log-level = "info";
        };
      };

      # ⭐ The sandbox door — see ⭐ 2 in the header. DynamicUser=true walls the unit off
      # the filesystem (its strict wall held against the module's own explicit
      # ProtectSystem=full — measured: "attempt to write a readonly database", the unit
      # dead in 184 ms), and /var/lib/ntfy is outside the unit's StateDirectory, so the
      # bind path is opened by name. checks.ntfy-invariants pins this line; the VM test
      # proves the write.
      systemd.services.ntfy-sh.serviceConfig.ReadWritePaths = [ "/var/lib/ntfy" ];

      # Mirror of the retired app/ntfy/config/nginx.conf, the jellyfin shape: websocket
      # upgrade on every proxied request (a subscription — /<topic>/json|sse|ws — is a
      # LONG-LIVED stream), streams never spooled or cut, the estate headers, modest
      # publish bodies (attachments are off).
      services.nginx = {
        enable = true;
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
        upstreams.ntfy_app.servers."127.0.0.1:2586" = { };

        virtualHosts."ntfy.manamesh.org" = {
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
            add_header X-Manamesh-Pod                    "ntfy"        always;

            # The door rule (the header's ⭐): a poke's worth of body, on every address that is
            # no page door.
            client_max_body_size ${toString pokeBytes};

            proxy_http_version 1.1;
            proxy_set_header Host              $host;
            proxy_set_header X-Real-IP         $remote_addr;
            proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto https;
            proxy_set_header Upgrade           $http_upgrade;
            proxy_set_header Connection        $connection_upgrade;

            # Subscriptions stream indefinitely — never spool or cut.
            proxy_buffering         off;
            proxy_request_buffering off;
            proxy_read_timeout      3600s;
            proxy_send_timeout      3600s;
          '';
          locations = {
            # Every address that is no page door — the poke topics, a topic nobody listed, and every
            # subscription (a GET, which has no body). The body is read whole before ntfy is asked:
            # with the server block's `proxy_request_buffering off`, a body sent without a length is
            # passed on as it arrives, and ntfy kept a piece of one that nginx had answered 413 —
            # `triggered`, its word for an empty body, or the first hundred bytes (measured
            # 2026-10-12 on this config in front of this ntfy; checks.ntfy-door fires both).
            "/" = {
              proxyPass = "http://ntfy_app";
              extraConfig = "proxy_request_buffering on;";
            };
          }
          # The page doors keep what every address had until the rule: nginx's 15M, the pod's own
          # number, under which ntfy's 128K is the limit that answers.
          // lib.genAttrs (map (door: "= ${door}") pageDoors) (_: {
            proxyPass = "http://ntfy_app";
            extraConfig = "client_max_body_size 15M;";
          });
        };

        # Mesh-only; no ACME http-01 here (the wildcard is DNS-01 on msa2). Bounce
        # plaintext.
        virtualHosts."http-redirect" = {
          serverName = "_";
          default = true;
          listen = [
            {
              addr = "0.0.0.0";
              port = 80;
            }
          ];
          locations."/".extraConfig = ''
            return 301 https://ntfy.manamesh.org$request_uri;
          '';
        };
      };

      # The mesh ACL is the real boundary (ADR-0004/0013); this is the inner firewall not
      # getting in the way of wt0 inbound — and ONLY wt0 (ADR-0080's cable rule). ntfy's
      # own 2586 stays closed here: loopback serves nginx, nothing else.
      networking.firewall.interfaces.wt0.allowedTCPPorts = [
        80
        443
      ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [
    {
      name = "ntfy";
      subnet = "172.31.244.0/24";
    }
  ];

  # Reload the container's nginx when the wildcard renews in place (~day 60) — the
  # vault-cert-reload pattern, lane-1 form: the acme renew service runs as the
  # unprivileged `acme` user, so a ROOT path-watcher fires the reload, and `systemctl -M`
  # replaces the pod era's `docker exec ntfy-nginx nginx -s reload` (ADR-0080 rule 3).
  # Moved here from hosts/msa2/services.nix with the migration: the reload path ships
  # with the shape.
  systemd.paths.ntfy-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.ntfy-cert-reload = {
    description = "Reload ntfy's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.systemd}/bin/systemctl -M ntfy reload nginx || true
    '';
  };

  # The one-time migration shim (ntfy-nb-migrate, the dndlog…jellyfin procedure) did its
  # job on 2026-08-31 21:36:37Z — journal: "seeded netbird identity from
  # manamesh-ntfy_nb-state" — and was removed with the task's close. The identity's live
  # home is /var/lib/nixos-containers/ntfy/var/lib/netbird-ntfy/config.json; the peer
  # came back at the SAME 100.94.40.26 (witnessed from nixmain at every 5 s tick across
  # the switch), so the five pinned sites and every DNS-name consumer never noticed, and
  # a deliberate restart drill (4.1 s) proved the identity durable with the shim's
  # condition already false.
  #
  # The pod's `manamesh-ntfy_nb-state` docker volume STILL EXISTS and nothing reads it;
  # its deletion is Daniel's call, in the credential-move order every earlier container
  # used: cmp the volume's default.json against the live config.json (byte-identical
  # expected), delete, then a full `systemctl restart container@ntfy` proving wt0 back at
  # the same IP with no fallback copy in existence. If the identity is ever lost, the
  # recovery path is in the README's identity section (fresh enrolment — and the five
  # pinned sites move in the same MR if the IP comes back different).
}
