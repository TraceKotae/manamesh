# ci/sidecar-stop.nix — a sidecar stops when docker asks, also while `netbird up` waits on NetBird
# ([[sidecar-stop-in-netbird-outage]]; modules/service-pod.nix, "the sidecar's stop"). NetBird's own
# entrypoint — the one the pinned image's config names, lifted out of its layers — runs under the
# docker-init that msa2's docker runs, against a stand-in `netbird` whose `up` does not return, as
# the real one does not while NetBird's management does not answer. Each case sends what
# `docker stop` sends, SIGTERM to the init, and waits up to five seconds:
#   group   TINI_KILL_PROCESS_GROUP set, as every sidecar seat declares it: out at once, the
#           vendor's trap run and the daemon stopped
#   plain   the variable unset: still running five seconds on and the trap not run — today's
#           fault, and the check's teeth: should this case pass as well, the check no longer tells
#           the two apart
#   ready   `up` has returned, as on any ordinary day: out at once with the variable too
# What it cannot see: the real netbird binary (the stand-in's `up` ends on SIGTERM; the real one
# did so on msa2 on 2026-11-24, measured in the task's Log), and docker around the init.
{ pkgs, sidecarImage, dockerInit }:
let
  # The image's netbird, in the words its entrypoint calls it with.
  netbird = pkgs.writeShellScript "netbird" ''
    case "$1 ''${2:-}" in
      "service run")
        trap 'echo "stand-in daemon: stopping"; exit 0' TERM
        while :; do sleep 0.2 & wait $!; done ;;
      "status --check") exit 0 ;;
      "up ")
        echo "$PPID" > "$WORK/entrypoint.pid"
        if [ -n "''${STANDIN_UP_RETURNS:-}" ]; then echo Connected; exit 0; fi
        exec sleep 600 ;;
      *) echo "stand-in netbird: unexpected $*" >&2; exit 2 ;;
    esac
  '';
in
pkgs.runCommand "sidecar-stop"
{
  nativeBuildInputs = [ pkgs.bash pkgs.coreutils pkgs.gnugrep pkgs.gnutar pkgs.jq ];
} ''
  fail() { echo "FAIL: $*" >&2; exit 1; }

  # The entrypoint the image's config names, from the last layer that holds it.
  tar -xf ${sidecarImage} manifest.json
  config=$(jq -r '.[0].Config' manifest.json)
  tar -xf ${sidecarImage} "$config"
  entry=$(jq -r '.config.Entrypoint | if length == 1 then .[0] else error("not one word") end' "$config")
  rel=''${entry#/}
  found=""
  for layer in $(jq -r '.[0].Layers[]' manifest.json); do
    tar -xf ${sidecarImage} "$layer"
    tar -tf "$layer" > layer.list
    if grep -qxF "$rel" layer.list; then
      tar -xf "$layer" "$rel"
      found=$layer
    fi
    rm "$layer"
  done
  [ -n "$found" ] || fail "no layer of the image holds its entrypoint $entry"
  cp "$rel" entrypoint.sh
  echo "the image's entrypoint: $entry, from layer $found"

  export WORK=$PWD
  # stop CASE [VAR=VALUE…] — the entrypoint under docker's init with those variables; once the
  # stand-in's `up` has started, SIGTERM to the init. Leaves held=1 when it is still running five
  # seconds on (then kills what is left), held=0 when it is out.
  stop() {
    local case=$1 pgid
    shift
    rm -f entrypoint.pid
    env "$@" TINI_SUBREAPER=1 NETBIRD_BIN=${netbird} NB_ENTRYPOINT_SERVICE_TIMEOUT=10 \
      ${dockerInit} -- bash ./entrypoint.sh > "$case.log" 2>&1 &
    init=$!
    for _ in $(seq 100); do
      if [ -s entrypoint.pid ]; then break; fi
      sleep 0.1
    done
    [ -s entrypoint.pid ] || { cat "$case.log"; fail "$case: the entrypoint never ran netbird up"; }
    pgid=$(cat entrypoint.pid)
    sleep 0.5
    kill -TERM "$init"
    t=0
    while kill -0 "$init" 2>/dev/null && [ "$t" -lt 50 ]; do
      sleep 0.1
      t=$((t + 1))
    done
    if kill -0 "$init" 2>/dev/null; then
      held=1
      kill -KILL -- "-$pgid" "$init" 2>/dev/null || echo "[$case] part of it had ended before the kill"
    else
      held=0
    fi
    rc=0
    wait "$init" || rc=$?
    echo "[$case] held=$held, init's exit $rc, $t tenths of a second after the stop"
    sed 's/^/    /' "$case.log"
  }

  stop group TINI_KILL_PROCESS_GROUP=1
  [ "$held" = 0 ] || fail "group: still running five seconds after the stop, so docker would force it"
  grep -qF "Shutting down NetBird daemon" group.log || fail "group: the vendor's trap never ran"
  grep -qF "stand-in daemon: stopping" group.log || fail "group: the daemon was never stopped"

  stop plain
  [ "$held" = 1 ] || fail "plain: out without TINI_KILL_PROCESS_GROUP too, so this check no longer tells the two apart"
  if grep -qF "Shutting down NetBird daemon" plain.log; then fail "plain: the trap ran while up waited"; fi

  stop ready TINI_KILL_PROCESS_GROUP=1 STANDIN_UP_RETURNS=1
  [ "$held" = 0 ] || fail "ready: still running five seconds after the stop"
  grep -qF "Shutting down NetBird daemon" ready.log || fail "ready: the vendor's trap never ran"

  touch "$out"
''
