# hosts/msa2/container-fence-reporter.nix — ask msa2's container fence whether it is in
# place, fire one real packet at it, and push the answer to Gatus on the Pi as the row
# `mesh_container-fence` (ADR-0068; the ADR-0033 host-push pattern).
#
# The fence is firewall rules (./container-egress.nix), and until 2026-10-05 nothing read
# them back: a hand stop of docker takes two of its chains away until the next boot
# ([[container-fence-docker-stop]]), and a container with no mesh interface of its own
# reached the mesh as msa2 for as long as the estate has had pods — the mesh canary was
# answered that way on every tick (./meshcanary-probe.nix has the measurement). So every
# five minutes:
#   * each chain the fence's module declares is asked for where it hangs
#     (`config.manamesh.containerEgress.hooks`, rendered here at eval — never typed twice);
#   * a throwaway container on docker's default bridge asks Gatus on the Pi by its mesh
#     address, and msa2 asks the same thing itself: answered for the container is red,
#     unanswered for the container and answered for msa2 is the fence holding;
#   * msa2's IPv6 forwarding is read, because the forwarding chains are IPv4.
# What each answer means, and the third one — a look that could not be made is neither —
# is ./container-fence-check, with a suite that fires every one of them
# (checks.container-fence-check-tests); this file's own shell is ./container-fence-report.nix.
#
# THE SEAT is the sidecar's image, the one every pod on this box already has in docker, run
# with `--pull never`: the image name and tag come from the estate's one recipe
# (modules/netbird-sidecar-image.nix), so a press that moves the sidecar moves this too.
# It is used for its busybox alone — the canary's own probe runs the same `wget`.
#
# Reuses GATUS_PUSH_TOKEN (declared in health-publisher.nix, co-imported on msa2).
{ config, lib, pkgs, imagePkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP (the whisper-IP precedent)
  fence = config.manamesh.containerEgress;

  sidecar = import ../../modules/netbird-sidecar-image.nix { pkgs = imagePkgs; };

  container-fence-check = pkgs.runCommand "container-fence-check"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./container-fence-check}/container_fence_check.py $out/bin/container-fence-check
      wrapProgram $out/bin/container-fence-check \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.docker pkgs.iptables pkgs.curl ]}
    '';

  pushUrl = "http://${pi}:8080/api/v1/endpoints/mesh_container-fence/external";
  tokenFile = config.sops.secrets.GATUS_PUSH_TOKEN.path;

  args = lib.concatStringsSep " " (
    map (h: "--hook ${h.family}:${h.parent}:${h.chain}") fence.hooks
    ++ [
      "--image ${sidecar.imageName}:${sidecar.imageTag}"
      "--url http://${pi}:8080/health"
      "--state /var/lib/container-fence-check/state.json"
      "--push-url ${pushUrl}"
      "--token-file ${tokenFile}"
    ]
  );
in
{
  assertions = [
    {
      assertion = !fence.enable || fence.hooks != [ ];
      message = ''
        container-fence-reporter: manamesh.containerEgress is enabled and declares no chain to
        watch. The row mesh_container-fence would be green on a fence nobody asked for.
      '';
    }
  ];

  systemd.services.container-fence-reporter = {
    description = "Ask the container fence whether it holds and push the answer to Gatus (ADR-0068)";
    after = [ "network-online.target" "docker.service" ];
    wants = [ "network-online.target" ];
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "container-fence-check";
      # The knock waits out a five-second request and, at worst, a docker that does not
      # answer (90 s); the oneshot default would kill a slow look and call it a failed unit.
      TimeoutStartSec = "5min";
    };
    script = import ./container-fence-report.nix {
      check = "${container-fence-check}/bin/container-fence-check";
      curl = "${pkgs.curl}/bin/curl";
      inherit pushUrl tokenFile args;
    };
  };

  systemd.timers.container-fence-reporter = {
    wantedBy = [ "timers.target" ];
    # OnActiveSec (NOT OnBootSec) — never fire into a mid-switch window (the gitlab-mirror #47 lesson).
    timerConfig = {
      OnActiveSec = "4min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
