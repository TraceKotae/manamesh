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
let
  manifestUrl = "http://100.94.82.208:8732/latest.json"; # buildpi wt0 (no mesh DNS on hosts)
  builderStore = "ssh-ng://nixremote@100.94.82.208";
  buildersTopic = "https://ntfy.manamesh.org/manamesh-builders";
  root = "/var/lib/pibuilder-fetch";

  fetchScript = ''
    # `set +e` first — NixOS prepends `set -e`, and this script handles every failure
    # path explicitly so one broken target never blocks the rest (the nixcache-build
    # lesson, unit-script-set-e class).
    set +e
    set -uo pipefail
    mkdir -p ${root}/roots
    log() { echo "[pibuilder-fetch] $*"; }

    manifest=$(curl -fsS --max-time 15 ${manifestUrl}) || {
      log "manifest unreachable — buildpi's own rows carry that failure; nothing to do"
      exit 0
    }

    # name<TAB>toplevel for every target the builder has a finished system for.
    entries=$(printf '%s' "$manifest" | jq -r \
      '.targets | to_entries[] | select(.value.toplevel) | "\(.key)\t\(.value.toplevel)"') || {
      log "manifest did not parse — refusing to guess"; exit 1; }

    fails=""
    fetched=""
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
      if NIX_SSHOPTS="-i ${config.sops.secrets.builder_dispatch_key.path} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes" \
         nix copy --no-check-sigs --from ${builderStore} "$top"; then
        nix-store --realise "$top" --add-root "${root}/roots/$name" >/dev/null \
          || { fails="$fails $name(root)"; continue; }
        log "$name: in store + rooted — harmonia serves it signed from this moment"
        fetched="$fetched $name"
      else
        fails="$fails $name(copy)"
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
      # First fetch of a target is a whole aarch64 system closure; later ones are
      # deltas. Generous, and the copies inside are per-target.
      TimeoutStartSec = "2h";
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
