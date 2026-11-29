# modules/postgres-alpine-image.nix — the musl/alpine PostgreSQL every shared-netns pod
# runs, as ONE pullImage recipe (ADR-0075; the mold's full contract lives in
# modules/netbird-sidecar-image.nix). Built by [[nginx-alpine-drv]]'s vendor-image sweep.
#
# SEATS: `grep -n POSTGRES_ALPINE_IMAGE app/*/compose.yaml` (matrix carries two).
#
# ⚠ A PGDATA INITIALISED UNDER ONE LIBC MUST NOT BE SERVED BY THE OTHER. glibc and musl
# order text differently, so a cluster moved between them has every collation-dependent
# index silently wrong until a REINDEX. Until Craig v3, a second recipe —
# modules/postgres-image.nix, the SAME 18.6 on Debian's glibc — served craig's cluster,
# initialised under glibc, for exactly this reason. v3 began on an empty database, so craig
# runs this recipe now and that one is gone ([[craig-v3-hop]]). The rule outlives it:
# moving a live cluster from one libc to the other is a dump/restore
# (docs/runbook-postgres-major.md), never an image swap. This estate already knows
# collation bites here — app/matrix/compose.yaml passes explicit initdb args because
# "Synapse REFUSES non-C collation".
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
  # amendment). The walker in press/rules.py re-resolves `trackedTag`'s digest on every
  # press — the same digest is "current", a new one IS the version move — reads the version
  # through `versionFrom` (`env:<NAME>` in Config.Env or `label:<key>` in Config.Labels) to
  # compose the label below, prefetches by digest and rewrites the three pin lines; anything
  # unreadable holds THIS recipe by name while the rest of the press proceeds. Two contract
  # lines, regex-parsed like every pin line (one attr per line, a literal double-quoted
  # string, exactly once); nix never reads them — pullImage's argument set is closed, which
  # is why they sit above the call.
  # BOUNDED BY MECHANISM: a postgres major is a dump-and-restore (docs/runbook-postgres-major.md),
  # so this tag stays inside 18 — the walker keeps refreshing 18.x and REPORTS
  # `postgres:19-alpine exists` in the press's receipt the moment it does (never a hold:
  # Daniel, 2026-09-03 — a hold would freeze patches for as long as a newer major existed).
  # PG_VERSION measured in Config.Env.
  trackedTag = "18-alpine";
  versionFrom = "env:PG_VERSION";
in
pkgs.dockerTools.pullImage {
  imageName = "postgres";
  imageDigest = "sha256:0115267ab5a509022df9319c77be365cef335adb71556c75f60f5360ee247e71";
  hash = "sha256-xRh7zYRVcr/jPP1fRJcrP6kvVuAWpBKUXEcvlH5t0zY=";
  finalImageName = "postgres-alpine";
  finalImageTag = "18.7-alpine-0115267ab5a5";
  os = "linux";
  arch = "amd64";
}
