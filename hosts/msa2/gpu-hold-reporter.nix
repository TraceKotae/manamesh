# hosts/msa2/gpu-hold-reporter.nix — push the discrete GPU's hold health to Gatus on the Pi
# (ADR-0083 §5; the ADR-0033 host-push pattern, the tts-lane-reporter twin).
#
# WHAT IT WATCHES. The card must go back to sleep when nothing is using it — that is the
# whole fan posture (ADR-0082 decision 3: BACO, ~5 s after the LAST handle closes). A
# consumer that leaks its handle keeps a 300 W card awake with nothing red anywhere, which
# is exactly the failure the estate cannot see for itself.
#
# ⭐ WHAT IT DELIBERATELY DOES NOT WATCH, AND WHY (Daniel, 2026-09-06). ADR-0083 §5 first
# said "continuous awake time" — and building it showed that would page on every long job:
# a transcription runs for hours and is LEGITIMATELY awake the whole time, so a threshold on
# awake time alone is a guaranteed nightly red. This estate has already paid for alarm
# fatigue once (216 ntfy messages in one night, [[gatus-dependency-flaps]]). So this alarm
# reds only on what it can PROVE, and the gap is named rather than papered over:
#
#   * `runtime_status=error`         — a wake FAILED (dgpu.md rule 3: the dock was unpowered).
#                                      Nothing recovers this but a reboot, so it is loud.
#   * awake, NOBODY holding it       — the card is `active` with no DRM client at all for
#                                      more than five minutes. BACO enters ~5 s after the
#                                      last close, so this means something keeps it awake
#                                      that is not a consumer — a stuck runtime-PM reference,
#                                      or a monitor reading amdgpu sysfs on a timer, which is
#                                      the precise regression this whole arc must not ship.
#   * the collector cannot be read   — a probe that could not look reports UNREAD, never fine.
#
#   ⚠ NOT COVERED, and this is the honest boundary: a consumer that holds its HIP context
#   open after its work is done looks identical to one still working. Telling them apart
#   needs `gpu_busy_percent`, and reading that takes a runtime-PM reference — poll it and you
#   keep the card awake yourself. The trap this arc exists to avoid, through a side door.
#   The residence rule's enforcement is therefore the consumer's own (ADR-0083 §2), and the
#   day a consumer proves untrustworthy is the day this gets re-opened with its job file.
#
# It reads hoststats' snapshot rather than the card: ADR-0083 §5 puts the card behind ONE
# reader on this estate, and that reader already gates every driver access on runtime_status.
# A second poller here would be the second thing able to wake it.
#
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2 — NOT
# redeclared here; sopsFile is single-value).
{ config, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent).

  # The check, as a script so every branch can be fired against a fixture rather than
  # against the card — there is no safe way to manufacture a failed wake on demand.
  checkPy = pkgs.writeText "gpu-hold-check.py" ''
    import json, os, sys, time

    SNAP = sys.argv[1] if len(sys.argv) > 1 else "/var/lib/hoststats/latest.json"
    # hoststats refreshes every ~5 s but rests when nobody is looking (its demand gate),
    # with a 120 s stale floor that runs it anyway. 15 min is well past that floor, so a
    # file older than this means the collector is not running at all.
    STALE_S = 900
    # BACO enters ~5 s after the last handle closes. Five minutes of `active` with no DRM
    # client is not a job finishing — it is something holding the card that is not a
    # consumer. Gatus needs two of these in a row before it pages (config.yaml), so the
    # condition has to survive ~10 minutes to reach anyone.
    NOBODY_S = 300

    def fail(msg):
        print(msg)
        raise SystemExit(0)

    try:
        with open(SNAP) as fh:
            snap = json.load(fh)
    except (OSError, ValueError) as exc:
        fail("hoststats-unread-%s" % type(exc).__name__)

    if not isinstance(snap, dict):
        fail("hoststats-not-an-object")

    age = None
    try:
        stamp = str(snap.get("collected_at") or "").replace("Z", "+00:00")
        age = int(time.time() - __import__("datetime").datetime.fromisoformat(stamp).timestamp())
    except (TypeError, ValueError):
        fail("hoststats-unstamped")
    if age > STALE_S:
        fail("hoststats-stale-%ds" % age)

    gpu = snap.get("gpu")
    if not isinstance(gpu, dict):
        # v6 declares this key. Its absence is a collector that lost it, not a quiet card.
        fail("no-gpu-block")

    state = gpu.get("state")
    if state == "error":
        fail("wake-error-see-dgpu-md-rules-3-4")
    if state == "unread":
        fail("gpu-unread")
    if state == "loaded":
        awake = gpu.get("awake_s") or 0
        if not gpu.get("holders") and awake > NOBODY_S:
            fail("awake-%dm-nobody-holding" % (awake // 60))
    print("")
  '';
in
{
  systemd.services.gpu-hold-reporter = {
    description = "Push the R9700's hold health to Gatus on the Pi (ADR-0083 §5)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      # ⭐ THE EXIT STATUS IS READ, NOT JUST THE OUTPUT. A checker that CRASHES prints
      # nothing on stdout, and `[ -z "$err" ]` would read that silence as "healthy" — a
      # green push from a broken watcher, which is the worst state this file can be in
      # (health-publisher.nix's rule: only the push is mandatory, everything it gathers is
      # best-effort AND guarded). Seeded once with a deliberate crash: it pushed red.
      if err="$(${pkgs.python3}/bin/python3 ${checkPy} 2>/dev/null)"; then
        if [ -z "$err" ]; then ok=true; else ok=false; fi
      else
        ok=false; err="checker-crashed"
      fi
      # Best-effort: a failed push (Pi unreachable) is itself caught by Gatus's heartbeat
      # (the dead-man's-switch), so swallow curl errors and NEVER fail this unit — a
      # reporter that goes `failed` would red hosts_msa2 for a network blip.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/hosts_msa2-gpu/external?success=$ok&error=$err" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.gpu-hold-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47
    # lesson, carried by every reporter on this box).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
