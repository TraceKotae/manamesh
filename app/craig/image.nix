# app/craig/image.nix — Craig v3, upstream's own image, VERBATIM, as a pullImage recipe
# (ADR-0075's pure-pullImage body; lane 2 per ADR-0080 — a vendor OCI image is the artifact).
# The pod docker-loads it from the store (modules/service-pod.nix `images`) and runs it as six
# containers by name (compose.yaml). Nothing is added to it and nothing is patched.
#
# ⭐ WHY UPSTREAM'S IMAGE (Daniel, 2026-11-21: "what about switching craig back to be docker
# run? This might be easier as i believe upstream publishes a docker image." · "1. yes";
# [[craig-v3-hop]]). Until v3 this file BUILT Craig from v2's source: a prebuilt Node 18
# patched onto nix's libraries, Prisma's engines, pm2, fdkaac and two NFS lock patches. Upstream
# froze v2 on 2026-08-03, and that Node dumps core on NixOS 26.11's libraries. Upstream's image
# brings its own userspace (Debian trixie, Node 24), so a NixOS release no longer touches Craig;
# and with the raw recordings on msa2's own disk the lock patches have no reason left.
#
# ⚠ UPSTREAM NAMES NO VERSION. Images are tagged by branch name only — `master`, and one tag
# per feature branch — `:latest` has never been pushed, there are no git tags or releases,
# the image carries no labels, and its environment names Node's version and nothing of
# Craig's. The source commit appears only in the build's attestation. So this recipe declares
# NO tracked tag (the tts engine's form) and is MOVED BY HAND, by decision (Daniel, 2026-11-21:
# "D5 a)" — ADR-0075's amendment of that day; update-guide.md's list of what is moved by hand;
# [[craig-image-updates]]). Nothing watches upstream for it yet ([[press-hand-moved-upstream]]).
#
# THE PIN, measured 2026-11-21: `master` at the digest below — the index (amd64 plus a
# provenance attestation), built 2026-11-16T01:58Z by upstream's CI from a5a6de69
# ("feat: encrypt tokens in db (#343)", the attestation's CRAIG_VERSION build-arg). master's
# head that day, 6152e112, changed only upstream's sample nginx.conf, which config/nginx.conf
# follows.
#
# TO BUMP BY HAND — read upstream's changes between the pinned commit and the new one FIRST:
# `master` changed its own settings twice in November 2026 (DOWNLOAD_URL folded two variables
# on 11-01; TOKEN_ENCRYPTION_KEYS on 11-16), and an image that pulls fine can carry such a change
# into a pod that does not start. The files to diff, and who leans on each:
#   - docker.env.example, docker-compose.yml, docker/services.cjs — the settings (compose.yaml);
#   - apps/kitchen/src/index.ts, packages/types/src/kitchen.d.ts — kitchen's job API, which the
#     exporter asks directly (exporter/export-recordings.sh; its stand-in in tools/exporter_test.py);
#   - apps/bot/src/sharding/modules/control.ts, apps/bot/src/config.ts — the control API the bot's
#     health check asks (config/bot-health.cjs; its stand-in in tools/bot_health_test.py);
#   - apps/kitchen/src/util/index.ts (fileNameFromUser) — the track names the D&D worker parses
#     (app/dnd-worker/app/transcribe.py, parse_speaker_from_filename).
# A change to a contract changes its stand-in in the same change. The new build's commit is its
# attestation's CRAIG_VERSION. Then
# prefetch WITH the final name and tag you intend to use here — they are not cosmetic (they land
# in the tarball's RepoTags and change the fixed-output hash):
#
#   nix shell --inputs-from . nixpkgs#nix-prefetch-docker -c nix-prefetch-docker \
#     --image-name ghcr.io/craigchat/craig --image-digest sha256:<new> \
#     --arch amd64 --os linux --json \
#     --final-image-name craig --final-image-tag master-<first 12 hex of the digest>
#
# Paste imageDigest + hash below and move finalImageTag to match. If tag and hash ever
# disagree, nix's own `got:` line on the failed build is the authority.
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/craigchat/craig";
  imageDigest = "sha256:4a6773f45bb8c7cc6bb033e053a25710f16d427720960a7435c1aa2bf350d44d";
  hash = "sha256-G7RMY73nAZsHbWpPpxC1Z6j32vO8uwP5QIcZZzU8fCg=";
  finalImageName = "craig";
  finalImageTag = "master-4a6773f45bb8";
  os = "linux";
  arch = "amd64";
}
