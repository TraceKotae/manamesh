# ci/unit-path.nix — the PATH tooth's two checks ([[unit-script-set-e-lint]], ci/unit-path-lint.py).
# `unit-path` reads the built systems of the flake's hosts and their lane-1 containers — the
# toplevels the gate builds as checks anyway — and resolves every command word of every shell text
# a declared service runs on the PATH its unit runs with. `unit-path-seeds` proves the teeth with no
# host built: the self-test, and the services of ci/unit-path-fixture/ in a system of their own,
# which must red the lint as six hits by name and no more — five of them reach their program
# another way — or the gate lost its teeth.
{ pkgs, lib, nixosConfigurations }:
let
  lint = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [ ./unit-path-lint.py ./errexit-lint.py ];
  };
  # Each system as the lint reads it: its toplevel, store context kept so the sandbox holds every
  # directory a unit's PATH names; the services its configuration declares; the setuid wrappers
  # /run/wrappers/bin will hold. A host's lane-1 containers are systems of their own.
  systems = configs: pkgs.writeText "unit-systems.json" (builtins.toJSON (lib.concatMap
    (h:
      let
        c = configs.${h}.config;
        system = name: toplevel: cfg: {
          inherit name toplevel;
          units = map (n: "${n}.service") (builtins.attrNames (lib.filterAttrs (_: s: s.enable) cfg.systemd.services));
          wrappers = builtins.attrNames cfg.security.wrappers;
        };
      in
      [ (system h c.system.build.toplevel c) ]
      ++ map (m: system "${h}/${m}" c.containers.${m}.path c.containers.${m}.config) (builtins.attrNames c.containers))
    (builtins.attrNames configs)));
  # The bash on PATH is the units' own, whose builtins the lint reads: runtimeShellPackage (pkgs.bash
  # is the interactive one, which has compgen and bind besides).
  check = name: script: pkgs.runCommand name
    { nativeBuildInputs = [ pkgs.python3 pkgs.shfmt pkgs.runtimeShellPackage ]; }
    (script + "touch $out\n");
  seed = lib.nixosSystem {
    system = "x86_64-linux";
    modules = [ ./unit-path-fixture/seed.nix ];
  };
  want = pkgs.writeText "unit-path-seeded" ''
    seed-awk.service awk
    seed-dash-c.service jq
    seed-execstart.service jq
    seed-library.service tar
    seed-store-path.service bin/no-such-tool
    seed-wrapped.service jq
  '';
in
{
  unit-path = check "unit-path" ''
    python3 ${lint}/unit-path-lint.py --systems ${systems nixosConfigurations}
  '';
  unit-path-seeds = check "unit-path-seeds" ''
    python3 ${lint}/unit-path-lint.py --self-test
    rc=0; python3 ${lint}/unit-path-lint.py --systems ${systems { inherit seed; }} > seeded.txt || rc=$?
    cat seeded.txt
    sed -nE 's#^seed:([^ ]+) .*: path — ([^ ]+) — .*#\1 \2#p' seeded.txt | sed -E 's#/nix/store/[^/]+/##' | sort > got
    if [ "$rc" != 1 ] || ! sort ${want} | cmp -s - got; then
      echo "ERROR: the seeded services did not red the lint as six hits by name and no more (exit $rc) — the gate lost its teeth"
      cat got
      exit 1
    fi
  '';
}
