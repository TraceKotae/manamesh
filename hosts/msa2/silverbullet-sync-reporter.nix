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
# THE FENCE IS READ HERE TOO, from the other side ([[sync-worker-seat-off-the-internet]]). The
# worker asks a public address before every pass and says `fence-open` when one answers — but no
# answer is not proof of a fence, an uplink that is down is as silent. So this unit reads the
# rules themselves, in the network namespace the WORKER is in — entered by the worker's own
# process, never the sidecar's: after a sidecar restarted alone the two are different namespaces,
# and the sidecar's is the one nobody fenced — and hands both listings to the worker's own
# `fence-verdict` with the rules as ./silverbullet-sync-fence.nix renders them. Its tokens join
# the row's: `fence-not-hooked`, `fence-rules-differ`, and `fence-unread` when a listing could
# not be taken although the worker runs. A worker that is NOT running is behind no fence and
# syncs nothing: nothing is said of the fence then, and `loop-stalled` and hosts_msa2 say that
# it is down.
#
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2).
{ config, pkgs, imagePkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent).

  # Host-side path of the file the worker seat writes as /data/status.json (the pod's bind,
  # app/silverbullet-sync/compose.yaml; tmpfiles in hosts/msa2/services.nix). Root reads it: the
  # folder is the worker's own, 0700.
  status = "/var/lib/silverbullet-sync/status.json";

  # The worker's own package, and its fence's rendering, from the set the pod's image and fence
  # seat take (`imagePkgs`, flake.nix): the verdict stays the worker's own across a release bump.
  app = import ../../app/silverbullet-sync/app.nix { pkgs = imagePkgs; };
  fence = import ./silverbullet-sync-fence.nix { inherit config; pkgs = imagePkgs; };
  worker = "silverbullet-sync-worker"; # the seat's container_name (app/silverbullet-sync/compose.yaml)
in
{
  systemd.services.silverbullet-sync-reporter = {
    description = "Push what silverbullet-sync's passes found to Gatus on the Pi (ADR-0092)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils pkgs.docker pkgs.iptables pkgs.util-linux ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      # The exit status is read, not just the output (the gpu-hold-reporter rule): a verdict that
      # crashes prints nothing, and silence must never push green. A status file that is missing
      # or unreadable is NOT a crash — the verdict says so in a token of its own.
      err="$(${app.appRoot}/bin/silverbullet-sync verdict ${status} 2>/dev/null)" \
        || err="checker-crashed"
      # The fence, where the worker is (header). `docker inspect` answers 0 for a seat that is
      # not running and fails for one that does not exist: neither is a worker behind a fence.
      pid="$(docker inspect -f '{{.State.Pid}}' ${worker} 2>/dev/null || true)"
      case "$pid" in
        ""|0|*[!0-9]*) ;;
        *)
          work="$(mktemp -d)"
          nsenter -t "$pid" -n iptables -S > "$work/v4" 2>/dev/null || : > "$work/v4"
          nsenter -t "$pid" -n ip6tables -S > "$work/v6" 2>/dev/null || : > "$work/v6"
          found="$(${app.appRoot}/bin/silverbullet-sync fence-verdict ${fence.expected} "$work/v4" "$work/v6" 2>/dev/null)" \
            || found="fence-checker-crashed"
          rm -rf "$work"
          [ -z "$found" ] || err="''${err:+$err,}$found"
          ;;
      esac
      if [ -z "$err" ]; then ok=true; else ok=false; fi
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
