# ci/unit-scripts.nix — every unit script the flake's hosts run, lane-1 containers included, as
# [{ where = "<host>[/<container>]:<unit>.<field>"; text; }]: what ci/errexit-lint.py reads
# (checks.errexit-lint). NixOS starts each of these fields with `set -e`
# (nixos/lib/systemd-lib.nix, makeJobScript). The text is read without its store context: the
# lint reads words, and the check must not build every unit's closure to read them.
{ lib, nixosConfigurations }:
let
  fields = [ "script" "preStart" "postStart" "reload" "preStop" "postStop" ];
  ofUnits = where: services: lib.concatMap
    (n: lib.concatMap
      (f:
        let t = services.${n}.${f} or ""; in
        lib.optional (t != "") { where = "${where}${n}.${f}"; text = builtins.unsafeDiscardStringContext t; })
      fields)
    (builtins.attrNames services);
  host = h:
    let c = nixosConfigurations.${h}.config; in
    ofUnits "${h}:" c.systemd.services
    ++ lib.concatMap (m: ofUnits "${h}/${m}:" c.containers.${m}.config.systemd.services)
      (builtins.attrNames c.containers);
in
lib.concatMap host (builtins.attrNames nixosConfigurations)
