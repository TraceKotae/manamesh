# app/livekit/image.nix — the LiveKit SFU server as a pullImage recipe (ADR-0075; lane 2
# per ADR-0080 and [[service-shape-migrate-livekit]]): the vendor's image, VERBATIM, as a
# fixed-output derivation the pod docker-loads from the store
# (modules/service-pod.nix `images`). The kokoro/matrix mold; the pod's other seats
# (sidecar, config-render, nginx) already ride the shared estate recipes.
#
# ⭐ WHY THIS SERVICE IS LANE 2 — re-measured at pickup, not inherited. nixpkgs at this
# flake pin ships livekit 1.11.0 (nix eval, 2026-09-01) against the v1.13.5 this pod has
# been running: building from the package set would move the estate's SFU BACKWARDS two
# minors. The one migration in the arc where lane 1 is a version downgrade of a
# vendor-moving service; if a later pin catches up, the lane is re-argued in the task,
# never flipped silently.
#
# THE VERSION DOES NOT MOVE IN THIS MR. The digest below is byte-identical to the one
# compose carried before the migration, so the cutover changes the MECHANISM only and any
# behaviour change at the switch is a migration bug, never a version surprise.
#
# What the recipe buys over the compose literal it replaces: one home for the pin, the
# gitlab tag convention (vendor version + digest's first 12 hex — a digest-only refresh
# still moves the ref), and the version readable from the repo.
#
# MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03) — the version-tag
# class, the `let` below (`latest` shared `v1.13.6`'s digest when measured, but the shape
# needs no channel tag; the OCI version label agrees with the tag).
#
# TO BUMP: pick the new tag, then run the prefetch WITH the final name and tag you intend
# to use here — they are not cosmetic. `finalImageName`/`finalImageTag` land in the
# tarball's manifest RepoTags, so they change the fixed-output hash (the kokoro lesson:
# a prefetch without them costs a full refetch).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name livekit/livekit-server \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name livekit --final-image-tag v<X.Y.Z>-<first 12 hex of the digest>
#
# Then paste imageDigest + hash below and move finalImageTag to match. If the two ever
# disagree, nix's own `got:` line on the failed build is the authority.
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
  imageName = "livekit/livekit-server";
  imageDigest = "sha256:89ca9ce0791e18d6e03bf6e2c49ceb27e1c754eae8bd50c989386c1a5963791a";
  hash = "sha256-NQRfYNN5h6ImAkmuMeFcTtq9x4jbo4tnKSnVadYn7NU=";
  finalImageName = "livekit";
  finalImageTag = "v1.13.10-89ca9ce0791e";
  os = "linux";
  arch = "amd64";
}
