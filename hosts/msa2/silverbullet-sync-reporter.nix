# hosts/msa2/silverbullet-sync-reporter.nix — push what silverbullet-sync's passes found to Gatus on
# the Pi (ADR-0092 decision 11; the ADR-0033 host-push pattern, the tts-lane-reporter mold).
#
# The worker has no door, so nothing can probe it, and docker's health mark says one thing only:
# the loop moves. What a PASS finds — a file it had to turn away, a pass it refused, passes that
# keep failing, a push no message announced — the worker writes into status.json under its state
# folder, and this unit reads that file every ~5 min and POSTs success|false to Gatus's
# `services_silverbullet-sync` external endpoint.
#
# THE VERDICT IS THE WORKER'S OWN: `silverbullet-sync verdict <file>`, from the package the pod's
# image carries (app/silverbullet-sync/app.nix), run here from the store. tts, imagegen and the
# card keep their checker beside the reporter (hosts/msa2/*-check/) because each reads another
# program's files; here the file's writer and its reader are one package, so a field the loop
# starts writing and the rule that reads it land in one change and are tested in one suite
# (checks.silverbullet-sync). It prints one token per finding and nothing when there is none —
# never a file's name, which would travel on to ntfy and mail.
#
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2).
{ config, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent).

  # Host-side path of the file the worker seat writes as /data/status.json (the pod's bind,
  # app/silverbullet-sync/compose.yaml; tmpfiles in hosts/msa2/services.nix). Root reads it: the
  # folder is the worker's own, 0700.
  status = "/var/lib/silverbullet-sync/status.json";

  app = import ../../app/silverbullet-sync/app.nix { inherit pkgs; };
in
{
  systemd.services.silverbullet-sync-reporter = {
    description = "Push what silverbullet-sync's passes found to Gatus on the Pi (ADR-0092)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      # The exit status is read, not just the output (the gpu-hold-reporter rule): a verdict that
      # crashes prints nothing, and silence must never push green. A status file that is missing
      # or unreadable is NOT a crash — the verdict says so in a token of its own.
      if err="$(${app.appRoot}/bin/silverbullet-sync verdict ${status} 2>/dev/null)"; then
        if [ -z "$err" ]; then ok=true; else ok=false; fi
      else
        ok=false; err="checker-crashed"
      fi
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's heartbeat
      # (the dead-man's-switch), so swallow curl errors and NEVER fail this unit. The findings
      # are handed over url-encoded: a token carries a vault's name and a colon.
      curl -fsS -m 10 -X POST -G -H "Authorization: Bearer $tok" \
        --data-urlencode "success=$ok" --data-urlencode "error=$err" \
        "http://${pi}:8080/api/v1/endpoints/services_silverbullet-sync/external" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.silverbullet-sync-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
