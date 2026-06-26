{ config, lib, pkgs, ... }:
# hosts/msa2/backups.nix — the msa2 Kopia backup ORCHESTRATOR (ADR-0011 Phase 9).
#
# Per service (manamesh.backups.jobs), generates one oneshot `kopia-backup-<svc>.service`:
#   trap restart-pods EXIT  ->  stop pod(s)  ->  snapshot msa2Paths  ->  (if nasPaths)
#   trigger the nas-resident snapshot over SSH and WAIT  ->  trap restarts pod(s).
# The trap guarantees the service ALWAYS comes back up, even if a snapshot fails (and the
# unit still exits nonzero so observability sees the failure). Method = ADR-0011 graceful
# stop -> snapshot -> start; a multi-source service captures BOTH its sources in the one
# pod-stopped window (restore pair).
#
# A `.timer` per service (mkIf manamesh.backups.enable) fires it on a staggered nightly
# slot, concurrent, no completion-tracking between services (ADR-0011 amendment). The
# UNITS exist regardless of the toggle so the initial population / restore drills run by
# hand; the toggle only ARMS the schedule.
#
# The nas side is driven over SSH: a dedicated key (sops) authenticates to a forced
# command on the NAS (hosts/nas/backups.nix) that runs exactly that service's nas
# snapshot unit with `--wait` (blocks + propagates failure). nas IP + host key pinned
# (the nas has no mesh DNS; same idiom as hosts/nas/nfs.nix).
let
  cfg = config.manamesh.backups;
  jobs = cfg.jobs;

  nasMeshIp = "100.94.1.94"; # nas wt0 (stable per peer); re-pin if nas re-enrolls
  nasKeyPath = config.sops.secrets.nas_backup_ssh_key.path;

  # The enabled foundry instance(s) own the running pod(s) to stop; every other service is
  # the classic single pod. Disabled foundry world = cold tree, snapshotted without a stop.
  podUnitsFor = svc:
    if svc == "foundryvtt"
    then map (i: "manamesh-pod-foundryvtt-${i}.service")
      (lib.attrNames (lib.filterAttrs (_: i: i.enable)
        (config.manamesh.pods.foundryvtt.instances or { })))
    else [ "manamesh-pod-${svc}.service" ];

  mkService = svc: job:
    let
      pods = lib.concatStringsSep " " (podUnitsFor svc);
      msa2Paths = lib.concatStringsSep " " job.msa2Paths;
      nasTrigger = lib.optionalString (job.nasPaths != [ ]) ''
        echo "==> triggering nas-resident snapshot for ${svc}"
        # systemctl --wait holds the channel IDLE for the whole nas snapshot (the first full
        # /tank/nextcloud is HOURS), so keepalive it (~4h tolerance) or a stateful hop drops it.
        ssh -i ${nasKeyPath} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes \
          -o ConnectTimeout=20 -o ServerAliveInterval=60 -o ServerAliveCountMax=240 \
          kopiatrigger@${nasMeshIp} "${svc}" || rc=1
      '';
    in
    lib.nameValuePair "kopia-backup-${svc}" {
      description = "Kopia backup: ${svc} (stop -> snapshot -> start, ADR-0011)";
      requires = [ "kopia-connect.service" ];
      after = [ "kopia-connect.service" ];
      path = [ config.manamesh.kopiaClient.package pkgs.kopia pkgs.systemd pkgs.openssh ];
      serviceConfig = {
        Type = "oneshot";
        # The first full /tank/nextcloud (647G) is hours by design (run by hand); nightly
        # incrementals are minutes. No ceiling.
        TimeoutStartSec = "infinity";
      };
      script = ''
        set -uo pipefail
        pods="${pods}"

        # Pre-flight (pod still UP): ride out a transient WAN/mesh blip BEFORE stopping anything.
        # The home WAN drops for ~1-2 min at fixed times (observed daily ~04:00 UTC — the line/ISP,
        # not the estate), collapsing the NetBird control plane so the mesh-IP-pinned kopia repo
        # briefly answers "no route to host". Wait (bounded) for the repo to be reachable so a blip
        # doesn't spuriously fail the snapshot — this implements ADR-0011's "orchestrator waits for
        # kopia to be reachable, resumable" clause. A real (>~4 min) outage still exits nonzero.
        echo "==> pre-flight: waiting for the kopia repo to be reachable"
        kopia_ok=0; i=0
        while [ "$i" -lt 24 ]; do
          if kopia-mesh repository status >/dev/null 2>&1; then kopia_ok=1; break; fi
          i=$((i+1)); echo "   kopia repo unreachable (attempt $i/24) — retry in 10s"; sleep 10
        done
        if [ "$kopia_ok" -ne 1 ]; then
          echo "ERROR: kopia repo unreachable after ~4min — skipping ${svc} this window (pod untouched)" >&2
          exit 1
        fi

        restart_pods() {
          echo "==> restarting pod unit(s): $pods"
          systemctl start $pods || echo "WARNING: failed to restart $pods — investigate NOW" >&2
        }
        trap restart_pods EXIT

        rc=0
        echo "==> stopping pod unit(s): $pods"
        if ! systemctl stop $pods; then
          echo "ERROR: failed to stop $pods — snapshot may be inconsistent" >&2; rc=1
        fi

        for p in ${msa2Paths}; do
          echo "==> snapshot root@msa2:$p"
          kopia-mesh snapshot create "$p" || rc=1
        done
        ${nasTrigger}
        if [ "$rc" -ne 0 ]; then echo "ERROR: one or more ${svc} snapshots FAILED" >&2; fi
        # trap restarts the pod(s) on exit regardless of rc.
        exit $rc
      '';
    };

  mkTimer = svc: job:
    lib.nameValuePair "kopia-backup-${svc}" {
      description = "Nightly Kopia backup timer: ${svc} (ADR-0011)";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = "*-*-* ${job.at}:00 UTC";
        # NO Persistent: a missed night waits for the next window (ADR-0011 "resumable"),
        # never fires midday into a live pod. Small jitter avoids a thundering herd.
        RandomizedDelaySec = "30";
      };
    };
in
{
  # Private key for the msa2 -> nas snapshot trigger (forced command on the NAS). Declared
  # unconditionally so hand-runs work too; host_msa2 decrypts unattended.
  sops.secrets.nas_backup_ssh_key = {
    sopsFile = ../../secrets/hosts/msa2-nas-backup.yaml;
    key = "ssh_key";
    mode = "0400";
  };

  # Pin the NAS host key for the trigger SSH (StrictHostKeyChecking=yes); merges with the
  # deploy-pull GitHub knownHosts entry.
  programs.ssh.knownHosts.nas-mesh = {
    hostNames = [ nasMeshIp ];
    publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGOcGcLOYSnGgHTSiHpKplAv5xzsKfaMqV0WdroOC/Ee";
  };

  systemd.services = lib.mapAttrs' mkService jobs;
  systemd.timers = lib.mkIf cfg.enable (lib.mapAttrs' mkTimer jobs);
}
