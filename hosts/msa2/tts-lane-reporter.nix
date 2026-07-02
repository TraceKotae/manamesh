# hosts/msa2/tts-lane-reporter.nix — push tts-portal lane health to Gatus on the Pi (ADR-0043
# wedged-lane compensator; the ADR-0033 host-push pattern, mirroring health-publisher.nix).
#
# The tts portal runs ONE serial lane (ADR-0043): a single job wedged in 'processing' blocks every
# job behind it, and — being S2S (no DNS, so no Gatus PULL probe) — the pod has no other health
# signal. So msa2 reads the portal's SQLite queue directly (host NVMe path, WAL allows the
# concurrent read) and POSTs success|false to Gatus's `services_tts_lane` external-endpoint every
# ~5 min:
#   * a job 'processing' past THRESHOLD           -> wedged           -> success=false
#   * pending jobs but NOTHING processing (oldest
#     pending past THRESHOLD)                      -> worker stalled/dead
#   * a missed heartbeat (msa2 down / reporter wedged) -> the dead-man's-switch
# "alert me, I cancel" (ADR-0043): v1 only NOTIFIES — cancel = restart the pod, whose reap-on-startup
# then requeues/fails the stuck job (the portal has no cancel API yet). Reuses GATUS_PUSH_TOKEN
# (declared in health-publisher.nix, co-imported on msa2 — NOT redeclared here; sopsFile is single-value).
{ config, pkgs, ... }:
let
  pi = "100.94.131.135"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent).
  # The wedged-lane check: read the portal's queue and print a comma-list of problems (empty = healthy).
  # THRESHOLD 2700s = 45 min: Kokoro is ~10x realtime, so even a multi-hour audiobook synthesises in
  # minutes; a job running longer than this is treated as wedged (tune the one constant to taste).
  checkPy = pkgs.writeText "tts-lane-check.py" ''
    import os, sqlite3
    from datetime import datetime, timezone
    DB = "/var/lib/tts/db/tts.db"
    THRESHOLD = 2700
    out = []
    if os.path.exists(DB):
        try:
            c = sqlite3.connect(DB)
            def age(ts):
                return int((datetime.now(timezone.utc) - datetime.fromisoformat(ts)).total_seconds())
            proc = c.execute("SELECT id, picked_up_at FROM jobs WHERE status = 'processing' ORDER BY created_at ASC LIMIT 1").fetchone()
            if proc and proc[1] and age(proc[1]) > THRESHOLD:
                out.append("wedged-%s-%ds" % (proc[0][:8], age(proc[1])))
            pend = c.execute("SELECT id, created_at FROM jobs WHERE status = 'pending' ORDER BY created_at ASC LIMIT 1").fetchone()
            if pend and proc is None and age(pend[1]) > THRESHOLD:
                out.append("worker-stalled-%ds" % age(pend[1]))
            c.close()
        except Exception:
            out.append("db-read-error")
    print(",".join(out))
  '';
in
{
  systemd.services.tts-lane-reporter = {
    description = "Push tts-portal lane health to Gatus on the Pi (ADR-0043 wedged-lane alarm)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      err="$(${pkgs.python3}/bin/python3 ${checkPy})"
      if [ -z "$err" ]; then ok=true; else ok=false; fi
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's heartbeat
      # (the dead-man's-switch), so swallow curl errors and NEVER fail this unit.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/services_tts_lane/external?success=$ok&error=$err" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.tts-lane-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
