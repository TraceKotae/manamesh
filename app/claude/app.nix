# app/claude — the estate-written half of the LLM door, as nix: the Python env the service
# runs in and the app root it runs from. ONE definition, imported by two consumers so they can
# never drift apart (the claude-usage mold, app/claude-usage/app.nix):
#   * container.nix — what runs on msa2 (the inner systemd unit's ExecStart + cwd);
#   * flake.nix's `claude-tests` check — what the forge gate tests, the SAME env plus the
#     test-only dep (pytest; httpx is a RUNTIME dep here — app/usage.py speaks it).
# The retired CI lane pip-installed an exact `requirements.txt` for the tests and the image
# baked a second copy; here the versions are nixpkgs' at the flake pin and the press moves
# them with `nix flake update`. Measured at the 26.05 pin on 2026-08-29: python 3.13.15,
# fastapi 0.136.3, uvicorn 0.40.0, httpx 0.28.1 — the image ran python 3.14 / fastapi 0.141.1
# / uvicorn 0.52.3 / httpx 0.28.1, so the framework steps BACK a few releases to the OS set's
# (the claude-usage precedent); the test suite in the gate and the startup selftest on the
# box are the proof that the app does not care.
{ pkgs }:
let
  runtimeDeps = ps: [ ps.fastapi ps.uvicorn ps.httpx ] ++ ps.uvicorn.optional-dependencies.standard;
in
{
  # The interpreter + deps the unit runs with.
  pyEnv = pkgs.python3.withPackages runtimeDeps;

  # The same env plus what only the tests import.
  testEnv = pkgs.python3.withPackages (ps: runtimeDeps ps ++ [ ps.pytest ]);

  # The `app` package, copied WHOLESALE (the tts rule: an explicit file list silently omits
  # the next module someone adds, and the failure is an ImportError post-deploy), minus the
  # tests, which the gate runs from the source tree instead. uvicorn's default --app-dir is
  # `.`, so the unit's WorkingDirectory is this path and `app.main:app` resolves exactly as
  # the Dockerfile's WORKDIR /app + COPY app/ ./app/ did.
  appRoot = pkgs.runCommand "claude-app" { } ''
    mkdir -p $out/app
    cp -r ${./app}/. $out/app/
    rm -f $out/app/test_*.py $out/app/requirements.txt
    find $out -name __pycache__ -type d -prune -exec rm -rf {} +
  '';
}
