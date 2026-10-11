# app/silverbullet/image.nix — SilverBullet's image as a pullImage recipe (ADR-0075): the vendor image,
# VERBATIM, as a fixed-output derivation the pod docker-loads from the store (modules/service-pod.nix
# `images`). The pod's other seats (sidecar, nginx) ride the shared recipes.
#
# ⭐ WHY THIS SERVICE IS LANE 2 (ADR-0091): nixpkgs 26.05 ships 2.6.1 with a `services.silverbullet`
# module — five minors behind and older than multi-space — and its unit has no git, so the server keeps
# no history; unstable trails the vendor. ADR-0080's amendment prefers "nix pulls, docker runs" unless
# lane 1 has a big advantage, and here it has none.
#
# ⭐ THE SLIM VARIANT (Daniel, 2026-09-28: "compatibility and usablility"): the app runs in the browser,
# the same in both images. The default image adds only Chromium for the Runtime API — experimental
# upstream, for scripted access (the `sb` CLI), and a server-side browser running a space's code. Slim
# answers /.runtime/* with 503.
#
# TO BUMP BY HAND (the press does this on every run — a hand bump is for a day nothing presses):
# re-resolve the tag's INDEX digest (the tag's Docker-Content-Digest), then run the prefetch WITH the
# final name and tag — they land in the tarball's manifest RepoTags and change the hash:
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name ghcr.io/silverbulletmd/silverbullet \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name silverbullet --final-image-tag <X.Y.Z>-slim-<first 12 hex of the digest>
{ pkgs }:
let
  # MOVED BY THE PRESS — the version-tag class (update-guide.md §Vendor recipes): the walker keeps the
  # tags that FULLY match the shape, takes the highest and HEADs it for the digest; the version is the
  # tag. `*.*.*-slim` matches `2.11.1-slim` and never `2.11.1`, `latest-slim` or `edge-slim`
  # (pick_version_tag on the live tag list, 2026-09-27). SilverBullet releases carry no `v`.
  trackedTag = "*.*.*-slim";
  versionFrom = "tag";
  # After every move the press lands, it waits for this row — msa2's look at the synced spaces, pushed
  # every five minutes from the boot that brings the move up — to go green, and reds at once when it goes
  # red (ADR-0065's 2026-09-28 amendment; hosts/msa2/silverbullet-users.nix). The look signs in to the
  # new release's Dashboard, reads each synced space's own sync status, asks GitLab from inside the seat
  # and tells the server to sync: the work the release has to do, re-proven on it. BEFORE the merge the
  # gate runs the new image itself — checks.silverbullet-image, app/silverbullet/image-check.nix — with
  # the accounts check and the look whole against it; that check takes this recipe's derivation as its
  # input, so nothing here names it and nothing is rewritten ([[silverbullet-image-in-gate]]).
  landingBar = "services_silverbullet-spaces";
in
pkgs.dockerTools.pullImage {
  imageName = "ghcr.io/silverbulletmd/silverbullet";
  imageDigest = "sha256:af31fc55b735658aed827fff7f75acca1fff97516d1ac11cca40011b3622d345";
  hash = "sha256-KsMJQhdHCf+X6P/5yAZrQiIVWT3eNH8/CeBrJJtmR8M=";
  finalImageName = "silverbullet";
  finalImageTag = "2.12.0-slim-af31fc55b735";
  os = "linux";
  arch = "amd64";
}
