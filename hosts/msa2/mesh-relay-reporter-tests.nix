# hosts/msa2/mesh-relay-reporter-tests.nix — the reporter's shell, both ways, at build
# (checks.mesh-relay-reporter-tests; the container-fence-reporter-tests mold). The checker's own
# answers are the unittest suite in estate-lib's mesh-relay-check/; this fires the one thing the shell adds:
# a checker that crashed is said on the row, and one that ran is left alone.
{ pkgs }:
let
  asUnitScript = import ../../ci/as-unit-script.nix { inherit pkgs; };  # the unit's own `set -e`
  pushUrl = "http://gatus.invalid:8080/api/v1/endpoints/mesh_relays/external";
  args = "--box msa2 --near de-fra --probe-name cache.nixos.org";
  # the checker: exit STUB_CHECK_RC, and record that it was handed its arguments
  check = pkgs.writeShellScript "stub-mesh-relay-check" ''
    printf '%s\n' "$*" > "$STUB_DIR/check-args"
    exit "''${STUB_CHECK_RC:-0}"
  '';
  # curl: record the call, exit STUB_CURL_RC
  curl = pkgs.writeShellScript "stub-curl" ''
    printf '%s\n' "$*" >> "$STUB_DIR/curl-calls"
    exit "''${STUB_CURL_RC:-0}"
  '';
  underTest = asUnitScript "mesh-relay-report-under-test"
    (import ./mesh-relay-report.nix {
      inherit check curl pushUrl args;
      tokenFile = "$STUB_DIR/token";
    });
in
pkgs.runCommand "mesh-relay-reporter-tests" { } ''
  fails=0; n=0
  check() {  # name, the unit's exit wanted, the curl call wanted ("" = none)
    n=$((n + 1))
    export STUB_DIR; STUB_DIR=$(mktemp -d)
    printf 's3cret\n' > "$STUB_DIR/token"
    rc=0; ${underTest} > "$STUB_DIR/out" 2>&1 || rc=$?
    calls=$(cat "$STUB_DIR/curl-calls" 2>/dev/null || true)
    got=$(cat "$STUB_DIR/check-args" 2>/dev/null || true)
    if [ "$rc" != "$2" ] || [ "$calls" != "$3" ] || [ "$got" != "${args}" ]; then
      echo "FAIL: $1 — exit $rc (want $2), curl '$calls' (want '$3'), checker args '$got'"
      fails=$((fails + 1))
    else
      echo "ok: $1"
    fi
    unset STUB_CHECK_RC STUB_CURL_RC
  }
  crashed="-fsS -m 10 -X POST -H Authorization: Bearer s3cret ${pushUrl}?success=false&error=checker-crashed"

  check "the checker ran: the shell pushes nothing of its own" 0 ""

  export STUB_CHECK_RC=1
  check "the checker crashed: the row is told so, with the token, and the unit does not fail" 0 "$crashed"

  export STUB_CHECK_RC=2
  check "an argument the checker refuses is a crash too" 0 "$crashed"

  export STUB_CHECK_RC=1 STUB_CURL_RC=7
  check "the push of the crash fails as well: still no failed unit, the heartbeat is the bound" 0 "$crashed"

  echo "mesh-relay-reporter: $((n - fails))/$n"
  [ "$fails" = 0 ]
  touch $out
''
