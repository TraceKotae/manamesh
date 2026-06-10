# hosts/msa2/gitlab-mirror.nix — one-way monorepo mirror into in-house GitLab (ADR-0025).
#
# GitLab is a pure BUILD consumer (ADR-0020): it needs the monorepo source to run the
# custom-image pipelines (ADR-0017), but GitHub stays the only source of truth and the
# deploy path never touches GitLab. msa2 already holds the build-verified `deploy`
# checkout at /var/lib/manamesh/repo (deploy-pull, detached HEAD = the deployed SHA), so
# the mirror is just "push what is deployed": a 5-min timer pushes HEAD -> refs/heads/main
# over the mesh (srv_acc_gitlab grant). Failure mode is fail-safe by construction — a dead
# GitLab means no image builds, never a blocked deploy; the unit simply fails and retries.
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
      set -euo pipefail
      repo=/var/lib/manamesh/repo
      url=https://gitlab.manamesh.org/manamesh/manamesh.git
      # Lazy credential helper: git runs it and reads stdout, so the token stays out of
      # argv and the environment (only the secret PATH appears in the process list).
      helper='!f() { echo username=oauth2; echo "password=$(cat ${config.sops.secrets.gitlab_mirror_token.path})"; }; f'

      head=$(git -C "$repo" rev-parse HEAD)
      remote=$(git -C "$repo" -c credential.helper="$helper" ls-remote "$url" refs/heads/main | cut -f1)
      if [ "$head" = "$remote" ]; then
        echo "mirror up to date at $head"
        exit 0
      fi
      # deploy-pull owns this clone; we only read objects. A racing fetch can move HEAD
      # between rev-parse and push — harmless, the next tick converges. Plain push (no
      # force): the deploy lineage is FF-only, so a non-FF rejection means someone pushed
      # to the mirror directly — that SHOULD fail loudly (GitLab is not a source of truth).
      git -C "$repo" -c credential.helper="$helper" push "$url" HEAD:refs/heads/main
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
