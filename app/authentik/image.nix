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
  # MOVED BY THE PRESS, inside the line (update-guide.md §Vendor recipes) — and, while the hold below
  # stands, never to the next one.
  # `trackedTag` names the release LINE, and upstream moves the line's tag to its newest patch (measured
  # 2026-09-27 and 2026-09-28: the line tag and its newest patch share one index digest). The walker
  # re-resolves it on every press — the same digest is "current", a new one IS the patch move — and
  # reads the version from the image's OCI label.
  #
  # HELD ON THE 2026.8 LINE (Daniel, 2026-12-05, at [[release-2611-last-2605-press]]: "a"; update-guide.md,
  # «Moved by hand»; ADR-0075's amendment of that day) until [[authentik-line-2026-11]] makes the hop
  # safe. The press of 2026-12-05 carried 2026.8.7 → 2026.11.0 and its gate's walk went red twice: the
  # declarations check and the flow walk import `authentik.tenants.models`, which 2026.11 no longer
  # ships, and past that 2026.11's server exited seconds after the check's own Django started in its
  # container — the way msa2 runs the declarations, at every switch and hourly. Until the hold this line
  # held the rider `majors = "line"`: it moved the recipe to the NEXT line only from the newest patch of
  # this one (upstream's order; the image refuses a skipped line at start) — the smallest line tag listed
  # above this one, the pins and this `trackedTag` line rewritten together, the receipt saying
  # `line hop <this> → <next>`, one step per press ([[press-release-lines]]). Without it the walker keeps
  # to this tag's own digest (press/rules.py, a name tag with no rider), so 2026.8's patches still come.
  # A pre-release or a backwards tag is never taken, and an unreadable tag list holds this recipe by name.
  trackedTag = "2026.8";
  versionFrom = "label:org.opencontainers.image.version";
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
  imageDigest = "sha256:1675a017c46ba7f4f15333aeafeeb64538c581673bcbcd36af872cdf7de4e7f7";
  hash = "sha256-I+abV76Ax5RwHxWH3QkMbJ2V5WVaGSHGmeIt3dBplAQ=";
  finalImageName = "goauthentik-server";
  finalImageTag = "2026.8.7-1675a017c46b";
  os = "linux";
  arch = "amd64";
}
