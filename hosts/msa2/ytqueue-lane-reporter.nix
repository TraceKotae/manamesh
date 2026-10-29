# hosts/msa2/ytqueue-lane-reporter.nix — push ytqueue (YTPTube) queue health to Gatus on the Pi
# (ADR-0042 wedged-lane compensator; the tts-lane-reporter twin).
#
# No per-job timeout exists in the yt-dlp tool class (ADR-0042): one wedged download blocks the
# single serial lane forever, and the Gatus PULL probe (/api/ping) only proves the app answers —
# not that the queue moves. So msa2 reads YTPTube's SQLite directly (host NVMe path, WAL allows
# the concurrent read) and POSTs success|false to Gatus's `services_ytqueue-lane`
# external-endpoint every ~5 min:
#   * the oldest type='queue' item sitting past THRESHOLD -> lane wedged -> success=false
#   * a missed heartbeat (msa2 down / reporter wedged)    -> the dead-man's-switch
# "alert me, I cancel" (ADR-0042 v1): cancel = remove the job in the YTPTube UI / bounce the pod.
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2 — NOT redeclared
# here; sopsFile is single-value).
{ config, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent).
  # THRESHOLD 21600s = 6h — deliberately LAX (vs tts's 45m): a playlist enqueues every item at
  # once (each row's created_at = enqueue time) and the serial lane legitimately drains them for
  # hours. But nothing should still sit in 'queue' 6h after enqueue on a home line without the
  # lane being wedged (tune the one constant to taste).
  checkPy = pkgs.writeText "ytqueue-lane-check.py" ''
    import os, sqlite3
    from datetime import datetime, timezone
    DB = "/var/lib/ytqueue/config/ytptube.db"
    THRESHOLD = 21600
    out = []
    if os.path.exists(DB):
        try:
            c = sqlite3.connect(DB)
            def age(ts):
                d = datetime.fromisoformat(ts)
                if d.tzinfo is None:
                    d = d.replace(tzinfo=timezone.utc)  # sqlite CURRENT_TIMESTAMP is UTC, naive
                return int((datetime.now(timezone.utc) - d).total_seconds())
            rows = c.execute("SELECT id, created_at FROM history WHERE type = 'queue' ORDER BY created_at ASC").fetchall()
            if rows and age(rows[0][1]) > THRESHOLD:
                out.append("wedged-%s-%dh-depth-%d" % (str(rows[0][0])[:8], age(rows[0][1]) // 3600, len(rows)))
            c.close()
        except Exception:
            out.append("db-read-error")
    print(",".join(out))
  '';
in
{
  systemd.services.ytqueue-lane-reporter = {
    description = "Push ytqueue queue health to Gatus on the Pi (ADR-0042 wedged-lane alarm)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      # The exit status is read, not just the output (the gpu-hold-reporter rule): a checker that
      # crashes pushes checker-crashed — under the unit's errexit a bare `err="$(…)"` ended the run
      # without a push, and the row waited for its heartbeat (estate-lib's errexit-lint.py).
      if err="$(${pkgs.python3}/bin/python3 ${checkPy})"; then
        if [ -z "$err" ]; then ok=true; else ok=false; fi
      else
        ok=false; err="checker-crashed"
      fi
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's heartbeat
      # (the dead-man's-switch), so swallow curl errors and NEVER fail this unit.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/services_ytqueue-lane/external?success=$ok&error=$err" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.ytqueue-lane-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
