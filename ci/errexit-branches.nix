# ci/errexit-branches.nix — each unit the 2026-10-08 sweep found, and msa2's publisher with the same
# reads, run from its own evaluated text under the unit's `set -e` (./as-unit-script.nix), into the
# failure its guard was written for:
# it must take the branch written for that failure ([[unit-script-set-e-lint]]). Until
# 2026-10-27 errexit ended each of them at the assignment before that branch. ./errexit-branches.sh
# holds the stubs and the cases; here the text is taken from the host and its absolute paths —
# the push token, the two checkers — become the stubs'. Everything else is reached through PATH,
# where the stubs stand first.
{ pkgs, lib, nixosConfigurations }:
let
  asUnitScript = import ./as-unit-script.nix { inherit pkgs; };
  stubbed = text: lib.foldl'
    (acc: r: lib.concatStrings (map (x: if builtins.isList x then r.to else x) (builtins.split r.re acc)))
    text
    [
      { re = "/run/secrets/GATUS_PUSH_TOKEN"; to = "$STUB_DIR/token"; }
      { re = "/var/lib/edgewalk-nix-gc/receipt.json"; to = "$STUB_DIR/receipt.json"; }
      { re = "/nix/store/[a-z0-9]{32}-recording-lane-check/bin/recording-lane-check"; to = "$STUB_DIR/bin/recording-lane-check"; }
      { re = "/nix/store/[a-z0-9]{32}-python3-[^/]+/bin/python3"; to = "$STUB_DIR/bin/python3"; }
    ];
  under = host: unit: {
    name = "${host}-${unit}";
    path = asUnitScript "${host}-${unit}-under-test"
      (stubbed (builtins.unsafeDiscardStringContext nixosConfigurations.${host}.config.systemd.services.${unit}.script));
  };
  units = pkgs.linkFarm "errexit-branch-units" [
    (under "nas" "health-publisher")
    (under "kopia" "health-publisher")
    (under "msa2" "health-publisher")
    (under "msa2" "recording-lane-reporter")
    (under "msa2" "silverbullet-spaces")
    (under "msa2" "silverbullet-users")
    (under "msa2" "silverbullet-users-hourly")
    (under "msa2" "ytqueue-lane-reporter")
    (under "msa2" "gitlab-mirror-watch")
  ];
in
pkgs.runCommand "errexit-branches" { } ''
  ${pkgs.bash}/bin/bash ${./errexit-branches.sh} ${units}
  touch $out
''
