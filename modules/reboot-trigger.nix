{ config, lib, pkgs, ... }:
# modules/reboot-trigger.nix — the press's reboot lane onto a wave host
# ([[update-one-press]] MR 2, points 5.6–5.7 of the sequence; ADR-0073).
#
# msa2's update job reboots nas and kopia in order and watches each come back. The
# lane is the kopiatrigger mold (hosts/nas/backups.nix) verbatim in spirit: a
# dedicated user whose SSH key forces a single dispatch script — ANY auth can do
# nothing but ask `status` or `reboot` (validated allowlist + scoped sudo). No
# shell, no other reach.
#
#   status  -> key=value lines the press parses: booted toplevel, the deploy loop's
#              staged/staged_top/applied state files, and the tank pool's health.
#              The press captures staged_top BEFORE rebooting and waits until
#              booted equals it — "back" is a measured claim, never a ping.
#   reboot  -> systemctl reboot, activating whatever `boot` staged (ADR-0021 /
#              the press's stage-only marker in modules/deploy-pull.nix).
#
# NOT enabled on msa2: it reboots itself last (point 5.8), locally.
let
  cfg = config.manamesh.rebootTrigger;
  stateDir = "${config.manamesh.deployPull.workDir}/state";
  systemctl = "/run/current-system/sw/bin/systemctl";

  # State files + zpool need root; the forced command sudo-runs exactly this script.
  # Absolute paths throughout — a sudo-run script gets no PATH promises (the
  # kopiatrigger mold's own discipline: it calls systemctl absolute too).
  statusScript = pkgs.writeShellScript "reboot-trigger-status" ''
    set -u
    echo "booted=$(${pkgs.coreutils}/bin/readlink -f /run/booted-system)"
    # The current generation: with `booted`, this is what tells a NO-OP landing (a
    # press whose lock bump changes nothing on this host builds the very toplevel the
    # host is running — profile == booted, nothing staged, nothing to red about;
    # measured 2026-08-18, nas, the second press) from a REAL live activation.
    echo "profile=$(${pkgs.coreutils}/bin/readlink -f /nix/var/nix/profiles/system)"
    # For a no-op host "booted == expected" is true BEFORE its reboot too — "it came
    # back" must mean the boot id CHANGED, or the wave would pass without a reboot.
    echo "boot_id=$(${pkgs.coreutils}/bin/cat /proc/sys/kernel/random/boot_id)"
    echo "staged=$(${pkgs.coreutils}/bin/cat ${stateDir}/staged 2>/dev/null || true)"
    echo "staged_top=$(${pkgs.coreutils}/bin/cat ${stateDir}/staged_top 2>/dev/null || true)"
    echo "applied=$(${pkgs.coreutils}/bin/cat ${stateDir}/applied 2>/dev/null || true)"
    # A landing this host ROLLED BACK: the press reds on it at once instead of waiting
    # out its stage bound (2026-09-03 — msa2 sat quarantined for an hour as `pending`).
    echo "quarantined=$(${pkgs.coreutils}/bin/cat ${stateDir}/quarantined 2>/dev/null || true)"
    echo "pool=$(/run/current-system/sw/bin/zpool list -H -o health tank 2>/dev/null || echo none)"
  '';

  dispatch = pkgs.writeShellScript "reboot-trigger-dispatch" ''
    set -u
    cmd="''${SSH_ORIGINAL_COMMAND:-}"
    case "$cmd" in
      status) exec sudo ${statusScript} ;;
      reboot) exec sudo ${systemctl} reboot ;;
      *) echo "reboot-trigger: rejected request '$cmd'" >&2; exit 2 ;;
    esac
  '';
in
{
  options.manamesh.rebootTrigger = {
    enable = lib.mkEnableOption "the press's status/reboot SSH lane (points 5.6–5.7, [[update-one-press]])";

    authorizedKey = lib.mkOption {
      type = lib.types.str;
      description = ''
        msa2's reboot-trigger PUBLIC key (private half: sops,
        secrets/hosts/msa2-reboot.yaml, read by hosts/msa2/update-press.nix).
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    users.users.reboottrigger = {
      isNormalUser = true;
      description = "msa2-driven press reboot/status trigger ([[update-one-press]] MR 2)";
      shell = pkgs.bash; # sshd runs the forced command via the login shell
      # LOAD-BEARING, not tidiness (measured 2026-08-23, kopia self-quarantined a press
      # landing): the press polls `status` down this lane every 30 s while it waits at
      # point 4-staged, and every login starts and stops `user@<uid>.service` (measured
      # on kopia: 23 logins in 25 min, manager up ~11 s / down ~19 s per cycle).
      # `switch-to-configuration` runs USER ACTIVATION for every live user manager and
      # fails the WHOLE switch with status 4 if one is mid-teardown — kopia hit exactly
      # that ("Failed to restart nixos-activation.service: Connection is closed" ->
      # "warning: user activation for reboottrigger failed" -> status 4), deploy-pull
      # rolled back and quarantined the sha, and the press then waited out its 60-min
      # 4-staged budget for a host that would never report. Lingering keeps the manager
      # up permanently, so there is no teardown window to race. Control experiment: with
      # the press stopped, the identical switch succeeded in 3.8 s.
      linger = true;
      openssh.authorizedKeys.keys = [
        # restrict = no pty/X11/agent/port-forwarding; command= overrides the client's request.
        ''restrict,command="${dispatch}" ${cfg.authorizedKey}''
      ];
    };

    # Scoped sudo: exactly the status read and the reboot, nothing else.
    security.sudo.extraRules = [{
      users = [ "reboottrigger" ];
      commands = [
        { command = "${statusScript}"; options = [ "NOPASSWD" ]; }
        { command = "${systemctl} reboot"; options = [ "NOPASSWD" ]; }
      ];
    }];
  };
}
