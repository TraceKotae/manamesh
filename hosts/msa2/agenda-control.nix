{ config, lib, pkgs, ... }:
# hosts/msa2/agenda-control.nix — the hub's write path (ADR-0067).
#
# The games-control shape (ADR-0045), deliberately reused rather than reinvented: a
# stdlib-python daemon bound to msa2's wt0 mesh IP, a STATIC verb allowlist, bearer token
# on the action verb, tokenless /healthz for the Pi's Gatus pull. This is the estate's
# SECOND privileged runtime surface and the pattern the future reaper/reboot controls are
# expected to reuse — which is exactly why it is being proven on the cheapest possible
# verb (closing a task) rather than on something that powers a machine off.
#
# ⭐ The hub POD still holds no SaaS credential. It gets a bearer that opens exactly one
# verb here; the Todoist token and the Kestra password never leave this host. That is the
# whole reason the daemon exists instead of letting nginx call Todoist directly.
#
# Writes to the SPOKE, not the taskmesh hub repo — ADR-0044 says "v1 humans edit in the
# spokes", and the hub repo's own docs/obsidian-integration.md parks hub-file editing
# behind two unbuilt rungs. Todoist rather than ClickUp because its close is one call
# (ClickUp's needs a GET /list first to discover the exact closed-status name); the
# reconciler then propagates todoist -> hub -> clickup -> Reclaim.
let
  cfg = config.manamesh.agendaControl;

  src = ./agenda-control;

  # msa2's own stable wt0 mesh IP (the games-control/health-publisher precedent — this is
  # a host service, so it has no scar_ peer and no DNS name).
  listenIp = "100.94.12.253";

  daemonConfig = pkgs.writeText "agenda-control.json" (builtins.toJSON {
    listen = listenIp;
    port = cfg.port;
    # `cred:` = read from systemd's $CREDENTIALS_DIRECTORY (LoadCredential below), NOT
    # from /run/secrets directly: sops-nix writes root-owned 0400, which a DynamicUser
    # cannot open. systemd reads them as root and hands this unit its own copy, so the
    # daemon holds two live credentials while running with no privilege at all.
    token_file = "cred:ctl_token";
    todoist_token_file = "cred:todoist_token";
    # ⭐ This sops key is SHARED WITH KESTRA, which mandates base64-encoded secret
    # values — so it holds base64, not the raw token. The kestra password below is
    # NOT base64 (the pod consumes it verbatim). Stated per secret because guessing
    # per value would be fragile; the agenda-stats collector shipped these verbatim
    # once and got a clean 401 from both APIs.
    todoist_token_b64 = true;
    # A minute from the LAST interaction (Daniel: speed is not the objective). A burst of
    # closes becomes one taskmesh execution instead of six, five of which taskmesh-sync's
    # `concurrency: CANCEL` would discard anyway.
    ring_delay_s = cfg.ringDelaySeconds;
    kestra = {
      url = "https://kestra.manamesh.org";
      # Estate hosts have NO mesh DNS: pin the pod IP, keep TLS/SNI intact so the
      # in-house-issued LE wildcard still verifies (the kestra-stats rule).
      resolve = "kestra.manamesh.org:443:${cfg.kestraMeshIp}";
      user = "daniel@manamesh.org";
      password_file = "cred:kestra_password";
      namespace = "manamesh";
      flow = "taskmesh-sync";
    };
  });
in
{
  options.manamesh.agendaControl = {
    enable = lib.mkEnableOption "agenda-control (close a task from the hub)";

    port = lib.mkOption {
      type = lib.types.port;
      default = 8721;                 # games-control holds 8720
      description = "wt0 port for the control API (mesh policy srv_acc_agendactl).";
    };

    ringDelaySeconds = lib.mkOption {
      type = lib.types.int;
      default = 60;
      description = ''
        Trailing debounce before ringing taskmesh-sync. The close is already durable in
        Todoist when this starts, so the delay costs propagation latency and never a tap.
      '';
    };

    kestraMeshIp = lib.mkOption {
      type = lib.types.str;
      default = "100.94.231.201";
      description = "The kestra pod's mesh IP; re-pin if it re-enrolls.";
    };
  };

  config = lib.mkIf cfg.enable {
    # The pod-side half of this token is rendered into the hub pod's env in services.nix —
    # BOTH halves are needed (the obsidianai lesson: a rendered secret that nothing passes
    # through reaches nothing).
    sops.secrets."agenda_control_token".sopsFile = ../../app/hub/secrets.yaml;
    # Already decrypted on this host for taskmesh/agenda-stats; reused, not duplicated.
    sops.secrets."taskmesh_todoist_token".sopsFile = ../../app/taskmesh/secrets.yaml;
    sops.secrets."kestra_basic_auth_password".sopsFile = ../../app/kestra/secrets.yaml;

    systemd.services.agenda-control = {
      description = "agenda-control — close a task from the hub, then ring taskmesh (ADR-0067)";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" "netbird-mesh.service" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.curl ];
      # systemd copies each credential below as the unit starts, so a new value in any of their
      # files restarts it, or it would keep the copy from before a rotation ([[lane2-sops-binds]]).
      restartTriggers = map (s: config.sops.secrets.${s}.sopsFile)
        [ "agenda_control_token" "taskmesh_todoist_token" "kestra_basic_auth_password" ];
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python3 ${src}/agenda_control.py ${daemonConfig}";
        Restart = "on-failure";
        RestartSec = "10s";
        # systemd reads the sops files AS ROOT and hands this unit its own copies under
        # $CREDENTIALS_DIRECTORY — which is what lets the daemon run with no privilege
        # despite holding two live credentials. Names match the `cred:` refs above.
        LoadCredential = [
          "ctl_token:${config.sops.secrets."agenda_control_token".path}"
          "todoist_token:${config.sops.secrets."taskmesh_todoist_token".path}"
          "kestra_password:${config.sops.secrets."kestra_basic_auth_password".path}"
        ];

        # Unlike games-control this needs NO privilege at all: it makes two HTTPS calls
        # and never touches systemd or docker (that daemon is root because its whole job
        # IS systemctl + docker). Containment is the one-verb allowlist + wt0-only bind +
        # bearer + the srv_acc_agendactl policy naming exactly its consumers.
        DynamicUser = true;
        NoNewPrivileges = true;
        PrivateDevices = true;
        PrivateTmp = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectControlGroups = true;
        RestrictAddressFamilies = [ "AF_INET" "AF_INET6" ];
      };
    };
  };
}
