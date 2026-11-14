# Poweroff-only SSH identity for the reaper Pi (ADR-0026). The break-glass kill
# switch (the retired reaper Pi, ADR-0026) authenticated as `reaper`; the forced command makes
# ANY successful auth exactly ONE command — no shell, no pty, no forwarding, nothing
# else. The matching sudo rule is scoped to that single command.
#
# ⭐ 2026-09-05 ([[msa2-safe-reboot]]): that one command is no longer a bare
# `systemctl poweroff`. It starts `manamesh-safe-poweroff.service`, which stops every
# service, drops the wall and the pager, flushes, and only then powers the box off
# (modules/safe-stop.nix). The CAPABILITY is unchanged — still exactly one command,
# still no arguments honored, still no shell — only what "poweroff" MEANS on the host.
# The reason it moved: the 2026-09-05 armed drill hit msa2's 30 s shutdown `sync`
# timeout and then spent ~4.5 further minutes flushing per unmount with journald
# already dead, against a prepared 36-92 s. `--no-block` so the stop cannot be killed
# by a dropped ssh session, and the unit's own `ExecStopPost` carries the poweroff, so
# a stop that fails, hangs or is SIGKILLed still powers the box off — a kill that
# could be blocked is not a kill switch.
#
# NEVER test-authenticate with the reaper key against a live host — any auth IS the
# shutdown. Verify statically or via a drill:
#
#   ssh root@<host> cat /etc/ssh/authorized_keys.d/reaper
#
# ⚠ NOT `~reaper/.ssh/authorized_keys` — NixOS writes `openssh.authorizedKeys.keys` to
# /etc/ssh/authorized_keys.d/<user>, and that home path does not exist (measured on
# msa2 2026-09-05). Both are in sshd's AuthorizedKeysFile, so the read that was
# documented for four months returned "No such file" — a false negative on the ONLY
# check this key is allowed to have.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.reaperTarget;
  # The unit name, not a store path: authorized_keys and sudoers then stay BYTE
  # STABLE across every rebuild that touches the script behind it. A break-glass
  # entry that churns is one nobody can eyeball against yesterday.
  killCmd = "/run/current-system/sw/bin/systemctl start --no-block manamesh-safe-poweroff.service";
in
{
  options.manamesh.reaperTarget = {
    enable = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Accept the reaper's poweroff-only SSH identity on this host.";
    };
    publicKey = lib.mkOption {
      type = lib.types.str;
      default = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILSKPzwjFWblha1Lh5KfVs5v9B7ALHSRISRkoTZKYrLN reaper@rpi3";
      description = "The reaper Pi's SSH public key (the private half exists only on the Pi's SD card).";
    };
  };

  config = lib.mkIf cfg.enable {
    # The forced command names a UNIT. If that unit is not declared on this host, any
    # auth with the reaper key runs nothing, exits, and leaves the host UP — while the
    # mission logs `poweroff sent`, waits out the deadline and kills the next host in
    # the order. Refuse at eval rather than discover it during a mission.
    assertions = [
      {
        assertion = config.systemd.services ? "manamesh-safe-poweroff";
        message = "reaper-target: the forced command starts "
          + "manamesh-safe-poweroff.service, which this host does not declare. Import "
          + "modules/safe-stop.nix, or the break-glass kill would authenticate, do "
          + "nothing, and let the mission take the NEXT host down under a live one "
          + "(ADR-0021, ADR-0026).";
      }
    ];

    users.users.reaper = {
      isNormalUser = true;
      description = "break-glass poweroff-only identity (ADR-0026)";
      shell = pkgs.bash; # sshd runs the forced command via the login shell
      # Lingers because every account ssh can reach does (modules/deploy-pull.nix asserts
      # it, [[deploy-switch-session-race]]). This one's only login powers the host off, so
      # its own race is moot; one rule with no exception list is the point.
      linger = true;
      openssh.authorizedKeys.keys = [
        # `restrict` = no pty/X11/agent/port-forwarding; `command=` overrides whatever
        # the client asked to run.
        ''restrict,command="sudo ${killCmd}" ${cfg.publicKey}''
      ];
    };

    security.sudo.extraRules = [
      {
        users = [ "reaper" ];
        commands = [
          {
            command = killCmd;
            options = [ "NOPASSWD" ];
          }
        ];
      }
    ];
  };
}
