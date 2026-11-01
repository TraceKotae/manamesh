# hosts/msa2/tts-lane-reporter.nix — push tts-portal lane health to Gatus on the Pi (ADR-0043
# wedged-lane compensator; the ADR-0033 host-push pattern, mirroring health-publisher.nix).
#
# The tts portal runs ONE serial lane (ADR-0043): a single job wedged in 'processing' blocks every
# job behind it, and — being S2S (no DNS, so no Gatus PULL probe) — the pod has no other health
# signal. So msa2 reads the portal's SQLite queue directly (host NVMe path, WAL allows the
# concurrent read) and POSTs success|false to Gatus's `services_tts-lane` external-endpoint every
# ~5 min.
#
# THE VERDICT MOVED OUT OF THIS FILE on 2026-09-12 ([[tts-card-lane]], ADR-0085 §7). It was
# nine lines of inline python against one constant — `THRESHOLD = 2700`, "processing for more
# than 45 minutes is wedged" — and the card engine broke that assumption twice over: it renders
# at ~1x realtime, so a 45-minute audiobook takes 45 minutes while working; and the card is taken
# one job at a time in arrival order ([[gpu-job-queue]]), so a render can legitimately wait hours
# behind a transcribe. Raising the constant only moves the lie, so the engine's own progress file
# is the evidence now and the wall clock keeps the cases it still fits. That is too many branches
# to leave untested and unfireable, so it lives in ./tts-lane-check with a unittest suite
# (flake.nix's checks.tts-lane-check-tests — the gpu-hold-check mold) and every verdict is fired
# against a fixture.
#
# "alert me, I cancel" (ADR-0043): v1 only NOTIFIES — cancel = restart the pod, whose
# reap-on-startup then requeues/fails the stuck job (the portal has no cancel API yet). Reuses
# GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2 — NOT redeclared here;
# sopsFile is single-value).
{ config, lib, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent).

  # Both paths are spelled HERE rather than inside the checker (the gpu-hold-reporter mold): the
  # checker is a pure verdict over two files, which is what makes it testable against fixtures.
  # The queue DB and the card engine's progress file, host-side — the same tree the pod binds
  # (app/tts/compose.yaml, tmpfiles in hosts/msa2/services.nix).
  db = "/var/lib/tts/db/tts.db";
  stateFile = "/var/lib/tts/state/engine.json";
  # Where the checker keeps the last card job's numbers past the pod's nightly restart, which
  # empties the engine's own copy. This unit's StateDirectory below.
  cardJobFile = "/var/lib/tts-lane-reporter/card-job.json";

  # WHO HOLDS THE CARD, for the one wait that is healthy however long it lasts (ADR-0088): a speech
  # job behind imagegen's session. The checker is handed hoststats' snapshot (which relays the
  # queue's tickets — ADR-0083 §5's one reader), the session consumer's ticket name and its backstop
  # in seconds, all from hosts/msa2/dgpu.nix's ONE declaration — the supervisor enforces the same
  # number. A host with no session consumer passes nothing, and every long wait reds as before.
  dgpu = config.manamesh.gpu.dgpu;
  sessionArgs = lib.optionalString (dgpu != null && dgpu.session != null)
    " /var/lib/hoststats/latest.json ${dgpu.session.who} ${toString (dgpu.session.maxHours * 3600)}";

  tts-lane-check = pkgs.runCommand "tts-lane-check"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./tts-lane-check}/tts_lane_check.py $out/bin/tts-lane-check
      wrapProgram $out/bin/tts-lane-check \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';
in
{
  systemd.services.tts-lane-reporter = {
    description = "Push tts-portal lane health to Gatus on the Pi (ADR-0043 wedged-lane alarm)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "tts-lane-reporter";
    };
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      # ⭐ THE EXIT STATUS IS READ, NOT JUST THE OUTPUT — the gpu-hold-reporter rule, which
      # this file did NOT have until 2026-09-12: a checker that crashes prints nothing on
      # stdout and `[ -z "$err" ]` read that silence as healthy. A green push from a broken
      # watcher is the worst state this file can be in, and it was reachable for the whole
      # life of the inline version.
      if err="$(${tts-lane-check}/bin/tts-lane-check ${db} ${stateFile} ${cardJobFile}${sessionArgs} 2>/dev/null)"; then
        if [ -z "$err" ]; then ok=true; else ok=false; fi
      else
        ok=false; err="checker-crashed"
      fi
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's heartbeat
      # (the dead-man's-switch), so swallow curl errors and NEVER fail this unit.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/services_tts-lane/external?success=$ok&error=$err" \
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
