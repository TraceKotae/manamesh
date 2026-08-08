# hosts/msa2/forge-mirror.nix — SOAK TRANSPORT into the forge (forge-manamesh-gate).
#
# TEMPORARY MACHINERY, removed at the cutover (forge-manamesh-cutover): while
# .github/workflows/flake-check.yml remains the authority, this sibling of
# gitlab-mirror.nix pushes the deployed monorepo HEAD to forge.manamesh.org's
# `architecture/manamesh`, where ci/forge-gate.yml runs the ported six-job gate on
# the same SHA — the parallel soak ADR-0070 requires before any host repoints.
# Post-cutover the forge IS origin: deployed-HEAD lags merged-HEAD there, so this
# unit's push would go non-FF and fail loudly by its own divergence rule — its
# deletion is part of the cutover diff by design, and its token (`msa2-soak-mirror`,
# project access token, expires 2026-10-01) dies with it.
#
# Semantics inherited from gitlab-mirror.nix (its header holds the full reasoning):
# unreachable forge = clean skip-and-retry (a dead forge must never quarantine a
# deploy — the #42/#47 lessons); non-FF rejection = loud failure (during the soak,
# forge main tracks deployed GitHub main EXACTLY; divergence means someone pushed to
# the forge directly and the soak's verdict comparison is void until reconciled).
{ config, pkgs, ... }:
{
  # Project access token, write_repository on architecture/manamesh only —
  # authenticates as the project bot, not a person. Minted 2026-08-08 (task Log).
  sops.secrets.forge_mirror_token.sopsFile = ../../secrets/hosts/msa2-forge-mirror.yaml;

  systemd.services.forge-mirror = {
    description = "Mirror the deployed monorepo to the forge (soak transport, forge-manamesh-gate)";
    after = [ "network-online.target" "netbird-mesh.service" ];
    wants = [ "network-online.target" ];
    unitConfig.ConditionPathIsDirectory = "/var/lib/manamesh/repo/.git";
    path = [ pkgs.git ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      repo=/var/lib/manamesh/repo
      url=https://forge.manamesh.org/architecture/manamesh.git
      helper='!f() { echo username=oauth2; echo "password=$(cat ${config.sops.secrets.forge_mirror_token.path})"; }; f'

      head=$(git -C "$repo" rev-parse HEAD)
      if ! remote=$(git -C "$repo" -c credential.helper="$helper" ls-remote "$url" refs/heads/main | cut -f1); then
        echo "forge unreachable — skipping this mirror tick (retry in 5 min)"
        exit 0
      fi
      if [ "$head" = "$remote" ]; then
        echo "mirror up to date at $head"
        exit 0
      fi
      if ! out=$(git -C "$repo" -c credential.helper="$helper" push "$url" HEAD:refs/heads/main 2>&1); then
        printf '%s\n' "$out" >&2
        if printf '%s' "$out" | grep -qiE 'reject|non-fast-forward|fetch first|stale info|cannot lock ref'; then
          echo "mirror push REJECTED — failing loudly (forge main diverged from deployed HEAD)" >&2
          exit 1
        fi
        echo "forge unreachable during push — skipping this tick (retry in 5 min)"
        exit 0
      fi
      echo "mirrored $head -> forge main"
    '';
  };

  systemd.timers.forge-mirror = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # OnActiveSec, never OnBootSec — the first tick must not land inside the very
      # switch that starts the timer (the gitlab-mirror #47 lesson, same shape).
      OnActiveSec = "2min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "30s";
    };
  };
}
