{ config, lib, pkgs, ... }:
# hosts/msa2/backups.nix — the msa2 Kopia backup ORCHESTRATOR (ADR-0011 Phase 9).
#
# Per service (manamesh.backups.jobs), generates one oneshot `kopia-backup-<svc>.service`:
#   capture ACTIVE state -> trap restore-prior-state EXIT -> stop the service's unit(s) ->
#   snapshot msa2Paths -> (if nasPaths) trigger the nas-resident snapshot over SSH and
#   WAIT -> trap restarts ONLY the previously-active unit(s).
# "The service's unit(s)" is BOTH dialects (ADR-0080 rule 4): `manamesh-pod-<svc>` for a
# lane-2 pod, `container@<svc>` for a lane-1 container — see serviceUnitsFor below.
# The trap guarantees a service that was RUNNING always comes back up, even if a snapshot
# fails (the unit still exits nonzero so observability sees it) — and a deliberately-stopped
# manual-start pod (ADR-0045: reaped / off-mode) is NEVER resurrected; an absent unit is a
# cold snapshot. Method = ADR-0011 graceful stop -> snapshot -> restore prior state; a
# multi-source service captures BOTH its sources in the one pod-stopped window (restore pair).
#
# A `.timer` per service (mkIf manamesh.backups.enable) fires it on a staggered nightly
# slot, concurrent, no completion-tracking between services (ADR-0011 amendment). The
# UNITS exist regardless of the toggle so the initial population / restore drills run by
# hand; the toggle only ARMS the schedule.
#
# Every snapshot goes through `kopia-snapshot` (estate-lib's kopia-snapshot.sh), which writes how far
# kopia is while it works, and the job writes each step it takes — asking the backup box, stopping,
# snapshotting, waiting on another box's own snapshot, starting — beside it, in /run/kopia-progress:
# what the wall's backup row reads through hoststats ([[kopia-backup-progress]], ADR-0011's
# amendment of 2026-12-02). None of it can fail a job; the helper's header says why.
#
# The press's part 3 starts these units too, after its stop has switched every service off
# (hosts/msa2/press.nix, press/live.py; [[press-takes-its-snapshots]]): each then finds its
# service down, snapshots it cold and starts nothing — the restore-prior-state rule below is
# what makes that true — but ntfy's, which the stop keeps up, so its job stops and restarts the
# pager itself. Part 3 judges a job by its start's exit and by its stamp, so both stay the
# whole job's word.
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

  # The forge's box: forgebee since 2026-11-09 ([[forge-on-beelink]]), its host peer's wt0
  # (enrolled 2026-11-09); re-pin if it re-enrolls. The trigger key is the one msa2 has held
  # since forgepi's join, reused (the secret keeps its forgepi name).
  forgebeeMeshIp = "100.94.200.1";
  forgebeeKeyPath = config.sops.secrets.forgepi_backup_ssh_key.path;

  # wallbee, which carries the watch-tower's mesh identity in Gatus's pod ([[watchtower-identity-backup]]):
  # its host peer's wt0 (enrolled 2026-11-09, read on the box 2026-11-12); re-pin if it re-enrolls.
  # The same trigger key as the forge's — each box's forced command bounds what it can start.
  wallbeeMeshIp = "100.94.218.218";

  # Which systemd unit(s) hold <svc> RUNNING on this box, in BOTH service dialects
  # (ADR-0080 rule 4): a lane-1 service is one `container@<svc>`, a lane-2 service is
  # its `manamesh-pod-<svc>`, and foundryvtt maps over its ENABLED instances (a disabled
  # world is a cold tree, snapshotted without a stop).
  #
  # ⭐⭐ WHY THIS HAD TO LEARN THE CONTAINER DIALECT — the tolerance below turns into a
  # LIE the moment a stateful service goes lane 1. The script deliberately tolerates a
  # missing unit and calls it a "cold snapshot", which is CORRECT for a tree nothing is
  # writing (an off-mode game pod, a disabled foundry world). But a lane-1 service has no
  # `manamesh-pod-<svc>` unit at all while its container is very much running: the job
  # would take the tolerant branch, snapshot a LIVE WAL-mode SQLite mid-write, leave
  # rc=0, touch the success stamp, and leave backups_nightly green. Nothing reds, and the
  # damage is only visible at restore — on the password vault, the worst place to find it.
  #
  # The press already spoke both dialects (the old press's module, which credited
  # "the backups.nix serviceUnitsFor idiom" — it EXTENDED the idiom when it learned
  # containers, and this side never followed). So the gap was the NIGHTLY timer alone:
  # every night that is not a press night. Two independent enumerators that must agree is
  # the shape of the bug; the assertion below is what stops them drifting again, and
  # flake check `backups-service-dialect-test` proves both branches and the assertion.
  serviceUnitsFor = svc:
    if svc == "foundryvtt"
    then map (i: "manamesh-pod-foundryvtt-${i}.service")
      (lib.attrNames (lib.filterAttrs (_: i: i.enable)
        (config.manamesh.pods.foundryvtt.instances or { })))
    else if lib.hasAttr svc config.containers
    then [ "container@${svc}.service" ]
    else [ "manamesh-pod-${svc}.service" ];

  # An msa2-resident job (one with msa2Paths) must name a service THIS host actually
  # runs, in one dialect or the other — otherwise `serviceUnitsFor` silently resolves to
  # a pod unit that does not exist and the tolerant branch calls a live tree cold.
  # Jobs with no msa2Paths are resident elsewhere (`forge` snapshots forgebee-side, which
  # does its own stop/start — ADR-0070 §10) and are exempt by construction.
  #
  # This is the guard, not the comment above it: jellyfin, ntfy and matrix all hold a job
  # here AND are lane-1 designated, so without it each of those migrations gets its own
  # chance to reintroduce the silent live snapshot. A container whose NAME differs from
  # its service name (the claude-usage/claudeusage split, forced by the 11-char veth
  # limit) lands here as a build failure rather than as a quiet cold snapshot.
  strandedJobs = lib.attrNames (lib.filterAttrs
    (svc: job:
      job.msa2Paths != [ ]
      && !(lib.hasAttr svc config.containers)
      && !(lib.hasAttr svc config.manamesh.pods))
    jobs);

  # How far each backup is, for the wall ([[kopia-backup-progress]], ADR-0011's amendment of
  # 2026-12-02 and its addition of 2026-12-03): every step a job takes is written here, and each msa2
  # snapshot's own progress beside it, by `kopia-snapshot` (estate-lib's kopia-snapshot.sh); hoststats
  # reads them, and while a job's step is another box's, that box's own: nas's, written on the tank it
  # exports (hosts/nas/backups.nix), and forgebee's, which forgebee serves msa2 alone on its wt0:8736
  # (forgebee repo modules/kopia-backup.nix).
  progressDir = "/run/kopia-progress";
  snap = "${config.manamesh.kopiaClient.snapshot}/bin/kopia-snapshot";
  step = svc: args: "${snap} --job ${svc} --dir ${progressDir} --step ${args}";

  mkService = svc: job:
    let
      units = lib.concatStringsSep " " (serviceUnitsFor svc);
      # Every source of the job, wherever it is taken, counts toward "which of how many": msa2's
      # first, then nas's — whose unit numbers its own from the same table — then the boxes'.
      parts = toString (lib.length job.msa2Paths + lib.length job.nasPaths
        + lib.length (job.forgebeePaths or [ ]) + lib.length (job.wallbeePaths or [ ]));
      msa2Snapshots = lib.concatImapStringsSep "\n" (i: p: ''
        echo "==> snapshot root@msa2:${p}"
        ${snap} --job ${svc} --dir ${progressDir} --part ${toString i}/${parts} ${lib.escapeShellArg p} || rc=1
      '') job.msa2Paths;
      nasTrigger = lib.optionalString (job.nasPaths != [ ]) ''
        ${step svc "away --box nas"}
        echo "==> triggering nas-resident snapshot for ${svc}"
        # systemctl --wait holds the channel IDLE for the whole nas snapshot (the first full
        # /tank/nextcloud is HOURS), so keepalive it (~4h tolerance) or a stateful hop drops it.
        ssh -i ${nasKeyPath} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes \
          -o ConnectTimeout=20 -o ServerAliveInterval=60 -o ServerAliveCountMax=240 \
          kopiatrigger@${nasMeshIp} "${svc}" || rc=1
      '';
      # A box-resident snapshot rides the exact nas idiom: forced command, --wait, keepalive.
      # Any stop/start half lives on the box (the forge's pod is local to forgebee, ADR-0070 §10;
      # wallbee takes the watch-tower's identity with its pod running) — msa2 only triggers and
      # waits. For a service resident elsewhere this unit's pod loop no-ops by the existing
      # absent-unit tolerance.
      residentTrigger = box: ip: keyPath: paths: lib.optionalString (paths != [ ]) ''
        ${step svc "away --box ${box}"}
        echo "==> triggering ${box}-resident snapshot for ${svc}"
        ssh -i ${keyPath} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes \
          -o ConnectTimeout=20 -o ServerAliveInterval=60 -o ServerAliveCountMax=240 \
          kopiatrigger@${ip} "${svc}" || rc=1
      '';
      forgebeeTrigger = residentTrigger "forgebee" forgebeeMeshIp forgebeeKeyPath (job.forgebeePaths or [ ]);
      wallbeeTrigger = residentTrigger "wallbee" wallbeeMeshIp forgebeeKeyPath (job.wallbeePaths or [ ]);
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
        # Shared by all nine job units: the per-job last-success stamps (mtime IS the
        # record). A unit's ExecMainExitTimestamp does not survive a reboot, so the
        # "when did this job last succeed" datum needs a file. hoststats ships the
        # stamps; the hub names the oldest.
        StateDirectory = "kopia-backup-stamps";
      };
      script = ''
        set -uo pipefail
        units="${units}"

        # Pre-flight (pod still UP): ride out a transient WAN/mesh blip BEFORE stopping anything.
        # The home WAN drops for ~1-2 min at fixed times (observed daily ~04:00 UTC — the line/ISP,
        # not the estate), collapsing the NetBird control plane so the mesh-IP-pinned kopia repo
        # briefly answers "no route to host". Wait (bounded) for the repo to be reachable so a blip
        # doesn't spuriously fail the snapshot — this implements ADR-0011's "orchestrator waits for
        # kopia to be reachable, resumable" clause. A real (>~4 min) outage still exits nonzero.
        ${step svc "ask"}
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

        # Restore-PRIOR-state (the ADR-0045 amendment to this ADR-0011 wrapper): capture what
        # is ACTIVE before stopping anything — the trap restarts ONLY those. A manual-start
        # game pod that the reaper (or the off-mode flip) stopped must never be resurrected by
        # the backup window; always-on services are active here, so their behavior is
        # unchanged. A unit that does not EXIST (off-mode removed it; a disabled world) is
        # tolerated: the frozen tree still snapshots, and backups_nightly stays green.
        was_active=""
        for p in $units; do
          if systemctl is-active --quiet "$p" 2>/dev/null; then was_active="$was_active $p"; fi
        done

        restart_pods() {
          if [ -n "$was_active" ]; then
            ${step svc "start"}
            echo "==> restarting previously-ACTIVE service unit(s):$was_active"
            systemctl start $was_active || echo "WARNING: failed to restart$was_active — investigate NOW" >&2
          else
            echo "==> no service unit was running before the snapshot — leaving stopped (ADR-0045)"
          fi
        }
        trap restart_pods EXIT

        rc=0
        if [ -n "$was_active" ]; then ${step svc "stop"}; fi
        for p in $units; do
          if systemctl cat "$p" >/dev/null 2>&1; then
            echo "==> stopping service unit: $p"
            if ! systemctl stop "$p"; then
              echo "ERROR: failed to stop $p — snapshot may be inconsistent" >&2; rc=1
            fi
          else
            echo "==> service unit $p does not exist (off-mode / disabled / resident elsewhere) — cold snapshot"
          fi
        done

        ${msa2Snapshots}
        ${nasTrigger}
        ${forgebeeTrigger}${wallbeeTrigger}
        if [ "$rc" -ne 0 ]; then echo "ERROR: one or more ${svc} snapshots FAILED" >&2; fi
        # Success stamp: the WHOLE job (every msa2 path, and the nas half if any) in one
        # clean window. Failure paths leave the old mtime standing — staleness is the signal.
        if [ "$rc" -eq 0 ]; then
          touch /var/lib/kopia-backup-stamps/${svc} || echo "WARNING: could not write the ${svc} success stamp" >&2
        fi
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
  # The guard that makes the silent live snapshot impossible rather than merely fixed
  # (enforce > default > document). `strandedJobs` is empty on a healthy tree;
  # a non-empty one means a job would resolve to a unit nothing declares, i.e. the
  # tolerant "cold snapshot" branch is about to run against a service that is UP.
  assertions = [{
    assertion = strandedJobs == [ ];
    message = ''
      manamesh.backups: ${lib.concatStringsSep ", " strandedJobs} declare msa2Paths but are
      neither a declared pod (manamesh.pods.<svc>) nor a declared container
      (containers.<svc>) on this host.

      Left alone the nightly job would stop a unit that does not exist, take the
      "cold snapshot" branch, and snapshot a LIVE tree while reporting success.

      Fix one of:
        * lane-2 service — declare manamesh.pods.<svc> (app/<svc>/compose.yaml), or
        * lane-1 service — declare containers.<svc>; if the CONTAINER name differs from
          the service name (the 11-char veth limit forced claude-usage -> claudeusage),
          the job key must match the container name, or
        * resident on another host — drop msa2Paths and trigger it there (the `forge`
          shape, ADR-0070 §10).
    '';
  }];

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

  # Private key for the msa2 -> forge-box snapshot trigger (forced command on forgebee, as on
  # forgepi before it — ADR-0070 §10, the nas idiom verbatim), and for wallbee's, which trusts the
  # same key behind its own forced command ([[watchtower-identity-backup]]). host_msa2 decrypts
  # unattended.
  sops.secrets.forgepi_backup_ssh_key = {
    sopsFile = ../../secrets/hosts/msa2-forgepi-backup.yaml;
    key = "ssh_key";
    mode = "0400";
  };

  # forgebee's host key, generated + staged at its install (2026-11-09) — the same key that is
  # its sops age identity (forgebee repo .sops.yaml `host_forgebee`, which this key converts to
  # by ssh-to-age, read 2026-11-09). Pinned for the trigger SSH.
  programs.ssh.knownHosts.forgebee-mesh = {
    hostNames = [ forgebeeMeshIp ];
    publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHji4JBAjEN0en70IGb7dRjWXWqWlRW1xCmiHGrD9d7h";
  };

  # wallbee's host key — its sops age identity too (wallbee repo .sops.yaml `host_wallbee`, which this
  # key converts to by ssh-to-age, read on the box 2026-11-12). Pinned for the trigger SSH.
  programs.ssh.knownHosts.wallbee-mesh = {
    hostNames = [ wallbeeMeshIp ];
    publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIMUPezb/5mPypQJbN4FhuwB2G7D9dJStYBvILNoJe20";
  };

  systemd.services = lib.mapAttrs' mkService jobs;
  systemd.timers = lib.mkIf cfg.enable (lib.mapAttrs' mkTimer jobs);

  # Where the jobs say their steps and msa2's snapshots their progress (progressDir above): RAM, so
  # no word from a run outlives the boot it ran in. kopia-snapshot makes it too, if it is missing.
  systemd.tmpfiles.rules = [ "d ${progressDir} 0755 root root -" ];
}
