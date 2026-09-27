# hosts/msa2/imagegen-control.nix — the wall's button that ends an imagegen session
# ([[imagegen-wall-release]], ADR-0067's amendment of 2026-09-27, ADR-0088 §2).
#
# The fourth wall verb, and the first that is not on the mesh. The hub is a lane-1 container on
# this box, so its nginx reaches this daemon through a unix socket in a directory mounted into
# the hub container and nowhere else (app/hub/container.nix) — no port, no NetBird policy, no
# bearer. Who can connect is who can see the socket: root on msa2, and the hub's nginx, whose gid
# 60 is the socket's only group (msa2 itself runs no nginx — hosts/msa2/tls.nix). ONE verb, the
# end hosts/msa2/dgpu.md documents: POST /_session/stop {"force": true} on imagegen's supervisor,
# whatever is rendering (Daniel: "button pressed - shutdown imagegen"). The pod stays up.
#
# systemd owns the socket (socket activation, Accept=no): it exists from boot, outlives every
# restart of the daemon, and carries its owner and mode as declarations — so the container's
# directory bind never dangles and the daemon needs no privilege to make it. The daemon runs as a
# DynamicUser whose one extra group is 101, imagegen nginx's gid and the group of the
# supervisor's socket directory (`d /var/lib/imagegen/run 0750 33 101`, hosts/msa2/services.nix;
# the socket inside is 0666) — so it reaches that socket and nothing else of imagegen's.
# checks.hub-invariants pins both halves.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.imagegenControl;
in
{
  options.manamesh.imagegenControl = {
    enable = lib.mkEnableOption "imagegen-control (the wall's button that ends an imagegen session)";

    socketDir = lib.mkOption {
      type = lib.types.str;
      default = "/run/imagegen-control";
      readOnly = true;
      description = "Where the release socket lives — the one spelling the socket unit, the hub container's bind and its nginx route all read.";
    };

    supervisorSocket = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/imagegen/run/supervisor.sock";
      readOnly = true;
      description = "imagegen's supervisor socket on the host (app/imagegen/compose.yaml binds /var/lib/imagegen/run at /run/imagegen).";
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.sockets.imagegen-control = {
      description = "imagegen-control's socket — the wall's end-the-session button ([[imagegen-wall-release]])";
      wantedBy = [ "sockets.target" ];
      # The hub container binds this socket's DIRECTORY, and nspawn refuses to start on a bind
      # whose source is missing — so the socket (and systemd's mkdir of its directory) comes first.
      before = [ "container@hub.service" ];
      socketConfig = {
        ListenStream = "${cfg.socketDir}/release.sock";
        SocketUser = "root";
        SocketGroup = "nginx";
        SocketMode = "0660";
        DirectoryMode = "0755";
      };
    };

    systemd.services.imagegen-control = {
      description = "imagegen-control — ends imagegen's session for the wall's button ([[imagegen-wall-release]])";
      requires = [ "imagegen-control.socket" ];
      after = [ "imagegen-control.socket" ];
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python3 ${./imagegen-control}/imagegen_control.py ${cfg.supervisorSocket}";
        Restart = "on-failure";
        RestartSec = "5s";
        DynamicUser = true;
        SupplementaryGroups = [ "101" ];
        # It speaks to two unix sockets and nothing else.
        PrivateNetwork = true;
        RestrictAddressFamilies = [ "AF_UNIX" ];
        CapabilityBoundingSet = "";
        ProtectHome = true;
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectControlGroups = true;
        LockPersonality = true;
        MemoryDenyWriteExecute = true;
        SystemCallArchitectures = "native";
      };
    };
  };
}
