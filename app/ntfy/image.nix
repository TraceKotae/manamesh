# app/ntfy/image.nix — ntfy's official image as a pullImage recipe (ADR-0075's pure-pullImage body; lane 2
# per ADR-0080): the image ntfy's maker publishes, VERBATIM, as a fixed-output derivation the pod
# docker-loads from the store (modules/service-pod.nix `images`). Nothing is added and nothing is
# patched; what the estate sets (the uid, the tree, the settings, the door) is compose's and config/'s.
#
# ⭐ WHY THE OFFICIAL IMAGE (ADR-0080's 2026-11-14 amendment; [[ntfy-docker]], [[docker-lane-migration]]
# session 3): a NixOS release bump changed the lane-1 container whole — 26.11's module made ntfy
# DynamicUser-only under it, and the container stopped evaluating until !1604. On its own image, a
# release bump no longer touches the pager.
#
# Docker Hub, without a login: where the pod pulled it until 2026-08-31, and where most of the estate's
# vendor recipes come from (Jellyfin's precedent, Daniel 2026-11-22).
#
# 2.37.1 AT THE MOVE: the version the container ran from the unstable input (measured on msa2
# 2026-11-23), so the cutover changed the runtime and nothing else. The image declares no user (root),
# no volume and no health check; compose sets the first and the last. Its ntfy is one static binary,
# /usr/bin/ntfy, which checks.ntfy-door runs out of this recipe's own tarball — so a move of this recipe
# reruns the door's proof against the ntfy it brings.
#
# TO BUMP BY HAND (the press does this on every run — a hand bump is for a day nothing presses):
# re-resolve the tag's INDEX digest (the tag's Docker-Content-Digest), then run the prefetch WITH the
# final name and tag — they land in the tarball's manifest RepoTags and change the hash:
#
#   nix shell --inputs-from . nixpkgs#nix-prefetch-docker -c nix-prefetch-docker \
#     --image-name binwiederhier/ntfy --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name ntfy --final-image-tag v<X.Y.Z>-<first 12 hex of the digest>
#
# Paste imageDigest + hash below and move finalImageTag to match. If tag and hash ever disagree, nix's
# own `got:` line on the failed build is the authority.
{ pkgs }:
let
  # MOVED BY THE PRESS (update-guide.md §Vendor recipes, the version-tag class): `trackedTag` is a
  # SHAPE — the walker lists the registry's tags, keeps the full matches, takes the highest and HEADs
  # it for the digest; the version IS the tag and the label keeps its `v`. Majors included, as the
  # class has them (Daniel, 2026-09-03): the tree a move meets is a 12-hour message cache and an auth
  # db that holds ntfy's own anonymous user and no other (read 2026-11-23; README.md, «Data & backup»).
  trackedTag = "v*.*.*";
  versionFrom = "tag";
in
pkgs.dockerTools.pullImage {
  imageName = "binwiederhier/ntfy";
  imageDigest = "sha256:a1dde1f3210b68ac0c29e53298c96a988d06c320d1201d72f3e8e224d1a546f3";
  hash = "sha256-+Ezmz6hCF9B4/LYHeQ1tpvxW2qdveYojksOFaVKtCDk=";
  finalImageName = "ntfy";
  finalImageTag = "v2.37.1-a1dde1f3210b";
  os = "linux";
  arch = "amd64";
}
