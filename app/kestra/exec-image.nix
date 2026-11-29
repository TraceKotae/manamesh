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
# HELD ON PODMAN 5.8 UNTIL KESTRA RETIRES (Daniel, 2026-11-29, D2 of [[pi-consolidation]] #13;
# update-guide.md, «Moved by hand»). The press moved this recipe from 2026-09-03, quay's
# floating `latest` re-resolved on every run, until the 6.2.0 build of 2026-11-27: it adds
# /etc/containers/containers.rootless.conf.d/20-image_build.conf, `volumes = ["/proc:/proc"]`,
# which applies to every rootless uid — this sandbox's 1100 too — where 5.8.9 kept that line
# in /home/podman/.config, which uid 1100 neither looks in nor may read (both read on msa2
# that day). Every script task would get the sandbox's own /proc, where
# config/exec/containers.conf keeps it masked. Kestra retires ([[kestra-retire]]) and is not
# kept current — Daniel: "we already decided it will be decomissioned - keeping it updated is
# not something id like to spend time on." — so this recipe declares no tracked tag, the
# walker's opt-out, as the engine's does (./image.nix).
#
# TO BUMP BY HAND: re-resolve the tag, then prefetch WITH the final name/tag (they land in the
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
# NO CONTRACT LINES, SO THE PRESS NEVER TOUCHES THIS FILE (press/rules.py, `parse_tracking`:
# no `trackedTag` is the opt-out). Until the hold above it carried two, in a `let` above the
# call ([[press-recipe-versions]] part 1, 2026-09-03; ADR-0075's 2026-09-02 amendment): the
# tracked tag `latest` and the version from `label:org.opencontainers.image.version`. A
# podman 6 image restored to them would bring the rootless drop-in above with it.
pkgs.dockerTools.pullImage {
  imageName = "quay.io/podman/stable";
  imageDigest = "sha256:f7a17ef911a2b9b866ada8a9426a07e29a6e4f8109ef8c0e0b7010c2541b4e49";
  hash = "sha256-EkZOzuRXdmVr77pCxtMs52lglzFi5sar11N5EoVRtjI=";
  finalImageName = "kestra-exec";
  finalImageTag = "5.8.9-f7a17ef911a2";
  os = "linux";
  arch = "amd64";
}
