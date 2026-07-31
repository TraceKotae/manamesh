# hosts/msa2/nixcache.nix — the estate nix build + binary cache (ADR-0060).
#
# Two halves:
#   1. `nixcache-build` — a timer that pre-builds each fleet machine's flake closure on
#      msa2 (16C/32T vs the fleet's weak/thermally-limited silicon; the Surface kernel is
#      ~3 h on nixsurfer and ~20 min here). The `targets` attrset below is the whole
#      registry: ls-remote cheap-gate (the deploy-pull idiom), clean checkout at the exact
#      branch tip — same rev ⇒ same drv hashes ⇒ the consumer's own build becomes pure
#      substitution — then `nix build --out-link` under roots/, which doubles as the GC
#      root (`nix.gc` in ci-runner.nix prunes superseded paths on its Mon 02:30 cadence).
#   2. `harmonia` — serves msa2's /nix/store over the mesh with on-the-fly narinfo
#      signing (socket-activated upstream unit, hardened + DynamicUser; the sign key
#      arrives via LoadCredential so the root-owned sops path just works). Whatever msa2
#      has built or substituted IS the cache — no push step, no second copy.
#
# Invariants (ADR-0060 — keep these true):
#   * NEVER a dependency: every consumer keeps a complete standalone build path; cache
#     unreachable ⇒ it builds locally exactly as before (5 s connect-timeout fall-through).
#   * NEVER a gate: Renovate automerge, the deploy train and the laptops' login consent
#     neither wait for nor know about this builder. Best-effort accelerator, full stop.
#   * Fleet-machines-only ACL (srv_acc_nixcache): flake eval copies SOURCE TREES into the
#     store, so harmonia can serve the private repos' contents to anyone who reaches
#     :5000 — never grant friend devices.
#   * One writer/signer: msa2. A second producer is the moment to reconsider attic.
#
# Backup: EXEMPT, deliberately (onboarding §10) — /var/lib/nixcache holds only git
# clones of GitHub repos + rebuildable roots/state; a loss rebuilds itself on the next
# timer tick. Nothing here is a Kopia source.
#
# Resource containment: root `nix build` operates on the local store directly (no
# nix-daemon detour — the deploy-pull precedent), so the compilers land in THIS unit's
# cgroup and the CPUWeight/IOSchedulingClass/MemoryHigh caps below actually bind; pods
# (weight 100) always win contention. Verified at rollout via systemd-cgtop (ADR-0060);
# if a nix change ever routes builds via the daemon, move the caps to nix-daemon.service.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.nixcache;
  root = "/var/lib/nixcache";

  # The build-target registry (the games-control allowlist shape): one entry per fleet
  # machine msa2 pre-builds. Adding one = an entry here + its read-only deploy key in
  # secrets/hosts/msa2-nixcache.yaml (+ sops.secrets below) — docs/runbook-nixcache.md
  # has the recipe. repo URLs MUST be ssh over :443 (ssh.github.com) — the router only
  # allows single-port outbound 443/3478 (ADR-0004), port-22 git is unreachable.
  # GitHub's host keys are already pinned system-wide by modules/deploy-pull.nix.
  targets = {
    nixsurfer = {
      repo = "ssh://git@ssh.github.com:443/TraceKotae/nixsurfer.git";
      branch = "main";
      attr = "nixosConfigurations.nixsurfer.config.system.build.toplevel";
      keyFile = config.sops.secrets.nixcache_key_nixsurfer.path;
    };
    # The 2nd proving lane (2026-07-31): nixsurfer = manual-consent machinery, nixci =
    # UNATTENDED (its self-update switches every 10 min off its repo's main). Stock
    # kernel, so its closure is mostly upstream-cached — the wins are instant
    # self-updates + manamesh flake-checks substituting from this warm store.
    nixci = {
      repo = "ssh://git@ssh.github.com:443/TraceKotae/nixci.git";
      branch = "main";
      attr = "nixosConfigurations.nixci.config.system.build.toplevel";
      keyFile = config.sops.secrets.nixcache_key_nixci.path;
    };
  };

  # Per-target build block: cheap ls-remote gate -> 6h same-rev retry backoff (a
  # genuinely broken upstream must not recompile every tick) -> clean detach checkout at
  # the exact tip (clean tree ⇒ self.rev is set ⇒ configurationRevision and every drv
  # hash match the consumer's own clean clone) -> build + record. Each target runs in a
  # subshell: one failing target never blocks the rest, and the unit always exits 0
  # (transient-failure lesson, gitlab-mirror #47) — a persistent build failure shows in
  # this journal and surfaces on the consumer as plain local-build fallback.
  buildTarget = name: t: ''
    (
      name=${lib.escapeShellArg name}
      url=${lib.escapeShellArg t.repo}
      branch=${lib.escapeShellArg t.branch}
      attr=${lib.escapeShellArg t.attr}
      export GIT_SSH_COMMAND="ssh -i ${t.keyFile} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes"
      src="$ROOT/src/$name"

      if [ ! -d "$src/.git" ]; then
        log "$name: first run — cloning $url"
        rm -rf "$src"
        git clone --branch "$branch" --single-branch "$url" "$src" \
          || { log "$name: clone failed (deploy key present? repo reachable?)"; exit 0; }
      fi
      git config --global --add safe.directory "$src" 2>/dev/null || true
      git -C "$src" remote set-url origin "$url"

      remote_sha=$(git -C "$src" ls-remote origin "refs/heads/$branch" | cut -f1)
      [ -n "$remote_sha" ] || { log "$name: ls-remote failed (offline?)"; exit 0; }

      built=$(cat "$ROOT/state/$name.rev" 2>/dev/null || echo "")
      [ "$remote_sha" = "$built" ] && exit 0   # up to date — the common quiet tick

      # Same-rev retry backoff: don't re-attempt a failing rev more than every 6 h.
      attempt=$(cat "$ROOT/state/$name.attempt" 2>/dev/null || echo "")
      att_rev=''${attempt%% *}; att_ts=''${attempt##* }
      if [ "$remote_sha" = "$att_rev" ] && [ $(( $(date +%s) - ''${att_ts:-0} )) -lt 21600 ]; then
        log "$name: $remote_sha failed recently — backing off (retry after 6h)"
        exit 0
      fi

      git -C "$src" fetch --force origin "$branch" || { log "$name: fetch failed"; exit 0; }
      git -C "$src" checkout --force --detach "$remote_sha" || { log "$name: checkout failed"; exit 0; }

      log "$name: building $remote_sha ($attr)"
      echo "$remote_sha $(date +%s)" > "$ROOT/state/$name.attempt"
      if ${pkgs.nix}/bin/nix build "$src#$attr" --out-link "$ROOT/roots/$name"; then
        echo "$remote_sha" > "$ROOT/state/$name.rev"
        rm -f "$ROOT/state/$name.attempt"
        log "$name: built + rooted $(readlink -f "$ROOT/roots/$name")"
      else
        log "$name: BUILD FAILED for $remote_sha — consumers fall back to local builds; retry in 6h"
      fi
    )
  '';
in
{
  options.manamesh.nixcache.enable = lib.mkEnableOption ''
    the estate nix build + binary cache (ADR-0060): msa2 pre-builds the fleet closures
    in `targets` and harmonia serves the store, signed, on :5000 (wt0-only)
  '';

  config = lib.mkIf cfg.enable {
    # Secrets (secrets/hosts/msa2-nixcache.yaml; .sops.yaml scopes it msa2+admin, NOT the
    # Pi): the narinfo signing key + one read-only deploy key per external target repo.
    sops.secrets.nixcache_signing_key.sopsFile = ../../secrets/hosts/msa2-nixcache.yaml;
    sops.secrets.nixcache_key_nixsurfer.sopsFile = ../../secrets/hosts/msa2-nixcache.yaml;
    sops.secrets.nixcache_key_nixci.sopsFile = ../../secrets/hosts/msa2-nixcache.yaml;

    # The cache server. Binds [::]:5000 (module default) on ALL interfaces — deliberately
    # NOT the wt0 IP, so the unit never races netbird-mesh at boot; the interface-scoped
    # firewall below is the boundary (the games-control/kopia/nfs idiom), and the mesh
    # policy (srv_acc_nixcache_tcp) names exactly who may connect. priority 30 beats
    # cache.nixos.org's 40 (lower wins), so consumers try the mesh first and generic
    # upstream paths msa2 already holds also arrive at mesh speed instead of WAN.
    services.harmonia.cache = {
      enable = true;
      signKeyPaths = [ config.sops.secrets.nixcache_signing_key.path ];
      settings.priority = 30;
    };
    networking.firewall.interfaces.wt0.allowedTCPPorts = [ 5000 ];

    systemd.tmpfiles.rules = [ "d ${root} 0755 root root - -" ];

    systemd.services.nixcache-build = {
      description = "nixcache — pre-build fleet closures for the binary cache (ADR-0060)";
      # Never let a switch kill a running kernel build mid-tick; changes to this unit
      # take effect on the next timer run (the deploy-pull precedent).
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.git pkgs.openssh pkgs.nix pkgs.coreutils ];
      environment.HOME = "/root";
      serviceConfig = {
        Type = "oneshot";
        TimeoutStartSec = "infinity"; # a cold Surface-kernel build must never be timer-killed
        # Polite-batch caps — pods (default CPUWeight 100) always win. See the header
        # note: root builds run in THIS cgroup, which is what makes these effective.
        CPUWeight = 20;
        IOSchedulingClass = "idle";
        MemoryHigh = "32G";
        MemoryMax = "48G";
      };
      script = ''
        set -uo pipefail
        ROOT=${root}
        mkdir -p "$ROOT/src" "$ROOT/roots" "$ROOT/state"
        log() { echo "[nixcache-build] $*"; }
        ${lib.concatStrings (lib.mapAttrsToList buildTarget targets)}
        log "tick done"
      '';
    };

    systemd.timers.nixcache-build = {
      description = "nixcache build cadence (ADR-0060)";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        # :07/:22/:37/:52 inside the estate's 06–23 UTC active window — off the deploy
        # :00/5 grid and the train's :15/:45 merge ticks; clear of backups (03:05–03:55)
        # and nix.gc (Mon 02:30). Renovate's Friday-evening merges are built within ≤15
        # min, hours before any login. Persistent catch-up (and any early boot-time fire,
        # the #47 risk class) is SAFE here: every failure path exits 0 and nothing
        # activates — worst case is a wasted tick that the next one repeats.
        OnCalendar = "06..23:07/15:00 UTC";
        Persistent = true;
        AccuracySec = "1s";
      };
    };
  };
}
