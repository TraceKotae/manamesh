# app/manyfold/image.nix — Manyfold's application image as a pullImage recipe (ADR-0075): the vendor
# image, VERBATIM, as a fixed-output derivation the pod docker-loads from the store
# (modules/service-pod.nix `images`). The pod's other seats (sidecar, nginx) ride the shared recipes.
#
# ⭐ WHY THIS SERVICE IS LANE 2 — measured at the design session (2026-09-13, ADR-0086): nixpkgs has no
# manyfold package or module at either pin (26.05 a5cc6f2, unstable e5ead30). NGIpkgs packages it at
# 0.134.0 — below 0.140.0's fix for CVE-2026-46336 (path traversal) — with its NixOS tests marked broken,
# so that is no first-class nix path either (ADR-0080's ladder).
#
# ⭐ WHY manyfold-solo (Daniel, 2026-09-13): the image carries SQLite and its own Redis, so the pod has no
# database container and no database major to migrate. Upstream's advice for best performance is a
# separate Postgres with the plain `manyfold` image; for a two-person library, solo.
#
# A NEW IMAGE MIGRATES THE DATABASE WHEN IT STARTS (the entrypoint's db:prepare). An older image is not
# promised to read a newer schema, so going back past a migration is a Kopia restore of the pair
# (README.md), not just the previous generation.
#
# TO BUMP BY HAND (the press does this on every run — a hand bump is for a day nothing presses):
# re-resolve the tag's INDEX digest (the tag's Docker-Content-Digest), then run the prefetch WITH the
# final name and tag — they land in the tarball's manifest RepoTags and change the hash:
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/manyfold3d/manyfold-solo \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name manyfold-solo --final-image-tag <X.Y.Z>-<first 12 hex of the digest>
{ pkgs }:
let
  # MOVED BY THE PRESS ([[press-recipe-versions]]; ADR-0075's 2026-09-02 amendment): `trackedTag` is a
  # SHAPE, not a tag — the walker lists the registry's tags, keeps the FULL matches (one `*` per numeric
  # run; a pre-release, a variant or a platform suffix never matches), takes the highest and HEADs it for
  # the digest; the version IS the tag (`versionFrom = "tag"`). Manyfold's release tags carry no `v`
  # (`0.149.0`; the image's OCI version label reads the same, measured). The full contract:
  # update-guide.md §Vendor recipes.
  trackedTag = "*.*.*";
  versionFrom = "tag";
in
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/manyfold3d/manyfold-solo";
  imageDigest = "sha256:772bcb18f0cb69d4fd0630d4676516f34fb37e42c3ac9d65eea5f173728e818e";
  hash = "sha256-08yDmBorGj/ekzO+pM/OM9BVyLQ8U09eDHILFpAeMoc=";
  finalImageName = "manyfold-solo";
  finalImageTag = "0.151.0-772bcb18f0cb";
  os = "linux";
  arch = "amd64";
}
