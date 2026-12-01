# hosts/msa2/ci-images.nix — the CI tool images' loader ([[ci-tool-images-nix]], ADR-0075's
# 2026-09-02 amendment): how a nix-built image reaches GitLab CI with no registry.
#
# The runner's docker executor creates every mirror job container on THIS host's docker
# daemon (app/gitlab-runner/compose.yaml mounts the socket, control plane only), the same
# daemon every pod unit `docker load`s its store images into. So the rendezvous is one
# oneshot unit: at every converge it makes sure the daemon holds each declared image under
# the image's FIXED tag (app/dnd-worker/image.nix: `dnd-worker:ci`; app/quartz/image.nix:
# `quartz:ci`; estate-lib's gate-image.nix: `forge-gate:nix`, for edgewalk's jobs;
# app/gitlab-runner/gate-image.nix: `forge-gate:nixci-gate`),
# and the pipeline templates name that tag with `pull_policy: never` — never pulled from
# anywhere, a missing load fails the job by name. The tag is a moving pointer in the daemon;
# the pin is the deployed generation; rollback is the previous generation's loader (its script
# is a store path and runs by hand, too — measured once, 2026-09-03 20:27Z: the previous
# generation's loader re-pointed the tag to the older image in 3 s, the current one back in
# 3 s, both images still in the daemon).
#
# ⚠ IT LOADS ONLY WHAT DOCKER LACKS ([[ci-images-load-skip]], ADR-0075's 2026-11-15
# amendment). It used to load every image at every converge, on the belief that `docker load`
# of a present image is a no-op. It is not: docker reads and writes the whole stream to find
# out — 1.83 GiB to msa2's one disk per run, and the unit ran 73 times in a boot of 28.6 h
# while the images moved three times, one image each [measured 2026-11-15]. The pod loader's
# skip key, a content-derived tag, does not carry over: these tags are fixed, and a fixed tag
# stays when the image moves. So each load leaves a RECEIPT, /var/lib/manamesh-ci-images/
# <name>_<tag>: the store path it loaded and the image id docker gave the tag. A run loads an
# image when its receipt names another store path or docker's tag no longer resolves to the
# recorded id — a hand `docker rmi`, a rollback through a loader older than the receipts — and
# a tag docker could not resolve counts as missing, never as held. The receipt is the loader's
# claim; the daemon's answer decides. tests/ci-images-load.nix fires each branch in a VM.
#
# Verifying "the daemon holds the generation's image" by hand: msa2's docker runs the
# containerd image store, where `docker image inspect … .Id` is the MANIFEST digest — it will
# never equal the tar's config sha256. Compare `RootFS.Layers` with the tar's
# `rootfs.diff_ids` (render the generation's stream locally: `nix eval --raw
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
#     switch-to-configuration starts an inactive oneshot ([[hub-press-band-phantom]]), so every
#     converge checks every image — one `docker image inspect` each when nothing moved — and
#     a hand `docker rmi` self-heals at the next one; a failed load fails the switch, which
#     deploy-pull rolls back and quarantines, exactly the signal a pod's ExecStartPre has, and
#     writes no receipt, so the next converge tries it again. Measured at the first landing
#     (2026-09-03 20:14:58Z): it ran INSIDE the switch, 4.4 s, before the runner pod's restart.
#     A plain oneshot never enters `active`, so read its fire from `ExecMainStartTimestamp` +
#     `Result` — `ActiveEnterTimestamp` stays empty by design here (an empty one reads "never
#     ran" only on a unit that reaches active). RemainAfterExit was weighed as the skip
#     and not taken: a changed unit would reload all five where one moved, and nothing would
#     look at docker again until the next change.
#   * ordered before the runner pod (and wanted by it): at boot the tag exists before the
#     runner takes its first job. Ordering does not propagate restarts — an image change
#     never touches the runner.
#   * Environment="<NAME>_<TAG>_IMAGE=name:tag" per image: the estate GC derives its docker
#     keep-set from these lines (it reads this unit because msa2 names it, below), and
#     a streamLayeredImage is created 1970-01-01, so an image the lines do not name sits on the
#     90-day LastTagTime belt alone — and a run that loads nothing tags nothing, so no converge
#     keeps it young any more. The tag is in the name because two images share one name:
#     named by image alone, `forge-gate:nix` and `forge-gate:nixci-gate` rendered one line,
#     a Nix attrset keeps the first, and `forge-gate:nixci-gate` was in no keep-set [read
#     2026-11-15]. An assertion keeps one line per image, and with it one receipt per image
#     (a receipt's name is the env name's rule with fewer characters folded).
#   * the tag must be declared (an assertion): a content-derived tag would leave the
#     templates naming an image that no longer exists after the first rebuild.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.ciImages;

  # The receipts' home, named once for StateDirectory= and for the script that writes there.
  stateName = "manamesh-ci-images";
  receiptDir = "/var/lib/${stateName}";

  ref = drv: "${drv.imageName}:${drv.imageTag}";
  envName = drv:
    "${lib.toUpper (builtins.replaceStrings [ "-" "." "/" ":" ] [ "_" "_" "_" "_" ] (ref drv))}_IMAGE";
  envNames = map envName cfg;
  sharedEnvNames = lib.unique (lib.filter (n: lib.count (x: x == n) envNames > 1) envNames);
  imageEnv = lib.listToAttrs (map (drv: lib.nameValuePair (envName drv) (ref drv)) cfg);
  receipt = drv: "${receiptDir}/${builtins.replaceStrings [ "/" ":" ] [ "_" "_" ] (ref drv)}";

  # `ensure REF RECEIPT IMAGE` — the pod loader's two bodies (modules/service-pod.nix
  # `loadImages`): a streamLayeredImage output is an executable stream script, a pullImage a
  # plain archive, and the store mode bit tells them apart. A receipt is one line,
  # "<store path> <image id>". The id after a load is read without a guard on purpose: a load
  # docker took whose tag it then cannot resolve is a fault, and the unit fails there, before
  # a receipt could claim it.
  load = pkgs.writeShellScript "manamesh-ci-images-load" ''
    set -euo pipefail
    mkdir -p ${receiptDir}
    ensure() {
      local ref=$1 receipt=$2 image=$3 id
      id=$(docker image inspect --format '{{.Id}}' -- "$ref" 2>/dev/null) || id=unresolved
      if [ -r "$receipt" ] && [ "$(cat -- "$receipt")" = "$image $id" ]; then
        echo "have $ref"
        return 0
      fi
      echo "loading $ref"
      if [ -x "$image" ]; then
        "$image" | docker load
      else
        docker load -i "$image"
      fi
      id=$(docker image inspect --format '{{.Id}}' -- "$ref")
      printf '%s %s\n' "$image" "$id" >"$receipt.new"
      mv -f -- "$receipt.new" "$receipt"
    }
    ${lib.concatMapStrings (drv: ''
      ensure ${lib.escapeShellArg (ref drv)} ${lib.escapeShellArg (receipt drv)} ${drv}
    '') cfg}
  '';
in
{
  options.manamesh.ciImages = lib.mkOption {
    type = lib.types.listOf lib.types.package;
    default = [ ];
    description = ''
      Store-built CI tool images (dockerTools derivations with a DECLARED tag) that this
      host's docker daemon holds under that tag, loaded at a converge that finds the daemon
      without the generation's image, for GitLab CI jobs that name the tag with
      `pull_policy: never`. See the module header.
    '';
  };

  config = lib.mkIf (cfg != [ ]) {
    assertions = map (drv: {
      assertion = builtins.match "[0-9a-z]{32}" drv.imageTag == null;
      message = "manamesh.ciImages: ${drv.imageName} has a content-derived tag (${drv.imageTag}) — a CI image declares a fixed `tag` (app/dnd-worker/image.nix), or the templates name an image that vanishes at the next rebuild";
    }) cfg ++ map (drv: {
      # The images' package set ([[images-own-pin]], ADR-0080's amendment of 2026-11-23): a CI
      # image built from another set would move with the hosts' next release
      # (modules/images-overlay.nix).
      assertion = (drv.packageSet or null) == "images";
      message = "manamesh.ciImages: ${drv.imageName}:${drv.imageTag} is not built from the images' package set — its recipe takes `{ pkgs = imagePkgs; }` (flake.nix, modules/images-overlay.nix; ADR-0080's amendment of 2026-11-23), or a release bump of the hosts moves it with them";
    }) cfg ++ [{
      assertion = sharedEnvNames == [ ];
      message = "manamesh.ciImages: ${lib.concatStringsSep ", " sharedEnvNames} named by more than one image — the unit's Environment= keeps the first, and the estate GC's keep-set (estate-lib's estate-gc.nix) would never name the others (hosts/msa2/ci-images.nix)";
    }];

    # The estate GC reads a unit's <NAME>_IMAGE= lines only when the box names the unit (estate-lib's
    # estate-gc.nix): without this line every image below would sit on the 90-day belt alone.
    manamesh.estateGc.imageUnits = [ "manamesh-ci-images.service" ];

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
        StateDirectory = stateName;
      };
    };

    systemd.services.manamesh-pod-gitlab-runner.wants = [ "manamesh-ci-images.service" ];
  };
}
