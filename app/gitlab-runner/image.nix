# app/gitlab-runner/image.nix — the runner image as a pullImage recipe ([[gitlab-update-path]]
# MR 2b, ADR-0075): the vendor's image, verbatim, as a fixed-output derivation the pod
# docker-loads from the store (modules/service-pod.nix `images`).
#
# finalImageTag = vendor tag + imageDigest's first 12 hex — the tag IS the pin, so a
# digest-only refresh still moves the ref the one-way door compares. The ticket
# (ci/gitlab-upgrade-ticket.sh) parses this file pure-bash and REDs a stale suffix:
# one attr per line, literal double-quoted strings — that layout is the contract.
#
# PAIRED with app/gitlab/image.nix: same major hard, runner at most 2 minors behind the
# server, ahead-in-minor allowed — the ticket evaluates the pair every MR touches.
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "gitlab/gitlab-runner";
  imageDigest = "sha256:8e049fb719162488893a9eccc48f3a05259d02f2386dfbb20f3e379a50575afd";
  hash = "sha256-Lnwyv0yRfINHBlUhBYtAXUI54itO4C+PM4PbjFVqTbU=";
  finalImageName = "gitlab-runner";
  finalImageTag = "v19.5.1-8e049fb71916";
  os = "linux";
  arch = "amd64";
}
