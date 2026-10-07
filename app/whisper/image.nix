# The whisper image as a nix derivation (ADR-0075) — the estate's first store-built
# image, and since 2026-09-09 its first GPU consumer's ([[whisper-card-lane]], ADR-0084):
# the python env carries CTranslate2 WITH HIP for gfx1201 — unstable's recipe built in the
# release's package set by flake.nix's `fromUnstable` overlay (stable's 4.7.2 has no ROCm
# option; a library is never taken built from another set, see there),
# so the image is ~4.4 GiB of ROCm userspace heavier and the forge gate compiles the
# library itself (no public cache has this variant). dockerTools.streamLayeredImage: the store never holds the tar (the drv output
# is a stream script), the tag is content-derived (the tag IS the pin), and the pod
# unit docker-loads it in ExecStartPre (modules/service-pod.nix `images`).
#
# Versions are nixpkgs' at the flake.lock rev — a known, accepted trade vs the old pip
# pins (2026-08-18: faster-whisper 1.2.1 exactly; fastapi/uvicorn/python-multipart a
# little behind pip). Version *policy* would be a pinned package attribute here, never
# a bot rule (ADR-0073 rule 7).
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: with ps; [
    fastapi
    uvicorn
    python-multipart
    faster-whisper
  ]);

  # /app/app/*.py — EVERY non-test module in app/, by glob rather than by name.
  #
  # ⚠ It was a three-name list until 2026-09-12, and that list is a class of failure the gate
  # cannot see: `whisper-tests` runs against ${./app} — the SOURCE tree — so a new module
  # imported by main.py passes every check and is then missing from the image. Adding
  # gpuqueue.py ([[gpu-job-queue]]) did exactly that: green gate, green main, and the container
  # crash-looped on `ImportError: cannot import name 'gpuqueue' from 'app'` the moment it
  # landed. A glob cannot be forgotten; the cost, accepted, is that a stray .py in this
  # directory would ship as dead weight.
  #
  # Tests still stay OUT of the image — they run in the flake check, against this same python
  # env — and that is now the only thing the filter decides.
  # The source, with the tests filtered OUT of the store path itself rather than out of the
  # copy loop. Two reasons, and the second is not obvious: filtering here means a test-only
  # edit does not move this derivation's hash, so it does not rebuild a 4.96 GB image or make
  # the gate re-push one. Filtering in the loop would have shipped the same files and churned
  # the image on every test change.
  appSrc = pkgs.lib.cleanSourceWith {
    src = ./app;
    name = "whisper-app-src";
    filter = path: _type: !(pkgs.lib.hasPrefix "test_" (baseNameOf path));
  };
  appRoot = pkgs.runCommand "whisper-app" { } ''
    for f in ${appSrc}/*.py; do
      install -Dm444 "$f" "$out/app/app/$(basename "$f")"
    done
    # The image is useless without these two, and a silently empty app root would present as
    # a uvicorn import error at 3 a.m. rather than as a failed build here.
    for required in __init__.py main.py engine.py; do
      test -f "$out/app/app/$required" || { echo "whisper image: $required missing from the app root"; exit 1; }
    done
  '';

in pkgs.dockerTools.streamLayeredImage {
  name = "whisper";
  # tag: omitted on purpose — content-derived (ADR-0075).

  contents = [
    python
    pkgs.ffmpeg-headless   # full ffmpeg drags gtk4/gstreamer/pipewire: +0.6 GiB
    pkgs.curl              # healthcheck
    pkgs.cacert            # HF model download needs a trust root
    pkgs.bashInteractive   # docker exec debug shell
    appRoot
  ];

  # dockerTools images ship no /tmp, no /etc/passwd and no mount points. All three are
  # load-bearing: uploads stream to NamedTemporaryFile under /tmp (a tmpfs in compose,
  # the image's /tmp is the mount point), the container runs as the PINNED uid 1500
  # (compose `user:`; the passwd/group lines make it a name, and give python a home to
  # resolve — HOME=/tmp), and /models is where compose mounts the HF cache (HF_HOME).
  extraCommands = ''
    mkdir -p tmp models etc var/lib/whisper-state
    chmod 1777 tmp
    echo "root:x:0:0:root:/root:/bin/sh" > etc/passwd
    echo "whisper:x:1500:1500:whisper:/tmp:/bin/sh" >> etc/passwd
    echo "root:x:0:" > etc/group
    echo "whisper:x:1500:" >> etc/group
    echo "render:x:303:whisper" >> etc/group
  '';

  config = {
    WorkingDir = "/app";
    Env = [
      "PATH=/bin"
      "HOME=/tmp"
      "HF_HOME=/models"
      "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
      "WHISPER_MODEL=large-v3"
      # auto = the card if the pod was handed a grant (GPU_BDF), else the CPU
      # (app/whisper/app/engine.py config_from_env); compose says `cuda` outright.
      "WHISPER_DEVICE=auto"
    ];
    ExposedPorts."8000/tcp" = { };
    # Single worker is LOAD-BEARING, not a tuning choice: the FIFO queue that
    # serializes transcriptions (OOM protection) lives in-process.
    Cmd = [ "uvicorn" "app.main:app" "--host" "0.0.0.0" "--port" "8000" "--workers" "1" ];
    # start-period covers a cold start with an EMPTY model cache (first-ever boot
    # downloads ~3 GB); warm starts are ready well under a minute. /health answers
    # during transcription — the queue runs off-loop. Durations in nanoseconds.
    Healthcheck = {
      Test = [ "CMD-SHELL" "curl -f http://localhost:8000/health || exit 1" ];
      Interval = 30000000000;
      Timeout = 10000000000;
      StartPeriod = 300000000000;
      Retries = 3;
    };
  };
}
