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
# ⚠ What it does NOT buy: nothing refreshes it yet. `quay.io/podman/stable` is a FLOATING
# tag, so once [[press-recipe-versions]] lands this joins the cheapest class there is
# (nginx/postgres/redis): re-resolving the digest IS the version move, version via the OCI
# label. Until then, bumping is a deliberate manual MR.
#
# TO BUMP: re-resolve the tag, then prefetch WITH the final name/tag (they land in the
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
pkgs.dockerTools.pullImage {
  imageName = "quay.io/podman/stable";
  imageDigest = "sha256:663e0dbf407987b7db3f20d3588c283a8228db17b282d2029a482d4d47e36964";
  hash = "sha256-j+dv91K8E7b/wcM43rtDUHBe7eC8QciMeaZjAMUpb6U=";
  finalImageName = "kestra-exec";
  finalImageTag = "5.8.2-663e0dbf4079";
  os = "linux";
  arch = "amd64";
}
