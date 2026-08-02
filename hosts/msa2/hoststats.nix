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

  src = ./hoststats;

  hoststats = pkgs.runCommand "hoststats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/hoststats.py $out/bin/hoststats
      wrapProgram $out/bin/hoststats \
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
        ExecStart = "${hoststats}/bin/hoststats --output /var/lib/hoststats/latest.json";
      };
    };

    systemd.timers.hoststats = {
      description = "Periodic msa2 vitals snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        OnUnitActiveSec = "30s";
        AccuracySec = "5s";
      };
    };
  };
}
