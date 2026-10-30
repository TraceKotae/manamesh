# modules/deploy-pull/apply-lib.nix — the apply's three questions (build_toplevel,
# same_generation, switch_allowed) and their harness as ONE derivation, the retry-lib.nix
# mold: the file the apply sources only exists if every branch passed, so a broken bound or a
# wrong answer fails `nix flake check` on the gate and every host's own converge, never a
# landing. modules/deploy-pull.nix imports it; do not re-spell it.
{ pkgs }:
pkgs.runCommand "deploy-pull-apply-lib" { } ''
  bash ${./apply-harness.sh} ${./apply-lib.sh}
  install -Dm444 ${./apply-lib.sh} $out/apply-lib.sh
''
