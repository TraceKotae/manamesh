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
  # MOVED BY THE PRESS, inside the line AND to the next one (update-guide.md §Vendor recipes).
  # `trackedTag` names the release LINE, and upstream moves the line's tag to its newest patch (measured
  # 2026-09-27 and 2026-09-28: the line tag and its newest patch share one index digest). The walker
  # re-resolves it on every press — the same digest is "current", a new one IS the patch move — and
  # reads the version from the image's OCI label. `majors = "line"` moves it to the NEXT line only from
  # the newest patch of this one (upstream's order; the image refuses a skipped line at start): the
  # smallest line tag listed above this one, the pins and this `trackedTag` line rewritten together,
  # the receipt saying `line hop <this> → <next>`. One step per press; a pre-release or a backwards tag
  # is never taken, and an unreadable tag list holds this recipe by name ([[press-release-lines]]).
  trackedTag = "2026.8";
  versionFrom = "label:org.opencontainers.image.version";
  majors = "line";
  # After every move the press lands, it waits for this row — msa2's flow walk, run once at the boot that
  # brings the move up — to go green, and reds at once when it goes red (ADR-0090, ADR-0065's 2026-09-28
  # amendment; hosts/msa2/authentik-declarations.nix).
  landingBar = "services_authentik-sign-in";
  # And BEFORE the merge, the gate walks the new image: ci/forge-gate.yml's `authentik-walk` runs in this
  # image's one registry copy, which the press moves in the same commit as the pins below — or holds
  # Authentik by name — and the declared-pin lint holds to this recipe ([[authentik-walk-in-gate]]).
  lockstep = "ci/forge-gate.yml";
in
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/goauthentik/server";
  imageDigest = "sha256:e7226ae116dac5aa0a5643803e735b010038f492c401e08e16b3bf1ac54c090c";
  hash = "sha256-mgMEr7PIrxXR5i8Sbx0hl1umkbn7NKWt+MIjtDk/FzQ=";
  finalImageName = "goauthentik-server";
  finalImageTag = "2026.8.4-e7226ae116da";
  os = "linux";
  arch = "amd64";
}
