# app/foundryvtt/image.nix — the FoundryVTT launcher (felddy) as a pullImage recipe
# (ADR-0075; lane 2 per ADR-0080 and [[service-shape-migrate-foundryvtt]]): the vendor's
# image, VERBATIM, as a fixed-output derivation the pod docker-loads from the store
# (modules/service-pod.nix `images`). The livekit/kestra mold; the pod's other seats
# (sidecar, nginx) already ride the shared estate recipes.
#
# ⭐ WHY THIS SERVICE IS LANE 2 — re-measured at pickup, not inherited. nixpkgs at this
# flake pin has NO foundryvtt attribute at all (nix eval, 2026-09-01, both spellings) —
# Foundry is proprietary, its download gated behind foundry.com creds, and what this
# image runs is felddy's LAUNCHER: the vendor's download-with-creds mechanism itself,
# which no package set can carry. The only nix path is a third-party flake, and the pod
# machinery (instances, one-license exclusivity, games-control's bridge-IP /api/status —
# ADR-0045/0052) is pod-mold-shaped: ADR-0080 names foundryvtt a lane-2 resident.
#
# ⚠ THE 14.x HOLD LIVES HERE NOW. A core major is a ONE-WAY world migration (backup +
# module-compat audit first — README.md §version bumps); the tag below stays on the 14.x
# stream by decision, and the *patch* stream is what a bump MR moves. The version felddy
# downloads is baked into the image CONFIG, not read off any tag (measured on this very
# tarball: Config.Env carries FOUNDRY_VERSION=14.365), so the local finalImageTag rename
# cannot change what installs — the store tag is a label for humans and compose.
#
# THE VERSION DOES NOT MOVE IN THIS MR. The digest below is byte-identical to the one
# compose carried before the migration, so the cutover changes the MECHANISM only and any
# behaviour change at the switch is a migration bug, never a version surprise.
#
# ⚠ What the recipe does NOT buy: the press does not refresh it. `prefetch_pins()`
# resolves the gitlab pair and nothing else, so bumping Foundry stays a deliberate manual
# MR until [[press-recipe-versions]] lands. This recipe is one of its named customers —
# in the CHEAP class: felddy publishes a floating major tag `14`, so tracking that tag
# makes the 14.x hold the resolver's own bound (a major can never cross by construction);
# `org.opencontainers.image.version: 14.365.0` measured present on this tarball, so the
# label extraction route covers it.
#
# TO BUMP (within 14.x): pick the new tag, then run the prefetch WITH the final name and
# tag you intend to use here — they are not cosmetic. `finalImageName`/`finalImageTag`
# land in the tarball's manifest RepoTags, so they change the fixed-output hash (the
# kokoro lesson: a prefetch without them costs a full refetch).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/felddy/foundryvtt \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name foundryvtt --final-image-tag <X.Y.Z>-<first 12 hex of the digest>
#
# Then paste imageDigest + hash below and move finalImageTag to match. If the two ever
# disagree, nix's own `got:` line on the failed build is the authority. On the next pod
# start felddy auto-downloads the new zip with the sops creds (README §Auto-download);
# a download failure is an "Unable to install" restart loop on the games dashboard tile
# — game worlds carry no Gatus row (expected-down class), so LOOK, don't wait for a page.
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/felddy/foundryvtt";
  imageDigest = "sha256:bb8402d7098d0dcc136bf47c8932c0a1de5e405e021ca1710691cdd0ebdff730";
  hash = "sha256-NUzZaD5CiUXO4NtMvilNvUgDrvkj4gH+qX1AXRoJlWs=";
  finalImageName = "foundryvtt";
  finalImageTag = "14.365.0-bb8402d7098d";
  os = "linux";
  arch = "amd64";
}
