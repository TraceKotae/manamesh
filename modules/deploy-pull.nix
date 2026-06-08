# modules/deploy-pull.nix — the host side of the GitOps loop (ADR-0008/0018).
#
# Every host PULLS the build-verified `deploy` branch from the EXTERNAL remote
# (GitHub) and `nixos-rebuild switch`es to it on a cadence — no inbound, no
# runner→host push. `deploy` is only ever fast-forwarded by CI after `nix flake
# check` passes (.github/workflows/flake-check.yml), so a host only ever deploys a
# build-verified commit. GitLab is deliberately NOT the source — a GitLab outage
# must never block deploying its own fix (no circular dependency).
#
# Transport: SSH-over-443 to ssh.github.com. The router only allows single-port
# outbound 443/3478 (ADR-0004), so port-22 git is unreachable; GitHub's 443 SSH
# endpoint rides the allowed 443 rule. Auth = the host's read-only deploy key
# (per-host, sops; ADR-0009).
#
# Safety in layers (recovery backstop = physical/USB console — accepted, fork C):
#   * ls-remote gate  — an idle tick is one cheap `git ls-remote`; no fetch / eval /
#                       build / switch while `deploy` is unchanged.
#   * atomic switch   — a commit that fails to eval/build aborts the switch with the
#                       running generation untouched (inherent to nixos-rebuild). The
#                       sha is quarantined so the loop doesn't rebuild it every tick.
#   * health-check + auto-rollback — after a switch, probe liveness; on failure revert
#                       to the prior generation via switch-to-configuration (needs no
#                       network) and quarantine the sha. This is the ONLY remote
#                       recovery if a deploy breaks the mesh (microseg blocks LAN-SSH),
#                       so it is on by default, not optional.
#   * per-host splay  — hosts switch at staggered offsets, so a build-passing-but-
#                       runtime-broken deploy never takes all three down at once.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.deployPull;
in {
  options.manamesh.deployPull = {
    enable = lib.mkEnableOption "the GitOps deploy-branch pull loop (ADR-0018)";

    repoUrl = lib.mkOption {
      type = lib.types.str;
      default = "ssh://git@ssh.github.com:443/TraceKotae/manamesh.git";
      description = "SSH-over-443 URL of the external remote holding the deploy branch.";
    };

    branch = lib.mkOption {
      type = lib.types.str;
      default = "deploy";
      description = "Branch the hosts converge on (CI fast-forwards it after nix flake check).";
    };

    workDir = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/manamesh";
      description = "Root holding the checkout (./repo) and loop state (./state), kept separate so the git tree stays clean for nix.";
    };

    deployKeyFile = lib.mkOption {
      type = lib.types.str;
      default = config.sops.secrets.github_deploy_key.path;
      description = "Path to the host's read-only GitHub deploy private key (sops; ADR-0009).";
    };

    onCalendar = lib.mkOption {
      type = lib.types.str;
      default = "06..23:00/5:00 UTC";
      description = "systemd OnCalendar cadence — every 5 min, 06:00–23:55 UTC (quiet 00:00–06:00, ADR-0018).";
    };

    splaySeconds = lib.mkOption {
      type = lib.types.int;
      default = 0;
      description = "Per-host fixed offset before switching, so the three hosts don't converge simultaneously.";
    };

    healthCheckCommand = lib.mkOption {
      type = lib.types.lines;
      default = ''
        systemctl is-active --quiet sshd.service
        systemctl is-active --quiet netbird-mesh.service
      '';
      description = "Shell run after a switch; non-zero exit ⇒ unhealthy ⇒ auto-rollback. Default: sshd + the mesh client are active.";
    };

    extraHealthChecks = lib.mkOption {
      type = lib.types.lines;
      default = "";
      description = ''
        Per-host health assertions appended to healthCheckCommand — e.g. ZFS `tank`
        import on nas/kopia, the NFS automount on msa2. Run under `set -e` with the
        base checks, so ANY non-zero line ⇒ unhealthy ⇒ auto-rollback. This is what
        makes a storage-breaking deploy (e.g. a kernel/ZFS bump) self-heal.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    # The loop needs the host's read-only deploy key (ADR-0009), decrypted at
    # activation by the host's own SSH→age key — same pattern as the netbird key.
    # NOTE: the key must be present in secrets/hosts/<host>.yaml before this host is
    # (hand-)deployed, or activation fails (sops can't find the key). On a host that
    # is already pulling, a missing key just fails the switch atomically + quarantines.
    sops.secrets.github_deploy_key = {
      sopsFile = ../secrets/hosts/${config.networking.hostName}-deploy.yaml;
    };

    # Pin GitHub's SSH host keys (from `gh api meta`) instead of TOFU — covers the
    # default host and the 443 endpoint we actually dial. StrictHostKeyChecking=yes
    # then has an authoritative match, so a swapped key fails closed.
    programs.ssh.knownHosts = {
      github-ed25519 = {
        hostNames = [ "github.com" "ssh.github.com" "[ssh.github.com]:443" ];
        publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl";
      };
      github-ecdsa = {
        hostNames = [ "github.com" "ssh.github.com" "[ssh.github.com]:443" ];
        publicKey = "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEmKSENjQEezOmxkZMy7opKgwFB9nkt5YRrYMjNuG5N87uRgg6CLrbo5wAdT/y6v0mKV0U2w0WZ2YB/++Tpockg=";
      };
      github-rsa = {
        hostNames = [ "github.com" "ssh.github.com" "[ssh.github.com]:443" ];
        publicKey = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQCj7ndNxQowgcQnjshcLrqPEiiphnt+VTTvDP6mHBL9j1aNUkY4Ue1gvwnGLVlOhGeYrnZaMgRK6+PKCUXaDbC7qtbW8gIkhL7aGCsOr/C56SJMy/BCZfxd1nWzAOxSDPgVsmerOBYfNqltV9/hWCqBywINIR+5dIg6JTJ72pcEpEjcYgXkE2YEFXV1JHnsKgbLWNlhScqb2UmyRkQyytRLtL+38TGxkxCflmO+5Z8CSSNY7GidjMIZ7Q4zMjA2n1nGrlTDkzwDCsw+wqFPGQA179cnfGWOWRVruj16z6XyvxvjJwbz0wQZ75XK5tKSb7FNyeIEs4TT4jk+S4dhPeAUC5y+bDYirYgM4GC7uEnztnZyaVWQ7B381AK4Qdrwt51ZqExKbQpTUNn+EjqoTwvqNj4kqx5QUCI0ThS/YkOxJCXmPUWZbhjpCg56i+2aB6CmK2JGhn57K5mj0MNdBXA4/WnwH6XoPWJzK5Nyu2zB3nAZp+S5hpQs+p1vN1/wsjk=";
      };
    };

    systemd.services.manamesh-deploy-pull = {
      description = "manamesh GitOps pull: converge on the deploy branch (ADR-0018)";
      # CRITICAL: never let a switch restart THIS unit mid-run. A deploy that changes
      # the deploy-pull unit itself (e.g. a nixpkgs bump changing its package refs, or
      # an edit to this module) would otherwise have switch-to-configuration kill the
      # in-progress pull — BEFORE its health-check/rollback — leaving the host switched
      # but unvalidated. The timer starts a fresh instance each tick, so unit changes
      # still take effect on the next run.
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      path = with pkgs; [ git openssh nix nixos-rebuild config.systemd.package coreutils ];
      environment = {
        HOME = "/root";
        GIT_SSH_COMMAND = "ssh -i ${cfg.deployKeyFile} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes";
      };
      serviceConfig = {
        Type = "oneshot";
        # Build can be long on a fresh host; don't let the timer kill a real rebuild.
        TimeoutStartSec = "infinity";
      };
      script = ''
        set -uo pipefail
        ROOT=${cfg.workDir}
        REPO="$ROOT/repo"
        STATE="$ROOT/state"
        BRANCH=${cfg.branch}
        HOST=${config.networking.hostName}
        mkdir -p "$STATE"
        log() { echo "[deploy-pull] $*"; }

        # --- clone on first run (REPO holds ONLY the git tree; STATE is a sibling) ---
        if [ ! -d "$REPO/.git" ]; then
          log "first run: cloning $BRANCH from ${cfg.repoUrl}"
          rm -rf "$REPO"
          if ! git clone --branch "$BRANCH" --single-branch ${cfg.repoUrl} "$REPO"; then
            log "clone failed (does $BRANCH exist yet? is the deploy key present?)"; exit 1
          fi
        fi
        git config --global --add safe.directory "$REPO" 2>/dev/null || true
        git -C "$REPO" remote set-url origin ${cfg.repoUrl}

        # --- cheap ls-remote gate: nothing else runs while deploy is unchanged ---
        remote_sha=$(git -C "$REPO" ls-remote origin "refs/heads/$BRANCH" | cut -f1)
        [ -n "$remote_sha" ] || { log "ls-remote failed"; exit 1; }
        applied=$(cat "$STATE/applied" 2>/dev/null || echo "")
        quarantined=$(cat "$STATE/quarantined" 2>/dev/null || echo "")
        if [ "$remote_sha" = "$applied" ]; then exit 0; fi
        if [ "$remote_sha" = "$quarantined" ]; then log "skip quarantined $remote_sha"; exit 0; fi
        log "deploy moved -> $remote_sha (was ''${applied:-none})"

        # --- per-host splay so the three don't switch at the same instant ---
        ${lib.optionalString (cfg.splaySeconds > 0) "sleep ${toString cfg.splaySeconds}"}

        # --- fetch + check out the exact commit (clean tree; STATE lives outside) ---
        git -C "$REPO" fetch --force origin "$BRANCH" || { log "fetch failed"; exit 1; }
        git -C "$REPO" checkout --force --detach "$remote_sha" || { log "checkout failed"; exit 1; }

        # --- the generation we roll back to if the new one is unhealthy ---
        old_gen=$(readlink -f /nix/var/nix/profiles/system)

        # --- build + switch. ATOMIC: a failed build/eval keeps old_gen running. ---
        if ! nixos-rebuild switch --flake "$REPO#$HOST"; then
          log "nixos-rebuild failed for $remote_sha — staying on $old_gen; quarantining"
          echo "$remote_sha" > "$STATE/quarantined"; exit 1
        fi

        # --- health-check with retries (let services settle) ---
        healthy=0
        for _ in 1 2 3 4 5; do
          # set -e so EVERY assertion counts (not just the last line's exit), and the
          # per-host storage gates (extraHealthChecks) are part of the verdict.
          if ( set -e
               ${cfg.healthCheckCommand}
               ${cfg.extraHealthChecks}
             ) >/dev/null 2>&1; then healthy=1; break; fi
          sleep 10
        done

        if [ "$healthy" = 1 ]; then
          echo "$remote_sha" > "$STATE/applied"; rm -f "$STATE/quarantined"
          log "switched to $remote_sha and healthy"
        else
          log "UNHEALTHY after $remote_sha — rolling back to $old_gen"
          nix-env -p /nix/var/nix/profiles/system --set "$old_gen"
          "$old_gen/bin/switch-to-configuration" switch || log "rollback switch-to-configuration returned nonzero"
          echo "$remote_sha" > "$STATE/quarantined"; exit 1
        fi
      '';
    };

    systemd.timers.manamesh-deploy-pull = {
      description = "manamesh GitOps pull cadence (ADR-0018)";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = cfg.onCalendar;
        Persistent = true; # catch a missed window (host was off) on next boot
        AccuracySec = "1s";
      };
    };
  };
}
