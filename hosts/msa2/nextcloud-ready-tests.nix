# hosts/msa2/nextcloud-ready-tests.nix — every branch of ./nextcloud-ready.nix at build, against a
# stub `docker` that plays `occ status` and the image's version.php (checks.nextcloud-ready-tests).
# None of them can be summoned on the estate: the version-move window is the few seconds an image
# upgrade spends copying its code in ([[nextcloud-ready-version-window]]).
{ pkgs }:
let
  asUnitScript = import ../../ci/as-unit-script.nix { inherit pkgs; };  # the unit's own `set -e`
  # docker exec -u 33 nextcloud-app php occ status --output=json  → STUB_STATUS, or exit STUB_OCC_RC
  #   (the first STUB_FLIP_AFTER calls answer STUB_STATUS_BEFORE: a copy that completes mid-wait)
  # docker exec -u 33 nextcloud-app php -r '<version.php>'       → STUB_IMG, or exit 1 when empty
  stub = pkgs.writeShellScriptBin "docker" ''
    case "$*" in
      *" php occ status"*)
        n=$(cat "$STUB_DIR/occ-calls" 2>/dev/null || echo 0); n=$((n + 1))
        echo "$n" > "$STUB_DIR/occ-calls"
        [ "''${STUB_OCC_RC:-0}" = 0 ] || exit "$STUB_OCC_RC"
        if [ -n "''${STUB_FLIP_AFTER:-}" ] && [ "$n" -le "$STUB_FLIP_AFTER" ]; then
          printf '%s\n' "$STUB_STATUS_BEFORE"
        else
          printf '%s\n' "$STUB_STATUS"
        fi ;;
      *" php -r "*)
        [ -n "''${STUB_IMG:-}" ] || exit 1
        printf '%s' "$STUB_IMG" ;;
      *) echo "stub docker: unexpected call: $*" >&2; exit 97 ;;
    esac
  '';
  gate = import ./nextcloud-ready.nix {
    inherit pkgs;
    occ = "${stub}/bin/docker exec -u 33 nextcloud-app php occ";
    unit = "nextcloud-test";
  };
  underTest = asUnitScript "nextcloud-ready-under-test" ''
    set -u
    ${gate}
    echo READY
  '';
in
pkgs.runCommand "nextcloud-ready-tests" { } ''
  fails=0; n=0
  st() {  # installed maintenance needsDbUpgrade version → occ status --output=json
    printf '{"installed":%s,"maintenance":%s,"needsDbUpgrade":%s,"version":"%s"}' "$1" "$2" "$3" "$4"
  }
  check() {  # name, want exit code, want READY (yes/no), a substring stderr must carry ("" = none)
    n=$((n + 1))
    export STUB_DIR; STUB_DIR=$(mktemp -d)
    rc=0; ${underTest} > "$STUB_DIR/out" 2> "$STUB_DIR/err" || rc=$?
    ready=no; grep -qx READY "$STUB_DIR/out" && ready=yes
    if [ "$rc" != "$2" ] || [ "$ready" != "$3" ] \
       || { [ -n "$4" ] && ! grep -qF -- "$4" "$STUB_DIR/err"; }; then
      echo "FAIL: $1 — exit $rc (want $2), READY $ready (want $3), stderr: $(cat "$STUB_DIR/err")"
      fails=$((fails + 1))
    else
      echo "ok: $1"
    fi
    unset STUB_OCC_RC STUB_IMG STUB_STATUS STUB_STATUS_BEFORE STUB_FLIP_AFTER
  }
  export NC_READY_WAIT_S=2

  export STUB_STATUS; STUB_STATUS=$(st true false false 35.0.0.10); export STUB_IMG=35.0.0.10
  check "steady state: the installed code is the image's → proceed" 0 yes ""

  export STUB_STATUS; STUB_STATUS=$(st true false false 34.0.4.1); export STUB_IMG=35.0.0.10
  check "2026-09-23: the old install reads ready while the image copies 35 in → DEFER, naming both" \
    0 no "DEFER: nextcloud not ready after 2s (installed code 34.0.4.1 is not the image's 35.0.0.10"

  export STUB_STATUS_BEFORE; STUB_STATUS_BEFORE=$(st true false false 34.0.4.1)
  export STUB_STATUS; STUB_STATUS=$(st true false false 35.0.0.10)
  export STUB_IMG=35.0.0.10 STUB_FLIP_AFTER=1
  check "the copy completes mid-wait → proceed" 0 yes ""

  export STUB_STATUS; STUB_STATUS=$(st true true false 35.0.0.10); export STUB_IMG=35.0.0.10
  check "maintenance mode → DEFER" 0 no "(not installed, in maintenance, or a DB upgrade pending)"

  export STUB_STATUS; STUB_STATUS=$(st true false true 35.0.0.10); export STUB_IMG=35.0.0.10
  check "a DB upgrade pending → DEFER" 0 no "(not installed, in maintenance, or a DB upgrade pending)"

  export STUB_STATUS; STUB_STATUS=$(st false false false 35.0.0.10); export STUB_IMG=35.0.0.10
  check "not installed yet (a DR rebuild's first boot) → DEFER" 0 no "DEFER: nextcloud not ready"

  export STUB_OCC_RC=255 STUB_IMG=35.0.0.10
  check "occ itself fails (container down, or its code mid-copy) → DEFER" 0 no "(occ status unreadable"

  export STUB_STATUS; STUB_STATUS=$(st true false false 35.0.0.10); export STUB_IMG=""
  check "the image's version unreadable while occ reads ready → FAIL, never a silent defer" \
    1 no "FAIL: nextcloud-test: the image's version unreadable"

  echo "nextcloud-ready: $((n - fails))/$n"
  [ "$fails" = 0 ]
  touch $out
''
