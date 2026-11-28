# modules/deploy-pull.nix — the host side of the GitOps loop (ADR-0008/0018).
#
# Every host PULLS the build-verified `deploy` branch from the estate's own forge
# (forgepi) and `nixos-rebuild switch`es to it on a cadence — no inbound, no
# runner→host push. `deploy` is only ever fast-forwarded by the forge gate's
# `advance-deploy` job after `nix flake check` passes (ci/forge-gate.yml), so a host
# only ever deploys a build-verified commit. Since 2026-11-28 both ends hold that: the
# forge refuses a push to `deploy` from below Maintainer and every force push (ADR-0070's
# amendment of that day), and a box builds only a fast-forward of what it applied (below).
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
#   * fast-forward only — a box builds only a TARGET that descends from the commit it
#                       applied; anything else is deferred, nothing built, the red named on
#                       `deploy_<host>` (apply-lib.sh's landing_forward, its harness runs at
#                       build; ADR-0008's amendment of 2026-11-28). Until then the box took
#                       whatever `deploy` named — fetch `--force`, checkout detached — and the
#                       forge protected only `main` ([[deploy-gate-only]]). The way back from a
#                       bad landing stays a revert, which is a fast-forward; a box held by a
#                       rewind that was meant is released by hand: remove its
#                       `/var/lib/manamesh/state/applied`, and the next tick lands the target as
#                       a first landing.
#   * atomic build    — the toplevel is built BEFORE any activation, so a commit that
#                       fails to eval/build changes nothing: the running generation is
#                       untouched. The gate built that same toplevel, so a failure here is
#                       this host's line, disk or memory: the build keeps nix's error
#                       lines for the journal and retries — 3 attempts, 5 min apart — and
#                       only then is the sha quarantined so the loop doesn't rebuild it
#                       every tick (./deploy-pull/apply-lib.sh, its harness runs at build).
#   * pre-switch hook — the ONE-WAY-DOOR seat (see `preSwitchHook`). Rollback covers a
#                       switch that goes wrong; it cannot cover a switch that MIGRATES,
#                       because the old generation's pod would come back to a new schema.
#                       So a door is proven BEFORE it opens: msa2 wires gitlab-ee's
#                       preflight here (migrations drained + a fresh restore pair bought).
#                       Three-valued on purpose — proceed / defer-and-retry / refuse.
#   * switch refusal  — a landing the switch would refuse waits for the reboot instead, on the
#                       host it changes and no other. This module lists dhcpcd's and udevd's
#                       units as `system.switch.inhibitors`, so a landing that would restart
#                       either stages with no marker to remember: on 2026-08-22 that restart
#                       took msa2 off the network for 75 minutes. The apply asks with the
#                       switch's own `check`, and the refusal also binds a switch by hand
#                       (`NIXOS_NO_CHECK=1` forces it). [[landing-restarts-dhcpcd-live]]
#   * activation rollback — a commit that BUILDS but fails to ACTIVATE (`nixos-rebuild
#                       switch` nonzero: a unit refused to start — e.g. a pod's `compose
#                       up`, twice on 2026-06-09 — or an ADR-0021 critical-component
#                       refusal) is NOT atomic: switch-to-configuration has already moved
#                       the profile and partially activated, tearing the old units down.
#                       Roll back to the prior generation (the same mechanism as the
#                       health-check below), THEN quarantine — the old pod is restored in
#                       seconds instead of the host stranded on the broken generation
#                       until a fix-SHA lands (~20 min of Nextcloud downtime, twice).
#                       Except onto the generation ALREADY running — every prose-only sha
#                       and every post-reboot finalize: there is nothing to roll back to,
#                       and the units that failed were not changed by this sha, so the
#                       failure is logged, the sha recorded applied and never quarantined
#                       (apply-lib.sh's same_generation; [[msa2-fstrim-activation-quarantine]]).
#   * health-check + auto-rollback — after a LIVE switch, probe liveness; on failure revert to
#                       the prior generation via switch-to-configuration (needs no network) and
#                       quarantine the sha. This is the ONLY remote recovery if a deploy breaks
#                       the mesh (microseg blocks LAN-SSH), so it is on by default, not
#                       optional. Every line of the check counts and the journal names the one
#                       that failed — until 2026-10-27 only the last line did
#                       (./deploy-pull/health.nix, which also carries the drill that fires a
#                       rollback on purpose). NB: covers LIVE switches only — a reboot-STAGED
#                       change (kernel/dbus, ADR-0021) has no pre-activation check, and the
#                       post-reboot finalize switches onto the generation already booted, so a
#                       failing probe there has nothing to roll back to: logged, recorded
#                       applied, never quarantined. A bad BOOT is console-recovery until
#                       systemd-boot boot-counting lands (req. for Increment 2).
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
    . ${applyLib}/apply-lib.sh   # build_toplevel, same_generation, switch_allowed, landing_marker, landing_forward — its harness runs at build

    # Push the final verdict (applied / staged / QUARANTINED) whatever path exits (ADR-0033).
    trap '${reportScript} "$STATE" "$TARGET"' EXIT

    old_gen=$(readlink -f /nix/var/nix/profiles/system)

    # --- a fast-forward of what this box applied, or nothing ([[deploy-gate-only]]) -----------
    # `deploy` moves only forward, through the forge's gate, and the forge refuses a force push to it,
    # so a TARGET that does not descend from the commit this box applied got there some other way: a
    # force push, a rewind, a forge that lost its history. DEFER, by the hook's route: nothing is built,
    # staged, switched or quarantined — the sha may be fine, the way it came is not — the reporter names
    # the red at once, and every tick asks again; a fast-forward past the applied commit lands as ever
    # (ADR-0008's amendment of 2026-11-28). A box's first landing has nothing to move on from.
    forward=$(landing_forward ${pkgs.git}/bin/git "$REPO" "$STATE/applied" "$TARGET") || forward=unread
    case "$forward" in
      yes) ;;
      no)
        log "$TARGET is not a fast-forward of $(cat "$STATE/applied" 2>/dev/null), the commit this box applied — deploy moved some way other than forward, so it is not built"
        printf '%s %s %s\n' "$TARGET" "$(date +%s)" not-a-fast-forward > "$STATE/deferred"
        exit 1
        ;;
      *)
        log "whether $TARGET is a fast-forward of the commit this box applied could not be read (above) — not building it this tick"
        printf '%s %s %s\n' "$TARGET" "$(date +%s)" fast-forward-unread > "$STATE/deferred"
        exit 1
        ;;
    esac

    # Build the new toplevel first (cached after CI) so we can tell whether this change
    # needs a reboot WITHOUT activating it. ATOMIC: a failed build never applies. The gate
    # built this toplevel, so build_toplevel retries a failure and logs nix's own error
    # lines each time; only a build that fails on every attempt quarantines the sha.
    new=$(build_toplevel ${pkgs.nix}/bin/nix "$REPO#nixosConfigurations.$HOST.config.system.build.toplevel") || new=""
    if [ -z "$new" ]; then
      log "build failed for $TARGET on every attempt (error lines above) — staying on $old_gen; quarantining"
      echo "$TARGET" > "$STATE/quarantined"; exit 1
    fi

    # No image pre-pull any more (retired 2026-09-04, [[registry-machinery-retire]]): every
    # pod image is a store path docker-loaded by the pod unit's own ExecStartPre (ADR-0075),
    # so a deploy pulls nothing and carries no registry credential. The 2026-07-22 pre-pull
    # (ADR-0018's amendment, #582) existed for cold multi-GB pulls inside the pod's 5-min
    # start window; a store-built image is local before the switch by construction. The step
    # had been dead by construction since the last compose pin left (2026-09-02) — zero
    # literal `image:` refs in any compose file, zero units declaring DOCKER_CONFIG — and its
    # comment still named the retired deploy token as its auth.

    # Reboot-required? kernel/initrd/kernel-modules differ from the booted system. NB:
    # a bare dbus-implementation flip is NOT in this triad: the switch refuses it, so the
    # switch_allowed question below stages it. kernel-modules is mildly over-conservative — a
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
    # The look is apply-lib.sh's landing_marker: a range of any size, and one it cannot read
    # said so rather than taken for "no marker" ([[grep-q-under-pipefail]]).
    if [ "$(readlink -f /run/booted-system)" != "$new" ]; then
      landing=$(landing_marker ${pkgs.git}/bin/git "$REPO" "$STATE/applied" "$TARGET" '${cfg.pressStageMarker}') || landing=unread
      case "$landing" in
        yes)
          log "press stage-only marker in $TARGET's landing range — staging via boot (ADR-0073: nothing activates before the run's backups)"
          reboot_required=1
          # The hook must know this reboot is the press's ORCHESTRATED one (backups run
          # between stage and reboot, points 5.3–5.4) — a one-way door inside it is
          # covered, where the same door inside an ordinary reboot-required sha is not
          # ([[gitlab-update-path]] MR 4; the estate-nix-native 📌 step-6 note).
          press_stage=1
          ;;
        no) ;;
        *)
          # DEFER, by the hook's own route (ADR-0008's amendments of 2026-08-13 and 2026-11-23):
          # whether the press's marker is in this landing is unknown, and "no marker" would take a
          # press's commit live before its backups. Nothing is switched, staged or quarantined —
          # the sha is not at fault, the box's checkout is; the reporter names the red at once,
          # so the wait is never silent, and every tick asks again until the checkout reads.
          log "what $TARGET's landing brings could not be read (above), so the press's stage-only marker could not be looked for — not switching this tick"
          printf '%s %s %s\n' "$TARGET" "$(date +%s)" press-marker-unread > "$STATE/deferred"
          exit 1
          ;;
      esac
    fi

    # --- the switch's own refusal ([[landing-restarts-dhcpcd-live]], ADR-0021) ---------
    # Asked of a landing that would otherwise go live, against the system running now: a host
    # already staged asks again each landing, and stays staged until a reboot or a sha that
    # takes the change back. Any answer but yes is a stage; the same refusal met inside the
    # live switch below would roll this landing back and quarantine it.
    if [ "$reboot_required" = 0 ] && ! switch_allowed "$new/bin/switch-to-configuration"; then
      log "$TARGET cannot go live on this host (above) — staging via boot"
      reboot_required=1
    fi

    # --- one-way-door preflight (per-host hook, [[gitlab-pod-lane]] PR 3) -------------
    # Runs AFTER the build (so a sha that cannot build never stops a pod; every pod image
    # is a store path inside that closure, local before the hook takes its backup window) and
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
    # first (the health-check mechanism below). When the prior generation is a staged one
    # whose inhibitors differ from this one's, the rollback's own switch-to-configuration
    # refuses, which is the point: it would restart what the stage held back. Logged
    # best-effort, with the profile truthfully back on the prior generation either way.
    #
    # EXCEPT when this sha builds the generation already running (same_generation): every
    # prose-only sha, and every post-reboot finalize. The switch changes nothing there, so
    # a nonzero exit came from units this sha did not touch — press 3 of 2026-09-13 was
    # boot-started reconcilers failing one second into the finalize — and the rollback
    # would re-switch the same path. Neither rolls back nor quarantines; the failed units
    # red this host by name through the health publisher's failed-units count.
    same=0
    if same_generation "$new" /nix/var/nix/profiles/system /run/current-system; then
      same=1
      log "$TARGET builds the generation already running ($new) — a failing switch or health check below cannot roll it back or quarantine it"
    fi
    if ! ${pkgs.nixos-rebuild}/bin/nixos-rebuild switch --flake "$REPO#$HOST"; then
      if [ "$same" = 1 ]; then
        log "switch onto the generation already running returned nonzero for $TARGET — the units it names above are not this sha's; not rolled back, not quarantined"
      else
        log "ACTIVATION failed for $TARGET — rolling back to $old_gen, then quarantining"
        ${pkgs.nix}/bin/nix-env -p /nix/var/nix/profiles/system --set "$old_gen"
        "$old_gen/bin/switch-to-configuration" switch || log "rollback returned nonzero"
        echo "$TARGET" > "$STATE/quarantined"; exit 1
      fi
    fi

    # Health-check with retries: every line counts, the per-host storage gates included, and
    # the line that failed is named. A script of its own (./deploy-pull/health.nix) — inside
    # the `if ( set -e … )` this replaced, bash honoured the last line alone.
    healthy=0
    for n in 1 2 3 4 5; do
      if why=$(${healthScript} 2>&1); then healthy=1; break; fi
      why=''${why##*$'\n'}
      log "health check $n/5: ''${why:-failed, and printed nothing}"
      [ "$n" = 5 ] || sleep 10
    done

    if [ "$healthy" = 1 ]; then
      echo "$TARGET" > "$STATE/applied"; rm -f "$STATE/quarantined" "$STATE/staged" "$STATE/staged_top"
      log "switched to $TARGET and healthy"
    elif [ "$same" = 1 ]; then
      # Nothing to roll back to, and the probe that failed is this host's, not this sha's:
      # the host's own health rows carry it (tank-not-mounted, a dark mesh peer).
      echo "$TARGET" > "$STATE/applied"; rm -f "$STATE/quarantined" "$STATE/staged" "$STATE/staged_top"
      log "UNHEALTHY on the generation already running ($TARGET) — nothing to roll back to; recorded applied, not quarantined"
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
  # used to be the first place this code ran (the update-press convention: a self-test runs
  # in the build, where the gate can see it).
  forgeRetry = import ./deploy-pull/retry-lib.nix { inherit pkgs; };

  # The apply's questions: did the build fail for this host's reasons, is this the generation
  # already running ([[press-one-run]] session 5), will the switch take it live, does the landing
  # carry the press's marker ([[grep-q-under-pipefail]]), is it a fast-forward of what this box
  # applied ([[deploy-gate-only]]) — sourced by applyScript above, harness at build the same way.
  applyLib = import ./deploy-pull/apply-lib.nix { inherit pkgs; };

  # The post-switch check as a script of its own, every line counting, the drill's line first;
  # proven at build by its own harness ([[deploy-health-check-last-line]]).
  healthScript = import ./deploy-pull/health.nix { inherit pkgs; } ''
    ${cfg.healthCheckCommand}
    ${cfg.extraHealthChecks}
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
      description = "Lines run after a live switch, as a script of their own (./deploy-pull/health.nix): ANY line failing ⇒ unhealthy ⇒ auto-rollback, and the journal names the line. Default: sshd + the mesh client are active.";
    };

    extraHealthChecks = lib.mkOption {
      type = lib.types.lines;
      default = "";
      description = ''
        Per-host health assertions appended to healthCheckCommand — e.g. ZFS `tank`
        import on nas/kopia, the NFS automount on msa2. They run with the base checks in
        one script under errexit, so ANY non-zero line ⇒ unhealthy ⇒ auto-rollback. This
        is what makes a storage-breaking deploy (e.g. a kernel/ZFS bump) self-heal.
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
        press (hosts/msa2/press.nix) reads this same option, so the
        writer and the reader cannot drift apart.

        Hand-landing caution, measured 2026-08-23 (the nspawn spike rode this
        marker to dodge a dhcpcd restart): the stage test is
        `/run/booted-system != new build` — NOT "did this host's config change" —
        so a marker landing stages EVERY host that has live-switched anything
        since its last reboot. nas/kopia collected real reboot debt from a landing
        that changed nothing for them (cleared by a deliberate round). Expect
        fleet-wide staging when hand-using the marker; the debt is honest (their
        booted system genuinely differs) but somebody has to reboot it away. A dhcpcd
        or udevd restart needs no marker: the switch refusal (this file's header)
        stages it on the host it changes, and only there.
      '';
    };

    preSwitchHook = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = ''
        Executable run inside `manamesh-deploy-apply` after the new toplevel is built (its pod
        images are store paths inside it) and before any `nixos-rebuild boot`/`switch` — the seat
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
      (let
        # Every account ssh can log into LINGERS ([[deploy-switch-session-race]]). The live
        # switch below runs user activation for every user logind lists, and stc-ng exits 4
        # when one's manager is mid-teardown ("Failed to open dbus connection" -> "warning:
        # user activation for <name> failed"); the apply then rolls back and quarantines a
        # sha that was never at fault. Without linger every login starts and stops
        # user@<uid>.service, so each one is a window: kopia 2026-08-23 (reboottrigger, the
        # press's status polls) and msa2 2026-09-06 (root, an agent's one-shot ssh; no
        # deploys estate-wide for two hours). A lingering manager never tears down. Retrying
        # a status-4 switch is no substitute: the same code means "units failed".
        keyedNotLingering = lib.attrNames (lib.filterAttrs
          (_: u: (u.openssh.authorizedKeys.keys != [ ] || u.openssh.authorizedKeys.keyFiles != [ ])
            && u.linger != true)
          config.users.users);
      in {
        assertion = keyedNotLingering == [ ];
        message = ''
          manamesh.deployPull: ssh logins reach ${lib.concatStringsSep ", " keyedNotLingering}
          but they do not linger. Set users.users.<name>.linger = true — a login whose
          teardown lands inside a switch fails it with status 4, and the apply quarantines
          the sha ([[deploy-switch-session-race]]).
        '';
      })
    ];

    # What a live switch must not restart (the header's "switch refusal"): the switch compares
    # these strings between the running system and the new one, so each names everything that
    # would make it restart the unit. dhcpcd's unit is whole in NixOS's module, its config's store
    # path in its ExecStart. udevd's is a drop-in over the systemd package's own unit, its rules
    # in its restart trigger. A key the running system lacks is ignored, so the landing that adds
    # one is not refused. ci/switch-guard.nix fires seeded changes at the pin's own check.
    system.switch.inhibitors =
      lib.optionalAttrs (config.systemd.units ? "dhcpcd.service") {
        "dhcpcd.service" = "${config.systemd.units."dhcpcd.service".unit}";
      }
      // lib.optionalAttrs (config.systemd.units ? "systemd-udevd.service") {
        "systemd-udevd.service" = "${config.systemd.units."systemd-udevd.service".unit} ${config.systemd.package}";
      };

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
