# app/kestra/task-images.nix — the EXEC SANDBOX's task image as a nix build
# ([[kestra-task-images-loaded]], ADR-0075's 2026-09-04 amendment). Every script task in
# app/kestra-flows/ runs in this image; the sandbox holds it under the FIXED tag below,
# loaded from the store by hosts/msa2/kestra-task-images.nix at every converge, and pulls
# nothing from anywhere ever again.
#
# WHY THIS EXISTS — the mechanism limit that ended the digest era, measured 2026-09-04
# 11:11:18Z: Kestra's Docker task runner cannot PULL a `name:tag@sha256:…` reference.
# docker-java splits the ref and sends `docker.io/library/python:3.13-alpine@sha256:latest`,
# which podman's compat API rejects as an invalid reference format. The estate's own press
# found it: the image-line walk moved the seven flows' python digest exactly as designed,
# and the first heartbeat tick after the pods came up failed five retries in 1 m 15 s. The
# old digest had only ever worked because the sandbox already held it — a pin nobody could
# move, working by cache accident. So the version leaves the flow line entirely: the flows
# name a tag, the store owns the bytes, and the pin is the deployed generation.
#
# ONE IMAGE for both task types (Daniel, 2026-09-04). Seven flows are `scripts.python.*`
# and one is `scripts.shell.Commands` (exec-isolation-probe); a single image with python,
# a shell and wget serves all eight — one derivation, one tag, one loader, one `# loaded:`
# marker to keep aligned. The probe asserts SANDBOX properties (no network, no secret env,
# no podman socket), never image properties, so it loses nothing by sharing.
#
# WHY THE NAME CARRIES `localhost/`: the sandbox's registries.conf is
# `short-name-mode = "enforcing"` (measured on the box, podman 5.8.4). A `localhost/…`
# reference is fully qualified, so nothing depends on short-name resolution, podman stores
# it under exactly the name declared here, and the name Kestra sends is the name the
# sandbox holds. A pull can never even be attempted against a real registry.
#
# WHY ROOT (no `User`): Kestra's Docker runner mounts its working dir (fileHandlingStrategy
# VOLUME) and writes inputFiles/outputFiles as the container user — the Hub images this
# replaces ran as uid 0, and root-in-the-sandbox IS the isolation design: a task container's
# root maps to host uid 1100 (kestra-exec, owns nothing else — ADR-0041 cycle 2b).
#
# WHY cacert AND fakeNss — both halves of "a store-built image ships no OS":
#   * THE CA STORE (the quartz-builder lesson, 2026-09-03): three flows reach public HTTPS
#     from inside the sandbox on `networkMode: bridge` — gmail-sort and calendar-agenda to
#     oauth2/googleapis, taskmesh-sync/-smoke to api.todoist.com and api.clickup.com. The
#     alpine image carried a CA store for free; a store image must name it, and python's
#     ssl reads OpenSSL's default store, which SSL_CERT_FILE points at.
#   * NSS — and here the reason is NOT the one it is easy to assume. Both halves measured
#     2026-09-04 by loading this image WITHOUT fakeNss into the real sandbox: DNS still
#     worked (a bridge-network task resolved api.todoist.com and completed a TLS
#     handshake) — glibc falls back to a built-in `files dns` when /etc/nsswitch.conf is
#     absent, so "no nsswitch, no name resolution" is false. What actually broke is
#     /etc/passwd and /etc/group: `pwd.getpwuid(0)` raised `KeyError: uid not found: 0`
#     and `getpass.getuser()` raised `OSError: No username set in the environment`. The
#     alpine image carried both files, so fakeNss is PARITY for every getpwuid caller
#     (craig's image's reason too) and, as a second-order benefit, makes the resolution
#     order declared instead of inherited from a fallback.
#     ⚠ Do not re-measure this with a `--network none` task: without a network podman
#     writes no /etc/resolv.conf and the lookup fails for a reason that has nothing to do
#     with nsswitch — a trap this session walked into and out of.
# Both declarations are asserted in the gate (`checks.kestra-task-image`), where the effect
# cannot be observed — the sandbox is unreachable from a nix build.
#
# PARITY with the images it replaces, measured at the cutover: python 3.13.15 against
# `python:3.13-alpine`'s 3.13 line; every python task in the eight flows imports the
# STDLIB ONLY (json, os, re, time, sys, pathlib, datetime, urllib) — no pip, no
# beforeCommands, so there is nothing to package. 226 MB uncompressed across 34 layers,
# against 47.7 MB + 8.7 MB for the two Hub images (the sandbox's graphroot was 166 MB
# before, on msa2 NVMe). ONE deliberate difference, measured 2026-09-04: nixpkgs patches
# python's `zoneinfo.TZPATH` to a tzdata store path that rides in with the closure, so
# `ZoneInfo("Europe/Berlin")` RESOLVES here where it raised on alpine — a capability
# gained, not a behaviour changed. calendar-agenda keeps passing its UTC offset in
# (nothing about that flow is this change's business; its comment now says why it still
# does), and no flow may quietly start depending on the tz db without saying so.
#
# THE TAG IS FIXED and re-pointed by the loader at every converge — the dnd-worker:ci
# shape, not whisper's content-derived one: the flows name `localhost/kestra-task:exec`
# forever, the moving part is which image that tag resolves to, and rollback is the
# previous generation's loader script. The VERSION moves with nixpkgs on every press:
# these lines are `# loaded:` in app/kestra-flows/, so the image-line walk never touches
# them and `flake.lock` is their only home.
{ pkgs }:

let
  python = pkgs.python3;       # named once: the image ships it and the gate exercises it
  cacert = pkgs.cacert;        # likewise — the gate reads the bundle out of this very package

  contents = [
    python                     # 3.13.15 at the pin — the seven python.Script/Commands tasks
    pkgs.bashInteractive       # /bin/sh: the interpreter Kestra's runner invokes commands with
    pkgs.coreutils             # the runner's prelude (mkdir/cd/printf) and any shell task
    pkgs.wget                  # exec-isolation-probe's network assertion — its only tool
    cacert                     # public HTTPS from the sandbox (header); python's ssl reads it
    pkgs.dockerTools.fakeNss   # /etc/nsswitch.conf (DNS) + a root passwd entry
  ];

  caBundle = "/etc/ssl/certs/ca-bundle.crt";

  config = {
    Env = [
      "PATH=/bin"
      "HOME=/root"
      "SSL_CERT_FILE=${caBundle}"      # OpenSSL's env — python's ssl.create_default_context
      "NIX_SSL_CERT_FILE=${caBundle}"  # nixpkgs' patched tooling reads this one (dnd-worker's pair)
    ];
    # No User (root — see the header), no Entrypoint (Kestra supplies the command), no Cmd
    # (a bare `podman run` of this image is not a thing the estate does), no Healthcheck.
  };
in
pkgs.dockerTools.streamLayeredImage {
  name = "localhost/kestra-task";
  tag = "exec";

  inherit contents config;

  # /tmp for python's tempfile and whatever a script writes outside its working dir —
  # dockerTools images ship neither it nor a home. fakeRootCommands so the modes stick.
  fakeRootCommands = ''
    mkdir -p tmp root
    chmod 1777 tmp
  '';

  # The gate asserts the two declarations it cannot observe (checks.kestra-task-image);
  # `contents` rides along so the fixture runs the image's OWN python and wget.
  passthru = {
    inherit contents caBundle python cacert;
    caDeclared = builtins.elem cacert contents
      && builtins.elem "SSL_CERT_FILE=${caBundle}" config.Env;
    nssDeclared = builtins.elem pkgs.dockerTools.fakeNss contents;
  };
}
