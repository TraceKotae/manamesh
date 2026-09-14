# modules/follow/default.nix — ONE derivation for `manamesh-follow`, the estate's rule for
# waiting on a download: it ends on its own result, on a stall (under 1 MiB in 10 min on the
# unit's own byte counter), or on a ceiling — never on a clock sized for a line
# ([[press-one-run]] session 2; the why is follow.py's header). The self-test runs HERE, at
# build, so a broken stall rule fails `nix flake check` and the host's converge, never the
# download it was meant to stop. Consumers: the update press's prefetches
# (hosts/msa2/update-press.nix) and msa2's Pi fetch (hosts/msa2/pibuilder-fetch.nix).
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
