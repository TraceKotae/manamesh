# app/obsidianai — the estate-written half of the assistant, as nix: the Python env both inner
# units run in, the app root they run from, and the two guard scripts as store programs. ONE
# definition, imported by two consumers so they can never drift apart (the claude-usage mold):
#   * container.nix — what runs on msa2 (the two units' ExecStart + cwd + PATH);
#   * flake.nix's `obsidianai-tests` check — what the forge gate tests: the SAME env plus pytest.
# The retired CI lane pip-installed `src/requirements.txt` on python:3.11 for the tests while the
# image ran python 3.14 — the gate tested an interpreter the pod never ran. Here the versions are
# nixpkgs' at the flake pin and the press moves them with `nix flake update`. Measured at the
# 26.05 pin on 2026-08-30 against the running pod: python 3.13.15 (pod 3.14.7), fastapi 0.136.3
# (0.141.1), uvicorn 0.40.0 (0.52.4), matrix-nio 0.25.2 (0.26.0), aiosqlite 0.21.0 (0.22.1),
# pydantic-settings 2.12.0 (2.15.0), requests 2.33.1 (2.34.2), mistune 3.3.2 (3.3.4),
# python-multipart 0.0.29 (0.0.32); httpx 0.28.1 and PyYAML 6.0.3 identical — every one inside
# the ranges the deleted requirements files declared. The framework steps BACK a few releases to
# the OS set's (the claude precedent); the gate suite and a real room round-trip are the proof.
#
# matrix-nio comes WITHOUT its e2e extra on purpose: the bot has no olm and its rooms stay
# unencrypted by design (ADR-0030 exception 4) — pulling the extra would change what "the bot
# cannot decrypt" means without anyone deciding it.
{ pkgs }:
let
  runtimeDeps = ps: [
    ps.fastapi ps.uvicorn ps.matrix-nio ps.aiosqlite ps.pydantic-settings ps.httpx
    ps.python-multipart ps.requests ps.pyyaml ps.mistune
  ] ++ ps.uvicorn.optional-dependencies.standard;
  pyEnv = pkgs.python3.withPackages runtimeDeps;
in
{
  inherit pyEnv;

  # The same env plus what only the tests import.
  testEnv = pkgs.python3.withPackages (ps: runtimeDeps ps ++ [ ps.pytest ]);

  # `src/` copied WHOLESALE (the tts rule: an explicit file list silently omits the next module
  # someone adds, and the failure is an ImportError post-deploy), minus the tests (the gate runs
  # them from the source tree) and the pod-era files the container replaces. The layout is the
  # Dockerfile's `COPY src/ /app` verbatim: the backend at the root (main.py), the worker under
  # worker/ — so `python main.py` and `PYTHONPATH=worker:.` resolve exactly as the pod's did.
  appRoot = pkgs.runCommand "obsidianai-app" { } ''
    mkdir -p $out
    cp -r ${./src}/. $out/
    # cp keeps the store's read-only DIRECTORY modes, and a subdirectory (tests/) cannot be
    # emptied through one — claude's mold only ever removed files from a dir it had mkdir'ed.
    chmod -R u+w $out
    rm -rf $out/tests $out/requirements.txt $out/dev-requirements.txt \
      $out/worker/requirements.txt $out/worker/dev-requirements.txt $out/entrypoint.sh
    find $out -name __pycache__ -type d -prune -exec rm -rf {} +
    test -f $out/main.py && test -f $out/worker/main.py && test -d $out/db/migrations \
      && test -d $out/worker/claude/prompts
  '';

  # safe-curl and todoist: the two programs the agent's prompts send it to through its Bash tool
  # (`_base.md`'s downloads, `daily.md`'s tasks), on the worker's PATH under exactly those names. The Dockerfile made them root-owned 0755 so the `claude` user could run
  # but never modify them (safe-curl is the SSRF guard); a store path is that boundary made
  # stronger — read-only for everyone, root included. The shebang is rewritten to the same
  # interpreter the units run, so the CLI's Bash tool needs no python on PATH to reach them.
  # The agent runs safe-curl from its own Bash with an environment of its choosing, so safe-curl
  # runs isolated (-I: no PYTHONPATH ahead of the stdlib its check imports) and names curl by
  # store path, not by PATH ([[obsidianai-safe-curl-one-url]]). The build fires the first: under a
  # PYTHONPATH that shadows `ipaddress`, the no-URL exit (79) must still come back.
  tools = pkgs.runCommand "obsidianai-tools" { } ''
    install -Dm555 ${./src/safe_curl.py} $out/bin/safe-curl
    install -Dm555 ${./src/todoist_cli.py} $out/bin/todoist
    sed -i "1s|^#!.*|#!${pyEnv}/bin/python3 -I|" $out/bin/safe-curl
    sed -i "1s|^#!.*|#!${pyEnv}/bin/python3|" $out/bin/todoist
    sed -i 's|^CURL = "curl"$|CURL = "${pkgs.curl}/bin/curl"|' $out/bin/safe-curl
    grep -qx "#!${pyEnv}/bin/python3 -I" $out/bin/safe-curl
    grep -qx "#!${pyEnv}/bin/python3" $out/bin/todoist
    grep -qx 'CURL = "${pkgs.curl}/bin/curl"' $out/bin/safe-curl

    mkdir poison && echo 'raise SystemExit(99)' > poison/ipaddress.py
    rc=0; PYTHONPATH=$PWD/poison $out/bin/safe-curl 2>/dev/null || rc=$?
    if [ "$rc" != 79 ]; then
      echo "safe-curl under a poisoned PYTHONPATH exited $rc, not 79 (no URL)" >&2
      exit 1
    fi
  '';
}
