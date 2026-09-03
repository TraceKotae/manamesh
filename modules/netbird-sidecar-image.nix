# modules/netbird-sidecar-image.nix — the mesh sidecar every lane-2 pod runs, as ONE
# pullImage recipe (ADR-0075; blessed by ADR-0080:128 — "the shared netbird-sidecar
# pullImage drv serves lane 2 indefinitely"). Decided by Daniel 2026-08-18 in the
# [[update-one-press]] design round; built by [[netbird-sidecar-drv]] 2026-08-28.
#
# WHAT THIS REPLACES. The same literal `netbirdio/netbird:0.77.0@sha256:fcf1d37d…` line
# was copied into 25 `app/*/compose.yaml` files (re-grepped 2026-08-28, never decremented
# on faith). Moving the fleet meant editing 25 files by hand — which is why, in the whole
# life of the estate, it was moved by hand exactly as often as that cost predicts.
# `modules/service-pod.nix` now appends this drv to EVERY pod's images, so the fleet's
# sidecar version is this file and nothing else.
#
# WHY THIS PIN ROTS FASTEST IN THE ESTATE, and why it is session 1 of [[estate-nix-native]]:
# the netbird HOST agent moves on every press through the ADR-0019 unstable overlay while
# the sidecar was a frozen digest nothing proposed. Agent-vs-sidecar skew was therefore
# STRUCTURAL, widening at every press — not an accident anyone forgot to fix.
#
# THE VERSION DOES NOT MOVE IN THE MR THAT INTRODUCED THIS FILE. The digest below is
# byte-identical to the one all 25 compose files carried before the migration (the gitlab
# and kokoro precedent), so the cutover changes the MECHANISM only: any behaviour change
# at the switch is a migration bug, never a version surprise.
#
# MOVED BY THE PRESS since 2026-09-03 ([[netbird-sidecar-version-picker]]; the shape Daniel
# decided 2026-08-29, ADR-0075's amendment of that day): `resolve_netbird()` in
# update-press.py DERIVES the target from `pkgs.netbird.version` — the version nixpkgs
# already chose for the HOST agent through the ADR-0019 overlay, read out of the lock the
# press has just moved — asks Docker Hub for exactly one thing, that version's digest,
# prefetches and rewrites the three pin lines below. The press discovers nothing, so this is
# not an exception to ADR-0075's "no discovery for ordinary services" rule, and agent-vs-
# sidecar skew stops being representable. Every unreadable input holds netbird by name; a
# host agent OLDER than the sidecar holds too (a machine never moves this backwards).
# ⚠ The target is read AFTER `nix flake update` (main() orders it so) — inverted, this pin
# would trail the agent by exactly one press, forever, green at every gate.
# This file declares NO `trackedTag` on purpose: it is paired, not walked.
#
# THE LAYOUT BELOW IS A CONTRACT, not a style. update-press.py's `parse_recipe` /
# `rewrite_recipe` (and both upgrade tickets) parse recipes pure-regex: ONE attr per line,
# literal double-quoted strings, each of imageName / imageDigest / finalImageTag / hash
# appearing EXACTLY once. `resolve_netbird()` parses this
# file on every press. `finalImageTag` = vendor tag + the digest's first 12 hex
# (`_pin_tag`): the tag IS the pin, so even a same-tag digest refresh moves the ref.
#
# `finalImageName` is LOAD-BEARING, not cosmetic (ADR-0075's sharp edge): without it the
# compose env var is derived from the registry path (`NETBIRDIO_NETBIRD_IMAGE`), and it is
# also written into the tarball's manifest RepoTags, so it changes the fixed-output hash.
#
# TO BUMP BY HAND (the press pairs this to the host agent on every run now): run the
# prefetch WITH the final name and tag you intend to use here — they are
# not cosmetic, and omitting them returns a hash this recipe will reject:
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name netbirdio/netbird \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name netbird --final-image-tag <X.Y.Z>-<first 12 hex of the digest>
#
# It prints this argument set verbatim. Paste imageDigest + hash and move finalImageTag to
# match; nix's own `got:` line on a failed build is the authority if they ever disagree.
# One file, then watch 24 pods converge — that is the fleet bump this file exists for.
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "netbirdio/netbird";
  imageDigest = "sha256:fcf1d37d1a9b8c65e2968193d8762896750cfb4e81b04862b1b464f4eede3b9e";
  hash = "sha256-COe5eNUWiY2ROKlJqb8sTeqUeALlcRuuvoj4WC/oX6A=";
  finalImageName = "netbird";
  finalImageTag = "0.77.0-fcf1d37d1a9b";
  os = "linux";
  arch = "amd64";
}
