{ config, pkgs, ... }:
# hosts/msa2/nixcache-reporter.nix — the nixcache BUILDER's verdict, pushed to Gatus
# (ADR-0060 + ADR-0074; the ADR-0033 host-push pattern, meshcanary/backup-reporter mold).
#
# What it asserts, exactly one thing since the 2026-08-18 revision: the STICKY LAST
# OUTCOME. `nixcache-build` exits 0 whatever happens (each target is a subshell, the
# gitlab-mirror #47 lesson), so its `.failed` markers are the only durable record that a
# summoned run left a target broken — and this pushes success=false NAMING those targets
# until a later summon clears them. A press that fails at 03:00 pings once; this tile is
# what is still red at 09:00.
#
# What it deliberately does NOT assert anymore: staleness. The old `no-tick-for-Nh` alarm
# measured lateness against the 15-min timer; a summoned builder has no cadence to be late
# against (summon a probe that consumes the capacity it tests — a heartbeat
# for an on-demand signal was rejected twice, 2026-08-13). The builder's death is
# discovered at the next attended summon, which parks and pings the flow that summoned it.
# `state/last-tick` survives as triage information only.
#
# The grace period went with it: under the timer, a blip self-healed within two 15-min
# ticks, so 45 min of grace kept blips off the tile. A summoned run has no automatic
# retry — a `.failed` now means "the last attended run failed and nobody has fixed it",
# which is red from the moment the reporter next looks (its 30-min cadence is the only
# debounce, and an attended re-summon after a fix clears the marker before most looks).
#
# ⚠ This is a REPORTER, not a probe: it reads state files and costs nothing. It stays a
# separate unit from nixcache-build — a summoned build can occupy that unit for hours, and
# a signal that cannot speak while the thing it watches is busy goes quiet exactly when it
# matters. Its own 30-min push cadence round the clock is what the tile's 2h Gatus
# heartbeat watches: that pair alarms on msa2/reporter death, never on builder cadence.
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP
  root = "/var/lib/nixcache";
in
{
  systemd.services.nixcache-reporter = {
    description = "Push the nixcache builder's per-target verdict to Gatus (ADR-0060/0074)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      err=""

      # Which TARGET is broken, not merely that something is: the reason a red costs a
      # journal dig is almost always that the tile named none of them.
      for f in ${root}/state/*.failed; do
        [ -e "$f" ] || continue
        err="$err$(basename "$f" .failed),"
      done

      if [ -z "$err" ]; then ok=true; else ok=false; fi
      # Best-effort: a failed push (Pi unreachable) is itself caught by the tile's heartbeat,
      # so swallow curl errors and NEVER fail this unit — a failed reporter would otherwise
      # show up in the host-health failed-units count as an alarm about the alarm.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/services_nixcache-build/external?success=$ok&error=$err" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.nixcache-reporter = {
    description = "nixcache builder verdict cadence (ADR-0060/0074)";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # :12/:42, round the clock — off the deploy :00/5 herd. This cadence is the
      # REPORTER's, not the builder's: the tile's 2h heartbeat watches these pushes to
      # catch msa2/reporter death, and "the last summoned run failed and is unfixed" is
      # something the night should still be able to say.
      OnCalendar = "*:12/30";
      Persistent = true;
      RandomizedDelaySec = "20s";
    };
  };
}
