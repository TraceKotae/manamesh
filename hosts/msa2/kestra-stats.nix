{ config, lib, pkgs, ... }:
# hosts/msa2/kestra-stats.nix — Kestra's runs as lanes for the hub's wall
# (Daniel 2026-08-01: "deploy timers, kestra jobs etc"; contract lanes since
# 2026-10-06, docs/tasks/timers-kestra-finished-work.md).
#
# The omada-stats mold: a 1-min timer refreshes /var/lib/kestra-stats/latest.json
# (schema kestra-stats/v2) and hoststats RELAYS its lanes into its own snapshot's
# `jobs` — the hub pod keeps its three-route allowlist. Two read-only searches
# under the same basicAuth the UI uses — the runs in flight, then the ones that
# just ended; the password rides the rendered env file and `curl -K -` (stdin),
# never argv. What a lane is, and what Kestra's search does that is easy to get
# wrong, is at the top of kestra-stats/kestra_stats.py.
#
# ⭐ Estate hosts have NO mesh DNS: the collector pins kestra.manamesh.org to
# the pod's mesh IP via curl --resolve (SNI/TLS intact, LE wildcard verifies
# normally). Mesh path = netbird policy host_msa2 -> scar_kestra:443.
let
  cfg = config.manamesh.kestraStats;
  demand = config.manamesh.hubDemand;

  src = ./kestra-stats;

  kestra-stats = pkgs.runCommand "kestra-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/kestra_stats.py $out/bin/kestra-stats
      wrapProgram $out/bin/kestra-stats \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.curl ]}
    '';
in
{
  options.manamesh.kestraStats = {
    enable = lib.mkEnableOption "Kestra jobs export (hub jobs card)";

    meshIp = lib.mkOption {
      type = lib.types.str;
      default = "100.94.231.201";
      description = "The kestra pod's mesh IP (peer `kestra`); re-pin if it re-enrolls.";
    };
  };

  config = lib.mkIf cfg.enable {
    # The same basicAuth secret the pod itself uses (msa2 decrypts both).
    sops.secrets."kestra_basic_auth_password".sopsFile = ../../app/kestra/secrets.yaml;

    sops.templates."kestra-stats.env".content = ''
      KESTRA_URL=https://kestra.manamesh.org
      KESTRA_RESOLVE=kestra.manamesh.org:443:${cfg.meshIp}
      KESTRA_USER=daniel@manamesh.org
      KESTRA_PASSWORD=${config.sops.placeholder."kestra_basic_auth_password"}
    '';

    environment.systemPackages = [ kestra-stats ];

    systemd.services.kestra-stats = {
      description = "Refresh the Kestra jobs snapshot (hub jobs card)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "kestra-stats";
        TimeoutStartSec = "60s";
        # Relayed into /api/host, so `host` is its demand: this feed is wanted
        # exactly when the workload card is being looked at.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due host --demand-ttl ${toString demand.ttl.host}";
        ExecStart = "${kestra-stats}/bin/kestra-stats --env-file ${config.sops.templates."kestra-stats.env".path} --output /var/lib/kestra-stats/latest.json";
      };
    };

    systemd.timers.kestra-stats = {
      description = "Periodic Kestra jobs snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        # OnUnitInactiveSec: a skipped run never enters `active` (see hoststats.nix).
        # ⭐ A run's end is read up to this long after it happened, and the wall times the
        # lap from the END — so this tick is how much of its three minutes a lap can lose,
        # and how old a run can be before its lane first shows. kestra_stats.FINISHED_KEEP_S
        # is the wall's lap plus room for it, held there by the collector's own test.
        OnUnitInactiveSec = "55s";
        AccuracySec = "10s";
      };
    };
  };
}
