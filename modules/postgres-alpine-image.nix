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
# ⚠ ON THE TAG. The recipe SHAPE contract (one attr per line, literal double-quoted
# strings, each key exactly once — update-press.py's `parse_recipe`) is followed here.
# Its `recipe_version` helper additionally wants X.Y.Z, but postgres versions as
# major.minor (`18.6`), so that half cannot be satisfied and is not claimed — and it is
# gitlab-scoped anyway (update-press.py:707,741 parse only app/gitlab and app/forge).
# A future picker for this pin reads the tag, it does not run gitlab's version ladder.
#
# TO BUMP (a MINOR only — a major is the dump/restore runbook above):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name postgres \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name postgres-alpine --final-image-tag <X.Y>-alpine-<12 hex>
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "postgres";
  imageDigest = "sha256:d3e1620b530c944afa6e887d22eb899824da68e19c52024bf98f5220c88a65b2";
  hash = "sha256-aE1A6F3N5qLCHoFZgjbE7zlvhmV0+yUYhgeecOElKFc=";
  finalImageName = "postgres-alpine";
  finalImageTag = "18.6-alpine-d3e1620b530c";
  os = "linux";
  arch = "amd64";
}
