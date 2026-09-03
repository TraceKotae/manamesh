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
# THE 14.x HOLD IS SUPERSEDED (Daniel, 2026-09-02, ADR-0075's amendment: everything
# auto-lands, majors included — kopia is the net). A core major is still a ONE-WAY world
# migration (README.md §version bumps: back up, audit module compat), so a receipt naming a
# foundryvtt major is the cue to do that audit AFTER the landing, with kopia's snapshot as
# the way back. The version felddy downloads is baked into the image CONFIG, not read off
# any tag (measured on this very tarball: Config.Env carries FOUNDRY_VERSION=14.365), so
# the local finalImageTag rename cannot change what installs — the store tag is a label
# for humans and compose.
#
# THE VERSION DOES NOT MOVE IN THIS MR. The digest below is byte-identical to the one
# compose carried before the migration, so the cutover changes the MECHANISM only and any
# behaviour change at the switch is a migration bug, never a version surprise.
#
# MOVED BY THE PRESS since 2026-09-03 (the `let` below — the CHEAP class): felddy's
# `release` is a floating tag, so re-resolving its digest IS the version move;
# `org.opencontainers.image.version` measured present on this tarball (`14.365.0`) and on
# the tag's current config (`14.367.0`), so the label route covers it.
#
# TO BUMP BY HAND (the press does this on every run now): pick the new tag, then run the
# prefetch WITH the final name and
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
let
  # MOVED BY THE PRESS ([[press-recipe-versions]] part 1, 2026-09-03; ADR-0075's 2026-09-02
  # amendment). The walker in update-press.py re-resolves `trackedTag`'s digest on every
  # press — the same digest is "current", a new one IS the version move — reads the version
  # through `versionFrom` (`env:<NAME>` in Config.Env or `label:<key>` in Config.Labels) to
  # compose the label below, prefetches by digest and rewrites the three pin lines; anything
  # unreadable holds THIS recipe by name while the rest of the press proceeds. Two contract
  # lines, regex-parsed like every pin line (one attr per line, a literal double-quoted
  # string, exactly once); nix never reads them — pullImage's argument set is closed, which
  # is why they sit above the call.
  # felddy's `release` — the stable channel (== `latest`; == `14` today), MAJORS TOO by
  # Daniel's 2026-09-02 call (kopia is the net) — which SUPERSEDES the 14.x hold recorded
  # in the header below; the world-migration audit README.md §version bumps describes is
  # now a post-landing check, not a gate. The OCI version label measured on the tag's
  # config (`14.367.0`); FOUNDRY_VERSION in Env carries only two parts.
  trackedTag = "release";
  versionFrom = "label:org.opencontainers.image.version";
in
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/felddy/foundryvtt";
  imageDigest = "sha256:5004a67fbbef8e3f5f82afb01c8dbe06626c57519cad541a59b1bdce3c2a97ac";
  hash = "sha256-qG6CvWL5jHobq06Firx385bV3R5eZJRSRyEvwCfxVE8=";
  finalImageName = "foundryvtt";
  finalImageTag = "14.367.0-5004a67fbbef";
  os = "linux";
  arch = "amd64";
}
