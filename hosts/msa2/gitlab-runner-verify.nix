# hosts/msa2/gitlab-runner-verify.nix — the RUNNER half of msa2 GitLab's read-side signals
# ([[gitlab-pod-lane]] PR 1b/3; the on-demand build-and-push canary it once stood beside
# retired 2026-09-03 with the build role — [[registry-machinery-retire]]).
#
# What proves that instance's function now, all read-side and free: `services_gitlab` (rails
# serves a page), `services_gitlab-registry` (an unauthenticated `/v2/` answering 401 — the
# registry stays live, unused), THIS unit, and the pipeline lane's real work (the recording
# dead-men, the publish jobs). This unit's job: the RUNNER's record is alive and reachable.
# Nothing else sees it — a runner that is deregistered, whose token was revoked, or that
# cannot reach the coordinator leaves the page-load and registry probes green while every job
# silently queues forever.
#
# Credential-light by construction: `POST /api/v4/runners/verify` takes the runner's OWN
# auth token — the `glrt-` tokens already sops-rendered onto this box for the pod —
# so this mints no new reach at all. `/projects/:id/runners` would be the richer read and
# is **403 to the Reporter cistats token** (measured 2026-08-13); Maintainer is the only
# way in, and this box already declines that trade next door (see gitlab-mirror-watch's
# header). The nixci arm of forgepi's health-publisher established the pattern.
#
# ⚠ WHAT IT DOES NOT PROVE, named rather than papered over: "registered and reachable" is
# not "picking up jobs". A wedged runner daemon whose record is healthy still verifies 200
# — that gap belongs to the canary, and the canary is summoned, so the gap is real between
# summons. It is also not a liveness heartbeat for the canary itself: an on-demand signal
# has no cadence to be late against.
#
# The failure path is the msa2 chain: exit 1 -> failed unit -> health-publisher's
# `N-failed-units` -> `hosts_msa2` -> ntfy + email. Unreachable is a clean SKIP, never a
# red (the #42 rule), and a fault must PERSIST across two ticks before it pages — GitLab
# answers oddly for a minute or two while the pod boots, and this is a rot detector, not an
# incident detector.
#
# ⚠ The verify response BODY echoes the token back (documented; measured shape
# `{id, token, token_expires_at}`) — so this unit reads the HTTP CODE ONLY, into
# /dev/null. Never `curl -s` the body into the journal here.
{ config, pkgs, ... }:
let
  # msa2 resolves mesh names natively (services.resolved + an unhardened netbird agent —
  # hosts/msa2/ci-stats.nix says the same and reads this instance the same way), so no
  # --resolve pin is needed for the in-house GitLab.
  gitlabUrl = "https://gitlab.manamesh.org";
  # The lanes the pod registers (build / pipeline / edgewalk, and nixci-gate since 2026-11-14 —
  # app/gitlab-runner's README is the lane map). Each is a separate runner record, so each is
  # separately losable; verifying only the build lane would leave the others blind.
  lanes = {
    build = "gitlab_runner_token";
    pipeline = "gitlab_pipeline_runner_token";
    edgewalk = "gitlab_edgewalk_runner_token";
    nixci-gate = "gitlab_nixci_gate_runner_token";
  };
  # The system_id `glrt-` tokens are verified against, written by the runner itself into
  # its writable config dir (bind-mounted to /etc/gitlab-runner; app/gitlab-runner/compose.yaml).
  systemIdFile = "/var/lib/gitlab-runner/config/.runner_system_id";
  checkLane = lane: secret: ''
    tok=$(cat ${config.sops.secrets.${secret}.path} 2>/dev/null) || tok=""
    if [ -z "$tok" ]; then
      echo "${lane}: token unreadable — skipping this tick"
    else
      # The body goes in on STDIN, never in argv: `--data-urlencode token=$tok` would put a
      # live runner credential in the process list for the length of the call (the
      # gitlab-mirror.nix lazy-helper rule, same principle). printf is a builtin, so the
      # token never becomes a process either.
      code=$(printf 'token=%s&system_id=%s' "$tok" "$sid" \
        | curl -s -o /dev/null -w '%{http_code}' -m 20 -X POST --data-binary @- \
          ${gitlabUrl}/api/v4/runners/verify) || code=000
      case "$code" in
        200)         echo "${lane}: registered and reachable (200)" ;;
        401|403|404) echo "${lane}: VERIFY REJECTED ($code)"; faults="$faults ${lane}:$code" ;;
        *)           echo "${lane}: gitlab answered $code — not a verdict, skipping this lane" ;;
      esac
    fi
  '';
in
{
  # Declared HERE as well as in services.nix — the nixci health-publisher lesson: never
  # read a secret another module declares. NixOS merges identical definitions.
  sops.secrets."gitlab_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;
  sops.secrets."gitlab_pipeline_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;
  sops.secrets."gitlab_edgewalk_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;
  sops.secrets."gitlab_nixci_gate_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;

  systemd.services.gitlab-runner-verify = {
    description = "Verify msa2's gitlab-runner lanes are registered and reachable ([[gitlab-pod-lane]])";
    after = [ "network-online.target" "netbird-mesh.service" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils ];
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "gitlab-runner-verify";
    };
    script = ''
      set -uo pipefail
      state="$STATE_DIRECTORY/faults"

      sid=$(cat ${systemIdFile} 2>/dev/null) || sid=""
      if [ -z "$sid" ]; then
        # Required for glrt- tokens; absent means the runner has not written its config dir
        # yet (fresh box, pod never started). Unknown is a skip, not a red.
        echo "no runner system_id at ${systemIdFile} — skipping this tick"
        exit 0
      fi

      faults=""
      ${builtins.concatStringsSep "\n" (builtins.attrValues (builtins.mapAttrs checkLane lanes))}

      # Drill seam (the FVW_TEST_* idea, as a file because a timer-run unit inherits no
      # environment): drop a fault string here and the next two ticks red for real —
      # unit -> health-publisher -> hosts_msa2 -> ntfy. Remove it and the next tick heals.
      # Only root can write /run, and the worst it can do is a deliberate false red.
      if [ -r /run/gitlab-runner-verify-drill ]; then
        faults=" DRILL:$(cat /run/gitlab-runner-verify-drill)"
        echo "DRILL FILE PRESENT — forcing faults:$faults"
      fi

      if [ -z "$faults" ]; then
        rm -f "$state"
        exit 0
      fi

      # Persist before paging: the same fault twice in a row is a fault, once is a boot.
      prev=$(cat "$state" 2>/dev/null || echo "")
      echo "$faults" > "$state"
      if [ "$prev" != "$faults" ]; then
        echo "runner verify fault ($faults) — first sight, tolerating one tick"
        exit 0
      fi
      echo "GITLAB RUNNER LANES FAILING VERIFY:$faults (twice in a row)" >&2
      echo "the token was revoked, the record deleted, or the lane deregistered — every build on that lane queues forever." >&2
      echo "check app/gitlab-runner/README.md's lane map, then the pod: docker logs gitlab-runner" >&2
      exit 1
    '';
  };

  systemd.timers.gitlab-runner-verify = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # OnActiveSec, NOT OnBootSec — the mold's #42 lesson: the first run must never land
      # inside the very switch that starts the timer.
      OnActiveSec = "5min";
      # One HTTP request a lane; 15 min is cheap and pages within ~30 (two ticks) of a real
      # deregistration, which is the right resolution for a rot detector beside an
      # on-demand canary.
      OnUnitActiveSec = "15min";
      RandomizedDelaySec = "2min";
    };
  };
}
