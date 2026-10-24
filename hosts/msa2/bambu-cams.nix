{ config, lib, pkgs, ... }:
# hosts/msa2/bambu-cams.nix — the printers' cameras for the hub's page ([[printer-camera-hub-stream]],
# ADR-0093's amendment #8).
#
# probepi hands msa2 a camera live on its wt0:8734 (bambu-live, amendment #7), one session per camera
# at a time. bambu-cams holds that one connection for every viewer and hands each of them what probepi
# sends, letting the camera go ten seconds after the last viewer leaves; the hub's page decodes it
# (app/hub/site/cams.js), so nothing is decoded or re-encoded on msa2 (Daniel, 2026-10-24: "we can go
# with A"). What it answers, and how a slow viewer is kept from slowing the rest: bambu_cams.py.
#
# The hub is a lane-1 container on this box, so its nginx reaches bambu-cams the way it reaches
# imagegen-control: a unix socket systemd owns, in a directory mounted into the hub container and
# nowhere else (app/hub/container.nix) — root:nginx 0660, no port, no NetBird policy, no bearer. Who
# can connect is the hub's nginx and root on msa2. systemd starts the daemon at the first request
# (socket activation, Accept=no), and the socket outlives every restart of it.
#
# Its one way out is probepi's 8734, msa2's own grant there (netbird srv_acc_probepi_cams_tcp): the
# unit's IP filter allows that address alone, so whatever it is asked it reaches nothing else.
#
# Never a Gatus row (ADR-0093: none for the printers). The page says in words why a camera shows no
# picture — what probepi answered, or that it did not answer — and a fault of this code fails the
# unit, which msa2's health row counts like any failed unit. A daemon that cannot start ends FAILED
# rather than looping in auto-restart, which no failed-unit sweep sees: three starts a minute, the
# imagegen-control lesson.
#
# The socket's directory is tmpfiles' as well as the socket's: nspawn refuses to start the hub on a
# bind whose source does not exist, and tmpfiles makes it at boot before the container and again
# before a switch restarts units, whenever the new socket unit starts — the stills' rule
# (bambu-stats.nix).
let
  cfg = config.manamesh.bambuCams;

  # probepi's mesh address, pinned like every Pi's; bambu-stats pins the same one for 8733, and the
  # suite holds the two equal.
  probepi = "100.94.130.54";
in
{
  options.manamesh.bambuCams = {
    enable = lib.mkEnableOption "bambu-cams (the printers' cameras for the hub's page)";

    socketDir = lib.mkOption {
      type = lib.types.str;
      default = "/run/bambu-cams";
      readOnly = true;
      description = "Where the cameras' socket lives — the one spelling the socket unit, the hub container's bind and its nginx routes all read.";
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.tmpfiles.rules = [ "d ${cfg.socketDir} 0755 root root -" ];

    systemd.sockets.bambu-cams = {
      description = "bambu-cams' socket — the printers' cameras for the hub's page ([[printer-camera-hub-stream]])";
      wantedBy = [ "sockets.target" ];
      before = [ "container@hub.service" ];
      socketConfig = {
        ListenStream = "${cfg.socketDir}/cams.sock";
        SocketUser = "root";
        SocketGroup = "nginx";
        SocketMode = "0660";
        DirectoryMode = "0755";
      };
    };

    systemd.services.bambu-cams = {
      description = "bambu-cams — one connection to each printer's camera on probepi, for every viewer of the hub's page";
      requires = [ "bambu-cams.socket" ];
      after = [ "bambu-cams.socket" ];
      startLimitIntervalSec = 60;
      startLimitBurst = 3;
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python3 ${./bambu-cams}/bambu_cams.py --source ${probepi}:8734";
        Restart = "on-failure";
        RestartSec = "5s";
        DynamicUser = true;
        # Its one way out: probepi's 8734. The listening socket is a unix one, which no IP filter sees.
        IPAddressDeny = "any";
        IPAddressAllow = [ "${probepi}/32" ];
        RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" ];
        # Two cameras' kept frames and four viewers' queues each, a few MB at the H2D's rate.
        MemoryMax = "128M";
        CapabilityBoundingSet = "";
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateDevices = true;
        PrivateTmp = true;
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectControlGroups = true;
        LockPersonality = true;
        MemoryDenyWriteExecute = true;
        SystemCallArchitectures = "native";
        SystemCallFilter = [ "@system-service" ];
      };
    };
  };
}
