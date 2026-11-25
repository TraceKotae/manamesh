# app/vaultwarden/image.nix — Vaultwarden's official image as a pullImage recipe (ADR-0075's pure-pullImage
# body; lane 2 per ADR-0080): the image its maker publishes, VERBATIM, as a fixed-output derivation the pod
# docker-loads from the store (modules/service-pod.nix `images`). Nothing is added and nothing is patched;
# what the estate sets (the uid, the tree, the settings, the door) is compose's and config/'s.
#
# ⭐ WHY THE OFFICIAL IMAGE (ADR-0080's 2026-11-14 amendment; ADR-0035's of 2026-11-25; [[vaultwarden-docker]],
# [[docker-lane-migration]] session 4): in the lane-1 container the vault's version was the hosts' package
# set's, so a NixOS release bump changed it with the hosts. On its own image, a release bump no longer
# touches the vault.
#
# Docker Hub, without a login: where the pod pulled it until 2026-08-29 (the same `vaultwarden/server`, its
# plain tags — the Debian build, not `-alpine`), and where most of the estate's vendor recipes come from.
#
# 1.37.4 AT THE MOVE (!1880): the version the container ran from the hosts' package set (measured on msa2
# 2026-11-25), so the cutover changed the runtime and nothing else (Daniel, "A"). 1.37.5 THE SAME DAY, by
# hand, as a change of its own: it carries two security fixes (GHSA-x9cq-f669-vrr4, website icons, and
# GHSA-9pjj-f9g5-3x4c, emergency access, both Medium; "We strongly advise updating as soon as possible"), and
# its first start adds one migration to 1.37.4's 57 (measured on a restored copy), behind a snapshot taken
# by hand just before (vaultwarden-docker's Log). The image declares no user (root), `/data` as a volume,
# port 80 and its own health check (`/healthcheck.sh`, which asks `/alive` on ROCKET_ADDRESS:ROCKET_PORT);
# compose sets the user, the port, the address and the mount.
#
# A NEW MINOR CAN MIGRATE THE DATABASE WHEN IT STARTS, and an older image is not promised to read a newer
# schema: going back past a migration is a Kopia restore of the tree (README.md, «Backup»), not just the
# previous generation.
#
# TO BUMP BY HAND (the press does this on every run — a hand bump is for a day nothing presses):
# re-resolve the tag's INDEX digest (the tag's Docker-Content-Digest), then run the prefetch WITH the
# final name and tag — they land in the tarball's manifest RepoTags and change the hash:
#
#   nix shell --inputs-from . nixpkgs#nix-prefetch-docker -c nix-prefetch-docker \
#     --image-name vaultwarden/server --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name vaultwarden --final-image-tag <X.Y.Z>-<first 12 hex of the digest>
#
# Paste imageDigest + hash below and move finalImageTag to match. If tag and hash ever disagree, nix's
# own `got:` line on the failed build is the authority.
{ pkgs }:
let
  # MOVED BY THE PRESS (update-guide.md §Vendor recipes, the version-tag class): `trackedTag` is a
  # SHAPE — the walker lists the registry's tags, keeps the FULL matches (one `*` per numeric run, so
  # `1.37.4-alpine` never matches), takes the highest and HEADs it for the digest; the version IS the tag.
  # Vaultwarden's tags carry no `v` (`1.37.4`; the image's OCI version label reads the same, measured).
  # Majors included, as the class has them (Daniel, 2026-09-03).
  trackedTag = "*.*.*";
  versionFrom = "tag";
in
pkgs.dockerTools.pullImage {
  imageName = "vaultwarden/server";
  imageDigest = "sha256:4fe17f415f90087377d37c755e0ea3cf189dcc6794e49cdd2a9adbb4937d9e1f";
  hash = "sha256-L1wJcwWojS/3CeCLLfL84a6t27nGcrf6eXvu1r44gwc=";
  finalImageName = "vaultwarden";
  finalImageTag = "1.37.5-4fe17f415f90";
  os = "linux";
  arch = "amd64";
}
