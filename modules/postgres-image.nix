# modules/postgres-image.nix — the glibc/Debian PostgreSQL, craig's DB only, as ONE
# pullImage recipe (ADR-0075; the mold's full contract lives in
# modules/netbird-sidecar-image.nix). Built by [[nginx-alpine-drv]]'s vendor-image sweep.
#
# SEAT (1): app/craig/compose.yaml's `db`. `[M] 2026-08-29` version 18.6
# (Debian 18.6-1.pgdg13+2), glibc — the same upstream release as the four musl seats in
# modules/postgres-alpine-image.nix, on a different libc.
#
# ⚠ THIS IS NOT A DUPLICATE OF THE ALPINE RECIPE — read that file's header before
# "simplifying" the two into one. Short version: craig's PGDATA was initialised under
# glibc, and glibc and musl order text differently, so serving it from the alpine image
# leaves every collation-dependent index silently wrong until a REINDEX. The convergence,
# if it is ever wanted, is a dump/restore (app/craig/update-mechanism.md §8) — never an
# image swap. Nothing about craig requires the Debian base otherwise; the constraint is
# the EXISTING cluster on disk, so this recipe is permanent for as long as that data is.
#
# THE VERSION DOES NOT MOVE IN THE MR THAT INTRODUCED THIS FILE — byte-identical digest,
# mechanism only. See the alpine recipe's header for the tag-shape note (postgres is
# major.minor, so `recipe_version`'s X.Y.Z half is not claimed).
#
# TO BUMP (a MINOR only — a major is the dump/restore runbook above):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name postgres \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name postgres --final-image-tag <X.Y>-<12 hex>
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "postgres";
  imageDigest = "sha256:06cad38a5d9f5d24b4d83d86def30795d5e4b757fedbf5281172b576dedcd941";
  hash = "sha256-5f1tvWesswIAOBu4G7sQuQCORC1VsjZscOZlxXAaajQ=";
  finalImageName = "postgres";
  finalImageTag = "18.6-06cad38a5d9f";
  os = "linux";
  arch = "amd64";
}
