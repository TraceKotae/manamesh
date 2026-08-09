# modules/deploy-pull.nix — the host side of the GitOps loop (ADR-0008/0018).
#
# Every host PULLS the build-verified `deploy` branch from the EXTERNAL remote
# (GitHub) and `nixos-rebuild switch`es to it on a cadence — no inbound, no
# runner→host push. `deploy` is only ever fast-forwarded by CI after `nix flake
# check` passes (.github/workflows/flake-check.yml), so a host only ever deploys a
# build-verified commit. GitLab is deliberately NOT the source — a GitLab outage
# must never block deploying its own fix (no circular dependency).
#
# Transport is chosen by `repoUrl`'s SCHEME — the estate is mid-cutover to its own
# forge (ADR-0070, [[forge-manamesh-cutover]]) and both must work at once:
#
#   * https:// — a mesh peer (forge.manamesh.org) over plain :443, authenticated by a
#     per-host read-only GitLab **deploy token** pair. TLS verifies the estate wildcard.
#     The mesh becomes load-bearing for deploys here; host-level breakage still
#     self-heals, because quarantine and rollback are local and need no network.
#   * ssh://  — the legacy GitHub path. SSH-over-443 to ssh.github.com, because the
#     router only allows single-port outbound 443/3478 (ADR-0004) so port-22 git is
#     unreachable. Auth = the host's read-only deploy key (per-host, sops; ADR-0009).
#     SSH-over-443 was only ever that router workaround; to a mesh peer it disappears.
#
# The https branch exists so kopia can flip first (least blast radius) while msa2 and
# nas stay on GitHub. When the last host flips, the ssh branch and its pinned host keys
# are deleted outright — this is a migration seam, not a permanent choice.
#
# Safety in layers (recovery backstop = physical/USB console — accepted, fork C):
#   * ls-remote gate  — an idle tick is one cheap `git ls-remote`; no fetch / eval /
#                       build / switch while `deploy` is unchanged.
#   * atomic build    — the toplevel is built BEFORE any activation, so a commit that
#                       fails to eval/build changes nothing: the running generation is
#                       untouched. The sha is quarantined so the loop doesn't rebuild it
#                       every tick.
#   * image pre-pull  — the new closure's pod images are pulled BEFORE any activation
#                       (no unit timeout over the pull), so a big digest bump can't eat
#                       the pod's 5-min compose-up window and self-quarantine a good
#                       deploy (kokoro 5.4 GB, #527). Best-effort: a failed pull falls
#                       through to today's pull-at-start behavior.
#   * activation rollback — a commit that BUILDS but fails to ACTIVATE (`nixos-rebuild
#                       switch` nonzero: a unit refused to start — e.g. a pod's `compose
#                       up`, twice on 2026-06-09 — or an ADR-0021 critical-component
#                       refusal) is NOT atomic: switch-to-configuration has already moved
#                       the profile and partially activated, tearing the old units down.
#                       Roll back to the prior generation (the same mechanism as the
#                       health-check below), THEN quarantine — the old pod is restored in
#                       seconds instead of the host stranded on the broken generation
#                       until a fix-SHA lands (~20 min of Nextcloud downtime, twice).
#   * health-check + auto-rollback — after a LIVE switch, probe liveness; on failure
#                       revert to the prior generation via switch-to-configuration (needs
#                       no network) and quarantine the sha. This is the ONLY remote
#                       recovery if a deploy breaks the mesh (microseg blocks LAN-SSH),
#                       so it is on by default, not optional. NB: covers LIVE switches
#                       only — a reboot-STAGED change (kernel/dbus, ADR-0021) has no
#                       pre-activation check, and a post-reboot rollback is a no-op
#                       (old_gen == the booted bad gen). A bad BOOT is console-recovery
#                       until systemd-boot boot-counting lands (req. for Increment 2).
#   * per-host splay  — hosts switch at staggered offsets, so a build-passing-but-
#                       runtime-broken deploy never takes all three down at once.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.deployPull;

  # Transport is derived from the URL scheme, never configured twice
  # ([[forge-manamesh-cutover]], 2026-08-09). https => GitLab deploy token over :443;
  # anything else => the legacy SSH-over-443 key. One knob (`repoUrl`) decides both
  # which remote is dialled and how, so the two can never disagree — and the assertion
  # below makes "https without a token" a build error rather than a 3 a.m. clone failure.
  # The SSH half is deliberately still here: kopia flips first and msa2/nas keep the old
  # transport until PR B, so both must be expressible at once. PR B deletes this branch.
  isHttps = lib.hasPrefix "https://" cfg.repoUrl;

  # The switch + health-check + rollback run HERE, in a transient systemd unit
  # (systemd-run), DETACHED from manamesh-deploy-pull.service. A deploy that changes
  # the deploy-pull unit itself (a nixpkgs bump changing its package refs, or an edit
  # to this module) makes switch-to-configuration restart deploy-pull — which, if the
  # rebuild ran inside that service, would kill it BEFORE its health-check/rollback,
  # leaving the host switched-but-unvalidated. A transient unit isn't part of the
  # NixOS config, so the switch never touches it: the rebuild + verdict always finish.
  applyScript = pkgs.writeShellScript "manamesh-deploy-apply" ''
    set -uo pipefail
    export PATH=/run/current-system/sw/bin:$PATH HOME=/root
    REPO="$1"; HOST="$2"; TARGET="$3"; STATE="$4"
    log() { echo "[deploy-apply] $*"; }

    # Push the final verdict (applied / staged / QUARANTINED) whatever path exits (ADR-0033).
    trap '${reportScript} "$STATE" "$TARGET"' EXIT

    old_gen=$(readlink -f /nix/var/nix/profiles/system)

    # Build the new toplevel first (cached after CI) so we can tell whether this change
    # needs a reboot WITHOUT activating it. ATOMIC: a failed build never applies.
    new=$(${pkgs.nix}/bin/nix build --no-link --print-out-paths \
            "$REPO#nixosConfigurations.$HOST.config.system.build.toplevel" 2>/dev/null) || true
    if [ -z "$new" ]; then
      log "build failed for $TARGET — staying on $old_gen; quarantining"
      echo "$TARGET" > "$STATE/quarantined"; exit 1
    fi

    # Pre-pull the new closure's pod images BEFORE any activation (the staged path
    # included — a staged generation's pods pull at boot inside the same window).
    # `compose up` otherwise pulls during pod start, inside the pod unit's
    # TimeoutStartSec=300 — a >~4 GB image (kokoro 5.4 GB, #527) can't finish in time,
    # so a perfectly good digest bump failed activation and was rolled back +
    # quarantined. Here the pull runs with no unit timeout over it (this transient
    # unit is TimeoutStartSec=infinity). Best-effort BY DESIGN: any failure just falls
    # through to the pull-at-start status quo, so a registry outage can't block a
    # deploy that doesn't need that image. Auth: each pod unit's own DOCKER_CONFIG
    # (the mesh-registry deploy token on pipeline-built images — hosts/msa2/
    # services.nix), read from the rendered unit so this stays host-agnostic.
    # Image refs are always literal `tag@sha256:` (pin-bot/Renovate edit them by
    # regex), so grepping compose.yaml is sound. No-op on podless hosts (nas/kopia:
    # glob matches nothing; kopia has no docker at all).
    if command -v docker >/dev/null 2>&1; then
      for unit in "$new"/etc/systemd/system/manamesh-pod-*.service; do
        [ -e "$unit" ] || continue
        compose_file=$(sed -n 's/^ExecStart=.* -f \([^ ]*\) up .*/\1/p' "$unit" | head -1)
        [ -n "$compose_file" ] && [ -e "$compose_file" ] || continue
        cfgdir=$(sed -n 's/^Environment="\?DOCKER_CONFIG=\([^"]*\)"\?$/\1/p' "$unit" | head -1)
        ( [ -n "$cfgdir" ] && export DOCKER_CONFIG="$cfgdir"
          grep -E '^[[:space:]]*image:' "$compose_file" | awk '{print $2}' | sort -u \
          | while read -r img; do
              docker image inspect "$img" >/dev/null 2>&1 && continue
              log "pre-pull: fetching $img (for $(basename "$unit"))"
              timeout 1800 docker pull -q "$img" \
                || log "pre-pull: FAILED $img — continuing; pod start will retry the pull"
            done )
      done
    fi

    # Reboot-required? kernel/initrd/kernel-modules differ from the booted system. NB:
    # a bare dbus-implementation flip is NOT in this triad — it's caught transitively via
    # the kernel bump that accompanies it in practice (25.11→26.05); a dbus-only swap
    # falls through to the live switch below, hits the status-4 refusal, and is safely
    # quarantined (stalled, not bricked). kernel-modules is mildly over-conservative — a
    # pure modulePackages change on an unchanged kernel is live-switchable but we force a
    # reboot for it (an ABI mismatch is nastier than a wasted reboot). ADR-0021.
    # If so, STAGE with `boot` (no live activation → no dbus/critical-component
    # false-fail) and stop — the change activates on the next orchestrated reboot, and
    # the loop finalizes once booted into it. No auto-reboot here (Increment 1).
    reboot_required=0
    for c in kernel initrd kernel-modules; do
      [ "$(readlink -f /run/booted-system/$c 2>/dev/null)" != "$(readlink -f "$new/$c" 2>/dev/null)" ] && reboot_required=1
    done
    if [ "$reboot_required" = 1 ]; then
      if ! ${pkgs.nixos-rebuild}/bin/nixos-rebuild boot --flake "$REPO#$HOST"; then
        log "nixos-rebuild boot failed for $TARGET — staying on $old_gen; quarantining"
        echo "$TARGET" > "$STATE/quarantined"; exit 1
      fi
      echo "$TARGET" > "$STATE/staged"; echo "$new" > "$STATE/staged_top"
      # First-staged marker (ADR-0021 Increment A): staged/staged_top are rewritten on
      # every RESTAGE (a newer sha carrying the same pending kernel), which would reset
      # any mtime-based age — this file records when the reboot DEBT began and survives
      # restages. Cleared by the reporter after the debt resolves (finalize, or a later
      # live-switchable sha that removes the kernel diff).
      [ -e "$STATE/staged_since" ] || date +%s > "$STATE/staged_since"
      log "reboot-required change STAGED ($TARGET) — an orchestrated reboot activates it (ADR-0021)"
      exit 0
    fi

    # Live-switchable: activate now. NOT atomic on failure: the toplevel already built
    # above, so a nonzero exit here means ACTIVATION failed — switch-to-configuration has
    # already moved the profile + /run/current-system and torn down/changed units (a pod
    # unit whose `compose up` refuses lands exactly here, with the OLD pod already down).
    # Quarantine alone would strand the host LIVE on the broken generation until a fix-SHA
    # arrives, while the profile names a generation that never validated — so roll back
    # first (the health-check mechanism below). For the ADR-0021 critical-component
    # (dbus) refusal class the rollback's own switch-to-configuration may refuse again —
    # logged best-effort; state ends no worse than the old stall, with the profile
    # truthfully back on the prior generation either way.
    if ! ${pkgs.nixos-rebuild}/bin/nixos-rebuild switch --flake "$REPO#$HOST"; then
      log "ACTIVATION failed for $TARGET — rolling back to $old_gen, then quarantining"
      ${pkgs.nix}/bin/nix-env -p /nix/var/nix/profiles/system --set "$old_gen"
      "$old_gen/bin/switch-to-configuration" switch || log "rollback returned nonzero"
      echo "$TARGET" > "$STATE/quarantined"; exit 1
    fi

    # Health-check with retries. `set -e` so EVERY assertion counts (incl. the
    # per-host storage gates), not just the last line's exit.
    healthy=0
    for _ in 1 2 3 4 5; do
      if ( set -e
           ${cfg.healthCheckCommand}
           ${cfg.extraHealthChecks}
         ) >/dev/null 2>&1; then healthy=1; break; fi
      sleep 10
    done

    if [ "$healthy" = 1 ]; then
      echo "$TARGET" > "$STATE/applied"; rm -f "$STATE/quarantined" "$STATE/staged" "$STATE/staged_top"
      log "switched to $TARGET and healthy"
    else
      # NB: on a post-reboot FINALIZE pass, old_gen was captured from the already-booted
      # staged generation (`boot` made it the profile), so this reverts a bad USERLAND
      # switch but NOT the booted kernel — a bad boot is console recovery (ADR-0021).
      log "UNHEALTHY after $TARGET — rolling back to $old_gen"
      ${pkgs.nix}/bin/nix-env -p /nix/var/nix/profiles/system --set "$old_gen"
      "$old_gen/bin/switch-to-configuration" switch || log "rollback returned nonzero"
      echo "$TARGET" > "$STATE/quarantined"; exit 1
    fi
  '';

  # Best-effort verdict push (ADR-0033 push pattern, the health-publisher shape): reads the
  # state files and POSTs converged/staged as success, quarantined as failure — the state that
  # was previously invisible off-host. Called from every pull-tick early-exit AND (via trap)
  # from every apply verdict, so `deploy_<host>` goes red within ~2 ticks of a quarantine, and
  # its dead-man heartbeat (7h, spanning the calendar-quiet 00:00–06:00 UTC window) trips if
  # the loop itself dies. Never fails the caller; curl errors are swallowed — a missed push is
  # itself caught by the heartbeat. Empty (a no-op script) unless reportToGatus is enabled.
  reportScript = pkgs.writeShellScript "manamesh-deploy-report" (lib.optionalString cfg.reportToGatus ''
    STATE="$1"; TARGET="$2"
    tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path} 2>/dev/null)" || exit 0
    q=$(cat "$STATE/quarantined" 2>/dev/null || echo "")
    s=$(cat "$STATE/staged" 2>/dev/null || echo "")
    a=$(cat "$STATE/applied" 2>/dev/null || echo "")
    ok=true; err=""
    if [ -n "$q" ]; then
      ok=false; err="quarantined-''${q:0:8}-see-journalctl-u-manamesh-deploy-apply"
    elif [ -n "$s" ] && [ "$s" = "$TARGET" ]; then
      ok=true   # ADR-0021: staged awaiting an orchestrated reboot — deliberate, not a failure
    elif [ "$a" = "$TARGET" ]; then
      ok=true
    else
      ok=false; err="state-mismatch-applied-''${a:0:8}-target-''${TARGET:0:8}"
    fi
    ${pkgs.curl}/bin/curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
      "http://100.94.131.135:8080/api/v1/endpoints/deploy_${config.networking.hostName}/external?success=''${ok}&error=''${err}" \
      >/dev/null 2>&1 || true

    # Reboot-debt signal (ADR-0021 Increment A): deploy_<host> stays green while staged
    # (staged IS healthy — deliberate), so the pending reboot needs its OWN aging signal.
    # Pushed to reboot_<host> only WHILE debt exists (green <24h, red + age once overdue)
    # plus one resolving green when the debt ends (post-reboot finalize, or a later sha
    # that removed the kernel diff and live-switched). No heartbeat on the endpoint:
    # no-debt = no push = stale green, by design (rounds are rare t2 events).
    since=$(cat "$STATE/staged_since" 2>/dev/null || echo "")
    if [ -n "$s" ] && [ -z "$since" ]; then
      # legacy/hand-cleared marker while staged: start the clock now so debt never hides
      date +%s > "$STATE/staged_since"; since=$(cat "$STATE/staged_since")
    fi
    if [ -n "$s" ] && [ -n "$since" ]; then
      age=$(( $(date +%s) - since ))
      rok=true; rerr=""
      if [ "$age" -ge 86400 ]; then
        rok=false; rerr="staged-$((age/3600))h-reboot-overdue-see-runbook-reboot-round"
      fi
      ${pkgs.curl}/bin/curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://100.94.131.135:8080/api/v1/endpoints/reboot_${config.networking.hostName}/external?success=''${rok}&error=''${rerr}" \
        >/dev/null 2>&1 || true
    elif [ -z "$s" ] && [ -n "$since" ]; then
      rm -f "$STATE/staged_since"
      ${pkgs.curl}/bin/curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://100.94.131.135:8080/api/v1/endpoints/reboot_${config.networking.hostName}/external?success=true&error=" \
        >/dev/null 2>&1 || true
    fi
  '');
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
      description = "Path to the host's read-only GitHub deploy private key (sops; ADR-0009). SSH transport only — unused when repoUrl is https.";
    };

    deployTokenUserFile = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = ''
        HTTPS transport only (ADR-0070): path to the file holding the GitLab **deploy
        token username**. Deploy tokens are a user/token pair — unlike a PAT, `oauth2`
        will not do — so both halves are secrets and both are sops-rendered.
      '';
    };

    deployTokenFile = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = ''
        HTTPS transport only (ADR-0070): path to the file holding the read-only GitLab
        deploy token (`read_repository`). Read through a lazy credential helper, so the
        value stays out of argv and the environment — only this path is ever visible in
        the process list (the `hosts/msa2/gitlab-mirror.nix` pattern).
      '';
    };

    onCalendar = lib.mkOption {
      type = lib.types.str;
      default = "00..02,06..23:00/5:00 UTC";
      description = "systemd OnCalendar cadence — every 5 min, 06:00–23:55 + 00:00–02:55 UTC (ADR-0056 am. #8: the train's night window needs landings until ~02:30; quiet hours are now 03:00–06:00, still clear of the kopia backup window 03:05–03:55 and the nightly WAN blips).";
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

    reportToGatus = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = ''
        Push the loop's verdict to Gatus on the Pi (external endpoint `deploy_<host>`,
        ADR-0033 push pattern): success while converged on the deploy tip (or
        ADR-0021-staged awaiting a reboot), failure the moment a sha is QUARANTINED.
        Off by default: the host must be a recipient of secrets/gatus-push.yaml
        (msa2 + nas + kopia today — re-key before enabling on a new host, see .sops.yaml).
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    # The loop needs the host's read-only deploy key (ADR-0009), decrypted at
    # activation by the host's own SSH→age key — same pattern as the netbird key.
    # NOTE: the key must be present in secrets/hosts/<host>.yaml before this host is
    # (hand-)deployed, or activation fails (sops can't find the key). On a host that
    # is already pulling, a missing key just fails the switch atomically + quarantines.
    # Fail the BUILD, not the 5-min tick: an https repoUrl without both halves of the
    # deploy token would clone-fail on the host at activation, where the blast radius is
    # a quarantined generation instead of a nix error on the workstation.
    assertions = [
      {
        assertion = isHttps -> (cfg.deployTokenFile != null && cfg.deployTokenUserFile != null);
        message = ''
          manamesh.deployPull.repoUrl is https (${cfg.repoUrl}) but deployTokenFile
          and/or deployTokenUserFile is unset. The HTTPS transport authenticates with a
          GitLab deploy token pair — set both, or use an ssh:// URL.
        '';
      }
    ];

    # SSH transport only. Under https the key is not merely unused — declaring it would
    # keep a dead GitHub credential rendered on a host that no longer talks to GitHub.
    sops.secrets.github_deploy_key = lib.mkIf (!isHttps) {
      sopsFile = ../secrets/hosts/${config.networking.hostName}-deploy.yaml;
    };

    # Verdict-push credential (only when reporting): the shared Gatus push token — the same
    # secret the host health-publishers use (mkDefault so their declaration wins where both
    # exist). The host must be a recipient of secrets/gatus-push.yaml or activation fails.
    sops.secrets.GATUS_PUSH_TOKEN = lib.mkIf cfg.reportToGatus {
      sopsFile = lib.mkDefault ../secrets/gatus-push.yaml;
    };

    # Pin GitHub's SSH host keys (from `gh api meta`) instead of TOFU — covers the
    # default host and the 443 endpoint we actually dial. StrictHostKeyChecking=yes
    # then has an authoritative match, so a swapped key fails closed.
    #
    # The https transport needs none of this: TLS verifies forge.manamesh.org against
    # the estate wildcard, so the trust anchor is the CA chain rather than three pinned
    # host keys. Retires entirely with the SSH branch in PR B.
    programs.ssh.knownHosts = lib.mkIf (!isHttps) {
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
      } // (if isHttps then {
        # Lazy credential helper, delivered through GIT_CONFIG_* rather than
        # `git -c ...` because this script makes five separate git calls (clone,
        # remote set-url, ls-remote, fetch, checkout) and every one of them needs it.
        # git reads the helper's stdout, so the token never enters argv or the
        # environment — only the two secret PATHS do (gitlab-mirror.nix's pattern).
        GIT_CONFIG_COUNT = "1";
        GIT_CONFIG_KEY_0 = "credential.helper";
        GIT_CONFIG_VALUE_0 =
          "!f() { echo \"username=$(cat ${cfg.deployTokenUserFile})\"; echo \"password=$(cat ${cfg.deployTokenFile})\"; }; f";
      } else {
        GIT_SSH_COMMAND = "ssh -i ${cfg.deployKeyFile} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes";
      });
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
        staged=$(cat "$STATE/staged" 2>/dev/null || echo "")
        if [ "$remote_sha" = "$applied" ]; then ${reportScript} "$STATE" "$remote_sha"; exit 0; fi
        if [ "$remote_sha" = "$quarantined" ]; then
          log "skip quarantined $remote_sha"
          ${reportScript} "$STATE" "$remote_sha"   # keep deploy_<host> red until the quarantine is cleared
          exit 0
        fi
        if [ "$remote_sha" = "$staged" ]; then
          # Staged via `boot` (ADR-0021), pending reboot. Finalize only once we've
          # actually rebooted into it; else keep waiting for the orchestrated reboot.
          if [ "$(readlink -f /run/booted-system)" != "$(cat "$STATE/staged_top" 2>/dev/null)" ]; then
            log "staged $remote_sha awaiting orchestrated reboot (ADR-0021)"
            ${reportScript} "$STATE" "$remote_sha"
            exit 0
          fi
          log "rebooted into staged $remote_sha — finalizing"
        fi
        log "deploy moved -> $remote_sha (was ''${applied:-none})"

        # --- per-host splay so the three don't switch at the same instant ---
        ${lib.optionalString (cfg.splaySeconds > 0) "sleep ${toString cfg.splaySeconds}"}

        # --- fetch + check out the exact commit (clean tree; STATE lives outside) ---
        git -C "$REPO" fetch --force origin "$BRANCH" || { log "fetch failed"; exit 1; }
        git -C "$REPO" checkout --force --detach "$remote_sha" || { log "checkout failed"; exit 1; }

        # --- hand the switch + health-check + rollback to a DETACHED transient unit ---
        # It runs outside this service's lifecycle, so a switch that restarts
        # manamesh-deploy-pull can't kill the rebuild before it's verified. The fixed
        # --unit makes a racing second pull a no-op (the duplicate systemd-run fails to
        # start). `exec` so this transient run is the service's main process.
        exec ${pkgs.systemd}/bin/systemd-run --wait --collect --quiet \
          --unit=manamesh-deploy-apply \
          --property=Type=oneshot --property=TimeoutStartSec=infinity \
          ${applyScript} "$REPO" "$HOST" "$remote_sha" "$STATE"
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
