# hosts/nas/pi-watchdog.nix — who watches the watcher (ADR-0033 follow-up, 2026-07-22).
#
# Since 2026-11-12 the watcher is Gatus's pod on wallbee, on the watch-tower's mesh identity and
# address (ADR-0076's amendment of that date); the reasoning below was written for watchpi, the Pi
# that ran Gatus until then, and holds for the pod: its box going dark, or the pod, is what this hears.
#
# Every alert path lives on the Pi (Gatus + the mailgun email hook + the ntfy hook):
# if the Pi dies — SD card, PSU, mesh drop — monitoring dies SILENTLY. No alert
# fires, and every dead-man's-switch dies with its receiver. This is the reverse
# dead-man: nas (always-on storage backbone) probes Gatus's own /health over the
# EXISTING hosts->frd_me_rpi5:8080 grant (srv_acc_gatus_tcp) and, after 3
# consecutive misses (~15 min), POSTs ONE ntfy push directly to the estate push
# server (srv_acc_ntfy grant; ntfy runs on msa2, so the alert path shares no
# component with the Pi) — plus a recovery push when Gatus answers again.
#
# Mutual watching, deliberately: the Pi watches nas (deploy_nas + hosts_nas
# heartbeats); nas watches the Pi. Both dying at once is accepted residual risk —
# and msa2-down is self-evident (every service is gone). Email is deliberately NOT
# sent from here: the mailgun credential stays Pi-only; the phone push is the fast
# channel this backstop exists for. Alert-once semantics: the `alerted` marker
# suppresses repeats while down; a failed ntfy POST leaves it unset so the alert
# retries next tick. /run state = counters reset on a nas reboot, which is fine
# (three fresh misses re-trip it).
#
# Sized against watchpi's own reboots ([[pi-reboot-collateral]], 2026-08-27 — the Pis
# now reboot themselves after every landing, [[pi-reboot-round]]): a self-reboot is
# ~30 s box-side and ~70 s of Gatus dark from outside (measured 2026-08-27 on three
# reboots), so it costs this probe at most ONE miss (5-min cadence) and never
# approaches the 3-miss trip. The honest exposure is an UNHEALTHY trial: tryboot
# reverts a bad generation 10 min after boot, and if gatus.service is the casualty
# for that whole window this probe misses 2–3 times — a page is possible at the
# boundary, and correct (monitoring WAS dark ~11 min). No threshold change: the
# trip is sized to the failure it exists for, not to the drill.
{ pkgs, ... }:
let
  gatusHealth = "http://100.94.182.150:8080/health";
  # nas has NO host-level mesh DNS (hosts pin IPs — the kopia-mesh precedent; found live
  # 2026-07-22: `getent hosts ntfy.manamesh.org` rc=2 for every mesh name), so the ntfy
  # vhost is dialed via --resolve: TLS still validates against the real hostname, and
  # the pin stays local to this unit instead of host-wide. IP = the ntfy pod's sidecar
  # mesh peer (app/ntfy on msa2).
  ntfyIp = "100.94.40.26";
  ntfy = "https://ntfy.manamesh.org/manamesh-alerts";
  ntfyPin = "--resolve ntfy.manamesh.org:443:${ntfyIp}";
  stateDir = "/run/manamesh-pi-watch";
in {
  systemd.services.manamesh-pi-watch = {
    description = "manamesh reverse dead-man: probe the watch-tower's Gatus, ntfy-alert if dark";
    serviceConfig = { Type = "oneshot"; };
    path = with pkgs; [ curl coreutils ];
    script = ''
      set -uo pipefail
      mkdir -p ${stateDir}
      fails_f=${stateDir}/fails; alerted_f=${stateDir}/alerted
      if curl -fsS -m 10 ${gatusHealth} >/dev/null 2>&1; then
        if [ -e "$alerted_f" ]; then
          curl -fsS -m 10 ${ntfyPin} -X POST \
            -H "X-Title: Gatus monitoring RECOVERED" -H "X-Tags: white_check_mark" \
            -d "Gatus (its pod on wallbee) answers again after $(cat "$fails_f" 2>/dev/null || echo '?') missed probes — estate alerting is live." \
            ${ntfy} >/dev/null 2>&1 || true
          rm -f "$alerted_f"
        fi
        rm -f "$fails_f"
        exit 0
      fi
      n=$(( $(cat "$fails_f" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$fails_f"
      echo "probe failed ($n consecutive)"
      if [ "$n" -ge 3 ] && [ ! -e "$alerted_f" ]; then
        curl -fsS -m 10 ${ntfyPin} -X POST \
          -H "X-Title: Gatus monitoring DOWN" -H "X-Priority: 5" -H "X-Tags: rotating_light" \
          -d "Gatus (its pod on wallbee) has missed $n probes (~15 min): the estate is UNMONITORED — no service alerts, no dead-man's-switches will fire. Check wallbee and the pod: ssh daniel@wallbee, then systemctl status manamesh-pod-gatus" \
          ${ntfy} >/dev/null 2>&1 && touch "$alerted_f" \
          || echo "ntfy publish failed (alert retries next tick)"
      fi
    '';
  };

  systemd.timers.manamesh-pi-watch = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnActiveSec = "4min"; # first run after the switch settles (the timer-in-switch lesson)
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
