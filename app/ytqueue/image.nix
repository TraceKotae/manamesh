# app/ytqueue/image.nix — BOTH ytqueue application images as pullImage recipes in ONE file
# (ADR-0075; lane 2 per ADR-0080 and [[service-shape-migrate-ytqueue]]): the vendor images,
# VERBATIM, as fixed-output derivations the pod docker-loads from the store
# (modules/service-pod.nix `images`). The pod's other seats (sidecar, nginx) ride the
# shared estate recipes.
#
# ⭐ WHY THIS SERVICE IS LANE 2 — re-measured at pickup, not inherited (source sweep of the
# 2026-09-01 flake pin, nixpkgs c5c4a43b): nixpkgs has NO ytptube at all — no package, no
# module, zero grep hits — and its `python3Packages.bgutil-ytdlp-pot-provider` builds
# `sourceRoot = "plugin/"`: the yt-dlp PLUGIN half of the Brainicism repo, NOT the Node
# provider server this pod's bgutil container runs (the tts lesson proven on a second
# service: a same-named attr is not a nix path to the thing the pod runs). One of the
# estate's two genuinely vendor-only services in ADR-0080's audit (with kestra), still true.
#
# ⭐ WHY ONE FILE HOLDS TWO RECIPES (the estate's first pair file — Daniel 2026-09-01):
# the provider's MAJOR must match the bgutil PLUGIN bundled inside the ytptube image, or
# the plugin refuses the provider and the PO-token backstop silently degrades — the live
# log's "plugin and HTTP server major versions are mismatched" warning is the ONLY signal,
# and it fails nothing (downloads keep working via the token-free tv default, so nothing
# reds). The match is plugin↔provider — NOT ytptube's own version, which lives on a
# different line — so it cannot be asserted at build time; the enforcement is this shared
# file plus the bump procedure below. jim60105's Rust port (v0.8.x) is a separate version
# lineage that major-mismatches the 1.x plugin: always Brainicism's own provider here.
#
# THE VERSION DID NOT MOVE IN THE MIGRATION MR. Both digests are byte-identical to the
# ones compose carried before, so the cutover changed the MECHANISM only and any behaviour
# change at the switch is a migration bug, never a version surprise.
#
# MOVED BY THE PRESS, AS A PAIR ([[press-recipe-versions]] part 2, 2026-09-03): each
# recipe below carries its own `let` (the version-tag class — the walker parses a file's
# calls one by one), both move to their newest release tag on every press, and the receipt
# prints them as one `pair(ytqueue): …` clause. The walker cannot read the plugin BUNDLED
# in the ytptube image, so the pair invariant is proven where it always was — the live
# log — and that check is now machinery: msa2's health publisher reds `hosts_msa2` with
# `ytqueue-pair-mismatch` on the warning (hosts/msa2/health-publisher.nix), so the press
# drain and the wall see the day the two majors part. bgutil's OCI version label reads
# `master-node` (measured), which is why its version comes from the TAG.
# ⚠ yt-dlp INSIDE the ytptube image still updates ITSELF at runtime
# (YTP_YTDLP_AUTO_UPDATE in compose — ADR-0028's felddy precedent;
# weighed at the migration and KEPT, Daniel 2026-09-01). The recipes pin everything else.
#
# TO BUMP BY HAND — the PAIR, together, never one side alone:
#   1. Pick the new ytptube tag; read its release notes / image for the bundled bgutil
#      plugin version, and pick the provider tag with the SAME MAJOR.
#   2. Prefetch each WITH the final name and tag you intend to use here — they are not
#      cosmetic: `finalImageName`/`finalImageTag` land in the tarball's manifest RepoTags,
#      so they change the fixed-output hash (the kokoro lesson).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/arabcoders/ytptube \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name ytptube --final-image-tag v<X.Y.Z>-<first 12 hex of the digest>
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name brainicism/bgutil-ytdlp-pot-provider \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name bgutil --final-image-tag <X.Y.Z>-<first 12 hex of the digest>
#
#   3. Paste imageDigest + hash below, move each finalImageTag to match. If tag and hash
#      ever disagree, nix's own `got:` line on the failed build is the authority.
#   4. AFTER the landing, re-check the live log — the warning's absence is the pairing
#      proof (the health publisher greps the same line on its timer):
#        docker logs ytqueue-app 2>&1 | grep -i mismatch     # expect NOTHING
{ pkgs }:
{
  # YTPTube — the queue + REST API + status UI + yt-dlp (compose service `app`).
  ytptube = let
    # The version-tag class (the header): `latest` shared `v2.7.2`'s digest when measured
    # and the OCI label reads `v2.7.2-amd64`; the shape needs neither.
    trackedTag = "v*.*.*";
    versionFrom = "tag";
  in pkgs.dockerTools.pullImage {
    imageName = "ghcr.io/arabcoders/ytptube";
    imageDigest = "sha256:8f099c5d9426521fa7307d5137be1b219eac4ef429091ee63f63297fce606bd7";
    hash = "sha256-0LwadvFxqokjm+Si8+9cgKEi0xn0MjxVnpdKzN/SbiE=";
    finalImageName = "ytptube";
    finalImageTag = "v2.7.4-8f099c5d9426";
    os = "linux";
    arch = "amd64";
  };

  # bgutil — the PO-token PROVIDER server (compose service `bgutil`); major-matches the
  # plugin bundled in the ytptube image above — see the pair rule in the header.
  bgutil = let
    # The version-tag class (the header): Brainicism's release tags carry no `v` and the
    # `-node` variant IS the plain tag (`1.3.2` == `1.3.2-node` == `latest`, measured).
    trackedTag = "*.*.*";
    versionFrom = "tag";
  in pkgs.dockerTools.pullImage {
    imageName = "brainicism/bgutil-ytdlp-pot-provider";
    imageDigest = "sha256:d7d34108b76e52c7d3b575fe9e797e4bf41c1b2a08f80c5292eff6f851ce8472";
    hash = "sha256-19cnoW02K91AjXXBLisfFXcF7qQ7ZYuQKM7PZ8uOB6Q=";
    finalImageName = "bgutil";
    finalImageTag = "2.0.2-d7d34108b76e";
    os = "linux";
    arch = "amd64";
  };
}
