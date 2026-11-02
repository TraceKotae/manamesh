# hosts/msa2/obsidianai-box.nix — the agent's box on msa2 (ADR-0095 §1, §5, §9; app/obsidianai-box): a
# small VM per run, started for one request on a socket that only the assistant's container sees.
#
#   * THE SOCKET. systemd owns it (Accept=yes: one launcher per connection), in a folder bound into the
#     obsidianai container alone (app/obsidianai/container.nix) — the imagegen-control shape (ADR-0067's
#     amendment of 2026-09-27). Who can connect is root on msa2 and a process in group
#     obsidianai-box-client (2101), which inside the container is the worker unit's alone; the api's
#     unit runs as the same user without it. MaxConnections is the hard ceiling: ADR-0095 §7's three
#     run boxes — the worker's boxed loops, `BOX_LOOPS` in app/obsidianai/src/worker/lanes.py, which the
#     gate's obsidianai suite holds to this — and the self-test's own.
#   * THE LAUNCHER (./obsidianai-box/launcher.py), root for three things alone — the run's credentials
#     in the doors' own files (./obsidianai-doors/doors_files.py; a Todoist stand-in besides for a
#     profile that names Todoist, [[obsidianai-gateway-todoist]]), the run's folders, and the uid it
#     drops to. Everything of the box runs as uid 2100: no account (an assertion keeps it so — through
#     /proc/<pid>/root a process of the same uid reads what the box reads), no capability, /dev/kvm
#     alone. Its unit's fences hold for the box's every process: no address but the two doors'
#     (IPAddressDeny/Allow, the cgroup's own filter), no device but /dev/kvm, the system read-only but
#     the box's own folders and the two doors' credential folders. A request is served or refused with
#     exit 0; the unit fails when the box could not be given, and msa2's failed-unit row says so.
#   * THE STORAGE. A conversation's under /var/lib/obsidianai-box/conversations on the root NVMe, the
#     box's uid's, in no backup and with no cap (ADR-0095 §10); a run's folder in memory, gone with it.
#     A turn's tree — the vault copy the worker hands in — on the NVMe too, in trees/<run>: handed back
#     as data when its job ran to the end, else parked in parked/<conversation>/<run>, out of every
#     box's view, until the conversation's `end` (§6). On disk, not in memory: a run that writes big
#     files fills nothing of msa2's /run. A chat room's read-only mounts (§2) are a copy the worker
#     hands in with each run, in the run's folder in memory and gone with it: a share no box can write,
#     capped at mounts_max ([[obsidianai-box-readonly-mounts]]).
#   * THE SELF-TEST (§9). obsidianai-box-check asks the socket for two boxes — a chat room's and a
#     headless lane's — hourly, at boot and three minutes after every switch of msa2's system, a
#     landing that changes the box among them, and pushes services_obsidianai-box
#     (./obsidianai-box/box_check.py says what it asks and what it cannot see). The gate builds the
#     guest and cannot boot it ([[gate-boots-a-vm]]).
#   * THE LOCAL PATHS (ADR-0068 #12): the socket, from the obsidianai container to msa2's host; and the
#     two relays a box gets, msa2's host to squid and the gateway in container-land.
{ config, lib, pkgs, ... }:
let
  doors = config.manamesh.obsidianaiDoors;
  pi = "100.94.182.150"; # Gatus on the Pi (:8080 on wt0); no DNS record -> by IP, as every reporter here

  uid = 2100;
  clientGroup = "obsidianai-box-client";
  clientGid = 2101;
  socketDir = "/run/obsidianai-box-socket";
  socket = "${socketDir}/box.sock";
  stateRoot = "/run/obsidianai-box";
  diskRoot = "/var/lib/obsidianai-box";
  conversations = "${diskRoot}/conversations";
  trees = "${diskRoot}/trees";
  parked = "${diskRoot}/parked";
  squidLog = "/var/log/obsidianai-squid/access.log";
  # one box's guest memory and processors; the unit's own memory adds the monitor's and the daemons'
  cpus = 4;
  memoryMiB = 8192;
  maxBoxes = 4;

  guest = import ../../app/obsidianai-box { inherit pkgs; };

  # the static list a box's profile is taken from (ADR-0095 §5): obsidianai's own file, rendered at build
  profiles = pkgs.runCommand "obsidianai-box-profiles.json"
    { nativeBuildInputs = [ (pkgs.python3.withPackages (ps: [ ps.pyyaml ])) ]; } ''
    python3 ${./obsidianai-box/render_profiles.py} ${../../app/obsidianai/config/vault-profiles.yaml} > $out
  '';

  launcherConfig = pkgs.writeText "obsidianai-box.json" (builtins.toJSON {
    guest = "${guest}";
    box_uid = uid;
    inherit cpus;
    memory = "${toString memoryMiB}M";
    stream_port = guest.streamPort;
    door_ports = guest.doorPorts;
    doors = {
      squid = { inherit (doors.squid) address port uid; logins = doors.logins; };
      gateway = { inherit (doors.gateway) address port uid; standins = doors.standins;
                  todoist_standins = doors.todoistStandins; reload_flag = doors.reloadFlag; };
    };
    profiles = "${profiles}";
    runs = "${stateRoot}/runs";
    instances = "${stateRoot}/instances";
    locks = "${stateRoot}/locks";
    inherit conversations trees parked;
    squid_log = squidLog;
    # each kind's clocks (ADR-0095 §7; the launcher's header, THE CLOCKS): a self-test's own ceiling;
    # every turn's 4 hours, and its backstop — 60 minutes after its CLI's first answer, for a run a
    # command the agent left running holds open; an `end` starts no box
    kinds = {
      selftest.ceiling = 300;
      turn = { ceiling = 4 * 3600; backstop = 3600; };
      end = { };
    };
    # what a request may hand in after its line: a turn's prompt (a first turn's runs to ~70 000
    # characters), a tree (a vault copy is 20–43 MiB today, 2026-10-24) and the copy of a chat room's
    # read-only mounts (27–29 MB each, 2026-10-25), which lives in msa2's memory while its run does
    prompt_max = 1024 * 1024;
    tree_max = 1024 * 1024 * 1024;
    mounts_max = 256 * 1024 * 1024;
    start_limit = 30;
    listed_limit = 20;
    tools = {
      monitor = "${pkgs.cloud-hypervisor}/bin/cloud-hypervisor";
      virtiofsd = "${pkgs.virtiofsd}/bin/virtiofsd";
      socat = "${pkgs.socat}/bin/socat";
      setpriv = "${pkgs.util-linux}/bin/setpriv";
      openssl = "${pkgs.openssl.bin}/bin/openssl";
      find = "${pkgs.findutils}/bin/find";
      mkdir = "${pkgs.coreutils}/bin/mkdir";
    };
  });

  scripts = pkgs.runCommand "obsidianai-box"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm644 ${./obsidianai-doors/doors_files.py} $out/lib/doors_files.py
      install -Dm644 ${./obsidianai-doors/doors_check.py} $out/lib/doors_check.py
      install -Dm644 ${./obsidianai-box/launcher.py} $out/lib/launcher.py
      install -Dm644 ${./obsidianai-box/box_check.py} $out/lib/box_check.py
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/obsidianai-box \
        --add-flags $out/lib/launcher.py --prefix PYTHONPATH : $out/lib --set PYTHONDONTWRITEBYTECODE 1
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/obsidianai-box-check \
        --add-flags $out/lib/box_check.py --prefix PYTHONPATH : $out/lib --set PYTHONDONTWRITEBYTECODE 1 \
        --prefix PATH : ${lib.makeBinPath [ pkgs.procps ]}
    '';

  pushUrl = "http://${pi}:8080/api/v1/endpoints/services_obsidianai-box/external";

  checkArgs = lib.concatStringsSep " " [
    "--socket ${socket}"
    "--profiles ${profiles}"
    "--chat-profile daily" "--headless-profile briefing"
    "--squid-log /var/log/obsidianai-squid/access.log"
    "--gateway-log /var/log/obsidianai-gateway/access.log"
    "--logins ${doors.logins}" "--standins ${doors.standins}" "--todoist-standins ${doors.todoistStandins}"
    "--runs ${stateRoot}/runs" "--trees ${trees}" "--parked ${parked}"
    "--conversations ${conversations}" "--instances ${stateRoot}/instances"
    "--state /var/lib/obsidianai-box-check/state.json"
    "--push-url ${pushUrl}"
    "--push-token-file ${config.sops.secrets.GATUS_PUSH_TOKEN.path}"
  ];
in
{
  # What app/obsidianai/container.nix binds and grants, and what the gate checks parse.
  options.manamesh.obsidianaiBox = lib.mkOption {
    type = lib.types.attrs;
    readOnly = true;
    internal = true;
    description = "The agent box on msa2 (ADR-0095 §5): its socket, its client group, its launcher's configuration.";
  };

  config = {
    manamesh.obsidianaiBox = {
      inherit socketDir socket clientGroup clientGid uid guest launcherConfig checkArgs profiles;
    };

    assertions = [
      {
        assertion = !(lib.any (x: (x.uid or null) == uid) (lib.attrValues config.users.users));
        message = "obsidianai-box: uid ${toString uid} is an account on msa2 — the box's uid is shared with nothing (through /proc/<pid>/root a process of the same uid reads what the box reads)";
      }
      {
        assertion = lib.all (u: u != uid) [ doors.squid.uid doors.gateway.uid ];
        message = "obsidianai-box: the box's uid is one of its doors' — each runs as a uid of its own";
      }
    ];

    # The socket's group on msa2, by name — systemd resolves SocketGroup= through the group database
    # (the imagegen-control lesson). It grants nothing on msa2; inside the container it is the worker's.
    users.groups.${clientGroup}.gid = clientGid;

    systemd.tmpfiles.rules = [
      "d ${stateRoot} 0755 root root -"
      "d ${stateRoot}/runs 0711 root root -"
      "d ${stateRoot}/instances 0700 root root -"
      "d ${stateRoot}/locks 0700 root root -"
      "d ${diskRoot} 0755 root root -"
      "d ${conversations} 0711 root root -"
      "d ${trees} 0711 root root -"
      "d ${parked} 0711 root root -"
    ];

    systemd.slices.obsidianai-box = {
      description = "obsidianai's agent boxes — every run's monitor, share daemons and relays (ADR-0095)";
      sliceConfig.MemoryMax = "${toString (maxBoxes * (memoryMiB + 1024))}M";
    };

    systemd.sockets.obsidianai-box = {
      description = "obsidianai's agent box: one run for each request (ADR-0095 §5)";
      wantedBy = [ "sockets.target" ];
      # the container binds this socket's DIRECTORY, and nspawn refuses to start on a bind whose source
      # is missing — so the socket, and systemd's mkdir of its folder, come first
      before = [ "container@obsidianai.service" ];
      socketConfig = {
        ListenStream = socket;
        Accept = true;
        MaxConnections = maxBoxes;
        SocketUser = "root";
        SocketGroup = clientGroup;
        SocketMode = "0660";
        DirectoryMode = "0755";
      };
    };

    systemd.services."obsidianai-box@" = {
      description = "obsidianai's agent box — one run, for one request on its socket (ADR-0095 §5)";
      serviceConfig = {
        ExecStart = "${scripts}/bin/obsidianai-box --config ${launcherConfig} serve %i";
        ExecStopPost = "${scripts}/bin/obsidianai-box --config ${launcherConfig} cleanup %i";
        StandardInput = "socket";
        StandardOutput = "socket";
        StandardError = "journal";
        Slice = "obsidianai-box.slice";
        MemoryMax = "${toString (memoryMiB + 1024)}M";
        TasksMax = 1024;
        TimeoutStopSec = "30s";
        UMask = "0077";
        # the box's way to anything is its two doors, for every process of the run
        IPAddressDeny = "any";
        IPAddressAllow = [ "${doors.squid.address}/32" "${doors.gateway.address}/32" ];
        RestrictAddressFamilies = [ "AF_UNIX" "AF_INET" ];
        DevicePolicy = "closed";
        DeviceAllow = [ "/dev/kvm rw" ];
        # root for the credentials, the folders and the drop to the box's uid — nothing else
        CapabilityBoundingSet = [ "CAP_SETUID" "CAP_SETGID" "CAP_CHOWN" "CAP_DAC_OVERRIDE"
                                  "CAP_DAC_READ_SEARCH" "CAP_FOWNER" "CAP_KILL" ];
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        # the disk's three folders as ONE entry: each entry is a bind mount of its own, and the launcher
        # parks a tree by renaming it from trees/ into parked/ — across two mounts that is EXDEV, *"Invalid
        # cross-device link"* (measured on msa2, 2026-10-24; the gate's test_box_check holds it)
        ReadWritePaths = [ stateRoot diskRoot (dirOf doors.logins) (dirOf doors.standins) ];
        PrivateTmp = true;
        ProtectHome = true;
        # NOT ProtectKernelTunables, NOT ProtectKernelLogs: each lays a mount over part of /proc, and with
        # either one the kernel refuses virtiofsd's own /proc in its namespace sandbox (MountProc EPERM —
        # msa2, 2026-10-23: the box started only with both gone). The box's processes are uid 2100 and
        # write no sysctl and read no kernel log either way; the launcher is root with the bounding set below.
        ProtectKernelModules = true;
        ProtectControlGroups = true;
        ProtectClock = true;
        RestrictRealtime = true;
        RestrictSUIDSGID = true;
        LockPersonality = true;
        SystemCallArchitectures = "native";
      };
    };

    # ── the self-test, and its row ──
    systemd.services.obsidianai-box-check = {
      description = "Ask the agent box's socket for two boxes running their self-test and push the answer to Gatus (ADR-0095 §9)";
      after = [ "obsidianai-box.socket" "${doors.squid.unit}.service" "${doors.gateway.unit}.service" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "obsidianai-box-check";
        StateDirectoryMode = "0700";
        TimeoutStartSec = "15min";
      };
      script = import ./obsidianai-box-report.nix {
        check = "${scripts}/bin/obsidianai-box-check";
        curl = "${pkgs.curl}/bin/curl";
        tokenFile = config.sops.secrets.GATUS_PUSH_TOKEN.path;
        inherit pushUrl;
        args = checkArgs;
      };
    };
    systemd.timers.obsidianai-box-check = {
      wantedBy = [ "timers.target" ];
      # every switch re-arms OnActiveSec — systemd counts it from the reload (msa2, 2026-10-23: a switch
      # to the same system at 22:35:42Z, a look at 22:39:03Z); a landing that changes the box restarts
      # the timer besides, so it is looked at however systemd counts
      restartTriggers = [ guest scripts launcherConfig ];
      # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson)
      timerConfig = {
        OnActiveSec = "3min";
        OnUnitActiveSec = "1h";
        RandomizedDelaySec = "60s";
      };
    };
  };
}
