# ci/as-unit-script.nix — a unit script's text built the way NixOS runs it, for a test to run:
# `set -e` first (nixos/lib/systemd-lib.nix, makeJobScript). A test that wraps the text in a bare
# writeShellScript runs it without errexit, and passes a script that dies in its unit — the reporter
# tests did until 2026-10-27 ([[unit-script-set-e-lint]]). A text that ships as an ExecStart script
# of its own is tested as itself, not through this.
{ pkgs }:
name: text: pkgs.writeShellScript name ''
  set -e

  ${text}
''
