# hosts/msa2/silverbullet-sync-fence.nix — silverbullet-sync's fence as THIS box renders it
# (app/silverbullet-sync/fence.nix has the rules and why).
#
# One wiring for its two readers, so they cannot be handed different rules: services.nix gives
# the pod's `fence` seat the script, and silverbullet-sync-reporter.nix holds the live namespace
# to the same rules as data. The mesh's address space is the container fence's own option — the
# pod's fence and the host's read one value.
{ config, pkgs }:
import ../../app/silverbullet-sync/fence.nix {
  inherit pkgs;
  meshSpaces = config.manamesh.containerEgress.meshSpaces;
}
