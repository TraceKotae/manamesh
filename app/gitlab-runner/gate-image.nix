# app/gitlab-runner/gate-image.nix — the job image of msa2's `nixci-gate` lane: estate-lib's gate
# image (static busybox, bash and nix outside /nix — its header says why), handed the estate cache's
# address as that lane's jobs reach it, under a tag of its own.
#
# WHY A SECOND IMAGE ON THIS BOX. msa2 already loads `forge-gate:nix` for edgewalk's lane
# (hosts/msa2/services.nix, `manamesh.ciImages`), and that one must stay as it is: its nix.conf names
# no cache, because edgewalk is another project's lane and the cache serves the estate's whole store
# (ADR-0060's rule — fleet-owned machines only). This lane's jobs are nixci's gate and nothing else
# (app/gitlab-runner/README.md, «nixci-gate»), so its image asks the cache, and the two tags keep the
# two apart: `forge-gate:nix` knows no cache, `forge-gate:nixci-gate` asks `http://nixcache:5000`.
#
# `nixcache` is no mesh name. It is the alias the runner pod's sidecar holds on `manamesh-gate`, the
# docker network only this lane's jobs are on; the pod's forwarder answers :5000 there and carries
# the bytes to harmonia on msa2's host over the mesh (config/ci-forward.conf, ADR-0102 decision 2).
#
# The job still trusts cache.nixos.org's key alone — the only key estate-lib's recipe writes — so it
# takes from the cache what cache.nixos.org signed and what is named by its own content, and nixci's
# gate never rests on a build of msa2's.
#
# The two lines below are read by the gate (ci/declared-pin-lint.py, `# loaded:`): the lane's image
# line in config.toml names this file, and this file must declare that name and tag. The name is
# estate-lib's to give, so it is asserted here, not set.
{ pkgs, estate-lib }:
let
  name = "forge-gate";
  tag = "nixci-gate";
  image = import "${estate-lib}/gate-image.nix" {
    inherit pkgs tag;
    cache = "http://nixcache:5000";
  };
in
assert image.imageName == name;
assert image.imageTag == tag;
image
