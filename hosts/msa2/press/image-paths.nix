# hosts/msa2/press/image-paths.nix — where the store keeps an image recipe's archive: the
# path nixpkgs' own `pullImage` gives each pin. Nothing here says how that path is made, so
# a nixpkgs that names an archive differently is followed without an edit.
#
# Two readers evaluate this one text. `press-pins` (pins.py, «A RUN FETCHES AN IMAGE ONCE»),
# at most once per walk, with the nixpkgs the update is built from, to ask msa2's store
# whether it still holds an image the newest prepared update fetched. And hosts/msa2/press.nix,
# once where msa2's system is evaluated, over a pin that is no image: the suite cannot
# evaluate nixpkgs, so that is where a nixpkgs whose `pullImage` no longer takes these
# arguments fails a build and not a morning's walk.
#
# `pins` is a list of pullImage's own arguments — imageName, imageDigest, hash,
# finalImageName, finalImageTag, os, arch — and the answer is one store path per pin, in
# their order. Nothing is fetched or built for it: a path is a name, made of the archive's
# name and its hash.
{ pkgs, pins }:
map (pin: (pkgs.dockerTools.pullImage pin).outPath) pins
