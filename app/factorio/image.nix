# app/factorio/image.nix — the Factorio headless server (factoriotools) as a pullImage recipe
# (ADR-0075; lane 2 per ADR-0080 and [[service-shape-migrate-factorio]]): the vendor's
# image, VERBATIM, as a fixed-output derivation the pod docker-loads from the store
# (modules/service-pod.nix `images`). The foundryvtt/livekit mold; the pod's other seat
# (the sidecar) already rides the shared estate recipe.
#
# ⭐ WHY THIS SERVICE IS LANE 2 — CHOSEN on the merits; the recorded blocker was RETIRED by
# measurement at pickup (2026-09-02). The task inherited "the Space Age expansion needs a
# factorio.com token that would land world-readable in the store" — false for the shape that
# matters: this image is built from the FREE headless tarball only (the Dockerfile fetches
# get-download/$VERSION/headless/linux64 with no credentials), its DLC script (docker-dlc.sh)
# edits mod-list.json and downloads nothing, and the server log reads `Factorio 2.0.77 (…,
# headless, space-age)` loading elevated-rails/quality/space-age from the image. nixpkgs'
# `factorio-headless` at this flake pin fetches the byte-identical tarball (`needsAuth: false`,
# the same sha256 this image carries in its SHA256 env) at exact version parity — a nix path
# EXISTS. Lane 1 was rejected on three measured grounds, not on capability:
#   1. games-control (hosts/msa2/games-control.nix) is a POD CONTRACT: RCON at the sidecar's
#      docker-bridge IP (in no mesh policy — ADR-0052), dials from `docker stats` / `docker
#      inspect`, the unit allowlist by pod name. A lane-1 factorio means a second dialect
#      inside the daemon for one member of a family Daniel wants uniform — "all games
#      docker" (2026-09-02).
#   2. CADENCE. Multiplayer needs server == client, and friends' Steam clients follow
#      factorio.com's STABLE channel within hours of a release. Measured 2026-09-02:
#      factoriotools re-tagged `stable` the same day upstream published (2026-08-26); nixpkgs
#      carried experimental 2.1.8 (26.05) and 2.1.12 (unstable) against upstream's 2.1.17,
#      and the ntfy precedent shows a stable channel can freeze a version for a whole
#      release cycle. A tracked vendor tag is the tighter coupling to what the clients run.
#   3. The nixpkgs module runs DynamicUser with mods only as store derivations and RCON only
#      via `extraArgs` (the password a literal in the unit's cmdline) — the pod's file-fed
#      rconpw, its mod-list.json state and the tmpfiles-owned 845 tree would be a hand-rolled
#      translation of the ntfy settings-drift class, for no user-visible gain.
#
# THE VERSION DOES NOT MOVE IN THIS MR. The digest below is byte-identical to the one compose
# carried before the migration — all 7 layer diff-IDs proven equal against msa2's pulled
# image before cutover, and the config (Env, Labels, Entrypoint, Volumes, ExposedPorts) equal
# — so the cutover changes the MECHANISM only, and any behaviour change at the first start is
# a migration bug, never a version surprise. ⚠ Known and deliberately NOT taken here: Docker
# Hub re-tagged `stable` / `stable-2.0.77` / `2.0.77` on 2026-08-26 to a REBUILD of the same
# 2.0.77 (amd64 manifest d1de024c…; `factorio.version` still 2.0.77 — a base/toolchain
# refresh). That digest refresh is the follow-up bump MR (Daniel's call, 2026-09-02) — the
# same "what digest is this tag now" move [[press-recipe-versions]] will make routine.
#
# ⚠ THE PIN RULE LIVES HERE NOW (ADR-0045; compose used to carry it). Pin only what
# factorio.com has declared STABLE — factoriotools' `stable` / `stable-X.Y.Z` tags — never
# `latest` or a bare `2.1.x`: those are the EXPERIMENTAL channel (an experimental build once
# had to be declined by hand under the old bot). Unlike minecraft, factorio WANTS prompt
# stable bumps: when factorio.com moves stable, friends' clients move with it and the server
# must follow — merge that bump promptly.
#
# ⚠ What the recipe does NOT buy: the press does not refresh it. `prefetch_pins()` resolves
# the gitlab pair and nothing else, so a bump stays a deliberate MR until
# [[press-recipe-versions]] lands. This recipe is one of its named customers, in the CHEAP
# class: the tracked tag is `stable` (a floating channel tag — re-resolving its digest IS the
# version move; upstream chooses), and the version to compose the tag from is readable
# without running anything: `VERSION=2.0.77` in Config.Env and the vendor label
# `factorio.version=2.0.77` (both measured on this tarball). The OCI
# `org.opencontainers.image.version` label is ABSENT on this image.
#
# TO BUMP: resolve the `stable` tag's digest, then run the prefetch WITH the final name and
# tag you intend to use here — they are not cosmetic: `finalImageName`/`finalImageTag` land
# in the tarball's manifest RepoTags, so they change the fixed-output hash (the kokoro lesson:
# a prefetch without them costs a full refetch).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name factoriotools/factorio \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name factorio --final-image-tag <X.Y.Z>-stable-<first 12 hex of the digest>
#
# Then paste imageDigest + hash below and move finalImageTag to match. If the two ever
# disagree, nix's own `got:` line on the failed build is the authority. The witness after a
# bump is a human: the pod is manual-start with no Gatus row (ADR-0045's expected-down class),
# so START it from games.manamesh.org, watch the tile go green with dials, and have a client
# join — LOOK, don't wait for a page. Rollback rides the NixOS generation.
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "factoriotools/factorio";
  imageDigest = "sha256:c21d798e75a8333ddca2f7029290325b3f2085841c72ab31cc64f7a916872841";
  hash = "sha256-wm5T9F3hajOFTXde+tszz4sJFWfJfQukN5oR75119CE=";
  finalImageName = "factorio";
  finalImageTag = "2.0.77-stable-c21d798e75a8";
  os = "linux";
  arch = "amd64";
}
