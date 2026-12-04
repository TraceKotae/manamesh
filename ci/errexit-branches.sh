#!/usr/bin/env bash
# errexit-branches.sh — runs ./errexit-branches.nix's units into their failures (see there).
# Each run gets a fresh stub folder: the token, and stubs for every command the units reach
# through PATH or through the paths errexit-branches.nix swapped in. A stub's answer is set by
# the case's environment; curl records its arguments, one call per line.
#
#   bash errexit-branches.sh UNITS-DIR
set -uo pipefail
units="$1"
stubs=$(mktemp -d)
trap 'rm -rf "$stubs"' EXIT

stub() { printf '#!%s\n%s\n' "$BASH" "$2" > "$stubs/$1"; chmod +x "$stubs/$1"; }
stub curl 'printf "%s\n" "$*" >> "$STUB_DIR/curl"; exit "${STUB_CURL_RC:-0}"'
stub docker '
if [ "${STUB_DOCKER:-up}" = down ]; then echo "Error: No such object: ${*: -1}" >&2; exit 1; fi
case "$*" in *State.Running*) echo true ;; *) echo 10.89.0.2 ;; esac'
stub zpool '
if [ "${STUB_POOL:-}" = missing ]; then echo "cannot open '"'"'tank'"'"': no such pool" >&2; exit 1; fi
case "$*" in *health*) echo "${STUB_HEALTH:-ONLINE}" ;; *capacity*) echo "${STUB_CAP:-42}%" ;; *) exit 99 ;; esac'
stub systemctl '
# the collector'"'"'s timer answers by its own variable: `STUB_SYSTEMCTL` is the failed-unit count'"'"'s case
if [ "$1" = is-active ] && [ "$2" = edgewalk-nix-gc.timer ]; then
  echo "${STUB_GC_TIMER:-active}"; [ "${STUB_GC_TIMER:-active}" = active ]; exit
fi
if [ "${STUB_SYSTEMCTL:-}" = fail ]; then echo "Failed to connect to bus: No such file or directory" >&2; exit 1; fi
case "$1" in
  is-active) exit "${STUB_ACTIVE_RC:-3}" ;;   # inactive: msa2 asks after its containers and docker
  *) for _ in $(seq 1 "${STUB_FAILED:-0}"); do echo "x.service loaded failed failed X"; done ;;
esac'
stub df '
if [ "${STUB_DF:-}" = fail ]; then echo "df: /: Input/output error" >&2; exit 1; fi
printf "Use%%\n %s%%\n" "${STUB_PCT:-42}"'
stub mountpoint 'exit "${STUB_MOUNT_RC:-0}"'
# the collector's receipt: real unless a case says, so its age is a real read
stub stat '
if [ "${STUB_STAT:-}" = fail ]; then echo "stat: cannot statx: Input/output error" >&2; exit 1; fi
if [ "${STUB_STAT:-}" = old ]; then echo $(( $(date +%s) - 9 * 86400 )); exit 0; fi
exec '"$(command -v stat)"' "$@"'
# the recording lane's checker, and python3 for ytqueue's checker and SilverBullet's
stub recording-lane-check 'printf "%s" "${STUB_CHECK_WHY:-}" >&2; printf "%s" "${STUB_CHECK_OUT:-}"; exit "${STUB_CHECK_RC:-0}"'
stub python3 'cat >/dev/null; printf "%s" "${STUB_CHECK_OUT:-}"; exit "${STUB_CHECK_RC:-0}"'
stub jq 'echo "{}"'
# msa2's publisher reads the journal: a small one of the case's own, one "IDENTIFIER|message" per line
# of STUB_JOURNAL, answered as the real tool does, by the identifier asked for, by --grep and by -n. It
# holds one of docker's ordinary lines unless the case says otherwise, as msa2's does. An answer past one
# write ends as the real one does in front of `grep -q`, which has left at the first match: 141
# (measured on msa2 2026-11-01: 3980 bytes answered 0, 4424 bytes 141, six runs of six each).
stub journalctl '
[ "${STUB_JOURNAL_RC:-0}" = 0 ] || { echo "Failed to open the journal" >&2; exit "$STUB_JOURNAL_RC"; }
id=""; want=""; n=""
while [ $# -gt 0 ]; do
  case "$1" in
    -t) id="$2"; shift ;;
    --grep) want="$2"; shift ;;
    -n) n="$2"; shift ;;
  esac
  shift
done
got=$(printf "%s\n" "${STUB_JOURNAL-dockerd|level=info msg=\"an ordinary line\"}" | while IFS="|" read -r who what; do
  [ -z "$id" ] || [ "$who" = "$id" ] || continue
  [ -z "$want" ] || printf "%s\n" "$what" | grep -qF -- "$want" || continue
  printf "%s\n" "$what"
done)
if [ -z "$got" ]; then [ -z "$want" ]; exit; fi   # no match: 1 with --grep, 0 without
[ -z "$n" ] || got=$(printf "%s\n" "$got" | tail -n "$n")
printf "%s\n" "$got"
[ "${#got}" -le 4096 ] || exit 141'
# msa2's publisher reads these as well; each answers "nothing to say"
stub ytqueue-pair-check 'exit 0'
stub container-health-check 'exit 0'
# msa2's force check, estate-lib's force-kill-check.nix, which proves its read, its window and its
# verdicts in its own build: what it prints, or a check that could not run. The tick hands it no
# window, so a call with one is refused here, and reds every case as a check that could not run.
stub force-kill-check '
[ $# -eq 0 ] || { echo "stub force-kill-check: the tick hands it no window: $*" >&2; exit 2; }
printf "%s" "${STUB_FORCE:-}"; exit "${STUB_FORCE_RC:-0}"'
# the disk check: a red word, or a check that could not run
stub disk-health-check 'printf "%s" "${STUB_DISKS:-}"; exit "${STUB_DISKS_RC:-0}"'
# nas's and kopia's pool check, the same two answers
stub pool-health-check 'printf "%s" "${STUB_POOLCHECK:-}"; exit "${STUB_POOLCHECK_RC:-0}"'
# the restart check: the host's answer, or one container's — a loop, or a check that fails
stub restart-loop-check '
if [ $# -eq 0 ]; then printf "%s" "${STUB_RESTARTS:-}"; exit "${STUB_RESTARTS_RC:-0}"; fi
if [ "$1" = "${STUB_INNER_FAIL:-}" ]; then exit 1; fi
if [ "$1" = "${STUB_INNER_LOOP:-}" ]; then printf "%s-inner-x-restarted-3x-in-30min," "$1"; fi'
# git, for msa2's mirror watch: each pair's `main` per the case (a sha, or `fail`); estate-lib's
# pair is public and must be asked with no credential — a helper offered there is refused
stub git '
url="${*: -2:1}"
case "$url" in
  https://forge.manamesh.org/architecture/manamesh.git) v="${STUB_GIT_FORGE:-aaaa}" ;;
  https://gitlab.manamesh.org/manamesh/manamesh.git) v="${STUB_GIT_TARGET:-aaaa}" ;;
  https://forge.manamesh.org/architecture/estate-lib.git) v="${STUB_GIT_EL_FORGE:-eeee}" ;;
  https://gitlab.manamesh.org/architecture/estate-lib.git) v="${STUB_GIT_EL_COPY:-eeee}" ;;
  *) echo "stub git: no answer for $*" >&2; exit 2 ;;
esac
case "$url" in *estate-lib.git)
  [ "$2" = "credential.helper=" ] || { echo "stub git: a credential offered for a public repo: $2" >&2; exit 3; } ;;
esac
if [ "$v" = fail ]; then echo "fatal: unable to access $url: Could not resolve host" >&2; exit 128; fi
printf "%s\trefs/heads/main\n" "$v"'

pass=0; fail=0
# run UNIT [VAR=value …] — sets rc, out (stdout and stderr) and calls (curl's, one per line)
run() {
  local unit="$1"; shift
  STUB_DIR=$(mktemp -d); export STUB_DIR
  cp -a "$stubs" "$STUB_DIR/bin"
  printf 's3cret\n' > "$STUB_DIR/token"
  case " $* " in *" STUB_NO_RECEIPT=1 "*) ;; *) touch "$STUB_DIR/receipt.json" ;; esac
  rc=0
  out=$(env PATH="$STUB_DIR/bin:$PATH" "$@" "$units/$unit" 2>&1 </dev/null) || rc=$?
  calls=""
  if [ -e "$STUB_DIR/curl" ]; then calls=$(cat "$STUB_DIR/curl"); fi
  rm -rf "$STUB_DIR"
}
# expect NAME WANT-RC WANT-CALL-TAIL [WANT-OUTPUT-LINE] — the call's END is compared ("" = none)
expect() {
  local name="$1" wrc="$2" wcall="$3" wout="${4:-}" bad=""
  [ "$rc" = "$wrc" ] || bad="exit $rc (want $wrc)"
  if [ -z "$wcall" ]; then
    [ -z "$calls" ] || bad="$bad; pushed '$calls' (want no push)"
  else
    case "$calls" in *"$wcall") ;; *) bad="$bad; pushed '$calls' (want …'$wcall')" ;; esac
    [ "$(printf '%s\n' "$calls" | wc -l)" = 1 ] || bad="$bad; more than one push"
  fi
  if [ -n "$wout" ] && ! grep -qF -- "$wout" <<<"$out"; then bad="$bad; no line '$wout' in: $out"; fi
  if [ -z "$bad" ]; then pass=$((pass + 1)); echo "ok   $name"; else fail=$((fail + 1)); echo "FAIL $name — ${bad#; }"; fi
}

for host in nas kopia; do
  u="$host-health-publisher"; row="hosts_$host/external"
  run "$u";                         expect "$u: healthy" 0 "$row?success=true&error="
  run "$u" STUB_POOL=missing;       expect "$u: the pool gone — tank-MISSING is pushed, the read after it no longer ends the run" 0 "$row?success=false&error=tank-MISSING,"
  run "$u" STUB_SYSTEMCTL=fail;     expect "$u: systemd cannot answer — said, never pushed as none" 0 "$row?success=false&error=failed-units-unread,"
  run "$u" STUB_FAILED=2;           expect "$u: two failed units" 0 "$row?success=false&error=2-failed-units,"
  run "$u" STUB_CAP=91;             expect "$u: the pool at 91 %" 0 "$row?success=false&error=tank-91pct,"
  run "$u" STUB_HEALTH=DEGRADED;    expect "$u: the pool degraded" 0 "$row?success=false&error=tank-DEGRADED,"
  run "$u" STUB_POOLCHECK=tank-checksum-errors-3,
  expect "$u: the pool counts checksum errors — named" 0 "$row?success=false&error=tank-checksum-errors-3,"
  run "$u" STUB_POOLCHECK_RC=127;   expect "$u: the pool check could not run — said, the run goes on to its push" 0 "$row?success=false&error=tank-integrity-unread,"
  run "$u" STUB_DISKS=disk-tank0-pending-1,
  expect "$u: a disk reports a fault — named" 0 "$row?success=false&error=disk-tank0-pending-1,"
  run "$u" STUB_DISKS_RC=127;       expect "$u: the disk check could not run — said, the run goes on to its push" 0 "$row?success=false&error=disks-unread,"
done
for host in nas kopia msa2; do
  u="$host-health-publisher"; row="hosts_$host/external"
  run "$u" STUB_RESTARTS="dhcpcd-restarted-4x-in-30min,"
  expect "$u: a unit restarted in a loop — named" 0 "$row?success=false&error=dhcpcd-restarted-4x-in-30min,"
  run "$u" STUB_RESTARTS_RC=127;    expect "$u: the restart check could not run — said, the run goes on to its push" 0 "$row?success=false&error=restarts-unread,"
done
u=kopia-health-publisher; row="hosts_kopia/external"
run "$u" STUB_DF=fail;              expect "$u: the root disk unreadable — said" 0 "$row?success=false&error=root-disk-unread,"
run "$u" STUB_PCT=93;               expect "$u: the root disk at 93 %" 0 "$row?success=false&error=root-disk-93pct,"
run "$u" STUB_MOUNT_RC=1;           expect "$u: the repository's dataset unmounted" 0 "$row?success=false&error=tank-kopia-not-mounted,"

u=msa2-health-publisher; row="hosts_msa2/external"
run "$u";                           expect "$u: healthy" 0 "$row?success=true&error="
run "$u" STUB_DF=fail;              expect "$u: the root disk unreadable — said, the run goes on to its push" 0 "$row?success=false&error=root-disk-unread,"
run "$u" STUB_SYSTEMCTL=fail;       expect "$u: systemd cannot answer — said, never pushed as none" 0 "$row?success=false&error=failed-units-unread,"
run "$u" STUB_PCT=91;               expect "$u: the root disk at 91 %" 0 "$row?success=false&error=root-disk-91pct,"
run "$u" STUB_DISKS=disk-root-degraded,; expect "$u: the disk reports a fault — named" 0 "$row?success=false&error=disk-root-degraded,"
run "$u" STUB_DISKS_RC=127;         expect "$u: the disk check could not run — said, the run goes on to its push" 0 "$row?success=false&error=disks-unread,"
run "$u" STUB_FAILED=1;             expect "$u: one failed unit" 0 "$row?success=false&error=1-failed-units,"
run "$u" STUB_MOUNT_RC=1;           expect "$u: the NAS mount gone" 0 "$row?success=false&error=tank-not-mounted,"
run "$u" STUB_ACTIVE_RC=0;          expect "$u: every container and docker up, nothing wrong" 0 "$row?success=true&error="
run "$u" STUB_GC_TIMER=inactive;    expect "$u: the cache collector's timer stopped" 0 "$row?success=false&error=edgewalk-nix-gc-timer-inactive,"
run "$u" STUB_STAT=old;             expect "$u: the collector's receipt nine days old" 0 "$row?success=false&error=edgewalk-nix-gc-overdue,"
run "$u" STUB_NO_RECEIPT=1;         expect "$u: no receipt — said, never read as a fresh one" 0 "$row?success=false&error=edgewalk-nix-gc-receipt-absent,"
run "$u" STUB_STAT=fail;            expect "$u: the receipt's age unreadable — said" 0 "$row?success=false&error=edgewalk-nix-gc-receipt-unread,"
run "$u" STUB_ACTIVE_RC=0 STUB_INNER_LOOP=claude
expect "$u: a unit looping inside a container — named" 0 "$row?success=false&error=claude-inner-x-restarted-3x-in-30min,"
run "$u" STUB_ACTIVE_RC=0 STUB_INNER_FAIL=claude
expect "$u: a container's restart check could not run — said" 0 "$row?success=false&error=claude-inner-restarts-unread,"
# Words in the journal count by who said them ([[force-kill-check-reads-quotes]]): a container's log
# reaches the same journal under the container's id, and a commit message quoted in GitLab's log paged.
# Docker's force line is the force check's to read, by docker's tag, and to window
# ([[msa2-force-kill-read-misses-landing-stop]]); the publisher pushes what it prints.
ordinary='dockerd|level=info msg="an ordinary line"'
cycle='x.service: Found ordering cycle on y.service'
quote='8935b01fd93e|{"class":"ProcessCommitWorker","args":["a message saying'
run "$u" STUB_FORCE=container-force-killed,
expect "$u: docker had to force a container — named" 0 "$row?success=false&error=container-force-killed,"
run "$u" STUB_FORCE=force-kills-unread,
expect "$u: the force check could not look — said" 0 "$row?success=false&error=force-kills-unread,"
run "$u" STUB_FORCE_RC=127
expect "$u: the force check could not run — said, the run goes on to its push" 0 "$row?success=false&error=force-kills-unread,"
run "$u" STUB_JOURNAL="$ordinary"$'\n'"systemd|$cycle"
expect "$u: an ordering cycle in systemd's own line reds" 0 "$row?success=false&error=boot-ordering-cycle,"
run "$u" STUB_JOURNAL="$ordinary"$'\n'"$quote $cycle\"]}"
expect "$u: a container's log quoting systemd's words — nothing" 0 "$row?success=true&error="
# More matches than `grep -q` can take before it leaves must still red: the worst day must not read as none.
many() { for _ in $(seq 1 "$1"); do printf '%s\n' "$2"; done; }
run "$u" STUB_JOURNAL="$ordinary"$'\n'"$(many 200 "systemd|$cycle")"
expect "$u: systemd's own line two hundred times — still reds" 0 "$row?success=false&error=boot-ordering-cycle,"
run "$u" STUB_ACTIVE_RC=0 STUB_JOURNAL="$quote nothing of docker's\"]}"
expect "$u: docker up and nothing under its name — the read is blind, and said" 0 "$row?success=false&error=docker-journal-unread,"
run "$u" STUB_ACTIVE_RC=0 STUB_JOURNAL_RC=1
expect "$u: docker up and a journal that cannot answer — said" 0 "$row?success=false&error=docker-journal-unread,"
run "$u" STUB_JOURNAL_RC=1
expect "$u: docker down — its lines are not asked for" 0 "$row?success=true&error="

u=msa2-recording-lane-reporter; row="services_recording-lane/external"
run "$u";                           expect "$u: clear" 0 "--data-urlencode success=true --data-urlencode error= http://100.94.182.150:8080/api/v1/endpoints/$row" "clear — no session is stuck"
run "$u" STUB_CHECK_OUT=stuck-x;    expect "$u: a stuck session" 0 "--data-urlencode success=false --data-urlencode error=stuck-x http://100.94.182.150:8080/api/v1/endpoints/$row" "stuck: stuck-x"
run "$u" STUB_CHECK_RC=3 STUB_CHECK_WHY="unread: avernus: HTTP 0"
expect "$u: the checker could not read — the unread branch, no push, no failed unit" 0 "" "unread — nothing pushed, the row's heartbeat bounds this: unread: avernus: HTTP 0"
run "$u" STUB_CHECK_RC=1 STUB_CHECK_WHY="Traceback"
expect "$u: the checker crashed — checker-crashed is pushed" 0 "--data-urlencode success=false --data-urlencode error=checker-crashed http://100.94.182.150:8080/api/v1/endpoints/$row" "the checker ended 1 — pushing checker-crashed: Traceback"

u=msa2-silverbullet-spaces; row="services_silverbullet-spaces/external"
run "$u" STUB_DOCKER=down;          expect "$u: the pod down — the unread line, no push" 0 "" "unread: silverbullet-app is not running — nothing pushed"
run "$u" STUB_CHECK_OUT=green;      expect "$u: the pod up and level" 0 "--data-urlencode success=true --data-urlencode error= http://100.94.182.150:8080/api/v1/endpoints/$row"
for u in msa2-silverbullet-users msa2-silverbullet-users-hourly; do
  run "$u" STUB_DOCKER=down;        expect "$u: the pod down — DEFER" 0 "" "DEFER silverbullet-app is not running"
  run "$u";                         expect "$u: the pod up — the check runs" 0 ""
done

u=msa2-ytqueue-lane-reporter; row="services_ytqueue-lane/external"
run "$u";                           expect "$u: clear" 0 "$row?success=true&error="
run "$u" STUB_CHECK_OUT=wedged-x;   expect "$u: a wedged lane" 0 "$row?success=false&error=wedged-x"
run "$u" STUB_CHECK_RC=1;           expect "$u: the checker crashed — checker-crashed is pushed" 0 "$row?success=false&error=checker-crashed"

# msa2's mirror watch, two pairs each judged on its own ([[press-runs-itself]] #35): a pair past
# the tolerance fails the unit by name, the other is read all the same, and a GitLab that does
# not answer is a skip. The state folder is the case's own; a stale clock is seeded in it.
u=msa2-gitlab-mirror-watch
run "$u" STATE_DIRECTORY="$(mktemp -d)"
expect "$u: both pairs in sync" 0 "" "architecture/estate-lib: mirror in sync at eeee"
sd=$(mktemp -d)
run "$u" STATE_DIRECTORY="$sd" STUB_GIT_EL_COPY=dddd
expect "$u: estate-lib's copy behind, first seen — tolerated" 0 "" "architecture/estate-lib: mirror behind (forge eeee, target dddd)"
printf 'dddd %s\n' "$(( $(date +%s) - 1300 ))" > "$sd/behind-estate-lib"
run "$u" STATE_DIRECTORY="$sd" STUB_GIT_EL_COPY=dddd
expect "$u: estate-lib's copy behind past the tolerance — the unit fails" 1 "" "MIRROR STALE: architecture/estate-lib main=dddd"
expect "$u: …and the stale pair is named in its last line" 1 "" "stale: architecture/estate-lib — check"
sd=$(mktemp -d)
printf 'bbbb %s\n' "$(( $(date +%s) - 1300 ))" > "$sd/behind"
run "$u" STATE_DIRECTORY="$sd" STUB_GIT_TARGET=bbbb
expect "$u: manamesh's mirror stale — the unit fails as before" 1 "" "MIRROR STALE: manamesh/manamesh main=bbbb"
expect "$u: …and estate-lib's pair is still read" 1 "" "architecture/estate-lib: mirror in sync at eeee"
run "$u" STATE_DIRECTORY="$(mktemp -d)" STUB_GIT_EL_COPY=fail
expect "$u: msa2's GitLab not answering for the copy — a skip, never a failure" 0 "" "architecture/estate-lib: gitlab unreachable — skipping this tick"

echo "errexit branches: $pass passed, $fail failed"
[ "$fail" = 0 ]
