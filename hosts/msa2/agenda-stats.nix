{ config, lib, pkgs, ... }:
# hosts/msa2/agenda-stats.nix — the day + the task counts for the hub's agenda page.
#
# The kestra-stats mold: a host timer refreshes /var/lib/agenda-stats/latest.json
# (schema agenda-stats/v1) and the hub pod bind-mounts it read-only. Two differences
# from that precedent, both deliberate:
#
#   * It does NOT relay through hoststats. kestra-stats does, to keep the pod's route
#     allowlist at three — but /api/host is polled every 10 s by the wall, and folding a
#     day's schedule into it would ship the whole agenda six times a minute. This earns
#     its own route (/api/agenda) and its own cadence.
#   * No --resolve pin. Google and Todoist are PUBLIC endpoints, so there is no mesh-DNS
#     problem to solve here; the collector uses urllib and keeps every token in-process,
#     out of argv (/proc/<pid>/cmdline is world-readable).
#
# ⭐ The reused sops keys hold BASE64, not raw credentials — they are shared with
# Kestra, which mandates base64-encoded secret values. Hence the _B64 variable names
# and the decode in the collector. v1 shipped them verbatim and both APIs answered
# 401 on the wall; the per-source `degraded` notes are what made that legible.
#
# Secrets are REUSED, none are new: the same calendar.readonly refresh token the
# mailmesh briefing lane already uses (it can never write a calendar) and the same
# Todoist token taskmesh already holds. If the refresh token rots, this and
# calendar-agenda fail together — runbook-mailmesh documents that one repair.
#
# Cadence is 5 min, not 30 s: Reclaim reshuffles blocks through the day but a calendar
# is not a load metric, and the page's own staleness marker covers a stuck collector.
let
  cfg = config.manamesh.agendaStats;

  src = ./agenda-stats;

  agenda-stats = pkgs.runCommand "agenda-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/agenda_stats.py $out/bin/agenda-stats
      wrapProgram $out/bin/agenda-stats \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';
in
{
  options.manamesh.agendaStats = {
    enable = lib.mkEnableOption "Calendar + task export (hub agenda page)";

    interval = lib.mkOption {
      type = lib.types.str;
      default = "5min";
      description = "How often to refresh the snapshot (systemd OnUnitActiveSec).";
    };
  };

  config = lib.mkIf cfg.enable {
    # Both already decrypted on this host for other consumers — no new key material.
    sops.secrets."mailmesh_google_client_id".sopsFile = ../../app/mailmesh/secrets.yaml;
    sops.secrets."mailmesh_google_client_secret".sopsFile = ../../app/mailmesh/secrets.yaml;
    sops.secrets."mailmesh_calendar_refresh_token".sopsFile = ../../app/mailmesh/secrets.yaml;
    sops.secrets."taskmesh_todoist_token".sopsFile = ../../app/taskmesh/secrets.yaml;

    sops.templates."agenda-stats.env".content = ''
      AGENDA_GOOGLE_CLIENT_ID_B64=${config.sops.placeholder."mailmesh_google_client_id"}
      AGENDA_GOOGLE_CLIENT_SECRET_B64=${config.sops.placeholder."mailmesh_google_client_secret"}
      AGENDA_CALENDAR_REFRESH_TOKEN_B64=${config.sops.placeholder."mailmesh_calendar_refresh_token"}
      AGENDA_TODOIST_TOKEN_B64=${config.sops.placeholder."taskmesh_todoist_token"}
    '';

    environment.systemPackages = [ agenda-stats ];

    systemd.services.agenda-stats = {
      description = "Refresh the agenda snapshot (hub agenda page)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "agenda-stats";
        # Two public APIs with a 20 s timeout each, plus paging headroom.
        TimeoutStartSec = "120s";
        ExecStart = "${agenda-stats}/bin/agenda-stats --env-file ${config.sops.templates."agenda-stats.env".path} --output /var/lib/agenda-stats/latest.json";
      };
    };

    systemd.timers.agenda-stats = {
      description = "Periodic agenda snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "3min";
        OnUnitActiveSec = cfg.interval;
        AccuracySec = "20s";
      };
    };
  };
}
