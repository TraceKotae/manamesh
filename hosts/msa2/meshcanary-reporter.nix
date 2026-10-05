# hosts/msa2/meshcanary-reporter.nix — force a fresh mesh handshake and push the verdict to
# Gatus on the Pi (ADR-0072; the ADR-0033 host-push pattern, tts-lane mold).
#
# The blind class this closes (2026-08-11/12, live): NetBird's signal backend degraded and
# every ESTABLISHED tunnel stayed green — Gatus saw nothing — while any peer needing a FRESH
# handshake (a restarted sidecar, a waking laptop) could not connect for 2h+. So each tick:
#   * `docker restart meshcanary-sidecar`  -> agent state gone, wt0 recreated: the next
#     connection MUST be brokered through signal (relay-only per ADR-0068 — still brokered;
#     the outage had relays 4/4 green, which is exactly why relays-up is not the property)
#   * wget Gatus /health from inside its netns, retrying up to 120 s -> the capability check.
#     A try counts only once the route to Gatus is the canary's OWN: until 2026-10-05 the
#     first try ran before the fresh agent had an interface and was answered through msa2's
#     established tunnel, so the canary had never tested a fresh one. The probe is
#     ./meshcanary-probe.nix, which has the measurement, and its branches are fired at build
#     (checks.meshcanary-probe-tests).
#   * the verdict pushes from the HOST's own established tunnel -> a red arrives as
#     success=false with an error string, not merely a missed heartbeat; msa2 itself losing
#     the mesh is caught by the tile's 16m dead-man (and by hosts_msa2).
# One flaky broker attempt never pages: 120 s of in-run retries, and the tile alerts only on
# consecutive failed ticks (failure-threshold in control/watchpi/gatus/config.yaml).
{ config, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent)
  probe = import ./meshcanary-probe.nix { docker = "docker"; inherit pi; };
in
{
  systemd.services.meshcanary-reporter = {
    description = "Bounce the meshcanary sidecar and push fresh-handshake health to Gatus (ADR-0072)";
    after = [ "network-online.target" "manamesh-pod-meshcanary.service" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.docker pkgs.curl pkgs.coreutils pkgs.gnused ];
    serviceConfig = {
      Type = "oneshot";
      # The broker wait below can legitimately run ~140 s; the oneshot default (90 s) would
      # kill the unit mid-probe and turn every slow-but-healthy handshake into a false red.
      TimeoutStartSec = "5min";
    };
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      # The restart IS the probe: a fresh agent must re-broker every connection via signal.
      ${probe}
      if [ -z "$err" ]; then ok=true; else ok=false; fi
      echo "meshcanary: ''${err:-fresh-handshake-ok}"
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's heartbeat
      # (the dead-man's-switch), so swallow curl errors and NEVER fail this unit.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/mesh_handshake-canary/external?success=$ok&error=$err" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.meshcanary-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
