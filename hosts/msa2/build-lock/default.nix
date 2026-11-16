# hosts/msa2/build-lock — msa2's one build lock as a shell library, with the harness that
# fires each of its endings where the library is built (the estate's bounded wait is shipped
# the same way: modules/deploy-pull/retry-lib.nix). What the lock is and why there is one:
# build-lock.sh's header.
#
#   buildLock = import ./build-lock { inherit pkgs; };
#   . ${buildLock}/build-lock.sh
{ pkgs }:
pkgs.runCommand "msa2-build-lock" { nativeBuildInputs = [ pkgs.util-linux pkgs.coreutils pkgs.gnugrep ]; } ''
  bash ${./harness.sh} ${./build-lock.sh}
  install -Dm444 ${./build-lock.sh} $out/build-lock.sh
''
