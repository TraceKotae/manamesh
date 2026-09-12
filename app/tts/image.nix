# app/tts/image.nix — the tts PORTAL as a nix derivation (ADR-0075, lane 2 per ADR-0080).
# dockerTools.streamLayeredImage: the store never holds the tar (the drv output is a stream
# script), the tag is content-derived (the tag IS the pin), and the pod unit docker-loads it
# in ExecStartPre (modules/service-pod.nix `images`) — no registry, no CI lane, no deploy
# token. The whisper mold, second user.
#
# LANE 2 IS THE DECISION, NOT THE LEFTOVER ([[service-shape-migrate-tts]]): the portal alone
# would ride lane 1 fine, but the pod's other member — remsky's Kokoro-FastAPI server — ships
# only as an OCI image, and members of one netns cannot split runtimes. The engine sets the
# lane; see kokoro-image.nix beside this file.
#
# Versions are nixpkgs' at the flake.lock rev — the accepted ADR-0075 trade, and at this pin
# they run a little BEHIND the requirements.txt they replace (measured 2026-08-23: fastapi
# 0.136.3 vs 0.141.1, uvicorn 0.40.0 vs 0.52.3, aiosqlite 0.21.0 vs 0.22.1, pydantic-settings
# 2.12.0 vs 2.15.0; httpx 0.28.1 exactly). That trade is what the `tts-tests` flake check
# exists to keep honest — it runs the real API surface against THESE versions, which the old
# pip-versioned CI gate never did (it tested versions the image did not run). Version *policy*
# would be a pinned attribute here, never a bot rule (ADR-0073 rule 7).
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: with ps; [
    fastapi
    aiosqlite
    httpx
    pydantic-settings
    uvicorn
  ] ++ ps.uvicorn.optional-dependencies.standard); # `uvicorn[standard]`, as requirements.txt had it

  # /app/app/… — the portal package. Copied WHOLESALE rather than file-by-file on purpose:
  # an explicit install list silently omits the next module someone adds, and the failure is
  # an ImportError at runtime, post-deploy. db.py resolves migrations as
  # `Path(__file__).parent / "migrations"`, so the SQL travels with the package by the same
  # copy. Tests stay OUT of the image — they run in the flake check (tts-tests) against the
  # SAME env this ships.
  appRoot = pkgs.runCommand "tts-app-src" { } ''
    mkdir -p $out/app/app
    cp -r ${./app}/. $out/app/app/
    rm -f $out/app/app/test_*.py
  '';

in pkgs.dockerTools.streamLayeredImage {
  name = "tts-app";
  # tag: omitted on purpose — content-derived (ADR-0075). Renders TTS_APP_IMAGE for compose.

  contents = [
    python
    pkgs.curl            # healthcheck only (what the Dockerfile's apt-get line bought)
    pkgs.bashInteractive # docker exec debug shell
    # The transcoder (ADR-0085 §5, app/tts/app/transcode.py). The card engine answers WAV
    # only — its vendor image carries no ffmpeg and installing one would cost the property
    # that chose it — so the format conversion happens HERE, where it autoupdates with the
    # flake. ffmpeg-headless, not pkgs.ffmpeg: the whisper/nextcloud/craig precedent, full
    # ffmpeg drags gtk4/gstreamer/pipewire for +0.6 GiB a server image never uses.
    # [verified 2026-09-12 in the copy whisper already runs] it carries libopus and
    # libmp3lame, and checks.tts-tests transcodes a real WAV so a pin that loses an encoder
    # reds in the gate rather than at 07:00 on a briefing.
    pkgs.ffmpeg-headless
    appRoot
  ];

  # dockerTools images ship no /tmp. SQLite wants one for temp b-trees/spill, and it costs
  # nothing to have. No $HOME needed here — unlike whisper, this image loads no model and
  # resolves no cache through ~.
  extraCommands = ''
    mkdir -p tmp
    chmod 1777 tmp
  '';

  config = {
    WorkingDir = "/app";
    Env = [ "PATH=/bin" ];
    # The TTS_* knobs are deliberately NOT baked here: config.py already carries the same
    # defaults, and compose.yaml sets the deploy-time ones. A third copy would be a third
    # thing to disagree.
    ExposedPorts."8000/tcp" = { };
    # Single worker is LOAD-BEARING, not tuning: the serial queue worker runs in-process
    # (one lane, ADR-0043). More uvicorn workers = one worker loop each = the single-lane
    # guarantee gone.
    Cmd = [ "uvicorn" "app.main:app" "--host" "0.0.0.0" "--port" "8000" "--workers" "1" ];
    # The portal has no model to load — it is ready in seconds (the Dockerfile's own note).
    # Durations in nanoseconds.
    Healthcheck = {
      Test = [ "CMD-SHELL" "curl -f http://localhost:8000/health || exit 1" ];
      Interval = 30000000000;
      Timeout = 10000000000;
      StartPeriod = 20000000000;
      Retries = 3;
    };
  };
}
