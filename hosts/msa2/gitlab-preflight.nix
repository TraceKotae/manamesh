# hosts/msa2/gitlab-preflight.nix — wire the gitlab-ee one-way door into msa2's deploy
# ([[gitlab-pod-lane]] PR 3). All the reasoning lives in the script's header; what belongs
# HERE is why the wiring looks like this.
#
# The script is a FILE rather than inline `text = ''…''` (this repo's usual shape) for the
# reason PR 2's `ci/gitlab-upgrade-ticket.sh` is one: its seeded case matrix has to run in
# the gate, on the exact text the host executes. An inline heredoc can only be tested by a
# copy, and a copy is what drifts.
#
# `writeShellApplication`, not `writeShellScript`: it shellchecks at build time (so
# `nix flake check` — which BUILDS msa2's toplevel — is also the script's linter) and it
# pins the runtime PATH. docker/systemctl are deliberately NOT in runtimeInputs: they are
# system-profile tools, and the script appends /run/current-system/sw/bin itself, exactly
# as forgepi's preflight does.
{ pkgs, lib, ... }:
let
  preflight = pkgs.writeShellApplication {
    name = "manamesh-gitlab-preflight";
    runtimeInputs = [ pkgs.coreutils pkgs.gnugrep pkgs.git ];
    text = builtins.readFile ./gitlab-upgrade-preflight.sh;
  };
in
{
  manamesh.deployPull.preSwitchHook = lib.getExe preflight;

  # On the box for the drill — `manamesh-gitlab-preflight --drill` is how the seat gets
  # proven (and `--self-test` how the logic does) without waiting for a real gitlab bump.
  environment.systemPackages = [ preflight ];
}
