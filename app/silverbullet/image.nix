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
  # HELD ON 2.12.1, MOVED BY NOTHING (Daniel, 2026-11-29, at [[pi-consolidation]] #13: "Hold it
  # entirely"; update-guide.md, «Moved by hand»; ADR-0075's amendment of that day) until
  # [[silverbullet-3]] teaches the gate's checks 3.0. 3.0 runs scripts, styles and plugs only from
  # pages under Library/ and moved Libraries into its Workbench, and built on msa2 against 3.0.1
  # two checks went red: `checks.silverbullet-code` could not look, its plain forms outside
  # Library/ not running, and `checks.silverbullet-fetch` lost its socket at «Library: Update All».
  # With no `trackedTag` the walker never touches this file (press/rules.py, `parse_tracking`: the
  # opt-out), so the line below is read by nothing until it does. Until the hold the two contract
  # lines were here: the version-tag class (update-guide.md §Vendor recipes), the tracked shape
  # `*.*.*-slim` — the tags that FULLY match it, which leaves out `2.11.1`, `latest-slim` and
  # `edge-slim` (pick_version_tag on the live tag list, 2026-09-27) — and the version from `tag`.
  # SilverBullet releases carry no `v`.
  #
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
  imageDigest = "sha256:7e24c16d31a3f4b4a4832ed64ec585e605a1e275b7c35917d385176f0b40415c";
  hash = "sha256-zSd5i/TScPBiqddz534XLdCnNF4LgD1FShVpk4lTQ9A=";
  finalImageName = "silverbullet";
  finalImageTag = "2.12.1-slim-7e24c16d31a3";
  os = "linux";
  arch = "amd64";
}
