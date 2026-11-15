# hosts/nas/health-publisher.nix — push nas host health to Gatus on the Pi (ADR-0033, Increment 3).
#
# nas is the storage host (ADR-0014): its `tank` ZFS mirror is the thing most worth watching, and
# only nas can see `zpool` state. It POSTs success|failure to Gatus's external endpoint `hosts_nas`
# over the mesh (no internet needed — hosts -> rpi5:8080). A degraded pool / high capacity / failed
# unit pushes success=false, and so do a disk that reports a fault on itself and a pool whose data
# may not be intact ([[disk-health]] #2); nas fully down (no push) trips Gatus's heartbeat
# (dead-man's-switch).
#
# ⚠ `hosts_nas` PAGES ON THE FIRST RED (email and ntfy, failure-threshold 1). The disk and pool
# checks' reds are drilled through their seams, as msa2's header describes for the disk check: one
# hand run of this unit's own script with SMARTCTL and/or ZPOOL naming a stub on /run that answers
# with the real readout, one field changed; the next run turns the row green.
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
      root.path = "/dev/disk/by-id/nvme-SAMSUNG_MZVL8256HEJD-00BH1_S79TNX3XC52425";
      tank0.path = config.disko.devices.disk.tank0.device;
      tank1.path = config.disko.devices.disk.tank1.device;
    };
  };
  poolCheck = import ../../modules/pool-health-check.nix { inherit pkgs; zfs = config.boot.zfs.package; pool = "tank"; };
in
{
  sops.secrets."GATUS_PUSH_TOKEN".sopsFile = ../../secrets/gatus-push.yaml;

  systemd.services.health-publisher = {
    description = "Push nas host health (ZFS) to Gatus on the Pi (ADR-0033, Increment 3)";
    after = [ "network-online.target" "zfs.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils pkgs.systemd pkgs.zfs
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
      nf=$(systemctl list-units --state=failed --no-legend --plain --no-pager | wc -l) || nf=unread
      case "$nf" in
        0) ;;
        "" | *[!0-9]*) err="''${err}failed-units-unread," ;;
        *) err="''${err}''${nf}-failed-units," ;;
      esac
      # A unit systemd keeps restarting is never failed (estate-lib's restart-loop-check.nix, ADR-0096).
      rl=$(restart-loop-check) || rl="restarts-unread,"
      err="''${err}''${rl}"
      if [ -z "$err" ]; then ok=true; else ok=false; fi
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/hosts_nas/external?success=''${ok}&error=''${err}" \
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
