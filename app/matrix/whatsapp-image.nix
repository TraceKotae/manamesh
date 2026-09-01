# app/matrix/whatsapp-image.nix — the mautrix-whatsapp bridge (ADR-0048) as a
# pullImage recipe (ADR-0075; lane 2 per ADR-0080 and [[service-shape-migrate-matrix]],
# the lane decision recorded once in synapse-image.nix — read that header first).
#
# Version note: `v0.2608.0` is mautrix calver — 0.<YYMM>.<patch>, i.e. the 2026-08
# release; nixpkgs spells the same version "26.08" (exact parity measured at the lane
# decision, 2026-09-01). The bridge chases WhatsApp's moving protocol, so of the three
# recipes in this pod it is the one where "behind" eventually means BROKEN, not stale —
# which is why it is a named customer of [[press-recipe-versions]] (tracked tag
# `latest`, version read from the OCI label).
#
# THE VERSION DOES NOT MOVE IN THIS MR (the discipline: synapse-image.nix header).
# Current at introduction (update-guide.md §3, snapshot 2026-08-23).
#
# ⚠ The press does not refresh it yet — bumps stay deliberate manual MRs against this
# readable number until [[press-recipe-versions]] lands.
#
# TO BUMP:
#   nix run nixpkgs#nix-prefetch-docker -- --image-name dock.mau.dev/mautrix/whatsapp \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name mautrix-whatsapp --final-image-tag v<0.YYMM.P>-<first 12 hex of digest>
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "dock.mau.dev/mautrix/whatsapp";
  imageDigest = "sha256:86237c4d0d33a1e08910b1f820e6c561f9b8e21dc26943caf266e01021087002";
  hash = "sha256-C6Ki91cE0njm3Y95MkxvlWK2yklC+w2gb4TjLykqO4c=";
  finalImageName = "mautrix-whatsapp";
  finalImageTag = "v0.2608.0-86237c4d0d33";
  os = "linux";
  arch = "amd64";
}
