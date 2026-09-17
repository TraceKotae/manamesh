# app/jellyfin — Jellyfin, the media server, as the estate's ELEVENTH lane-1 service
# (ADR-0080, [[service-shape-migrate-jellyfin]]): an nspawn NixOS container, no image, no
# sidecar container, no digest to type — jellyfin's version is the package set's and moves
# on every press. Inside ONE netns live four ordinary systemd units — jellyfin itself
# (services.jellyfin, SQLite, the SAME /var/lib/jellyfin tree the pod wrote), nginx (the
# wildcard terminator the pod's config/nginx.conf used to be), the NetBird client (the
# SAME mesh peer `jellyfin`), and resolved. Inbound stays exactly the three policies
# netbird/ names, all :443: acc_jellyfin (Daniel's devices), srv_acc_monitor (the Pi's
# Gatus /health probe), srv_acc_jellyfin (msa2's prune poke + kestra's media-rescan flow).
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD — three things, all measured by the jfspike
# spike (landed 965e8a1, probed 2026-08-31 19:31–19:40Z, receipts in the task Log; the
# spike file is deleted by this MR):
#
#   ⭐ 1. THE FIRST NETWORK MOUNT ACROSS THE BOUNDARY — AND THE RELATIONSHIP IS UNIT-LEVEL,
#   NOT NAMESPACE-LEVEL. /media is nas's tank/media through msa2's automount trigger, and
#   the containers module turns every bindMount source into RequiresMountsFor, so this
#   unit gets Requires=tank.mount + After=tank.mount generated for it. Both directions
#   were measured on jfspike:
#     * START pulls the mount up: `systemctl start container@jellyfin` with tank.mount
#       inactive mounted and started cleanly in ~3 s.
#     * A tank.mount STOP takes the container down with it — a CLEAN stop, so
#       Restart=on-failure correctly does nothing and NOTHING restarts it afterward
#       (a converge starts only new/changed units). That is the storage-reboot rule
#       ("storage reboots only under stopped consumers") enforced by systemd for this
#       consumer — and it is why hosts/msa2/storage.nix dropped the automount's
#       idle-timeout in this same MR: a natural expiry would have been a permanent,
#       quiet media-server stop. After deliberate nas maintenance, START THIS CONTAINER
#       (the runbook's start-consumers step; Gatus services_jellyfin reds until then).
#   The boot race is also measured (2026-08-30 boot: first mount attempt died at the old
#   30 s mount-timeout while the mesh warmed, remounted 0 s later): storage.nix's
#   mount-timeout is now 120 s so the mount's own NFS retry loop can ride out mesh
#   warm-up instead of failing this unit's start job (a start job killed by a failed
#   dependency does NOT Restart — only the unit's own process failures do).
#
#   ⭐ 2. THE FIRST DEVICE ACROSS THE BOUNDARY (ADR-0039's opt-in contract, lane-1 form).
#   THE DEVICE IS THE iGPU, BY DECISION — /dev/dri/by-path/pci-0000:01:00.0-render, the
#   Radeon 610M ADR-0039 bought. It is named by its PCI address because a NUMBER is not a
#   name: the R9700's arrival on 2026-09-05 took `renderD128` from the iGPU, and this
#   grant — which said `renderD128` — silently moved a media server onto a 300 W compute
#   card nobody had chosen ([[jellyfin-gpu-device-pin]]). Daniel's call: the iGPU is more
#   than enough here, and a media server has no business waking a 300 W compute card at all
#   — which it did, on every restart (measured: jellyfin Started 21:09:49Z, the card's SMU
#   resumed 21:09:56Z). The grant below is what stops that: an unlisted node under
#   DevicePolicy=closed cannot be opened, measured as case C further down.
#
#   The door has THREE declared halves, not two — the third is nixpkgs', easy to miss:
#     * the OUTER DeviceAllow — `allowedDevices` below; container@ is DevicePolicy=closed;
#     * the /dev/dri BIND below — the node must EXIST inside before it can be opened
#       (the bind carries `by-path/` and its relative symlinks in with it, verified live);
#     * the INNER DeviceAllow — services.jellyfin's own module writes
#       `DeviceAllow=${hardwareAcceleration.device} rw` onto jellyfin.service, so the
#       option below is BOTH the encoding config and a second cgroup grant. One value,
#       two fences: they cannot drift, which is why the by-path name is spelled once.
#   Plus the inner userspace: hardware.graphics.enable, because a device node without the
#   Mesa/VAAPI stack behind /run/opengl-driver gives "no VA display" (all store paths
#   shared with the host's own igpu.nix stack). The render group is the SAME static gid
#   303 on both sides (nixpkgs ids.nix, declared unconditionally), so membership is the
#   whole grant — declared even though the render nodes sit 0666 today, because the udev
#   default could tighten (the pod compose's own reasoning, carried over).
#
#   WHY A SYMLINK IS SAFE HERE — measured 2026-09-05, not assumed. systemd stat()s a
#   DeviceAllow path and keeps its major:minor, so it FOLLOWS the symlink; three transient
#   units on msa2 proved it as a set, because the positive alone proves nothing:
#     A  grant = by-path/pci-0000:01:00.0-render → open renderD129   → SUCCEEDED
#     B  grant = renderD128 (literal)            → open renderD129   → DENIED  ← the
#        negative control: without it, A only shows that something let the open through
#     C  grant = by-path/pci-0000:01:00.0-render → open renderD128   → DENIED  ← the
#        grant is SPECIFIC; the R9700 is simply not reachable from in here
#   Re-proven through the real unit-file parser (systemd-analyze verify + a loaded unit),
#   not just systemd-run's transient path: systemd keeps the colon path verbatim.
#   ⚠ The sad path is SILENT: a DeviceAllow whose path does not exist is skipped with a
#   debug line and no grant — not a failed unit. udev creates the node and its by-path
#   symlink in ONE rule run (systemd's own 60-drm.rules), so the symlink is never later
#   than the node, and the risk is exactly the one `renderD128` already carried.
#   ⚠ The by-path name is stable BECAUSE the BDF is: msa2's persistent journal shows
#   `amdgpu 0000:01:00.0` alone on the pre-card boots, so a boot with the OCuLink dock
#   unpowered (dgpu.md rule 1's failure case) does not renumber the iGPU — the two GPUs
#   hang off different root ports with non-sequential BIOS bus ranges (iGPU behind
#   00:08.1 → bus 1; the dock behind 00:01.1 → buses 4-6).
#
#   Receipts: the jfspike spike enumerated H264 + HEVC/HEVC10 decode AND encode
#   entrypoints as uid 1200 + render and completed a real /media-read → h264_vaapi 720p
#   encode rc=0 — both on THIS silicon, since the spike predates the R9700 and
#   `renderD128` was the iGPU then. Re-read 2026-09-05 with the card present: vainfo on
#   the iGPU still lists H264/HEVC/HEVC10 VLD + EncSlice and VP9/AV1 decode — exactly the
#   set ⭐ 3 declares, so the declaration and the device now agree (pointed at the R9700
#   they did not: that card HAS AV1 encode and this config says it has none).
#
#   ⭐ 3. THE TRANSCODE CONFIG IS DECLARED, NOT CLICKED — and the pod era is the reason.
#   The live encoding.xml read at pickup said HardwareAccelerationType=none: the pod
#   NEVER hardware-transcoded, because "enable VAAPI in the admin UI" (README first-run
#   step 3) was a click nobody ever made — the exact in-app-setup-is-not-declarative cost
#   ADR-0040 priced in, now measured. forceEncodingConfig=true makes this file the
#   truth on every start (the dashboard loses encoding authority — Daniel's call,
#   2026-08-31; a backup of any UI-edited file is kept by the module — though jellyfin
#   re-expands the file with its own defaults on every start, so that compare never
#   matches and the "backup" fires every time: 33 identical ones by 2026-09-05,
#   [[jellyfin-encoding-backup-pile]]). The declared set
#   is the RDNA2 / VCN 3.1.2 capability honestly: H.264 + HEVC (+10bit) + VP9 + AV1
#   decode, H.264 + HEVC encode, NO AV1 encode (the silicon has none). Tone-mapping
#   stays OFF for now — it matches the measured live state, and tone-mapping on AMD
#   VAAPI needs an OpenCL stack this estate has never proven; turning it on is its own
#   small task, not a rider on a cutover.
#
# Lane-1 mold notes (the rules; measurements in [[nspawn-first-container]] and the mold
# members' own headers):
#   * veth 172.31.245.0/24 — allocated DOWNWARD (dndlog .255 … hub .246, jellyfin .245).
#   * "jellyfin" is 8 chars — container name = peer name, no claude-usage split.
#   * uid 1200 is PINNED on both sides: the pod already ran as estate-assigned 1200
#     (ADR-0040 amended 2026-07-23), hosts/msa2/services.nix pre-owns the tree, and the
#     nixpkgs module's own user is uid-less isSystemUser — the vaultwarden number trap,
#     closed before it opens. The whole tree measured 1200:1200 at pickup: this
#     migration is not even a chown.
#   * dataDir = /var/lib/jellyfin/config maps the pod's image layout 1:1 (the image ran
#     JELLYFIN_DATA_DIR=/config on that host path; configDir/logDir defaults then land on
#     the image's /config/config + /config/log exactly). Same path inside and out —
#     nothing copies, and a rollback to the pod generation reads what this wrote.
#   * The inner unit's sandbox was READ, not assumed (the hub lesson): ProtectSystem=true
#     (not strict — /var stays writable), PrivateDevices=false with DeviceAllow from the
#     hardwareAcceleration option, and every nspawn-incompatible hardening self-disables
#     on boot.isContainer. No ReadWritePaths needed.
#   * TLS: the host wildcard bind-mounted RO; in-place renewal is picked up by the
#     path unit at the bottom of this file (systemctl -M replaces docker exec).
#   * No secret inside AT ALL: the only sops value the pod held was the NB setup key,
#     retired by identity seeding — so no age identity, no envelope, no sops import.
#     Both Jellyfin API keys live OUTSIDE and are untouched (the prune's on msa2,
#     media-rescan's in kestra's envelope); they are DB rows in /config, carried with
#     the tree.
{ config, lib, pkgs, ... }:

let
  # The estate's page rule (modules/nginx-page-revalidate.nix), bound from the HOST's config.
  pageRule = config.manamesh.nginxPageRevalidate;
in
{
  containers.jellyfin = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.245.1";
    localAddress = "172.31.245.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      # The library DB + metadata + cache. Same path inside and out — the pod's tree IS
      # this module's tree; kopia's nightly job (modules/backup-jobs.nix, config subtree
      # only) keeps working because backups.nix speaks the container@ dialect.
      "/var/lib/jellyfin" = { hostPath = "/var/lib/jellyfin"; isReadOnly = false; };
      # The media library — nas tank/media through the automount trigger, READ-ONLY
      # (jellyfin writes artwork/metadata to /config, never the library). See ⭐ 1.
      "/media" = { hostPath = "/tank/media"; isReadOnly = true; };
      "/etc/tls" = { hostPath = "/var/lib/acme/manamesh.org"; isReadOnly = true; };
      # The render nodes must EXIST inside; access is the DeviceAllow below. See ⭐ 2.
      "/dev/dri" = { hostPath = "/dev/dri"; isReadOnly = false; };
    };
    # The outer half of the device door: container@ is DevicePolicy=closed. The iGPU's
    # render node ONLY, by PCI address — never a renderD<n>/card<n> number (⭐ 2; the
    # rule is ADR-0082's decision 4, and flake.nix's gpu-device-by-path check enforces it
    # for every container). The render node alone: the card<n> nodes stay out (VAAPI
    # needs no modesetting node), and so does the R9700 — that deny is the whole point.
    allowedDevices = [
      {
        node = "/dev/dri/by-path/pci-0000:01:00.0-render";
        modifier = "rw";
      }
    ];

    # netbird enrollment/connect happens after start (the unit doesn't wait on it), but
    # first boot of the inner system is more than the 1-min nspawn default — and dotnet's
    # first start is not instant either.
    timeoutStartSec = "3min";

    config = { config, lib, ... }: {
      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per
      # naive container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      # Matches the other ten containers and the host (modules/base.nix): this container
      # inherits state written in the 25.11 era (the pod's netbird identity, the library
      # DB). Never change it after first boot.
      system.stateVersion = "25.11";

      # The peer name — the netbird client reports the system hostname, so the peer, its
      # DNS label, its mesh IP and the Gatus row all keep the names they had.
      networking.hostName = "jellyfin";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS
      # integration wants.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;

      # Kernel WG fwmark routing — netns-scoped, mirrors the sidecar's compose sysctl.
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the seed unit
      # on the host and this module can never drift apart on the path. No setup key: the
      # identity is SEEDED from the pod's volume once (jellyfin-nb-migrate below), which
      # is why sops.secrets."jellyfin_nb_setup_key" retired with the pod.
      services.netbird.clients.jellyfin = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-jellyfin";
      };

      # The inner half of the device door — Mesa + radeonsi VAAPI behind
      # /run/opengl-driver. See ⭐ 2.
      hardware.graphics.enable = true;

      # ⭐ The pinned uid — see the header. NOT an allocation: this number lands on the
      # host's bind-mounted tree, and hosts/msa2/services.nix pre-owns the tree to match
      # (it already did in the pod era — same uid, same convention). render membership is
      # the device grant (static gid 303 on both sides).
      users.groups.jellyfin.gid = 1200;
      users.users.jellyfin = {
        uid = 1200;
        group = "jellyfin";
        extraGroups = [ "render" ];
        isSystemUser = true;
        description = "jellyfin (the media server; owns /var/lib/jellyfin)";
      };

      # The pod's `app` service, 1:1 — same version (10.11.11 at this pin = the pod's
      # exact tag, re-verified at pickup), same tree, same bind port. The transcode block
      # is ⭐ 3: declared, capability-honest, forced.
      services.jellyfin = {
        enable = true;
        dataDir = "/var/lib/jellyfin/config";
        cacheDir = "/var/lib/jellyfin/cache";
        # openFirewall stays false — the door below is wt0-only, and 8096 is loopback's.
        hardwareAcceleration = {
          enable = true;
          type = "vaapi";
          # The SAME by-path name as allowedDevices above, and it must be: the module
          # spends this value twice — <VaapiDevice> in encoding.xml (which ffmpeg takes
          # verbatim as `-init_hw_device drm=dr:<path>`) and a second DeviceAllow on
          # jellyfin.service itself. See ⭐ 2's three halves.
          device = "/dev/dri/by-path/pci-0000:01:00.0-render";
        };
        forceEncodingConfig = true;
        transcoding = {
          enableHardwareEncoding = true;
          # VCN 3.1.2: H.264 (always on) + HEVC encode; NO AV1 encode (RDNA3+ only).
          hardwareEncodingCodecs.hevc = true;
          hardwareDecodingCodecs = {
            h264 = true;
            hevc = true;
            hevc10bit = true;
            vp9 = true;
            av1 = true;
          };
          # OFF is a decision, not a default (the module's default is true): it matches
          # the measured live state, and tone-mapping on AMD VAAPI needs an unproven
          # OpenCL stack. Its own follow-up task, never a cutover rider. HDR content
          # transcodes without tone-mapping until then (washed-out colors on SDR
          # clients — the same behavior the pod era had).
          enableToneMapping = false;
        };
      };

      # Where the pod's image sent every stray cache (XDG_CACHE_HOME=/cache): mesa's
      # shader cache, dotnet, fontconfig. Without it mesa disables its shader cache
      # against the system user's HOME=/var/empty — measured in the spike.
      systemd.services.jellyfin.environment.XDG_CACHE_HOME = "/var/lib/jellyfin/cache";

      # Mirror of the retired app/jellyfin/config/nginx.conf, the vaultwarden shape:
      # websocket upgrade on every proxied request (the /socket live channel), streams
      # never spooled or cut, the estate headers, 100M dashboard uploads.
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
        upstreams.jellyfin_app.servers."127.0.0.1:8096" = { };

        virtualHosts."jellyfin.manamesh.org" = {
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
            add_header X-Manamesh-Pod                    "jellyfin"    always;

            # Dashboard plugin/image/subtitle uploads (media itself lands server-side).
            client_max_body_size 100M;

            proxy_http_version 1.1;
            proxy_set_header Host              $host;
            proxy_set_header X-Real-IP         $remote_addr;
            proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto https;
            proxy_set_header Upgrade           $http_upgrade;
            proxy_set_header Connection        $connection_upgrade;

            # Video streams + the /socket WebSocket are long-lived — never spool or cut.
            proxy_buffering         off;
            proxy_request_buffering off;
            proxy_read_timeout      3600s;
            proxy_send_timeout      3600s;
          '';
          locations."/".proxyPass = "http://jellyfin_app";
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
            return 301 https://jellyfin.manamesh.org$request_uri;
          '';
        };
      };

      # The mesh ACL is the real boundary (ADR-0004/0013); this is the inner firewall not
      # getting in the way of wt0 inbound — and ONLY wt0 (ADR-0080's cable rule).
      # jellyfin's own 8096 stays closed here: loopback serves nginx, nothing else.
      networking.firewall.interfaces.wt0.allowedTCPPorts = [
        80
        443
      ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [
    {
      name = "jellyfin";
      subnet = "172.31.245.0/24";
    }
  ];

  # Reload the container's nginx when the wildcard renews in place (~day 60) — the
  # vaultwarden pattern, lane-1 form: the acme renew service runs as the unprivileged
  # `acme` user, so a ROOT path-watcher fires the reload, and `systemctl -M` replaces the
  # pod era's `docker exec` (ADR-0080 rule 3).
  systemd.paths.jellyfin-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.jellyfin-cert-reload = {
    description = "Reload jellyfin's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.systemd}/bin/systemctl -M jellyfin reload nginx || true
    '';
  };

  # The one-time migration shim (jellyfin-nb-migrate, the dndlog…hub procedure) did its
  # job on 2026-08-31 20:01:31Z — journal: "seeded netbird identity from
  # manamesh-jellyfin_nb-state" — and was removed with the task's close. The identity's
  # live home is /var/lib/nixos-containers/jellyfin/var/lib/netbird-jellyfin/config.json.
  #
  # The pod's `manamesh-jellyfin_nb-state` docker volume is GONE too (Daniel's call,
  # 2026-08-31). Proven in that order, per the credential-move rule: `cmp` reported the
  # volume's default.json BYTE-IDENTICAL to the container's config.json (2018 bytes) and
  # no container referenced the volume; then, after the delete (20:45:29Z), a full
  # `systemctl restart container@jellyfin` brought wt0 back at the SAME 100.94.209.4
  # with no fallback copy in existence, all four inner units active and /health
  # answering through the front door. If the identity is ever lost, the recovery path is
  # in the README's Secrets section (taint the one-off key in netbird/setup-keys.tf).
}
