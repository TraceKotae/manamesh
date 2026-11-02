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
# major.minor; the walker composes the label from the version alone).
#
# TO BUMP BY HAND (a MINOR only — a major is the dump/restore runbook above; the press does
# the minor moves on every run now):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name postgres \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name postgres --final-image-tag <X.Y>-<12 hex>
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
  # BOUNDED BY MECHANISM, like the alpine recipe: the walker refreshes 18.x and REPORTS
  # `postgres:19 exists` in the receipt when it does — craig's major is the dump/restore
  # runbook, by hand. PG_VERSION measured in Config.Env (Debian's `18.6-1.pgdg13+2`; the
  # walker keeps the leading numeric run, `18.6`).
  trackedTag = "18";
  versionFrom = "env:PG_VERSION";
in
pkgs.dockerTools.pullImage {
  imageName = "postgres";
  imageDigest = "sha256:3a4264520e121176619f54ff867d12774bc81e95e7b84db58d63bccdb6144b81";
  hash = "sha256-7j1Wlb8WJgpLOnB5JXGqjXzN6EEsuZkYDyiPcLoh1C0=";
  finalImageName = "postgres";
  finalImageTag = "18.6-3a4264520e12";
  os = "linux";
  arch = "amd64";
}
