#!/usr/bin/env bash
# app/silverbullet/tools/image-check.sh <image.tar> <compose.yaml> <nginx.conf> <git-lfs> <check.py> <watch.py> <work dir>
#
# msa2's two programs, whole, against the server the recipe ships (checks.silverbullet-image, ADR-0091;
# [[silverbullet-image-in-gate]], [[silverbullet-sync-failed-after-start]]). The press takes every
# SilverBullet release, and both programs rest on how one release behaves: the accounts check on the
# Dashboard's accounts, spaces and git-sync API and on the sign-in page naming its space; the look on the
# same Dashboard's sync call and status. Run here, a release that breaks either reds the merge request
# the press opens, and the press stops at its gate with nothing touched. The rig is image-rig.sh.
#
# What it holds, each with the run that shows the assertion can fail:
#   1. the accounts check converges an empty server to the declaration — creates the account, the synced
#      space over a clone it makes from the twin (Git LFS hooks included), connects its Git sync — and a
#      second run finds everything OK and changes nothing;
#   2. the look says green on a level space, and when the twin has moved it tells SilverBullet to sync
#      and the space follows;
#   3. the start's sync: the server started while the twin is away leaves the space's own sync status in
#      error (the start that loses the race against the pod's interface on msa2); the look reads that
#      status and tells SilverBullet to sync, which clears it — and does so even though the space is level;
#   4. a sync that keeps failing after it was asked for is a finding: `sync-error-Nm` on the row, fired
#      with the twin refusing the space's push, and gone once the push goes through.
# Where a look's answer rests on the space's own sync status, the scenario first waits for that status
# (`status_wait`): asked while the server is still syncing, the look reads no finding, and until 2026-10-12
# scenario 4 asked in that moment and failed more often than not ([[silverbullet-image-check-race]]).
# The exit code is the verdict; the last lines are the receipt the check keeps.
set -euo pipefail
image=$1; compose=$2; conf=$3; gitlfs=$4; check=$5; watch=$6; work=$7
here=$(dirname "$(realpath "$0")")
# shellcheck source=image-rig.sh
. "$here/image-rig.sh"

fail() { echo "image-check: $*" >&2; exit 1; }
step() { echo; echo "== $*"; }

rig_up "$image" "$compose" "$conf" "$gitlfs" "$work"
rig_bundle "$RIG/bundle.json"
rig_watch_bundle "$RIG/watch.json" "$RIG/state.json"

# The space's own commit and push follow a change within about a minute (the server commits what changed
# half a minute after the change, and pushes its commit): wait for the space to be level with the twin
# and clean, bounded, and say what it waited on.
settle() {
  local t0 now dirty
  t0=$(date +%s)
  while :; do
    dirty=$(rig_seat git -C "$DATA/spaces/research-de" status --porcelain | wc -l)
    if [ "$dirty" = 0 ] && [ "$(rig_space_head)" = "$(rig_twin_head)" ]; then
      now=$(date +%s); echo "settled after $((now - t0)) s: the space clean and at the twin's head $(rig_twin_head | cut -c1-8)"; return 0
    fi
    now=$(date +%s)
    if [ $((now - t0)) -ge 150 ]; then
      echo "not settled after $((now - t0)) s: $dirty not committed, the space at $(rig_space_head | cut -c1-8), the twin at $(rig_twin_head | cut -c1-8)"
      rig_seat git -C "$DATA/spaces/research-de" status --porcelain | head -n 5
      rig_seat git -C "$DATA/spaces/research-de" log --oneline -3
      return 1
    fi
    sleep 2
  done
}

# One run of the accounts check, in the seat's environment (on msa2 its git runs through `docker exec` in
# the server's seat; here the sandbox is the seat): its lines to stdout, its exit kept.
accounts() { local rc=0; rig_seat python3 "$check" < "$RIG/bundle.json" > "$RIG/check.out" 2>&1 || rc=$?; cat "$RIG/check.out"; return $rc; }
# One look, the same way: its lines to stdout, the verdict (its last line) in $verdict.
look() { local rc=0; rig_seat python3 "$watch" < "$RIG/watch.json" > "$RIG/look.out" 2>&1 || rc=$?; cat "$RIG/look.out"; verdict=$(tail -n 1 "$RIG/look.out"); return $rc; }

# Wait, bounded, until the space's own sync status reads <want>, and say what it read on the way. A look is
# one read at one moment, and the status has a third answer beside idle and error: `syncing`, from the
# moment a sync begins until it has ended, which the look rightly takes for no finding (2.12.0's
# server/src/revisions/engine.rs, `sync_now`, sets it after the commit and the outcome at the end; measured
# in this rig on 2026-10-12 for the page scenario 4 writes: committed 30.15 s after the write, `syncing`
# 0.07 s after the commit, `error` 0.21 s after that). On msa2 the next look comes five minutes later; a
# scenario has one, so it waits here for the sync to end before it asks. Asked as the look asks — its own
# Dashboard class, one sign-in for the whole wait. A wait that runs out is the scenario's failure, in the
# words printed here; it is never a pass.
status_wait() { # <want> <bound, seconds> -> 0 and one line of what it read, or 1 and the same
  rig_seat python3 - "$watch" "$RIG/watch.json" "$1" "$2" <<'PY'
import importlib.util, json, sys, time

spec = importlib.util.spec_from_file_location("look", sys.argv[1])
look = importlib.util.module_from_spec(spec)
spec.loader.exec_module(look)
bundle, want, bound = json.load(open(sys.argv[2])), sys.argv[3], float(sys.argv[4])
name, = bundle["spaces"]
dash, t0, read = look.Dashboard(bundle), time.time(), []
try:
    while True:
        state, said = dash.status(name)
        if read[-1:] != [said]:
            read.append(said)
        waited = time.time() - t0
        if state == want:
            print(f"the space's own sync: {' -> '.join(read)}, after {waited:.1f} s")
            sys.exit(0)
        if waited >= bound:
            print(f"the space's own sync did not come to {want} within {bound:.0f} s: {' -> '.join(read)}")
            sys.exit(1)
        time.sleep(0.1)
finally:
    dash.close()
PY
}

# 1. the accounts check converges an empty server, then finds it converged
step "1a. the accounts check on an empty server"
accounts || fail "the accounts check failed on an empty server (above)"
grep -q '^FAIL ' "$RIG/check.out" && fail "a FAIL line on an empty server"
grep -q '^DEFER ' "$RIG/check.out" && fail "a DEFER line on an empty server: the check could not look"
grep -q "^NOTE account daniel created" "$RIG/check.out" || fail "the declared account was not created"
grep -q "^NOTE 'Research DE': .* cloned from $TWIN_URL" "$RIG/check.out" || fail "the synced space's folder was not cloned from the twin"
grep -q "^NOTE 'Research DE' created" "$RIG/check.out" || fail "the synced space was not created"
grep -q "^CONVERGED 'Research DE': Git sync was never connected -> connected" "$RIG/check.out" || fail "the space's Git sync was not connected"
grep -q "^OK 'Research DE': https://$SPACE_HOST/ answers as it" "$RIG/check.out" || fail "the space's own hostname does not answer as the space"
[ "$(rig_space_head)" = "$(rig_twin_head)" ] || fail "the clone is not at the twin's head"
cmp -s "$TWIN_WORK/doc.pdf" "$DATA/spaces/research-de/doc.pdf" || fail "the clone's PDF is not the file: Git LFS did not fetch it"
step "1b. the accounts check again: everything OK, nothing changed"
accounts || fail "the second run of the accounts check failed (above)"
if grep -q -E '^(FAIL|DEFER|NOTE|CONVERGED) ' "$RIG/check.out"; then fail "the second run was not all OK (above)"; fi
n_ok=$(grep -c '^OK ' "$RIG/check.out")

# 2. the look: level, then the twin moves
step "2a. the look on a level space"
said=$(status_wait idle 60) || fail "$said"
echo "$said"
look || fail "the look crashed (above)"
[ "$verdict" = green ] || fail "the look on a level space said '$verdict', want green"
grep -q "its own sync: idle" "$RIG/look.out" || fail "the look did not read the space's own sync status as idle"
step "2b. the twin moves: the look tells SilverBullet to sync"
printf '\nA line pushed to the twin.\n' >> "$TWIN_WORK/index.md"
# committed as the seat commits: with the LFS filter, or git re-adds the routed file raw (racily clean after
# the first commit, it is re-read on the next commit — measured here on 2026-10-11, and the server's next
# commit put the pointer back, which the assertion after the merge now holds)
( cd "$TWIN_WORK" && rig_seat git commit -q -am 'the twin moves' && rig_seat git push -q origin main ) 2>&1 | tail -n 2
[ "$(rig_space_head)" != "$(rig_twin_head)" ] || fail "the space followed the twin before anyone told it: the scenario proves nothing"
look || fail "the look crashed (above)"
grep -q "not level with its repository — SilverBullet synced: " "$RIG/look.out" || fail "the look did not tell SilverBullet to sync (above)"
[ "$verdict" = green ] || fail "the look after the twin moved said '$verdict', want green"
[ "$(rig_space_head)" = "$(rig_twin_head)" ] || fail "the space is not at the twin's head after the sync"
grep -q 'A line pushed to the twin' "$DATA/spaces/research-de/index.md" || fail "the pushed line is not in the space's page"
echo "after the merge, not committed: $(rig_seat git -C "$DATA/spaces/research-de" status --porcelain | tr '\n' ' ')"
settle || fail "the space did not settle after the merge"
echo "the space's commits since the merge: $(git -C "$DATA/spaces/research-de" log --format='%h %s' "$(rig_twin_head)" -3 | tr '\n' ';')"
git -C "$DATA/spaces/research-de" log --stat --format='%h %s' -1 | sed 's/^/   /'
# an LFS-routed file must stay a pointer in history whatever the server commits after a merge: a release that
# committed one raw is the twin-writes watch's "a raw file", and reds here
[ "$(git -C "$DATA/spaces/research-de" cat-file -p HEAD:doc.pdf | head -n 1)" = 'version https://git-lfs.github.com/spec/v1' ] \
  || fail "after the merge the space's history holds doc.pdf raw, not as an LFS pointer"
cmp -s "$TWIN_WORK/doc.pdf" "$DATA/spaces/research-de/doc.pdf" || fail "after the merge the space's doc.pdf is not the file"

# 3. the start that fails: the twin away while the server starts
step "3. the server starts while the twin is away: the start's sync fails, and the look clears it"
rig_server_stop
mv "$RIG/twin.git" "$RIG/twin.git.away"
: > "$RIG/server.log"
rig_server_start
# the start's sync comes in the server's first second: its word in the log is waited for, bounded
t0=$(date +%s)
until grep -q 'Git sync failed for' "$RIG/server.log"; do
  [ $(( $(date +%s) - t0 )) -lt 30 ] || { cat "$RIG/server.log"; fail "the start with the twin away logged no failed sync within 30 s: the scenario did not arise"; }
  sleep 0.2
done
mv "$RIG/twin.git.away" "$RIG/twin.git"
[ "$(rig_space_head)" = "$(rig_twin_head)" ] || fail "the space and the twin are not level: this scenario is about a level space"
said=$(status_wait error 30) || fail "$said"
echo "$said"
look || fail "the look crashed (above)"
grep -q "its own sync: error" "$RIG/look.out" || fail "the look did not read the failed start's status as error (above)"
grep -q "not level with its repository — SilverBullet synced: \|its own sync failed — SilverBullet synced: " "$RIG/look.out" || fail "the look did not tell SilverBullet to sync on the error status (above)"
[ "$verdict" = green ] || fail "the look after the failed start said '$verdict', want green"
tail -n 1 "$RIG/look.out" > /dev/null
grep -q "its own sync: idle" "$RIG/look.out" || fail "the status did not clear to idle after the look's sync (above)"

# 4. a sync that keeps failing is a finding, and clears when the push goes through
step "4. the twin refuses the space's push: sync-error on the row, then gone"
settle || fail "the space did not settle before the refused push"
chmod -R a-w "$RIG/twin.git/objects" "$RIG/twin.git/refs"
printf '# Written in the space\n' > "$DATA/spaces/research-de/Written here.md"
# SilverBullet commits what changed in a space about half a minute after the change, and its push of that
# commit is what the twin now refuses: the end of that push is waited for, from the write on. Until
# 2026-10-12 the scenario polled for the commit and asked the look as soon as it saw one, and a poll that
# came right behind the commit had the look read `syncing`, say green, and the check fail
page() { GIT_OPTIONAL_LOCKS=0 rig_seat git -C "$DATA/spaces/research-de" status --porcelain | tr '\n' ' '; }
said=$(status_wait error 150) || {
  [ -z "$(page)" ] || fail "the space did not commit the page ($said): $(page)"
  [ "$(rig_space_head)" != "$(rig_twin_head)" ] || fail "the twin took the push it was meant to refuse: the scenario proves nothing ($said)"
  fail "$said"
}
echo "$said"
[ -z "$(page)" ] || fail "the space's own sync says error and the page is not committed: $(page)"
echo "the page committed: $(git -C "$DATA/spaces/research-de" log --oneline -1)"
[ "$(rig_space_head)" != "$(rig_twin_head)" ] || fail "the twin took the push it was meant to refuse: the scenario proves nothing"
# since when the status has been in error is seeded as 25 minutes ago, so the token appears in this look
python3 - "$RIG/state.json" <<'PY'
import json, sys, time
json.dump({"research-de": {"error": int(time.time()) - 1500}}, open(sys.argv[1], "w"))
PY
look && true
case "$verdict" in
  "red research-de:sync-error-"*"m"*) echo "the row: $verdict" ;;
  *) fail "a push the twin refuses did not become sync-error on the row: '$verdict' (above)" ;;
esac
grep -q "its own sync: error" "$RIG/look.out" || fail "the status after the refused push is not error (above)"
chmod -R u+w "$RIG/twin.git/objects" "$RIG/twin.git/refs"
look || fail "the look crashed (above)"
[ "$verdict" = green ] || fail "the look after the push went through said '$verdict', want green"
[ "$(rig_space_head)" = "$(rig_twin_head)" ] || fail "the space's commit did not reach the twin"
git --git-dir="$RIG/twin.git" cat-file -e HEAD:"Written here.md" || fail "the page written in the space is not in the twin"

echo
echo "image-check: GREEN on $IMAGE_VERSION — the accounts check converged an empty server and found it so ($n_ok OK lines), the look followed the twin, cleared a failed start's status and named a refused push"
