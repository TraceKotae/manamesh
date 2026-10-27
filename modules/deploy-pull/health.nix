# modules/deploy-pull/health.nix — the check a live switch must pass or be rolled back
# (deploy-pull.nix's header, "health-check + auto-rollback"), as a script of its own, proven
# at build: the script's checkPhase needs ./health-harness.sh to have passed every case, so a
# check that would read a failing line as healthy fails `nix flake check` on the gate and every
# host's own converge, never a landing (the apply-lib.nix mold). modules/deploy-pull.nix
# imports it; do not re-spell it.
#
# ⭐ EVERY LINE COUNTS ONLY WHERE THE LINES ARE THE SHELL'S OWN COMMANDS. Bash ignores errexit
# in a command run as an `if` condition, a `( set -e … )` subshell included, so from
# 2026-06-08 to 2026-10-27 the apply's `if ( set -e <lines> ) …; then healthy=1` was decided
# by its last line alone — msa2's NFS automount, nas's and kopia's storage mount — and sshd
# and the mesh client were checked on no host ([[deploy-health-check-last-line]]). A script
# run as a process of its own keeps its errexit whatever its caller's context, and its ERR
# trap names the line that failed, for the journal.
#
# ⭐ THE DRILL. While /run/manamesh-deploy-drill-unhealthy exists on a host, every live switch
# there fails this check at its first line, on purpose, and is rolled back and quarantined —
# the rollback fired on a real box. `touch` arms it, `rm` disarms it, a reboot clears /run.
# The quarantine it leaves is cleared by the next sha that moves the host's system, once the
# file is gone. A switch onto the generation already running is never rolled back, armed or
# not (deploy-pull.nix), so only a landing that changes the host's system fires it.
{ pkgs }:
let
  drill = "/run/manamesh-deploy-drill-unhealthy";

  text = drillFile: lines: ''
    #!${pkgs.runtimeShell}
    set -euo pipefail
    trap 'echo "line $LINENO failed (exit $?): $BASH_COMMAND"' ERR
    test ! -e ${drillFile}  # the drill (header of modules/deploy-pull/health.nix)
    ${lines}
  '';

  # The cases, built by the same `text` as the shipped script. A drill file that cannot
  # exist, except in the drill's own case, whose path the harness picks at build.
  fixture = name: drillFile: lines: pkgs.writeTextFile {
    name = "deploy-health-fixture-${name}";
    executable = true;
    text = text drillFile lines;
  };
  never = "/nonexistent/deploy-drill";
  fixtures = pkgs.linkFarm "deploy-health-fixtures" (map (f: { name = f.name; path = fixture f.name f.drill f.lines; }) [
    { name = "pass"; drill = never; lines = "true\ntrue\ntrue"; }
    { name = "first"; drill = never; lines = "test -e /nonexistent/first\ntrue\ntrue"; }
    { name = "middle"; drill = never; lines = "true\ntest -e /nonexistent/middle\ntrue"; }
    { name = "last"; drill = never; lines = "true\ntrue\ntest -e /nonexistent/last"; }
    { name = "one-line"; drill = never; lines = "test -e /nonexistent/a; true\ntrue"; }
    { name = "exit-code"; drill = never; lines = "true\nls /nonexistent/rc >/dev/null 2>&1\ntrue"; }
    { name = "pipeline"; drill = never; lines = "true\ntest -e /nonexistent/p | true\ntrue"; }
    { name = "drill"; drill = "\"$HEALTH_DRILL\""; lines = "true"; }
  ]);

  harness = pkgs.runCommand "deploy-health-harness" { } ''
    ${pkgs.bash}/bin/bash ${./health-harness.sh} ${fixtures}
    touch $out
  '';
in
lines: pkgs.writeTextFile {
  name = "manamesh-deploy-health";
  executable = true;
  text = text drill lines;
  checkPhase = ''
    ${pkgs.stdenv.shellDryRun} "$target"
    echo "health check proven at build: ${harness}"
  '';
}
