# modules/postgres-alpine-image.nix — the musl/alpine PostgreSQL every shared-netns pod
# but craig runs, as ONE pullImage recipe (ADR-0075; the mold's full contract lives in
# modules/netbird-sidecar-image.nix). Built by [[nginx-alpine-drv]]'s vendor-image sweep.
#
# SEATS (4, in 3 files — matrix carries two): matrix's synapse DB and its whatsapp-bridge
# DB, kestra, nextcloud. `[M] 2026-08-29` all four carried the identical digest below.
#
# ⚠ WHY THERE ARE TWO POSTGRES RECIPES, AND WHY THEY MUST NOT BE MERGED.
# modules/postgres-image.nix is the SAME upstream version on a different libc — `[M]
# 2026-08-29` both report `18.6`, this one musl (`/lib/ld-musl-x86_64.so.1` present),
# craig's glibc (Debian 18.6-1.pgdg13+2). The split is not a version disagreement and not
# a preference: **a PGDATA initialised under one libc must not be served by the other**,
# because glibc and musl order text differently, so every collation-dependent index is
# silently wrong until a REINDEX. craig's cluster was initialised under glibc and holds
# live data on NVMe; these four were initialised under musl. This estate already knows
# collation bites here — app/matrix/compose.yaml passes explicit initdb args because
# "Synapse REFUSES non-C collation". Converging the two is a dump/restore migration
# (app/craig/update-mechanism.md §8 is the reusable runbook), never an image swap.
#
# THE VERSION DOES NOT MOVE IN THE MR THAT INTRODUCED THIS FILE — byte-identical digest,
# mechanism only (the gitlab/kokoro/sidecar precedent).
#
# ON THE TAG. postgres versions as major.minor (`18.6`); the walker composes the label as
# `<version>` + the previous label's suffix (`-alpine`), so gitlab's X.Y.Z `recipe_version`
# helper is never asked about this recipe (it is picker-scoped).
#
# TO BUMP BY HAND (a MINOR only — a major is the dump/restore runbook above; the press does
# the minor moves on every run now):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name postgres \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name postgres-alpine --final-image-tag <X.Y>-alpine-<12 hex>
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
  # BOUNDED BY MECHANISM: a postgres major is a dump-and-restore (app/craig/update-mechanism.md
  # §8), so this tag stays inside 18 — the walker keeps refreshing 18.x and REPORTS
  # `postgres:19-alpine exists` in the press's receipt the moment it does (never a hold:
  # Daniel, 2026-09-03 — a hold would freeze patches for as long as a newer major existed).
  # PG_VERSION measured in Config.Env.
  trackedTag = "18-alpine";
  versionFrom = "env:PG_VERSION";
in
pkgs.dockerTools.pullImage {
  imageName = "postgres";
  imageDigest = "sha256:77f585114c32fbca283dc835b0596f4e52b51b4c6662d7810b2f4084f60a1873";
  hash = "sha256-alpw5lhdtuKv//3xQubRKF0bD89HRglZ+n+37wbUYMU=";
  finalImageName = "postgres-alpine";
  finalImageTag = "18.6-alpine-77f585114c32";
  os = "linux";
  arch = "amd64";
}
