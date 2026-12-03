{ config, lib, pkgs, ... }:
# hosts/nas/backups.nix — the nas-resident Kopia snapshot side (ADR-0011 Phase 9).
#
# Nextcloud/GitLab/Matrix bulk lives on the NAS tank and is FAR too large to hop through
# msa2, so a kopia client runs HERE and snapshots /tank/<svc> directly nas -> kopia
# (ADR-0011). One oneshot `kopia-backup-nas-<svc>.service` per service with nasPaths.
#
# msa2 orchestrates: it stops the pod, then triggers the right unit here over SSH and
# WAITS for it (same pod-stopped window = the restore pair), then restarts the pod. The
# trigger is least-privilege, in the shape the retired reaper's user set (ADR-0026): a `kopiatrigger` user
# whose key forces a single dispatch script — ANY auth can do nothing but run exactly one
# of these snapshot units (validated allowlist + scoped sudo). No shell, no other reach.
let
  jobs = config.manamesh.backups.jobs;
  nasJobs = lib.filterAttrs (_: j: j.nasPaths != [ ]) jobs;
  nasServices = lib.attrNames nasJobs; # [ "gitlab" "matrix" "nextcloud" ]

  # msa2's backup-trigger public key (private half: sops, secrets/hosts/msa2-nas-backup.yaml).
  msa2BackupPubKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJP+8328BGqQWQwXRMxQBzmmqlzmfSFYAXkD/ZftuF1T msa2-nas-backup-trigger";
  systemctl = "/run/current-system/sw/bin/systemctl";

  # Forced command: the requested service arrives as $SSH_ORIGINAL_COMMAND; validate it
  # against the allowlist, then run that service's nas snapshot unit with --wait (blocks +
  # propagates the unit's exit code straight back to msa2's ssh).
  dispatch = pkgs.writeShellScript "kopia-backup-trigger" ''
    set -u
    svc="''${SSH_ORIGINAL_COMMAND:-}"
    case "$svc" in
      ${lib.concatStringsSep "|" nasServices}) ;;
      *) echo "kopia-backup-trigger: rejected request '$svc'" >&2; exit 2 ;;
    esac
    exec sudo ${systemctl} start --wait "kopia-backup-nas-$svc.service"
  '';

  # How far each nas snapshot is, for the wall ([[kopia-backup-progress]], ADR-0011's amendment of
  # 2026-12-02): `kopia-snapshot` (estate-lib's kopia-snapshot.sh) writes it onto the tank's root
  # dataset, beside the pool's own numbers (hosts/nas/hubstats.nix) — outside every source a job
  # takes, and read by msa2's hoststats over the mount it already has: no new port, no policy, no
  # secret. Measured 2026-12-02: msa2 saw each rewrite within the writer's own second.
  progressDir = "/tank/.hubstats/kopia-progress";
  snap = "${config.manamesh.kopiaClient.snapshot}/bin/kopia-snapshot";

  mkNasService = svc: job:
    let
      # "Which of how many" counts the whole job, msa2's sources first (hosts/msa2/backups.nix
      # numbers them 1..m from the same table), so the wall reads one count across both boxes.
      offset = lib.length job.msa2Paths;
      parts = toString (offset + lib.length job.nasPaths
        + lib.length (job.forgebeePaths or [ ]) + lib.length (job.wallbeePaths or [ ]));
      nasSnapshots = lib.concatImapStringsSep "\n" (i: p: ''
        echo "==> snapshot root@nas:${p}"
        ${snap} --job ${svc} --dir ${progressDir} --part ${toString (offset + i)}/${parts} ${lib.escapeShellArg p} || rc=1
      '') job.nasPaths;
    in
    lib.nameValuePair "kopia-backup-nas-${svc}" {
      description = "Kopia backup (nas-resident): ${svc} (ADR-0011)";
      requires = [ "kopia-connect.service" ];
      after = [ "kopia-connect.service" ];
      path = [ config.manamesh.kopiaClient.package pkgs.kopia ];
      serviceConfig = {
        Type = "oneshot"; # NOT RemainAfterExit — `systemctl start --wait` must block + propagate
        TimeoutStartSec = "infinity"; # first full /tank/nextcloud (647G) is hours by design
      };
      script = ''
        set -uo pipefail
        rc=0
        ${nasSnapshots}
        [ "$rc" -eq 0 ] || echo "ERROR: one or more ${svc} nas snapshots FAILED" >&2
        exit $rc
      '';
    };
in
{
  systemd.services = lib.mapAttrs' mkNasService nasJobs;

  users.users.kopiatrigger = {
    isNormalUser = true;
    description = "msa2-driven Kopia snapshot trigger (ADR-0011 Phase 9)";
    shell = pkgs.bash; # sshd runs the forced command via the login shell
    # msa2's backups log in here on a schedule (three manager starts a day, measured
    # 2026-09-10), so it lingers: no login's teardown can race a switch
    # ([[deploy-switch-session-race]]; modules/deploy-pull.nix asserts it).
    linger = true;
    openssh.authorizedKeys.keys = [
      # restrict = no pty/X11/agent/port-forwarding; command= overrides the client's request.
      ''restrict,command="${dispatch}" ${msa2BackupPubKey}''
    ];
  };

  # Scoped sudo: kopiatrigger may start exactly these snapshot units, nothing else.
  security.sudo.extraRules = [{
    users = [ "kopiatrigger" ];
    commands = map
      (svc: {
        command = "${systemctl} start --wait kopia-backup-nas-${svc}.service";
        options = [ "NOPASSWD" ];
      })
      nasServices;
  }];
}
