# app/claude-usage — the estate-written half of the meter, as nix: the Python env the
# service runs in and the app root it runs from. ONE definition, imported by two
# consumers so they can never drift apart:
#   * container.nix — what runs on msa2 (the inner systemd unit's ExecStart + cwd);
#   * flake.nix's `claude-usage-tests` check — what the forge gate tests, the SAME env
#     plus the test-only deps (pytest, httpx for fastapi's TestClient).
# The retired CI lane installed a pip-resolved `requirements.txt` for the tests and a
# second copy for the image; the gate tested versions the image did not necessarily run
# (the whisper/tts lesson, ADR-0075). Here the versions are nixpkgs' at the flake pin and
# the press moves them with `nix flake update` — measured at the 26.05 pin on 2026-08-26:
# python 3.13.15, fastapi 0.136.3, uvicorn 0.40.0, requests 2.33.1, all inside the ranges
# the deleted requirements.txt declared (fastapi>=0.110,<1.0; uvicorn>=0.29,<1.0;
# requests>=2.31,<3.0).
{ pkgs }:
let
  runtimeDeps = ps: [ ps.fastapi ps.uvicorn ps.requests ] ++ ps.uvicorn.optional-dependencies.standard;
in
{
  # The interpreter + deps the unit runs with.
  pyEnv = pkgs.python3.withPackages runtimeDeps;

  # The same env plus what only the tests import. httpx is fastapi's TestClient transport
  # and is deliberately NOT in pyEnv — the service never speaks httpx.
  testEnv = pkgs.python3.withPackages (ps: runtimeDeps ps ++ [ ps.pytest ps.httpx ]);

  # The `app` package, copied WHOLESALE (the tts rule: an explicit file list silently
  # omits the next module someone adds, and the failure is an ImportError post-deploy),
  # minus the tests, which the gate runs from the source tree instead. uvicorn's default
  # --app-dir is `.`, so the unit's WorkingDirectory is this path and `app.main:app`
  # resolves exactly as the Dockerfile's WORKDIR /app + COPY app/ ./app/ did.
  appRoot = pkgs.runCommand "claude-usage-app" { } ''
    mkdir -p $out/app
    cp -r ${./app}/. $out/app/
    rm -f $out/app/test_*.py $out/app/requirements.txt
    find $out -name __pycache__ -type d -prune -exec rm -rf {} +
  '';
}
