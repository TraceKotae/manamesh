{ config, lib, pkgs, ... }:
# hosts/msa2/statuspage-stats.nix — a vendor's own status page, as lanes in the hub's
# in-flight zone, while the estate is red ([[netbird-status-on-wall]]).
#
# Born of 2026-09-15: NetBird's management service went down, Gatus reddened, and the wall
# showed the red with nothing about why while status.netbird.io already said it. An open
# incident walks investigating · identified · monitoring · resolved — the job contract's
# shape (ADR-0081) — so the collector emits contract records, hoststats relays them into
# `jobs`, and the wall draws them with no hub code at all.
#
# ⭐⭐ WHEN IT LOOKS (Daniel, 2026-09-15): "Gatus is red -> start checking every 2 min. No
# need to check if everything is green." Two gates, and they live in different places on
# purpose:
#   * someone is looking at the wall — the unit's ExecCondition, the `host` feed's demand
#     (this rides /api/host, so no new feed and no phantom call at the switch that adds it)
#   * Gatus is red — INSIDE the script, which reads watchpi's statuses first and sends
#     nothing to the vendor while every row is green. Not an ExecCondition: a skipped unit
#     leaves its payload standing, so a lane would outlive the red and, past hoststats'
#     10-min relay bound, every green hour would read "collector dead?". A green run writes
#     a fresh empty payload instead. An unreadable Gatus counts as red: msa2 reaches it over
#     the mesh, which a control-plane outage can take away.
#
# What it costs, measured 2026-09-15 from msa2: summary.json 2.6 kB in ~0.14 s, no ETag (so
# no conditional reads — every look is a full fetch); incidents.json 48.7 kB, fetched only
# when a lane it was showing disappears. Gatus's statuses with pageSize=1, ~15 kB over the
# mesh, each tick the wall is watched.
#
# The payload's `pages.<name>.verdict` says which exit the run took — read · held · unread
# · skipped — and the journal carries the same line; statuspage_stats.py's docstring has
# the rules for each.
let
  cfg = config.manamesh.statuspageStats;
  demand = config.manamesh.hubDemand;

  # The rpi5 control node's Gatus, by IP (no DNS record for the control node — the
  # update-press.nix GATUS_API precedent).
  gatusApi = "http://100.94.182.150:8080/api/v1";

  # NAME is the lane's host on the wall. Statuspage-compatible pages only (summary.json +
  # incidents.json); NetBird is the one Daniel asked for.
  pages = { netbird = "https://status.netbird.io"; };

  statuspage-stats = pkgs.runCommand "statuspage-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./statuspage-stats}/statuspage_stats.py $out/bin/statuspage-stats
      wrapProgram $out/bin/statuspage-stats --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';

  pageArgs = lib.concatStringsSep " "
    (lib.mapAttrsToList (name: url: "--page ${name}=${url}") pages);
in
{
  options.manamesh.statuspageStats = {
    enable = lib.mkEnableOption "vendor status-page lanes for the hub's in-flight zone";
  };

  config = lib.mkIf cfg.enable {
    # On PATH for a hand read: without --output/--state-dir it prints what it would say now.
    environment.systemPackages = [ statuspage-stats ];

    systemd.services.statuspage-stats = {
      description = "Read vendor status pages while Gatus is red (hub in-flight lanes)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      unitConfig = {
        # The relay hop, closed the ci-stats way: a fresh payload is invisible until
        # hoststats folds it into /api/host.
        OnSuccess = lib.optional config.manamesh.hostStats.enable "hoststats.service";
      };
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "statuspage-stats";
        # Three 10 s reads at worst — Gatus, summary.json, incidents.json.
        TimeoutStartSec = "60s";
        # Relayed into /api/host, so `host` is its demand: wanted exactly when the in-flight
        # zone is being looked at. ExecCondition records a failed condition as a SKIP.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due host --demand-ttl ${toString demand.ttl.host}";
        ExecStart = "${statuspage-stats}/bin/statuspage-stats ${pageArgs} --gatus ${gatusApi} --output /var/lib/statuspage-stats/latest.json --state-dir /var/lib/statuspage-stats";
        # A parser of a third party's JSON holds nothing but its own state directory — the
        # netlat lockdown with no capability at all. hoststats reads the payload as root
        # through the DynamicUser symlink, the way it reads netlat's.
        DynamicUser = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateDevices = true;
        NoNewPrivileges = true;
        CapabilityBoundingSet = "";
        RestrictAddressFamilies = [ "AF_INET" "AF_INET6" "AF_UNIX" "AF_NETLINK" ];
        SystemCallFilter = [ "@system-service" ];
      };
    };

    systemd.timers.statuspage-stats = {
      description = "Vendor status pages, every 2 min while the wall is watched";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        # OnUnitInactiveSec: a skipped run never enters `active` (see hoststats.nix).
        # 120 s is Daniel's cadence; it is also well inside hoststats' 600 s relay bound.
        OnUnitInactiveSec = "120s";
        AccuracySec = "10s";
      };
    };
  };
}
