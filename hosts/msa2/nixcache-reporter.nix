{ config, pkgs, ... }:
# hosts/msa2/nixcache-reporter.nix — the nixcache BUILDER's verdict, pushed to Gatus
# (ADR-0060 + ADR-0074; the ADR-0033 host-push pattern, meshcanary/backup-reporter mold).
#
# The blind spot this closes, named in Gatus's own config until now ("BUILDER staleness is
# deliberately unwatched v1"): `nixcache` on Gatus probes harmonia's /nix-cache-info, which
# proves the cache SERVES. Nothing proved it BUILDS. And `nixcache-build` cannot prove it
# by failing, because it deliberately exits 0 whatever happens (each target is a subshell,
# the gitlab-mirror #47 transient-failure lesson) — so a target that has been broken for a
# week looks exactly like a quiet, healthy tick. That was survivable while every target was
# native and fast. It stops being survivable with two EMULATED aarch64 targets, whose
# builds are slow by nature: "still going" and "silently broken" look identical from
# outside, and the estate would learn about the second one from a Pi's refused converge.
#
# Two states, one endpoint, deliberately:
#   * a target is BROKEN     -> state/<name>.failed, kept from the FIRST failure so its age
#                               is the outage's age -> success=false naming the targets
#   * the builder has STOPPED -> state/last-tick stops advancing -> success=false, and if
#                               msa2 is down altogether the tile's own heartbeat trips
# One push covers both because they are one question ("is the builder producing?"), and
# shipping two half-signals for one gap is how a gap survives being closed.
#
# ⚠ This is a REPORTER, not a probe: it reads state files and costs nothing. It is
# deliberately a separate unit from nixcache-build rather than a tail-end push inside it —
# an emulated build can occupy that unit for hours, and a signal that cannot speak while
# the thing it watches is busy is a signal that goes quiet exactly when it matters.
let
  pi = "100.94.131.135"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP
  root = "/var/lib/nixcache";

  # A marker must survive two builder ticks (15 min each) before it counts. The estate's
  # third verdict: a blip — one bad fetch, a repo mid-force-push, a relay hiccup — is "not
  # yet", not "broken", and paging on it teaches everyone to ignore the tile. Anything still
  # failing 45 min later is a fault with a cause someone has to remove.
  graceSec = 2700;

  # The builder ticks q15min but only inside 06..23 UTC, so the honest quiet gap is the
  # ~6h15m overnight one. 8h is that gap plus slack: it is a ROT detector, not a liveness
  # heartbeat, and sizing it any tighter would red every night on a schedule the estate
  # chose on purpose.
  stallSec = 28800;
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
      now=$(date +%s)
      err=""

      # Which TARGET is broken, not merely that something is: the reason a red costs a
      # journal dig is almost always that the tile named none of them.
      for f in ${root}/state/*.failed; do
        [ -e "$f" ] || continue
        name=$(basename "$f" .failed)
        since=$(cut -d' ' -f2 "$f" 2>/dev/null || echo "$now")
        case "$since" in (*[!0-9]*|"") since=$now ;; esac
        if [ $(( now - since )) -ge ${toString graceSec} ]; then
          err="$err$name,"
        fi
      done

      # …and whether the builder is running at all. Written only at the end of a completed
      # tick, so a wedged build, a dead timer and a missing unit all land here.
      #
      # A MISSING stamp is "not yet", not "broken": on the deploy that first lands this
      # module the file cannot exist until the builder's first tick, and reporting that as a
      # fault would page every rollout — the estate already pays ~73 false pages a year to
      # one gate that cannot say "not yet" ([[forgepi-self-update-round-retry]]), and a
      # brand-new tile that cries wolf on day one is a tile nobody trusts on day two. So
      # start the clock instead of alarming, which BOUNDS the defer: if the builder still
      # has not completed a tick 8h later, the ordinary stall check below reds on this very
      # stamp. Deferring without a bound is just the silence this whole unit exists to end.
      mkdir -p ${root}/state
      [ -e ${root}/state/last-tick ] || date +%s > ${root}/state/last-tick
      tick=$(cat ${root}/state/last-tick 2>/dev/null || echo "")
      case "$tick" in (*[!0-9]*|"") tick=$now ;; esac
      if [ $(( now - tick )) -ge ${toString stallSec} ]; then
        err="''${err}no-tick-for-$(( (now - tick) / 3600 ))h,"
      fi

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
      # :12/:42 — off nixcache-build's :07/15 grid (so a verdict reads settled state, not a
      # tick in progress) and off the deploy :00/5 herd. Runs the full 24 h unlike the
      # builder: "the builder has been asleep since 23:52" is exactly what the night should
      # still be able to say.
      OnCalendar = "*:12/30";
      Persistent = true;
      RandomizedDelaySec = "20s";
    };
  };
}
