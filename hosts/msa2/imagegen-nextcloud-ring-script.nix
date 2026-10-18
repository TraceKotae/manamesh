# hosts/msa2/imagegen-nextcloud-ring-script.nix — the ring's two scripts (ADR-0094), as a function so
# the module (./imagegen-nextcloud-ring.nix) and its build-time test (./imagegen-nextcloud-ring-tests.nix)
# run the same text: `walk` tells Nextcloud about the folders that changed on the tank, `record`
# (ExecStopPost) writes down what the run came to, whatever the walk did.
#
# `root`, `dir` and `receipts` are SHELL WORDS: the module passes literal paths, the test passes
# variable references ("$RING_ROOT"), and nothing else differs between the two.
{ pkgs, docker, root, ncPath, receipts, dir }:
let
  occ = "${docker} exec -u 33 nextcloud-app php occ";
  waitReady = import ./nextcloud-ready.nix { inherit pkgs occ; unit = "imagegen-nextcloud-ring"; };
  jq = "${pkgs.jq}/bin/jq";
  bin = pkgs.lib.makeBinPath [ pkgs.coreutils pkgs.findutils pkgs.gnugrep ];
in
{
  walk = pkgs.writeShellScript "imagegen-nextcloud-ring-walk" ''
    set -uo pipefail
    PATH=${bin}
    rm -f ${dir}/outcome
    # How the run ended, for `record`: RESULT FOLDERS-SCANNED DETAIL.
    say() { printf '%s %s %s\n' "$1" "$2" "$3" > ${dir}/outcome; }

    # The tank is a mesh-gated automount: nas away is a deferral, never a hang.
    timeout 10 ls ${root} >/dev/null 2>&1 || { say deferred 0 tank-unavailable; exit 0; }

    scanned=0 walks=0 ready=""
    while :; do
      walks=$((walks + 1))
      start_ns=$(date +%s%N)
      start=$((start_ns / 1000000000))
      # Every folder whose mtime moved since the last walk that finished — a file added, removed or
      # renamed moves its own folder's mtime, never its parents' — and on a first run every folder.
      # The mark is set a minute back: the tank's mtimes come from nas's clock, and a folder
      # scanned twice costs a second.
      touch -d "@$((start - 60))" ${dir}/walk
      newer=()
      [ -e ${dir}/walked ] && newer=(-newer ${dir}/walked)
      mapfile -d "" dirs < <(find ${root} -type d "''${newer[@]}" -print0 2>${dir}/find.err | LC_ALL=C sort -z)
      # A folder the walk could not read is a change it could not see: unread, never fine.
      if [ -s ${dir}/find.err ]; then
        cat ${dir}/find.err >&2
        say failed "$scanned" "$(head -n 1 ${dir}/find.err)"
        exit 1
      fi
      if [ "''${#dirs[@]}" -gt 0 ] && [ -z "$ready" ]; then
        # Pod down: the next ring or the backstop tries again (the nextcloud-previews posture).
        [ "$(${docker} inspect -f '{{.State.Running}}' nextcloud-app 2>/dev/null)" = true ] \
          || { say deferred "$scanned" nextcloud-app-not-running; exit 0; }
        # The estate's one readiness predicate; past its budget it DEFERS with exit 0, which leaves
        # this outcome standing.
        say deferred "$scanned" nextcloud-not-ready
${waitReady}
        ready=yes
      fi
      for d in "''${dirs[@]}"; do
        path="${ncPath}''${d#${root}}"
        res=$(${occ} files:scan --shallow --path="$path" --output=json 2>${dir}/scan.err)
        # files:scan exits 0 on a path it cannot find [measured 2026-10-18]: its own Errors count on
        # the last line of its stdout is the verdict, and anything else is not a success.
        if ! printf '%s\n' "$res" | tail -n 1 | ${jq} -e '.[0].Errors == 0' >/dev/null 2>&1; then
          printf 'scan of %s failed:\n%s\n' "$path" "$res" >&2
          cat ${dir}/scan.err >&2
          why=$({ printf '%s\n' "$res"; cat ${dir}/scan.err; } | grep -v -e '^\[' -e '^Starting scan' -e '^$' | head -n 1)
          say failed "$scanned" "''${why:-no-verdict}"
          exit 1
        fi
        scanned=$((scanned + 1))
      done
      mv ${dir}/walk ${dir}/walked
      # A receipt that landed while this walk ran rang into a running unit and was dropped: walk
      # again. Bounded — a session rendering back to back is caught by its next ring anyway. To the
      # nanosecond: the receipt that rang lands in the same second the walk starts, and in whole
      # seconds it read as a new one until the clock ticked [measured 2026-10-18: `4-walks` for one ring].
      landed=$(stat -c %.9Y ${receipts} 2>/dev/null) || landed=0
      if [ "''${landed/./}" -le "$start_ns" ] || [ "$walks" -ge 5 ]; then
        break
      fi
    done
    say ok "$scanned" "$walks-walks"
  '';

  # The one writer of the state file the imagegen-lane check judges. ExecStopPost runs however the
  # walk ended — a crash, a kill or a typo included — and a walk that did not get to say how it
  # ended failed by the unit's own account.
  record = pkgs.writeShellScript "imagegen-nextcloud-ring-record" ''
    set -u
    PATH=${bin}
    result="" folders=0 detail=""
    [ -r ${dir}/outcome ] && read -r result folders detail < ${dir}/outcome
    rm -f ${dir}/outcome
    if [ "''${SERVICE_RESULT:-}" != success ] && [ "$result" != failed ]; then
      result=failed detail="unit-''${SERVICE_RESULT:-unknown}-''${EXIT_CODE:-}-''${EXIT_STATUS:-}"
    fi
    [ -n "$result" ] || { result=failed; detail=no-outcome; }
    case "$folders" in "" | *[!0-9]*) folders=0 ;; esac
    now=$(date +%s)
    # Carried from the last record: when the last walk succeeded, and since when none has. A record
    # that cannot be read carries nothing rather than stopping this one.
    last_ok=$(${jq} -r '.last_ok // "null"' ${dir}/state.json 2>/dev/null) || last_ok=null
    since=$(${jq} -r '.pending_since // "null"' ${dir}/state.json 2>/dev/null) || since=null
    case "$last_ok" in null | *[!0-9]*) last_ok=null ;; esac
    case "$since" in null | *[!0-9]*) since=null ;; esac
    if [ "$result" = ok ]; then last_ok=$now since=null; elif [ "$since" = null ]; then since=$now; fi
    ${jq} -n --argjson at "$now" --arg result "$result" --arg detail "''${detail:0:200}" \
      --argjson folders "$folders" --argjson last_ok "$last_ok" --argjson since "$since" \
      '{schema: "imagegen-nextcloud-ring/v1", at: $at, result: $result, detail: $detail,
        folders: $folders, last_ok: $last_ok, pending_since: $since}' > ${dir}/state.json.tmp \
      && mv ${dir}/state.json.tmp ${dir}/state.json
  '';
}
