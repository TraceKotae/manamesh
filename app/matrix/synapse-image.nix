# app/matrix/synapse-image.nix — the Synapse homeserver as a pullImage recipe
# (ADR-0075; lane 2 per ADR-0080 and [[service-shape-migrate-matrix]]): the vendor's
# image, VERBATIM, as a fixed-output derivation the pod docker-loads from the store
# (modules/service-pod.nix `images`). The gitlab/kokoro mold.
#
# ⭐ WHY THIS SERVICE STAYS ON A VENDOR IMAGE — a nix path EXISTS and lane 2 was chosen
# anyway (Daniel, 2026-09-01; the second designation reversal after tts, on different
# grounds). services.matrix-synapse is mature and the pin measured at 1.159.0 — one
# minor AHEAD of this image. Weighed against that: a lane-1 move meant a musl→glibc
# postgres restore plus a ~470-line settings translation on the estate's most
# user-visible service, and the lane-2 update story is not structurally slower — once
# [[press-recipe-versions]] lands, a recipe tracks the VENDOR directly (day-0) where
# lane 1 waits on nixpkgs packaging (measured on this same pod: nixpkgs carried
# lk-jwt-service 0.4.4 against upstream 0.6.0). Evidence and the full weighing:
# the task's Log and ADR-0080's matrix entry.
#
# THE VERSION DOES NOT MOVE IN THIS MR. The digest below is byte-identical to the one
# compose carried before the migration (the gitlab/kokoro/sidecar precedent), so the
# cutover changes the MECHANISM only and any behaviour change at the switch is a
# migration bug, never a version surprise. Known-behind at introduction: upstream
# v1.159.0 (2026-08-18, update-guide.md §3) — the bump is a follow-up against a
# readable number, never a cutover rider.
#
# MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03) — the version-tag
# class, the `let` below. ghcr's `latest` was measured and is NOT tracked: it is a second
# build of the release, created 20 minutes after the `vX.Y.Z` tag with a different digest.
#
# TO BUMP: pick the new tag/digest, then run the prefetch WITH the final name and tag
# below — they are not cosmetic: they land in the tarball's manifest RepoTags and
# change the fixed-output hash (measured at the kokoro recipe, 2026-08-23).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/element-hq/synapse \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name synapse --final-image-tag v<X.Y.Z>-<first 12 hex of digest>
{ pkgs }:
let
  # MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03; ADR-0075's 2026-09-02
  # amendment): `trackedTag` is a SHAPE, not a tag — the walker lists the registry's tags,
  # keeps the FULL matches (one `*` per numeric run; a pre-release, a variant or a platform
  # suffix never matches), takes the highest and HEADs it for the digest; the version IS the
  # tag (`versionFrom = "tag"`) and the label keeps its `v`. Zero matches holds this recipe
  # by name; a newer-looking tag outside the shape is warned in the receipt. The full
  # contract: update-guide.md §Vendor recipes.
  trackedTag = "v*.*.*";
  versionFrom = "tag";
in
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/element-hq/synapse";
  imageDigest = "sha256:6b95dd129e35e97e8032cb759e5db4a516a5f7ef6c98d34d716fea1ae239b62a";
  hash = "sha256-WdcAYtaH8ZuZM6m3/olKGl7+vVS4ctfRSZJehMve3dE=";
  finalImageName = "synapse";
  finalImageTag = "v1.161.0-6b95dd129e35";
  os = "linux";
  arch = "amd64";
}
