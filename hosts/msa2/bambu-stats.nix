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
# ⭐ BUT IT CARRIES THE WALL'S DEMAND TO PROBEPI ([[printer-stills-when-watched]], ADR-0093's
# amendment #6): an H2D still freezes a seat watching that camera, so probepi opens the printers'
# cameras only while it has been told, within its last 90 s, that the hub's home page is open
# (Daniel, 2026-10-23: "Ideally id only poll if the wall is actually live"). While the host feed —
# the print rows ride /api/host — was asked for within its TTL, each run sends one empty POST to
# the door beside probepi's report, on the grant above; the feed's file and TTL are hub-demand's,
# resolved here so the script spells neither. A wall looked at that probepi's report has not seen
# for two minutes is a `degraded` note: its stills have stopped.
#
# Never a Gatus row (ADR-0093: none for the printers). A fault of this code fails the unit, which
# msa2's health row counts like any failed unit; probepi's trouble is a `degraded` note on the
# wall, and the printers' is a red lane.
#
# ⭐ The cameras' stills ([[printer-camera-on-wall]], ADR-0093's amendment #4): a print from a
# printer whose camera probepi reads draws its latest grayscale still, which this fetches from
# beside probepi's report into `stillsDir` — RAM — and the hub serves read-only from its own origin
# (app/hub/container.nix, /api/still/). What no lane draws is deleted each run, so a still leaves
# the wall with its print. The directory is tmpfiles', never the unit's: the hub's container binds
# it, and nspawn refuses to start on a bind whose source does not exist — tmpfiles makes it at boot
# before the container, and a switch re-runs tmpfiles and waits for it before it restarts units
# (sysinit-reactivation.target, nixpkgs' switch-to-configuration-ng). The collector, a DynamicUser,
# writes there through the group the directory carries; nginx inside reads the files as anyone.
let
  cfg = config.manamesh.bambuStats;

  # probepi's mesh address, pinned like every Pi's (hoststats.py PIHEALTH_URLS pins the same one,
  # and the suite holds the two equal); its pihealth-server serves /run/pihealth on 8733.
  source = "http://100.94.130.54:8733/bambu/latest.json";
  ntfy = "https://ntfy.manamesh.org/manamesh-alerts";
  stillsDir = config.manamesh.bambuStats.stillsDir;
  demand = config.manamesh.hubDemand;

  bambu-stats = pkgs.runCommand "bambu-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./bambu-stats}/bambu_stats.py $out/bin/bambu-stats
      wrapProgram $out/bin/bambu-stats --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';
in
{
  options.manamesh.bambuStats = {
    enable = lib.mkEnableOption "the 3D printers' prints as lanes for the hub's in-flight zone";
    stillsDir = lib.mkOption {
      type = lib.types.str;
      default = "/run/bambu-stills";
      readOnly = true;
      description = "Where the stills the wall draws are kept (RAM); the hub's container binds it read-only.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = demand.enable;
      message = "bambu-stats tells probepi when the hub's home page is open, which only hub-demand records (hosts/msa2/hub-demand.nix)";
    }];

    # On PATH for a hand read: `bambu-stats --source <url>` prints what it would say now and
    # sends nothing (no --ntfy, no --stills-dir, no --demand).
    environment.systemPackages = [ bambu-stats ];

    users.groups.bambu-stills = { };
    # Group-writable and setgid, so each still keeps the group that lets the next run delete it,
    # whichever dynamic uid wrote it; anyone else may enter and read — the hub's nginx does.
    systemd.tmpfiles.rules = [ "d ${stillsDir} 2775 root bambu-stills -" ];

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
        ExecStart = "${bambu-stats}/bin/bambu-stats --source ${source} --output /var/lib/bambu-stats/latest.json --state-dir /var/lib/bambu-stats --ntfy ${ntfy} --stills-dir ${stillsDir} --demand ${demand.directory}/host.log --demand-ttl ${toString demand.ttl.host}";
        # A reader of another box's JSON holds nothing but its own state directory — the
        # statuspage lockdown — and the stills it keeps for the hub. hoststats reads the payload
        # as root through the DynamicUser link.
        DynamicUser = true;
        SupplementaryGroups = [ "bambu-stills" ];
        ReadWritePaths = [ stillsDir ];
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
