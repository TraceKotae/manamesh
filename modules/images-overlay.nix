# modules/images-overlay.nix — what makes a package set the images' set ([[images-own-pin]], ADR-0080's
# amendment of 2026-11-23). flake.nix builds `imagePkgs` from the images' own nixpkgs with this
# overlay, every image recipe is called with that set, and the pod module and the CI image loader
# refuse at eval an image that does not carry its mark (modules/service-pod.nix,
# hosts/msa2/ci-images.nix) — so a recipe called with the hosts' set reds the gate instead of moving
# with the next release bump of the hosts.
#
# The mark is `packageSet = "images"` on the value each image builder returns. It is an attribute of
# the nix value, not of the derivation — `//` on a derivation adds nothing to what it builds — so the
# mark changes no store path: at one revision an image is the same build from either set. That is
# what let the split land without moving an image, and why the mark is the only way to tell the two
# apart while both sets stand on one revision.
_final: prev: {
  dockerTools = prev.dockerTools // builtins.mapAttrs
    (_name: build: args: build args // { packageSet = "images"; })
    { inherit (prev.dockerTools) pullImage buildImage buildLayeredImage streamLayeredImage; };
}
