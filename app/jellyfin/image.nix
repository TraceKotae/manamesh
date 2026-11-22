# app/jellyfin/image.nix — Jellyfin's official image as a pullImage recipe (ADR-0075's pure-pullImage
# body; lane 2 per ADR-0080): the image its makers publish, VERBATIM, as a fixed-output derivation the
# pod docker-loads from the store (modules/service-pod.nix `images`). Nothing is added and nothing is
# patched; what the estate sets (uid, paths, the device, the declared encoding config) is compose's.
#
# ⭐ WHY THE OFFICIAL IMAGE (ADR-0080's 2026-11-14 amendment, [[docker-lane-migration]] session 1): a
# NixOS release bump changed the lane-1 container whole, Jellyfin's major with it — 26.11 carries 12.4
# against 26.05's 10.11.11, a database change no rollback undoes. On its own image, a release bump no
# longer touches it and 12 arrives as a move of this recipe, behind a backup ([[jellyfin-12]]).
#
# ⭐ DOCKER HUB, WITHOUT A LOGIN (Daniel, 2026-11-22: "lets just use dockerhub here."). GHCR carries the
# same build (equal image config, measured 2026-11-22), but Docker Hub is where most of the estate's
# vendor recipes already come from; its anonymous limit (100 pulls an hour per address, measured) is
# far above what a press or a gate asks.
#
# THE VERSION DOES NOT MOVE IN THE MOVE. 10.11.11 is the version the container runs, and this digest is
# byte-identical to the one the pod ran until 2026-08-31 (git: app/jellyfin/compose.yaml at 98a7a915^),
# so any behaviour change at the cutover is a migration bug, never a version surprise. The tag is the
# release's own and has not moved since its build (10.11.11 = 10.11.11.20260606-153911, measured).
#
# TO BUMP BY HAND (the press does this on every run — a hand bump is for a day nothing presses):
# re-resolve the tag's INDEX digest (the tag's Docker-Content-Digest), then run the prefetch WITH the
# final name and tag — they land in the tarball's manifest RepoTags and change the hash:
#
#   nix shell --inputs-from . nixpkgs#nix-prefetch-docker -c nix-prefetch-docker \
#     --image-name jellyfin/jellyfin --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name jellyfin --final-image-tag <X.Y.Z>-<first 12 hex of the digest>
#
# Paste imageDigest + hash below and move finalImageTag to match. If tag and hash ever disagree, nix's
# own `got:` line on the failed build is the authority.
{ pkgs }:
let
  # MOVED BY THE PRESS, INSIDE 10.11 ONLY ([[press-recipe-versions]]; update-guide.md §Vendor recipes):
  # `trackedTag` is a SHAPE whose first two runs are literal — the walker keeps the tags that match it
  # IN FULL, so it takes a 10.11 patch and can never take 12 (two-part tags, `12.4`, a different
  # arity). 12's first start changes the database in a way only a full restore undoes, so it is a move
  # by hand behind a backup taken for it ([[jellyfin-12]]; Daniel, 2026-11-14: "We move on its own; its
  # own session."), which rewrites this line. Nothing has shipped on 10.11 since 10.11.11 (2026-06-06,
  # measured 2026-11-22): this line will most likely never move again.
  trackedTag = "10.11.*";
  versionFrom = "tag";
in
pkgs.dockerTools.pullImage {
  imageName = "jellyfin/jellyfin";
  imageDigest = "sha256:aefb67e6a7ff1debdd154a78a7bbb780fd0c873d8639210a7f6a2016ad2b35db";
  hash = "sha256-YUqmOp4l1LYnBXWanLRfUACGyN4pbzokdJDMyOyajdU=";
  finalImageName = "jellyfin";
  finalImageTag = "10.11.11-aefb67e6a7ff";
  os = "linux";
  arch = "amd64";
}
