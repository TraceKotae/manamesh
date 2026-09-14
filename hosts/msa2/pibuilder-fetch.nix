{ config, pkgs, ... }:
# hosts/msa2/pibuilder-fetch.nix — the Pi lane's publish half (ADR-0078): pull what
# buildpi built into msa2's store, GC-root it, and thereby serve it — harmonia signs
# on the fly, so "in msa2's store" IS "published, msa2-signed" (ADR-0060: msa2 stays
# the only signer and writer; buildpi holds no key and nothing substitutes from it).
#
# Flow: buildpi's pibuilder finishes a target -> publishes the contentless
# `manamesh-pibuilder` poke -> this box's subscription starts pibuilder-fetch ->
# it reads buildpi's manifest (:8732, srv_acc_pibuilder_tcp), copies every listed
# toplevel not yet valid locally over the EXISTING ssh-ng dispatch lane
# (nixremote@buildpi, host key pinned in hosts/msa2/nixcache.nix), roots it, then
# (a) re-pokes `manamesh-builders` so buildpi re-checks harmonia and flips that
# target's `served` flag, and (b) pokes the consumer boxes' own deploy topics so a
# waiting Pi converges in minutes instead of at its next quarter-hour tick.
#
# Failure posture: an UNREACHABLE manifest exits 0 quietly — a dark buildpi already
# reds hosts_buildpi and the `pibuilder` Gatus row, and this unit red-ing msa2 for
# buildpi's downtime would blame the wrong host. A FAILED copy while the manifest
# answers is a real lane fault and fails this unit loudly (-> failed-units ->
# hosts_msa2). The 30-min timer is the poke's backstop, not the mechanism.
#
# ⭐ THAT POSTURE HAD A HOLE, AND THE PRESS DROVE A TRUCK THROUGH IT
# ([[pibuilder-fetch-buildpi-reboot]], 2026-08-28). buildpi self-reboots after every
# landing it takes. A reboot that lands MID-COPY is buildpi's downtime — the case the
# paragraph above says must not red msa2 — but it arrives as a failed `nix copy` while
# the manifest HAD answered, which is the case the same paragraph says must red loudly.
# The two rules met and the wrong one won: measured 13:43:00Z copy start ->
# `Connection closed by remote host` + `Nix daemon disconnected unexpectedly` 13:43:11Z
# -> unit failed 13:43:12Z -> `hosts_msa2` `1-failed-units` 13:44:27Z, which pages on the
# FIRST red. The next tick fetched it fine at 13:49:52Z. Under the always-reboot rule that
# is a page per press that moves nixpkgs, on a healthy estate.
#
# The repair keeps both rules and orders them: a copy is RETRIED across a buildpi reboot
# (16 x 15 s = 4 min, ~8x the measured ~28 s dark window — the shared bounded-wait lib,
# `modules/deploy-pull/forge-retry.sh`, whose header carries the measurements), and only
# once the bound is spent do we ask WHICH rule applies — by re-reading the manifest. Gone
# => buildpi is down and its own rows own it, exit 0 by name. Answering => the lane is
# genuinely broken with the builder up, fail loudly as before. The question the old code
# never asked is "is buildpi still there?", and that question is the whole fix.
let
  manifestUrl = "http://100.94.82.208:8732/latest.json"; # buildpi wt0 (no mesh DNS on hosts)
  builderStore = "ssh-ng://nixremote@100.94.82.208";
  buildersTopic = "https://ntfy.manamesh.org/manamesh-builders";
  root = "/var/lib/pibuilder-fetch";

  # The estate's bounded wait, harness-proven at BUILD (deploy-pull.nix builds the same
  # derivation; sourcing it here is the second consumer, not a second copy).
  forgeRetry = import ../../modules/deploy-pull/retry-lib.nix { inherit pkgs; };

  # The estate's download wait ([[press-one-run]] session 2): a copy ends on its result or
  # on a STALL — under 1 MiB in 10 min on this unit's own received-bytes counter — never on
  # a clock. The unit's 2-h TimeoutStartSec was that clock: press 4's first copy (wallpi,
  # 1010 paths over the relayed path) took 1 h 15 min of it on 2026-09-14.
  follow = import ../../modules/follow { inherit pkgs; };

  fetchScript = ''
    # `set +e` first — NixOS prepends `set -e`, and this script handles every failure
    # path explicitly so one broken target never blocks the rest (the nixcache-build
    # lesson, unit-script-set-e class).
    set +e
    set -uo pipefail
    mkdir -p ${root}/roots
    log() { echo "[pibuilder-fetch] $*"; }

    # The bounded wait, and the Pi lane's own wording for it: the reader of these lines at
    # 03:00 must be sent to buildpi, never to the forge (the lib's seams exist for that).
    . ${forgeRetry}/forge-retry.sh
    export FORGE_RETRY_TAG=pibuilder-fetch
    export FORGE_RETRY_MAX=16 FORGE_RETRY_SLEEP=15
    export FORGE_RETRY_HINT="buildpi self-reboots after every landing it takes and is dark ~28 s (measured 2026-08-28)"
    # Deliberately does NOT presume darkness: this same line precedes the FAILED case,
    # where buildpi is demonstrably answering. It says the bound is spent and points at
    # the verdict line that follows, which is the one that knows which case this is.
    export FORGE_RETRY_GAVE_UP="nothing succeeded inside the bound — the verdict line below says which case this is: builder dark (its own rows own it) or builder up and the lane broken"

    # Read the manifest through the same wait: a poke fired just before buildpi's own
    # reboot arrives while it is going down, and one tick later it is up again.
    manifest=$(forge_retry manifest curl -fsS --max-time 15 ${manifestUrl}) || {
      log "manifest unreachable past the bound — buildpi's own rows carry that failure; nothing to do"
      exit 0
    }

    # name<TAB>toplevel for every target the builder has a finished system for.
    entries=$(printf '%s' "$manifest" | jq -r \
      '.targets | to_entries[] | select(.value.toplevel) | "\(.key)\t\(.value.toplevel)"') || {
      log "manifest did not parse — refusing to guess"; exit 1; }

    # One place the copy is spelled, so the retry re-runs EXACTLY what failed. Exported with
    # the retry loop: both run in the child shell manamesh-follow watches.
    copy_one() {
      NIX_SSHOPTS="-i ${config.sops.secrets.builder_dispatch_key.path} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes" \
        nix copy --no-check-sigs --from ${builderStore} "$1"
    }
    export -f copy_one forge_retry

    fails=""
    fetched=""
    dark=""
    while IFS=$'\t' read -r name top; do
      [ -n "$name" ] || continue
      if nix-store --check-validity "$top" 2>/dev/null; then
        # Already in the store => already served (harmonia serves the whole store).
        # Still assert the GC root exists — a pruned root would let Monday's nix.gc
        # collect a system a Pi has not yet taken.
        [ -e "${root}/roots/$name" ] || nix-store --realise "$top" --add-root "${root}/roots/$name" >/dev/null
        continue
      fi
      log "$name: copying $top from buildpi (ssh-ng dispatch lane)"
      # --no-check-sigs is the point, not a shortcut: buildpi SIGNS NOTHING
      # (ADR-0060/0077), so its locally-built glue carries no signature and a
      # checking copy hard-fails on exactly the paths the lane exists to move
      # (measured 2026-08-21 ~22:00Z, first real fetch). The trust anchor is
      # the channel — pinned-key ssh-ng to estate hardware — same as the
      # dispatch lane's remote-build outputs; signing happens downstream when
      # harmonia serves from THIS store.
      # nix copy is incremental at path granularity, so a retry after a reboot resumes
      # rather than restarting: the paths already copied stay valid in msa2's store.
      # The whole retry loop runs under manamesh-follow, so a buildpi reboot's retries stay
      # inside one stall window (16 x 15 s = 4 min of quiet at most) while a copy that
      # stops moving for 10 min is stopped with its whole process group, named in the
      # journal (`[follow] copy:<box>: download STALLED — …`), and falls to the verdict
      # below like any failed copy.
      if ${follow}/bin/manamesh-follow --what "copy:$name" -- \
          ${pkgs.bash}/bin/bash -c 'forge_retry "copy:$1" copy_one "$2"' _ "$name" "$top"; then
        nix-store --realise "$top" --add-root "${root}/roots/$name" >/dev/null \
          || { fails="$fails $name(root)"; continue; }
        log "$name: in store + rooted — harmonia serves it signed from this moment"
        fetched="$fetched $name"
      elif curl -fsS --max-time 15 ${manifestUrl} >/dev/null 2>&1; then
        # The builder is UP and the copy still will not run: a real lane fault.
        fails="$fails $name(copy)"
      else
        # The builder went away and stayed away. This is buildpi's downtime, and
        # hosts_buildpi + the pibuilder row are where it belongs — reding msa2 here
        # would blame the wrong host, which is this unit's oldest rule.
        dark="$dark $name"
      fi
    done <<< "$entries"

    if [ -n "$fetched" ]; then
      # Re-poke the builder so it re-reads harmonia and flips `served` in the
      # manifest (contentless, the poke posture), then wake each consumer box that
      # has its own deploy topic. All best-effort: the Pis' quarter-hour timers and
      # buildpi's fallback tick are the backstops.
      curl -fsS --max-time 10 -d go ${buildersTopic} >/dev/null \
        || log "builders re-poke missed (buildpi's fallback tick will flip served)"
      for name in $fetched; do
        case "$name" in
          wallpi|forgepi)
            curl -fsS --max-time 10 -d go "https://ntfy.manamesh.org/$name-deploy" >/dev/null \
              || log "$name-deploy poke missed (its timer converges it)" ;;
        esac
      done
    fi

    if [ -n "$fails" ]; then
      log "FAILED:$fails — manifest answered but the copy/root did not; see journal"
      exit 1
    fi
    if [ -n "$dark" ]; then
      # Deliberately exit 0: see the header. Bounding how long this may repeat across RUNS
      # is [[pi-lane-defer-bound]]'s job for all three consumers of this lane at once — a
      # counter invented here would be a fourth private one.
      log "DEFERRED:$dark — buildpi went dark mid-copy and did not come back inside the bound;"
      log "  hosts_buildpi and the pibuilder Gatus row carry a down builder. Next poke/tick retries."
      exit 0
    fi
    log "done — $(printf '%s' "$fetched" | wc -w) fetched, rest current"
  '';
in
{
  systemd.services.pibuilder-fetch = {
    description = "Pull buildpi's finished Pi systems into msa2's store and root them (ADR-0078)";
    # Never let a switch kill a multi-GiB copy mid-stream; changes apply next run
    # (the deploy-pull precedent).
    restartIfChanged = false;
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.jq pkgs.nix pkgs.openssh pkgs.coreutils ];
    environment.HOME = "/root";
    serviceConfig = {
      Type = "oneshot";
      # The hang backstop only: each copy inside ends on its result or its stall
      # (manamesh-follow, above). 6 h against the longest run measured, 1 h 15 min for one
      # whole system over the relayed path (2026-09-14).
      TimeoutStartSec = "6h";
      CPUWeight = 20;
      IOSchedulingClass = "idle";
    };
    script = fetchScript;
  };

  # The poke subscription (the nixcache-poke mold verbatim: contentless message,
  # mesh policy as the only gate, --no-block so a long copy never stalls the
  # subscription, StartLimit so persistent breakage becomes a FAILED unit).
  systemd.services.pibuilder-fetch-poke = {
    description = "Subscribe to manamesh-pibuilder and start the fetch (ADR-0078)";
    after = [ "network-online.target" "netbird-mesh.service" ];
    wants = [ "network-online.target" ];
    wantedBy = [ "multi-user.target" ];
    unitConfig = {
      StartLimitIntervalSec = 300;
      StartLimitBurst = 5;
    };
    serviceConfig = {
      Type = "simple";
      ExecStart = "${pkgs.ntfy-sh}/bin/ntfy subscribe https://ntfy.manamesh.org/manamesh-pibuilder ${pkgs.writeShellScript "pibuilder-fetch-poke" ''
        set -uo pipefail
        echo "poke received — starting pibuilder-fetch.service"
        exec ${pkgs.systemd}/bin/systemctl start --no-block pibuilder-fetch.service
      ''}";
      Restart = "always";
      RestartSec = "20s";
      User = "root";
    };
  };

  # The backstop tick: a dropped poke must be a delay, never a silent never-served
  # (the nixcache-poke "no timer" reasoning does NOT carry here — Pis WAIT on this
  # lane post-cutover, so it gets a freshness floor).
  systemd.timers.pibuilder-fetch = {
    description = "Pi-lane fetch backstop (ADR-0078; the poke is the mechanism)";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnBootSec = "5min";
      OnUnitInactiveSec = "30min";
      RandomizedDelaySec = "60s";
      Unit = "pibuilder-fetch.service";
    };
  };
}
