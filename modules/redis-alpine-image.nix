# modules/redis-alpine-image.nix — the musl/alpine Redis, as ONE pullImage recipe (ADR-0075;
# the mold's full contract lives in modules/netbird-sidecar-image.nix). Built by
# [[nginx-alpine-drv]]'s vendor-image sweep.
#
# SEATS: `grep -n REDIS_ALPINE_IMAGE app/*/compose.yaml` — nextcloud's cache and craig's.
# Both instances are ephemeral: no volume, not backed up, a major is a recreate that loses
# nothing (docs/runbook-backups.md). craig ran the same version on glibc from a second
# recipe, modules/redis-image.nix, for no recorded reason; it moved here with Craig v3 and
# that recipe is gone ([[craig-v3-hop]]).
#
# THE VERSION DOES NOT MOVE IN THE MR THAT INTRODUCED THIS FILE — byte-identical digest,
# mechanism only.
#
# TO BUMP BY HAND (the press does this on every run now):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name redis \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name redis-alpine --final-image-tag <X.Y.Z>-alpine-<12 hex>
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
  # `alpine` — NOT `8-alpine`: redis follows the majors-too policy (Daniel, 2026-09-03;
  # ADR-0075's 2026-09-02 amendment) because both estate instances are ephemeral — a major
  # is a recreate that loses nothing. REDIS_VERSION measured in Config.Env.
  trackedTag = "alpine";
  versionFrom = "env:REDIS_VERSION";
in
pkgs.dockerTools.pullImage {
  imageName = "redis";
  imageDigest = "sha256:71885d8cc6e42f2bc0aa2eb853bfc4be200b5108a46ac50e117ae1df0531fb80";
  hash = "sha256-qE7R5MUY9VBXZ9NuorO+yYeIGHapJkD1bNDlm52+7AY=";
  finalImageName = "redis-alpine";
  finalImageTag = "8.10.3-alpine-71885d8cc6e4";
  os = "linux";
  arch = "amd64";
}
