# hosts/msa2/gitlab-mirror-watch.nix — the mirror's health signal (ADR-0070 §8).
#
# ADR-0025's push unit lived here and did two jobs: it MOVED the source (deployed HEAD ->
# manamesh/manamesh) and, by failing loudly when the push was rejected, it was the estate's
# only signal that mirroring had stopped. GitLab-native push-mirroring takes the first job.
# This unit keeps the second — because a dead mirror does not break a deploy, it silently
# stops the image-build and pin-bot pipelines (ADR-0017/0031) and starves obsidianai's infra
# profile (ADR-0034), and nothing else on the estate would notice.
#
# Why the watcher lives HERE and not as a Gatus check (measured 2026-08-09): the forge's
# remote-mirror status (`GET /projects/1/remote_mirrors` -> update_status/last_error) needs
# **Maintainer** — Reporter+read_api and Reporter+api both return 401, Maintainer+read_api
# returns 200 — and a Maintainer+read_api token on that project also reads every project
# CI/CD variable back in PLAINTEXT (verified: RENOVATE_TOKEN and RENOVATE_GITHUB_COM_TOKEN).
# Gatus runs on the rpi5 control node, the outside observer that holds read-only Reporter
# reach by design (ADR-0033); handing it a credential that can mint forge writes inverts
# that. So the check runs on msa2, which already holds deploy-grade secrets, and reports
# through the path the old unit already used: a failed systemd unit -> health-publisher's
# `N-failed-units` -> the `hosts_msa2` Gatus external endpoint -> ntfy + email.
#
# What it checks: the forge's `main` (the only protected branch, so the only thing the
# mirror pushes) against the same ref on the target. Equal = healthy. Divergent = the
# mirror has not landed the merge, whatever the reason — a broken URL, a revoked token, a
# mirror that was never re-enabled after a failure. Direction is deliberately NOT inferred:
# the target being ahead means someone pushed to the mirror directly, which is just as wrong.
#
# Two pairs since 2026-10-28, each judged on its own and the unit failed if either is stale:
# manamesh, and architecture/estate-lib — the code the repos share, whose copy on msa2's GitLab
# nixci and forgepi build from (ADR-0096's amendment; the forge's remote-mirror id 4 writes it).
# Both sides of that pair are public, so it is read with no credential at all. The update press
# refuses to merge while the repos would lock different commits of it; this unit is what says
# a broken mirror between presses.
{ config, pkgs, ... }:
{
  # Read credential for the TARGET side. `gitlab_mirror_token` is the `monorepo-mirror`
  # project access token on manamesh/manamesh — the same credential the FORGE now pushes the
  # mirror with (it is embedded in remote-mirror id 3 there), which is why it kept its
  # `write_repository` scope rather than being downgraded: it is still a push token, this
  # unit just happens to only read with it. Rotating it therefore has two consumers, noted in
  # app/gitlab/README.md. The FORGE side reuses deploy-pull's own read-only deploy token
  # (hosts/msa2/configuration.nix), so this unit mints no new reach at all.
  sops.secrets.gitlab_mirror_token.sopsFile = ../../app/gitlab/secrets.yaml;

  systemd.services.gitlab-mirror-watch = {
    description = "Watch that the forge's push-mirrors reach manamesh/manamesh and architecture/estate-lib (ADR-0070 §8, ADR-0096)";
    after = [ "network-online.target" "netbird-mesh.service" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.git pkgs.coreutils ];
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "gitlab-mirror-watch";
    };
    script = ''
      set -uo pipefail
      # A mirror push fires within seconds of the merge, but the tick that catches the gap
      # must not page for it. Tolerate one full window before failing: divergence is only
      # a fault once it PERSISTS across the same forge sha.
      tolerance=1200   # 20 min

      # Lazy credential helpers: git runs them and reads stdout, so no token reaches argv
      # or the environment (only the secret PATH appears in the process list).
      forge_helper='!f() { echo "username=$(cat ${config.sops.secrets.forge_deploy_token_user.path})"; echo "password=$(cat ${config.sops.secrets.forge_deploy_token.path})"; }; f'
      target_helper='!f() { echo username=oauth2; echo "password=$(cat ${config.sops.secrets.gitlab_mirror_token.path})"; }; f'

      # watch LABEL FORGE-URL FORGE-HELPER TARGET-URL TARGET-HELPER STATE — one pair; 1 = stale.
      # An empty helper resets git's list: a public repo is read with no credential at all.
      watch() {
        local label="$1" forge_url="$2" forge_helper="$3" target_url="$4" target_helper="$5" state="$6"
        local forge target now seen since age
        # Unreachable is a clean SKIP, never a unit failure — the same rule the push unit
        # learned the hard way (#42, 2026-06-10/2026-06-19): a tick landing inside a pod
        # restart must mean "retry next tick", not a red unit and certainly not a quarantined
        # deploy. Only a PERSISTENT divergence is a fault worth paging for.
        if ! forge=$(git -c credential.helper="$forge_helper" ls-remote "$forge_url" refs/heads/main | cut -f1) || [ -z "$forge" ]; then
          echo "$label: forge unreachable — skipping this tick"
          return 0
        fi
        if ! target=$(git -c credential.helper="$target_helper" ls-remote "$target_url" refs/heads/main | cut -f1) || [ -z "$target" ]; then
          echo "$label: gitlab unreachable — skipping this tick"
          return 0
        fi

        if [ "$forge" = "$target" ]; then
          rm -f "$state"
          echo "$label: mirror in sync at $forge"
          return 0
        fi

        # The clock is keyed on the TARGET sha, not the forge's — and that distinction is the
        # whole correctness of this unit. Keying on the forge sha looks equivalent and is not:
        # every new merge would reset the timer, so a mirror that died on a day with merges
        # closer together than the tolerance would NEVER page. Keyed on the target, the timer
        # only resets when the mirror actually moves something, which is the definition of
        # alive — a mirror that is merely chasing a fast-moving main stays healthy, and one
        # that has stopped writing gets exactly one window of grace no matter how busy main is.
        now=$(date +%s)
        seen=""
        since=0
        [ -r "$state" ] && read -r seen since < "$state"
        if [ "$seen" != "$target" ]; then
          printf '%s %s\n' "$target" "$now" > "$state"
          echo "$label: mirror behind (forge $forge, target $target) — target moved or first seen, tolerating"
          return 0
        fi

        age=$(( now - since ))
        if [ "$age" -lt "$tolerance" ]; then
          echo "$label: mirror behind for ''${age}s (tolerance ''${tolerance}s) — still inside the push window"
          return 0
        fi
        echo "MIRROR STALE: $label main=$target has been behind forge main=$forge for ''${age}s" >&2
        return 1
      }

      # Each pair is judged whatever the other said: a call errexit cannot end.
      stale=""
      watch manamesh/manamesh https://forge.manamesh.org/architecture/manamesh.git "$forge_helper" \
        https://gitlab.manamesh.org/manamesh/manamesh.git "$target_helper" \
        "$STATE_DIRECTORY/behind" || stale="$stale manamesh/manamesh"
      watch architecture/estate-lib https://forge.manamesh.org/architecture/estate-lib.git "" \
        https://gitlab.manamesh.org/architecture/estate-lib.git "" \
        "$STATE_DIRECTORY/behind-estate-lib" || stale="$stale architecture/estate-lib"
      if [ -n "$stale" ]; then
        echo "stale:$stale — check the forge's remote mirror of each: Settings -> Repository -> Mirroring repositories" >&2
        exit 1
      fi
    '';
  };

  systemd.timers.gitlab-mirror-watch = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # OnActiveSec (NOT OnBootSec), inherited verbatim from the push unit and for the same
      # reason: it is relative to timer START, so the first run can never land inside the
      # very switch that starts the timer. OnBootSec was already elapsed at activation, the
      # service fired MID-SWITCH, and the #42 activation-rollback quarantined a healthy
      # deploy (2026-06-10). A watcher that fails mid-switch would do exactly the same.
      OnActiveSec = "2min";
      # 10 min, not the push unit's 5: this observes, it no longer moves anything, and the
      # 20-min tolerance means a real stall still fails on the third tick at the latest.
      OnUnitActiveSec = "10min";
      RandomizedDelaySec = "60s";
    };
  };
}
