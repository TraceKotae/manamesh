# hosts/msa2/matrix-room-delete.nix — msa2 deletes an obsidianai workspace's Matrix room when the bot asks
# (ADR-0030, amended 2026-12-02; ADR-0068 #14; [[obsidianai-room-delete-refused]]).
#
#   * WHY HERE. Synapse's admin API answers on its pod's loopback alone (ADR-0029: app/matrix/config/nginx.conf
#     routes none of it), so the bot's own DELETE through matrix.manamesh.org met nginx's 404 from the first day
#     and deleted nothing. msa2 already drives that API inside the pod as @svc-admin (./matrix-users.nix); this
#     makes the bot's one call the same way, and the API stays off the mesh.
#   * THE SOCKET. systemd owns it (Accept=yes: one handler per connection), in a folder bound read-only into the
#     obsidianai container alone (app/obsidianai/container.nix) — the agent box's shape (./obsidianai-box.nix).
#     Who can connect is root on msa2 and a process in group matrix-room-delete-client (2102), which inside the
#     container is the api unit's alone, where the bot runs. One line of JSON each way
#     (./matrix-room-delete/room_delete.py, its header).
#   * WHAT IT DELETES. A room obsidianai made that is neither a Space nor a room with an alias — a workspace, never
#     a main room or a Space — and nothing else; a room Synapse no longer knows is gone already. Synapse's own
#     delete makes every local member leave and purges the room (the v2 API, asked until it ends;
#     ./matrix-room-delete/driver.py).
#   * ONE LOGIN A BOOT. Synapse lets an account, and an address, log in five times at once and then once in about
#     5.5 minutes (1.166.0's rc_login defaults; homeserver.yaml sets none) — the budget matrix-users' own login
#     draws on, and that unit failing rolls a switch back. So @svc-admin's token is kept in /run, root's alone,
#     and a login happens only without one or when Synapse refuses it; a login then deletes the helper's older
#     devices, since Synapse keeps a device's older tokens alive.
#   * FAILURE. A request is answered with each room's outcome. A handler that could not delete a room it was
#     allowed to — Synapse down, a login refused, a purge that failed — exits 1, and msa2's failed-unit row says
#     so, as for the agent box (`systemctl reset-failed 'matrix-room-delete@*'` once it is understood). The bot
#     keeps a workspace open while its room stands, so the 30-day cleanup asks again the next day and `!end` can
#     be sent again.
{ config, lib, pkgs, ... }:
let
  clientGroup = "matrix-room-delete-client";
  clientGid = 2102;
  socketDir = "/run/matrix-room-delete-socket";
  socket = "${socketDir}/room-delete.sock";
  stateDir = "/run/matrix-room-delete";
  maxRooms = 50;
  perRoomSeconds = 75; # the driver asks a delete's status for 60 s; a room's other calls fit in the rest

  handlerConfig = pkgs.writeText "matrix-room-delete.json" (builtins.toJSON {
    docker = "${pkgs.docker}/bin/docker";
    container = "matrix-synapse";
    driver = "${./matrix-room-delete/driver.py}";
    password_file = config.sops.secrets."matrix_svc_admin_password".path;
    token_file = "${stateDir}/token";
    lock_file = "${stateDir}/lock";
    docker_config = "${stateDir}/docker-config"; # never made: the docker CLI then reads no config of root's
    server = "matrix.manamesh.org";
    creator = "@obsidianai:matrix.manamesh.org";
    max_rooms = maxRooms;
    per_room_seconds = perRoomSeconds;
    start_seconds = 60;
  });
in
{
  # What app/obsidianai/container.nix binds and grants, and what checks.matrix-room-delete reads.
  options.manamesh.matrixRoomDelete = lib.mkOption {
    type = lib.types.attrs;
    readOnly = true;
    internal = true;
    description = "msa2's room-delete socket for obsidianai's workspaces: its folder, its client group, its handler's configuration.";
  };

  config = {
    manamesh.matrixRoomDelete = { inherit socketDir socket clientGroup clientGid handlerConfig maxRooms; };

    # The socket's group on msa2, by name — systemd resolves SocketGroup= through the group database. It grants
    # nothing on msa2; inside the obsidianai container it is the api unit's.
    users.groups.${clientGroup}.gid = clientGid;

    # The socket's folder is made at sysinit, before any container starts, so obsidianai's container — which binds
    # it, and nspawn refuses a bind whose source is missing — never waits on this socket unit or fails with it.
    systemd.tmpfiles.rules = [ "d ${stateDir} 0700 root root -" "d ${socketDir} 0755 root root -" ];

    # ...and the container's own start pulls the socket in, ordered first. The socket's Before= alone held only
    # inside one transaction: the landing of 1a73c905 (2026-12-02) started container@obsidianai in a transaction of
    # its own, before the new socket existed — "Failed to clone /run/matrix-room-delete-socket: No such file or
    # directory" — and msa2 rolled the landing back.
    systemd.services."container@obsidianai" = {
      wants = [ "matrix-room-delete.socket" ];
      after = [ "matrix-room-delete.socket" ];
    };

    systemd.sockets.matrix-room-delete = {
      description = "Delete an obsidianai workspace's Matrix room, for the bot (ADR-0030)";
      wantedBy = [ "sockets.target" ];
      # the container binds this socket's DIRECTORY, and nspawn refuses to start on a bind whose source is missing
      before = [ "container@obsidianai.service" ];
      socketConfig = {
        ListenStream = socket;
        Accept = true;
        MaxConnections = 4;
        SocketUser = "root";
        SocketGroup = clientGroup;
        SocketMode = "0660";
        DirectoryMode = "0755";
      };
    };

    systemd.services."matrix-room-delete@" = {
      description = "Delete obsidianai workspace rooms inside Synapse's pod, for one request on its socket (ADR-0030)";
      after = [ "docker.service" ];
      environment.PYTHONDONTWRITEBYTECODE = "1";
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python3 ${./matrix-room-delete/room_delete.py} --config ${handlerConfig} serve";
        StandardInput = "socket";
        StandardOutput = "socket";
        StandardError = "journal";
        RuntimeMaxSec = maxRooms * perRoomSeconds + 120;
        UMask = "0077";
        # root for three files alone — the password sops leaves root's, the docker socket, its own token — and
        # through docker's socket for what it runs in Synapse's pod
        CapabilityBoundingSet = "";
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ReadWritePaths = [ stateDir ];
        ProtectHome = true;
        PrivateTmp = true;
        PrivateDevices = true;
        IPAddressDeny = "any";
        RestrictAddressFamilies = [ "AF_UNIX" ];
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectKernelLogs = true;
        ProtectControlGroups = true;
        ProtectClock = true;
        RestrictRealtime = true;
        RestrictSUIDSGID = true;
        LockPersonality = true;
        SystemCallArchitectures = "native";
      };
    };
  };
}
