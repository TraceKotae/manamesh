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
# ⚠ What it does NOT buy, so nobody reads this as covered: the press does not refresh it.
# `prefetch_pins()` resolves the gitlab pair and nothing else. Bumping the SFU stays a
# deliberate manual MR until [[press-recipe-versions]] lands — this recipe is one of its
# named exact-tag customers, and the image carries `org.opencontainers.image.version`
# (measured v1.13.5 on this very tarball), so the label extraction route covers it.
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
pkgs.dockerTools.pullImage {
  imageName = "livekit/livekit-server";
  imageDigest = "sha256:3497163e15c48fef6e7830c78716f9e9d5edc28abf7aa90b61c86e93bbc306b1";
  hash = "sha256-G7ORMZhn0XCfkDPX4u4YkU/1t3IYlc7F1BNED7P8M48=";
  finalImageName = "livekit";
  finalImageTag = "v1.13.5-3497163e15c4";
  os = "linux";
  arch = "amd64";
}
