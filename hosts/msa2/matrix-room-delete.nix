# hosts/msa2/matrix-room-delete.nix — msa2 closes an obsidianai workspace's Matrix room when the bot asks, and wipes
# it a day later (ADR-0030, amended 2026-12-02 and 2026-12-04; ADR-0068 #14; [[obsidianai-room-delete-refused]],
# [[obsidianai-ended-room-in-client]]).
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
#   * WHAT IT CLOSES. A room obsidianai made that is neither a Space nor a room with an alias — a workspace, never
#     a main room or a Space — and nothing else; a room Synapse no longer knows is gone already. Synapse's own
#     delete, without its purge, makes every local member leave in their own name and keeps the room and its
#     events (the v2 API, asked until it ends; ./matrix-room-delete/driver.py).
#   * TWO STEPS (since 2026-12-04, Daniel: "a" — the room closes at once and is wiped a day later). With the purge
#     in the same call, a member's devices that did not fetch in those seconds were never told they had left —
#     the purge wipes the rows their next sync reads the leave from — and kept the room in their lists, Element X's
#     next sync failing outright. A closed room stays a day, so every device that fetches in it hears the leave;
#     then matrix-room-wipe, once a day, purges what Synapse lists as obsidianai's with no member joined, once
#     its last event — the leaves — is a day old: a room closed just after a run goes at the second, 24–48 h on.
#     It reads Synapse, not a list of its own, so a room it missed is taken the next day; it refuses a Space or a
#     room with a local alias (a main room), and never touches one somebody is in. A device that does not fetch
#     within the day keeps the room still; clearing its cache drops it.
#   * ONE LOGIN A BOOT. Synapse lets an account, and an address, log in five times at once and then once in about
#     5.5 minutes (1.166.0's rc_login defaults; homeserver.yaml sets none) — the budget matrix-users' own login
#     draws on, and that unit failing rolls a switch back. So @svc-admin's token is kept in /run, root's alone,
#     and a login happens only without one or when Synapse refuses it; a login then deletes the helper's older
#     devices, since Synapse keeps a device's older tokens alive. The socket's handlers and the wipe share the
#     token and one lock, so two never log in at once.
#   * FAILURE. A request is answered with each room's outcome. A handler that could not close a room it was
#     allowed to — Synapse down, a login refused, a delete that failed — exits 1, and msa2's failed-unit row says
#     so, as for the agent box (`systemctl reset-failed 'matrix-room-delete@*'` once it is understood). The bot
#     keeps a workspace open while its room stands, so the 30-day cleanup asks again the next day and `!end` can
#     be sent again. A wipe that failed a room or could not read Synapse's room list fails matrix-room-wipe.service
#     the same way, and the next day's run takes the room again (app/obsidianai/runbook.md, §A room that stands).
{ config, lib, pkgs, ... }:
let
  clientGroup = "matrix-room-delete-client";
  clientGid = 2102;
  socketDir = "/run/matrix-room-delete-socket";
  socket = "${socketDir}/room-delete.sock";
  stateDir = "/run/matrix-room-delete";
  maxRooms = 50; # rooms in one request, and rooms one wipe run purges; the rest wait a day
  perRoomSeconds = 75; # the driver asks a delete's status for 60 s; a room's other calls fit in the rest
  wipeAfter = 86400; # a closed room is purged once its last event — the close's leaves — is a day old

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
    wipe_after_seconds = wipeAfter;
  });

  # Root for three files alone — the password sops leaves root's, the docker socket, its own token — and through
  # docker's socket for what it runs in Synapse's pod: the socket's handlers and the wipe alike.
  hardening = {
    UMask = "0077";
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
  handler = "${pkgs.python3}/bin/python3 ${./matrix-room-delete/room_delete.py} --config ${handlerConfig}";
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
    manamesh.matrixRoomDelete = { inherit socketDir socket clientGroup clientGid handlerConfig maxRooms wipeAfter; };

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
      description = "Close obsidianai workspace rooms inside Synapse's pod, for one request on its socket (ADR-0030)";
      after = [ "docker.service" ];
      environment.PYTHONDONTWRITEBYTECODE = "1";
      serviceConfig = hardening // {
        ExecStart = "${handler} serve";
        StandardInput = "socket";
        StandardOutput = "socket";
        StandardError = "journal";
        RuntimeMaxSec = maxRooms * perRoomSeconds + 120;
      };
    };

    # The day-later wipe (TWO STEPS above). In the day, clear of the nightly windows — Synapse's pod stops for its
    # backup at 03:35 UTC (modules/backup-jobs.nix), the deploy loop keeps 03:00–06:00 UTC quiet — so a failed run
    # pages in waking hours. No catch-up of a run msa2 was down for: at boot it would race Synapse's pod coming up
    # and red msa2's row for a day, and the next day's run takes every room the missed one would have.
    systemd.services.matrix-room-wipe = {
      description = "Wipe obsidianai's workspace rooms a day after they closed, inside Synapse's pod (ADR-0030)";
      after = [ "docker.service" "manamesh-pod-matrix.service" ];
      environment.PYTHONDONTWRITEBYTECODE = "1";
      serviceConfig = hardening // {
        Type = "oneshot";
        ExecStart = "${handler} wipe";
        # a oneshot's start is unbounded unless it is told (systemd.service(5)); RuntimeMaxSec does not apply
        TimeoutStartSec = maxRooms * perRoomSeconds + 120;
      };
    };
    systemd.timers.matrix-room-wipe = {
      description = "Wipe obsidianai's closed workspace rooms once a day (ADR-0030)";
      wantedBy = [ "timers.target" ];
      timerConfig.OnCalendar = "*-*-* 10:15:00 UTC";
    };
  };
}
