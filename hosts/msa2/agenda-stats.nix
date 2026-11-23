{ config, lib, pkgs, ... }:
# hosts/msa2/agenda-stats.nix — the day + the tasks for the hub's agenda page.
#
# The kestra-stats mold: a host timer refreshes /var/lib/agenda-stats/latest.json
# (schema agenda-stats/v2 — v2 added `projects`, each Todoist project's open tasks, beside
# the due list) and the hub container binds it read-only. Two differences from that
# precedent, both deliberate:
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
  demand = config.manamesh.hubDemand;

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

    intervalSeconds = lib.mkOption {
      type = lib.types.int;
      default = 300;
      description = ''
        How often to refresh the snapshot while its page is open. Seconds rather than
        a systemd duration string because the demand gate needs the same number: the
        page re-polls every 60 s and each poll pokes the path unit, so without a
        matching `--min-interval` this feed would fetch five times more often than it
        wants to. One number, both places.
      '';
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
      # The path unit below starts this at every fetch of the page, the gate's skips included;
      # the start limit sized for that is the gate's (hub-demand.nix, which holds every demand
      # collector to it).
      unitConfig = demand.collectorStartLimit;
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "agenda-stats";
        # Five reads at a 20 s timeout each — Google's token and events, Todoist's due
        # list, projects and open tasks — is 100 s if every one hangs to its limit; the
        # rest is paging headroom.
        TimeoutStartSec = "150s";
        # The clearest case in the estate: /api/agenda is fetched by exactly ONE page,
        # so its demand is unambiguous. Closed page ⇒ no Google call, no Todoist call.
        # `--min-interval` is what makes the path unit below safe: the page re-polls
        # every 60 s, which would otherwise fetch five times more often than the
        # cadence this feed actually wants.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due agenda --demand-ttl ${toString demand.ttl.agenda} --output /var/lib/agenda-stats/latest.json --min-interval ${toString (cfg.intervalSeconds - 20)}";
        ExecStart = "${agenda-stats}/bin/agenda-stats --env-file ${config.sops.templates."agenda-stats.env".path} --output /var/lib/agenda-stats/latest.json";
      };
    };

    # ⭐ Tap the agenda tile and this fetches the day at once, rather than waiting out a
    # timer: nginx writes the demand file on the page's very first /api/agenda request,
    # and this fires on that write. That request is answered with the snapshot from
    # before the run, so the page shows the run by looking again 2, 4 and 8 s later
    # (app/hub/site/agenda.js, viewAgenda) — until it did, a tapped agenda showed the day
    # a minute late ([[agenda-fresh-on-open]]).
    #
    # ⭐⭐ PathModified, NOT PathChanged. PathChanged waits for IN_CLOSE_WRITE and nginx
    # NEVER closes its log file — the unit would simply never fire, and the agenda page
    # would look permanently stale with nothing anywhere reporting a fault.
    systemd.paths.agenda-stats = {
      description = "Fetch the agenda the moment its page asks for it";
      wantedBy = [ "paths.target" ];
      pathConfig = {
        PathModified = "${demand.directory}/agenda.log";
        Unit = "agenda-stats.service";
      };
    };

    # The path unit is the responsiveness; this is the cadence AND the backstop for a
    # lost inotify watch. Gated by the same condition, so a closed page still costs
    # nothing.
    systemd.timers.agenda-stats = {
      description = "Periodic agenda snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "3min";
        # OnUnitInactiveSec: a skipped run never enters `active` (see hoststats.nix).
        OnUnitInactiveSec = "${toString cfg.intervalSeconds}s";
        AccuracySec = "20s";
      };
    };
  };
}
