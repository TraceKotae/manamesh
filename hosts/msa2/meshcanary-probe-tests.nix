# hosts/msa2/meshcanary-probe-tests.nix — every branch of ./meshcanary-probe.nix at build,
# against a stub `docker` that plays the canary's sidecar (checks.meshcanary-probe-tests; the
# nextcloud-ready-tests mold). None of them can be summoned on the estate without breaking the
# mesh, and the one that matters most was the live behaviour for eight weeks: a request that is
# answered while the canary has no route of its own must not count.
{ pkgs }:
let
  asUnitScript = import ../../ci/as-unit-script.nix { inherit pkgs; };  # the unit's own `set -e`
  pi = "100.94.182.150";
  # docker restart -t 30 meshcanary-sidecar           → exit STUB_RESTART_RC
  # docker exec … ip -o route get <pi>                → the pod's default route for the first
  #                                                     STUB_OWN_AFTER calls ("never": always),
  #                                                     then a route of the canary's own;
  #                                                     exit STUB_ROUTE_RC when set
  # docker exec … ip -o route show default            → the pod's default route, or exit
  #                                                     STUB_DEFAULT_RC when set
  # docker exec … wget …                              → exit STUB_WGET_RC, counted, and the
  #                                                     number of route answers given before
  #                                                     the FIRST one is kept: that is what
  #                                                     tells "asked over its own route" from
  #                                                     "asked at once", when both are answered
  stub = pkgs.writeShellScriptBin "docker" ''
    bump() { n=$(cat "$STUB_DIR/$1" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$STUB_DIR/$1"; }
    case "$*" in
      "restart -t 30 meshcanary-sidecar")
        bump restarts; exit "''${STUB_RESTART_RC:-0}" ;;
      "exec meshcanary-sidecar ip -o route get ${pi}")
        bump routes
        [ -z "''${STUB_ROUTE_RC:-}" ] || exit "$STUB_ROUTE_RC"
        if [ "''${STUB_OWN_AFTER:-0}" = never ] || [ "$n" -le "''${STUB_OWN_AFTER:-0}" ]; then
          printf '%s\n' "${pi} via 172.16.1.1 dev eth0 src 172.16.1.2 uid 0 \    cache "
        else
          printf '%s\n' "${pi} dev wt0 src 100.94.141.103 uid 0 \    cache "
        fi ;;
      "exec meshcanary-sidecar ip -o route show default")
        [ -z "''${STUB_DEFAULT_RC:-}" ] || exit "$STUB_DEFAULT_RC"
        printf '%s\n' "default via 172.16.1.1 dev eth0 " ;;
      "exec meshcanary-sidecar wget -q -O /dev/null -T 5 http://${pi}:8080/health")
        [ -e "$STUB_DIR/first-wget-after" ] \
          || cat "$STUB_DIR/routes" 2>/dev/null > "$STUB_DIR/first-wget-after" \
          || echo 0 > "$STUB_DIR/first-wget-after"
        bump wgets; exit "''${STUB_WGET_RC:-0}" ;;
      *) echo "stub docker: unexpected call: $*" >&2; exit 97 ;;
    esac
  '';
  probe = import ./meshcanary-probe.nix { docker = "${stub}/bin/docker"; inherit pi; };
  underTest = asUnitScript "meshcanary-probe-under-test" ''
    set -uo pipefail
    ${probe}
    echo "ERR=$err"
  '';
in
pkgs.runCommand "meshcanary-probe-tests" { } ''
  fails=0; n=0
  check() {  # name, the err wanted, the wget calls wanted, the route answers before the first wget
    n=$((n + 1))
    export STUB_DIR; STUB_DIR=$(mktemp -d)
    rc=0; ${underTest} > "$STUB_DIR/out" 2> "$STUB_DIR/err" || rc=$?
    got=$(sed -n 's/^ERR=//p' "$STUB_DIR/out")
    wgets=$(cat "$STUB_DIR/wgets" 2>/dev/null || echo 0)
    after=$(cat "$STUB_DIR/first-wget-after" 2>/dev/null || echo -)
    if [ "$rc" != 0 ] || [ "$got" != "$2" ] || [ "$wgets" != "$3" ] || [ "$after" != "$4" ] \
       || [ -s "$STUB_DIR/err" ]; then
      echo "FAIL: $1 — exit $rc, err '$got' (want '$2'), wget calls $wgets (want $3), first wget after $after route answers (want $4), stderr: $(cat "$STUB_DIR/err")"
      fails=$((fails + 1))
    else
      echo "ok: $1"
    fi
    unset STUB_RESTART_RC STUB_OWN_AFTER STUB_ROUTE_RC STUB_DEFAULT_RC STUB_WGET_RC
  }
  export MESHCANARY_TRIES=4 MESHCANARY_SLEEP_S=0

  check "the fresh agent has its own route and answers → green, one request, after its route was read" "" 1 1

  export STUB_OWN_AFTER=2
  check "2026-10-05: a request WOULD be answered while the route is the pod's default — it is not made; the third try, over the canary's own route, counts" "" 1 3

  export STUB_OWN_AFTER=never
  check "the agent never gets a route of its own → red by name, and no request was ever made" \
    "no-own-route-in-0s" 0 -

  export STUB_WGET_RC=1
  check "its own route, and nothing answers over it → the signal-outage red, every try made" \
    "no-fresh-handshake-in-0s" 4 1

  export STUB_OWN_AFTER=3 STUB_WGET_RC=1
  check "a route only on the last try, which fails → still the handshake's red, not the route's" \
    "no-fresh-handshake-in-0s" 1 4

  export STUB_RESTART_RC=1
  check "docker cannot restart the sidecar → red by name, nothing else asked" "canary-restart-failed" 0 -

  export STUB_ROUTE_RC=1
  check "the sidecar cannot be asked for its route → not counted as its own" "no-own-route-in-0s" 0 -

  export STUB_DEFAULT_RC=1
  check "the pod's default route cannot be read → not counted as its own" "no-own-route-in-0s" 0 -

  # the seconds in the name are tries x sleep, as the reporter's defaults make 120
  export MESHCANARY_TRIES=3 MESHCANARY_SLEEP_S=1 STUB_OWN_AFTER=never
  check "the name carries the window that was waited" "no-own-route-in-3s" 0 -

  echo "meshcanary-probe: $((n - fails))/$n"
  [ "$fails" = 0 ]
  touch $out
''
