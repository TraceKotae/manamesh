# modules/deploy-pull/retry-lib.nix — ONE derivation for the estate's bounded wait, so the
# lib and its harness have a single spelling no matter how many units source them.
#
# It exists because there are now two consumers (modules/deploy-pull.nix's pull loop and
# hosts/msa2/pibuilder-fetch.nix's Pi-lane copy) and a copy-pasted `runCommand` is a
# second place for the harness invocation to be dropped from — which is the one line that
# makes `nix flake check` and every host's converge fail on a broken bound. Import it;
# do not re-spell it.
#
#   forgeRetry = import ./deploy-pull/retry-lib.nix { inherit pkgs; };
#   . ${forgeRetry}/forge-retry.sh
{ pkgs }:
pkgs.runCommand "deploy-pull-forge-retry" { } ''
  bash ${./harness.sh} ${./forge-retry.sh}
  install -Dm444 ${./forge-retry.sh} $out/forge-retry.sh
''
