# hosts/msa2/nixcache.nix — the estate nix build + binary cache (ADR-0060).
#
# Two halves:
#   1. `nixcache-build` — a timer that pre-builds each fleet machine's flake closure on
#      msa2 (16C/32T vs the fleet's weak/thermally-limited silicon; the Surface kernel is
#      ~3 h on nixsurfer and ~20 min here). The `targets` attrset below is the whole
#      registry: ls-remote cheap-gate (the deploy-pull idiom), clean checkout at the exact
#      branch tip — same rev ⇒ same drv hashes ⇒ the consumer's own build becomes pure
#      substitution — then `nix build --out-link` under roots/, which doubles as the GC
#      root (`nix.gc` in configuration.nix prunes superseded paths on its Mon 02:30 cadence).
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
  # machine msa2 pre-builds. Adding one = an entry here + its read-only credential in
  # sops (+ sops.secrets below) — docs/runbook-nixcache.md has the recipe. Two auth
  # shapes: GITHUB-hosted repos (`keyFile`) MUST be ssh over :443 (ssh.github.com) —
  # the router only allows single-port outbound 443/3478 (ADR-0004), port-22 git is
  # unreachable; host keys pinned by THIS file (see programs.ssh.knownHosts below —
  # they used to live in modules/deploy-pull.nix and moved here when the deploy loop
  # left GitHub, ADR-0070). Repos on
  # msa2's OWN GitLab (`tokenUserFile` + `tokenFile`) ride https over the mesh with a
  # read-only project deploy token — the gitlab-mirror.nix credential-helper idiom.
  targets = {
    nixsurfer = {
      repo = "ssh://git@ssh.github.com:443/TraceKotae/nixsurfer.git";
      branch = "main";
      attr = "nixosConfigurations.nixsurfer.config.system.build.toplevel";
      keyFile = config.sops.secrets.nixcache_key_nixsurfer.path;
    };
    # The 2nd proving lane (2026-07-31): nixsurfer = manual-consent machinery, nixci =
    # UNATTENDED (its self-update switches every 15 min off its repo's main). Stock
    # kernel, so its closure is mostly upstream-cached — the wins are instant
    # self-updates + manamesh flake-checks substituting from this warm store.
    # Origin flipped 2026-08-08 (ADR-0070 §4, forge-nixci-repo): the CI box gates every
    # OTHER architecture repo, so msa2 hosts AND gates its config — and this prebuild
    # target follows the origin. Token pair: read_repository, no expiry, minted on
    # manamesh/nixci (app/gitlab/README.md's DB-side table).
    nixci = {
      repo = "https://gitlab.manamesh.org/manamesh/nixci.git";
      branch = "main";
      attr = "nixosConfigurations.nixci.config.system.build.toplevel";
      tokenUserFile = config.sops.secrets.nixcache_token_nixci_user.path;
      tokenFile = config.sops.secrets.nixcache_token_nixci.path;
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
      ${
        if t ? keyFile then ''
          export GIT_SSH_COMMAND="ssh -i ${t.keyFile} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes"
          auth=()
        '' else ''
          # https + read-only deploy token (the gitlab-mirror.nix lazy-helper idiom):
          # git runs the helper and reads stdout, so the token stays out of argv and
          # the environment — only the secret PATHS appear in the process list. The
          # single quotes are the point: git expands $(cat …) lazily, not this shell.
          helper='!f() { echo "username=$(cat ${t.tokenUserFile})"; echo "password=$(cat ${t.tokenFile})"; }; f'
          auth=(-c credential.helper="$helper")
        ''
      }
      src="$ROOT/src/$name"

      if [ ! -d "$src/.git" ]; then
        log "$name: first run — cloning $url"
        rm -rf "$src"
        git "''${auth[@]}" clone --branch "$branch" --single-branch "$url" "$src" \
          || { log "$name: clone failed (credential present? repo reachable?)"; exit 0; }
      fi
      git config --global --add safe.directory "$src" 2>/dev/null || true
      git -C "$src" remote set-url origin "$url"

      remote_sha=$(git "''${auth[@]}" -C "$src" ls-remote origin "refs/heads/$branch" | cut -f1)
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

      git "''${auth[@]}" -C "$src" fetch --force origin "$branch" || { log "$name: fetch failed"; exit 0; }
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
    # GitHub's SSH host keys, pinned instead of TOFU so StrictHostKeyChecking=yes has an
    # authoritative match and a swapped key fails closed.
    #
    # These lived in modules/deploy-pull.nix until the ADR-0070 cutover, which deleted
    # them along with the deploy loop's SSH transport — and broke THIS unit, because the
    # `nixsurfer` target still dials ssh.github.com by design (§9: the estate stops
    # HOSTING on GitHub, it never stops CONSUMING it, and the two device repos stay).
    # Found the same day by `nixcache-build` failing "No ED25519 host key is known for
    # [ssh.github.com]:443", which reddened hosts/msa2 on Gatus.
    #
    # The lesson, and why they live here now: a pin belongs to the consumer that dials
    # the host, not to whichever module happened to need it first. This is the last
    # GitHub-SSH consumer on the estate — when `nixsurfer` stops being pre-built, this
    # block goes with it and nothing else has to be checked.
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

    # Secrets (secrets/hosts/msa2-nixcache.yaml + its -nixci sibling; .sops.yaml scopes
    # both msa2+admin, NOT the Pi): the narinfo signing key + one read-only credential
    # per external target repo — GitHub deploy key or GitLab deploy-token pair.
    sops.secrets.nixcache_signing_key.sopsFile = ../../secrets/hosts/msa2-nixcache.yaml;
    sops.secrets.nixcache_key_nixsurfer.sopsFile = ../../secrets/hosts/msa2-nixcache.yaml;
    sops.secrets.nixcache_token_nixci_user.sopsFile = ../../secrets/hosts/msa2-nixcache-nixci.yaml;
    sops.secrets.nixcache_token_nixci.sopsFile = ../../secrets/hosts/msa2-nixcache-nixci.yaml;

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
