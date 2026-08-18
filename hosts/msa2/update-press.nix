# hosts/msa2/update-press.nix — manamesh-update.service: the one-press update job
# ([[update-one-press]], ADR-0073/0075).
#
# MR 1 shipped points 0-4 (press -> one MR -> gate -> sha-pinned squash merge -> deploy
# advanced). MR 2 adds the orchestration ladder: the squash commit carries the stage-only
# marker (modules/deploy-pull.nix stages the landing on every host — nothing activates),
# then points 5.1-5.8 run serially (pods stop, ntfy + everything else backed up, reboot
# waves nas -> kopia -> msa2) and manamesh-update-resume.service finishes point 6 after
# msa2's own reboot. The hub button (point 1's front half) is MR 3 — until then the press
# is `systemctl start manamesh-update` by hand.
#
# Failure visibility (Daniel, 2026-08-18 — no dedicated dead-man row): every phase is a
# real unit whose failure is fatal — the press unit for points 0-5.8, the resume unit for
# the post-reboot tail — so a death lands in `systemctl --failed`, which the health
# publisher relays as a red `hosts_msa2`; the state file names WHICH point died and why,
# and hoststats relays it to the hub. Gatus already covers the host-death case.
#
# The credential is a project access token on architecture/manamesh — Maintainer, `api`
# scope, name `update-press` — because this unit IS the merger by design; the
# pipeline-must-succeed FF gate stays the safety boundary
# (secrets/hosts/msa2-forge-update.yaml, key `forge_update_token`). The reboot lane's
# ssh key is secrets/hosts/msa2-reboot.yaml (public halves on nas/kopia,
# modules/reboot-trigger.nix).
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.updatePress;

  src = ./update-press;

  update-press = pkgs.runCommand "update-press"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/update-press.py $out/bin/update-press
      wrapProgram $out/bin/update-press \
        --prefix PATH : ${lib.makeBinPath
          [ pkgs.python3 pkgs.git pkgs.nix pkgs.coreutils pkgs.openssh
            config.systemd.package ]}
    '';

  # 5.2's stop list, baked at EVAL from config.manamesh.pods (the backups.nix
  # podUnitsFor idiom) — never a runtime glob: oneshot+RemainAfterExit units report
  # zero `running` on a healthy msa2 (docs/runbook-reboot-round.md). The hub (the
  # wall) and ntfy (the pager — 5.3's backup unit owns its stop/restart) stay up;
  # the script re-asserts that exclusion at runtime before touching anything.
  podStopUnits = lib.concatLists (lib.mapAttrsToList
    (name: pod:
      if pod.instances == { }
      then [ "manamesh-pod-${name}.service" ]
      else map (i: "manamesh-pod-${name}-${i}.service")
        (lib.attrNames (lib.filterAttrs (_: i: i.enable) pod.instances)))
    (lib.filterAttrs (name: pod: pod.enable && !(lib.elem name [ "hub" "ntfy" ]))
      config.manamesh.pods));

  # 5.4's job list: every kopia job except ntfy (point 5.3's own step).
  backupJobs = lib.filter (n: n != "ntfy")
    (lib.attrNames config.manamesh.backups.jobs);

  # One environment for both units — the resume tail is the same script (--resume)
  # continuing the same state file, so the contract must be identical.
  pressEnv = {
    HOME = "/root";
    FORGE_URL = "https://forge.manamesh.org";
    FORGE_PROJECT = "architecture/manamesh";
    FORGE_REPO_URL = "https://forge.manamesh.org/architecture/manamesh.git";
    TOKEN_FILE = config.sops.secrets.forge_update_token.path;
    STATE_FILE = "/var/lib/manamesh-update/state.json";
    WORK_DIR = "/var/lib/manamesh-update/repo";
    NTFY_TOPIC = "https://ntfy.manamesh.org/manamesh-update";
    # Point 0's kopia probe: TCP reach of the repo server (ADR-0073 rule 12's v1
    # form). Same mesh-IP pin as modules/kopia-client.nix — the script also parses
    # the reboot lane's kopia address out of this URL (one pin, two uses).
    KOPIA_SERVER = config.manamesh.kopiaClient.serverAddress;
    # The stage-only marker — read from the SAME option deploy-pull greps, so the
    # writer (this job's squash message) and the reader cannot drift.
    PRESS_MARKER = config.manamesh.deployPull.pressStageMarker;
    POD_STOP_UNITS = lib.concatStringsSep " " podStopUnits;
    BACKUP_JOBS = lib.concatStringsSep " " backupJobs;
    # The reboot lane (points 5.6-5.7): forced-command `status`/`reboot` on nas and
    # kopia (modules/reboot-trigger.nix). nas mesh IP = the backups.nix pin; re-pin
    # both together if nas re-enrolls.
    REBOOT_KEY_FILE = config.sops.secrets.reboot_trigger_key.path;
    NAS_ADDR = "100.94.1.94";
    DEPLOY_STATE_DIR = "${config.manamesh.deployPull.workDir}/state";
    # Point 6's estate-green read: the same Pi IP:port the push side uses
    # (modules/deploy-pull.nix reportScript). GET measured from msa2 2026-08-18.
    GATUS_API = "http://100.94.131.135:8080/api/v1";
    # Lazy credential helper (the deploy-pull idiom): git reads the helper's
    # stdout, so the token never enters argv or the environment — only the path
    # does. Any non-blank username works for a project access token over HTTPS.
    GIT_CONFIG_COUNT = "1";
    GIT_CONFIG_KEY_0 = "credential.helper";
    GIT_CONFIG_VALUE_0 =
      "!f() { echo \"username=update-press\"; echo \"password=$(cat ${config.sops.secrets.forge_update_token.path})\"; }; f";
  };
in
{
  options.manamesh.updatePress = {
    enable = lib.mkEnableOption "the one-press update job ([[update-one-press]])";
  };

  config = lib.mkIf cfg.enable {
    sops.secrets.forge_update_token.sopsFile = ../../secrets/hosts/msa2-forge-update.yaml;
    sops.secrets.reboot_trigger_key = {
      sopsFile = ../../secrets/hosts/msa2-reboot.yaml;
      key = "ssh_key";
      mode = "0400";
    };

    # kopia's host key, read live 2026-08-18 (root@kopia:/etc/ssh/ssh_host_ed25519_key.pub)
    # — pinned for the reboot lane's StrictHostKeyChecking=yes; nas + forgepi are already
    # pinned in hosts/msa2/backups.nix. Re-read + re-pin if kopia is ever reinstalled.
    programs.ssh.knownHosts.kopia-mesh = {
      hostNames = [ "100.94.4.51" ];
      publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFsrPzBQ9rwIC4+YFIXA+DXn4ZZ9tsM04puFquQMhAeT";
    };

    environment.systemPackages = [ update-press ];

    systemd.services.manamesh-update = {
      description = "manamesh one-press update: resolve, gate, merge, ladder (points 0-5.8)";
      # Never let a switch restart this unit mid-run (the deploy-pull lesson): the
      # press's own landing changes this very module, and switch-to-configuration
      # would otherwise kill the run between merge and receipt.
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      environment = pressEnv;
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "manamesh-update";
        # resolve + gate + stage-wait + backups + waves, each bounded tighter than
        # this ceiling inside the script (worst honest sum ~3.5 h).
        TimeoutStartSec = "4h";
        ExecStart = "${update-press}/bin/update-press";
      };
      # No wantedBy, no timer: started by the press alone. The timer arrives only
      # behind [[boot-counting]] (ADR-0073 — it gates the timer, not the button).
    };

    # The post-reboot resume tail (point 6): runs at EVERY boot; a boot with no run
    # parked at 5.8-reboot is a silent no-op (self-tested routing). This unit failing
    # IS the decided failure channel for "died after the reboot" — a real failing
    # unit, never a fire-and-forget script (the task file's condition).
    systemd.services.manamesh-update-resume = {
      description = "manamesh one-press update: post-reboot resume tail (point 6)";
      restartIfChanged = false;
      wantedBy = [ "multi-user.target" ];
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      environment = pressEnv;
      serviceConfig = {
        Type = "oneshot";
        # finalize (25) + pods (20) + Gatus drain (30) + margin.
        TimeoutStartSec = "2h";
        ExecStart = "${update-press}/bin/update-press --resume";
      };
    };
  };
}
