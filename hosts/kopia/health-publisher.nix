# hosts/kopia/health-publisher.nix — push kopia host health to Gatus on the Pi
# (ADR-0033 Increment 3, the msa2/nas/forgepi pattern; [[nixpkgs-lane]] PR 2, 2026-08-16).
#
# ⭐ WHY THIS EXISTS, AND WHY IT IS THE LAST ONE. Five boxes had the inside view — msa2, nas,
# githubpi, nixci, forgepi — and kopia did not. The Gatus config said so in as many words
# ("kopia's ONLY mesh-level monitor: no service probe, no host-health publisher"), so the gap
# was known and simply never closed. What it cost: on this box a failed unit was invisible
# off-host. `netbird-kopia` answers "is the peer connected", `backups/nightly` answers "did
# last night's backup run", and `deploy_kopia` answers "what did the deploy loop decide" —
# none of them answers "is anything on this host broken right now".
#
# The concrete class, and the reason [[nixpkgs-lane]] owns this file: a deploy loop that
# cannot reach the forge exits BEFORE its verdict push (`ls-remote failed` / `fetch failed` /
# `checkout failed` in modules/deploy-pull.nix all `exit 1` with no report). The unit goes
# `failed` locally and nothing leaves the box, so `deploy_kopia` holds its last GREEN until
# the 7h dead-man trips. On msa2 and nas that window is ~5 minutes, because their publishers
# count failed units. Here it was up to seven hours — on the box that holds the backups.
# The lane's admission ticket says a host that silently fails to converge must page by
# itself; on this host, before this file, it did not.
#
# Same shape as its siblings deliberately: one oneshot every 5 min, a single `success|error`
# push to an external Gatus endpoint over the existing hosts -> rpi5:8080 grant, curl errors
# swallowed because a push that never arrives is what the 11m heartbeat is for.
#
# ⚠ `hosts_kopia` PAGES ON THE FIRST RED (email and ntfy, failure-threshold 1). The disk and pool
# checks' reds are drilled through their seams, as msa2's header describes for the disk check: one
# hand run of this unit's own script with SMARTCTL and/or ZPOOL naming a stub on /run that answers
# with the real readout, one field changed; the next run turns the row green ([[disk-health]] #2
# drilled it here first).
{ config, pkgs, estate-lib, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node's stable mesh IP (no DNS record — the whisper-IP precedent); Gatus :8080

  # The disks, each by a path that does not move ([[disk-health]]): the boot NVMe by model and serial,
  # the pool's two by the paths tank.nix declares them under, so those are written down once. A
  # replaced disk reads `disk-<name>-unread` until its line names the new one, never another disk's
  # health under the old name. Their limits are estate-lib's defaults — 0 media errors and 80 % worn
  # for the NVMe, 0 reallocated, pending and uncorrectable sectors for the IronWolfs: raise one here
  # to answer a page that stays, after the disk has been looked at.
  diskCheck = import "${estate-lib}/disk-health-check.nix" {
    inherit pkgs;
    disks = {
      root.path = "/dev/disk/by-id/nvme-CT500P310SSD8_252751B070CC";
      tank0.path = config.disko.devices.disk.tank0.device;
      tank1.path = config.disko.devices.disk.tank1.device;
    };
  };
  poolCheck = import ../../modules/pool-health-check.nix { inherit pkgs; zfs = config.boot.zfs.package; pool = "tank"; };
in
{
  sops.secrets."GATUS_PUSH_TOKEN".sopsFile = ../../secrets/gatus-push.yaml;

  systemd.services.health-publisher = {
    description = "Push kopia host health (units, tank, root) to Gatus on the Pi (ADR-0033, Increment 3)";
    after = [ "network-online.target" "zfs.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils pkgs.systemd pkgs.zfs pkgs.util-linux
             (import "${estate-lib}/restart-loop-check.nix" { inherit pkgs; })
             diskCheck poolCheck ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      err=""
      # Every read keeps its status out of errexit's reach and leaves a value the check after it
      # reds on — a read that fails is said on the row, never pushed as "none" and never the end
      # of the run before the push (estate-lib's errexit-lint.py; unit-script-set-e-lint, 2026-10-08).
      # The signal this file was built for: a wedged deploy loop lands here within ~5 min
      # instead of waiting on deploy_kopia's 7h dead-man.
      nf=$(systemctl list-units --state=failed --no-legend --plain --no-pager | wc -l) || nf=unread
      case "$nf" in
        0) ;;
        "" | *[!0-9]*) err="''${err}failed-units-unread," ;;
        *) err="''${err}''${nf}-failed-units," ;;
      esac
      # A unit systemd keeps restarting is never failed (estate-lib's restart-loop-check.nix, ADR-0096).
      rl=$(restart-loop-check) || rl="restarts-unread,"
      err="''${err}''${rl}"
      # tank carries the Kopia repository — the estate's restore floor. Its health and capacity
      # here, as on nas; whether its data is intact and what its disks report about themselves
      # come from the two checks after them.
      health=$(zpool list -H -o health tank 2>/dev/null || echo MISSING)
      [ "$health" != "ONLINE" ] && err="''${err}tank-''${health},"
      cap=$(zpool list -H -o capacity tank 2>/dev/null | tr -dc '0-9') || cap=unread
      case "$cap" in
        "" | *[!0-9]*) [ "$health" = MISSING ] || err="''${err}tank-capacity-unread," ;;
        *) if [ "$cap" -ge 85 ]; then err="''${err}tank-''${cap}pct,"; fi ;;
      esac
      # The pool's own record of whether its data is intact (modules/pool-health-check.nix): its
      # error counters, the files it holds damaged and the age of its last scrub, each by name, and
      # a pool it could not read; the numbers go to this unit's journal.
      pk=$(pool-health-check) || pk="tank-integrity-unread,"
      err="''${err}''${pk}"
      # Each disk's own health record (estate-lib's disk-health-check, [[disk-health]]): what the
      # drive reports about itself, each fault by name, and a disk it could not read.
      dk=$(disk-health-check) || dk="disks-unread,"
      err="''${err}''${dk}"
      # The dataset the repo actually lives on — an imported pool with the dataset unmounted
      # still reads ONLINE, and deployPull.extraHealthChecks gates a DEPLOY on this pair
      # while nothing watched it between deploys.
      mountpoint -q /tank/kopia || err="''${err}tank-kopia-not-mounted,"
      pct=$(df --output=pcent / | tail -1 | tr -dc '0-9') || pct=unread
      case "$pct" in
        "" | *[!0-9]*) err="''${err}root-disk-unread," ;;
        *) if [ "$pct" -ge 90 ]; then err="''${err}root-disk-''${pct}pct,"; fi ;;
      esac
      if [ -z "$err" ]; then ok=true; else ok=false; fi
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/hosts_kopia/external?success=''${ok}&error=''${err}" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.health-publisher = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnActiveSec = "3min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
