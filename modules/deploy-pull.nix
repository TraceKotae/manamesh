# modules/deploy-pull.nix — the host side of the GitOps loop (ADR-0008/0018).
#
# Every host PULLS the build-verified `deploy` branch from the estate's own forge
# (forgepi) and `nixos-rebuild switch`es to it on a cadence — no inbound, no
# runner→host push. `deploy` is only ever fast-forwarded by the forge gate's
# `advance-deploy` job after `nix flake check` passes (ci/forge-gate.yml), so a host
# only ever deploys a build-verified commit.
#
# The old "GitLab is deliberately NOT the source" rule died with ADR-0070: the ban was
# always a proxy for the relationship it meant to prevent. The rule now is the
# invariant itself — **no component hosts or gates the architecture that controls it**.
# forgepi is not deployed by this loop, and nixci gates it, so the circle the old
# wording forbade is still open; msa2's GitLab remains a pure build consumer.
#
# Transport: HTTPS to forge.manamesh.org, a MESH PEER, on plain :443 — authenticated by
# a per-host read-only GitLab **deploy token** pair (sops; ADR-0009/ADR-0070). TLS
# verifies the estate wildcard, so the trust anchor is the CA chain.
#
# What this replaced, and why none of it is coming back: the source used to be GitHub
# over SSH-on-443, with three of GitHub's host keys pinned against TOFU. The odd port
# was never a security choice — the router allows only single-port outbound 443/3478
# (ADR-0004), so port-22 git could not leave the house. A mesh peer makes the whole
# question disappear.
#
# ⚠ THE MESH IS NOW LOAD-BEARING FOR DEPLOYS. Hosts used to reach the source over plain
# outbound 443 with no mesh involved; a bad NetBird policy can now block the very fix
# that would repair it. What still holds: host-level breakage self-heals regardless,
# because the quarantine and the rollback are local and need no network at all, and
# every host keeps a full checkout — so a dead forge costs deploys, not data.
#
# Safety in layers (recovery backstop = physical/USB console — accepted, fork C):
#   * ls-remote gate  — an idle tick is one cheap `git ls-remote`; no fetch / eval /
#                       build / switch while `deploy` is unchanged.
#   * dark-forge wait — clone, ls-remote and fetch retry 16 × 30 s (8 min) before the
#                       unit fails BY NAME: forgepi reboots itself after every landing
#                       (the forge dark 4:03) and a gitlab image hop takes it away 7:07;
#                       an unretried tick turned each into three failed units, three red
#                       `hosts_*` rows and three pages (measured 2026-08-28 00:30Z). The
#                       loop is ./deploy-pull/forge-retry.sh, its harness runs at build
#                       — and it may wrap only a command whose failure a REMOTE explains
#                       (fetch, ls-remote, curl, copy), never a composite: watchpi's
#                       reconcile wrapped `git pull` (fetch + merge) and a purely local
#                       refusal wore the dark-forge clause for 2 min 36 s while the forge
#                       was up (2026-09-02, [[watchpi-applier-pristine-checkout]]); the
#                       fetch + `checkout --force` split below is the shape that cannot
#                       hide one ([[forge-away-puller-reds]]). What this does NOT cover: a
#                       forge gone longer than 8 min still reds every puller — correctly.
#   * atomic build    — the toplevel is built BEFORE any activation, so a commit that
#                       fails to eval/build changes nothing: the running generation is
#                       untouched. The sha is quarantined so the loop doesn't rebuild it
#                       every tick.
#   * image pre-pull  — the new closure's pod images are pulled BEFORE any activation
#                       (no unit timeout over the pull), so a big digest bump can't eat
#                       the pod's 5-min compose-up window and self-quarantine a good
#                       deploy (kokoro 5.4 GB, #527). Best-effort: a failed pull falls
#                       through to today's pull-at-start behavior.
#   * pre-switch hook — the ONE-WAY-DOOR seat (see `preSwitchHook`). Rollback covers a
#                       switch that goes wrong; it cannot cover a switch that MIGRATES,
#                       because the old generation's pod would come back to a new schema.
#                       So a door is proven BEFORE it opens: msa2 wires gitlab-ee's
#                       preflight here (migrations drained + a fresh restore pair bought).
#                       Three-valued on purpose — proceed / defer-and-retry / refuse.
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
    # ⚠ "Image refs are always literal `tag@sha256:`" WAS the invariant this grep relied
    # on. ADR-0075 ended it: a store-loaded seat writes a compose interpolation, and awk
    # hands the pull a fragment of the error message instead of a ref. Measured on msa2
    # 2026-08-28 — 472 `pre-pull` lines in 14 days, every deploy emitting
    #     pre-pull: FAILED ''${WHISPER_IMAGE:?store-built — continuing…
    # for all five store-loaded seats. Harmless by construction (best-effort), and that is
    # exactly the danger: it is a FAILED line that always lies, teaching the reader to skip
    # the one that means a real registry outage. [[netbird-sidecar-drv]] would have taken it
    # from 5 seats to 29, so it is fixed here instead. Filter positively — a registry ref
    # starts alphanumeric, an interpolation starts with a dollar — rather than by matching
    # the interpolation syntax, which would need nix escaping to say. Store-loaded images
    # need no pull at all: ExecStartPre docker-loads them from the store. The filter lives
    # INSIDE awk rather than as a second grep on purpose: this script runs `set -uo pipefail`,
    # and a grep matching nothing would make the whole pipeline non-zero — harmless today
    # (nobody reads that status) but a trap primed for whoever adds `set -e` later.
    # No-op on podless hosts (nas/kopia: glob matches nothing; kopia has no docker at all).
    if command -v docker >/dev/null 2>&1; then
      for unit in "$new"/etc/systemd/system/manamesh-pod-*.service; do
        [ -e "$unit" ] || continue
        compose_file=$(sed -n 's/^ExecStart=.* -f \([^ ]*\) up .*/\1/p' "$unit" | head -1)
        [ -n "$compose_file" ] && [ -e "$compose_file" ] || continue
        cfgdir=$(sed -n 's/^Environment="\?DOCKER_CONFIG=\([^"]*\)"\?$/\1/p' "$unit" | head -1)
        ( [ -n "$cfgdir" ] && export DOCKER_CONFIG="$cfgdir"
          grep -E '^[[:space:]]*image:' "$compose_file" \
          | awk '$2 ~ /^[a-zA-Z0-9]/ {print $2}' | sort -u \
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
    press_stage=0
    for c in kernel initrd kernel-modules; do
      [ "$(readlink -f /run/booted-system/$c 2>/dev/null)" != "$(readlink -f "$new/$c" 2>/dev/null)" ] && reboot_required=1
    done

    # --- press stage-only marker ([[update-one-press]] MR 2, ADR-0073 amendment) ------
    # A press landing must not ACTIVATE before the run's backups are taken (point 4 of
    # the sequence: hosts STAGE the new system, the ladder's reboots activate it). The
    # press's squash commit carries cfg.pressStageMarker as a message line, and a landing
    # that carries it stages via `boot` exactly like a kernel bump. Scan the whole
    # applied..target RANGE, not just the tip: a foreign commit landing on top of a
    # not-yet-activated press commit must not live-switch the update mid-backup. Skip
    # once BOOTED into the new toplevel — the post-reboot finalize would restage forever.
    if [ "$(readlink -f /run/booted-system)" != "$new" ]; then
      applied_now=$(cat "$STATE/applied" 2>/dev/null || echo "")
      if [ -n "$applied_now" ] && ${pkgs.git}/bin/git -C "$REPO" merge-base --is-ancestor "$applied_now" "$TARGET" 2>/dev/null; then
        press_msgs=$(${pkgs.git}/bin/git -C "$REPO" log --format=%B "$applied_now..$TARGET" 2>/dev/null) || true
      else
        press_msgs=$(${pkgs.git}/bin/git -C "$REPO" log --format=%B -1 "$TARGET" 2>/dev/null) || true
      fi
      if printf '%s' "$press_msgs" | grep -qFx '${cfg.pressStageMarker}'; then
        log "press stage-only marker in $TARGET's landing range — staging via boot (ADR-0073: nothing activates before the run's backups)"
        reboot_required=1
        # The hook must know this reboot is the press's ORCHESTRATED one (backups run
        # between stage and reboot, points 5.3–5.4) — a one-way door inside it is
        # covered, where the same door inside an ordinary reboot-required sha is not
        # ([[gitlab-update-path]] MR 4; the estate-nix-native 📌 step-6 note).
        press_stage=1
      fi
    fi

    # --- one-way-door preflight (per-host hook, [[gitlab-pod-lane]] PR 3) -------------
    # Runs AFTER the build and the image pre-pull (so a sha that cannot build never stops
    # a pod, and the new image is already local when the hook takes its backup window) and
    # BEFORE any staging or activation — the last point where "not yet" is still free.
    # It sees reboot_required because a door that opens at a REBOOT cannot be covered by a
    # backup bought here. Contract in the option's description.
    ${lib.optionalString (cfg.preSwitchHook != null) ''
      rm -f "$STATE/deferred"
      if ${cfg.preSwitchHook} "$REPO" "$STATE" "$TARGET" "$reboot_required" "$press_stage"; then
        :
      else
        hook_rc=$?
        if [ "$hook_rc" = 75 ]; then
          # DEFER: nothing is quarantined and the next tick re-asks. The hook left
          # $STATE/deferred, which the reporter turns into a named red — a deferral that
          # nobody can see would be the worst of both designs.
          log "pre-switch hook DEFERRED $TARGET — not switching this tick (see its journal lines above)"
          exit 1
        fi
        log "pre-switch hook REFUSED $TARGET (rc=$hook_rc) — staying on $old_gen; quarantining"
        echo "$TARGET" > "$STATE/quarantined"; exit 1
      fi
    ''}

    if [ "$reboot_required" = 1 ]; then
      if ! ${pkgs.nixos-rebuild}/bin/nixos-rebuild boot --flake "$REPO#$HOST"; then
        log "nixos-rebuild boot failed for $TARGET — staying on $old_gen; quarantining"
        echo "$TARGET" > "$STATE/quarantined"; exit 1
      fi
      echo "$TARGET" > "$STATE/staged"; echo "$new" > "$STATE/staged_top"
      # A quarantine is per-sha and deploy only moves forward: a NEWER sha staged
      # supersedes an older rolled-back one, so its record goes — or the wall and
      # tools/estate-sync.sh read "quarantined" over a healthy, staged box for the
      # whole staged phase (measured 2026-09-03: an hour of a stale c2a78b5).
      q=$(cat "$STATE/quarantined" 2>/dev/null || echo "")
      if [ -n "$q" ] && [ "$q" != "$TARGET" ]; then
        rm -f "$STATE/quarantined"; log "superseded quarantine record $q cleared — $TARGET staged over it"
      fi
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

  # The dark-forge wait (header) — sourced by the unit script below. Its harness runs
  # HERE, at build: an edit that breaks the bound or the capture shape fails `nix flake
  # check` on the gate and the box's own converge, never the next forgepi reboot, which
  # used to be the first place this code ran (the update-press convention — CLAUDE.md's
  # "a self-test that runs only when the unit starts is invisible to the gate").
  forgeRetry = import ./deploy-pull/retry-lib.nix { inherit pkgs; };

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
    d=$(cat "$STATE/deferred" 2>/dev/null || echo "")
    ok=true; err=""
    if [ -n "$q" ]; then
      ok=false; err="quarantined-''${q:0:8}-see-journalctl-u-manamesh-deploy-apply"
    elif [ -n "$s" ] && [ "$s" = "$TARGET" ]; then
      ok=true   # ADR-0021: staged awaiting an orchestrated reboot — deliberate, not a failure
    elif [ "$a" = "$TARGET" ]; then
      ok=true
    elif [ -n "$d" ] && [ "''${d%% *}" = "$TARGET" ]; then
      # A pre-switch hook said "not yet" (deferred, retrying). NOT quarantined and not
      # green: the host is genuinely not converged, and the reason travels in the error so
      # the tile says which door is held and why (the hook writes "<sha> <epoch> <slug>").
      ok=false; err="preflight-deferred-''${d##* }-''${TARGET:0:8}"
    else
      ok=false; err="state-mismatch-applied-''${a:0:8}-target-''${TARGET:0:8}"
    fi
    ${pkgs.curl}/bin/curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
      "http://100.94.182.150:8080/api/v1/endpoints/deploy_${config.networking.hostName}/external?success=''${ok}&error=''${err}" \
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
        "http://100.94.182.150:8080/api/v1/endpoints/reboot_${config.networking.hostName}/external?success=''${rok}&error=''${rerr}" \
        >/dev/null 2>&1 || true
    elif [ -z "$s" ] && [ -n "$since" ]; then
      rm -f "$STATE/staged_since"
      ${pkgs.curl}/bin/curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://100.94.182.150:8080/api/v1/endpoints/reboot_${config.networking.hostName}/external?success=true&error=" \
        >/dev/null 2>&1 || true
    fi
  '');
in {
  options.manamesh.deployPull = {
    enable = lib.mkEnableOption "the GitOps deploy-branch pull loop (ADR-0018)";

    repoUrl = lib.mkOption {
      type = lib.types.str;
      default = "https://forge.manamesh.org/architecture/manamesh.git";
      description = "HTTPS URL of the estate forge remote holding the deploy branch (ADR-0070).";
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

    deployTokenUserFile = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = ''
        Path to the file holding the GitLab **deploy token username** (ADR-0070).
        Deploy tokens are a user/token pair — unlike a PAT, `oauth2` will not do — so
        both halves are secrets and both are sops-rendered.
      '';
    };

    deployTokenFile = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = ''
        Path to the file holding the host's read-only GitLab deploy token
        (`read_repository`, ADR-0070). Read through a lazy credential helper, so the
        value stays out of argv and the environment — only this path is ever visible in
        the process list (the `hosts/msa2/gitlab-mirror.nix` pattern).
      '';
    };

    onCalendar = lib.mkOption {
      type = lib.types.str;
      default = "00..02,06..23:00/30:00 UTC";
      description = ''
        systemd OnCalendar cadence — every 30 min, 06:00–23:30 + 00:00–02:30 UTC.

        ⭐ THIS IS THE FALLBACK, NOT THE TRIGGER (2026-08-09, ADR-0008 amendment). The
        normal path is now the forge's deploy poke (modules/deploy-poke.nix), which
        converges in seconds; this tick exists for when the poke does not arrive — the
        subscriber is down, ntfy is restarting, the hook got disabled, or the host was
        asleep. Relaxed 5 → 30 min on Daniel's call once the poke was proven end to end.

        The 03:00–06:00 gap is UNCHANGED (ADR-0056 am. #8; originally sized so the
        retired train could land until ~02:30 — the surviving reasons are that the gap
        stays clear of kopia's 03:05–03:55 backup and the nightly WAN blips) — and the
        poke honours the same window, so an event cannot smuggle a deploy into it.
      '';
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

    pressStageMarker = lib.mkOption {
      type = lib.types.str;
      default = "Manamesh-Press: stage-only";
      description = ''
        Message line the one-press update job puts in its squash commit
        ([[update-one-press]] MR 2). A landing whose applied..target range carries
        this exact line is STAGED (`nixos-rebuild boot`) on every host instead of
        live-switched, so nothing activates before the run's backups — the press's
        reboot ladder (points 5.6–5.8) activates it. Single source of truth: the
        press job (hosts/msa2/update-press.nix) reads this same option, so the
        writer and the reader cannot drift apart.

        Hand-landing caution, measured 2026-08-23 (the nspawn spike rode this
        marker to dodge a dhcpcd restart): the stage test is
        `/run/booted-system != new build` — NOT "did this host's config change" —
        so a marker landing stages EVERY host that has live-switched anything
        since its last reboot. nas/kopia collected real reboot debt from a landing
        that changed nothing for them (cleared by a deliberate round). Expect
        fleet-wide staging when hand-using the marker; the debt is honest (their
        booted system genuinely differs) but somebody has to reboot it away.
      '';
    };

    preSwitchHook = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = ''
        Executable run inside `manamesh-deploy-apply` after the new toplevel is built and
        its pod images pre-pulled, and before any `nixos-rebuild boot`/`switch` — the seat
        for a ONE-WAY DOOR check (a data migration whose revert path is a restore, not a
        git revert). msa2 wires the gitlab-ee preflight here
        (`hosts/msa2/gitlab-preflight.nix`); nas and kopia have no doors and leave it null.

        Called as `<hook> <repo> <state-dir> <target-sha> <reboot-required 0|1>
        <press-stage 0|1>`. press-stage=1 marks the press's stage-only landing: the
        reboot ahead is orchestrated with backups bought in between (points 5.3–5.4),
        so a door inside it is covered — the hook lifts its reboot-required refusal
        there and keeps every other check. The
        contract is three-valued deliberately — a host that runs the whole estate must be
        able to say "not yet" without pausing itself until a human arrives:

          * exit 0  — proceed (no door, or the door's preconditions are proven).
          * exit 75 — DEFER: do not switch, do NOT quarantine, retry on the next tick. The
            hook is expected to leave `<state>/deferred` as `<sha> <epoch> <slug>`; the
            verdict push turns that into a red `deploy_<host>` naming the slug, so a
            deferral is loud and self-healing rather than quiet and stuck. A hook that
            defers forever is the hook's problem to bound (msa2's quarantines on the third).
          * anything else — REFUSE: roll nothing back (nothing was activated), quarantine
            the sha, page. For causes retrying cannot fix.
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
    # Fail the BUILD, not the 5-min tick: a missing token half would clone-fail on the
    # host at activation, where the blast radius is a quarantined generation instead of
    # a nix error on the workstation.
    assertions = [
      {
        assertion = cfg.deployTokenFile != null && cfg.deployTokenUserFile != null;
        message = ''
          manamesh.deployPull needs both deployTokenUserFile and deployTokenFile — the
          forge authenticates with a GitLab deploy token PAIR (ADR-0070). Mint a
          read-only `read_repository` token on architecture/manamesh and sops it into
          secrets/hosts/<host>-forge.yaml.
        '';
      }
    ];

    # Verdict-push credential (only when reporting): the shared Gatus push token — the same
    # secret the host health-publishers use (mkDefault so their declaration wins where both
    # exist). The host must be a recipient of secrets/gatus-push.yaml or activation fails.
    sops.secrets.GATUS_PUSH_TOKEN = lib.mkIf cfg.reportToGatus {
      sopsFile = lib.mkDefault ../secrets/gatus-push.yaml;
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
      # `openssh` is residue of the retired ssh transport and nothing in this unit calls
      # it any more. Left in deliberately for one soak: dropping it is unverifiable by
      # `nix flake check` (a missing runtime binary is a RUN-time failure), and the cost
      # of being wrong is the whole fleet failing to converge. Remove it once the forge
      # transport has a few weeks behind it.
      path = with pkgs; [ git openssh nix nixos-rebuild config.systemd.package coreutils ];
      environment = {
        HOME = "/root";
        # Lazy credential helper, delivered through GIT_CONFIG_* rather than
        # `git -c ...` because this script makes five separate git calls (clone,
        # remote set-url, ls-remote, fetch, checkout) and every one of them needs it.
        # git reads the helper's stdout, so the token never enters argv or the
        # environment — only the two secret PATHS do (gitlab-mirror.nix's pattern).
        GIT_CONFIG_COUNT = "1";
        GIT_CONFIG_KEY_0 = "credential.helper";
        GIT_CONFIG_VALUE_0 =
          "!f() { echo \"username=$(cat ${cfg.deployTokenUserFile})\"; echo \"password=$(cat ${cfg.deployTokenFile})\"; }; f";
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
        . ${forgeRetry}/forge-retry.sh   # forge_retry, ls_remote_sha — the dark-forge wait

        # --- clone on first run (REPO holds ONLY the git tree; STATE is a sibling) ---
        if [ ! -d "$REPO/.git" ]; then
          log "first run: cloning $BRANCH from ${cfg.repoUrl}"
          clone_repo() { rm -rf "$REPO"; git clone --branch "$BRANCH" --single-branch ${cfg.repoUrl} "$REPO"; }
          if ! forge_retry clone clone_repo; then
            log "clone failed (does $BRANCH exist yet? is the deploy key present?)"; exit 1
          fi
        fi
        git config --global --add safe.directory "$REPO" 2>/dev/null || true
        git -C "$REPO" remote set-url origin ${cfg.repoUrl}

        # --- cheap ls-remote gate: nothing else runs while deploy is unchanged ---
        # The sentinel `|| remote_sha=""` is load-bearing, not decoration: NixOS prepends
        # `set -e` to every `script` block (the `set -uo pipefail` above never governed
        # alone), so without it a failed ls-remote aborts on the ASSIGNMENT and the guard
        # below never runs — the unit dies 128 with git's bare fatal and NO `[deploy-pull]
        # ls-remote failed` line. Measured on msa2 2026-08-17T23:30 during a forge outage:
        # the diagnostic was lost exactly when someone would have been reading for it. Same
        # defect, same night, in hosts/msa2/nixcache.nix — where it also skipped every
        # remaining build target. Since 2026-08-28 the read waits out a dark forge first
        # (forge_retry, 8 min, attempt lines in this journal); the guard is the bound's exit.
        remote_sha=$(forge_retry ls-remote ls_remote_sha "$REPO" "$BRANCH") || remote_sha=""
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
        forge_retry fetch git -C "$REPO" fetch --force origin "$BRANCH" || { log "fetch failed"; exit 1; }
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
