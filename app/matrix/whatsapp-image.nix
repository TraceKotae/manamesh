# app/matrix/whatsapp-image.nix — the mautrix-whatsapp bridge (ADR-0048) as a
# pullImage recipe (ADR-0075; lane 2 per ADR-0080 and [[service-shape-migrate-matrix]],
# the lane decision recorded once in synapse-image.nix — read that header first).
#
# Version note: `v0.2608.0` is mautrix calver — 0.<YYMM>.<patch>, i.e. the 2026-08
# release; nixpkgs spells the same version "26.08" (exact parity measured at the lane
# decision, 2026-09-01). The bridge chases WhatsApp's moving protocol, so of the three
# recipes in this pod it is the one where "behind" eventually means BROKEN, not stale —
# which is why it is a [[press-recipe-versions]] customer (the version-tag class below).
#
# THE VERSION DOES NOT MOVE IN THIS MR (the discipline: synapse-image.nix header).
# Current at introduction (update-guide.md §3, snapshot 2026-08-23).
#
# MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03) — the version-tag
# class, the `let` below. dock.mau.dev's `latest` was measured and is NOT tracked: a moving
# main-branch commit build carrying NO labels at all; the calver release tags are the only
# versioned channel, and the image config has no version anywhere.
#
# TO BUMP:
#   nix run nixpkgs#nix-prefetch-docker -- --image-name dock.mau.dev/mautrix/whatsapp \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name mautrix-whatsapp --final-image-tag v<0.YYMM.P>-<first 12 hex of digest>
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
  imageName = "dock.mau.dev/mautrix/whatsapp";
  imageDigest = "sha256:c807054cb015d0f5c90d20d85aac216d062b4a6f4ae834b931fd5e7f03e27391";
  hash = "sha256-yoqPHxXSGJ3KxtvUtQF8N6JcScH7x9sFE+Dbb23/+zc=";
  finalImageName = "mautrix-whatsapp";
  finalImageTag = "v0.2610.0-c807054cb015";
  os = "linux";
  arch = "amd64";
}
