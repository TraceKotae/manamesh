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
  imageDigest = "sha256:6d4cdfe23443fa5463bffa65cba9074a4517f68784756b69bcc362ca86f3d4c6";
  hash = "sha256-HZ+MnIKRY3N6X+DRF6IoB8dsxKbMKbMfBxf5Ow9likQ=";
  finalImageName = "gitlab-runner";
  finalImageTag = "v19.5.2-6d4cdfe23443";
  os = "linux";
  arch = "amd64";
}
