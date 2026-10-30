# hosts/msa2/ci-images.nix — the CI tool images' loader ([[ci-tool-images-nix]], ADR-0075's
# 2026-09-02 amendment): how a nix-built image reaches GitLab CI with no registry.
#
# The runner's docker executor creates every mirror job container on THIS host's docker
# daemon (app/gitlab-runner/compose.yaml mounts the socket, control plane only), the same
# daemon every pod unit `docker load`s its store images into. So the rendezvous is one
# oneshot unit: at every converge it streams each declared image into the daemon under the
# image's FIXED tag (app/dnd-worker/image.nix: `dnd-worker:ci`; app/quartz-builder/image.nix:
# `quartz-builder:ci`; app/quartz/image.nix: `quartz:ci`; estate-lib's gate-image.nix:
# `forge-gate:nix`, for edgewalk's jobs), and the pipeline templates
# name that tag with `pull_policy: never` — never pulled from anywhere, a missing load fails
# the job by name. The tag is a moving pointer in the daemon; the pin is the deployed
# generation; rollback is the previous generation's loader (its script is a store path and
# runs by hand, too — measured once, 2026-09-03 20:27Z: the previous generation's loader
# re-pointed the tag to the older image in 3 s, the current one back in 3 s, both images
# still in the daemon).
#
# Verifying "the daemon holds the generation's image": msa2's docker runs the containerd
# image store, where `docker image inspect … .Id` is the MANIFEST digest — it will never
# equal the tar's config sha256. Compare `RootFS.Layers` with the tar's `rootfs.diff_ids`
# (render the generation's stream locally: `nix eval --raw
# '.#nixosConfigurations.msa2.config.manamesh.ciImages' --apply 'l: (builtins.head l).drvPath'`,
# build it, run it into a tar, read the config) — measured equal, 56 layers, 2026-09-03.
#
# Why a unit of its own and not the runner pod's `images` list: the pod loader bounces the
# pod when an image changes, and a runner bounce kills every job in flight (a 20-hour
# transcribe included). Here a changed image re-points the tag underneath a running lane;
# a job already started keeps its image ID, the next job gets the new one. Two limits,
# recorded in the goal's Briefing: the image exists only on daemons where this loader runs
# (msa2 — where every mirror job runs), and a job starting mid-converge may get either.
#
# Shape, and why each line:
#   * Type=oneshot WITHOUT RemainAfterExit, wantedBy multi-user.target: every
#     switch-to-configuration starts an inactive oneshot (the CLAUDE.md lesson), so every
#     converge re-loads — cheap (`docker load` of a present image is a no-op) and
#     self-healing after a hand `docker rmi` — and a failed load fails the switch, which
#     deploy-pull rolls back and quarantines, exactly the signal a pod's ExecStartPre has.
#     Measured at the first landing (2026-09-03 20:14:58Z): it ran INSIDE the switch, 4.4 s,
#     before the runner pod's restart. A plain oneshot never enters `active`, so read its
#     fire from `ExecMainStartTimestamp` + `Result` — `ActiveEnterTimestamp` stays empty by
#     design here (the CLAUDE.md "empty = never ran" tell is for units that reach active).
#   * ordered before the runner pod (and wanted by it): at boot the tag exists before the
#     runner takes its first job. Ordering does not propagate restarts — an image change
#     never touches the runner.
#   * Environment="<NAME>_IMAGE=name:tag" per image, the pod unit's rendering: the estate
#     GC derives its docker keep-set from these lines (modules/estate-gc/estate_gc.py reads
#     this unit by name), and a streamLayeredImage is created 1970-01-01, so without them
#     the loaded image would sit on the 90-day LastTagTime belt alone and be pruned.
#   * the tag must be declared (an assertion): a content-derived tag would leave the
#     templates naming an image that no longer exists after the first rebuild.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.ciImages;

  envName = drv: "${lib.toUpper (builtins.replaceStrings [ "-" ] [ "_" ] drv.imageName)}_IMAGE";
  imageEnv = lib.listToAttrs
    (map (drv: lib.nameValuePair (envName drv) "${drv.imageName}:${drv.imageTag}") cfg);

  # The pod loader's shape (modules/service-pod.nix `loadImages`): a streamLayeredImage
  # output is an executable stream script, a pullImage a plain archive — the store mode
  # bit tells them apart.
  load = pkgs.writeShellScript "manamesh-ci-images-load" ''
    set -euo pipefail
    ${lib.concatMapStrings (drv: ''
      echo "loading ${drv.imageName}:${drv.imageTag}"
      if [ -x ${drv} ]; then
        ${drv} | docker load
      else
        docker load -i ${drv}
      fi
    '') cfg}
  '';
in
{
  options.manamesh.ciImages = lib.mkOption {
    type = lib.types.listOf lib.types.package;
    default = [ ];
    description = ''
      Store-built CI tool images (dockerTools derivations with a DECLARED tag) loaded onto
      this host's docker daemon at every converge, for GitLab CI jobs that name the tag
      with `pull_policy: never`. See the module header.
    '';
  };

  config = lib.mkIf (cfg != [ ]) {
    assertions = map (drv: {
      assertion = builtins.match "[0-9a-z]{32}" drv.imageTag == null;
      message = "manamesh.ciImages: ${drv.imageName} has a content-derived tag (${drv.imageTag}) — a CI image declares a fixed `tag` (app/dnd-worker/image.nix), or the templates name an image that vanishes at the next rebuild";
    }) cfg;

    systemd.services.manamesh-ci-images = {
      description = "manamesh CI tool images: docker load from the store (ADR-0075)";
      wantedBy = [ "multi-user.target" ];
      after = [ "docker.service" ];
      requires = [ "docker.service" ];
      before = [ "manamesh-pod-gitlab-runner.service" ];
      path = [ pkgs.docker ];
      environment = imageEnv;
      serviceConfig = {
        Type = "oneshot";
        ExecStart = load;
      };
    };

    systemd.services.manamesh-pod-gitlab-runner.wants = [ "manamesh-ci-images.service" ];
  };
}
