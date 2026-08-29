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
# TO BUMP (if it still exists):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name redis \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name redis --final-image-tag <X.Y.Z>-<12 hex>
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "redis";
  imageDigest = "sha256:344e3945a0b431c8ff1eecd58c5573538126bd756f02fc7e218ddf1fc2546366";
  hash = "sha256-djo0SXgNQV6xWQdfmpGiO29AN1MO49XDL04Y4V3saMg=";
  finalImageName = "redis";
  finalImageTag = "8.10.0-344e3945a0b4";
  os = "linux";
  arch = "amd64";
}
