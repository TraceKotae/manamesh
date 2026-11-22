# app/jellyfin/image.nix — Jellyfin's official image as a pullImage recipe (ADR-0075's pure-pullImage
# body; lane 2 per ADR-0080): the image its makers publish, VERBATIM, as a fixed-output derivation the
# pod docker-loads from the store (modules/service-pod.nix `images`). Nothing is added and nothing is
# patched; what the estate sets (uid, paths, the device, the declared encoding config) is compose's.
#
# ⭐ WHY THE OFFICIAL IMAGE (ADR-0080's 2026-11-14 amendment, [[docker-lane-migration]] session 1): a
# NixOS release bump changed the lane-1 container whole, Jellyfin's major with it. On its own image, a
# release bump no longer touches it, and a major arrives as a move of this recipe, behind a backup.
#
# ⭐ DOCKER HUB, WITHOUT A LOGIN (Daniel, 2026-11-22: "lets just use dockerhub here."). GHCR carries the
# same build (equal image config, measured 2026-11-22), but Docker Hub is where most of the estate's
# vendor recipes already come from; its anonymous limit (100 pulls an hour per address, measured) is
# far above what a press or a gate asks.
#
# 12 SINCE 2026-11-22, MOVED BY HAND from 10.11.11 behind a backup taken for it ([[jellyfin-12]],
# [[docker-lane-migration]] session 6): 12's first start changes the database in a way only a full
# restore undoes (app/jellyfin/README.md, «The way back»). 12.4's image config is 10.11.11's but for
# the version label — same entrypoint, environment, volumes and healthcheck, no default user (measured
# 2026-11-22) — so compose's uid, paths and tmpfs carried over unchanged.
#
# TO BUMP BY HAND (the press does this inside 12 on every run — a hand bump is for a day nothing
# presses, or for the next major): re-resolve the tag's INDEX digest (the tag's Docker-Content-Digest),
# then run the prefetch WITH the final name and tag — they land in the tarball's manifest RepoTags and
# change the hash:
#
#   nix shell --inputs-from . nixpkgs#nix-prefetch-docker -c nix-prefetch-docker \
#     --image-name jellyfin/jellyfin --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name jellyfin --final-image-tag <X.Y>-<first 12 hex of the digest>
#
# Paste imageDigest + hash below and move finalImageTag to match. If tag and hash ever disagree, nix's
# own `got:` line on the failed build is the authority.
{ pkgs }:
let
  # MOVED BY THE PRESS, INSIDE 12 ONLY (update-guide.md §Vendor recipes, the floating class): `12` is
  # the tag Jellyfin's makers keep on the newest 12.x — `12` and `12.4` were one index digest on
  # 2026-11-22, as `10.11` and `10.11.11` were — and the version is the image's own label (`12.4`).
  # A major-bounded name, the postgres rule: the walker refreshes inside it and never leaves it, and
  # the day a `13` tag exists its receipt says so. 13 is a move by hand, behind a backup taken for it
  # (update-guide.md's hand-moved list; Daniel, 2026-11-22). Not a shape like `12.*`: the walker
  # builds a shape's version from its `*` runs alone, so a 12.5 move would be labelled `5-…` and its
  # newer-tag warning could never see a 13 ([[press-shape-literal-runs]], measured 2026-11-22). 12's
  # point releases have changed the database too (12.2: partial indexes, migration fixes), so a press
  # move lands behind the press's own snapshot (ADR-0102, part 3) — never behind a rollback.
  trackedTag = "12";
  versionFrom = "label:org.opencontainers.image.version";
in
pkgs.dockerTools.pullImage {
  imageName = "jellyfin/jellyfin";
  imageDigest = "sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771";
  hash = "sha256-n2v6ZgYLz1iKaGlngan2e+W3NpauLXRD9wxyUA+37qs=";
  finalImageName = "jellyfin";
  finalImageTag = "12.4-fea863d0cd9e";
  os = "linux";
  arch = "amd64";
}
