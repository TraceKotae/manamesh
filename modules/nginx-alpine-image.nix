# modules/nginx-alpine-image.nix — the estate's TLS edge, as ONE pullImage recipe
# (ADR-0075; the mold and its full contract are documented once in
# modules/netbird-sidecar-image.nix — read that header first). Built by
# [[nginx-alpine-drv]], session 3 of [[estate-nix-native]].
#
# WHAT THIS REPLACES. The same literal `nginx:alpine@sha256:4a73073b…` line was copied
# into 14 `app/*/compose.yaml` files (re-grepped 2026-08-29, never decremented on faith),
# last moved 2026-07-20 — because moving it meant editing fourteen files by hand.
#
# ⚠ UNLIKE THE SIDECAR, THIS IS NOT APPENDED TO EVERY POD. service-pod.nix appends the
# sidecar because all 24 pods need one; nginx has 14 seats, so each is an explicit
# `images = [ … ]` line in hosts/msa2/services.nix — the module's existing mechanism, no
# new plumbing. `[M] 2026-08-29` 7 of the 14 are permanent (craig, foundryvtt, hello,
# kestra, livekit, nextcloud, ytqueue); the other 7 die with their service's lane-1
# migration (games, hub, jellyfin, matrix, ntfy, status, vaultwarden).
#
# THE VERSION DOES NOT MOVE IN THE MR THAT INTRODUCED THIS FILE. The digest below is
# byte-identical to the one all 14 compose files carried before the migration (the
# gitlab/kokoro/sidecar precedent), so the cutover changes the MECHANISM only: any
# behaviour change at the switch is a migration bug, never a version surprise.
#
# WHY THE TAG CARRIES A VERSION THE VENDOR TAG DOES NOT. `nginx:alpine` is a floating tag
# frozen by digest, so it carries NO version number — "how far behind are we" was
# invisible without resolving the tag, which is update-guide.md §1's actual complaint.
# `1.31.3` was MEASURED off the running fleet 2026-08-29 (`docker exec <svc>-nginx nginx
# -v` on hello, status and hub — all three agreed), not read off a label. Prepending it
# makes the pin readable and splits cleanly on the first `-`. NB 1.31.x is nginx's
# MAINLINE branch (odd minor) — which is what the `alpine` tag tracks; that is the
# stream's shape, not a drift to correct here.
#
# TO BUMP BY HAND (the press does this on every run now — a hand bump is for a day
# nothing presses): re-resolve the tag, then run the prefetch WITH the final name and tag (they
# are not cosmetic — they land in the tarball's manifest RepoTags and change the hash):
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name nginx \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name nginx --final-image-tag <X.Y.Z>-alpine-<first 12 hex of digest>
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
  # `alpine` is nginx MAINLINE and crosses minors freely (1.31 → 1.32 → …) — Daniel's call,
  # 2026-08-29: automated updates, not a stable-branch pin. NGINX_VERSION measured in
  # Config.Env (`1.31.5` on the tag's 2026-09-02 rebuild).
  trackedTag = "alpine";
  versionFrom = "env:NGINX_VERSION";
in
pkgs.dockerTools.pullImage {
  imageName = "nginx";
  imageDigest = "sha256:4a73073bd557c65b759505da037898b61f1be6cbcc3c2c3aeac22d2a470c1752";
  hash = "sha256-qy+kfvDFi42ec/Lm2i4pVUCiITucH7vS+6PP32veEto=";
  finalImageName = "nginx";
  finalImageTag = "1.31.3-alpine-4a73073bd557";
  os = "linux";
  arch = "amd64";
}
