# hosts/msa2/gitlab-mirror.nix — one-way monorepo mirror into in-house GitLab (ADR-0025).
#
# GitLab is a pure BUILD consumer (ADR-0020): it needs the monorepo source to run the
# custom-image pipelines (ADR-0017), but GitHub stays the only source of truth and the
# deploy path never touches GitLab. msa2 already holds the build-verified `deploy`
# checkout at /var/lib/manamesh/repo (deploy-pull, detached HEAD = the deployed SHA), so
# the mirror is just "push what is deployed": a 5-min timer pushes HEAD -> refs/heads/main
# over the mesh (srv_acc_gitlab grant). Failure mode is fail-safe by construction — a dead
# GitLab means no image builds, never a blocked deploy: an unreachable GitLab is a clean
# skip-and-retry (the unit fails loudly ONLY on a non-FF/divergence push, never on reach).
{ config, pkgs, ... }:
{
  # Project access token (write_repository on manamesh/manamesh only; the bot user GitLab
  # auto-creates, NOT an admin identity). Minted + documented in app/gitlab/README.md.
  sops.secrets.gitlab_mirror_token.sopsFile = ../../app/gitlab/secrets.yaml;

  systemd.services.gitlab-mirror = {
    description = "Mirror the deployed monorepo to in-house GitLab (one-way, ADR-0025)";
    after = [ "network-online.target" "netbird-mesh.service" ];
    wants = [ "network-online.target" ];
    # Skip silently until deploy-pull has provisioned the clone (fresh host bootstrap).
    unitConfig.ConditionPathIsDirectory = "/var/lib/manamesh/repo/.git";
    path = [ pkgs.git ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      repo=/var/lib/manamesh/repo
      url=https://gitlab.manamesh.org/manamesh/manamesh.git
      # Lazy credential helper: git runs it and reads stdout, so the token stays out of
      # argv and the environment (only the secret PATH appears in the process list).
      helper='!f() { echo username=oauth2; echo "password=$(cat ${config.sops.secrets.gitlab_mirror_token.path})"; }; f'

      head=$(git -C "$repo" rev-parse HEAD)
      # GitLab is a build consumer, never a source of truth (ADR-0025). A tick that cannot
      # reach it — almost always because a deploy is restarting the gitlab pod right now —
      # must be a clean SKIP, never a unit failure: a unit that fails mid-activation surfaces
      # as switch-to-configuration status 4, and the #42 rollback then quarantines an
      # otherwise-healthy deploy. The OnActiveSec timer guard below only covers the FIRST
      # post-switch tick; a periodic 5-min tick landing inside a long pod restart still bit us
      # (2026-06-19, the gitlab 19.1.0 bump — the tick fired during the ~3-min image pull).
      # So: unreachable => exit 0 and converge next tick.
      if ! remote=$(git -C "$repo" -c credential.helper="$helper" ls-remote "$url" refs/heads/main | cut -f1); then
        echo "gitlab unreachable — skipping this mirror tick (retry in 5 min)"
        exit 0
      fi
      if [ "$head" = "$remote" ]; then
        echo "mirror up to date at $head"
        exit 0
      fi
      # deploy-pull owns this clone; we only read objects. A racing fetch can move HEAD
      # between rev-parse and push — harmless, the next tick converges. Plain push (no
      # force): the deploy lineage is FF-only, so a non-FF rejection means someone pushed to
      # the mirror directly and MUST fail loudly (GitLab is not a source of truth). Any OTHER
      # push failure (a transient drop as the pod cycles) is best-effort — skip + converge.
      if ! out=$(git -C "$repo" -c credential.helper="$helper" push "$url" HEAD:refs/heads/main 2>&1); then
        printf '%s\n' "$out" >&2
        if printf '%s' "$out" | grep -qiE 'reject|non-fast-forward|fetch first|stale info|cannot lock ref'; then
          echo "mirror push REJECTED — failing loudly (GitLab diverged from deploy)" >&2
          exit 1
        fi
        echo "gitlab unreachable during push — skipping this tick (retry in 5 min)"
        exit 0
      fi
      echo "mirrored $head -> main"
    '';
  };

  systemd.timers.gitlab-mirror = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # OnActiveSec (NOT OnBootSec): relative to timer START, so the first run can
      # never land inside the very switch that starts the timer. OnBootSec=3min was
      # already elapsed at activation -> the service fired MID-SWITCH, hit a GitLab
      # that the same switch was restarting (secrets.yaml changed -> pod
      # restartTriggers), failed -> switch status 4 -> the #42 activation-rollback
      # quarantined the whole deploy (2026-06-10). A failed mirror tick must only
      # ever mean "retry in 5 min", never a failed deploy.
      OnActiveSec = "2min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "30s";
    };
  };
}
