{ config, lib, pkgs, ... }:
# hosts/msa2/bambu-stats.nix — the 3D printers' prints as lanes in the hub's in-flight zone
# ([[probepi-wall]], ADR-0093's amendment of 2026-10-22).
#
# probepi looks at each Bambu printer over the printer's own MQTT every 15 min while it is idle,
# and follows a print on the line until it ends (Daniel, 2026-10-23, [[printer-progress-pace]]) —
# and serves what it saw on its wt0:8733 (probepi modules/bambu-report.nix). This fetches that
# every 30 s over the grant msa2 already holds there (netbird srv_acc_pihealth_tcp) — msa2 asks,
# probepi never reaches msa2 (Daniel, 2026-10-22) — and writes job-contract lanes (ADR-0081) that
# hoststats relays into `jobs`; each names the wall's print face, which gives a print its room
# ([[printer-lane-room]]).
# What becomes a lane, and the three exits a read can take (read · held · unread):
# bambu_stats.py's docstring.
#
# ⭐⭐ NEVER DEMAND-GATED, unlike its statuspage sibling: besides the lanes it says a refused
# access code — after a re-pair the printer has a new one — or a foreign certificate on ntfy,
# once (Daniel's "4. a", 2026-10-22), and that must not wait for someone to look at the wall.
# Cheap enough not to: one small GET to probepi per run, over the relay.
#
# Never a Gatus row (ADR-0093: none for the printers). A fault of this code fails the unit, which
# msa2's health row counts like any failed unit; probepi's trouble is a `degraded` note on the
# wall, and the printers' is a red lane.
let
  cfg = config.manamesh.bambuStats;

  # probepi's mesh address, pinned like every Pi's (hoststats.py PIHEALTH_URLS pins the same one,
  # and the suite holds the two equal); its pihealth-server serves /run/pihealth on 8733.
  source = "http://100.94.130.54:8733/bambu/latest.json";
  ntfy = "https://ntfy.manamesh.org/manamesh-alerts";

  bambu-stats = pkgs.runCommand "bambu-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./bambu-stats}/bambu_stats.py $out/bin/bambu-stats
      wrapProgram $out/bin/bambu-stats --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';
in
{
  options.manamesh.bambuStats = {
    enable = lib.mkEnableOption "the 3D printers' prints as lanes for the hub's in-flight zone";
  };

  config = lib.mkIf cfg.enable {
    # On PATH for a hand read: `bambu-stats --source <url>` prints what it would say now and
    # sends nothing (no --ntfy).
    environment.systemPackages = [ bambu-stats ];

    systemd.services.bambu-stats = {
      description = "Read the 3D printers' prints from probepi (hub in-flight lanes, ntfy on a refused code)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      unitConfig = {
        # The relay hop, closed the ci-stats way: a fresh payload is invisible until hoststats
        # folds it into /api/host.
        OnSuccess = lib.optional config.manamesh.hostStats.enable "hoststats.service";
      };
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "bambu-stats";
        # One 10 s read of probepi and at most two 15 s posts to ntfy.
        TimeoutStartSec = "60s";
        ExecStart = "${bambu-stats}/bin/bambu-stats --source ${source} --output /var/lib/bambu-stats/latest.json --state-dir /var/lib/bambu-stats --ntfy ${ntfy}";
        # A reader of another box's JSON holds nothing but its own state directory — the
        # statuspage lockdown. hoststats reads the payload as root through the DynamicUser link.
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

    systemd.timers.bambu-stats = {
      description = "The 3D printers' prints, every minute";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        # Half a minute (Daniel, 2026-10-23: "we can go with 30s, prints move slow after all"):
        # probepi follows a print as the printer reports it, so this is most of how late a
        # running print's lane is — and a finished print's three-minute lap loses at most this.
        # One small GET over the relay each time; well inside hoststats' 600 s relay bound.
        OnUnitInactiveSec = "30s";
        AccuracySec = "5s";
      };
    };
  };
}
