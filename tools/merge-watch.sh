#!/usr/bin/env bash
# tools/merge-watch.sh — land one change on manamesh or estate-lib and say how it ended ([[merge-watch]]).
#
# Every landing used to be watched by a script written from memory in the session that needed
# it, and the same mistakes came back each time: a loop that only looked for success, a verdict
# read off the commit before the one that was pushed, an empty answer taken for an answer. This
# is the one copy. A run takes a committed branch as far as it can and prints ONE verdict. It
# lands the repo it is run in: manamesh, or estate-lib with this tool from a manamesh checkout
# (ESTATE-LIB, below); run outside any clone, the checkout it lives in.
#
#   merge-watch.sh mr    <branch> --title T [--description FILE]
#       wait for the turn (THE TURN), push the branch — as it is, or as the one commit made from
#       it (WHAT IT PUSHES) — open its merge request (or find it), follow the gate for the pushed
#       commit. Merges nothing.
#   merge-watch.sh land  <branch> [--title T] [--description FILE] [--message FILE] [--all] [--anyway]
#       the above where still needed; then wait until the estate is in sync, merge (squashed,
#       pinned to the pushed commit), follow main's gate and the `deploy` fast-forward, and
#       wait for the boxes to say they applied it. --message is the squash commit's message: a
#       branch of one commit keeps its own without it, a branch of several is refused without it.
#   merge-watch.sh watch <full sha> [--all]
#       the part after the merge, for a commit that is already on main. It takes no turn.
#   merge-watch.sh --self-test
#       every ending below, fired once against a stand-in forge (ci/merge-watch-fixture/).
#   common: --ceiling SECONDS (default 3000, counted outside the turn), --progress (each step on
#       stderr as it happens)
#
# OUTPUT. stdout is the verdict and nothing else, the verdict line LAST: one line when it lands,
# a few lines of evidence above it when it does not. No heartbeat and no per-poll line, so a
# background run wakes its caller once. What it read on the way is in the log the line names.
# It reads every 10 s and says far less ([[parallel-landings]], Daniel's six points): a line in
# the log, and on --progress's stderr, when what it waits on changes in kind — a phase, or whom
# it waits for — never because a count moved or time passed; one quiet line after five minutes
# with nothing new; the same log line twice in a row is written once and counted; and a wait for
# the turn is said once, in the verdict ("waited 14 min for the turn, behind !1597").
# The exit code is the verdict's class, and every line says whether the merge happened:
#   0 LANDED / GREEN   the awaited boxes applied it / the merge request's gate passed
#     MERGED           estate-lib's change is on its main and its copy, and no box runs it yet
#   1 RED              a real failure: a gate, a box that rolled it back, a feed that froze
#   2 REFUSED          a precondition is not met and the line names it. A branch behind main
#                      that shares a file with what main gained is one, and so is a branch the
#                      forge already holds: those rebases are the agent's to look at
#   3 HELD             not now: the estate is not in sync, or the boxes are in quiet hours
#   4 STALLED          a wait ran out and nothing can be said either way
#   5 STAGED           a box staged it: a reboot is owed (docs/runbook-reboot-round.md)
#   6 UNFINISHED       the run's own ceiling: nothing is wrong, run the same command again
#
# THE TURN. The forge merges only what sits on main's tip, so of two gates that run together the
# first to merge makes the other worthless. So landings take turns, one gate at a time (Daniel,
# [[merge-watch-takes-turns]]): a run opens no merge request — it pushes nothing, even — while
# another change is in flight, and holds the turn from then until main's gate for its own merge
# has finished; the boxes are awaited after it. In flight, as the forge shows it, which covers the
# other admin station, a hand merge and the press: another open merge request into main whose
# gate runs or is about to start; another green one that can merge, until CALM seconds have
# passed with no pipeline running and the estate in sync — a merge waits for the estate, so the
# 30 s count from there; and main's tip without a finished pipeline. A run's own merge request
# never counts against it, and a red main frees the turn, so the fix for it can have its gate.
# On this station the turn is also the kernel's: `flock` on merge-watch.turn.lock in
# $XDG_RUNTIME_DIR (/tmp/merge-watch-<uid>.turn.lock without it), freed when the run ends however
# it ends, so runs side by side cannot both see the forge free. A waiting run never holds it while it waits on the
# forge: a run cut off in its turn and run again is never locked out by one queued behind it.
# merge-watch.turn beside it is one line, the holder and its phase — a glance at who has the turn.
# The ceiling counts the wait for the turn and the boxes after it, and stops while the run holds
# the turn — save a forge that does not answer, so a run cannot hang inside its turn (Daniel).
# What is pushed is worked out before the wait, so a branch that cannot be moved is refused at
# once, and again after it when main moved meanwhile. Each repo takes turns within itself, and
# all of the above is the repo's own forge project: of two gates in one repo the first to merge
# makes the other worthless, and across the two repos none is (Daniel, [[merge-watch-estate-lib]]).
# estate-lib's lock is merge-watch.estate-lib.turn.lock, its label merge-watch.estate-lib.turn.
#
# ESTATE-LIB. The code the repos share lands the same way, run in a clone of estate-lib: the move
# onto main, the turn, the gate, the squash pinned to the pushed commit under its own message. No
# box reads estate-lib's main — a box takes a change when its own repo's pin moves (ADR-0096) — so
# it draws no board, waits for no estate and no quiet hours before the merge, and follows no
# `deploy` and no boxes after it; --all and --anyway mean nothing there and are refused. After the
# merge it follows estate-lib's main gate, then waits for the copy on msa2's GitLab, which nixci
# and forgebee read, to carry the commit. It ends on MERGED, never LANDED (Daniel): the line names
# what each repo of the forge's group pins — the commit, or how far behind — and says that repos
# off this forge are not read: msa2's GitLab answers no read without a login, and this holds none.
#
# WHICH BOXES. msa2 is always awaited. nas and kopia are awaited only when this commit gives
# them a different system than the one they run — and that is read off the gate, never worked
# out here. `nix flake check` names each box's system derivation in flake-check's log on every
# pipeline (flake.nix makes the three systems checks), so the commit's pipeline is compared with
# the pipeline of the commit the box runs: a few reads of the forge. --all awaits all three, and
# a box whose record could not be read is awaited. Before a merge the whole estate must be in
# sync whatever the scope (tools/estate-sync.sh): one change lands at a time, and a box that is
# still applying the previous one ignores the next poke (modules/deploy-poke.nix, deploy-pull.nix).
#
# WHAT IT PUSHES. The forge merges only what sits on main's tip, and nearly every change redraws
# the generated board on the task queue's page — so sessions that land side by side cost each
# other a rebase by hand and a second gate ([[parallel-landings]]). Before a branch's first push
# the tool therefore works out the commit to push:
#   * On main's tip, with the board the tasks tool draws for it: the branch's own commit.
#   * Behind main, sharing no path with what main gained: ONE commit on main's tip — main's tree
#     with the branch's changed paths laid over it, no merge logic — under the landing's
#     message, the branch's author kept. A rename is both its paths, a file where the other
#     side has a directory is a shared path, and the result is measured against both sides
#     before it is used.
#   * Behind main and sharing a path: REFUSED at once, each path named with the merge request
#     that brought main's side in.
#   * The board is drawn into whatever is pushed, by the tasks tool the pushed tree pins:
#     flake.lock's estate-lib rev, fetched with git and run with bash on a copy of docs/tasks.
#     The page is compared without its board block, so the board is never a shared path. Where
#     the board alone is off, it goes on top of the branch's commit as a commit of its own.
# The session's branch, index and worktree are never written (Daniel): what is made lives in
# git's object store and on the forge. So a later run knows the forge's commit by what it
# holds — main's tip plus the branch's change, the board aside — and a branch the forge already
# holds is never moved: when main moves under it, or the branch changes after a made commit
# was pushed, the way on is a force-push, and that is the agent's.
#
# NO NIX. This runs on the admin stations, and an evaluation freezes nixsurfer
# ([[merge-watch-no-eval]]): the tool starts no nix at all, and its self-test fails if it does.
# What it used to evaluate, the gate has evaluated already — the boxes' systems above, and the
# boxes' quiet hours, which are read as text where they are declared (modules/deploy-poke.nix)
# and held to what msa2, nas and kopia evaluate to by the self-test's flake check. The board is
# drawn the same way round: tools/tasks.sh finds the pinned tasks tool with nix, this fetches it.
#
# WHAT IT HOLDS TO. Each was paid for at least once; the stories are in the task's Log.
#   * The commit that counts is the one PUSHED, full length: the local branch's own or the one
#     made from it (above), never the checkout's HEAD and never a typed one. A verdict is taken
#     only from a pipeline of that commit, while the merge request's head still is that commit.
#   * A source that could not be read is unread, and unread is never a verdict. The forge can go
#     quiet for minutes; the hub restarts inside most landings.
#   * A pipeline is judged by its jobs: a job that really failed is red at once, a job that may
#     fail or that the runner lost is not, and a pipeline main has moved past is followed into
#     the one that buried it (the press's rules, hosts/msa2/update-press/update-press.py).
#   * `deploy` and the boxes are asked whether they CARRY the commit, never whether they equal
#     it: both move on.
#   * A box's red counts when it is newer than the merge and names this commit.
#   * No state of its own: every step asks the forge where things stand, so the same command
#     run again continues the landing and never merges twice. The turn's lock is the kernel's
#     and goes with the run; its label is read only for a waiting run's line, never as a fact.
#   * There is no way around the gate in here: no merge past a red pipeline, no push to
#     `deploy`, no force-push — and no merge logic: a change is moved onto main only where the
#     two share no path, and a board this tool did not draw is never pushed.
#
# CANNOT SEE: whether the change WORKS — `applied` is the box's word that it switched and passed
# its health check, nothing more; forgebee's reconcile, wallbee's fetch and msa2's GitLab (the
# verdict names them when the change touches what they read); the box repos. For the turn: a run
# on another station, or under another $XDG_RUNTIME_DIR, in the seconds between its read of the
# forge and its merge request's gate showing there; the other repo's merge requests, since each
# repo's turn is its own; and the press and a hand merge take no turn — this waits for them,
# never they for it.
#
# Test seams (the fixture sets them; a normal run sets none): MW_ORIGIN_URL, MW_LIB_ORIGIN_URL,
# MW_LIB_COPY_URL, HUB_API, MW_GATUS, MW_STATE_DIR, MW_HOUR_UTC, and the MW_*_S bounds below;
# XDG_RUNTIME_DIR places the turn's lock.
set -uo pipefail
export LC_ALL=C

self=${0##*/}
ROOT=$(cd "$(dirname "$0")/.." && pwd) || exit 2

HOST=${MW_HOST:-forge.manamesh.org}
PROJECT=${MW_PROJECT:-architecture/manamesh}
ORIGIN_URL=${MW_ORIGIN_URL:-https://$HOST/$PROJECT.git}
# estate-lib (ESTATE-LIB, above), and its read-only copy on msa2's GitLab (ADR-0096's amendment of 2026-10-28)
LIB_PROJECT=architecture/estate-lib
LIB_ORIGIN_URL=${MW_LIB_ORIGIN_URL:-https://$HOST/$LIB_PROJECT.git}
LIB_COPY_URL=${MW_LIB_COPY_URL:-https://gitlab.manamesh.org/$LIB_PROJECT.git}
HUB=${HUB_API:-https://hub.manamesh.org/api/host}
GATUS=${MW_GATUS:-https://status.manamesh.org/api/v1/endpoints}
KIND=manamesh                           # the repo this run lands: manamesh | estate-lib, from origin below
ENC=${PROJECT//\//%2F}

# Bounds, in seconds. A bound ends a WAIT; it is never how a failure is found.
POLL=${MW_POLL_S:-10}
# The run itself, counted outside its turn (THE TURN): 50 min, Daniel's call of 2026-11-14. It
# was 25, to stay under a harness watcher's 30 — but a background command there lived 31 min on
# nixmain the same day (21:14:26Z to 21:45:26Z), and the first run past that is the next reading.
CEILING=${MW_CEILING_S:-3000}
CALM=${MW_CALM_S:-30}                   # a green merge request keeps the turn: no pipeline running and the estate in sync this long
QUIET_LINE=${MW_QUIET_LINE_S:-300}      # one line after this long with nothing new
HEAD_BOUND=${MW_HEAD_BOUND_S:-120}      # the merge request shows the pushed commit as its head
NOPIPE_BOUND=${MW_NOPIPE_BOUND_S:-300}  # the forge has made a pipeline for the commit
RUNNER_BOUND=${MW_RUNNER_BOUND_S:-1800} # a job of that pipeline has started (the press's stall)
HOLD=${MW_HOLD_S:-300}                  # the estate comes into sync before the merge
MOVE_BOUND=${MW_MOVE_BOUND_S:-60}       # main's tip shows the merge
DEPLOY_BOUND=${MW_DEPLOY_BOUND_S:-180}  # a green gate moves `deploy`
COPY_BOUND=${MW_COPY_BOUND_S:-600}      # estate-lib's copy carries the merge (the press waits as long)
FROZEN=${MW_FROZEN_S:-180}              # the feed's own stamp moves
LATE=${MW_LATE_S:-300}                  # a box is late enough to ask what became of its poke
HOST_BOUND=${MW_HOST_BOUND_S:-2400}     # … and late enough that its half-hour timer had its turn
CREATE_PAUSE=${MW_CREATE_PAUSE_S:-2}    # between tries at opening a merge request
EXCERPT=8                               # lines of a failed job's own output in the verdict

PAGE=docs/tasks/README.md               # the task queue's page: its board block is generated, the rest is prose

PROGRESS=0 ALL=0 ANYWAY=0 TITLE="" DESC_FILE="" MSG_FILE="" opts=""
BRANCH="" P="" IID="" S="" MERGED_AT="" MERGE_SENT=0 note="" LOG=/dev/null
OWN="" BASE="" BEHIND=0 PAGE_FROM=mine WANT="" C="" PUSH_NOTE="" TOOL_REV="" TOOL_WHY=""
MAIN_TIP="" DEPLOY_TIP="" HTTP=000 PIPE="" PIPE_DONE="" FOLLOWED="" GATE_FROM=0
SCOPE_TAKEN=0 SKIP_NOTE="" QUIET_FROM="" QUIET_UNTIL="" QUIET_NOTE="" POKE="" DRV="" PIPE_OF=""
DETAIL="" DARK=0 SPENT=0 MARK=0 NOTE_SINCE=0 LAST_LINE=0 LAST_LOGGED="" REPEATS=0 REPEAT_AT=""
TURN_FD="" TURN_LOCK="" TURN_LABEL="" TURN_HELD=0 TURN_T0=0 TURN_WAITED="" WAIT_T0=0 WAITED_FOR=()
INFLIGHT="" CALM_SINCE=0 TIP_SEEN="" TIP_SEEN_AT=0 PLANNED_ON="" remote=""
AWAIT=(msa2)

usage() {
    cat >&2 <<EOF
usage: $self mr    <branch> --title TITLE [--description FILE]
       $self land  <branch> [--title TITLE] [--description FILE] [--message FILE] [--all] [--anyway]
       $self watch <full sha> [--all]
       $self --self-test
common: [--ceiling SECONDS] [--progress]
EOF
}
bad_args() { # an argument this does not understand is a refusal, never something to drop
    echo "REFUSED: $1 — nothing was done"
    usage
    exit 2
}

verb=${1-}
[ $# -eq 0 ] || shift
case $verb in
    --self-test)
        [ $# -eq 0 ] || bad_args "--self-test takes no argument, not: $*"
        exec bash "$ROOT/ci/merge-watch-fixture/run.sh" "$ROOT"
        ;;
    mr | land | watch) ;;
    "") bad_args "no command" ;;
    *) bad_args "unknown command '$verb'" ;;
esac
[ $# -gt 0 ] || bad_args "'$verb' needs $(if [ "$verb" = watch ]; then echo 'a full sha'; else echo 'a branch'; fi)"
target=$1
shift
while [ $# -gt 0 ]; do
    case $1 in
        --title | --description | --message | --ceiling)
            [ $# -ge 2 ] || bad_args "$1 needs a value"
            case $1 in
                --title) TITLE=$2 ;;
                --description) DESC_FILE=$2 ;;
                --message) MSG_FILE=$2 ;;
                --ceiling) CEILING=$2 ;;
            esac
            opts="$opts $1"
            shift 2
            ;;
        --all) ALL=1 opts="$opts $1" && shift ;;
        --anyway) ANYWAY=1 opts="$opts $1" && shift ;;
        --progress) PROGRESS=1 && shift ;;
        *) bad_args "unknown argument '$1'" ;;
    esac
done
# shellcheck disable=SC2086 # the word-splitting is the point: a list of option names
for o in $opts; do
    case "$verb:$o" in
        mr:--title | mr:--description | *:--ceiling | land:* | watch:--all) ;;
        *) bad_args "'$verb' does not take $o" ;;
    esac
done
case $CEILING in '' | *[!0-9]*) bad_args "--ceiling is whole seconds, not '$CEILING'" ;; esac
if [ "$verb" = watch ]; then
    case $target in
        *[!0-9a-f]*) bad_args "'$target' is not a sha" ;;
        ????????????????????????????????????????) ;;
        *) bad_args "watch takes the full 40-character sha, not '$target' — a shortened one is never expanded here" ;;
    esac
else
    BRANCH=$target
    case $BRANCH in main | deploy) bad_args "'$BRANCH' is not a branch to land" ;; esac
    git -C "$ROOT" check-ref-format --branch "$BRANCH" >/dev/null 2>&1 || bad_args "'$BRANCH' is not a branch name"
fi
for t in git glab jq curl timeout flock; do
    command -v "$t" >/dev/null 2>&1 || bad_args "$t is not on PATH"
done
if [ -n "$DESC_FILE" ]; then
    [ -r "$DESC_FILE" ] || bad_args "--description: cannot read '$DESC_FILE'"
    DESC_FILE=$(realpath "$DESC_FILE")
fi
if [ -n "$MSG_FILE" ]; then
    [ -s "$MSG_FILE" ] || bad_args "--message: '$MSG_FILE' is missing or empty"
    MSG_FILE=$(realpath "$MSG_FILE")
fi
if [ "$(jq -rn --arg t "$TITLE" '$t | length')" -gt 255 ]; then
    bad_args "--title is longer than the 255 characters the forge takes"
fi

# The repo it lands is the one it is run in — estate-lib's clone runs this tool from a manamesh
# checkout — and outside any clone the checkout it lives in. ROOT stays that checkout, for what
# the tool reads of manamesh itself (estate-sync.sh).
REPO=$(git rev-parse --show-toplevel 2>/dev/null) || REPO=""
[ -n "$REPO" ] || REPO=$ROOT
cd "$REPO" || exit 2
origin=$(git remote get-url origin 2>/dev/null) || origin=""
case ${origin%.git} in
    "${ORIGIN_URL%.git}") ;;
    "${LIB_ORIGIN_URL%.git}") KIND=estate-lib PROJECT=$LIB_PROJECT ENC=${LIB_PROJECT//\//%2F} ;;
    *) KIND="" ;; # refused below, once the run can say so
esac
if [ "$KIND" = estate-lib ]; then
    [ "$ALL$ANYWAY" = 00 ] || bad_args "--all and --anyway are about manamesh's boxes, and estate-lib's landing awaits none"
    PAGE="" # estate-lib keeps no board
fi
STATE=${MW_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/merge-watch}
RUN=$STATE/$(date -u +%Y%m%dT%H%M%SZ)-$verb-$(printf '%s' "$target" | tr -c 'A-Za-z0-9._-' '_' | cut -c1-48)
mkdir -p "$RUN" 2>/dev/null || bad_args "cannot write under $STATE"
LOG=$RUN/log
find "$STATE" -mindepth 1 -maxdepth 1 -type d -mtime +14 -exec rm -rf {} + 2>/dev/null
START=$(date +%s)
MARK=$START

# ------------------------------------------------------------------ saying things

log() { # a line in the run's log; the same line again is counted, and said once when another comes
    local now
    now=$(date -u +%FT%TZ)
    if [ "$*" = "$LAST_LOGGED" ]; then
        REPEATS=$((REPEATS + 1)) REPEAT_AT=$now
        return 0
    fi
    if [ "$REPEATS" != 0 ]; then
        printf '%s … the line above, %s more time(s)\n' "$REPEAT_AT" "$REPEATS" >>"$LOG"
        REPEATS=0
    fi
    LAST_LOGGED=$*
    printf '%s %s\n' "$now" "$*" >>"$LOG"
}
say() { # a step: always in the log, on stderr only when asked
    log "$*"
    LAST_LINE=$(date +%s)
    if [ "$PROGRESS" = 1 ]; then printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*" >&2; fi
}
waiting() { # waiting <what> [<detail>] — said when what the run waits on changes in kind, never
    # because a count moved or time passed; the detail is kept for the ceiling's line and the quiet one
    DARK=0 DETAIL=${2-}
    if [ "$1" != "$note" ]; then
        note=$1 NOTE_SINCE=$(date +%s)
        say "… $1"
    fi
}
unanswered() { # unanswered <what> — the forge did not answer: the one wait the ceiling counts inside the turn
    waiting "the forge is not answering ($1)"
    DARK=1
}
dur() { # a span of seconds, as one says it
    if [ "$1" -lt 120 ]; then echo "$1 s"; else echo "$(($1 / 60)) min"; fi
}
list() { # its arguments, comma-separated
    local out="" x
    for x in "$@"; do out+="${out:+, }$x"; done
    printf '%s' "$out"
}
merged_note() {
    if [ -n "$S" ]; then
        echo "merged as ${S:0:8}"
    elif [ "$MERGE_SENT" = 1 ]; then
        echo "the merge was sent and whether it happened is unread"
    else
        echo "nothing merged"
    fi
}
waited_note() { # what the run waited for its turn, once it waited behind someone
    local s
    [ "${#WAITED_FOR[@]}" -gt 0 ] || return 0
    s=${TURN_WAITED:-$(($(date +%s) - WAIT_T0))}
    echo "waited $(dur "$s") for the turn, behind $(list "${WAITED_FOR[@]}")"
}
verdict() { # verdict <exit code> <the line> [evidence…] — evidence first, the verdict LAST
    local rc=$1 line=$2 e l w
    shift 2
    # the wait for the turn is said once, in the verdict (Daniel's fourth point)
    w=$(waited_note)
    if [ -n "$w" ] && [[ $line != *"for the turn"* ]]; then line="$line; $w"; fi
    for e in "$@"; do
        [ -n "$e" ] || continue
        while IFS= read -r l; do
            printf '  %s\n' "$l"
            log "  $l"
        done <<<"$e"
    done
    turn_release "the run ended, exit $rc"
    [ "$rc" = 0 ] || line="$line (log: $LOG)"
    log "exit $rc: $line"
    printf '%s\n' "$line"
    exit "$rc"
}
nap() { # between two reads: the run's ceiling is counted here and nowhere else, and the quiet line said
    local now dt
    now=$(date +%s)
    dt=$((now - MARK)) MARK=$now
    # The ceiling counts the wait for the turn and the boxes after it, and stops while the run
    # holds the turn — save a forge that does not answer, so a run cannot hang inside its turn.
    if [ "$TURN_HELD" != 1 ] || [ "$DARK" = 1 ]; then SPENT=$((SPENT + dt)); fi
    if [ "$SPENT" -ge "$CEILING" ]; then
        verdict 6 "UNFINISHED: ${note:-still working}${DETAIL:+ ($DETAIL)} — $(merged_note); the run's ${CEILING}s are up, run the same command again"
    fi
    if [ -n "$note" ] && [ $((now - LAST_LINE)) -ge "$QUIET_LINE" ]; then
        say "… still: ${note}${DETAIL:+ ($DETAIL)}, for $(dur $((now - NOTE_SINCE)))"
    fi
    sleep "$POLL"
}
epoch() { # an ISO time as seconds (the forge writes both …Z and +00:00); fails when it is not one
    [ -n "${1-}" ] || return 1
    date -u -d "$1" +%s 2>/dev/null
}
uri() { jq -rn --arg s "$1" '$s | @uri'; }

# ------------------------------------------------------------------ reading the forge

# api <out> <glab api arguments…> — 0: answered, JSON in <out>. 4: answered with a 4xx ($HTTP,
# its body in <out>). 1: UNREAD — no answer, a 5xx, or something that is not JSON.
api() {
    local out=$1 rc
    shift
    glab api --hostname "$HOST" "$@" >"$out" 2>"$RUN/api.err"
    rc=$?
    HTTP=$(sed -n 's/.*(HTTP \([0-9][0-9][0-9]\)).*/\1/p' "$RUN/api.err" | tail -n 1)
    if [ "$rc" = 0 ]; then
        if jq -e 'type' "$out" >/dev/null 2>&1; then
            HTTP=200
            return 0
        fi
        HTTP=000
        log "forge unread: an answer that is not JSON ($*)"
        return 1
    fi
    case ${HTTP:=000} in
        4[0-9][0-9]) return 4 ;;
    esac
    log "forge unread (HTTP $HTTP): $(tr '\n' ' ' <"$RUN/api.err" | cut -c1-160) ($*)"
    return 1
}
read_forge() { # read_forge <what, for the waiting line> <out> <api arguments…> — until it answers: 0 or 4
    local what=$1 rc
    shift
    while :; do
        api "$@"
        rc=$?
        [ "$rc" = 1 ] || return "$rc"
        unanswered "$what"
        nap
    done
}
must_read() { # the same, for a call whose 4xx is nobody's plan
    read_forge "$@" || verdict 2 "REFUSED: the forge answered HTTP $HTTP for $1: $(jq -c '.message? // .' "$2" 2>/dev/null | cut -c1-160) — is glab logged in to $HOST? $(merged_note)"
}
mr_read() { api "$RUN/mr.json" "projects/$ENC/merge_requests/$IID"; }
mr() { jq -r "$1" "$RUN/mr.json"; } # a field of the merge request as last read

tips() { # the forge's main and deploy tips, full length; 1 = unread. estate-lib has no deploy.
    local refs
    refs=$(timeout 30 git ls-remote origin refs/heads/main refs/heads/deploy 2>>"$LOG") || return 1
    MAIN_TIP=$(awk '$2 == "refs/heads/main" { print $1 }' <<<"$refs")
    DEPLOY_TIP=$(awk '$2 == "refs/heads/deploy" { print $1 }' <<<"$refs")
    [ -n "$MAIN_TIP" ] && { [ -n "$DEPLOY_TIP" ] || [ "$KIND" = estate-lib ]; }
}
need_tips() { until tips; do unanswered "the forge's tips" && nap; done; }
branch_tip() { # the forge's tip of $BRANCH, nothing when it has no such branch; 1 = unread
    local refs
    refs=$(timeout 30 git ls-remote origin "refs/heads/$BRANCH" 2>>"$LOG") || return 1
    printf '%s' "${refs%%[[:space:]]*}"
}

declare -A CARRIES=()
carries() { # carries <commit> — does it contain $S? 0 yes, 1 no, 2 unread
    local rev=$1 id
    [ "$rev" != "$S" ] || return 0
    case ${CARRIES[$rev]-} in yes) return 0 ;; no) return 1 ;; esac
    api "$RUN/base.json" "projects/$ENC/repository/merge_base?refs%5B%5D=$S&refs%5B%5D=$rev" || return 2
    id=$(jq -r '.id // "none"' "$RUN/base.json")
    if [ "$id" = "$S" ]; then
        CARRIES[$rev]=yes
        return 0
    fi
    CARRIES[$rev]=no
    return 1
}
has() { # carries, with unread read as "not yet"
    if carries "$1"; then return 0; fi
    return 1
}

trace_clean() { # trace_clean <trace file> — a job's log as the job wrote it: the runner's stamps and colours left out
    sed -e 's/\r//g' -e 's/\x1b\[[0-9;]*[A-Za-z]//g' "$1" \
        | sed -E 's/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z [0-9a-f]{2}[OE][ +]//'
}
excerpt() { # excerpt <trace file> — the last lines the job's own script wrote, the runner's preamble left out
    local clean
    clean=$(trace_clean "$1" \
        | grep -vE '^(Executing "step_script" stage|Using (default image|effective pull policy|docker image))')
    {
        awk '/section_start:[0-9]+:step_script/ { on = 1; next } /section_end:[0-9]+:step_script/ { on = 0 } on' <<<"$clean" \
            | grep -v '^[[:space:]]*$' || grep -v '^[[:space:]]*$' <<<"$clean"
    } | tail -n "$EXCERPT" | cut -c1-200
}

gate_red() { # gate_red <mr|main> <pipeline> <its state> <failed jobs> — the evidence, then the verdict
    local kind=$1 id=$2 state=$3 names=$4 ev=() jid jname reason f n=0 where
    while IFS=$'\t' read -r jid jname reason; do
        [ -n "$jid" ] || continue
        n=$((n + 1))
        [ "$n" -le 3 ] || break
        f=$RUN/job-$jname.trace
        if glab api --hostname "$HOST" "projects/$ENC/jobs/$jid/trace" >"$f" 2>>"$LOG"; then
            ev+=("$jname ($reason), its trace: $f")
            [ "$n" != 1 ] || ev+=("$(excerpt "$f" | sed 's/^/  /')")
        else
            ev+=("$jname ($reason), its trace could not be read")
        fi
    done < <(jq -r '.[] | select(.status == "failed" and (.allow_failure | not))
                    | [.id, .name, (.failure_reason // "failed")] | @tsv' "$RUN/jobs.json")
    if [ "$(jq 'length' "$RUN/jobs.json")" = 0 ]; then
        ev+=("the pipeline has no jobs: the CI config did not load (yaml_errors: $(jq -r '.yaml_errors // "none given"' "$RUN/pipe.json"))")
    fi
    if [ "$kind" = mr ]; then
        verdict 1 "RED: the merge request's gate — !$IID pipeline $id is $state${names:+ at $names}; $(merged_note)" "${ev[@]}"
    fi
    where="pipeline $id"
    [ -z "$FOLLOWED" ] || where="pipeline $id, for ${FOLLOWED:0:8} which landed on top"
    if [ "$KIND" = estate-lib ]; then
        verdict 1 "RED: estate-lib's main gate — $where is $state${names:+ at $names}; $(merged_note), and no repo should pin it until main is green" "${ev[@]}"
    fi
    verdict 1 "RED: main's gate — $where is $state${names:+ at $names}; $(merged_note), and deploys are paused until main is green" "${ev[@]}"
}

# gate <mr|main> <sha> — one read of the gate for <sha>: 0 green, 1 not yet. A red does not return.
gate() {
    local kind=$1 sha=$2 id="" status top top_sha names started created age
    FOLLOWED=""
    if [ "$kind" = mr ]; then
        api "$RUN/pipes.json" "projects/$ENC/merge_requests/$IID/pipelines?per_page=50" \
            || { unanswered "the merge request's pipelines" && return 1; }
        id=$(jq -r --arg s "$sha" '[.[] | select(.sha == $s)][0].id // empty' "$RUN/pipes.json")
    else
        # push pipelines only: main also carries pipelines that someone started by hand
        api "$RUN/pipes.json" "projects/$ENC/pipelines?ref=main&sha=$sha&source=push&per_page=5" \
            || { unanswered "main's pipelines" && return 1; }
        id=$(jq -r '.[0].id // empty' "$RUN/pipes.json")
        status=$(jq -r '.[0].status // empty' "$RUN/pipes.json")
        # Main moved on top: the newer pipeline carries this commit too, and the one it buried
        # may read canceled or failed. Only a pipeline of a commit that carries ours is followed.
        if [ "$status" != success ] && api "$RUN/top.json" "projects/$ENC/pipelines?ref=main&source=push&per_page=1"; then
            top=$(jq -r '.[0].id // empty' "$RUN/top.json")
            top_sha=$(jq -r '.[0].sha // empty' "$RUN/top.json")
            if [ -n "$top" ] && [ "$top" != "$id" ] && [ "$top_sha" != "$sha" ] && has "$top_sha"; then
                id=$top FOLLOWED=$top_sha
                log "main moved on top of ${sha:0:8}: following pipeline $top for ${top_sha:0:8}"
            fi
        fi
    fi
    if [ -z "$id" ]; then
        age=$(($(date +%s) - GATE_FROM))
        [ "$age" -lt "$NOPIPE_BOUND" ] \
            || verdict 4 "STALLED: the forge has made no pipeline for ${sha:0:8} in ${age}s — $(merged_note)"
        waiting "no pipeline for ${sha:0:8} yet"
        return 1
    fi
    api "$RUN/pipe.json" "projects/$ENC/pipelines/$id" \
        || { unanswered "pipeline $id" && return 1; }
    api "$RUN/jobs.json" "projects/$ENC/pipelines/$id/jobs?per_page=100" \
        || { unanswered "pipeline $id's jobs" && return 1; }
    status=$(jq -r '.status // "unread"' "$RUN/pipe.json")
    PIPE=$id
    # a job the runner lost is retried once by the gate itself (ci/forge-gate.yml), so it is no verdict
    names=$(jq -r '[.[] | select(.status == "failed" and (.allow_failure | not)
                             and .failure_reason != "runner_system_failure") | .name] | join(", ")' "$RUN/jobs.json")
    case $status in
        success)
            PIPE_DONE=$(jq -r '.finished_at // .updated_at // empty' "$RUN/pipe.json")
            return 0
            ;;
        failed | canceled | skipped) gate_red "$kind" "$id" "$status" "$names" ;;
        manual) gate_red "$kind" "$id" "waiting for a manual action" "" ;;
        created | waiting_for_resource | preparing | pending | running | canceling | scheduled)
            [ -z "$names" ] || gate_red "$kind" "$id" "still $status, and already failed" "$names"
            started=$(jq '[.[] | select(.started_at != null)] | length' "$RUN/jobs.json")
            created=$(epoch "$(jq -r '.created_at // empty' "$RUN/pipe.json")") || created=""
            if [ "$started" = 0 ] && [ -n "$created" ] && [ $(($(date +%s) - created)) -ge "$RUNNER_BOUND" ]; then
                verdict 4 "STALLED: no job of pipeline $id has started in $((($(date +%s) - created) / 60)) min — is the gate's runner (nixci) up? $(merged_note)"
            fi
            # the pipeline is the line; its job counts are only the ceiling's and the quiet line's
            waiting "$(if [ "$kind" = mr ]; then echo "!$IID's gate"; else echo "main's gate"; fi): pipeline $id for ${sha:0:8}" "$(jq -r '
                "\([.[] | select(.status == "running")] | length) running, \([.[] | select(.status == "success")] | length) passed, \(length) jobs"' "$RUN/jobs.json")"
            return 1
            ;;
        *) gate_red "$kind" "$id" "in a state this tool does not know ('$status')" "" ;;
    esac
}

# ------------------------------------------------------------------ reading the boxes

feed_read() { # feed_read <file> — 0: <file> holds the hub's feed. 1: unread (down, empty, or not the feed)
    curl -fsS --max-time 15 -o "$1" "$HUB" 2>>"$LOG" || return 1
    jq -e 'type == "object" and (.collected_at | type == "string")' "$1" >/dev/null 2>&1
}
# host_row <box> <feed file> — R_APPLIED R_STAGED R_QUAR, each a full sha or the word null.
# 1 when the feed has no live row for the box: that is unread, never "nothing applied".
host_row() {
    local v
    mapfile -t v < <(jq -r --arg h "$1" '
        (if $h == "msa2" then .deploy else (.fleet // {})[$h] end) as $d
        | (if ($d | type) != "object" then "absent"
           elif $h != "msa2" and $d.live != true then "dark"
           else "live" end),
          ($d.applied? // "null"), ($d.staged? // "null"), ($d.quarantined? // "null")' "$2" 2>>"$LOG")
    [ "${#v[@]}" = 4 ] && [ "${v[0]}" = live ] || return 1
    R_APPLIED=${v[1]} R_STAGED=${v[2]} R_QUAR=${v[3]}
}
# gatus_red <box> — the error text when the box pushed a FAILED deploy verdict that is newer than
# the merge and names the awaited commit; nothing otherwise, an unread row included. A green one
# proves nothing: it carries no commit and is pushed for the old tip too.
gatus_red() {
    local a=${S:0:8} b=${DEPLOY_TIP:0:8}
    curl -fsS --max-time 15 -o "$RUN/gatus-$1.json" "$GATUS/deploy_$1/statuses?page=1&pageSize=5" 2>>"$LOG" || return 0
    jq -r --argjson since "$T_MERGE" --arg a "$a" --arg b "${b:-$a}" '
        (.results // []) | last | select(. != null and .success == false)
        | select((.timestamp | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601) > $since)
        | ((.errors // []) | join("; ")) | select(contains($a) or contains($b))' "$RUN/gatus-$1.json" 2>>"$LOG"
}
poke_note() { # what became of the forge's poke for this fast-forward, read off its delivery log
    local hook line
    api "$RUN/hooks.json" "projects/$ENC/hooks?per_page=50" || { echo "its poke's delivery could not be read" && return; }
    hook=$(jq -r '[.[] | select(.push_events_branch_filter == "deploy")][0].id // empty' "$RUN/hooks.json")
    [ -n "$hook" ] || { echo "the forge has no deploy poke" && return; }
    api "$RUN/poke.json" "projects/$ENC/hooks/$hook/events?per_page=20" || { echo "its poke's delivery could not be read" && return; }
    line=$(jq -r --argjson since "$T_MERGE" '
        [.[] | select((.created_at | sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601) >= $since)] | last
        | if . == null then "none" else "\(.response_status) \(.created_at[11:19])Z" end' "$RUN/poke.json" 2>>"$LOG")
    case $line in
        200\ *) echo "the forge's poke was delivered at ${line#* }" ;;
        none | "") echo "the forge sent no poke for it — the boxes' half-hour timer applies it" ;;
        *) echo "the forge's poke got HTTP ${line%% *} at ${line#* } — the boxes' half-hour timer applies it" ;;
    esac
}

# ------------------------------------------------------------------ which boxes

# The gate has evaluated already what this used to evaluate on the station. flake-check's log
# holds, for every check of the flake, `checking derivation checks.x86_64-linux.<name>...` and
# then `derivation evaluated to <path>` — and the three boxes' systems are checks (flake.nix).
# gate_systems <pipeline> leaves `<box> <path>` lines in $RUN/scope/systems-<pipeline>; a job or
# a log it could not read leaves that file empty. The file is the memory: one asking a pipeline.
gate_systems() {
    local id=$1 jid out=$RUN/scope/systems-$1
    [ ! -e "$out" ] || return 0
    : >"$out"
    api "$RUN/scope/jobs-$id.json" "projects/$ENC/pipelines/$id/jobs?per_page=100" || return 0
    jid=$(jq -r '[.[] | select(.name == "flake-check" and .status == "success")][0].id // empty' "$RUN/scope/jobs-$id.json")
    [ -n "$jid" ] || return 0
    glab api --hostname "$HOST" "projects/$ENC/jobs/$jid/trace" >"$RUN/scope/trace-$id" 2>>"$LOG" || return 0
    # nix may put an evaluation warning between the two lines; the next `checking` ends the wait
    trace_clean "$RUN/scope/trace-$id" | awk '
        /^checking / { box = "" }
        /^checking derivation checks\.x86_64-linux\.[a-z0-9]+\.\.\.$/ {
            box = $3
            sub(/^checks\.x86_64-linux\./, "", box)
            sub(/\.\.\.$/, "", box)
        }
        box != "" && /^derivation evaluated to \/nix\/store\// {
            print box, $4
            box = ""
        }' >"$out"
}
declare -A MAIN_PIPE=()
main_pipe_of() { # main_pipe_of <commit> — $PIPE_OF: main's push pipeline for it. 1: the forge has none, or is unread
    PIPE_OF=${MAIN_PIPE[$1]-}
    [ -z "$PIPE_OF" ] || return 0
    api "$RUN/scope/pipe-$1.json" "projects/$ENC/pipelines?ref=main&sha=$1&source=push&per_page=1" || return 1
    PIPE_OF=$(jq -r '.[0].id // empty' "$RUN/scope/pipe-$1.json")
    [ -n "$PIPE_OF" ] || return 1
    MAIN_PIPE[$1]=$PIPE_OF
}
# system_at <box> <commit> [<its pipeline>] — $DRV: the box's system derivation as the gate
# evaluated it at that commit, empty when unread. Without a pipeline it is main's for the commit.
# A path that is not a system of that box is unread too: this compares systems and nothing else.
system_at() {
    local h=$1 id=${3-}
    DRV=""
    if [ -z "$id" ]; then
        main_pipe_of "$2" || return 0
        id=$PIPE_OF
    fi
    gate_systems "$id"
    DRV=$(awk -v h="$h" '$1 == h { print $2; exit }' "$RUN/scope/systems-$id")
    case $DRV in /nix/store/*-nixos-system-"$h"-*.drv) ;; *) DRV="" ;; esac
}
scope_take() { # scope_take <commit> [<its pipeline>] — who is awaited, who is not and why
    local head=$1 hp=${2-} h i base a b why f=$RUN/scope/feed.json skipped=() unproven=() ubox=() uwhy=()
    [ "$SCOPE_TAKEN" = 0 ] || return 0
    SCOPE_TAKEN=1
    mkdir -p "$RUN/scope"
    if [ "$ALL" = 1 ]; then
        AWAIT+=(nas kopia)
        say "awaited: ${AWAIT[*]}"
        return 0
    fi
    for i in 1 2 3; do
        if feed_read "$f"; then break; fi
        [ "$i" = 3 ] || sleep "$POLL"
    done
    for h in nas kopia; do
        # what the box will otherwise run: the commit it staged, else the one it applied
        base=$(jq -r --arg h "$h" '(.fleet // {})[$h] | (.staged // .applied) // "unread"' "$f" 2>/dev/null) || base=unread
        why="" a="" b=""
        if [ "${#base}" != 40 ]; then
            why="the running commit is unread"
        elif [ "$base" != "$head" ]; then
            system_at "$h" "$head" "$hp"
            b=$DRV
            if [ -z "$b" ]; then
                why="the gate's record of ${head:0:8} is unread"
            else
                system_at "$h" "$base"
                a=$DRV
                if [ -z "$a" ]; then
                    why="the gate's record of ${base:0:8} is unread"
                elif [ "$a" != "$b" ]; then
                    why=changed
                fi
            fi
            log "scope: $h runs ${base:0:8}; the gate's record gives it ${b:-nothing} at ${head:0:8}${b:+ and ${a:-nothing} at ${base:0:8}}"
        fi
        if [ -z "$why" ]; then
            skipped+=("$h")
            continue
        fi
        AWAIT+=("$h")
        [ "$why" = changed ] || ubox+=("$h") uwhy+=("$why")
        log "scope: $h awaited ($why)"
    done
    # one reason for both boxes is said once
    if [ ${#ubox[@]} = 2 ] && [ "${uwhy[0]}" = "${uwhy[1]}" ]; then
        unproven=("$(list "${ubox[@]}") awaited: ${uwhy[0]}")
    else
        for i in "${!ubox[@]}"; do unproven+=("${ubox[$i]} awaited: ${uwhy[$i]}"); done
    fi
    [ ${#skipped[@]} = 0 ] || SKIP_NOTE="$(list "${skipped[@]}") not awaited: this change does not alter their system"
    [ ${#unproven[@]} = 0 ] || SKIP_NOTE="${SKIP_NOTE:+$SKIP_NOTE; }$(list "${unproven[@]}")"
    say "awaited: ${AWAIT[*]}${SKIP_NOTE:+ ($SKIP_NOTE)}"
}
# The boxes' quiet hours, read where they are declared: the two option defaults in
# modules/deploy-poke.nix at <commit>, as text. Nothing is evaluated here. The gate holds this
# reading to what msa2, nas and kopia evaluate to (flake.nix, merge-watch-selftest), so a default
# one box overrides, or a module this can no longer read, is red there. 1 = unread.
quiet_read() {
    local src o v
    QUIET_FROM="" QUIET_UNTIL=""
    src=$(git show "$1:modules/deploy-poke.nix" 2>>"$LOG") || return 1
    for o in quietFromHourUtc quietUntilHourUtc; do
        v=$(awk -v o="$o" '
            $1 == o && $2 == "=" && $3 == "lib.mkOption" { on = 1; next }
            on && $1 == "};" { exit }
            on && $1 == "default" && $2 == "=" && $3 ~ /^[0-9]+;$/ { print $3 + 0; exit }' <<<"$src")
        [ -n "$v" ] || return 1
        if [ "$o" = quietFromHourUtc ]; then QUIET_FROM=$v; else QUIET_UNTIL=$v; fi
    done
}
unwatched() { # consumers of this commit that no box's `applied` speaks for
    local files out=()
    files=$(git diff --name-only "$S^" "$S" 2>/dev/null) || { echo "unknown: the commit's files could not be read here" && return; }
    # forgebee, the applier, plans these from its own checkout of `deploy` on its 30-minute reconcile
    # (ADR-0022, since 2026-11-11; watchpi until then)
    ! grep -qE '^(netbird/|dns/|secrets/(netbird-token|cloudflare-tofu)\.yaml$)' <<<"$files" \
        || out+=("forgebee's reconcile, every 30 min")
    # wallbee fetches `deploy` every 30 minutes and Gatus's pod reads these out of that clone (ADR-0076,
    # since 2026-11-12; watchpi's checkout until then)
    ! grep -qE '^(control/watchpi/|secrets/(netbird-token|monitoring|gatus-push)\.yaml$)' <<<"$files" \
        || out+=("wallbee's fetch, which Gatus reads, every 30 min")
    # msa2's GitLab mirrors main at the merge and runs these from there (.gitlab-ci.yml, ADR-0025)
    ! grep -qE '^(\.gitlab-ci\.yml$|ci/(recording-[a-z]+|diagnostics)\.yml$|sites/landing/)' <<<"$files" \
        || out+=("msa2's GitLab, which took its CI files at the merge")
    list "${out[@]}"
}

# ------------------------------------------------------------------ what gets pushed
#
# Everything here works in git's object store and on a scratch index under $RUN. The session's
# worktree, its index and its branch are read and never written (Daniel, [[parallel-landings]]).

ig() { GIT_INDEX_FILE=$RUN/push/index git "$@"; } # git, on the scratch index

# page_sans_board <tree-ish> — the queue's page there with the lines of its board block left out,
# as a blob id; `none` when it holds no such page. 1 = unread.
page_sans_board() {
    local line
    line=$(git ls-tree "$1" -- "$PAGE" 2>>"$LOG") || return 1
    if [ -z "$line" ]; then
        echo none
        return 0
    fi
    git cat-file blob "$1:$PAGE" 2>>"$LOG" \
        | awk '/^<!-- BOARD:BEGIN/ { print; skip = 1; next } /^<!-- BOARD:END -->$/ { skip = 0 } !skip' \
        | git hash-object --stdin 2>>"$LOG"
}
same_but_board() { # same_but_board <tree-ish> <tree-ish> — the same files in both, the page's board block aside?
    local differ a b
    differ=$(git -c core.quotePath=false diff-tree -r --no-renames --name-only "$1" "$2" 2>>"$LOG") || return 1
    case $differ in
        "") return 0 ;;
        "$PAGE") a=$(page_sans_board "$1") && b=$(page_sans_board "$2") && [ "$a" = "$b" ] ;;
        *) return 1 ;;
    esac
}

# shared <base> <mine> <theirs> — the paths both sides changed since <base>, one a line, in
# $RUN/push/shared; what each side changed is left beside it (mine, theirs). A rename is both its
# paths, and a file on one side where the other has a directory is that file's path. The queue's
# page is no shared path when one side changed nothing of it but the board block, which is drawn
# and never merged: $PAGE_FROM then says whose page stands (mine | theirs). 1 = unread.
shared() {
    local base=$1 mine=$2 theirs=$3 d=$RUN/push b o m
    PAGE_FROM=mine
    git -c core.quotePath=false diff-tree -r --no-renames --name-only "$base" "$mine" 2>>"$LOG" | sort >"$d/mine" || return 1
    git -c core.quotePath=false diff-tree -r --no-renames --name-only "$base" "$theirs" 2>>"$LOG" | sort >"$d/theirs" || return 1
    {
        comm -12 "$d/mine" "$d/theirs"
        awk 'FNR == NR { a[$0] = 1; next } { b[$0] = 1 }
             function above(p, other,    n, s, i, pre) {
                 n = split(p, s, "/")
                 pre = ""
                 for (i = 1; i < n; i++) {
                     pre = pre (i > 1 ? "/" : "") s[i]
                     if (pre in other) print pre
                 }
             }
             END { for (p in a) above(p, b); for (p in b) above(p, a) }' "$d/mine" "$d/theirs"
    } | sort -u >"$d/shared" || return 1
    if [ -n "$PAGE" ] && grep -qxF -- "$PAGE" "$d/shared"; then
        b=$(page_sans_board "$base") && o=$(page_sans_board "$mine") && m=$(page_sans_board "$theirs") || return 1
        if [ "$o" = "$b" ]; then
            PAGE_FROM=theirs
        elif [ "$m" != "$b" ]; then
            return 0 # both changed it outside the board: it stays a shared path
        fi
        grep -vxF -- "$PAGE" "$d/shared" >"$d/shared.rest"
        mv "$d/shared.rest" "$d/shared"
    fi
    return 0
}

# lay <onto> <base> <mine> — the scratch index becomes <onto>'s tree with the paths <mine> changed
# since <base> laid over it: no merge logic, a path is one side's or the other's, whole. That is
# only right for two sides that share no path, so the result is measured from both of them: it
# must differ from <onto> in exactly the paths <mine> changed, and from <mine> in exactly the
# paths <onto> gained — the queue's page aside, which has its own rule and is drawn again.
# 1 = it did not come out so, or git could not do it.
lay() {
    local onto=$1 base=$2 mine=$3 d=$RUN/push meta path mode blob tree side
    rm -f "$d/index"
    ig read-tree "$onto" 2>>"$LOG" || return 1
    git diff-tree -r --no-renames --raw -z "$base" "$mine" 2>>"$LOG" \
        | while IFS= read -r -d '' meta && IFS= read -r -d '' path; do
            read -r _ mode _ blob _ <<<"$meta"
            if [ "$path" = "$PAGE" ] && [ "$PAGE_FROM" = theirs ]; then continue; fi
            printf '%s %s\t%s\0' "$mode" "$blob" "$path"
        done | ig update-index -z --index-info 2>>"$LOG" || return 1
    tree=$(ig write-tree 2>>"$LOG") || return 1
    for side in "$mine $onto" "$onto $mine"; do
        # what <side's first> changed since <base> is what the result must differ in from <side's second>
        git -c core.quotePath=false diff-tree -r --no-renames --name-only "$base" "${side% *}" 2>>"$LOG" | grep -vxF -- "$PAGE" | sort >"$d/laid.want"
        git -c core.quotePath=false diff-tree -r --no-renames --name-only "${side#* }" "$tree" 2>>"$LOG" | grep -vxF -- "$PAGE" | sort >"$d/laid.got"
        if [ "$(<"$d/laid.want")" != "$(<"$d/laid.got")" ]; then
            log "lay: ${mine:0:8} over ${onto:0:8} differs from ${side#* } in other paths than ${side% *} changed since ${base:0:8}: $(comm -3 "$d/laid.want" "$d/laid.got" | sed -n 1,8p | tr '\n\t' '  ')"
            return 1
        fi
    done
}

# tool_read — $RUN/push/tasks.sh becomes the tasks tool that the scratch index pins: the rev of
# flake.lock's estate-lib node, fetched with git from where the lock says it lives and run with
# bash, so nothing starts nix ([[merge-watch-no-eval]]). 0 read. 1 unread: its forge is not
# answering. 2 it cannot be had, and $TOOL_WHY says why.
tool_read() {
    local d=$RUN/push lock pin type url rev
    TOOL_WHY=""
    if ! lock=$(ig cat-file blob :flake.lock 2>>"$LOG"); then
        TOOL_WHY="flake.lock, which pins the tasks tool, is not in what would be pushed"
        return 2
    fi
    mapfile -t pin < <(jq -r '(.nodes["estate-lib"].locked? // {}) | (.type // ""), (.url // ""), (.rev // "")' <<<"$lock" 2>>"$LOG")
    type=${pin[0]-} url=${pin[1]-} rev=${pin[2]-}
    if [ "$type" != git ] || ! [[ $rev =~ ^[0-9a-f]{40}$ ]]; then
        TOOL_WHY="flake.lock names no git rev for estate-lib, where the tasks tool lives"
        return 2
    fi
    if [ -z "$url" ]; then
        TOOL_WHY="flake.lock does not say where estate-lib lives"
        return 2
    fi
    TOOL_REV=$rev
    rm -rf "$d/lib.git"
    if ! git init -q --bare "$d/lib.git" >>"$LOG" 2>&1; then
        TOOL_WHY="git could not make a scratch repository under $d"
        return 2
    fi
    if ! GIT_TERMINAL_PROMPT=0 timeout 60 git -C "$d/lib.git" fetch -q --depth=1 --no-tags "$url" "$rev" 2>"$d/fetch.err"; then
        cat "$d/fetch.err" >>"$LOG"
        rm -rf "$d/lib.git"
        # the forge said no, in so many words; anything else is a forge that did not answer
        if grep -qiE 'not our ref|not found|could not read Username|Authentication failed' "$d/fetch.err"; then
            TOOL_WHY="estate-lib ${rev:0:8} cannot be had from $url ($(grep -m1 -iE 'not our ref|not found|could not read Username|Authentication failed' "$d/fetch.err" | cut -c1-120))"
            return 2
        fi
        return 1
    fi
    if ! git -C "$d/lib.git" cat-file blob "$rev:tasks/tasks.sh" >"$d/tasks.sh" 2>>"$LOG"; then
        rm -rf "$d/lib.git"
        TOOL_WHY="estate-lib ${rev:0:8} holds no tasks/tasks.sh"
        return 2
    fi
    rm -rf "$d/lib.git"
}

# draw — the board of the scratch index, drawn by that tool on a copy of the index's docs/tasks
# and put back into the index; $WANT is then the tree to push. The tool may change the board
# block and nothing else. 2 = not drawn, and $TOOL_WHY says why.
draw() {
    local d=$RUN/push mode blob before after
    rm -rf "$d/tree"
    TOOL_WHY="git could not copy docs/tasks out for the tasks tool, or take the page back (the log has its words)"
    mode=$(ig ls-files -s -- "$PAGE" 2>>"$LOG") || return 2
    mode=${mode%% *}
    if [ -z "$mode" ]; then
        TOOL_WHY="$PAGE, which holds the board, is not in what would be pushed"
        return 2
    fi
    before=$(ig write-tree 2>>"$LOG") && before=$(page_sans_board "$before") || return 2
    ig ls-files -z -- docs/tasks 2>>"$LOG" | ig checkout-index -z --stdin --prefix="$d/tree/" 2>>"$LOG" || return 2
    if ! (cd "$d/tree" && timeout 300 bash "$d/tasks.sh" board) >"$d/board.out" 2>&1; then
        cat "$d/board.out" >>"$LOG"
        TOOL_WHY="the tasks tool (estate-lib ${TOOL_REV:0:8}) did not draw the board: $(tail -n 1 "$d/board.out" | cut -c1-160)"
        return 2
    fi
    blob=$(git hash-object -w --path="$PAGE" "$d/tree/$PAGE" 2>>"$LOG") || return 2
    printf '%s %s\t%s\0' "$mode" "$blob" "$PAGE" | ig update-index -z --index-info 2>>"$LOG" || return 2
    WANT=$(ig write-tree 2>>"$LOG") && after=$(page_sans_board "$WANT") || return 2
    rm -rf "$d/tree"
    if [ "$before" != "$after" ]; then
        TOOL_WHY="the tasks tool (estate-lib ${TOOL_REV:0:8}) changed $PAGE outside its board block"
        return 2
    fi
    TOOL_WHY=""
}

# what_to_push — $WANT: main's tip with the branch's change laid over it (the branch's own tree
# when it is not behind), its board drawn where the repo keeps one. Refuses where it cannot be
# made; waits where the forge does not answer.
what_to_push() {
    local rc
    lay "$MAIN_TIP" "$BASE" "$OWN" \
        || verdict 2 "REFUSED: $BRANCH's change could not be laid over main (${MAIN_TIP:0:8}) file by file — rebase it onto origin/main and run this again; nothing pushed, $(merged_note)"
    if [ -z "$PAGE" ]; then # estate-lib keeps no board
        WANT=$(ig write-tree 2>>"$LOG") && [ -n "$WANT" ] \
            || verdict 2 "REFUSED: git could not write the tree to push (the log has its words) — nothing pushed, $(merged_note)"
        return 0
    fi
    while :; do
        tool_read
        rc=$?
        [ "$rc" != 0 ] || break
        [ "$rc" != 2 ] || verdict 2 "REFUSED: the board cannot be drawn — $TOOL_WHY; nothing pushed, $(merged_note)"
        unanswered "the tasks tool this change pins, estate-lib ${TOOL_REV:0:8}"
        nap
    done
    draw || verdict 2 "REFUSED: the board cannot be drawn — $TOOL_WHY; nothing pushed, $(merged_note)"
    say "the board is drawn (estate-lib ${TOOL_REV:0:8})"
}
made() { # made <parent> <message file> — $C: one commit of $WANT on <parent>, the branch's author kept
    local a
    mapfile -t a < <(git log -1 --format='%an%n%ae%n%ad' --date=raw "$OWN" 2>>"$LOG")
    [ "${#a[@]}" = 3 ] || verdict 2 "REFUSED: the author of ${OWN:0:8} could not be read — nothing pushed, $(merged_note)"
    C=$(GIT_AUTHOR_NAME=${a[0]} GIT_AUTHOR_EMAIL=${a[1]} GIT_AUTHOR_DATE=${a[2]} git commit-tree "$WANT" -p "$1" -F "$2" 2>>"$LOG") && [ -n "$C" ] \
        || verdict 2 "REFUSED: git could not make the commit to push (the log has its words) — nothing pushed, $(merged_note)"
}

# ------------------------------------------------------------------ the turn
#
# One gate at a time (THE TURN, above). A run reads the forge every 10 s until no other change
# is in flight, takes this station's lock — never while it waits — and holds both from its push
# until main's gate for its merge has finished.

turn_open() { # this station's lock and the label beside it; a refusal when the lock cannot be had
    local name=merge-watch base
    [ "$KIND" = manamesh ] || name=merge-watch.$KIND # each repo takes turns within itself (Daniel)
    base=/tmp/$name-$UID.turn
    [ -z "${XDG_RUNTIME_DIR-}" ] || base=$XDG_RUNTIME_DIR/$name.turn
    TURN_LOCK=$base.lock TURN_LABEL=$base
    # no stderr redirection here: on `exec` it would stay for the rest of the run
    if ! exec {TURN_FD}>>"$TURN_LOCK"; then
        verdict 2 "REFUSED: the turn's lock $TURN_LOCK cannot be opened — nothing pushed, $(merged_note)"
    fi
}
turn_label() { # turn_label <line> — the one line a glance at the label reads, written whole
    if ! { printf '%s\n' "$1" >"$TURN_LABEL.$$" && mv -f "$TURN_LABEL.$$" "$TURN_LABEL"; } 2>>"$LOG"; then
        log "the turn's label could not be written ($TURN_LABEL)"
    fi
}
turn_phase() { # turn_phase <phase> — where the holder of the turn is, on its label (Daniel's fifth point)
    [ "$TURN_HELD" = 1 ] || return 0
    turn_label "$BRANCH${IID:+ !$IID} — $1 since $(date -u +%H:%M:%SZ) · its turn since $(date -u -d "@$TURN_T0" +%H:%M:%SZ) · $REPO · pid $$"
}
turn_release() { # turn_release <why> — the turn ends: the lock is let go, and the label says so
    [ "$TURN_HELD" = 1 ] || return 0
    TURN_HELD=0
    turn_label "free since $(date -u +%H:%M:%SZ) — last: $BRANCH${IID:+ !$IID}, $1"
    flock -u "$TURN_FD"
    say "the turn ends: $1"
}
behind() { # behind <who>… — whom the run waited for, each once, in the order it met them
    local w b
    for w in "$@"; do
        for b in "${WAITED_FOR[@]}"; do [ "$b" != "$w" ] || continue 2; done
        WAITED_FOR+=("$w")
    done
}

UNDONE='"created", "waiting_for_resource", "preparing", "pending", "running", "scheduled", "canceling"'
# inflight — is another change in flight, as the forge shows it? 0: yes, $INFLIGHT says what (one
# line) and $WHO whose; 1: no; 2: unread, which is never no. This run's own merge request never
# counts. Main's tip without a finished pipeline counts, a red one does not: the fix for a red
# main gets its gate. A green merge request counts until CALM seconds with no pipeline running
# and the estate in sync — one that cannot merge as it stands (a draft, behind main) does not.
inflight() {
    local d=$RUN/turn now id ref sha st iid hsha dms upd quiet out mine
    local holders=() green=()
    INFLIGHT="" WHO=()
    mkdir -p "$d"
    now=$(date +%s)
    tips || return 2
    api "$d/pipes.json" "projects/$ENC/pipelines?per_page=20" || return 2
    api "$d/mrs.json" "projects/$ENC/merge_requests?state=opened&target_branch=main&per_page=100" || return 2
    mine=" $(jq -r --arg b "$BRANCH" '[.[] | select(.source_branch == $b) | .iid] | join(" ")' "$d/mrs.json") "
    # every pipeline that has not finished: a merge request's gate, or main's
    while IFS=$'\t' read -r id ref sha; do
        [ -n "$id" ] || continue
        case $ref in
            main)
                came_with "$sha"
                holders+=("main's gate for $CAME (pipeline $id)") WHO+=("$CAME")
                ;;
            refs/merge-requests/*)
                iid=${ref#refs/merge-requests/} iid=${iid%%/*}
                [[ $mine == *" $iid "* ]] && continue
                holders+=("!$iid in its gate (pipeline $id)") WHO+=("!$iid")
                ;;
        esac
    done < <(jq -r "sort_by(.id) | .[] | select(.status | IN($UNDONE)) | [.id, .ref, .sha] | @tsv" "$d/pipes.json")
    # main's tip, whose pipeline may not show yet: a merge whose gate is about to start
    st=$(jq -r --arg t "$MAIN_TIP" '[.[] | select(.ref == "main" and .sha == $t)][0].status // empty' "$d/pipes.json")
    if [ -z "$st" ]; then
        api "$d/tip.json" "projects/$ENC/pipelines?ref=main&sha=$MAIN_TIP&source=push&per_page=1" || return 2
        st=$(jq -r '.[0].status // empty' "$d/tip.json")
        if [ -n "$st" ] && jq -e ".[0] | select(.status | IN($UNDONE))" "$d/tip.json" >/dev/null; then
            came_with "$MAIN_TIP"
            holders+=("main's gate for $CAME (pipeline $(jq -r '.[0].id' "$d/tip.json"))") WHO+=("$CAME")
        fi
    fi
    if [ -z "$st" ]; then
        [ "$TIP_SEEN" = "$MAIN_TIP" ] || TIP_SEEN=$MAIN_TIP TIP_SEEN_AT=$now
        if [ $((now - TIP_SEEN_AT)) -lt "$NOPIPE_BOUND" ]; then
            came_with "$MAIN_TIP"
            holders+=("main's gate for $CAME, about to start") WHO+=("$CAME")
        else
            log "the turn: main's tip ${MAIN_TIP:0:8} has had no pipeline for $(dur $((now - TIP_SEEN_AT))) — not waited for"
        fi
    fi
    # the other open merge requests into main: in its gate, about to merge, or neither
    while IFS=$'\t' read -r iid hsha dms upd; do
        [ -n "$iid" ] || continue
        [[ $mine == *" $iid "* ]] && continue
        st=$(jq -r --arg r "refs/merge-requests/$iid/head" --arg s "$hsha" \
            '[.[] | select(.ref == $r and .sha == $s)][0].status // empty' "$d/pipes.json")
        if [ -z "$st" ] || [ "$dms" = unread ]; then # one the list does not say enough of is read alone
            api "$d/mr-$iid.json" "projects/$ENC/merge_requests/$iid" || return 2
            st=$(jq -r --arg s "$hsha" '.head_pipeline | select(. != null and .sha == $s) | .status' "$d/mr-$iid.json")
            dms=$(jq -r '.detailed_merge_status // "unread"' "$d/mr-$iid.json")
        fi
        case $st in
            created | waiting_for_resource | preparing | pending | running | scheduled | canceling)
                [[ " ${WHO[*]} " == *" !$iid "* ]] || holders+=("!$iid in its gate") WHO+=("!$iid")
                ;;
            success)
                case $dms in
                    mergeable | checking | unchecked | preparing | approvals_syncing | ci_still_running) green+=("!$iid") ;;
                esac
                ;;
            "")
                upd=$(epoch "$upd") || upd=""
                if [ -n "$upd" ] && [ $((now - upd)) -lt "$NOPIPE_BOUND" ]; then
                    holders+=("!$iid, its gate about to start") WHO+=("!$iid")
                fi
                ;;
        esac
    done < <(jq -r '.[] | [.iid, .sha, (.detailed_merge_status // "unread"), .updated_at] | @tsv' "$d/mrs.json")
    if [ "${#holders[@]}" -gt 0 ]; then
        CALM_SINCE=0
    elif [ "${#green[@]}" -gt 0 ]; then
        # A green merge request is about to merge while its run waits for the estate, so it keeps
        # the turn until CALM seconds have passed with no pipeline running and the estate in sync
        # (Daniel): a run that merges does so within one read of that.
        quiet=0
        if [ "$(jq "[.[] | select(.status | IN($UNDONE))] | length" "$d/pipes.json")" = 0 ]; then
            if [ "$KIND" = estate-lib ]; then
                quiet=1 # its merge waits for no estate: the count runs from the last pipeline alone
            else
                out=$(bash "$ROOT/tools/estate-sync.sh" 2>&1)
                if grep -q '^OK: estate in sync' <<<"$out"; then quiet=1; fi
            fi
        fi
        if [ "$quiet" = 0 ]; then
            CALM_SINCE=0
        elif [ "$CALM_SINCE" = 0 ]; then
            CALM_SINCE=$now
        fi
        if [ "$CALM_SINCE" != 0 ] && [ $((now - CALM_SINCE)) -ge "$CALM" ]; then
            log "the turn: $(list "${green[@]}") green and not merged, with no pipeline running and the estate in sync for $(dur $((now - CALM_SINCE))) — no longer waited for"
        else
            holders+=("$(list "${green[@]}") green, about to merge") WHO+=("${green[@]}")
        fi
    fi
    [ "${#holders[@]}" -gt 0 ] || return 1
    INFLIGHT=$(list "${holders[@]}")
    return 0
}

take_turn() { # wait until no other change is in flight, then hold the turn
    local rc label w
    WAIT_T0=$(date +%s)
    while :; do
        inflight
        rc=$?
        if [ "$rc" = 1 ]; then
            # the forge shows nothing in flight: the lock decides between the runs on this station
            if flock -n "$TURN_FD"; then break; fi
            label=$(head -n 1 "$TURN_LABEL" 2>/dev/null) || label=""
            case $label in
                "" | free*) ;;
                *" !"[0-9]*) w=${label#* !} && behind "!${w%% *}" ;;
                *) behind "${label%% *}" ;;
            esac
            waiting "the turn: held on this station — ${label:-by a run whose label is unread}"
        elif [ "$rc" = 0 ]; then
            behind "${WHO[@]}"
            waiting "the turn: behind $INFLIGHT"
        else
            unanswered "whether another change is in flight"
        fi
        nap
    done
    TURN_HELD=1 TURN_T0=$(date +%s)
    TURN_WAITED=$((TURN_T0 - WAIT_T0))
    turn_phase "the turn taken"
    w=$(waited_note)
    say "the turn is this run's${w:+ — $w}"
}

# ------------------------------------------------------------------ the steps

# Main moved under a branch the forge already holds. Moving that is a force-push, which is the
# agent's and never done here (Daniel): say what the rebase needs, and stop.
main_moved() {
    local base behind="" why=""
    git fetch --quiet origin main >>"$LOG" 2>&1
    tips || true
    if [ -n "$MAIN_TIP" ] && base=$(git merge-base "$MAIN_TIP" "$P" 2>/dev/null); then
        behind=$(git rev-list --count "$base..$MAIN_TIP")
        if shared "$base" "$P" "$MAIN_TIP"; then
            if [ -s "$RUN/push/shared" ]; then
                why="both sides touch: $(head -n 8 "$RUN/push/shared" | paste -sd' ' -)"
            elif [ -n "$PAGE" ]; then
                why="the two share no file: a conflict can only be inside $PAGE's board block — take either side there, the board is drawn again here"
            else
                why="the two share no file: the rebase meets no conflict"
            fi
        fi
    fi
    verdict 2 "REFUSED: main moved — $BRANCH is ${behind:-some} commit(s) behind main (${MAIN_TIP:0:8}) and the forge already holds it; rebase it onto origin/main, force-push it and run this again — $(merged_note)" "$why"
}
declare -A CAME_WITH=()
came_with() { # came_with <sha> — $CAME: the merge request a commit on main came in with ("!N"), else "commit <sha>"
    local sha=$1 by
    if [ -z "${CAME_WITH[$sha]-}" ]; then
        CAME_WITH[$sha]="commit ${sha:0:8}"
        if api "$RUN/by.json" "projects/$ENC/repository/commits/$sha/merge_requests"; then
            by=$(jq -r '[.[] | select(.state == "merged")][0].iid // empty' "$RUN/by.json")
            [ -z "$by" ] || CAME_WITH[$sha]="!$by"
        fi
    fi
    CAME=${CAME_WITH[$sha]}
}
shared_refused() { # the branch is behind main and both changed a path: each is named with what brought main's side in
    local ev=() path sha by n=0 total
    total=$(wc -l <"$RUN/push/shared")
    while IFS= read -r path; do
        n=$((n + 1))
        [ "$n" -le 8 ] || break
        sha=$(git --literal-pathspecs log -1 --format=%H "$BASE..$MAIN_TIP" -- "$path" 2>>"$LOG")
        by="a commit that could not be found"
        if [ -n "$sha" ]; then
            came_with "$sha"
            by=$CAME
        fi
        ev+=("$path — main's side came in with $by")
    done <"$RUN/push/shared"
    [ "$total" -le 8 ] || ev+=("… and $((total - 8)) more")
    verdict 2 "REFUSED: main moved — $BRANCH is $BEHIND commit(s) behind main (${MAIN_TIP:0:8}) and both changed $total file(s), so the rebase is the agent's to look at: rebase it onto origin/main and run this again — nothing pushed, $(merged_note)" "${ev[@]}"
}

# mine_merged — a rerun after the merge of a change this tool moved or drew a board for: the
# merged request's head is then not the branch's own commit. It is this branch's all the same
# when the commit that landed holds exactly what the branch gives on the main it landed on, the
# board block aside. $IID when one does.
mine_merged() {
    local iid s onto base tree
    while IFS=$'\t' read -r iid s; do
        [ -n "$s" ] || continue
        git merge-base --is-ancestor "$s" "$MAIN_TIP" 2>/dev/null || continue
        onto=$(git rev-parse --verify --quiet "$s^") || continue
        base=$(git merge-base "$onto" "$OWN" 2>/dev/null) || continue
        shared "$base" "$OWN" "$onto" || continue
        [ -s "$RUN/push/mine" ] && [ ! -s "$RUN/push/shared" ] || continue
        lay "$onto" "$base" "$OWN" || continue
        tree=$(ig write-tree 2>>"$LOG") || continue
        same_but_board "$tree" "$s" || continue
        IID=$iid
        PUSH_NOTE="made from ${OWN:0:8} by an earlier run"
        break
    done < <(jq -r '.[] | [.iid, (.squash_commit_sha // .merge_commit_sha // .sha)] | @tsv' "$RUN/merged.json")
    rm -f "$RUN/push/index"
}

find_mr() { # the open merge request of $BRANCH into main: $IID, empty when there is none
    must_read "open merge requests" "$RUN/mrs.json" \
        "projects/$ENC/merge_requests?source_branch=$(uri "$BRANCH")&target_branch=main&state=opened&per_page=5"
    case $(jq 'length' "$RUN/mrs.json") in
        0) IID="" ;;
        1) IID=$(jq -r '.[0].iid' "$RUN/mrs.json") ;;
        *) verdict 2 "REFUSED: $BRANCH has more than one open merge request into main ($(jq -r '[.[] | "!\(.iid)"] | join(", ")' "$RUN/mrs.json")) — $(merged_note)" ;;
    esac
}
open_mr() {
    local try=0 rc answer
    [ -n "$TITLE" ] || verdict 2 "REFUSED: $BRANCH has no open merge request, and there is no --title to open one with — $(merged_note)"
    jq -n --arg b "$BRANCH" --arg t "$TITLE" --rawfile d "${DESC_FILE:-/dev/null}" \
        '{source_branch: $b, target_branch: "main", title: $t, description: $d, squash: true, remove_source_branch: true}' >"$RUN/create.req"
    while :; do
        api "$RUN/create.json" -X POST "projects/$ENC/merge_requests" -H 'Content-Type: application/json' --input "$RUN/create.req"
        rc=$?
        [ "$rc" != 0 ] || break
        if [ "$rc" = 4 ]; then
            # a 400 in the first moments after a push is the forge not having the branch yet
            try=$((try + 1))
            if [ "$HTTP" != 400 ] || [ "$try" -ge 4 ]; then break; fi
            sleep $((try * CREATE_PAUSE))
        else
            unanswered "opening the merge request"
            nap
        fi
    done
    # the create's own answer is never the proof: the merge request is read back by its branch
    answer=$HTTP
    find_mr
    [ -n "$IID" ] || verdict 2 "REFUSED: the forge opened no merge request for $BRANCH (HTTP $answer: $(jq -c '.message? // .' "$RUN/create.json" 2>/dev/null | cut -c1-160)) — $(merged_note)"
    say "opened !$IID"
}
still_ours() { # while a gate runs: the merge request must stay open, with the pushed commit as its head
    local head
    mr_read || return 0
    head=$(mr '.sha // "unread"')
    [ "$(mr '.state')" = opened ] || verdict 2 "REFUSED: !$IID is $(mr '.state') now, not open — run this again to see where it stands; nothing merged by this run"
    [ "$head" = "$P" ] || verdict 2 "REFUSED: !$IID's head moved to ${head:0:8} while ${P:0:8} was at the gate — someone pushed to $BRANCH; $(merged_note)"
}

premerge() { # everything that must hold before the merge is sent
    local t0 dms out hour based=$MAIN_TIP
    turn_phase "before its merge"
    t0=$(date +%s)
    while :; do # what the forge itself says about merging it; `merge_status` lies, this field does not
        if mr_read; then
            dms=$(mr '.detailed_merge_status // "unread"')
            case $dms in
                mergeable) break ;;
                need_rebase) main_moved ;;
                checking | unchecked | preparing | approvals_syncing | ci_still_running)
                    [ $(($(date +%s) - t0)) -lt 120 ] \
                        || verdict 4 "STALLED: two minutes after its gate went green the forge still says '$dms' about !$IID — $(merged_note)"
                    waiting "the forge is still deciding whether !$IID can merge ($dms)"
                    ;;
                *) verdict 2 "REFUSED: the forge will not merge !$IID: $dms — $(merged_note)" ;;
            esac
        else
            unanswered "the merge request"
        fi
        nap
    done
    # estate-lib's merge changes no box (ADR-0096): neither the estate nor the quiet hours hold it
    [ "$KIND" = manamesh ] || return 0
    if [ "$ANYWAY" = 1 ]; then
        scope_take "$P" "$PIPE"
        log "--anyway: merging without waiting for the estate; estate-sync said: $(bash "$ROOT/tools/estate-sync.sh" 2>&1 | tr '\n' ' ')"
        return 0
    fi
    # One change lands at a time (one change in flight, estate-wide): the estate is
    # in sync on every box before the next merge, so no box skips a version and none is
    # mid-apply when its next poke arrives.
    t0=$(date +%s)
    while :; do
        out=$(bash "$ROOT/tools/estate-sync.sh" 2>&1)
        if grep -q '^OK: estate in sync' <<<"$out"; then break; fi
        [ $(($(date +%s) - t0)) -lt "$HOLD" ] \
            || verdict 3 "HELD: the estate is not in sync ${HOLD}s on, and one change lands at a time — $(merged_note); run this again when it is, or add --anyway" "$(head -n 6 <<<"$out")"
        waiting "the estate is not in sync: $(head -n 2 <<<"$out" | tr '\n' ' ')"
        nap
        need_tips
        [ "$MAIN_TIP" = "$based" ] || main_moved
    done
    if quiet_read "$P"; then
        say "quiet hours: $(printf '%02d' "$QUIET_FROM"):00–$(printf '%02d' "$QUIET_UNTIL"):00 UTC (modules/deploy-poke.nix at ${P:0:8})"
        hour=${MW_HOUR_UTC:-$(date -u +%-H)}
        if [ "$hour" -ge "$QUIET_FROM" ] && [ "$hour" -lt "$QUIET_UNTIL" ]; then
            verdict 3 "HELD: the boxes apply nothing between $(printf '%02d' "$QUIET_FROM"):00 and $(printf '%02d' "$QUIET_UNTIL"):00 UTC, and it is $(date -u +%H:%M) — $(merged_note); --anyway merges now and it lands when the window ends"
        fi
    else
        QUIET_NOTE="the boxes' quiet hours are unread, so a merge inside them is not held"
        say "$QUIET_NOTE (modules/deploy-poke.nix at ${P:0:8})"
    fi
    # the estate is in sync here, so the commit each box runs is the one this change is cut from
    scope_take "$P" "$PIPE"
}

do_merge() { # the merge, pinned to the pushed commit; main's tip read back
    local rc sends=0 t0 m0 dms answer
    turn_phase "merging"
    need_tips
    m0=$MAIN_TIP
    jq -n --arg sha "$P" --rawfile m "$RUN/squash.msg" \
        '{sha: $sha, squash: true, should_remove_source_branch: true, squash_commit_message: $m}' >"$RUN/merge.req"
    while :; do
        api "$RUN/merge.json" -X PUT "projects/$ENC/merge_requests/$IID/merge" -H 'Content-Type: application/json' --input "$RUN/merge.req"
        rc=$?
        sends=$((sends + 1)) MERGE_SENT=1 answer=$HTTP
        log "merge call $sends for !$IID at ${P:0:8}: rc $rc, HTTP $answer"
        # Whatever came back, or did not: a merge whose reply was lost may have landed, so the
        # merge request itself is read before anything is sent again.
        until mr_read; do unanswered "did !$IID merge?" && nap; done
        [ "$(mr '.state')" != merged ] || break
        MERGE_SENT=0
        if [ "$rc" = 4 ]; then
            dms=$(mr '.detailed_merge_status // "unread"')
            [ "$dms" != need_rebase ] || main_moved
            verdict 2 "REFUSED: the forge refused to merge !$IID (HTTP $answer): $dms — nothing merged"
        fi
        [ "$sends" -lt 3 ] || verdict 4 "STALLED: !$IID is still open after $sends merge calls the forge did not answer — nothing merged"
        nap
    done
    [ "$(mr '.sha')" = "$P" ] || verdict 1 "RED: !$IID was merged at $(mr '.sha' | cut -c1-8), not at the pinned ${P:0:8} — someone else merged it"
    S=$(mr '.squash_commit_sha // .merge_commit_sha // .sha')
    MERGED_AT=$(mr '.merged_at // empty')
    # main MOVED, and to a tip that carries the commit: a merge that reads done over a main that
    # never moved is a green log over nothing. Compared with main before the merge, never with the
    # branch's head — a one-commit branch fast-forwards, and then the two are the same commit.
    t0=$(date +%s)
    while :; do
        if tips; then
            if [ "$MAIN_TIP" != "$m0" ]; then
                carries "$MAIN_TIP"
                case $? in
                    0) break ;;
                    1) verdict 1 "RED: !$IID reads merged as ${S:0:8}, and main's tip ${MAIN_TIP:0:8} does not carry that commit" ;;
                esac
            elif [ $(($(date +%s) - t0)) -ge "$MOVE_BOUND" ]; then
                verdict 1 "RED: !$IID reads merged as ${S:0:8}, and main is still at ${m0:0:8} ${MOVE_BOUND}s later — main did not move"
            fi
        fi
        waiting "main's tip after the merge"
        nap
    done
    say "merged !$IID as ${S:0:8}"
}

landed() {
    local parts=() h lead=$S notes
    [ -z "$IID" ] || lead="!$IID as $S"
    [ -z "$MERGED_AT" ] || parts+=("merged ${MERGED_AT:11:8}Z")
    [ -z "$PIPE_DONE" ] || parts+=("gate green ${PIPE_DONE:11:8}Z")
    for h in "${AWAIT[@]}"; do parts+=("$h applied (seen ${SEEN[$h]})"); done
    [ -z "$SKIP_NOTE" ] || parts+=("$SKIP_NOTE")
    [ -z "$QUIET_NOTE" ] || parts+=("$QUIET_NOTE")
    [ -z "$PUSH_NOTE" ] || parts+=("the pushed commit was $PUSH_NOTE")
    notes=$(waited_note)
    [ -z "$notes" ] || parts+=("$notes")
    notes=$(unwatched)
    [ -z "$notes" ] || parts+=("not watched: $notes")
    local out="" x
    for x in "${parts[@]}"; do out+="${out:+ · }$x"; done
    verdict 0 "LANDED: $lead — $out"
}

# ------------------------------------------------------------------ estate-lib after its merge
#
# No box reads estate-lib's main: a box takes a change when its own repo's pin moves (ADR-0096).
# So its landing ends with main's gate, the copy on msa2's GitLab carrying the commit, and what
# the forge's repos pin of it — MERGED, never LANDED (Daniel, [[merge-watch-estate-lib]]).

# pins_note — what each repo of the forge's group pins of estate-lib on its main. A repo with no
# flake.lock, or one that imports no estate-lib, is no importer; a lock that could not be read is
# said unread. Repos off this forge are not read: msa2's GitLab answers no read without a login,
# and this tool holds none there.
pins_note() {
    local d=$RUN/pins p name rev rc said=()
    mkdir -p "$d"
    if ! api "$d/group.json" "groups/$(uri "${PROJECT%%/*}")/projects?archived=false&per_page=100"; then
        echo "what the repos pin is unread: the forge did not list ${PROJECT%%/*}'s repos"
        return
    fi
    while IFS= read -r p; do
        [ -n "$p" ] && [ "$p" != "$PROJECT" ] || continue
        name=${p#*/}
        api "$d/lock.json" "projects/$(uri "$p")/repository/files/flake.lock/raw?ref=main"
        rc=$?
        if [ "$rc" = 4 ] && [ "$HTTP" = 404 ]; then continue; fi # no flake.lock: no importer
        if [ "$rc" != 0 ]; then
            said+=("$name unread")
            continue
        fi
        rev=$(jq -r '.nodes["estate-lib"].locked.rev? // empty' "$d/lock.json" 2>>"$LOG")
        [ -n "$rev" ] || continue # it imports no estate-lib
        carries "$rev"
        case $? in
            0) said+=("$name carries it (pins ${rev:0:8})") ;;
            1)
                if git merge-base --is-ancestor "$rev" "$S" 2>/dev/null; then
                    said+=("$name pins ${rev:0:8} ($(git rev-list --count "$rev..$S") behind)")
                else
                    said+=("$name pins ${rev:0:8} (not on the way to it)")
                fi
                ;;
            *) said+=("$name pins ${rev:0:8} (whether that carries it is unread)") ;;
        esac
    done < <(jq -r '.[]?.path_with_namespace // empty' "$d/group.json" | sort)
    [ "${#said[@]}" -gt 0 ] || said=("no repo of ${PROJECT%%/*} imports it")
    echo "$(list "${said[@]}"); repos off this forge are not read"
}
lib_merged() {
    local parts=() lead=$S notes out="" x
    [ -z "$IID" ] || lead="!$IID as $S"
    [ -z "$MERGED_AT" ] || parts+=("merged ${MERGED_AT:11:8}Z")
    [ -z "$PIPE_DONE" ] || parts+=("main's gate green ${PIPE_DONE:11:8}Z")
    parts+=("its copy on msa2's GitLab carries it")
    parts+=("no box runs it until its repo's pin moves: $(pins_note)")
    [ -z "$PUSH_NOTE" ] || parts+=("the pushed commit was $PUSH_NOTE")
    notes=$(waited_note)
    [ -z "$notes" ] || parts+=("$notes")
    for x in "${parts[@]}"; do out+="${out:+ · }$x"; done
    verdict 0 "MERGED: $lead — $out"
}
lib_landing() { # estate-lib's main gate, then its copy — for $S, which is on main; ends in a verdict
    local t0 refs copy="" c why
    turn_phase "main's gate for ${S:0:8}"
    until gate main "$S"; do nap; done
    turn_release "main's gate for ${S:0:8} has finished (pipeline $PIPE)"
    git fetch --quiet origin main >>"$LOG" 2>&1
    # the copy, which only the forge's push mirror writes, and which nixci and forgebee read
    t0=$(date +%s)
    while :; do
        why="it could not be read"
        if refs=$(timeout 30 git ls-remote "$LIB_COPY_URL" refs/heads/main 2>>"$LOG"); then
            copy=${refs%%[[:space:]]*}
            why="it reads ${copy:0:8}"
            if [ -n "$copy" ]; then
                carries "$copy"
                c=$?
                [ "$c" != 0 ] || break
                [ "$c" = 1 ] || why="it reads ${copy:0:8}, which the forge could not place"
            fi
        fi
        [ $(($(date +%s) - t0)) -lt "$COPY_BOUND" ] \
            || verdict 4 "STALLED: estate-lib's copy on msa2's GitLab does not carry ${S:0:8} $(dur "$COPY_BOUND") after main's gate — $why; the forge's push mirror writes it (app/gitlab/README.md) — $(merged_note)"
        waiting "estate-lib's copy on msa2's GitLab does not carry ${S:0:8} yet"
        nap
    done
    say "estate-lib's copy on msa2's GitLab carries ${S:0:8}"
    lib_merged
}

landing() { # main's gate, the `deploy` fast-forward, the boxes — for $S, which is on main
    local c t_ff late hint collected frozen_at="" frozen_from=0 h red busy pending staged
    T_MERGE=$(epoch "$MERGED_AT") || T_MERGE=""
    if [ -z "$T_MERGE" ] && api "$RUN/own.json" "projects/$ENC/pipelines?ref=main&sha=$S&source=push&per_page=1"; then
        T_MERGE=$(epoch "$(jq -r '.[0].created_at // empty' "$RUN/own.json")") || T_MERGE=""
    fi
    [ -n "$T_MERGE" ] || T_MERGE=$(epoch "$(jq -r '.committed_date // empty' "$RUN/commit.json" 2>/dev/null)") || T_MERGE=$START
    GATE_FROM=$T_MERGE
    [ "$KIND" = manamesh ] || lib_landing # no deploy and no boxes: it ends in there
    turn_phase "main's gate for ${S:0:8}"
    while :; do # until `deploy` carries the commit: nothing advances it past a red gate
        if tips; then
            carries "$DEPLOY_TIP"
            c=$?
            [ "$c" != 0 ] || break
            if [ "$c" = 2 ]; then
                unanswered "does deploy carry ${S:0:8}?"
            elif gate main "$S"; then
                # the turn ends with main's gate for the merge (Daniel); the boxes are awaited after it
                turn_release "main's gate for ${S:0:8} has finished (pipeline $PIPE)"
                t_ff=$(epoch "$PIPE_DONE") || t_ff=$(date +%s)
                [ $(($(date +%s) - t_ff)) -lt "$DEPLOY_BOUND" ] \
                    || verdict 1 "RED: main's gate is green (pipeline $PIPE) and deploy is still ${DEPLOY_TIP:0:8} ${DEPLOY_BOUND}s on — advance-deploy did not move it; $(merged_note)"
                waiting "main's gate is green; deploy does not carry ${S:0:8} yet"
            fi
        else
            unanswered "main's and deploy's tips"
        fi
        nap
    done
    if [ -z "$PIPE_DONE" ] && api "$RUN/own.json" "projects/$ENC/pipelines?ref=main&sha=$S&source=push&per_page=1"; then
        PIPE_DONE=$(jq -r '.[0] | select(.status == "success") | .updated_at // empty' "$RUN/own.json")
    fi
    t_ff=$(epoch "$PIPE_DONE") || t_ff=$T_MERGE
    turn_release "main's gate for ${S:0:8} has finished, and deploy carries it"
    say "deploy carries ${S:0:8}"
    scope_take "$S" # for a run that did not take it before a merge: 'watch', and 'land' on a merged request
    git fetch --quiet origin main >>"$LOG" 2>&1

    declare -A SEEN=()
    while :; do
        if ! feed_read "$RUN/feed.json"; then
            waiting "the hub's feed is unread ($HUB)"
            frozen_from=0
            nap
            continue
        fi
        tips || true
        collected=$(jq -r '.collected_at' "$RUN/feed.json")
        pending=() staged=()
        for h in "${AWAIT[@]}"; do
            [ -z "${SEEN[$h]-}" ] || continue
            if ! host_row "$h" "$RUN/feed.json"; then
                pending+=("$h (no live row in the feed)")
                continue
            fi
            # a leftover quarantine of an older commit is not this landing's: only one that carries it counts
            if [ "$R_QUAR" != null ] && has "$R_QUAR"; then
                verdict 1 "RED: $h rolled ${R_QUAR:0:8} back and quarantined it — $(merged_note); the reason is in its journal (journalctl -b -u manamesh-deploy-apply)"
            fi
            if [ "$R_STAGED" != null ] && has "$R_STAGED"; then
                staged+=("$h")
            elif [ "$R_APPLIED" != null ] && has "$R_APPLIED"; then
                SEEN[$h]=$(date -u +%H:%M:%SZ)
                say "$h applied ${R_APPLIED:0:8}"
            else
                red=$(gatus_red "$h")
                case $red in
                    "") ;;
                    preflight-deferred-*) verdict 4 "STALLED: $h deferred it at its pre-switch check and asks again on its next tick ($red) — $(merged_note)" ;;
                    *) verdict 1 "RED: $h pushed a failed deploy verdict: $red — $(merged_note)" ;;
                esac
                busy=""
                if [ "$h" = msa2 ] && [ "$(jq -r '.units.deploy_apply // "inactive"' "$RUN/feed.json")" != inactive ]; then busy=", its apply is running"; fi
                pending+=("$h (applied ${R_APPLIED:0:8}$busy)")
            fi
        done
        if [ ${#pending[@]} = 0 ]; then
            [ ${#staged[@]} = 0 ] \
                || verdict 5 "STAGED: $(list "${staged[@]}") staged it and a reboot is owed before it runs (docs/runbook-reboot-round.md) — $(merged_note)"
            landed
        fi
        # The feed froze: the hub answers and hoststats' own stamp does not move — a collector
        # that crashed on its new script leaves `applied` at the old commit for good.
        if [ "$collected" != "$frozen_at" ] || [ "$frozen_from" = 0 ]; then
            frozen_at=$collected frozen_from=$(date +%s)
        elif [ $(($(date +%s) - frozen_from)) -ge "$FROZEN" ]; then
            verdict 1 "RED: the hub's feed froze — it answers, and its collected_at has stayed $collected for ${FROZEN}s, so hoststats on msa2 is not writing; $(merged_note); waiting on $(list "${pending[@]}")"
        fi
        late=$(($(date +%s) - t_ff))
        hint=""
        if [ "$late" -ge "$LATE" ]; then
            [ -n "$POKE" ] || POKE=$(poke_note)
            hint="; $POKE"
            [ "$late" -lt "$HOST_BOUND" ] \
                || verdict 4 "STALLED: $((late / 60)) min after deploy moved, still waiting on $(list "${pending[@]}")$hint — $(merged_note)"
        fi
        waiting "the boxes: $(list "${pending[@]}")$hint"
        nap
    done
}

# ------------------------------------------------------------------ the run

[ -n "$KIND" ] \
    || verdict 2 "REFUSED: this lands $PROJECT or $LIB_PROJECT on $HOST and nothing else; origin here is '${origin:-unset}' — nothing was done"
say "$verb $target in $REPO, $PROJECT (ceiling ${CEILING}s)"

if [ "$verb" = watch ]; then
    S=$target
    read_forge "the commit" "$RUN/commit.json" "projects/$ENC/repository/commits/$S" \
        || verdict 2 "REFUSED: the forge has no commit $S — nothing was done"
    need_tips
    while :; do
        carries "$MAIN_TIP"
        case $? in
            0) break ;;
            1) verdict 2 "REFUSED: $S is not on main — watch follows a commit that is already merged" ;;
        esac
        unanswered "is ${S:0:8} on main?"
        nap
    done
    git fetch --quiet origin main >>"$LOG" 2>&1
    landing
fi

OWN=$(git rev-parse --verify --quiet "refs/heads/$BRANCH^{commit}") \
    || verdict 2 "REFUSED: there is no local branch '$BRANCH' — nothing was done"
mkdir -p "$RUN/push" 2>/dev/null || bad_args "cannot write under $RUN"

# A rerun after the merge: the forge has deleted the branch, and pushing it again would bring it
# back. So the first question is whether this very change is already merged — as the branch's own
# commit, or as the commit an earlier run made from it (mine_merged).
must_read "merged merge requests" "$RUN/merged.json" \
    "projects/$ENC/merge_requests?source_branch=$(uri "$BRANCH")&target_branch=main&state=merged&order_by=updated_at&sort=desc&per_page=20"
need_tips
git fetch --quiet origin main >>"$LOG" 2>&1
git cat-file -e "$MAIN_TIP^{commit}" 2>/dev/null \
    || verdict 4 "STALLED: main's tip ${MAIN_TIP:0:8} could not be fetched from the forge — nothing was done"
IID=$(jq -r --arg p "$OWN" '[.[] | select(.sha == $p)][0].iid // empty' "$RUN/merged.json")
[ -n "$IID" ] || mine_merged
if [ -n "$IID" ]; then
    must_read "the merge request" "$RUN/mr.json" "projects/$ENC/merge_requests/$IID"
    P=$(mr '.sha')
    S=$(mr '.squash_commit_sha // .merge_commit_sha // .sha')
    [ "$verb" = land ] || verdict 2 "REFUSED: !$IID is already merged, as $S — 'watch $S' follows its landing"
    MERGED_AT=$(mr '.merged_at // empty')
    say "!$IID is already merged as ${S:0:8}: following its landing"
    landing
fi

turn_open
if git merge-base --is-ancestor "$OWN" "$MAIN_TIP"; then
    verdict 2 "REFUSED: $BRANCH's commit ${OWN:0:8} is already on main, with no merge request of this branch to show for it — 'watch $OWN' follows it"
fi
against_main() { # BASE, BEHIND and the paths both sides changed, against main's tip as last read
    BASE=$(git merge-base "$MAIN_TIP" "$OWN" 2>>"$LOG") \
        || verdict 2 "REFUSED: $BRANCH and main (${MAIN_TIP:0:8}) share no history — nothing was done"
    BEHIND=0
    [ "$BASE" = "$MAIN_TIP" ] || BEHIND=$(git rev-list --count "$BASE..$MAIN_TIP")
    shared "$BASE" "$OWN" "$MAIN_TIP" \
        || verdict 2 "REFUSED: git could not compare $BRANCH with main here (the log has its words) — nothing was done"
}
against_main

# The squash commit's message is the agent's to give. Left to the forge it is the merge
# request's title and nothing else: the commits' bodies and trailers are gone for good, which is
# how this tool's own first landing lost its commit message (!1034). So one commit keeps its own
# message — sent back as the squash message, which leaves the commit as it was pushed — and
# several commits need --message.
if [ "$verb" = land ]; then
    if [ -n "$MSG_FILE" ]; then
        cp "$MSG_FILE" "$RUN/squash.msg"
    elif [ "$(git rev-list --count "$MAIN_TIP..$OWN")" = 1 ]; then
        git cat-file commit "$OWN" | sed '1,/^$/d' >"$RUN/squash.msg"
    else
        verdict 2 "REFUSED: $BRANCH has $(git rev-list --count "$MAIN_TIP..$OWN") commits and no --message: squashed, they would land under the merge request's title alone, their bodies and trailers gone — give --message FILE; nothing pushed, nothing merged"
    fi
fi

# A change to the gate's own config is linted before it is pushed: a config that does not load
# is a pipeline that fails with no jobs and no reason given.
must_read "the project" "$RUN/project.json" "projects/$ENC"
cfg=$(jq -r '.ci_config_path // empty' "$RUN/project.json")
: "${cfg:=.gitlab-ci.yml}"
if grep -qxF -- "$cfg" "$RUN/push/mine" && git show "$OWN:$cfg" >"$RUN/ci.yml" 2>>"$LOG"; then
    jq -n --rawfile c "$RUN/ci.yml" '{content: $c}' >"$RUN/lint.req"
    must_read "the CI lint" "$RUN/lint.json" -X POST "projects/$ENC/ci/lint" -H 'Content-Type: application/json' --input "$RUN/lint.req"
    [ "$(jq -r '.valid' "$RUN/lint.json")" = true ] \
        || verdict 2 "REFUSED: $cfg does not pass the forge's CI lint — nothing pushed, nothing merged" "$(jq -r '.errors[]?' "$RUN/lint.json" | sed -n 1,5p)"
    say "$cfg passes the forge's CI lint"
fi

# WHAT IS PUSHED ($P). The branch's own commit when it sits on main's tip and carries the board
# the tasks tool draws for it. Otherwise one commit made here: the branch's change laid over
# main's tip when the branch is behind and shares no path with what main gained, or the board on
# top of the branch's commit when only the board is off. Made before the first push only: a
# commit the forge already holds is moved by a force-push, and that is the agent's. Worked out
# before the wait for the turn, so a branch that cannot be moved is refused at once — and again
# once the turn is taken, when main moved while the run waited.
plan_push() {
    PLANNED_ON=$MAIN_TIP
    until remote=$(branch_tip); do unanswered "the branch's tip" && nap; done
    if [ -z "$remote" ] || { git cat-file -e "$remote^{commit}" 2>/dev/null && git merge-base --is-ancestor "$remote" "$OWN"; }; then
        # the forge holds nothing of this branch, or a commit the branch has in its own history
        if [ "$BEHIND" != 0 ]; then
            P=$OWN
            [ -z "$remote" ] || main_moved
            [ ! -s "$RUN/push/shared" ] || shared_refused
        fi
        what_to_push
        if [ "$BEHIND" != 0 ]; then
            if [ -s "$RUN/squash.msg" ]; then
                cp "$RUN/squash.msg" "$RUN/push/msg"
            else
                git cat-file commit "$OWN" | sed '1,/^$/d' >"$RUN/push/msg"
            fi
            made "$MAIN_TIP" "$RUN/push/msg"
            P=$C PUSH_NOTE="made from ${OWN:0:8}, moved onto main ${MAIN_TIP:0:8} ($BEHIND commit(s) on)"
            say "$BRANCH is $BEHIND commit(s) behind main (${MAIN_TIP:0:8}) and shares no file with them: ${OWN:0:8} is moved onto main as ${P:0:8}"
        elif [ "$WANT" = "$(git rev-parse --verify --quiet "$OWN^{tree}")" ]; then
            P=$OWN
        else
            printf 'tasks: the board, as the tasks tool draws it\n\nMade by tools/merge-watch.sh on top of %s, whose board was not what the tasks tool it\npins (estate-lib %s) draws. The merge squashes this into the change.\n' \
                "${OWN:0:8}" "${TOOL_REV:0:8}" >"$RUN/push/board.msg"
            made "$OWN" "$RUN/push/board.msg"
            P=$C PUSH_NOTE="${OWN:0:8} with its board drawn on top"
        fi
    else
        # The forge holds a commit the branch does not have. It is this change all the same when it
        # sits on main's tip and holds what the branch gives there, the board aside: an earlier run
        # made it. Anything else is not this tool's to move.
        git fetch --quiet origin "refs/heads/$BRANCH" >>"$LOG" 2>&1
        git cat-file -e "$remote^{commit}" 2>/dev/null \
            || verdict 4 "STALLED: the forge's tip of $BRANCH, ${remote:0:8}, could not be fetched — nothing was done"
        P=$remote
        git merge-base --is-ancestor "$MAIN_TIP" "$remote" || main_moved
        if [ -s "$RUN/push/shared" ] || ! lay "$MAIN_TIP" "$BASE" "$OWN" || ! same_but_board "$(ig write-tree 2>>"$LOG")" "$remote"; then
            verdict 2 "REFUSED: the forge holds $BRANCH at ${remote:0:8}, and that is not ${OWN:0:8} on main's tip — the branch changed after it was pushed, or someone else pushed it; rebase the branch onto origin/main, force-push it and run this again — $(merged_note)"
        fi
        PUSH_NOTE="made from ${OWN:0:8} by an earlier run"
        say "the forge holds $BRANCH at ${P:0:8}: ${OWN:0:8} as an earlier run pushed it"
    fi
    rm -f "$RUN/push/index"
}
plan_push

# One gate at a time (THE TURN): nothing is pushed while another change is in flight.
take_turn
need_tips
if [ "$MAIN_TIP" != "$PLANNED_ON" ]; then
    git fetch --quiet origin main >>"$LOG" 2>&1
    git cat-file -e "$MAIN_TIP^{commit}" 2>/dev/null \
        || verdict 4 "STALLED: main's tip ${MAIN_TIP:0:8} could not be fetched from the forge — nothing pushed, nothing merged"
    say "main moved to ${MAIN_TIP:0:8} while this run waited: what is pushed is worked out again"
    PUSH_NOTE=""
    against_main
    plan_push
fi
turn_phase "pushing"

if [ "$remote" != "$P" ]; then
    if ! git push --quiet origin "$P:refs/heads/$BRANCH" >"$RUN/push.out" 2>&1; then
        cat "$RUN/push.out" >>"$LOG"
        verdict 2 "REFUSED: the forge did not take the push of $BRANCH ($(grep -m1 -E 'rejected|error|fatal' "$RUN/push.out" | cut -c1-140)) — nothing merged"
    fi
    until remote=$(branch_tip); do unanswered "the branch's tip" && nap; done
    [ "$remote" = "$P" ] || verdict 1 "RED: $BRANCH was pushed at ${P:0:8} and the forge's tip of it reads ${remote:0:8} — nothing merged"
    say "pushed $BRANCH at ${P:0:8}${PUSH_NOTE:+ — $PUSH_NOTE}"
fi

find_mr
[ -n "$IID" ] || open_mr
turn_phase "its merge request's gate"
t0=$(date +%s)
while :; do # right after a push the forge still shows the old head for a few seconds
    if mr_read; then
        head=$(mr '.sha // "unread"')
        [ "$head" != "$P" ] || break
        [ $(($(date +%s) - t0)) -lt "$HEAD_BOUND" ] \
            || verdict 4 "STALLED: !$IID's head is ${head:0:8}, not the pushed ${P:0:8}, ${HEAD_BOUND}s after the push — nothing merged"
        waiting "!$IID still shows ${head:0:8} as its head, not the pushed ${P:0:8}"
    else
        unanswered "the merge request"
    fi
    nap
done

GATE_FROM=$(date +%s)
until gate mr "$P"; do
    nap
    still_ours
done
say "!$IID's gate passed for ${P:0:8} (pipeline $PIPE)"
[ "$verb" != mr ] || verdict 0 "GREEN: !$IID's gate passed for $P (pipeline $PIPE) — nothing merged${PUSH_NOTE:+; the pushed commit is $PUSH_NOTE}"

PIPE_DONE=""
premerge
do_merge
landing
