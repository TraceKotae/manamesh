# modules/follow/default.nix — ONE derivation for `manamesh-follow`, the estate's rule for
# waiting on a download: it ends on its own result, on a stall (under 1 MiB in 10 min on the
# unit's own byte counter), or on a ceiling — never on a clock sized for a line
# ([[press-one-run]] session 2; the why is follow.py's header). The self-test runs HERE, at
# build, so a broken stall rule fails `nix flake check` and the host's converge, never the
# download it was meant to stop. Its consumer: every download the press's rules start in a
# walk of part 1 (hosts/msa2/press.nix, `pinsTools`).
#
#   follow = import ../../modules/follow { inherit pkgs; };
#   ${follow}/bin/manamesh-follow --what LABEL [--max S] [--report F] -- CMD …
{ pkgs }:
pkgs.runCommand "manamesh-follow"
  { nativeBuildInputs = [ pkgs.makeWrapper pkgs.python3 pkgs.bash ]; } ''
    python3 ${./follow.py} --self-test
    # The interpreter is named, not found: a `#!/usr/bin/env` shebang does not resolve in
    # a build sandbox, where the press's own self-test runs this tool.
    makeWrapper ${pkgs.python3}/bin/python3 $out/bin/manamesh-follow \
      --add-flags ${./follow.py} \
      --prefix PATH : ${pkgs.lib.makeBinPath [ pkgs.systemd ]}
  ''
