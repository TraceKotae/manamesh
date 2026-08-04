# hosts/msa2/hoststats.nix — msa2 vitals + job board as JSON (hub dashboard card).
#
# The omada-stats sibling: a 30 s timer refreshes /var/lib/hoststats/latest.json
# (schema hoststats/v3), and the hub pod bind-mounts the directory read-only —
# the file IS the contract (no mesh hop, no bearer, nothing listening). Carries
# NO secrets by construction: host vitals, unit states, container top-list.
#
# ⭐ The /tank probe runs as a killed-after-2s child, never statvfs in-process —
# a frozen hard-NFS mount would D-state the collector (see hoststats.py).
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.hostStats;
  demand = config.manamesh.hubDemand;

  src = ./hoststats;

  # The backup job table is the single source of truth (modules/backup-jobs.nix); bake
  # the list at eval — the backup-reporter idiom — so the stamps this collector reports
  # can never drift from the units backups.nix actually generates.
  backupJobs = lib.concatStringsSep " " (lib.attrNames config.manamesh.backups.jobs);

  hoststats = pkgs.runCommand "hoststats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/hoststats.py $out/bin/hoststats
      wrapProgram $out/bin/hoststats \
        --set MANAMESH_BACKUP_JOBS "${backupJobs}" \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.docker pkgs.systemd pkgs.coreutils ]}
    '';
in
{
  options.manamesh.hostStats = {
    enable = lib.mkEnableOption "host vitals + job-board export (hub dashboard card)";
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ hoststats ];

    systemd.services.hoststats = {
      description = "Refresh the msa2 vitals/job-board snapshot (hub dashboard card)";
      after = [ "docker.service" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "hoststats";
        # A run is ~4 s (1 s cpu window + docker stats' own ~1.5 s sample window).
        TimeoutStartSec = "45s";
        # Nobody looking at /api/host ⇒ no docker stats, no systemctl sweep, nothing.
        # ExecCondition rather than ExecStartPre: systemd records a failed condition as
        # a SKIP, not a failure, so an idle collector never reaches `systemctl --failed`
        # and never pages the health publisher.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due host --demand-ttl ${toString demand.ttl.host}";
        ExecStart = "${hoststats}/bin/hoststats --output /var/lib/hoststats/latest.json";
      };
    };

    systemd.timers.hoststats = {
      description = "Periodic msa2 vitals snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        # ⭐ OnUnitInactiveSec, NOT OnUnitActiveSec, now that runs can be SKIPPED. A
        # condition-skipped unit never enters `active`, so an OnUnitActiveSec timer
        # would keep computing its next elapse from the last REAL run — a time already
        # in the past — and re-fire in a tight loop. InactiveEnterTimestamp advances on
        # every attempt, skipped or not. (Cadence preserved: 25 s + a ~4 s run ≈ 30 s.)
        OnUnitInactiveSec = "25s";
        AccuracySec = "5s";
      };
    };
  };
}
