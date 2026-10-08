# app/matrix/lk-jwt-image.nix — lk-jwt-service, the MatrixRTC auth bridge (ADR-0029),
# as a pullImage recipe (ADR-0075; lane 2 per ADR-0080 and
# [[service-shape-migrate-matrix]], the lane decision recorded once in
# synapse-image.nix — read that header first).
#
# ⭐ THE VERSION IS NOW IN THE REFERENCE — the task's headline smell, closed. Compose
# carried `latest@sha256:…` pinned 2026-06-12: a floating tag frozen by digest carries
# NO version, so "how far behind" was unreadable (update-guide.md §3 called it one of
# the two worst shapes on the list). `v0.5.0` below was RESOLVED from the running
# image's own `org.opencontainers.image.version` label on msa2, 2026-09-01 (revision
# 199ac87, built 2026-06-03) — the kokoro precedent: the tag is our composed label,
# vendor version + digest's first 12 hex, so even a digest-only refresh moves the ref.
#
# Known-behind at introduction: upstream v0.6.0 (2026-08-19, update-guide.md §3). The
# 0.4.4→0.5.0 delta that mattered at the lane decision: 0.5.0 removed the insecure `*`
# default for LIVEKIT_FULL_ACCESS_HOMESERVERS — a default this pod has always set
# explicitly (compose), and a threat (foreign federated users) that is structurally
# impossible here (mesh-only, federation off).
#
# THE DIGEST DID NOT MOVE IN THE MIGRATION MR (the discipline: synapse-image.nix header).
# MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03) — the version-tag
# class, the `let` below: the vendor's version tags carry no `v` (`0.6.0`), the label keeps
# ours.
#
# TO BUMP:
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/element-hq/lk-jwt-service \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name lk-jwt-service --final-image-tag v<X.Y.Z>-<first 12 hex of digest>
{ pkgs }:
let
  # MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03; ADR-0075's 2026-09-02
  # amendment): `trackedTag` is a SHAPE, not a tag — the walker lists the registry's tags,
  # keeps the FULL matches (one `*` per numeric run; a pre-release, a variant or a platform
  # suffix never matches), takes the highest and HEADs it for the digest; the version IS the
  # tag (`versionFrom = "tag"`) and the label keeps its `v`. Zero matches holds this recipe
  # by name; a newer-looking tag outside the shape is warned in the receipt. The full
  # contract: update-guide.md §Vendor recipes.
  trackedTag = "*.*.*";
  versionFrom = "tag";
in
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/element-hq/lk-jwt-service";
  imageDigest = "sha256:fe787619877b9c12d4370ed39dc8edecf99b1a71fa8958c0fdcb687c1d31c775";
  hash = "sha256-M39PXISaNp8+frGH790c4+OwedGIKVFePjtQ1z8yMFg=";
  finalImageName = "lk-jwt-service";
  finalImageTag = "v0.8.0-fe787619877b";
  os = "linux";
  arch = "amd64";
}
