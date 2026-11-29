# app/gitlab/image.nix — gitlab-ee as a pullImage recipe ([[gitlab-update-path]] MR 2b,
# ADR-0075: pullImage, uniform — Daniel's 2026-08-18 call): the vendor's omnibus image,
# verbatim, as a fixed-output derivation the pod docker-loads from the store
# (modules/service-pod.nix `images`). ~3.8 GiB uncompressed per version held in the
# store, accepted knowingly (ADR-0075 consequences).
#
# finalImageTag = vendor tag + imageDigest's first 12 hex — the tag IS the pin, so a
# digest-only refresh still moves the ref the one-way door compares
# (hosts/msa2/gitlab-upgrade-preflight.sh). The ticket (ci/gitlab-upgrade-ticket.sh)
# parses this file pure-bash and REDs a stale suffix: one attr per line, literal
# double-quoted strings — that layout is the contract.
#
# A version move here is an ADMISSION question (no downgrade, no skipped required stop,
# runner pairing — the ticket) AND a one-way door at the switch (migrations drained +
# fresh kopia pair — the preflight). The revert path is the kopia restore PAIR, never
# a version rollback through this pin.
{ pkgs }:
pkgs.dockerTools.pullImage {
  imageName = "gitlab/gitlab-ee";
  imageDigest = "sha256:21a4d17cf032ca88e9417a23af853ddbacf49ad08f626e41d7950039312a8d59";
  hash = "sha256-EsjSzlHpNXwQkr5JnW1XZuzxR0e+RzXHm8BSwy215n4=";
  finalImageName = "gitlab-ee";
  finalImageTag = "19.6.2-ee.0-21a4d17cf032";
  os = "linux";
  arch = "amd64";
}
