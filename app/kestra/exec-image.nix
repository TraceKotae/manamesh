# app/kestra/exec-image.nix — the rootless-podman EXECUTION SANDBOX image as a pullImage
# recipe (ADR-0075; [[service-shape-migrate-kestra]]). This is the runtime every sandboxed
# script task runs in (ADR-0041 cycle 2b) — the seat most likely to break silently, which
# is why its cutover proof is a flow task actually executing, not a healthcheck.
#
# ⭐ WHY pullImage AND NOT A STORE-BUILT PODMAN — the toolbox rule's question, asked and
# answered (Daniel, 2026-09-01). The seat is not "a shell": it runs a full rootless
# container-runtime daemon, and upstream's image (containers/image_build, Fedora) IS the
# value — setuid newuidmap/newgidmap, storage/policy/registries defaults, fuse-overlayfs
# wiring, all spike-proven against THIS image family 2026-06-27 (compose mounts our
# passwd/subuid/containers.conf over it; see compose.yaml `exec`). The rejected lane,
# measured before rejecting: nixpkgs podman is 5.8.6 at this pin — AHEAD of quay's
# `stable` — and a streamLayeredImage from it would move on every press; it was declined
# because it re-derives that packaging inside the estate's security sandbox with no
# byte-parity proof possible (a different filesystem entirely — the craig-scale re-proof,
# not a size-2 move). If that trade is ever re-taken, it is re-argued in the task, never
# flipped silently.
#
# THE VERSION DOES NOT MOVE IN THIS MR — the digest is byte-identical to the one compose
# carried (pinned 2026-06-27). What the recipe DOES buy today: the version is READABLE for
# the first time. The old pin was digest-only; this digest's OCI label says podman 5.8.2,
# built 2026-05-31 (org.opencontainers.image.version, read via skopeo 2026-09-01) — so
# "behind" is now legible in the ref (quay `stable` was 5.8.4 on 2026-08-21).
#
# MOVED BY THE PRESS since 2026-09-03 (the `let` below): quay's `latest` is a FLOATING
# tag, so re-resolving its digest IS the version move — the cheapest class there is
# (nginx/postgres/redis), version via the OCI label.
#
# TO BUMP BY HAND (the press does this on every run now): re-resolve the tag, then prefetch WITH the final name/tag (they land in the
# tarball's RepoTags and change the FOD hash — the kokoro lesson):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name quay.io/podman/stable \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name kestra-exec --final-image-tag <podman X.Y.Z>-<first 12 hex>
#
# Then paste imageDigest + hash below and move finalImageTag to match (version from the
# image's org.opencontainers.image.version label). This file has ONE consumer: compose's
# ${KESTRA_EXEC_IMAGE} — no CLI, no gate job, no lockstep.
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
  # quay's `latest` (== `v5` == `v5.8.4` on 2026-09-03) — majors too, by the 2026-09-02
  # policy. The OCI version label measured on the tag's config (`5.8.4`); no version env
  # exists on this image.
  trackedTag = "latest";
  versionFrom = "label:org.opencontainers.image.version";
in
pkgs.dockerTools.pullImage {
  imageName = "quay.io/podman/stable";
  imageDigest = "sha256:4ed083a7631ad87429e46fde4a0d98ea731cf9af58718c4c0a2a4d2e4adf206d";
  hash = "sha256-rw/jTPBwaV2mCNcXgdLc0HsrcMtmREePvqrPUoaQkkU=";
  finalImageName = "kestra-exec";
  finalImageTag = "5.8.9-4ed083a7631a";
  os = "linux";
  arch = "amd64";
}
