# app/kestra/image.nix — the Kestra engine (`server standalone`) as a pullImage recipe
# (ADR-0075; lane 2 per ADR-0080 and [[service-shape-migrate-kestra]]): the vendor's
# all-plugins image, VERBATIM, as a fixed-output derivation the pod docker-loads from the
# store (modules/service-pod.nix `images`). The livekit/matrix mold; the pod's other seats
# ride the shared estate recipes (sidecar, postgres, nginx) plus ./exec-image.nix.
#
# ⭐ WHY THIS SERVICE IS LANE 2 — re-measured at pickup, not inherited. nixpkgs at this
# flake pin has NO kestra attribute at all (nix eval, 2026-09-01 — nearest names are
# kestrel/vesta); one of the estate's two genuinely vendor-only services (ADR-0080's
# residents list, which also names the pod contract: the exec sandbox IS a container
# runtime). There is no lane-1 path to measure.
#
# ⭐ THIS FILE IS THE PIN'S SINGLE SOURCE — the three-homes collapse ([[service-shape-migrate-kestra]],
# Daniel 2026-09-01). Consumers:
#   * app/kestra/compose.yaml interpolates ${KESTRA_IMAGE} (rendered off this drv's
#     imageName:imageTag by service-pod.nix);
#   * hosts/msa2/services.nix's flows-sync CLI DERIVES its `docker run` ref from this same
#     import — that pairing can no longer skew, by construction (it was comment-only once
#     and missed once: v1.3.29 server / v1.3.28 CLI, 2026-08-02);
#   * ci/forge-gate.yml's kestra-validate job carries the ONE deliberate copy — the runner
#     pulls `image:` from the registry before any repo code runs, so it cannot read the
#     store. The copy is enforced against this file twice: the job's own first step and the
#     declared-pin lint's kestra_lockstep (fail closed on any drift or unparsable side).
# TO BUMP BY HAND: move this file and the gate job's image line in one MR; nothing else
# carries the version. The press does both on every run (`lockstep` below).
#
# THE VERSION DOES NOT MOVE IN THIS MR. The digest below is byte-identical to the one
# compose carried before the migration, so the cutover changes the MECHANISM only and any
# behaviour change at the switch is a migration bug, never a version surprise.
#
# MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03) — the version-tag
# class, the `let` below, with two riders no other recipe has: `lockstep` names the gate
# job's copy, moved in the same commit or this recipe HOLDS (the lint reds any drift);
# `landingBar` names the Gatus row point 6 waits on — a green `services_exec-heartbeat`
# stamped AFTER the pods came up, bounded by the row's 25 m interval — so a restarted
# engine re-proves script tasks, not process-up (ADR-0065's landing bar, now press
# machinery). Majors auto-land too (Daniel, 2026-09-03: "autoupdate everything but
# minecraft"; ADR-0065's kestra clause amended) — the gate's flow validation runs against
# the new engine pre-merge, the landing bar after. The release image's OCI version label
# reads `nightly` (measured), which is why the version comes from the TAG.
#
# TO BUMP: pick the new tag, then run the prefetch WITH the final name and tag you intend
# to use here — they are not cosmetic. `finalImageName`/`finalImageTag` land in the
# tarball's manifest RepoTags, so they change the fixed-output hash (the kokoro lesson:
# a prefetch without them costs a full refetch).
#
#   nix run nixpkgs#nix-prefetch-docker -- --image-name kestra/kestra \
#     --image-digest sha256:<new> --arch amd64 --os linux --json \
#     --final-image-name kestra --final-image-tag v<X.Y.Z>-<first 12 hex of the digest>
#
# Then paste imageDigest + hash below, move finalImageTag to match, and move the gate
# job's image line to `kestra/kestra:v<X.Y.Z>@sha256:<new>` in the same MR (the lint
# holds you to it). If tag and hash ever disagree, nix's own `got:` line on the failed
# build is the authority.
{ pkgs }:
let
  # MOVED BY THE PRESS ([[press-recipe-versions]] part 2, 2026-09-03; ADR-0075's 2026-09-02
  # amendment): `trackedTag` is a SHAPE, not a tag — the walker lists the registry's tags,
  # keeps the FULL matches (one `*` per numeric run; a pre-release, a variant or a platform
  # suffix never matches), takes the highest and HEADs it for the digest; the version IS the
  # tag (`versionFrom = "tag"`) and the label keeps its `v`. Zero matches holds this recipe
  # by name; a newer-looking tag outside the shape is warned in the receipt. The full
  # contract: update-guide.md §Vendor recipes.
  trackedTag = "v*.*.*";
  versionFrom = "tag";
  lockstep = "ci/forge-gate.yml";
  landingBar = "services_exec-heartbeat";
in
pkgs.dockerTools.pullImage {
  imageName = "kestra/kestra";
  imageDigest = "sha256:293f7f7885099202b9f37142b313f7fd0ac991542bfcdb4321b9146daa481ebd";
  hash = "sha256-xyug6lLN0+LZZbNU4VMCROv5dAbZzFH1a0H//ULx4pg=";
  finalImageName = "kestra";
  finalImageTag = "v1.3.33-293f7f788509";
  os = "linux";
  arch = "amd64";
}
