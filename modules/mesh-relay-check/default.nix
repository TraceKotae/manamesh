# modules/mesh-relay-check — the look behind the row mesh_relays ([[mesh-relay-row]]), shared by
# msa2's reporter (hosts/msa2/mesh-relay-reporter.nix) and the facts each other box writes for it
# (modules/mesh-relay-facts.nix), so every box is read the same way. What each answer means, and
# the suite that fires every one of them (checks.mesh-relay-check-tests): ./mesh_relay_check.py.
{ pkgs, lib }:
{
  # Two names from operators apart, so one zone's outage is not read as the box's lookup.
  probeNames = [ "cache.nixos.org" "github.com" ];

  # The checker, with the tools its reads call on its PATH — `path` names them for the box it
  # runs on: msa2's look enters pods and lane-1 containers, a box's facts only ask resolved.
  package = path: pkgs.runCommand "mesh-relay-check" { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
    install -Dm755 ${./mesh_relay_check.py} $out/bin/mesh-relay-check
    wrapProgram $out/bin/mesh-relay-check \
      --prefix PATH : ${lib.makeBinPath ([ pkgs.python3 ] ++ path)}
  '';
}
