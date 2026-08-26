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
  imageDigest = "sha256:74209bd51542dc0cb8aa584f103b34c857ff240c3a275559af307c1cb1efbe4f";
  hash = "sha256-4DNOTgfxikrtJhzQY/LXPLyp6cyXZwWsMRF5u5aW7O0=";
  finalImageName = "gitlab-runner";
  finalImageTag = "v19.3.1-74209bd51542";
  os = "linux";
  arch = "amd64";
}
