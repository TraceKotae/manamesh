# The whisper image as a nix derivation (ADR-0075) — the estate's first store-built
# image. dockerTools.streamLayeredImage: the store never holds the tar (the drv output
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

  # /app/app/{__init__,main}.py — the FastAPI wrapper. Tests stay OUT of the image;
  # they run in the flake check (whisper-tests), against this same python env.
  appRoot = pkgs.runCommand "whisper-app" { } ''
    install -Dm444 ${./app/__init__.py} $out/app/app/__init__.py
    install -Dm444 ${./app/main.py}     $out/app/app/main.py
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

  # dockerTools images ship no /tmp and no $HOME — both load-bearing here: uploads
  # stream to NamedTemporaryFile, and the HF model cache resolves via ~ (the compose
  # bind mounts /var/lib/whisper/model-cache onto /root/.cache/huggingface).
  extraCommands = ''
    mkdir -p tmp root
    chmod 1777 tmp
  '';

  config = {
    WorkingDir = "/app";
    Env = [
      "PATH=/bin"
      "HOME=/root"
      "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
      "WHISPER_MODEL=large-v3"
      "WHISPER_DEVICE=auto"
      "WHISPER_COMPUTE_TYPE=auto"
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
