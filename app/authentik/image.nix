# app/authentik/image.nix — Authentik's one image as a pullImage recipe (ADR-0075): the vendor image,
# VERBATIM, as a fixed-output derivation the pod docker-loads from the store (modules/service-pod.nix
# `images`). The same image runs both seats, `server` and `worker` (compose `command:`); the pod's
# other seats (sidecar, nginx, PostgreSQL) ride the shared recipes.
#
# ⭐ WHY THIS SERVICE IS LANE 2 (ADR-0090): no NixOS module at either pin, and 26.05's package
# (2025.12.6) sits outside the lines upstream still fixes — so a vendor recipe is ADR-0080's own answer,
# and Daniel's lean ("nix pulls, docker runs").
#
# ⭐ THE FINAL NAME AVOIDS `AUTHENTIK_`: compose reads this image as ${GOAUTHENTIK_SERVER_IMAGE} (the
# module derives the variable from finalImageName), and Authentik takes every AUTHENTIK_* variable it
# sees as configuration.
#
# A NEW IMAGE MIGRATES THE DATABASE WHEN IT STARTS, and an older image only WARNS on a newer schema
# (lifecycle/migrate.py) — so going back past a migration is a Kopia restore of /var/lib/authentik
# (README.md), never the previous generation. The declarations check reds a downgrade.
#
# TO BUMP BY HAND (the press does this on every run — a hand bump is for a day nothing presses):
# re-resolve the tag's INDEX digest (the tag's Docker-Content-Digest), then run the prefetch WITH the
# final name and tag — they land in the tarball's manifest RepoTags and change the hash:
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/goauthentik/server \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name goauthentik-server --final-image-tag <Y.M.P>-<first 12 hex of the digest>
{ pkgs }:
let
  # MOVED BY THE PRESS — the floating class (update-guide.md §Vendor recipes): `trackedTag` names the
  # release LINE, and upstream moves `2026.8` to the line's newest patch (measured 2026-09-27: `2026.8`
  # and `2026.8.3` share this index digest). The walker re-resolves it on every press — the same digest
  # is "current", a new one IS the patch move — and reads the version from the image's OCI label.
  # BOUNDED BY MECHANISM: lines must be taken in order, from the newest patch of the current one, and the
  # image refuses a skipped line at start — so this tag never moves to the next line by itself; that
  # move is [[press-release-lines]].
  trackedTag = "2026.8";
  versionFrom = "label:org.opencontainers.image.version";
in
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/goauthentik/server";
  imageDigest = "sha256:ab9b4e8cc4ab3f8d1198d2db6aeea66bafea1963b3f2843589e0d163f97d9849";
  hash = "sha256-uigJgK1N+hvvUdXKXDz8qpj4nnnhQaj9mmy3w9ybvMk=";
  finalImageName = "goauthentik-server";
  finalImageTag = "2026.8.3-ab9b4e8cc4ab";
  os = "linux";
  arch = "amd64";
}
