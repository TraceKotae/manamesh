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
# carries the version. While the engine is HELD (below), a hand MR is the only mover.
#
# THE VERSION DOES NOT MOVE IN THIS MR. The digest below is byte-identical to the one
# compose carried before the migration, so the cutover changes the MECHANISM only and any
# behaviour change at the switch is a migration bug, never a version surprise.
#
# ⚠ HELD ON 1.x, MOVED BY HAND, UNTIL THE 2.0 MIGRATION (Daniel, 2026-09-13; ADR-0065's
# 2026-09-13 amendment; [[kestra-2-migration]]). From 2026-09-03 the press moved this recipe
# by the tag shape v*.*.*, majors included, with the gate job's copy as its lockstep and the
# exec heartbeat as its landing bar. The first press after Kestra 2.0 shipped (2026-09-13,
# MR !776) proposed v2.0.1, and 2.0's CLI has no `flow validate --local`, the command the gate
# job runs ("Unmatched arguments … Did you mean: flow test or flow delete?"), so the gate
# validated no flow at all; the flow-sync unit's `flow namespace update`, deprecated in 1.3,
# fails non-fatally, so a landing would have stopped syncing flows with nothing red. This
# recipe therefore declares no tracked tag, the walker's opt-out (minecraft's precedent): the
# press never touches it, 1.3.x patches included. The migration moves the gate job, the flow
# sync and the flows to 2.0, then restores the four contract lines this file carried —
# trackedTag v*.*.*, versionFrom tag, lockstep ci/forge-gate.yml, landingBar
# services_exec-heartbeat. The gate job's copy stays enforced meanwhile (the declared-pin
# lint's `# lockstep:` check reads this file). The release image's OCI version label reads
# `nightly` (measured), which is why the version comes from the TAG.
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
pkgs.dockerTools.pullImage {
  imageName = "kestra/kestra";
  imageDigest = "sha256:a49498406ec4433d376196dd00d9211328a1a88089615a100bff9f6e152c02f6";
  hash = "sha256-3Xk7oaPhRTocpl0es6s4chl8Kxy+8qy3iCYlCgqoCKU=";
  finalImageName = "kestra";
  finalImageTag = "v1.3.37-a49498406ec4";
  os = "linux";
  arch = "amd64";
}
