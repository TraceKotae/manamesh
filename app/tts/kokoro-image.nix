# app/tts/kokoro-image.nix — the Kokoro engine as a pullImage recipe (ADR-0075; lane 2 per
# ADR-0080 and [[service-shape-migrate-tts]]): the vendor's image, VERBATIM, as a
# fixed-output derivation the pod docker-loads from the store
# (modules/service-pod.nix `images`). The gitlab/gitlab-runner mold, third user.
#
# ⭐ WHY THIS SERVICE STAYS ON A VENDOR IMAGE — the question ADR-0080 answered wrongly.
# `python3Packages.kokoro` is in the pin and it WORKS (measured 2026-08-23: 2.6x realtime,
# 3.25 GiB closure, everything cached, weights loadable straight from the store). But that
# package is the LIBRARY. What this container runs is remsky's Kokoro-FastAPI *server*,
# which ships only as an OCI image — and ADR-0080's own finding governs that case:
# software distributed only as an image can never ride lane 1. Going lane 1 would have
# meant AUTHORING the missing server, and trading a server released nine days before this
# pin for a library whose upstream has not committed since 2025-08-06. The decision, its
# measurements and the general rule it produced live in the task.
#
# THE VERSION DOES NOT MOVE IN THIS MR. The digest below is byte-identical to the one
# compose carried before the migration, so the cutover changes the MECHANISM only and any
# behaviour change at the switch is a migration bug, never a version surprise.
#
# What the recipe buys over the `:latest@sha256:...` line it replaces: the version is
# VISIBLE. `latest` hid it — you could not tell current from a year stale without
# resolving the tag against the registry, which is exactly the update-guide.md §3
# complaint. finalImageTag = vendor version + imageDigest's first 12 hex, the gitlab
# convention: the tag IS the pin, so even a digest-only refresh moves the ref.
#
# MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03) — the version-tag
# class, the `let` below (`latest` shared `v0.8.1`'s digest when measured; the shape needs
# no channel tag).
#
# TO BUMP: pick the new tag, then run the prefetch WITH the final name and tag you intend
# to use here — they are not cosmetic. `finalImageName`/`finalImageTag` are written into the
# tarball's manifest RepoTags, so they change the fixed-output hash: a prefetch run without
# them returns a hash for `ghcr.io/remsky/kokoro-fastapi-cpu:latest` that this recipe will
# reject (measured while writing this file, 2026-08-23 — the mismatch cost a 5.4 GB refetch).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/remsky/kokoro-fastapi-cpu \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name kokoro --final-image-tag v<X.Y.Z>-<first 12 hex of the digest>
#
# Then paste imageDigest + hash below and move finalImageTag to match. If the two ever
# disagree again, nix's own `got:` line on a failed build is the authority — it is computed
# from exactly the arguments in this file.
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
  imageName = "ghcr.io/remsky/kokoro-fastapi-cpu";
  imageDigest = "sha256:f54c5960c2b9387f6349080a9944f8bc7e8cdb98a4ef9238cb0b0f9ff9795f44";
  hash = "sha256-hx8he30sGa+L/bXSjFKZdrDcKRCsbWz7f21VUW6TppM=";
  finalImageName = "kokoro";
  finalImageTag = "v0.10.0-f54c5960c2b9";
  os = "linux";
  arch = "amd64";
}
