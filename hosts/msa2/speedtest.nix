{ config, lib, pkgs, ... }:
# hosts/msa2/speedtest.nix — daily WAN speed baseline (hub saturation indicator).
#
# Approved by Daniel 2026-08-01: the WAN card should color live throughput as a
# percentage of the line's real capacity, PER DIRECTION — "the network starts
# choking if either is high", and on this line upload (~14 Mbit) chokes long
# before download (~92 Mbit). Nothing on the estate knew the capacity, so once
# each morning cfspeedtest (speed.cloudflare.com, parallel-stream methodology —
# a bare single-stream curl measured only ~65 Mbit of the ~92) saturates the
# line for ~25 s and the result joins a rolling window.
#
# The published reference = MEAN of the last 14 daily bests (Daniel's pick), so
# one congested morning shifts the 100% line by at most a fourteenth. Slot
# 06:12 UTC: after the backup window (03:05–03:55) and the ~04:00 WAN blip,
# before the day starts, clear of the :07/:15 builder/train lanes even with
# the 60 s jitter. Persistent=false on purpose — a missed morning must NOT
# fire a surprise saturation burst into a working day (the backups precedent).
#
# File contract: /var/lib/speedtest/latest.json (schema speedtest/v1) — read by
# omada-stats and embedded into ITS snapshot as wan.ref_*, so the hub needs no
# new route. History in history.jsonl (one line per run, trimmed to 14).
let
  cfg = config.manamesh.speedtest;
in
{
  options.manamesh.speedtest = {
    enable = lib.mkEnableOption "daily WAN speed baseline (hub saturation indicator)";

    onCalendar = lib.mkOption {
      type = lib.types.str;
      default = "*-*-* 06:12:00 UTC";
      description = "When to saturate the line for ~25 s (see the slot rationale above).";
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.services.speedtest = {
      description = "Measure WAN capacity via cfspeedtest and refresh the 14-day baseline";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.cfspeedtest pkgs.jq pkgs.coreutils ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "speedtest";
        # A run is ~25 s; leave headroom for a congested line, but never let a
        # wedged test saturate for long.
        TimeoutStartSec = "3min";
      };
      script = ''
        set -euo pipefail
        out=/var/lib/speedtest
        run="$(cfspeedtest -o json)"
        printf '%s\n' "$run" >"$out/last-run.json"
        # Per direction: the best measurement of the largest payload tier that
        # ran (cfspeedtest reports Mbit/s; ×1e6 -> bps). "Best of the run"
        # approximates line rate; smoothing across days happens in the window.
        down=$(jq '[.speed_measurements[] | select(.test_type=="Download") | .max] | max * 1000000 | round' <<<"$run")
        up=$(jq '[.speed_measurements[] | select(.test_type=="Upload") | .max] | max * 1000000 | round' <<<"$run")
        lat=$(jq '.latency_measurement.avg_latency_ms | round' <<<"$run")
        ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)

        hist="$out/history.jsonl"
        jq -cn --argjson d "$down" --argjson u "$up" --argjson l "$lat" --arg ts "$ts" \
          '{measured_at: $ts, down_bps: $d, up_bps: $u, latency_ms: $l}' >>"$hist"
        tail -n 14 "$hist" >"$hist.tmp" && mv "$hist.tmp" "$hist"

        # latest.json = this run + the rolling MEAN reference per direction.
        jq -s --arg ts "$ts" '{
            schema: "speedtest/v1",
            measured_at: $ts,
            down_bps: (.[-1].down_bps),
            up_bps: (.[-1].up_bps),
            latency_ms: (.[-1].latency_ms),
            ref_down_bps: ([.[].down_bps] | add / length | round),
            ref_up_bps: ([.[].up_bps] | add / length | round),
            samples: length
          }' "$hist" >"$out/.latest.json.tmp"
        mv "$out/.latest.json.tmp" "$out/latest.json"
      '';
    };

    systemd.timers.speedtest = {
      description = "Daily WAN speed baseline run";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = cfg.onCalendar;
        RandomizedDelaySec = "60";
        Persistent = false;
      };
    };
  };
}
