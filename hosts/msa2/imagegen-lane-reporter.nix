# hosts/msa2/imagegen-lane-reporter.nix — push imagegen's session health to Gatus on the Pi
# (ADR-0088 §5; the ADR-0033 host-push pattern, the tts-lane-reporter mold).
#
# imagegen is the one card consumer that HOLDS the card while a person works, and the estate's hold
# alarm cannot tell an abandoned session from a working one: any open DRM fd is a holder
# (hosts/msa2/gpu-hold-reporter.nix names that gap as the consumer's own). This row is the
# consumer's own answer. msa2 reads the state file the pod's supervisor rewrites on every change and
# on a 30 s heartbeat (host NVMe path, the tree the pod binds), asks hoststats' relay of the card
# queue whether it agrees, and POSTs success|false to Gatus's `services_imagegen-lane`
# external-endpoint every ~5 min. What it reds on, each fired against a fixture in
# ./imagegen-lane-check (flake.nix's checks.imagegen-lane-check-tests): a supervisor that stopped
# writing, a session past its own backstop, a published clock that passed with nothing ended, a
# ticket and a session that disagree, a session the ENGINE ended (refused, crashed), a self-test
# that drew two pictures for one seed — which never clears by the clock — and the Nextcloud ring
# (./imagegen-nextcloud-ring.nix, ADR-0094) failing for 20 min, deferred for two hours, or silent.
#
# The backstop and the ticket name come from hosts/msa2/dgpu.nix's ONE declaration
# (manamesh.gpu.dgpu.session) — the supervisor enforces the same number, tts-lane-check reads it too.
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2).
{ config, lib, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent).
  session = config.manamesh.gpu.dgpu.session;

  # Spelled HERE rather than inside the checker (the gpu-hold-reporter mold): the checker is a pure
  # verdict over two files, which is what makes it testable against fixtures.
  stateFile = "/var/lib/imagegen/state/session.json";
  snapshot = "/var/lib/hoststats/latest.json";
  ringState = config.manamesh.imagegen.nextcloudRing.stateFile; # declared once, by the ring itself

  imagegen-lane-check = pkgs.runCommand "imagegen-lane-check"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./imagegen-lane-check}/imagegen_lane_check.py $out/bin/imagegen-lane-check
      wrapProgram $out/bin/imagegen-lane-check \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';
in
{
  systemd.services.imagegen-lane-reporter = {
    description = "Push imagegen's session health to Gatus on the Pi (ADR-0088 session alarm)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      # The exit status is read, not just the output (the gpu-hold-reporter rule): a checker that
      # crashes prints nothing, and silence must never push green.
      if err="$(${imagegen-lane-check}/bin/imagegen-lane-check ${stateFile} ${snapshot} ${session.who} ${toString (session.maxHours * 3600)} ${ringState} 2>/dev/null)"; then
        if [ -z "$err" ]; then ok=true; else ok=false; fi
      else
        ok=false; err="checker-crashed"
      fi
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's heartbeat
      # (the dead-man's-switch), so swallow curl errors and NEVER fail this unit.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/services_imagegen-lane/external?success=$ok&error=$err" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.imagegen-lane-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
