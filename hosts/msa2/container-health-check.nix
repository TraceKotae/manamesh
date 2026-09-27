# hosts/msa2/container-health-check.nix — docker's own verdict on each container, as a checked
# script ([[container-unhealthy-red]], ADR-0033 amendment 2026-09-27): lane 2's twin of the
# lane-1 inner-unit sweep in health-publisher.nix. Docker runs a health check inside many of
# msa2's containers — the compose file's, or the image's own, which docker runs undeclared —
# and marks a container `unhealthy` once it fails `retries` times in a row. Nothing acts on the
# mark: a restart policy fires on EXIT only, so a process hung inside a running container stays
# up, unhealthy, until someone looks. This turns the mark into a `hosts_msa2` red.
#
# ⭐ A CRASH LOOP IS NEVER `unhealthy`. Every start resets health to `starting` and the failing
# streak to 0 (moby daemon/health.go:380-399 at docker-v29.8.0), so a container that dies at
# start reads `restarting` while docker backs off (100 ms doubling to 1 min, reset by any run of
# 10 s — daemon/internal/restartmanager/restartmanager.go) and never the mark. That loop is the
# likeliest failure of a container nothing else watches — Authentik's worker refusing to start
# after an upgrade — so `restarting` reds too (Daniel, 2026-09-27). A loop whose every run
# lasts 10 s or more keeps the 100 ms backoff and is seen only by chance; its service's own
# row is its signal.
#
# Prints `<name>-unhealthy,` or `<name>-restarting,` per container, nothing when all are well,
# and `docker-unread,` when docker could not be asked — refused, failed, or silent past the
# bound — because what a probe could not look at is not a state it learned. Every container
# docker runs counts, pod or not: all of msa2's are pod containers (measured 2026-09-27).
#
# The test seam is the docker binary itself (DOCKER, and BOUND_S to keep the hang short): the
# build runs the lines the live tick runs against a stub that also checks the call it gets, so
# every verdict — names, none, a failing docker, a hanging one, one failing only the second
# question — is proven here. A check whose red never ran is unshipped code (CLAUDE.md).
{ pkgs }:
let
  script = pkgs.writeShellApplication {
    name = "container-health-check";
    runtimeInputs = [ pkgs.coreutils ];
    text = ''
      docker=''${DOCKER:-${pkgs.docker}/bin/docker}
      # One question per state: docker ANDs different filter keys, so one call cannot ask both.
      # An unknown filter value is an error, never an empty list (moby daemon/list.go).
      ask() { timeout "''${BOUND_S:-20}" "$docker" ps --filter "$1" --format '{{.Names}}'; }
      unhealthy=$(ask health=unhealthy) || { printf 'docker-unread,'; exit 0; }
      restarting=$(ask status=restarting) || { printf 'docker-unread,'; exit 0; }
      while IFS= read -r n; do
        [ -z "$n" ] || printf '%s-unhealthy,' "$n"
      done <<<"$unhealthy"
      while IFS= read -r n; do
        [ -z "$n" ] || printf '%s-restarting,' "$n"
      done <<<"$restarting"
    '';
  };
  # Answers `docker ps --filter <f> --format …` the way docker does, per $STUB: names | none |
  # fail | hang (the first question) | late (the first answers, the second fails). A call the
  # stub does not know fails, so a typo in the live call reds here.
  stub = pkgs.writeShellScript "docker-stub" ''
    case "$STUB" in
      hang) exec sleep 30 ;;
      fail) echo "Cannot connect to the Docker daemon at unix:///run/docker.sock" >&2; exit 1 ;;
    esac
    case "$*" in
      "ps --filter health=unhealthy --format {{.Names}}")
        [ "$STUB" = none ] || printf 'authentik-worker\nmatrix-lk-jwt\n' ;;
      "ps --filter status=restarting --format {{.Names}}")
        if [ "$STUB" = late ]; then echo "Error response from daemon: context canceled" >&2; exit 1; fi
        [ "$STUB" = none ] || printf 'craig\n' ;;
      *) echo "docker-stub: unexpected call: $*" >&2; exit 2 ;;
    esac
  '';
in
pkgs.runCommand "container-health-check" { } ''
  run() { STUB=$1 DOCKER=${stub} BOUND_S=1 ${script}/bin/container-health-check; }
  got=$(run names)
  [ "$got" = "authentik-worker-unhealthy,matrix-lk-jwt-unhealthy,craig-restarting," ] \
    || { echo "names: '$got'"; exit 1; }
  got=$(run none)
  [ -z "$got" ] || { echo "a clean docker redded: '$got'"; exit 1; }
  got=$(run fail)
  [ "$got" = "docker-unread," ] || { echo "a failing docker: '$got'"; exit 1; }
  got=$(run hang)
  [ "$got" = "docker-unread," ] || { echo "a hanging docker: '$got'"; exit 1; }
  got=$(run late)
  [ "$got" = "docker-unread," ] || { echo "a docker failing the second question: '$got'"; exit 1; }
  mkdir -p $out/bin
  ln -s ${script}/bin/container-health-check $out/bin/container-health-check
''
