# modules/redis-alpine-image.nix — the musl/alpine Redis (nextcloud's cache), as ONE
# pullImage recipe (ADR-0075; the mold's full contract lives in
# modules/netbird-sidecar-image.nix). Built by [[nginx-alpine-drv]]'s vendor-image sweep.
#
# SEAT (1): app/nextcloud/compose.yaml's `redis`. `[M] 2026-08-29` v8.10.0, musl.
#
# WHY THIS IS A SEPARATE RECIPE FROM modules/redis-image.nix, AND WHY THAT IS THE ONE
# SPLIT WORTH CLOSING. craig runs the SAME version on glibc (`8.10.0`, measured the same
# day) — the estate carries two Redis bases for no recorded reason, and craig's own
# compose comment says the INTENT was the opposite: "our own choice; estate-consistent
# with nextcloud's redis 8". Unlike the postgres pair (whose split is load-bearing — see
# modules/postgres-image.nix), **both Redis instances are ephemeral**: no volume, not
# backed up, "a major is just a recreate" (app/craig/compose.yaml; docs/runbook-backups.md).
# So converging craig onto this recipe and deleting the other is safe, cheap and correct —
# it is held out of the migration MR only because it is a BASE change, and this MR's
# discipline is byte-identical digests so a red at cutover can only mean a wiring bug.
# Do it in the deliberate bump MR that follows, not by widening this one.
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
  imageDigest = "sha256:ba6e394f6acc2a695ef1b6944f161b9ca813711739be68319fa0db3470673f1d";
  hash = "sha256-kFmNVXq3RFTulPDaYnSt2DTGy5KJs5vIg5lzKElK6Lc=";
  finalImageName = "redis-alpine";
  finalImageTag = "8.10.2-alpine-ba6e394f6acc";
  os = "linux";
  arch = "amd64";
}
