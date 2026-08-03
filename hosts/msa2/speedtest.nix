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
      # hub-demand + systemctl: the quiet gate now WAKES the Omada collector rather
      # than hoping someone left the wall on (see the script).
      path = [ pkgs.cfspeedtest pkgs.jq pkgs.coreutils
               config.manamesh.hubDemand.package config.systemd.package ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "speedtest";
        # The quiet gate may wait up to 3×10 min before the ~25 s run.
        TimeoutStartSec = "40min";
      };
      script = ''
        set -euo pipefail
        out=/var/lib/speedtest
        omada=/var/lib/omada-stats/latest.json

        # ⭐⭐ This runs at 06:12 UTC, when nobody is looking at the wall — and since
        # 2026-08-02 the Omada collector only runs while somebody IS. Without the two
        # lines below the gate would read a snapshot hours old, take the `stale ⇒
        # assume quiet` branch, and measure straight into a contended line: the
        # baseline this file exists to produce would quietly get worse, with nothing
        # anywhere reporting a fault. Demand is not only a human thing.
        #
        # `systemctl start` on a oneshot BLOCKS until it finishes, so the snapshot is
        # fresh by the time `busy()` reads it — no polling, no sleep-and-hope. It has
        # to be called before EVERY evaluation, including after each 10-minute wait:
        # ten minutes of nobody looking is ten minutes of no collector.
        refresh_omada() {
          hub-demand poke omada
          systemctl start omada-stats.service || \
            echo "omada refresh failed — the quiet gate falls back to assume-quiet"
        }

        # Quiet gate (Daniel 2026-08-01): the router's own counters caught the
        # seed test fighting a 41 Mbit background upload (remote mesh peers
        # ride the WAN — a friend streaming IS WAN upload) and measuring 13.7
        # of a ≥41 Mbit line. The 2-min-fresh omada snapshot is the activity
        # detector it's good at; capacity measurement stays cfspeedtest's job
        # (the gateway counters refresh irregularly every 10-17 s — too noisy
        # to meter a ~15 s test phase against).
        busy() {
          [ -s "$omada" ] || return 1                                 # no snapshot: assume quiet
          age=$(( $(date +%s) - $(stat -c %Y "$omada") ))
          [ "$age" -le 300 ] || return 1                              # stale snapshot: assume quiet
          jq -e '(.wan.down_bps // 0) > 10000000 or (.wan.up_bps // 0) > 3000000' \
            "$omada" >/dev/null
        }
        refresh_omada
        tries=0
        while busy && [ "$tries" -lt 3 ]; do
          tries=$((tries+1))
          echo "line busy — waiting 10 min for a quiet window (attempt $tries/3)"
          sleep 600
          refresh_omada
        done
        contended=false
        bg_down=0; bg_up=0
        if busy; then
          # Run anyway (a daily datapoint beats none) but FLAG it: contended
          # samples are records, not truth — the reference mean excludes them.
          contended=true
          bg_down=$(jq '(.wan.down_bps // 0)' "$omada")
          bg_up=$(jq '(.wan.up_bps // 0)' "$omada")
          echo "still busy after 30 min — sample will be flagged contended"
        fi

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
          --argjson c "$contended" --argjson bgd "$bg_down" --argjson bgu "$bg_up" \
          '{measured_at: $ts, down_bps: $d, up_bps: $u, latency_ms: $l,
            contended: $c, bg_down_bps: $bgd, bg_up_bps: $bgu}' >>"$hist"
        tail -n 14 "$hist" >"$hist.tmp" && mv "$hist.tmp" "$hist"

        # latest.json = this run + the rolling MEAN reference per direction,
        # over CLEAN samples only. If the whole window is contended, fall back
        # to the best observed value ("the line demonstrably does at least
        # this") rather than a mean dragged down by background traffic.
        jq -s --arg ts "$ts" '
          ([.[] | select(.contended != true)]) as $clean
          | {
              schema: "speedtest/v1",
              measured_at: $ts,
              down_bps: (.[-1].down_bps),
              up_bps: (.[-1].up_bps),
              latency_ms: (.[-1].latency_ms),
              contended: (.[-1].contended == true),
              ref_down_bps: (if ($clean | length) > 0
                             then ([$clean[].down_bps] | add / length | round)
                             else ([.[].down_bps] | max) end),
              ref_up_bps: (if ($clean | length) > 0
                           then ([$clean[].up_bps] | add / length | round)
                           else ([.[].up_bps] | max) end),
              samples: ($clean | length),
              samples_total: length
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
