# hosts/msa2/obsidianai-doors.nix — what msa2 holds around the agent box's two doors (ADR-0095 §4;
# [[obsidianai-way-out-declared]]): squid, the way out (app/obsidianai-squid), and the gateway that
# holds the subscription token (app/obsidianai-gateway) — two pods with no sidecar, declared in
# ./services.nix. The agent's box reaches them through its relays (./obsidianai-box.nix).
#
#   * THE ADDRESSES. One /24 and one address per door, declared here and nowhere else: the pods read
#     them from their unit's environment, the check from its arguments, and the box's relays from
#     `manamesh.obsidianaiDoors`. 172.30.x is inside docker's pool (ADR-0063), so every fence chain of
#     ./container-egress.nix covers both; docker's own pool grows up from 172.16, the lane-1 cables
#     down from 172.31.255.
#   * THE ROUTER'S LIST (Daniel's D3, "as recommended"). obsidianai-squid-router reads the router's own
#     global addresses over its SNMP every five minutes — the gear watch's code and credential
#     (./lan-gear-doors/lan_gear_doors.py, omada-stats' env file), so there is one way to read the
#     router — writes the list squid refuses, and tells squid when it changed. squid's unit does not
#     start without a list. A failed read keeps the last one; the doors' row reds once it is 15 min old.
#   * THE TOKENS (D1, "copy"). sops renders the one nginx line that sets each — the subscription
#     token's and the Todoist token's ([[obsidianai-gateway-todoist]]) — root's; the gateway's unit
#     copies both at every start into /run/obsidianai-gateway/secret, a folder in memory the seat binds.
#     So neither is in an environment variable and docker's own record of the seat holds none of them,
#     and a rotation still lands: the pod restarts whenever app/obsidianai-gateway/secrets.yaml
#     changes (modules/service-pod.nix keeps a pod's sops file in its source).
#   * EACH RUN'S CREDENTIALS. squid's names (a htpasswd file it reads again by itself) and the
#     gateway's stand-ins (an nginx map it is reloaded for), and for a run of a profile that names
#     Todoist a second stand-in in a map of its own, todoist.map — files root writes the one way
#     ./obsidianai-doors/doors_files.py writes them: under the folder's lock, a whole new file renamed
#     into place, and for a stand-in a flag left beside them, which starts the reload (below). The check
#     writes and drops one of each on every look; the box's launcher writes one of each per run, and
#     needs no docker socket for it.
#   * THE LOGS. squid's and nginx's own files under /var/log, rotated daily and kept 30 days; in no
#     journal and in no backup (the pods hold nothing else, so Kopia has no source here).
#   * THE CHECK. obsidianai-doors-check every 15 minutes, pushing services_obsidianai-doors
#     (./obsidianai-doors/doors_check.py says what it asks and what it cannot see).
{ config, lib, pkgs, imagePkgs, ... }:
let
  pi = "100.94.182.150"; # Gatus on the Pi (:8080 on wt0); no DNS record -> by IP, as every reporter here

  doors = {
    squid = {
      subnet = "172.30.0.0/24";
      address = "172.30.0.2";
      port = 3128;
      uid = 1900;
      container = "obsidianai-squid";
      unit = "manamesh-pod-obsidianai-squid";
    };
    gateway = {
      subnet = "172.30.1.0/24";
      address = "172.30.1.2";
      port = 8081;
      uid = 2000;
      container = "obsidianai-gateway";
      unit = "manamesh-pod-obsidianai-gateway";
    };
  };

  routerList = "/var/lib/obsidianai-squid/router/wan.acl";
  routerState = "/var/lib/obsidianai-squid-router/state.json";
  logins = "/run/obsidianai-squid/logins/logins.htpasswd";
  standins = "/run/obsidianai-gateway-standins/standins.map";
  todoistStandins = "/run/obsidianai-gateway-standins/todoist.map";
  # beside the lists, in the one folder of the gateway's the launcher's unit may write
  reloadFlag = "/run/obsidianai-gateway-standins/.reload";
  secretDir = "/run/obsidianai-gateway/secret";
  tokenSecret = "obsidianai-gateway-token";
  authTemplate = "obsidianai-gateway-auth.conf";
  todoistSecret = "obsidianai-gateway-todoist-token";
  todoistTemplate = "obsidianai-gateway-todoist-auth.conf";
  sidecar = import ../../modules/netbird-sidecar-image.nix { pkgs = imagePkgs; };
  docker = "${pkgs.docker}/bin/docker";

  scripts = pkgs.runCommand "obsidianai-doors"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm644 ${./lan-gear-doors/lan_gear_doors.py} $out/lib/lan_gear_doors.py
      install -Dm644 ${./obsidianai-doors/doors_files.py} $out/lib/doors_files.py
      install -Dm755 ${./obsidianai-doors/router_list.py} $out/bin/obsidianai-squid-router
      install -Dm755 ${./obsidianai-doors/doors_check.py} $out/bin/obsidianai-doors-check
      wrapProgram $out/bin/obsidianai-squid-router --prefix PYTHONPATH : $out/lib \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.net-snmp pkgs.docker pkgs.systemd ]}
      wrapProgram $out/bin/obsidianai-doors-check --prefix PYTHONPATH : $out/lib \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.curl pkgs.openssl pkgs.docker pkgs.systemd
          pkgs.util-linux pkgs.procps pkgs.getent pkgs.iproute2 ]}
    '';

  pushUrl = "http://${pi}:8080/api/v1/endpoints/services_obsidianai-doors/external";

  checkArgs = lib.concatStringsSep " " ([
    "--squid-address ${doors.squid.address}" "--squid-port ${toString doors.squid.port}"
    "--squid-uid ${toString doors.squid.uid}" "--squid-container ${doors.squid.container}"
    "--gateway-address ${doors.gateway.address}" "--gateway-port ${toString doors.gateway.port}"
    "--gateway-uid ${toString doors.gateway.uid}" "--gateway-container ${doors.gateway.container}"
    "--logins ${logins}" "--standins ${standins}" "--todoist-standins ${todoistStandins}"
    "--reload-flag ${reloadFlag}"
    "--squid-log /var/log/obsidianai-squid/access.log"
    "--router-list ${routerList}" "--router-state ${routerState}"
    "--token-file ${config.sops.secrets.${tokenSecret}.path}"
    "--rendered ${config.sops.templates.${authTemplate}.path}"
    "--secret-copy ${secretDir}/auth.conf"
    "--todoist-token-file ${config.sops.secrets.${todoistSecret}.path}"
    "--todoist-rendered ${config.sops.templates.${todoistTemplate}.path}"
    "--todoist-secret-copy ${secretDir}/todoist-auth.conf"
    "--ca-file ${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
    "--knock-image ${sidecar.imageName}:${sidecar.imageTag}"
    "--worker-machine obsidianai"
    "--state /var/lib/obsidianai-doors-check/state.json"
    "--push-url ${pushUrl}"
    "--push-token-file ${config.sops.secrets.GATUS_PUSH_TOKEN.path}"
  ] ++ map (d: "--door-dir ${d}") [
    "/run/obsidianai-gateway" "/run/obsidianai-gateway-standins" "/run/obsidianai-squid"
    "/var/lib/obsidianai-squid" "/var/log/obsidianai-squid" "/var/log/obsidianai-gateway"
  ]);
in
{
  # The doors as msa2 declares them, for checks.obsidianai-doors and the box (./obsidianai-box.nix).
  options.manamesh.obsidianaiDoors = lib.mkOption {
    type = lib.types.attrs;
    readOnly = true;
    internal = true;
    description = "The agent box's two doors on msa2 (ADR-0095 §4): addresses, ports, uids, files.";
  };

  config = {
    manamesh.obsidianaiDoors = {
      inherit (doors) squid gateway;
      inherit logins standins todoistStandins reloadFlag routerList checkArgs;
    };

    assertions = [
      {
        # The router's addresses are read over omada-stats' SNMP credential, as the gear watch reads them.
        assertion = config.manamesh.omadaStats.enable;
        message = "obsidianai-doors: obsidianai-squid-router reads the router through omada-stats' env file — enable manamesh.omadaStats";
      }
      {
        assertion = lib.all (u: !(lib.any (x: (x.uid or null) == u) (lib.attrValues config.users.users)))
          [ doors.squid.uid doors.gateway.uid ];
        message = "obsidianai-doors: uid ${toString doors.squid.uid} or ${toString doors.gateway.uid} is an account on msa2 — a door's uid is shared with nothing (through /proc/<pid>/root a process of the same uid reads what is bound into the seat)";
      }
    ];

    # ── the folders, with the owner each door reads them by ──
    systemd.tmpfiles.rules = [
      "d /var/lib/obsidianai-squid 0755 root root -"
      "d /var/lib/obsidianai-squid/router 0750 root ${toString doors.squid.uid} -"
      "d /var/log/obsidianai-squid 0700 ${toString doors.squid.uid} ${toString doors.squid.uid} -"
      "d /run/obsidianai-squid 0755 root root -"
      "d /run/obsidianai-squid/logins 0750 root ${toString doors.squid.uid} -"
      "f ${logins} 0640 root ${toString doors.squid.uid} -"
      "d /var/log/obsidianai-gateway 0700 ${toString doors.gateway.uid} ${toString doors.gateway.uid} -"
      "d /run/obsidianai-gateway-standins 0700 ${toString doors.gateway.uid} ${toString doors.gateway.uid} -"
      "f ${standins} 0400 ${toString doors.gateway.uid} ${toString doors.gateway.uid} -"
      "f ${todoistStandins} 0400 ${toString doors.gateway.uid} ${toString doors.gateway.uid} -"
    ];

    # ── squid's pod: its address, and no start without the router's list (D3) ──
    systemd.services.${doors.squid.unit} = {
      environment = {
        OBSIDIANAI_SQUID_SUBNET = doors.squid.subnet;
        OBSIDIANAI_SQUID_ADDRESS = doors.squid.address;
      };
      wants = [ "obsidianai-squid-router.service" ];
      after = [ "obsidianai-squid-router.service" ];
      preStart = ''
        if [ ! -s ${routerList} ]; then
          echo "obsidianai-squid: no list of the router's addresses at ${routerList} — squid does not start without one; obsidianai-squid-router starts it once it has read the router" >&2
          exit 1
        fi
      '';
    };

    # ── the gateway's pod: its address, and each token's line copied in at every start (D1) ──
    sops.secrets.${tokenSecret} = {
      sopsFile = ../../app/obsidianai-gateway/secrets.yaml;
      key = "claude_code_oauth_token";
    };
    sops.templates.${authTemplate} = {
      content = ''
        proxy_set_header Authorization "Bearer ${config.sops.placeholder.${tokenSecret}}";
      '';
      mode = "0400";
    };
    # the Todoist token: a copy of today's, nothing minted or rotated for it (Daniel, 2026-10-25: "without
    # a new credential"); app/obsidianai/secrets-container.yaml holds the other until the cutover
    sops.secrets.${todoistSecret} = {
      sopsFile = ../../app/obsidianai-gateway/secrets.yaml;
      key = "todoist_token";
    };
    sops.templates.${todoistTemplate} = {
      content = ''
        proxy_set_header Authorization "Bearer ${config.sops.placeholder.${todoistSecret}}";
      '';
      mode = "0400";
    };
    systemd.services.${doors.gateway.unit} = {
      environment = {
        OBSIDIANAI_GATEWAY_SUBNET = doors.gateway.subnet;
        OBSIDIANAI_GATEWAY_ADDRESS = doors.gateway.address;
      };
      serviceConfig = {
        # gone when the pod stops, made again at its start: the copy lives as long as the seat
        RuntimeDirectory = "obsidianai-gateway";
        RuntimeDirectoryMode = "0700";
      };
      preStart = ''
        # every stand-in list nginx includes, made if missing: tmpfiles makes them, but a switch that
        # adds a rule starts tmpfiles' resetup and this pod together, unordered (msa2, 2026-10-25), and
        # nginx refuses an include it cannot open — the gate holds each include to a line here
        for list in ${standins} ${todoistStandins}; do
          [ -e "$list" ] || install -m 0400 -o ${toString doors.gateway.uid} -g ${toString doors.gateway.uid} /dev/null "$list"
        done
        install -d -m 0500 -o ${toString doors.gateway.uid} -g ${toString doors.gateway.uid} ${secretDir}
        install -m 0400 -o ${toString doors.gateway.uid} -g ${toString doors.gateway.uid} \
          ${config.sops.templates.${authTemplate}.path} ${secretDir}/auth.conf
        install -m 0400 -o ${toString doors.gateway.uid} -g ${toString doors.gateway.uid} \
          ${config.sops.templates.${todoistTemplate}.path} ${secretDir}/todoist-auth.conf
      '';
    };

    # ── the router's list for squid ──
    systemd.services.obsidianai-squid-router = {
      description = "Read the router's own global addresses for squid to refuse (ADR-0095 §4)";
      after = [ "network-online.target" "docker.service" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "obsidianai-squid-router";
        StateDirectoryMode = "0700";
        # three reads of at most two 30 s walks each, ten seconds apart
        TimeoutStartSec = "5min";
        ExecStart = lib.concatStringsSep " " [
          "${scripts}/bin/obsidianai-squid-router"
          "--env-file ${config.sops.templates."omada-stats.env".path}"
          "--list ${routerList}" "--gid ${toString doors.squid.uid}" "--state ${routerState}"
          "--container ${doors.squid.container}" "--pod-unit ${doors.squid.unit}.service"
        ];
      };
    };
    systemd.timers.obsidianai-squid-router = {
      wantedBy = [ "timers.target" ];
      # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson);
      # at a boot squid's pod pulls it in before it starts.
      timerConfig = {
        OnActiveSec = "2min";
        OnUnitActiveSec = "5min";
        RandomizedDelaySec = "15s";
      };
    };

    # ── each run's stand-ins for the gateway: a write to either list leaves a flag, and a reload takes it ──
    # PathExists on the flag, NOT PathChanged on the lists. A start that comes while the oneshot runs
    # joins the run, and when a run ends systemd looks again for what exists, never for what changed: a
    # write that landed after nginx read the lists and before the run ended went unread until the next
    # write. So the run takes the flag BEFORE it signals nginx, and a later write leaves the flag again —
    # the Pi lane's shape, ./pibuilder-fetch.nix, for the same fault ([[pi-lane-poke-absorbed]]).
    systemd.paths.obsidianai-gateway-standins = {
      wantedBy = [ "paths.target" ];
      pathConfig.PathExists = reloadFlag;
    };
    systemd.services.obsidianai-gateway-standins = {
      description = "Reload the agent box's gateway when the runs' stand-ins change (ADR-0095 §4)";
      after = [ "docker.service" ];
      # systemd's default of 5 starts in 10 s fails this service and the path unit with it, and the path
      # unit then watches nothing until a hand starts it: a doors look and a self-test together went past
      # it, and every box failed for 13 hours (2026-11-02). 60 in 60 s is out of reach of real traffic — a
      # peak of 8 in any 60 s, 22 from three boxes, a self-test and a look together — and a run that could
      # not take its flag, which the path starts again at once, still fails loudly in seconds.
      unitConfig = {
        StartLimitIntervalSec = 60;
        StartLimitBurst = 60;
      };
      serviceConfig.Type = "oneshot";
      script = ''
        set -u
        rm -f ${reloadFlag}
        rc=0
        out=$(${docker} container inspect -f '{{.State.Running}}' ${doors.gateway.container} 2>&1) || rc=$?
        if [ "$rc" -eq 0 ] && [ "$out" = true ]; then
          ${docker} kill --signal HUP ${doors.gateway.container} >/dev/null
          echo "obsidianai-gateway: the stand-ins changed — reloaded"
        elif [ "$rc" -eq 0 ] || grep -qi 'no such container' <<<"$out"; then
          echo "obsidianai-gateway: not running — it reads the stand-ins when it starts"
        else
          echo "obsidianai-gateway: unread — docker could not say whether the gateway runs: $out" >&2
          exit 1
        fi
      '';
    };

    # ── the logs: daily, 30 days, then gone (Daniel's default of 2026-10-23) ──
    services.logrotate.settings = lib.mapAttrs'
      (door: d: lib.nameValuePair "obsidianai-${door}" {
        files = "/var/log/obsidianai-${door}/*.log";
        frequency = "daily";
        rotate = 30;
        missingok = true;
        notifempty = true;
        nocreate = true; # the door opens a new one itself, as its own uid, on the signal
        compress = true;
        delaycompress = true;
        dateext = true;
        sharedscripts = true;
        # squid and nginx both reopen their logs on SIGUSR1
        postrotate = ''
          if ${docker} container inspect ${d.container} >/dev/null 2>&1; then
            ${docker} kill --signal USR1 ${d.container} >/dev/null
          fi
        '';
      })
      doors;

    # ── the check, and its row ──
    systemd.services.obsidianai-doors-check = {
      description = "Ask the agent box's two doors what they let through and push the answer to Gatus (ADR-0095 §4)";
      after = [ "network-online.target" "docker.service" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "obsidianai-doors-check";
        StateDirectoryMode = "0700";
        TimeoutStartSec = "6min";
      };
      script = import ./obsidianai-doors-report.nix {
        check = "${scripts}/bin/obsidianai-doors-check";
        curl = "${pkgs.curl}/bin/curl";
        tokenFile = config.sops.secrets.GATUS_PUSH_TOKEN.path;
        inherit pushUrl;
        args = checkArgs;
      };
    };
    systemd.timers.obsidianai-doors-check = {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnActiveSec = "6min";
        OnUnitActiveSec = "15min";
        RandomizedDelaySec = "30s";
      };
    };
  };
}
