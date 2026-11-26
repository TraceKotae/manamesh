# app/minecraft/image.nix — the modded Minecraft server (itzg/minecraft-server) as a pullImage
# recipe (ADR-0075; lane 2 per ADR-0080 and [[service-shape-migrate-minecraft]]): the vendor's
# image, VERBATIM, as a fixed-output derivation the pod docker-loads from the store
# (modules/service-pod.nix `images`). The factorio/foundryvtt mold; the pod's other seat (the
# sidecar) already rides the shared estate recipe.
#
# ⚠ THIS SERVER TAKES NO AUTOMATED UPDATES — OF ANY KIND. THE RECIPE BUYS SHAPE, NOT BUMPS.
# Daniel's decision of 2026-07-05, restated for this migration on 2026-09-02 ("minecraft should
# NOT receive any automatic updates"), recorded in app/minecraft/README.md §Operations and named
# THE one exception to the estate's everything-autoupdates posture (ADR-0075's 2026-08-29
# amendment; update-guide.md's moved-by-hand list). What that means for THIS file:
#   * No tag moves, no digest refreshes, no "what digest is this tag now" — `2026.6.1-java21`
#     is a release, not a channel to track. This recipe declares NO tracked tag, which under
#     [[press-recipe-versions]]' opt-in design is the whole opt-out; if that design ever turns
#     default-on, this file is the case that needs an explicit refusal.
#   * The version is a TRIO plus the image: MC 1.21.1 / NeoForge 21.1.235 (compose env) / the
#     packwiz pack (./pack, every mod sha512-pinned) / this image. The server and every friend's
#     client move TOGETHER, so a bump is a planned, attended PR that moves all four and is
#     announced to the players first.
#   * The `java21` VARIANT is load-bearing: MC 1.21.1 needs Java 21 (`JAVA_VERSION=jdk-21.0.11+10`
#     in this image's Config.Env); itzg's `latest` is already Java 25. A bump that changes the
#     variant is a bump that breaks the server.
#
# THE MIGRATION MR (2026-09-02) LANDED THIS RECIPE AT THE BYTE-IDENTICAL COMPOSE DIGEST — the
# manifest list `968e3cd0…` compose carried since the pin was typed (itzg's 2026-06-22 build,
# amd64 manifest `2523a1f7…`): all 26 layer diff-IDs and the whole config (Env, Labels,
# Entrypoint `/image/scripts/start`, Volumes `/data`, ExposedPorts `25565/tcp`, StopSignal
# SIGTERM) proven equal to msa2's pulled image before cutover, so the cutover changed the
# MECHANISM only. Measured for the record and deliberately NOT acted on: the image's OCI label
# `org.opencontainers.image.version` reads `2026.6.1-java21` — the extraction route a resolver
# would use is GOOD. Out by DECISION, not by capability; the record says "chose", never "couldn't".
#
# TO BUMP (a deliberate, attended PR — never a bot's): pick the itzg release you mean, in the
# Java variant the NEW MC needs (check first — today `-java21`), resolve its digest, then run the
# prefetch WITH the final name and tag you intend to use here — they are not cosmetic:
# `finalImageName`/`finalImageTag` land in the tarball's manifest RepoTags, so they change the
# fixed-output hash (the kokoro lesson: a prefetch without them costs a full refetch).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name itzg/minecraft-server \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name minecraft --final-image-tag <release>-<javaN>-<first 12 hex of the digest>
#
# Then paste imageDigest + hash below and move finalImageTag to match. If the two ever
# disagree, nix's own `got:` line on the failed build is the authority. The witness after a
# bump is a human: the pod is manual-start with no Gatus row (ADR-0045's expected-down class),
# so START it from games.manamesh.org, watch the tile go green with dials, and have a client on
# the MATCHING pack join — LOOK, don't wait for a page. Rollback rides the NixOS generation,
# but the WORLD does not: a world a newer MC/NeoForge has already written does not open on the
# older one — take the kopia snapshot BEFORE the bump, not after.
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "itzg/minecraft-server";
  imageDigest = "sha256:968e3cd018fe2c86537c515ce07ac364beb1a466a628b149277da5c144dad592";
  hash = "sha256-/oQHxBb7SqEDNNeFuEzEoCIVrOFksCwxlk8oO99hikY=";
  finalImageName = "minecraft";
  finalImageTag = "2026.6.1-java21-968e3cd018fe";
  os = "linux";
  arch = "amd64";
}
