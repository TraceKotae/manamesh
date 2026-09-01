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
# ⚠ What this does NOT buy, so nobody reads it as covered: the press does not refresh
# it. `prefetch_pins()` resolves the gitlab pair and nothing else; bumping synapse
# stays a deliberate manual MR until [[press-recipe-versions]] lands (this recipe is
# one of its named customers — tracked tag `latest`, version read from the OCI label).
#
# TO BUMP: pick the new tag/digest, then run the prefetch WITH the final name and tag
# below — they are not cosmetic: they land in the tarball's manifest RepoTags and
# change the fixed-output hash (measured at the kokoro recipe, 2026-08-23).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/element-hq/synapse \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name synapse --final-image-tag v<X.Y.Z>-<first 12 hex of digest>
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/element-hq/synapse";
  imageDigest = "sha256:5f868df1f5772907c6dbe973a9b69ab530a5d6bb317c011a3788f7ad78eb1292";
  hash = "sha256-ps+1sy2tHO3HksplvH/LXC1S+c02qR3T3K3qMZQ3Z+o=";
  finalImageName = "synapse";
  finalImageTag = "v1.158.0-5f868df1f577";
  os = "linux";
  arch = "amd64";
}
