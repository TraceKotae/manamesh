# modules/redis-image.nix — the glibc/Debian Redis (craig's cache), as ONE pullImage
# recipe (ADR-0075; the mold's full contract lives in
# modules/netbird-sidecar-image.nix). Built by [[nginx-alpine-drv]]'s vendor-image sweep.
#
# SEAT (1): app/craig/compose.yaml's `redis`. `[M] 2026-08-29` v8.10.0, glibc — the SAME
# upstream version nextcloud runs on musl (modules/redis-alpine-image.nix).
#
# ⚠ THIS RECIPE IS EXPECTED TO BE DELETED. Both Redis instances are ephemeral (no volume,
# not backed up — a recreate loses nothing), so unlike the postgres pair there is no
# collation constraint keeping the bases apart, and craig's own compose comment records
# that estate-consistency was the intent all along. The convergence — point craig at
# redis-alpine, delete this file — belongs in the deliberate bump MR after the sweep,
# because it is a BASE change and the sweep's whole safety property is that every digest
# is byte-identical. Read modules/redis-alpine-image.nix's header before acting on this.
#
# TO BUMP BY HAND (if it still exists; the press does this on every run now):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name redis \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name redis --final-image-tag <X.Y.Z>-<12 hex>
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
  # `latest` — NOT `8`: the majors-too policy (Daniel, 2026-09-03), same reasoning as the
  # alpine recipe. REDIS_VERSION measured in Config.Env.
  trackedTag = "latest";
  versionFrom = "env:REDIS_VERSION";
in
pkgs.dockerTools.pullImage {
  imageName = "redis";
  imageDigest = "sha256:298e5b3bc566bade82f46ad5511777a4a07a294097ce16ada2f6a42be5239df5";
  hash = "sha256-Ikq7klbYxQe8uW3nOHqEjOmk0HwbyPs3o7Stg8LWQAY=";
  finalImageName = "redis";
  finalImageTag = "8.10.1-298e5b3bc566";
  os = "linux";
  arch = "amd64";
}
