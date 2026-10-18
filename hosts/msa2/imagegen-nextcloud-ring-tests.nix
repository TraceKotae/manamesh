# hosts/msa2/imagegen-nextcloud-ring-tests.nix — every branch of the ring (./imagegen-nextcloud-ring-script.nix,
# ADR-0094) at build, against a stub `docker` that plays the Nextcloud container
# (checks.imagegen-nextcloud-ring-tests). None of the failures can be summoned on the estate without
# breaking Nextcloud for real. Each record the ring writes is then judged by the imagegen-lane check
# itself — the writer of that file and its only reader proven together, so a field renamed on one
# side fails here instead of turning the row green for ever.
{ pkgs }:
let
  # docker inspect -f {{.State.Running}} nextcloud-app          → $STUB_RUNNING (default true)
  # docker exec … php occ status --output=json                  → ready, or in maintenance with STUB_MAINT=true
  # docker exec … php -r '<version.php>'                         → the same version, so the gate can say ready
  # docker exec … php occ files:scan --shallow --path=P --output=json
  #   → logs P to $STUB_DIR/scanned; "Path not found" and Errors 1 when P = $STUB_FAIL, still exit 0 as
  #     the real one does [measured 2026-10-18]; touches $STUB_TOUCH (a receipt landing mid-walk) on its
  #     first call, or on every call with STUB_TOUCH_ALL
  stub = pkgs.writeShellScriptBin "docker" ''
    case "$*" in
      "inspect -f {{.State.Running}} nextcloud-app")
        echo "''${STUB_RUNNING:-true}" ;;
      *" php occ status --output=json")
        printf '{"installed":true,"version":"35.0.2.2","maintenance":%s,"needsDbUpgrade":false}\n' "''${STUB_MAINT:-false}" ;;
      *" php -r "*)
        printf '35.0.2.2' ;;
      *" php occ files:scan --shallow --path="*" --output=json")
        # Joined first: on $* itself, # strips each argument on its own, not the command line.
        a="$*"; p=''${a#*--path=}; p=''${p% --output=json}
        echo "$p" >> "$STUB_DIR/scanned"
        if [ -n "''${STUB_TOUCH:-}" ] && { [ -n "''${STUB_TOUCH_ALL:-}" ] || [ ! -e "$STUB_DIR/touched" ]; }; then
          touch "$STUB_TOUCH"; : > "$STUB_DIR/touched"
        fi
        echo "Starting scan for user 1 out of 1 (daniel)"
        if [ "$p" = "''${STUB_FAIL:-}" ]; then
          echo "Path not found: $p"
          echo '[{"Folders":0,"Files":0,"New":0,"Updated":0,"Removed":0,"Errors":1,"Elapsed time":"00:00:00"}]'
        else
          echo '[{"Folders":1,"Files":0,"New":0,"Updated":0,"Removed":0,"Errors":0,"Elapsed time":"00:00:00"}]'
        fi ;;
      *) echo "stub docker: unexpected call: $*" >&2; exit 97 ;;
    esac
  '';
  ring = import ./imagegen-nextcloud-ring-script.nix {
    inherit pkgs;
    docker = "${stub}/bin/docker";
    root = ''"$RING_ROOT"'';
    dir = ''"$RING_DIR"'';
    receipts = ''"$RING_RECEIPTS"'';
    ncPath = "/daniel/files/Imagegen";
  };
  nc = "/daniel/files/Imagegen";
in
pkgs.runCommand "imagegen-nextcloud-ring-tests" { nativeBuildInputs = [ pkgs.jq pkgs.python3 ]; } ''
  set -u
  export STUB_DIR=$PWD/stub RING_ROOT=$PWD/tank RING_DIR=$PWD/state RING_RECEIPTS=$PWD/receipts.jsonl
  export NC_READY_WAIT_S=0
  mkdir -p "$STUB_DIR" "$RING_DIR" "$RING_ROOT/work/video" "$RING_ROOT/input" "$RING_ROOT/library"
  hour_ago=$(( $(date +%s) - 3600 ))
  touch -d "@$hour_ago" "$RING_RECEIPTS"
  fails=0 n=0
  is() { n=$((n + 1)); if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got [$2], want [$3]"; fails=$((fails + 1)); fi; }
  # One run the way systemd runs one: the walk, then ExecStopPost with the walk's result in its env.
  run() {
    rm -f "$STUB_DIR/scanned" "$STUB_DIR/touched"
    if ${ring.walk} 2>"$STUB_DIR/stderr"; then r=success s=0; else s=$?; r=exit-code; fi
    SERVICE_RESULT=$r EXIT_CODE=exited EXIT_STATUS=$s ${ring.record}
  }
  field() { jq -r ".$1" "$RING_DIR/state.json"; }
  scanned() { if [ -e "$STUB_DIR/scanned" ]; then paste -sd' ' "$STUB_DIR/scanned"; else echo -; fi; }
  # The imagegen-lane check's own verdict on the record, SECONDS after the record was written.
  lane() {
    python3 - "$RING_DIR/state.json" "$1" <<'PY'
  import json, sys
  sys.path.insert(0, "${./imagegen-lane-check}")
  import imagegen_lane_check as c
  r = json.load(open(sys.argv[1]))
  print(c._ring(sys.argv[1], r["at"] + int(sys.argv[2])) or "green")
  PY
  }
  quiet() { find "$RING_ROOT" -type d -exec touch -d "@$hour_ago" {} +; }   # nothing changed since

  # A first run walks every folder, parents first.
  run
  is "first run: ok" "$(field result)" ok
  is "first run: every folder, parents first" "$(scanned)" "${nc} ${nc}/input ${nc}/library ${nc}/work ${nc}/work/video"
  is "first run: last_ok is its own stamp" "$(field last_ok)" "$(field at)"
  is "first run: nothing pending" "$(field pending_since)" null
  is "first run: the lane reads it green" "$(lane 0)" green

  # Nothing changed: not one docker call — with the pod 'down', any call would have deferred the run.
  quiet
  STUB_RUNNING=false run
  is "nothing changed: ok" "$(field result)" ok
  is "nothing changed: no scan" "$(scanned)" -
  is "nothing changed: no folder counted" "$(field folders)" 0

  # A render moves its own folder's mtime, never its parents': that folder alone.
  : > "$RING_ROOT/work/video/clip_00001_.mp4"
  run
  is "a render: ok" "$(field result)" ok
  is "a render: its folder alone" "$(scanned)" "${nc}/work/video"

  # A deletion moves its folder's mtime too — walking folders, not files, sees it (ADR-0064's blind spot).
  quiet; run
  rm "$RING_ROOT/work/video/clip_00001_.mp4"
  run
  is "a deletion: its folder" "$(scanned)" "${nc}/work/video"

  # A folder with a space in its name arrives as one path.
  quiet; run
  mkdir "$RING_ROOT/work/my renders"
  run
  is "a spaced name: the parent and the folder, whole" "$(scanned)" "${nc}/work ${nc}/work/my renders"

  # The pod down: deferred, nothing scanned, the mark kept — so the next walk still finds the folder.
  quiet; run
  ok_before=$(field last_ok)
  : > "$RING_ROOT/input/photo.png"
  STUB_RUNNING=false run
  is "pod down: deferred" "$(field result)" deferred
  is "pod down: says why" "$(field detail)" nextcloud-app-not-running
  is "pod down: nothing scanned" "$(scanned)" -
  is "pod down: pending since this run" "$(field pending_since)" "$(field at)"
  is "pod down: last_ok carried" "$(field last_ok)" "$ok_before"
  is "pod down: the lane waits" "$(lane 0)" green
  run
  is "pod back: the folder it could not tell about" "$(scanned)" "${nc}/input"
  is "pod back: ok" "$(field result)" ok
  is "pod back: nothing pending" "$(field pending_since)" null

  # Nextcloud not ready (maintenance): the shared gate defers, and the outcome said before it stands.
  quiet; run
  : > "$RING_ROOT/input/photo2.png"
  STUB_MAINT=true run
  is "not ready: deferred" "$(field result)" deferred
  is "not ready: says why" "$(field detail)" nextcloud-not-ready
  is "not ready: nothing scanned" "$(scanned)" -
  # ...and a deferral that began two hours ago is carried, and the lane bounds it.
  jq ".pending_since = $(( $(date +%s) - 7300 ))" "$RING_DIR/state.json" > "$RING_DIR/s" && mv "$RING_DIR/s" "$RING_DIR/state.json"
  STUB_MAINT=true run
  is "still not ready: the first deferral's stamp carried" "$(( $(field at) - $(field pending_since) >= 7300 ))" 1
  is "still not ready: the lane reds it by name" "$(lane 0)" ring-deferred-121m-nextcloud-not-ready
  run
  is "ready again: ok, pending cleared" "$(field result) $(field pending_since)" "ok null"

  # The tank away (nas down): a deferral, never a hang and never a scan.
  : > "$RING_ROOT/library/keep.png"
  RING_ROOT=$PWD/no-tank run
  is "tank away: deferred" "$(field result) $(field detail)" "deferred tank-unavailable"
  is "tank away: nothing scanned" "$(scanned)" -
  run   # back: clears

  # A scan Nextcloud refuses — exit 0, Errors 1 — is a failure, and its own words say why. The change
  # is two minutes old and the last good walk an hour old, outside the minute every mark is set back
  # by: a mark moved by the failed walk (or before its scans) would lose the folder for good.
  quiet; run
  : > "$RING_ROOT/work/x.png"
  touch -d "@$(( $(date +%s) - 120 ))" "$RING_ROOT/work"
  touch -d "@$hour_ago" "$RING_DIR/walked"
  STUB_FAIL="${nc}/work" run
  is "a refused scan: failed" "$(field result)" failed
  is "a refused scan: its own words" "$(field detail)" "Path not found: ${nc}/work"
  is "a refused scan: pending since this run" "$(field pending_since)" "$(field at)"
  is "a refused scan: one failure waits for the backstop" "$(lane 0)" green
  is "a refused scan: twenty minutes on, the lane reds it" "$(lane 1500)" ring-failed-25m-Path-not-found-daniel-files-Imagegen-work
  run
  is "the next walk: the same folder again — the mark was kept" "$(scanned)" "${nc}/work"
  is "the next walk: ok" "$(field result)" ok

  # A folder the walk cannot read is a change it cannot see: a failure, never a quiet ok.
  if [ "$(id -u)" = 0 ]; then
    echo "SKIP an unreadable folder: the builder is root, who reads everything — this branch did not fire"
  else
    quiet; run
    mkdir -p "$RING_ROOT/work/locked/inner"; chmod 000 "$RING_ROOT/work/locked"
    run
    chmod 755 "$RING_ROOT/work/locked"
    is "an unreadable folder: failed" "$(field result)" failed
    is "an unreadable folder: find says so" "$(field detail | cut -c1-5)" "find:"
    run
  fi

  # The receipt that rang lands a moment before the walk starts, in the same second: it is not a
  # reason to walk again [measured 2026-10-18 on msa2: whole seconds made one ring `4-walks`].
  quiet; run
  : > "$RING_ROOT/library/keep1.png"
  touch "$RING_RECEIPTS"
  run
  is "the receipt that rang: one walk" "$(field result) $(field detail)" "ok 1-walks"
  touch -d "@$hour_ago" "$RING_RECEIPTS"

  # A receipt that lands mid-walk (it rang into a running unit) walks again, once, and walks are bounded.
  quiet; run
  : > "$RING_ROOT/library/keep2.png"
  STUB_TOUCH=$RING_RECEIPTS run
  is "a ring mid-walk: walked once more" "$(field result) $(field detail)" "ok 2-walks"
  is "a ring mid-walk: the folder told again" "$(grep -c "^${nc}/library$" "$STUB_DIR/scanned")" 2
  touch -d "@$hour_ago" "$RING_RECEIPTS"
  quiet; run
  : > "$RING_ROOT/library/keep3.png"
  STUB_TOUCH=$RING_RECEIPTS STUB_TOUCH_ALL=1 run
  is "rings without end: five walks, then stop" "$(field result) $(field detail)" "ok 5-walks"
  touch -d "@$hour_ago" "$RING_RECEIPTS"

  # A walk that never said how it ended — killed, crashed, a typo — failed by the unit's own account.
  rm -f "$RING_DIR/outcome"
  SERVICE_RESULT=signal EXIT_CODE=killed EXIT_STATUS=KILL ${ring.record}
  is "a killed walk: failed" "$(field result) $(field detail)" "failed unit-signal-killed-KILL"
  killed_since=$(field pending_since)
  is "a killed walk: pending since itself" "$killed_since" "$(field at)"
  # ...and one that said ok but ran out its time is still the unit's failure.
  sleep 1
  printf 'ok 3 1-walks\n' > "$RING_DIR/outcome"
  SERVICE_RESULT=timeout EXIT_CODE=killed EXIT_STATUS=TERM ${ring.record}
  is "a timed-out walk: failed" "$(field result) $(field detail)" "failed unit-timeout-killed-TERM"
  is "a timed-out walk: still pending since the kill before it" "$(field pending_since)" "$killed_since"

  # A record that cannot be read does not stop the next one.
  echo "{not json" > "$RING_DIR/state.json"
  quiet; run
  is "a broken record: replaced by a good one" "$(field result) $(field pending_since)" "ok null"
  is "a broken record: last_ok fresh, not carried" "$(field last_ok)" "$(field at)"
  is "a broken record: the lane reads it" "$(lane 0)" green

  [ "$fails" = 0 ] || { echo "$fails of $n checks failed"; exit 1; }
  echo "all $n checks passed"
  touch $out
''
