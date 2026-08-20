{ config, lib, pkgs, ... }:
# hosts/msa2/backup-reporter.nix — the Kopia -> Gatus seam (ADR-0033 §"The backup seam", ADR-0011).
#
# Once per night, AFTER the backup window, push the night's backup status to Gatus's
# `backups_nightly` external-endpoint on the Pi. Two failure modes are covered:
#   * a backup RAN but FAILED  -> a `kopia-backup-<svc>` oneshot is left in `failed` state (it
#     `exit $rc` nonzero, ADR-0011), still visible at report time -> we push success=false.
#   * backups DIDN'T RUN AT ALL (msa2 down / this reporter wedged -> no push) -> Gatus's 26h
#     heartbeat on `backups_nightly` trips (the dead-man's-switch). This is the ADR's stated gate.
#
# Mirrors hosts/msa2/health-publisher.nix (the host-health push); reuses its GATUS_PUSH_TOKEN
# secret (declared there, co-imported on msa2 — NOT redeclared here, the sopsFile option is
# single-value and would conflict). The host computes; the Pi only receives (the role split).
#
# Simplicity (beauty through simplicity): v1 checks `is-failed` per service. The finer "did each
# service actually RUN tonight?" timestamp check is deliberately deferred — it only matters if one
# service's timer silently doesn't fire while msa2 is up and every other backup runs (the whole
# skipped night is already the heartbeat's job). Add it here if that case is ever observed.
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP.
  # The backup job table is the single source of truth (modules/backup-jobs.nix); bake the unit
  # list at eval so this reporter can never drift from what backups.nix actually generates.
  svcList = lib.concatStringsSep " " (lib.attrNames config.manamesh.backups.jobs);
in
{
  systemd.services.backup-reporter = {
    description = "Push the night's Kopia backup status to Gatus on the Pi (ADR-0033 seam)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.systemd ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      fails=""
      for svc in ${svcList}; do
        if systemctl is-failed --quiet "kopia-backup-$svc.service"; then
          fails="$fails$svc,"
        fi
      done
      if [ -z "$fails" ]; then ok=true; else ok=false; fi
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's 26h heartbeat
      # (the dead-man's-switch), so swallow curl errors and NEVER fail this unit (a failed
      # reporter would otherwise show up in the host-health failed-units count — a false alarm).
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/backups_nightly/external?success=$ok&error=$fails" \
        >/dev/null 2>&1 || true
    '';
  };

  # Armed only when the nightly timers are (manamesh.backups.enable); the .service still exists
  # un-gated so it can be hand-run. 07:10 UTC is just OUTSIDE the 03:00-07:00 Gatus maintenance
  # mute, so a real failure PAGES immediately instead of being suppressed with the in-window
  # service blips. No Persistent: a missed report waits for the next night; the heartbeat covers it.
  systemd.timers.backup-reporter = lib.mkIf config.manamesh.backups.enable {
    description = "Nightly backup-status report to Gatus (ADR-0033 seam)";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "*-*-* 07:10:00 UTC";
      RandomizedDelaySec = "30";
    };
  };
}
