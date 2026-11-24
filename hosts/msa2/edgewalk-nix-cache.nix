# hosts/msa2/edgewalk-nix-cache.nix — the edgewalk lane's /nix volume as a cache and nothing else
# ([[edgewalk-nix-volume-seed]]): estate-lib's nix-cache-volume.nix, the shape nixci's gate volume has
# (ADR-0096's amendment of 2026-10-30). That file's header is the record; what this box hands it is below.
# The units follow the volume's name: edgewalk-nix-volume, edgewalk-nix-gc (Mon 02:30, msa2's clock).
# edgewalk's dotnet-test roots both shells per pipeline, under gcroots/gate/<sha>/. A failed run is a failed
# unit, and hosts/msa2/health-publisher.nix reads the timer and the receipt: both on `hosts_msa2`, no row of
# their own.
{ lib, imagePkgs, estate-lib, ... }:
let
  image = import "${estate-lib}/gate-image.nix" { pkgs = imagePkgs; };
  volume = "edgewalk-nix";
in
{
  imports = [ "${estate-lib}/nix-cache-volume.nix" ];

  manamesh.nixCacheVolume = {
    inherit volume;
    image = "${image.imageName}:${image.imageTag}";
    runnerUnit = "manamesh-pod-gitlab-runner";
  };

  # The volume's name lives in two dialects, and a collector pointed at a volume no lane mounts would
  # report ok forever on nothing: the lane's line is read here, at eval, never trusted to match.
  assertions = [{
    assertion = lib.hasInfix ''volumes = ["${volume}:/nix"]'' (builtins.readFile ../../app/gitlab-runner/config.toml);
    message = "manamesh.nixCacheVolume: app/gitlab-runner/config.toml mounts no \"${volume}:/nix\", so nothing this collects is what a lane uses";
  }];
}
