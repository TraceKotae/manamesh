#!/usr/bin/env bash
# ci/merge-watch-fixture/run.sh — tools/merge-watch.sh's own gate: every ending, fired once.
#
# The watcher is code, so it gets a gate like any other ([[merge-watch]]): each way a landing
# can end is made to happen here against a throwaway forge, and the exit code and the verdict
# line are compared with what that ending documents. Nothing is real except git, jq and the
# tool: `glab` and `curl` are the stand-ins beside this file, put first on PATH, and each
# world is a bare repo that plays the forge plus a clone the tool runs in. No network, so it
# runs inside a nix build (flake.nix, checks.merge-watch-selftest) as well as at a workstation
# (`tools/merge-watch.sh --self-test`). The stand-ins get this bash as their shebang: the nix
# sandbox has no /usr/bin/env, and a stand-in that cannot start makes every "must fail" pass.
#
# The third file on that PATH is `nix`, and it is a tripwire: the tool must start no nix on an
# admin station ([[merge-watch-no-eval]]), so a call is written down and this run ends on the
# count — after it has tripped the wire once itself, to see that a call does get counted.
#
# The fourth is `tasks`, which is never on PATH: the tool draws the board with the tasks tool a
# commit pins, fetched by rev from the repo its flake.lock names, so each world pins a repo that
# holds this stand-in — and one world, in the gate, pins the tool the estate itself pins.
#
#   bash run.sh <repo root>          MW_SELFTEST_VERBOSE=1 prints each case as it passes
#   MW_QUIET_EVALUATED="<from> <until>" — what msa2, nas and kopia evaluate their quiet hours to.
#   The gate sets it (flake.nix), and the tool's reading of the module is then held to it.
#   MW_TASKS_TOOL=<path> — the tasks tool the estate's flake.lock pins (estate-lib's
#   tasks/tasks.sh). The gate sets it too, and the board it draws is then held to what the tool
#   pushes.
set -u
SRC=${1:?usage: run.sh <repo root>}
FIX=$SRC/ci/merge-watch-fixture
for t in git jq timeout sed awk comm paste realpath flock setsid; do
    command -v "$t" >/dev/null 2>&1 || { echo "merge-watch self-test: $t is not on PATH" && exit 2; }
done
[ -r "$SRC/modules/deploy-poke.nix" ] || { echo "merge-watch self-test: $SRC/modules/deploy-poke.nix is missing: the quiet hours are read off it" && exit 2; }
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export MW_NIX_CALLS=$T/nix-calls
: >"$MW_NIX_CALLS"
export GIT_AUTHOR_NAME=fixture GIT_AUTHOR_EMAIL=fixture@forge.test
export GIT_COMMITTER_NAME=fixture GIT_COMMITTER_EMAIL=fixture@forge.test
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
pass=0 fail=0 N=0 W="" RC=0 P="" C0="" TOOL=tools/merge-watch.sh # the tool, as a run finds it from the clone it runs in
ENVV=()
NOWHERE=0000000000000000000000000000000000000001 # a full sha no repo here holds

# The tasks tool the worlds pin (flake.lock's estate-lib node): a repo of its own, which the tool
# fetches by rev as it fetches the estate's. It holds the stand-in beside this file; the last
# block but one pins the copy the estate itself pins, where the gate hands that over.
lib_make() { # lib_make <bare repo to make> <the file that becomes its tasks/tasks.sh> — prints the rev
    git init -q --bare -b main "$1" && git init -q -b main "$1.work" && (
        cd "$1.work" && mkdir tasks && cp "$2" tasks/tasks.sh && git add -A && git commit -qm 'the tasks tool' && git push -q "$1" main
    ) >/dev/null 2>&1 || return 1
    git -C "$1.work" rev-parse HEAD
}
lock() { # lock <repo> <rev> — a flake.lock, in the working directory, that pins the tasks tool there
    jq -n --arg u "$1" --arg r "$2" '{nodes: {"estate-lib": {locked: {type: "git", url: $u, rev: $r}}}, version: 7}' >flake.lock
}
LIB=$T/lib.git
LIB_REV=$(lib_make "$LIB" "$FIX/tasks") || { echo "merge-watch self-test: could not build the tasks tool's repo" && exit 2; }

world() { # a fresh forge, a clone of it, and every box in sync on main's tip
    local s h
    N=$((N + 1)) W=$T/w$N ENVV=() TOOL=tools/merge-watch.sh
    mkdir -p "$W"/{bin,knobs,mrs,pipes,gatus,state,home,run} "$W"/hosts/{msa2,nas,kopia}
    for s in glab curl nix; do
        {
            printf '#!%s\n' "$BASH"
            tail -n +2 "$FIX/$s"
        } >"$W/bin/$s"
        chmod +x "$W/bin/$s"
    done
    git init -q --bare -b main "$W/origin.git"
    git init -q -b main "$W/repo"
    (
        cd "$W/repo" || exit 1
        mkdir -p tools ci docs netbird modules hosts/msa2 hosts/nas hosts/kopia
        cp "$SRC/tools/merge-watch.sh" "$SRC/tools/estate-sync.sh" tools/
        for h in msa2 nas kopia; do echo 1 >"hosts/$h/system"; done
        echo 'stages: [gate]' >ci/forge-gate.yml
        echo a >docs/a.md
        echo a >netbird/a.tf
        # the task queue: one task, the page that holds the board, and the pin of the tool that draws it
        mkdir -p docs/tasks
        echo 'One.' >docs/tasks/one.md
        printf '%s\n' '# The task queue' '' 'Prose that is this repo and nobody else.' '' '## Board' \
            '<!-- BOARD:BEGIN — generated: tools/tasks.sh board — edit task files, not this block -->' \
            '<!-- BOARD:END -->' >docs/tasks/README.md
        lock "$LIB" "$LIB_REV"
        bash "$FIX/tasks" board >/dev/null
        # The module the tool reads the quiet hours off. Its hours are on purpose not the
        # estate's: a tool that carried the numbers itself would hold at the wrong ones here.
        cat >modules/deploy-poke.nix <<'EOF'
{ lib, ... }:
{
  options.manamesh.deployPoke = {
    quietFromHourUtc = lib.mkOption {
      type = lib.types.int;
      default = 2;
      description = "Start of the window (UTC hour, inclusive).";
    };

    quietUntilHourUtc = lib.mkOption {
      type = lib.types.int;
      default = 5;
      description = "End of the quiet window (UTC hour, exclusive).";
    };
  };
}
EOF
        git add -A && git commit -qm 'the estate' && git remote add origin "$W/origin.git" && git push -q origin main main:deploy
    ) || { echo "merge-watch self-test: could not build a world" && exit 2; }
    C0=$(git -C "$W/repo" rev-parse HEAD)
    # main's own pipeline for that commit, green: the gate's record of what every box runs
    mkdir -p "$W/pipes/99"
    echo "$C0" >"$W/pipes/99/sha"
    echo main >"$W/pipes/99/ref"
    echo success >"$W/pipes/99/seq"
    : >"$W/pipes/99/kind"
    date +%s >"$W/pipes/99/created"
    for h in msa2 nas kopia; do
        echo "$C0" >"$W/hosts/$h/applied"
        : >"$W/hosts/$h/staged"
        : >"$W/hosts/$h/quarantined"
        echo apply:1 >"$W/hosts/$h/mode"
        echo true >"$W/hosts/$h/live"
        echo ok >"$W/gatus/$h"
    done
}
change() { # change <branch> <file>… — a commit on <branch> (cut from main when new); main stays checked out
    local b=$1 f
    shift
    (
        cd "$W/repo" || exit 1
        git switch -q "$b" 2>/dev/null || git switch -qc "$b"
        for f in "$@"; do
            mkdir -p "$(dirname "$f")"
            echo "$RANDOM$RANDOM" >>"$f"
        done
        git add -A && git commit -qm "change $*" && git switch -q main
    ) || { echo "merge-watch self-test: could not commit on $b" && exit 2; }
    P=$(git -C "$W/repo" rev-parse "refs/heads/$b")
}
foreign() { # foreign <file> — someone else's commit reaches the forge's main
    [ -d "$W/other" ] || git clone -q "$W/origin.git" "$W/other"
    (cd "$W/other" && git pull -q origin main && echo "$RANDOM" >>"$1" && git add -A && git commit -qm "someone else: $1" && git push -q origin main:main) \
        || { echo "merge-watch self-test: could not land a foreign commit" && exit 2; }
}
on() { # on <branch> <commands> — a commit on <branch> (cut from main when new) made by <commands>, run in the clone; main stays checked out
    local b=$1
    shift
    (
        cd "$W/repo" || exit 1
        git switch -q "$b" 2>/dev/null || git switch -qc "$b"
        eval "$*" && git add -A && git commit -qm "$*" && git switch -q main
    ) || { echo "merge-watch self-test: could not commit on $b: $*" && exit 2; }
    P=$(git -C "$W/repo" rev-parse "refs/heads/$b")
}
foreign_do() { # foreign_do <commands> — someone else's commit, made by <commands>, reaches the forge's main
    [ -d "$W/other" ] || git clone -q "$W/origin.git" "$W/other"
    (cd "$W/other" && git pull -q origin main && eval "$*" && git add -A && git commit -qm "someone else: $*" && git push -q origin main:main) \
        || { echo "merge-watch self-test: could not land a foreign commit: $*" && exit 2; }
}
next_pipe() { # $NP: the forge stand-in's next pipeline number, taken
    # it numbers its pipelines from 100 and keeps the next number in a knob, which a fresh world
    # has not got: absent is 100, and a knob that cannot be read is no number
    NP=100
    if [ -e "$W/knobs/next-pipe" ]; then
        NP=$(cat "$W/knobs/next-pipe") || { echo "merge-watch self-test: could not read the forge stand-in's next pipeline number" && exit 2; }
    fi
    echo $((NP + 1)) >"$W/knobs/next-pipe"
}
settle() { # what the forge's main holds now has landed: deploy and every box are on its tip, and the gate keeps its record
    local t h
    t=$(forge rev-parse refs/heads/main)
    forge update-ref refs/heads/deploy "$t"
    next_pipe
    mkdir -p "$W/pipes/$NP"
    echo "$t" >"$W/pipes/$NP/sha"
    echo main >"$W/pipes/$NP/ref"
    echo success >"$W/pipes/$NP/seq"
    : >"$W/pipes/$NP/kind"
    date +%s >"$W/pipes/$NP/created"
    for h in msa2 nas kopia; do echo "$t" >"$W/hosts/$h/applied"; done
}
# other <iid> <file> <its gate's statuses> [<main's statuses, once it merges itself>] — someone
# else's open merge request into main, cut from main's tip: its gate steps at each read of the
# project's pipelines (the turn's read), and with the fourth it merges itself once green.
other() {
    local iid=$1 b=other$1 sha
    [ -d "$W/someone" ] || git clone -q "$W/origin.git" "$W/someone"
    (cd "$W/someone" && git fetch -q origin && git checkout -q -B "$b" origin/main && echo "$RANDOM" >>"$2" \
        && git add -A && git commit -qm "someone else's: $2" && git push -q origin "$b") \
        || { echo "merge-watch self-test: could not open someone else's merge request" && exit 2; }
    sha=$(forge rev-parse "refs/heads/$b")
    mkdir -p "$W/mrs/$iid"
    echo opened >"$W/mrs/$iid/state"
    echo "$b" >"$W/mrs/$iid/branch"
    echo "someone else's" >"$W/mrs/$iid/title"
    : >"$W/mrs/$iid/other"
    date +%s >"$W/mrs/$iid/updated"
    [ -z "${4-}" ] || echo "$4" >"$W/mrs/$iid/merge-when-green"
    next_pipe
    mkdir -p "$W/pipes/$NP"
    echo "$sha" >"$W/pipes/$NP/sha"
    echo mr >"$W/pipes/$NP/ref"
    echo "$iid" >"$W/pipes/$NP/iid"
    # shellcheck disable=SC2086 # the word-splitting is the point: one status a line
    printf '%s\n' $3 >"$W/pipes/$NP/seq"
    : >"$W/pipes/$NP/kind"
    date +%s >"$W/pipes/$NP/created"
    : >"$W/pipes/$NP/tick"
}
pipe_for() { # pipe_for <mr|main> <iid or sha> — the stand-in's newest pipeline of that merge request, or on main for that commit
    local d id=""
    for d in "$W"/pipes/*/; do
        case $1 in
            mr) [ "$(cat "$d/ref")" = mr ] && [ "$(cat "$d/iid" 2>/dev/null)" = "$2" ] || continue ;;
            main) [ "$(cat "$d/ref")" = main ] && [ "$(cat "$d/sha")" = "$2" ] || continue ;;
        esac
        id=$(basename "$d")
    done
    printf '%s' "$id"
}
order() { # order <event> <event> — "before" when the forge stand-in did the first before the second
    local a b
    a=$(grep -n -m 1 -F -- "$1" "$W/events" | cut -d: -f1)
    b=$(grep -n -m 1 -F -- "$2" "$W/events" | cut -d: -f1)
    if [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]; then echo before; else echo "not before: '$1' at ${a:-never}, '$2' at ${b:-never}"; fi
}
clone2() { # a second clone of the forge, where a second session works
    git clone -q "$W/origin.git" "$W/repo2" || { echo "merge-watch self-test: could not make a second clone" && exit 2; }
}
change2() { # change2 <branch> <file> — a commit on <branch> in the second clone, cut from its main
    (cd "$W/repo2" && git switch -qc "$1" && echo "$RANDOM$RANDOM" >>"$2" && git add -A \
        && git commit -qm "change $2 (the second clone)" && git switch -q main) \
        || { echo "merge-watch self-test: could not commit in the second clone" && exit 2; }
}
declare -A BG=()
run_bg() { # run_bg <tag> <clone> <arguments…> — the tool in the background in that clone, as run() runs it
    # in a process group of its own, so a kill on purpose takes its children with it: a stand-in
    # call it left running would go on writing the world
    local tag=$1 dir=$2
    shift 2
    (
        cd "$dir" || exit 1
        setsid -w env PATH="$W/bin:$PATH" HOME="$W/home" MW_WORLD="$W" MW_STATE_DIR="$W/state" MW_ORIGIN_URL="$W/origin.git" \
            HUB_API=http://hub.test/api/host MW_GATUS=http://gatus.test/endpoints \
            MW_POLL_S=0 MW_CREATE_PAUSE_S=0 MW_CEILING_S=60 MW_HOUR_UTC=12 XDG_RUNTIME_DIR="$W/run" "${ENVV[@]}" \
            timeout 300 bash "$TOOL" "$@" >"$W/out-$tag" 2>"$W/err-$tag"
        echo $? >"$W/rc-$tag"
    ) 2>"$W/bg-$tag" & # the shell's own word when a run is killed on purpose stays out of the report
    BG[$tag]=$!
}
collect() { # collect <tag> — wait for that run: its exit code in RC, its stdout in $W/out, as run() leaves them
    wait "${BG[$1]}"
    RC=$(cat "$W/rc-$1") || RC=unread
    cp "$W/out-$1" "$W/out"
    cp "$W/err-$1" "$W/err"
}
seen() { # seen <text> <glob> — wait, up to 60 s, until a run has got that far; 1 if it never does
    # the glob is expanded at every look: a run's log may not exist yet when the wait starts
    local text=$1 glob=$2 n=0
    # shellcheck disable=SC2086 # the expansion is the point: a glob, read afresh each time
    until cat $glob 2>/dev/null | grep -qF -- "$text"; do
        n=$((n + 1))
        [ "$n" -lt 600 ] || return 1
        sleep 0.1
    done
}
logs() { cat "$W"/state/*/log 2>/dev/null; } # every run's log in this world
never() { fail=$((fail + 1)) && printf 'WRONG %s\n' "$1"; } # a wait that never ended counts as wrong, never as a pass
pushed() { forge rev-parse --verify --quiet "refs/heads/$1" || echo absent; } # the forge's tip of a branch
knob() { echo "$2" >"$W/knobs/$1"; }
forge() { git -C "$W/origin.git" "$@"; }
calls() { grep -c -- "$1" "$W/calls" 2>/dev/null || true; }
run() { # run <arguments…> — the tool, in the world's clone, against the stand-ins; 300 s at most, since
    # inside its turn its own ceiling stops and a world that never lets go would hold the build for ever
    (
        cd "$W/repo" || exit 1
        env PATH="$W/bin:$PATH" HOME="$W/home" MW_WORLD="$W" MW_STATE_DIR="$W/state" MW_ORIGIN_URL="$W/origin.git" \
            HUB_API=http://hub.test/api/host MW_GATUS=http://gatus.test/endpoints \
            MW_POLL_S=0 MW_CREATE_PAUSE_S=0 MW_CEILING_S=30 MW_HOUR_UTC=12 XDG_RUNTIME_DIR="$W/run" "${ENVV[@]}" \
            timeout 300 bash "$TOOL" "$@"
    ) >"$W/out" 2>"$W/err"
    RC=$?
}
sync() { (cd "$W/repo" && env PATH="$W/bin:$PATH" MW_WORLD="$W" HUB_API=http://hub.test/api/host bash tools/estate-sync.sh) 2>&1; }
# check <name> <exit code> <text the verdict line carries> [<text on stdout anywhere>] [<text in the log>]
# The fifth is how "this was waited on, never judged" is proven without a clock: the world
# resolves after a set number of reads, the run ends LANDED, and its log holds the waiting line.
check() {
    local name=$1 want=$2 text=$3 also=${4-} waited=${5-} last
    last=$(tail -n 1 "$W/out")
    if [ "$RC" = "$want" ] && [[ $last == *"$text"* ]] && { [ -z "$also" ] || grep -qF -- "$also" "$W/out"; } \
        && { [ -z "$waited" ] || cat "$W"/state/*/log 2>/dev/null | grep -qF -- "$waited"; }; then
        pass=$((pass + 1))
        [ "${MW_SELFTEST_VERBOSE:-0}" != 1 ] || printf 'ok    %-58s %s\n' "$name" "${last:0:120}"
    else
        fail=$((fail + 1))
        printf 'WRONG %s\n      exit %s, wanted %s, with "%s" on the verdict line%s%s\n' "$name" "$RC" "$want" "$text" \
            "${also:+ and \"$also\" on stdout}" "${waited:+ and \"$waited\" in the log}"
        sed 's/^/      out| /' "$W/out"
        tail -n 4 "$W/err" | sed 's/^/      err| /'
        cat "$W"/state/*/log 2>/dev/null | tail -n 14 | sed 's/^/      log| /'
    fi
    rm -rf "$W"/state/*
}
is() { # is <name> <got> <want>
    if [ "$2" = "$3" ]; then
        pass=$((pass + 1))
        [ "${MW_SELFTEST_VERBOSE:-0}" != 1 ] || printf 'ok    %s\n' "$1"
    else
        fail=$((fail + 1))
        printf 'WRONG %s\n      got:  %s\n      want: %s\n' "$1" "$2" "$3"
    fi
}

# ---- the tripwire: a call to nix is counted, so the count this run ends on can be believed ----
world
"$W/bin/nix" eval --json 'the wire, tripped on purpose' >/dev/null 2>&1
is "the tripwire: a call to nix fails" "$?" 1
is "  …and is written down" "$(wc -l <"$MW_NIX_CALLS")" 1
: >"$MW_NIX_CALLS"

# ---- arguments: anything it does not understand is refused, and nothing is touched --------
world
long=$(printf 'x%.0s' {1..256})
dashes=$(printf '—%.0s' {1..200}) # 600 bytes, 200 characters: the forge counts characters
while IFS='|' read -r args text; do
    # shellcheck disable=SC2086 # the word-splitting is the point: each row is an argument list
    run $args
    check "arguments: ${args:0:60}" 2 "$text"
    is "  …a refusal, by its first word" "$(cut -c1-9 "$W/out")" "REFUSED: "
done <<EOF
|no command
bogus|unknown command 'bogus'
land|'land' needs a branch
watch|'watch' needs a full sha
watch abc123|watch takes the full 40-character sha
watch ${NOWHERE%1}Z|is not a sha
land main|'main' is not a branch to land
land deploy|'deploy' is not a branch to land
land b --bogus|unknown argument '--bogus'
land b --title|--title needs a value
mr b --all|'mr' does not take --all
mr b --message $W/out|'mr' does not take --message
watch $NOWHERE --title x|'watch' does not take --title
land b --ceiling soon|--ceiling is whole seconds
land b --description $W/absent|--description: cannot read
land b --message $W/absent|--message: '$W/absent' is missing or empty
land b --title $long|longer than the 255 characters
land b --title $dashes|there is no local branch 'b'
--self-test extra|--self-test takes no argument
land nosuchbranch|there is no local branch 'nosuchbranch'
EOF
is "arguments: one line on stdout, the usage on stderr" "$(wc -l <"$W/out") $(grep -c '^usage:' "$W/err")" "1 0"
run bogus
is "arguments: a refusal prints the usage on stderr" "$(grep -c '^usage:' "$W/err")" 1
ENVV=(MW_ORIGIN_URL=https://elsewhere.test/other.git)
change feature docs/a.md
run land feature --title t
check "a repo that is not manamesh on the forge" 2 "REFUSED: this lands architecture/manamesh"

# ---- the green path --------------------------------------------------------------------------
world
change feature hosts/msa2/system
run land feature --title 'msa2: one commit'
check "land: one commit, msa2 only" 0 "LANDED: !7 as $P" "msa2 applied (seen "
is "  …the verdict is the only line on stdout" "$(wc -l <"$W/out")" 1
is "  …and nothing on stderr without --progress" "$(wc -c <"$W/err")" 0
is "  …nas and kopia are not awaited" "$(grep -c 'nas, kopia not awaited: this change does not alter their system' "$W/out")" 1
is "  …on the gate's word: two of its logs were read, the commit's and the one the boxes run" "$(calls '/jobs/.*/trace$')" 2
is "  …exactly one merge call" "$(calls 'PUT .*/merge$')" 1
is "  …no CI lint for a change that leaves the gate's config alone" "$(calls 'POST .*/ci/lint')" 0
is "  …main fast-forwarded to the pushed commit" "$(forge rev-parse main)" "$P"
is "  …the branch left the forge" "$(forge rev-parse --verify --quiet refs/heads/feature || echo gone)" gone
run land feature
check "land again after it landed: picked up, nothing sent twice" 0 "LANDED: !7 as $P"
is "  …still one merge call" "$(calls 'PUT .*/merge$')" 1
is "  …the branch was not pushed back" "$(forge rev-parse --verify --quiet refs/heads/feature || echo gone)" gone
run mr feature
check "mr on a merged branch" 2 "REFUSED: !7 is already merged, as $P"
run watch "$P"
check "watch: a commit that has landed" 0 "LANDED: $P — "
run watch "$NOWHERE"
check "watch: a commit the forge does not have" 2 "REFUSED: the forge has no commit $NOWHERE"
change elsewhere docs/a.md
git -C "$W/repo" push -q origin elsewhere
run watch "$P"
check "watch: a commit that is not on main" 2 "REFUSED: $P is not on main"
run land feature --progress
is "--progress: the steps go to stderr, the verdict stays alone on stdout" "$(wc -l <"$W/out") $(grep -c 'awaited: msa2' "$W/err")" "1 1"
rm -rf "$W"/state/*

world
change feature hosts/msa2/system
change feature docs/a.md
printf 'hub: the squash subject\n\nIts body.\n' >"$W/msg"
run land feature --title 'hub: two commits' --message "$W/msg"
S=$(forge rev-parse main)
check "land: two commits are squashed into one" 0 "LANDED: !7 as $S"
is "  …the squash commit is not the branch's head" "$([ "$S" != "$P" ] && echo differs)" differs
is "  …and --message is its message" "$(forge log -1 --format=%s main)" "hub: the squash subject"

# The forge squashes under the merge request's title alone when it is given no message — one
# commit included — and the commit's body and trailers are then gone for good.
world
(
    cd "$W/repo" && git switch -qc feature && echo more >>docs/a.md && git add -A \
        && git commit -qm "$(printf 'docs: the commit says this\n\nA body the landing must keep.\n\nCo-Authored-By: someone <someone@forge.test>')" \
        && git switch -q main
) || exit 2
P=$(git -C "$W/repo" rev-parse refs/heads/feature)
run land feature --title 'docs: the merge request says something else'
check "one commit keeps its own message, whatever the title says" 0 "LANDED: !7 as $P"
is "  …its subject, body and trailer are on main" "$(forge log -1 --format=%B main | grep -c -E '^docs: the commit says this$|^A body the landing must keep\.$|^Co-Authored-By: someone')" 3

world
change feature docs/a.md
change feature docs/a.md
run land feature --title t
check "several commits and no --message: refused before anything is pushed" 2 "REFUSED: feature has 2 commits and no --message" "nothing pushed"
is "  …nothing pushed" "$(forge rev-parse --verify --quiet refs/heads/feature || echo absent)" absent
run mr feature --title t
check "  …and mr, which merges nothing, asks for none" 0 "GREEN"

world
change feature hosts/msa2/system
run mr feature --title 'msa2: gate only'
check "mr: the gate's verdict, nothing merged" 0 "GREEN: !7's gate passed for $P" "nothing merged"
is "  …no merge call" "$(calls 'PUT .*/merge$')" 0
run mr feature
check "mr again: finds its merge request, opens no second one" 0 "GREEN: !7's gate passed for $P"
is "  …one merge request opened" "$(calls 'POST .*/merge_requests$')" 1

# ---- which boxes ---------------------------------------------------------------------------
world
change feature hosts/nas/system
echo apply:3 >"$W/hosts/nas/mode"
run land feature --title 'nas: a change'
check "a change to nas waits for nas" 0 "LANDED" "nas applied (seen "
is "  …and not for kopia" "$(grep -c 'kopia not awaited' "$W/out")" 1

world
change feature docs/a.md
run land feature --title 'docs' --all
check "--all waits for all three" 0 "LANDED" "kopia applied (seen "
is "  …and asks the gate nothing" "$(calls '/jobs/.*/trace$')" 0

# A record the tool cannot read is never taken for "no change": the box is awaited, and the line
# says which commit's record was missing. A nix that words its lines differently is one way there.
world
change feature docs/a.md
knob gate-log "reworded:$P"
run land feature --title 'docs'
check "the gate's log does not hold the commit's systems: its boxes are awaited" 0 "LANDED" "nas, kopia awaited: the gate's record of ${P:0:8} is unread"

world
change feature docs/a.md
knob gate-log "reworded:$C0"
run land feature --title 'docs'
check "…nor the systems of the commit a box runs: awaited again" 0 "LANDED" "nas, kopia awaited: the gate's record of ${C0:0:8} is unread"

world
change feature docs/a.md
knob gate-log "other:$P"
run land feature --title 'docs'
check "a path in the log that is not that box's system is no record of it" 0 "LANDED" "nas, kopia awaited: the gate's record of ${P:0:8} is unread"

world
change feature docs/a.md
echo "$NOWHERE" >"$W/hosts/nas/applied"
echo apply:2 >"$W/hosts/nas/mode"
knob gate-log "reworded:$C0"
run land feature --title 'docs' --anyway
check "two boxes awaited for two reasons: each is named with its own" 0 "LANDED" "nas awaited: the gate's record of ${NOWHERE:0:8} is unread, kopia awaited: the gate's record of ${C0:0:8} is unread"

world
change feature docs/a.md
echo 8 >"$W/hosts/kopia/dark"
run land feature --title 'docs' --all --anyway
check "a box with no live row is unread until it has one" 0 "LANDED" "kopia applied (seen " "kopia (no live row in the feed)"

world
change feature netbird/a.tf
run land feature --title 'mesh: a policy'
check "what the boxes do not speak for is named" 0 "LANDED" "not watched: forgebee's reconcile, every 30 min"

world
change feature control/watchpi/gatus/config.yaml
run land feature --title 'gatus: a row'
check "Gatus's config is wallbee's fetch to read, not the applier's" 0 "LANDED" "not watched: wallbee's fetch, which Gatus reads, every 30 min"

world
change feature secrets/netbird-token.yaml
run land feature --title 'mesh: the token'
check "a file both boxes read names both" 0 "LANDED" "not watched: forgebee's reconcile, every 30 min, wallbee's fetch, which Gatus reads, every 30 min"

world
change feature docs/a.md
run land feature --title 'docs'
check "a change neither reads names neither" 0 "LANDED" "merged"
if grep -qF "not watched" "$W/out"; then
    fail=$((fail + 1))
    printf 'FAIL  %-58s %s\n' "a docs change is said to be unwatched" "$(tail -n 1 "$W/out")"
fi

# ---- before the push -------------------------------------------------------------------------
world
change feature ci/forge-gate.yml
knob lint invalid
run land feature --title t
check "a gate config that fails the forge's lint" 2 "REFUSED: ci/forge-gate.yml does not pass the forge's CI lint" "scirpt"
is "  …nothing pushed" "$(forge rev-parse --verify --quiet refs/heads/feature || echo absent)" absent
knob lint valid
run land feature --title t
check "a gate config that passes it lands" 0 "LANDED"

world
change feature docs/a.md
run land feature
check "no merge request and no title to open one with" 2 "REFUSED: feature has no open merge request, and there is no --title"

world
change feature docs/a.md
knob create-400 2
run land feature --title t
check "the forge not having the branch yet: the create is tried again" 0 "LANDED"
is "  …three creates" "$(calls 'POST .*/merge_requests$')" 3

world
change feature docs/a.md
knob create-fail 422
run land feature --title t
check "a create the forge refuses is read back, never believed" 2 "REFUSED: the forge opened no merge request for feature (HTTP 422"

world
change feature docs/a.md
run mr feature --title t
knob dup-mr yes
run land feature
check "two open merge requests for one branch" 2 "REFUSED: feature has more than one open merge request into main (!7, !8)"

# ---- the pushed commit, and no other ----------------------------------------------------------
world
change feature docs/a.md
run mr feature --title t
old=$P
change feature docs/a.md
echo "$old" >"$W/mrs/7/prevhead"
knob head-lag 3
knob mr-pipe 'running failed'
run mr feature
check "a stale head: the old commit's green is not the new commit's verdict" 1 "RED: the merge request's gate — !7 pipeline 101 is failed at ref-lint" "nothing merged"

world
change feature docs/a.md
knob mr-pipe failed
run mr feature --title t
check "a red gate (for the next case)" 1 "RED: the merge request's gate"
old=$P
change feature docs/a.md
echo "$old" >"$W/mrs/7/prevhead"
knob head-lag 3
knob mr-pipe success
run mr feature
check "a stale head, the other way: the old commit's red is not the new one's" 0 "GREEN: !7's gate passed for $P"

world
change feature docs/a.md
run mr feature --title t
change feature docs/a.md
knob head-lag all
ENVV=(MW_HEAD_BOUND_S=1)
run mr feature
check "the merge request never shows the pushed commit" 4 "STALLED: !7's head is"

world
change feature docs/a.md
knob mr-pipe running
knob move-head-after 3
run land feature --title t
check "someone pushes to the branch while its gate runs" 2 "REFUSED: !7's head moved to" "nothing merged"

# ---- the merge request's gate ---------------------------------------------------------------
world
change feature docs/a.md
knob mr-pipe running
knob mr-jobs failed-early
run land feature --title t
check "a job fails while the pipeline still runs: red at once" 1 "RED: the merge request's gate — !7 pipeline 100 is still running, and already failed at ref-lint; nothing merged" "reflint: FAIL"
is "  …the excerpt is the job's own output, not the runner's epilogue" "$(grep -c 'Job failed\|section_' "$W/out")" 0
is "  …the verdict is the last line, evidence above it" "$(tail -n 1 "$W/out" | cut -c1-4) $(head -n 1 "$W/out" | cut -c1-10)" "RED:   ref-lint"
is "  …no merge call" "$(calls 'PUT .*/merge$')" 0

for st in canceled skipped; do
    world
    change feature docs/a.md
    knob mr-pipe "$st"
    run land feature --title t
    check "a $st pipeline" 1 "RED: the merge request's gate — !7 pipeline 100 is $st"
done

world
change feature docs/a.md
knob mr-pipe failed
knob mr-jobs no-jobs
knob yaml-errors 'jobs config should contain at least one visible job'
run land feature --title t
check "a pipeline that failed with no jobs: the CI config" 1 "RED: the merge request's gate" "the CI config did not load (yaml_errors: jobs config should contain"

world
change feature docs/a.md
knob mr-jobs allowed
run mr feature --title t
check "a job that may fail does not red the gate" 0 "GREEN"

world
change feature docs/a.md
knob mr-pipe 'running running success'
knob mr-jobs runner-blip
run mr feature --title t
check "a job the runner lost is retried by the gate, and is no verdict" 0 "GREEN"

world
change feature docs/a.md
knob mr-pipe manual
run mr feature --title t
check "a pipeline waiting for a hand" 1 "is waiting for a manual action"

world
change feature docs/a.md
knob mr-pipe hatching
run mr feature --title t
check "a pipeline state it does not know is not waited on" 1 "in a state this tool does not know ('hatching')"

world
change feature docs/a.md
knob no-mr-pipe yes
ENVV=(MW_NOPIPE_BOUND_S=1)
run mr feature --title t
check "the forge makes no pipeline" 4 "STALLED: the forge has made no pipeline for ${P:0:8}"

world
change feature docs/a.md
knob mr-pipe pending
knob mr-jobs no-runner
knob pipe-age 4000
run mr feature --title t
check "no runner takes a job" 4 "STALLED: no job of pipeline 100 has started in 66 min"

# ---- a forge that does not answer -------------------------------------------------------------
world
change feature docs/a.md
knob forge-down all
ENVV=(MW_CEILING_S=1)
run land feature --title t
check "a dark forge is unread, never a verdict" 6 "UNFINISHED: the forge is not answering" "nothing merged"

world
change feature docs/a.md
knob forge-down 7
run land feature --title t
is "a forge that comes back: its seven dark reads are two lines in the log, the waiting line between, and a count" \
    "$(logs | grep -c 'forge unread') $(logs | grep -c 'the line above, 5 more time(s)')" "2 1"
check "  …and the landing goes on" 0 "LANDED"

world
change feature docs/a.md
knob forge-auth yes
run land feature --title t
check "a forge that says no" 2 "REFUSED: the forge answered HTTP 401" "is glab logged in"

# ---- before the merge -------------------------------------------------------------------------
world
change feature docs/a.md
echo "$NOWHERE" >"$W/hosts/nas/applied"
echo stuck >"$W/hosts/nas/mode"
ENVV=(MW_HOLD_S=1)
run land feature --title t
check "the estate is not in sync: held, nothing merged" 3 "HELD: the estate is not in sync" "WARN: nas: applied 0000000"
is "  …no merge call" "$(calls 'PUT .*/merge$')" 0
echo quarantine:0 >"$W/hosts/msa2/mode"
ENVV=()
run land feature --anyway
check "--anyway merges all the same, and what follows is still watched" 1 "RED: msa2 rolled" "merged as" "--anyway: merging without waiting for the estate"
is "  …one merge call" "$(calls 'PUT .*/merge$')" 1

world
change feature docs/a.md
echo "$NOWHERE" >"$W/hosts/nas/applied"
echo apply:2 >"$W/hosts/nas/mode"
run land feature --title t
check "a box that is still applying the previous change is waited for" 0 "LANDED"

world
change feature docs/a.md
ENVV=(MW_HOUR_UTC=4)
run land feature --title t
check "quiet hours: held, with the hours the module declares" 3 "HELD: the boxes apply nothing between 02:00 and 05:00 UTC" "nothing merged"
run land feature --anyway
check "quiet hours, --anyway" 0 "LANDED"

world
change feature docs/a.md
ENVV=(MW_HOUR_UTC=2)
run land feature --title t
check "quiet hours begin with their first hour" 3 "HELD: the boxes apply nothing between 02:00 and 05:00 UTC"
is "  …no merge call" "$(calls 'PUT .*/merge$')" 0

world
change feature docs/a.md
ENVV=(MW_HOUR_UTC=5)
run land feature --title t
check "…and are over at their end hour: a merge at 05:00 is not held" 0 "LANDED" "" "quiet hours: 02:00–05:00 UTC"

# A module the tool can no longer read the two defaults off: it does not hold, and says so on
# the line. The gate is where this is caught on the estate — the last block of this file.
world
(
    cd "$W/repo" && git switch -qc feature && sed -i 's/default = \([0-9]*\);/default = quiet.h\1;/' modules/deploy-poke.nix \
        && git add -A && git commit -qm 'the module, its defaults no longer numbers' && git switch -q main
) || exit 2
P=$(git -C "$W/repo" rev-parse refs/heads/feature)
ENVV=(MW_HOUR_UTC=4)
run land feature --title t
check "quiet hours it cannot read: not held, and the line says so" 0 "LANDED" "the boxes' quiet hours are unread, so a merge inside them is not held"

world
change feature docs/a.md
knob dms draft_status
run land feature --title t
check "a draft: the forge's own word, never merge_status" 2 "REFUSED: the forge will not merge !7: draft_status"

# ---- the merge --------------------------------------------------------------------------------
world
change feature docs/a.md
knob merge race
run land feature --title t
check "main moved between the gate and the merge" 2 "REFUSED: main moved — feature is 1 commit(s) behind main" "nothing merged"

world
change feature docs/a.md
knob merge refuse:discussions_not_resolved
run land feature --title t
check "the forge refuses the merge: its reason, verbatim" 2 "REFUSED: the forge refused to merge !7 (HTTP 405): discussions_not_resolved — nothing merged"

world
change feature docs/a.md
knob merge lost-reply
run land feature --title t
check "the merge's answer is lost and it merged: read, not sent again" 0 "LANDED"
is "  …one merge call" "$(calls 'PUT .*/merge$')" 1

world
change feature docs/a.md
knob merge dark-once
run land feature --title t
check "the merge call never arrives: still open, so it is sent again" 0 "LANDED"
is "  …two merge calls" "$(calls 'PUT .*/merge$')" 2

world
change feature docs/a.md
knob merge no-move
ENVV=(MW_MOVE_BOUND_S=1)
run land feature --title t
check "merged, says the forge, and main never moved" 1 "RED: !7 reads merged as ${P:0:8}, and main is still at ${C0:0:8}"

# ---- main's gate and deploy ---------------------------------------------------------------------
world
change feature docs/a.md
knob main-pipe 'running failed'
run land feature --title t
check "main's gate goes red" 1 "RED: main's gate — pipeline 101 is failed at ref-lint; merged as ${P:0:8}, and deploys are paused" "reflint: FAIL"

world
change feature docs/a.md
knob advance no
ENVV=(MW_DEPLOY_BOUND_S=1)
run land feature --title t
check "a green gate that does not move deploy" 1 "RED: main's gate is green (pipeline 101) and deploy is still ${C0:0:8}"

world
change feature docs/a.md
knob merge on-top
run land feature --title t
check "another change lands on top: its pipeline is followed, deploy carries ours" 0 "LANDED: !7 as $P"
is "  …main's tip is the other commit" "$([ "$(forge rev-parse main)" != "$P" ] && echo other)" other
run watch "$P"
check "  …and its own pipeline, buried by the next, holds no record of it: the boxes are awaited" 0 "LANDED: $P" "nas, kopia awaited: the gate's record of ${P:0:8} is unread"

world
change feature docs/a.md
knob merge on-top
knob main-pipe failed
run land feature --title t
check "…and that pipeline goes red" 1 "RED: main's gate — pipeline 102, for " "which landed on top"

# ---- the boxes ----------------------------------------------------------------------------------
world
change feature docs/a.md
echo quarantine:1 >"$W/hosts/msa2/mode"
run land feature --title t
check "a box rolls it back" 1 "RED: msa2 rolled ${P:0:8} back and quarantined it — merged as ${P:0:8}"

world
change feature docs/a.md
echo "$C0" >"$W/hosts/msa2/quarantined"
echo apply:2 >"$W/hosts/msa2/mode"
run land feature --title t --anyway
check "a leftover quarantine of an older commit is not this landing's" 0 "LANDED"

world
change feature docs/a.md
echo stage:1 >"$W/hosts/msa2/mode"
run land feature --title t
check "a box stages it" 5 "STAGED: msa2 staged it and a reboot is owed" "merged as"

world
change feature docs/a.md
echo stuck >"$W/hosts/msa2/mode"
echo 'red:state-mismatch-applied-0123abcd-target-{tip}' >"$W/gatus/msa2"
run land feature --title t
check "a box pushes a failed verdict that names the commit" 1 "RED: msa2 pushed a failed deploy verdict: state-mismatch-applied-0123abcd-target-${P:0:8}"

world
change feature docs/a.md
echo stuck >"$W/hosts/msa2/mode"
echo 'red:preflight-deferred-gitlab-backup-{tip}' >"$W/gatus/msa2"
run land feature --title t
check "a box defers it at its pre-switch check" 4 "STALLED: msa2 deferred it at its pre-switch check"

for spec in 'red-old:quarantined-{tip}-see-journalctl' 'red:quarantined-0123abcd-see-journalctl' down; do
    world
    change feature docs/a.md
    echo apply:4 >"$W/hosts/msa2/mode"
    echo "$spec" >"$W/gatus/msa2"
    run land feature --title t
    check "a red that is older than the merge, names another commit, or is unread ($spec)" 0 "LANDED" "" "the boxes: msa2 (applied ${C0:0:8})"
done

world
change feature docs/a.md
echo apply:4 >"$W/hosts/msa2/mode"
knob busy yes
run land feature --title t
check "a box that is still applying says so" 0 "LANDED" "" "the boxes: msa2 (applied ${C0:0:8}, its apply is running)"

world
foreign docs/a.md
knob feed-garbage 6
run watch "$(forge rev-parse main)"
check "a hub that answers with something that is not the feed is unread" 0 "LANDED" "" "the hub's feed is unread"

world
change feature docs/a.md
echo stuck >"$W/hosts/msa2/mode"
ENVV=(MW_CEILING_S=15 MW_POLL_S=1)
run land feature --title t
check "the ceiling: nothing is wrong, and the line says where the landing stands" 6 "UNFINISHED: the boxes: msa2 (applied ${C0:0:8}) — merged as ${P:0:8}; the run's 15s are up, run the same command again"

world
change feature docs/a.md
knob feed-down 6
run land feature --title t --anyway
check "a hub that comes back: unread never became a verdict" 0 "LANDED" "nas, kopia awaited: the running commit is unread"

world
change feature docs/a.md
knob feed frozen
ENVV=(MW_FROZEN_S=1)
run land feature --title t
check "the feed answers and its own stamp never moves" 1 "RED: the hub's feed froze" "merged as"

for poke in 200 429 none; do
    world
    change feature docs/a.md
    echo stuck >"$W/hosts/msa2/mode"
    knob poke "$poke"
    ENVV=(MW_LATE_S=0 MW_HOST_BOUND_S=1)
    run land feature --title t
    case $poke in
        200) text="the forge's poke was delivered at" ;;
        429) text="the forge's poke got HTTP 429 at" ;;
        none) text="the forge sent no poke for it" ;;
    esac
    check "a box that never applies: what became of its poke ($poke)" 4 "STALLED: 0 min after deploy moved, still waiting on msa2 (applied ${C0:0:8}); $text"
done

# ---- what gets pushed: a branch behind main ---------------------------------------------------
# The forge merges only what sits on main's tip. A branch cut before another change landed is
# moved there by the tool when the two share no file: one commit, main's tree with the branch's
# files laid over it. The session's own branch, checkout and files are never touched.
world
change feature docs/a.md
foreign netbird/a.tf
settle
M=$(forge rev-parse main)
run land feature --title t
S=$(forge rev-parse main)
check "behind main, no shared file: moved onto main and landed" 0 "LANDED: !7 as $S" "the pushed commit was made from ${P:0:8}, moved onto main ${M:0:8} (1 commit(s) on)"
is "  …one commit on main's tip, and not the branch's own" "$(forge rev-parse "$S^") $([ "$S" != "$P" ] && echo made)" "$M made"
is "  …the branch's file laid over main's, and main's kept" "$(forge rev-parse "$S:docs/a.md") $(forge rev-parse "$S:netbird/a.tf")" "$(git -C "$W/repo" rev-parse "$P:docs/a.md") $(forge rev-parse "$M:netbird/a.tf")"
is "  …its message and its author are the branch's" "$(forge log -1 --format='%s|%an' "$S")" "change docs/a.md|fixture"
is "  …the session's branch, checkout and files are as they were" "$(git -C "$W/repo" rev-parse refs/heads/feature) $(git -C "$W/repo" symbolic-ref --short HEAD) $(git -C "$W/repo" status --porcelain | wc -l)" "$P main 0"
run land feature
check "  …run again after it landed: found by what it holds, nothing sent twice" 0 "LANDED: !7 as $S" "made from ${P:0:8} by an earlier run"
is "  …one merge call" "$(calls 'PUT .*/merge$')" 1
is "  …the branch was not pushed back" "$(pushed feature)" absent

world
change feature docs/a.md
foreign netbird/a.tf
settle
M=$(forge rev-parse main)
run mr feature --title t
L=$(pushed feature)
check "mr on a branch behind main: the gate runs on the commit made from it" 0 "GREEN: !7's gate passed for $L" "the pushed commit is made from ${P:0:8}, moved onto main ${M:0:8}"
is "  …which sits on main's tip" "$(forge rev-parse "$L^")" "$M"
run mr feature
check "  …again: the forge's commit is known by what it holds, and nothing is pushed" 0 "GREEN: !7's gate passed for $L" "the pushed commit is made from ${P:0:8} by an earlier run"
is "  …the forge's branch did not move" "$(pushed feature)" "$L"
foreign docs/b.md
run land feature
check "  …main moves once the forge holds it: that rebase is the agent's" 2 "REFUSED: main moved — feature is 1 commit(s) behind main" "the two share no file"
is "  …and the forge's branch is still where it was" "$(pushed feature)" "$L"

world
change feature docs/a.md
run mr feature --title t
foreign netbird/a.tf
run land feature
check "main moved under the branch's own commit, which the forge holds: the agent's, never moved here" 2 "REFUSED: main moved — feature is 1 commit(s) behind main" "the two share no file"
is "  …the forge's branch is where it was" "$(pushed feature)" "$P"

# What this costs, by Daniel's call that a session's files stay untouched: the forge holds a
# commit the session's branch does not have, so a fix on the branch cannot fast-forward it.
world
change feature docs/a.md
foreign netbird/a.tf
settle
knob mr-pipe failed
run mr feature --title t
check "a moved change whose gate goes red (for the next case)" 1 "RED: the merge request's gate"
L=$(pushed feature)
change feature docs/a.md
run mr feature
check "  …a fix on the session's branch cannot fast-forward the forge's commit: the agent's" 2 "REFUSED: the forge holds feature at ${L:0:8}, and that is not ${P:0:8} on main's tip" "rebase the branch onto origin/main, force-push it"
is "  …nothing pushed over it" "$(pushed feature)" "$L"

world
change feature docs/a.md
change feature hosts/msa2/system
foreign netbird/a.tf
settle
printf 'hub: both, as one\n\nIts body.\n' >"$W/msg"
run land feature --title t --message "$W/msg"
S=$(forge rev-parse main)
check "several commits behind main: moved as one commit, under --message" 0 "LANDED: !7 as $S"
is "  …the message, and both files" "$(forge log -1 --format=%s "$S") $(forge diff-tree -r --name-only "$S^" "$S" | paste -sd' ' -)" "hub: both, as one docs/a.md hosts/msa2/system"

world
change feature docs/a.md
change feature docs/b.md
foreign netbird/a.tf
settle
run mr feature --title t
check "  …and mr, which takes no --message, moves them under the last commit's" 0 "GREEN"
is "  …one commit, with that message" "$(forge rev-list --count "main..refs/heads/feature") $(forge log -1 --format=%s refs/heads/feature)" "1 change docs/b.md"

world
change feature docs/a.md
foreign docs/a.md
run land feature --title t
check "behind main, and both changed a file: refused before anything is pushed, the file named" 2 "REFUSED: main moved — feature is 1 commit(s) behind main" "docs/a.md — main's side came in with commit $(forge rev-parse main | cut -c1-8)"
is "  …nothing pushed" "$(pushed feature)" absent
is "  …no merge request opened" "$(calls 'POST .*/merge_requests$')" 0
knob commit-mr 5
run land feature --title t
check "  …with the merge request that brought main's side in, where the forge knows it" 2 "both changed 1 file(s), so the rebase is the agent's to look at" "docs/a.md — main's side came in with !5"

world
on feature 'git mv docs/a.md docs/c.md'
foreign docs/a.md
run land feature --title t
check "a rename is both its paths: main changed the old one" 2 "REFUSED: main moved" "docs/a.md — main's side came in with"
is "  …nothing pushed" "$(pushed feature)" absent

# Laid over main, the branch's directory would silently take the place of main's file.
world
on feature 'mkdir docs/x && echo y >docs/x/y.md'
foreign_do 'echo f >docs/x'
run land feature --title t
check "a file on one side where the other has a directory is a shared path" 2 "REFUSED: main moved" "docs/x — main's side came in with"
is "  …nothing pushed" "$(pushed feature)" absent

world
on feature 'echo f >docs/x'
foreign_do 'mkdir docs/x && echo z >docs/x/z.md'
run land feature --title t
check "  …and the other way round" 2 "REFUSED: main moved" "docs/x — main's side came in with"

world
change feature docs/a.md
forge update-ref refs/heads/feature "$(forge commit-tree "$C0^{tree}" -p "$C0" -m 'someone else, under this name')"
run land feature --title t
check "the forge holds something else under the branch's name: never moved, never built on" 2 "REFUSED: the forge holds feature at" "is not ${P:0:8} on main's tip"

# ---- what gets pushed: the board ----------------------------------------------------------------
# The board on the queue's page is generated from the task files, so nearly every change redraws
# it. A session may draw it to look at it; what is pushed carries the board the tasks tool it
# pins draws for it — and the page is compared without its board, so the board is never a shared file.
world
on feature "echo Two. >docs/tasks/two.md && bash '$FIX/tasks' board >/dev/null"
run land feature --title t
check "a board the session drew itself, and drew right: pushed as it is" 0 "LANDED: !7 as $P"

world
on feature "echo Two. >docs/tasks/two.md && bash '$FIX/tasks' board >/dev/null"
foreign_do "echo Three. >docs/tasks/three.md && bash '$FIX/tasks' board >/dev/null"
settle
run land feature --title t
S=$(forge rev-parse main)
check "two changes that both drew the board: no shared file, moved, the board drawn again" 0 "LANDED: !7 as $S" "moved onto main"
is "  …the board that landed lists what both brought" "$(forge show "$S:docs/tasks/README.md" | grep -c -E '^- (one|two|three): ')" 3

world
on feature 'sed -i "s/^Prose.*/Prose the branch rewrote./" docs/tasks/README.md'
foreign_do "echo Three. >docs/tasks/three.md && bash '$FIX/tasks' board >/dev/null"
settle
run land feature --title t
S=$(forge rev-parse main)
check "the page's prose changed by the branch, its board by main: moved" 0 "LANDED: !7 as $S" "moved onto main"
is "  …the branch's prose, and a board with main's task" "$(forge show "$S:docs/tasks/README.md" | grep -c -E '^Prose the branch rewrote\.$|^- three: ')" 2

world
on feature "echo Two. >docs/tasks/two.md && bash '$FIX/tasks' board >/dev/null"
foreign_do 'sed -i "s/^Prose.*/Prose someone else rewrote./" docs/tasks/README.md'
settle
run land feature --title t
S=$(forge rev-parse main)
check "…and the other way: its prose changed by main, its board by the branch" 0 "LANDED: !7 as $S" "moved onto main"
is "  …main's prose is kept, and the board has the branch's task" "$(forge show "$S:docs/tasks/README.md" | grep -c -E '^Prose someone else rewrote\.$|^- two: ')" 2

world
on feature 'sed -i "s/^Prose.*/Prose the branch rewrote./" docs/tasks/README.md'
foreign_do 'sed -i "s/^Prose.*/Prose someone else rewrote./" docs/tasks/README.md'
run land feature --title t
check "the page changed outside its board on both sides: a shared file like any other" 2 "REFUSED: main moved" "docs/tasks/README.md — main's side came in with"

world
on feature 'echo "Two." >docs/tasks/two.md'
run mr feature --title t
B=$(pushed feature)
check "on main's tip with a board nobody drew: the board goes on top, a commit of its own" 0 "GREEN: !7's gate passed for $B" "the pushed commit is ${P:0:8} with its board drawn on top"
is "  …on the branch's own commit, changing the page alone" "$(forge rev-parse "$B^") $(forge diff-tree -r --name-only "$P" "$B")" "$P docs/tasks/README.md"
is "  …and the page lists the new task" "$(forge show "$B:docs/tasks/README.md" | grep -c '^- two: ')" 1
is "  …the session's files are as they were: its page still has no such line" "$(git -C "$W/repo" show "feature:docs/tasks/README.md" | grep -c '^- two: ') $(git -C "$W/repo" status --porcelain | wc -l)" "0 0"
run land feature
S=$(forge rev-parse main)
check "  …landed: squashed into the change, under the branch's own message" 0 "LANDED: !7 as $S" "made from ${P:0:8} by an earlier run"
is "  …one commit on main, its subject the branch's" "$(forge rev-parse "$S^") $(forge log -1 --format=%s "$S")" "$C0 echo \"Two.\" >docs/tasks/two.md"
run land feature
check "  …and found again after it landed" 0 "LANDED: !7 as $S"
is "  …one merge call" "$(calls 'PUT .*/merge$')" 1

world
on feature 'echo "Two." >docs/tasks/two.md'
git -C "$W/repo" push -q origin feature
run mr feature --title t
B=$(pushed feature)
check "…the same where the forge already holds the branch's commit: a fast-forward" 0 "GREEN: !7's gate passed for $B" "with its board drawn on top"
is "  …on top of the commit the forge held" "$(forge rev-parse "$B^")" "$P"

# A board this tool did not draw is never pushed: a tool it cannot have, or one that does not
# do what a tasks tool does, is a refusal, and a forge that does not answer is unread.
world
on feature "lock '$LIB' '$NOWHERE'"
run land feature --title t
check "the pin names a rev of the tasks tool its forge does not have" 2 "REFUSED: the board cannot be drawn — estate-lib ${NOWHERE:0:8} cannot be had from" "nothing pushed"
is "  …nothing pushed" "$(pushed feature)" absent

world
on feature "lock '$W/no-such-forge.git' '$LIB_REV'"
ENVV=(MW_CEILING_S=1)
run land feature --title t
check "a forge that does not answer for the tasks tool is unread, never a board left as it was" 6 "UNFINISHED: the forge is not answering (the tasks tool this change pins, estate-lib ${LIB_REV:0:8})" "nothing merged"
is "  …nothing pushed" "$(pushed feature)" absent

world
on feature 'git rm -q flake.lock'
run land feature --title t
check "no flake.lock in what would be pushed" 2 "REFUSED: the board cannot be drawn — flake.lock, which pins the tasks tool, is not in what would be pushed"

world
on feature 'echo "{}" >flake.lock'
run land feature --title t
check "a flake.lock that pins no estate-lib" 2 "REFUSED: the board cannot be drawn — flake.lock names no git rev for estate-lib"

world
on feature 'echo "Poison." >docs/tasks/poison.md'
run land feature --title t
check "a tasks tool that fails" 2 "REFUSED: the board cannot be drawn — the tasks tool (estate-lib ${LIB_REV:0:8}) did not draw the board: tasks stand-in: docs/tasks/poison.md cannot be drawn"
is "  …nothing pushed" "$(pushed feature)" absent

world
on feature 'echo "Vandal." >docs/tasks/vandal.md'
run land feature --title t
check "a tasks tool that writes outside its block" 2 "REFUSED: the board cannot be drawn — the tasks tool (estate-lib ${LIB_REV:0:8}) changed docs/tasks/README.md outside its board block"

world
on feature 'git rm -q docs/tasks/README.md'
run land feature --title t
check "no page to hold the board" 2 "REFUSED: the board cannot be drawn — docs/tasks/README.md, which holds the board, is not in what would be pushed"

# ---- the turn: one gate at a time ---------------------------------------------------------------
# Of two gates that run together, the first to merge makes the other worthless, so a run opens no
# merge request while another change is in flight, and holds the turn until main's gate for its
# own merge has finished (Daniel, [[merge-watch-takes-turns]]). Someone else's merge request
# (other, above) moves at each of the waiting run's reads, so the waits below need no clock.
world
change feature docs/a.md
other 21 netbird/a.tf 'running running running success' 'running running success'
run land feature --title t
S=$(forge rev-parse main)
is "the turn: behind someone else's gate" "$(logs | grep -c 'the turn: behind !21 in its gate')" 1
is "  …then behind main's gate for its merge" "$(logs | grep -c "the turn: behind main's gate for !21")" 1
is "  …and the merge request opened only once that gate had finished" \
    "$(order "pipe $(pipe_for main "$(cat "$W/mrs/21/squash")") finished" "mr 7 opened")" before
check "  …landed, moved onto main once the turn was its own" 0 "LANDED: !7 as $S" "moved onto main"
is "  …the wait said once, in the verdict" "$(grep -o 'for the turn, behind !21' "$W/out" | wc -l)" 1

# Daniel's done means for the turn: two landings started together from two clones run one gate
# after the other, and the second lands with no hand rebase.
world
clone2
change feature docs/a.md
change2 second netbird/a.tf
knob mr-pipe 'running running running success'
knob main-pipe 'running running success'
ENVV=(MW_POLL_S=0.1)
run_bg one "$W/repo" land feature --title one
run_bg two "$W/repo2" land second --title two
collect one
rc1=$RC v1=$(tail -n 1 "$W/out")
collect two
rc2=$RC v2=$(tail -n 1 "$W/out")
is "two landings started together from two clones: both land" "$rc1 $rc2 ${v1:0:7} ${v2:0:7}" "0 0 LANDED: LANDED:"
is "  …one gate after the other: the second's merge request opened once the first's main gate had finished" \
    "$(order "pipe $(pipe_for main "$(cat "$W/mrs/7/squash")") finished" "mr 8 opened")" before
if [ "$(cat "$W/mrs/8/branch")" = second ]; then v=$v2; else v=$v1; fi
is "  …the second moved onto main by the tool, its wait said" \
    "$(grep -c 'moved onto main' <<<"$v") $(grep -c 'for the turn, behind .*!7' <<<"$v")" "1 1"
is "  …and the turn is free again" "$(cut -c1-10 "$W/run/merge-watch.turn")" "free since"
rm -rf "$W"/state/*

# Two stations, or two runs with different lock directories, share no lock: the forge's word alone
# holds the second back.
world
clone2
change feature docs/a.md
change2 second netbird/a.tf
knob mr-pipe 'running running running running success'
ENVV=(MW_POLL_S=0.1)
run_bg one "$W/repo" land feature --title one
seen "mr 7 opened" "$W/events" || never "the first run never opened its merge request"
mkdir -p "$W/run2"
ENVV=(MW_POLL_S=0.1 XDG_RUNTIME_DIR="$W/run2")
run_bg two "$W/repo2" land second --title two
collect one
rc1=$RC
collect two
is "two stations: both land" "$rc1 $RC $(tail -n 1 "$W/out" | cut -c1-8)" "0 0 LANDED: "
is "  …the second held back by the forge alone: the first's gate, in flight" "$(grep -c 'the turn: behind !7 in its gate' "$W"/state/*-second/log)" 1
is "  …its merge request opened once the first's main gate had finished" \
    "$(order "pipe $(pipe_for main "$(cat "$W/mrs/7/squash")") finished" "mr 8 opened")" before
is "  …and moved onto main" "$(tail -n 1 "$W/out" | grep -c 'moved onto main')" 1
rm -rf "$W"/state/*

# A run cut off inside its turn and run again takes the turn back: the run queued behind it holds
# no lock while it waits, and a run's own merge request never counts against it.
world
clone2
change feature docs/a.md
change2 second netbird/a.tf
knob mr-pipe running
ENVV=(MW_POLL_S=0.1)
run_bg one "$W/repo" land feature --title one
seen "created mr !7" "$W/events" || never "the first run's gate never started"
pid=$(sed -n 's/.* pid \([0-9]*\)$/\1/p' "$W/run/merge-watch.turn")
kill -9 -- "-$(cut -d' ' -f5 "/proc/$pid/stat")" # its process group: the tool, the timeout over it, their children
wait "${BG[one]}"
is "a run killed in its turn: the kernel lets its lock go" "$(flock -n "$W/run/merge-watch.turn.lock" true && echo free)" free
knob mr-pipe ''
run_bg two "$W/repo2" land second --title two
seen "the turn: behind !7 in its gate" "$W/state/*-second/log" || never "the second run never waited for the first"
printf '%s\n' running running success >"$W/pipes/$(pipe_for mr 7)/seq" # still running when the rerun reads it
run land feature --title one
is "  …run again, it takes the turn back: the one queued behind holds no lock while it waits" "$RC $(tail -n 1 "$W/out" | cut -c1-10)" "0 LANDED: !7"
collect two
is "  …and the one queued behind it lands after it, moved onto main" \
    "$RC $(tail -n 1 "$W/out" | grep -c 'moved onto main') $(tail -n 1 "$W/out" | grep -c 'for the turn, behind !7')" "0 1 1"
rm -rf "$W"/state/*

# The label: one line, the holder and its phase. The ceiling stops while the run holds the turn,
# save a forge that does not answer.
world
change feature docs/a.md
knob mr-pipe running
knob main-pipe running
ENVV=(MW_POLL_S=0.2 MW_CEILING_S=5)
run_bg one "$W/repo" land feature --title t
seen "its merge request's gate" "$W/run/merge-watch.turn" || never "the label never showed the gate"
label=$(cat "$W/run/merge-watch.turn")
is "the turn's label: the holder, its phase, where and who" \
    "$(grep -c "^feature !7 — its merge request's gate since .* · $W/repo · pid [0-9]*$" <<<"$label")" 1
sleep 7
is "  …the ceiling's 5 s are long past inside the turn, and the run goes on" "$([ -e "$W/rc-one" ] && echo ended || echo running)" running
echo success >"$W/pipes/$(pipe_for mr 7)/seq"
seen "main's gate for" "$W/run/merge-watch.turn" || never "the label never showed main's gate"
is "  …the turn held through main's gate for its merge, not let go at the merge" \
    "$(grep -c "^feature !7 — main's gate for [0-9a-f]* since " "$W/run/merge-watch.turn")" 1
S=$(forge rev-parse main)
seen "created main ${S:0:8}" "$W/events" || never "main's gate for the merge never started"
echo success >"$W/pipes/$(pipe_for main "$S")/seq"
collect one
is "  …and lands" "$RC $(tail -n 1 "$W/out" | cut -c1-8)" "0 LANDED: "
is "  …the label then says the turn is free, and who had it last" "$(grep -c '^free since .* — last: feature !7, ' "$W/run/merge-watch.turn")" 1
rm -rf "$W"/state/*

world
change feature docs/a.md
knob mr-pipe running
ENVV=(MW_POLL_S=0.2 MW_CEILING_S=5)
run_bg one "$W/repo" land feature --title t
seen "its merge request's gate" "$W/run/merge-watch.turn" || never "the label never showed the gate"
knob forge-down all
collect one
is "a forge that stops answering inside the turn: the ceiling counts that" \
    "$RC $(tail -n 1 "$W/out" | grep -c '^UNFINISHED: the forge is not answering')" "6 1"
rm -rf "$W"/state/*

# A green merge request is about to merge while its run waits for the estate: it keeps the turn
# until CALM seconds have passed with no pipeline running and the estate in sync (Daniel).
world
change feature docs/a.md
other 21 netbird/a.tf success
ENVV=(MW_CALM_S=1)
run land feature --title t
is "a green merge request keeps the turn" "$(logs | grep -c 'the turn: behind !21 green, about to merge')" 1
is "  …until the estate has been calm long enough" "$(logs | grep -c 'with no pipeline running and the estate in sync for .* no longer waited for')" 1
check "  …then the run goes" 0 "LANDED: !7" "for the turn, behind !21"

world
change feature docs/a.md
other 21 netbird/a.tf success
echo "$NOWHERE" >"$W/hosts/nas/applied"
echo stuck >"$W/hosts/nas/mode"
ENVV=(MW_CALM_S=0 MW_CEILING_S=2)
run land feature --title t
is "  …and keeps it for as long as the estate is not in sync: nothing pushed" "$(pushed feature)" absent
check "  …the run ends at its ceiling, and says whom it waited for" 6 "UNFINISHED: the turn: behind !21 green, about to merge" "for the turn, behind !21"

world
change feature docs/a.md
other 21 netbird/a.tf success
: >"$W/mrs/21/draft"
run land feature --title t
is "a green merge request that cannot merge as it stands (a draft) holds no turn" "$(logs | grep -c 'the turn: behind')" 0
check "  …and the run lands at once" 0 "LANDED: !7"

# Main's tip without a pipeline is a merge whose gate is about to start — for as long as the
# forge takes to make a pipeline at all. A red main frees the turn: the fix for it gets its gate.
world
change feature docs/a.md
foreign netbird/a.tf
knob no-main-pipe yes
ENVV=(MW_NOPIPE_BOUND_S=1 MW_POLL_S=0.2)
run_bg one "$W/repo" land feature --title t --anyway
seen "has had no pipeline for" "$W/state/*/log" || never "the run never gave up on main's tip"
knob no-main-pipe ''
collect one
is "main's tip without a pipeline: waited for, then not, after the forge's bound" \
    "$RC $(logs | grep -c "the turn: behind main's gate for commit .*, about to start")" "0 1"
rm -rf "$W"/state/*

world
change feature docs/a.md
other 21 netbird/a.tf 'running success' 'running failed'
ENVV=(MW_HOLD_S=1)
run land feature --title t
is "a red main frees the turn" "$(logs | grep -c "the turn: behind main's gate for !21") $(logs | grep -c 'the turn is this run')" "1 1"
check "  …the change gets its gate, and its merge still waits for the estate" 3 "HELD: the estate is not in sync" "for the turn, behind !21"

# What cannot be pushed is said at once, never after a wait — and again after it when main
# gained a file the branch changed while it waited.
world
change feature docs/a.md
foreign docs/a.md
other 21 netbird/a.tf running
run land feature --title t
is "a shared file is refused at once, though the turn is someone else's" "$(logs | grep -c 'the turn')" 0
check "  …the file named" 2 "REFUSED: main moved" "docs/a.md — main's side came in with"

world
change feature docs/a.md
other 21 docs/a.md 'running running success' 'running success'
run land feature --title t
is "  …and once the turn is taken, when main gained a shared file in the wait: nothing pushed" "$(pushed feature)" absent
check "  …the file named with the merge request that brought it" 2 "both changed 1 file(s)" "docs/a.md — main's side came in with !21"

world
change feature docs/a.md
other 21 netbird/a.tf 'running running success' 'running success'
run mr feature --title t
check "mr takes the turn as land does: it starts a gate" 0 "GREEN: !7's gate passed for" "for the turn, behind !21"

world
other 21 netbird/a.tf running
run watch "$C0"
is "watch takes no turn" "$(logs | grep -c 'the turn')" 0
check "  …and follows its commit" 0 "LANDED: $C0"

# Daniel's six points on output, the budget among them: a landing walked through every job of
# a gate, behind two others, prints its phases and no count — a counter that slips back into a
# progress line, or a line a minute, reds this.
world
change feature docs/a.md
other 21 netbird/a.tf 'running running success' 'running running success'
other 22 docs/b.md 'running running running running running running running success'
knob mr-pipe 'running running running running running success'
knob mr-jobs walk
run land feature --title t --progress
is "the budget: no count in a progress line" "$(grep -cE '[0-9]+ (running|passed)' "$W/err")" 0
is "  …the gate one line, though its counts moved at every read" "$(grep -c "… !7's gate: pipeline" "$W/err")" 1
is "  …the turn a line for each change of whom it waited for" "$(grep -c '… the turn: behind' "$W/err")" 3
lines=$(wc -l <"$W/err")
is "  …and the whole landing within its budget of lines" "$([ "$lines" -le 24 ] && echo within || echo "$lines lines")" within
check "  …and it lands" 0 "LANDED: !7" "for the turn, behind !21, !22"

world
change feature docs/a.md
other 21 netbird/a.tf 'running running running running running running running running running running running running success' success
ENVV=(MW_QUIET_LINE_S=1)
run land feature --title t
is "a wait with nothing new says so once in a while, and how long" "$(logs | grep -c '… still: the turn: behind !21 in its gate.*, for [0-9]* s$' | grep -c '^[1-9]')" 1
check "  …and lands" 0 "LANDED: !7"

# ---- estate-lib: its merge requests, landed the same way --------------------------------------
# The code the repos share lands through this tool too, run in a clone of estate-lib with the
# tool from a manamesh checkout (Daniel, [[merge-watch-estate-lib]]). No box reads estate-lib's
# main, so it draws no board, waits for no estate, follows no deploy and no boxes, and ends on
# MERGED once main's gate is green and the copy on msa2's GitLab carries the commit, naming what
# each repo on the forge pins. Its landings take turns with each other, never with manamesh's.
# Here origin.git is estate-lib's forge (main alone), copy.git the copy, group.json the forge's
# list of the group's repos and locks/ what each of them pins.
libworld() {
    local s
    N=$((N + 1)) W=$T/w$N
    mkdir -p "$W"/{bin,knobs,mrs,pipes,state,home,run,locks} "$W/mm/tools"
    for s in glab curl nix; do
        {
            printf '#!%s\n' "$BASH"
            tail -n +2 "$FIX/$s"
        } >"$W/bin/$s"
        chmod +x "$W/bin/$s"
    done
    cp "$SRC/tools/merge-watch.sh" "$SRC/tools/estate-sync.sh" "$W/mm/tools/"
    TOOL=$W/mm/tools/merge-watch.sh
    git init -q --bare -b main "$W/origin.git"
    git init -q --bare -b main "$W/copy.git"
    git init -q -b main "$W/repo"
    (
        cd "$W/repo" || exit 1
        echo 'Code the repos share.' >README.md
        echo '{ pkgs }: pkgs.hello' >a.nix
        git add -A && git commit -qm 'estate-lib' && git remote add origin "$W/origin.git" \
            && git push -q origin main && git push -q "$W/copy.git" main
    ) || { echo "merge-watch self-test: could not build estate-lib's world" && exit 2; }
    C0=$(git -C "$W/repo" rev-parse HEAD)
    mkdir -p "$W/pipes/99"
    echo "$C0" >"$W/pipes/99/sha"
    echo main >"$W/pipes/99/ref"
    echo success >"$W/pipes/99/seq"
    : >"$W/pipes/99/kind"
    date +%s >"$W/pipes/99/created"
    # the group: manamesh pins the commit main starts at, wallbee's lock does not answer, and a
    # repo with no flake.lock imports nothing
    jq -cn '["manamesh", "estate-lib", "wallbee", "nolock"] | map({path_with_namespace: "architecture/\(.)"})' >"$W/group.json"
    jq -n --arg r "$C0" '{nodes: {"estate-lib": {locked: {type: "git", rev: $r}}}, version: 7}' >"$W/locks/architecture%2Fmanamesh"
    echo dark >"$W/locks/architecture%2Fwallbee"
    ENVV=(MW_ORIGIN_URL=https://forge.test/architecture/manamesh.git MW_LIB_ORIGIN_URL="$W/origin.git" MW_LIB_COPY_URL="$W/copy.git")
}

libworld
change feature a.nix
run land feature --title 'a.nix: one commit'
is "estate-lib: no board drawn, no estate waited for, no box awaited" \
    "$(logs | grep -cE 'board is drawn|estate is not in sync|awaited|deploy carries|quiet hours')" 0
is "  …in a turn of its own: estate-lib's label, free again, and manamesh's never made" \
    "$(cut -c1-10 "$W/run/merge-watch.estate-lib.turn" 2>/dev/null) $([ -e "$W/run/merge-watch.turn" ] && echo made || echo unmade)" "free since unmade"
check "estate-lib: one commit lands, and the line says MERGED" 0 "MERGED: !7 as $P — merged " \
    "its copy on msa2's GitLab carries it · no box runs it until its repo's pin moves: manamesh pins ${C0:0:8} (1 behind), wallbee unread; repos off this forge are not read"
is "  …after main's gate went green" "$(tail -n 1 "$W/out" | grep -c "· main's gate green [0-9:]*Z · its copy")" 1
is "  …the verdict the only line on stdout, nothing on stderr" "$(wc -l <"$W/out") $(wc -c <"$W/err")" "1 0"
is "  …main and its copy at the pushed commit, after one merge call" \
    "$(forge rev-parse main) $(git -C "$W/copy.git" rev-parse main) $(calls 'PUT .*/merge$')" "$P $P 1"
run land feature
check "estate-lib: land again after it merged — picked up, nothing sent twice" 0 "MERGED: !7 as $P"
is "  …still one merge call" "$(calls 'PUT .*/merge$')" 1
jq -n --arg r "$P" '{nodes: {"estate-lib": {locked: {type: "git", rev: $r}}}, version: 7}' >"$W/locks/architecture%2Fmanamesh"
run watch "$P"
is "estate-lib: watch takes no turn" "$(logs | grep -c 'the turn')" 0
check "  …follows a merged commit, and a repo that pins it says so" 0 "MERGED: $P — " "manamesh carries it (pins ${P:0:8})"
# What the pins say when they cannot say the commit: a pin on a commit main never carried, a repo
# list the forge does not give, a group where nothing imports estate-lib — read by `watch` on the
# commit above, which follows its landing again and asks the pins afresh.
side=$(git -C "$W/repo" commit-tree "$C0^{tree}" -p "$C0" -m 'a commit main never carried')
git -C "$W/repo" push -q origin "$side:refs/heads/side"
jq -n --arg r "$side" '{nodes: {"estate-lib": {locked: {type: "git", rev: $r}}}, version: 7}' >"$W/locks/architecture%2Fmanamesh"
run watch "$P"
check "estate-lib: a pin on a commit main never carried is said so" 0 "MERGED: $P — " "manamesh pins ${side:0:8} (not on the way to it)"
mv "$W/group.json" "$W/group.json.away"
run watch "$P"
check "  …a group the forge does not list is unread, never no importer" 0 "MERGED: $P — " "what the repos pin is unread: the forge did not list architecture's repos"
jq -cn '["estate-lib", "nolock"] | map({path_with_namespace: "architecture/\(.)"})' >"$W/group.json"
run watch "$P"
check "  …and a group where nothing imports it says that" 0 "MERGED: $P — " "no repo of architecture imports it; repos off this forge are not read"
ENVV+=(MW_LIB_COPY_URL="$W/no-copy.git" MW_COPY_BOUND_S=0)
run watch "$P"
check "  …a copy that cannot be read is no copy that carries it" 4 "STALLED: estate-lib's copy on msa2's GitLab does not carry ${P:0:8}" "it could not be read"

libworld
change feature a.nix
run mr feature --title t
check "estate-lib: mr stops at its gate" 0 "GREEN: !7's gate passed for $P" "nothing merged"

libworld
change feature a.nix
run land feature --all
check "estate-lib: --all is refused" 2 "REFUSED: --all and --anyway are about manamesh's boxes"
run land feature --anyway
check "  …and so is --anyway" 2 "REFUSED: --all and --anyway are about manamesh's boxes"
is "  …nothing pushed" "$(pushed feature)" absent

libworld
change feature a.nix
knob main-pipe failed
run land feature --title t
check "estate-lib: its main gate goes red" 1 "RED: estate-lib's main gate — pipeline" "no repo should pin it until main is green"

libworld
change feature a.nix
knob copy stale
ENVV+=(MW_COPY_BOUND_S=0)
run land feature --title t
check "estate-lib: its copy never carries the merge" 4 "STALLED: estate-lib's copy on msa2's GitLab does not carry ${P:0:8}" "it reads ${C0:0:8}"

libworld
change feature a.nix
foreign README.md
run land feature --title t
S=$(forge rev-parse main)
check "estate-lib: a branch behind main that shares no file is moved onto it" 0 "MERGED: !7 as $S" "moved onto main"
is "  …and its copy holds the moved commit" "$(git -C "$W/copy.git" rev-parse main)" "$S"

libworld
change feature a.nix
foreign a.nix
run land feature --title t
check "  …and one that shares a file is the agent's to rebase" 2 "REFUSED: main moved — feature is 1 commit(s) behind main" "a.nix — main's side came in with"

libworld
change feature a.nix
other 21 README.md 'running running running success' 'running running success'
run land feature --title t
S=$(forge rev-parse main)
is "estate-lib's turn: behind another of its merge requests in its gate" "$(logs | grep -c 'the turn: behind !21 in its gate')" 1
check "  …then merged, moved onto main" 0 "MERGED: !7 as $S" "moved onto main"

# One turn per repo (Daniel): a manamesh landing holding its turn on this station holds no
# estate-lib landing back.
libworld
change feature a.nix
exec {held}>>"$W/run/merge-watch.turn.lock"
flock -n "$held" || never "the fixture could not take manamesh's lock itself"
run land feature --title t
check "estate-lib's turn is its own: manamesh's lock, held here, holds nothing back" 0 "MERGED: !7 as $P"
exec {held}>&-

# ---- tools/estate-sync.sh: what it could not read is UNKNOWN, never OK ------------------------
world
is "estate-sync: an estate in sync" "$(sync | cut -c1-18)" "OK: estate in sync"
knob feed garbage
is "estate-sync: an answer that is not the feed" "$(sync | grep -c '^OK')$(sync | grep -c '^UNKNOWN: the hub answered')" 01
knob feed ''
touch "$W/hosts/kopia/absent"
is "estate-sync: a box missing from the feed" "$(sync | grep -c '^OK')$(sync | grep -c '^UNKNOWN: kopia')" 01
rm "$W/hosts/kopia/absent"
echo stuck >"$W/hosts/msa2/mode"
: >"$W/hosts/msa2/applied"
is "estate-sync: a box with no applied commit" "$(sync | grep -c '^OK')$(sync | grep -c '^UNKNOWN: msa2')" 01
echo "$C0" >"$W/hosts/msa2/applied"
echo false >"$W/hosts/kopia/live"
is "estate-sync: a box whose row is not live" "$(sync | grep -c '^OK')$(sync | grep -c '^UNKNOWN: kopia')" 01
echo true >"$W/hosts/kopia/live"
knob feed-down 2
is "estate-sync: a hub that does not answer" "$(sync | grep -c '^OK')$(sync | grep -c '^UNKNOWN: hub unreachable')" 01
git -C "$W/repo" remote set-url origin "$W/no-such-forge.git"
is "estate-sync: a forge that does not answer" "$(sync | grep -c '^OK')$(sync | grep -c '^UNKNOWN: forge unreachable')" 01
git -C "$W/repo" remote set-url origin "$W/origin.git"
is "estate-sync: and in sync again once everything answers" "$(sync | cut -c1-18)" "OK: estate in sync"

# ---- …and the press, by its own entry on the feed: what changes the estate holds a landing, -----
# ---- part 1 does not, and an entry that was not read is never "no press" ------------------------
knob press part1
is "estate-sync: part 1 of the press in flight is no change in flight" "$(sync | cut -c1-18)" "OK: estate in sync"
knob press part2
is "estate-sync: part 2 in flight is the change in flight" "$(sync | grep -c '^OK')$(sync | grep -c "^WARN: the press's part 2 is running")" 01
knob press part3
is "estate-sync: part 3 in flight is the change in flight" "$(sync | grep -c '^OK')$(sync | grep -c "^WARN: the press's part 3 is running")" 01
knob press closed
is "estate-sync: a main the press has closed" "$(sync | grep -c '^OK')$(sync | grep -c '^WARN: main is closed by the press')" 01
knob press held
is "estate-sync: a press that is held says where and why" "$(sync | grep -c '^OK')$(sync | grep -c '^WARN: the press is held at kopia: kopia fell back')" 01
knob press absent
is "estate-sync: a feed with no entry of the press is unread, never no press" "$(sync | grep -c '^OK')$(sync | grep -c "^UNKNOWN: the hub's feed carries no entry of the press")" 01
knob press other
is "estate-sync: an entry that is not the press's is unread" "$(sync | grep -c '^OK')$(sync | grep -c "^UNKNOWN: the press's entry on the feed is not a press-feed/v1")" 01
knob press unread
is "estate-sync: an entry that could not read its status says so" "$(sync | grep -c '^OK')$(sync | grep -c '^UNKNOWN: the press could not read its own state — the status was not read')" 01
knob press blank
is "estate-sync: a main that was not read is never taken for open" "$(sync | grep -c '^OK')$(sync | grep -c "^UNKNOWN: the press's entry does not say whether main is open or closed")$(sync | grep -c '^UNKNOWN: the press could not read its own state — where the press stands was not read')" 011
knob press ajar
is "estate-sync: a word for main this tool does not know is unread" "$(sync | grep -c '^OK')$(sync | grep -c "^UNKNOWN: the press's entry says main is 'ajar'")" 01
knob press part9
is "estate-sync: a part the press does not have is unread" "$(sync | grep -c '^OK')$(sync | grep -c "^UNKNOWN: the press's entry names a part '9' in flight")" 01
knob press ''
is "estate-sync: and the press at rest holds nothing" "$(sync)" "OK: estate in sync — main = deploy = applied on msa2/nas/kopia ($(git -C "$W/origin.git" rev-parse --short=7 refs/heads/main)); main is open and no part of the press is changing the estate"

# ---- …and merge-watch holds a landing behind a main the press has closed -------------------------
world
change feature docs/a.md
knob press closed
ENVV=(MW_HOLD_S=1)
run land feature --title t
check "main closed by the press: held, nothing merged" 3 "HELD: the estate is not in sync" "WARN: main is closed by the press"
is "  …no merge call" "$(calls 'PUT .*/merge$')" 0
knob press part1
ENVV=()
run land feature --title t
check "  …and a run of part 1 holds nothing: the same landing goes through" 0 "LANDED: !"

# ---- the quiet hours of the estate's own module, held to what the boxes evaluate to -----------
# The worlds above prove the tool reads the hours off a module. This one carries the module the
# estate runs, so a change to it that the tool can no longer read is red here, and in the gate —
# where flake.nix hands over what msa2, nas and kopia evaluate their hours to — the reading has
# to be exactly that. A workstation evaluates nothing, so there the reading only has to exist.
world
(
    cd "$W/repo" && git switch -qc feature && cp "$SRC/modules/deploy-poke.nix" modules/deploy-poke.nix \
        && git add -A && git commit -qm "the estate's own module" && git switch -q main
) || exit 2
P=$(git -C "$W/repo" rev-parse refs/heads/feature)
run land feature --title t
hours=$(cat "$W"/state/*/log 2>/dev/null | sed -n 's/.* quiet hours: \([0-9][0-9]\):00–\([0-9][0-9]\):00 UTC .*/\1 \2/p' | head -n 1)
check "the estate's own module: the tool reads its quiet hours" 0 "LANDED" "" "quiet hours: "
is "  …no note on the line that they were unread" "$(grep -c 'quiet hours are unread' "$W/out")" 0
window="${hours% *}:00–${hours#* }:00 UTC"
if [ -n "${MW_QUIET_EVALUATED-}" ]; then
    case $MW_QUIET_EVALUATED in
        *";"*) want="one window for all three boxes, and they evaluate to: $MW_QUIET_EVALUATED" ;;
        *)
            # shellcheck disable=SC2086 # the word-splitting is the point: two hours
            want=$(printf '%02d %02d' $MW_QUIET_EVALUATED 2>/dev/null)
            ;;
    esac
    is "  …and they are what msa2, nas and kopia evaluate to, one window for all three" "$hours" "$want"
    compared="its quiet hours, $window, are what the boxes evaluate to"
else
    is "  …two hours, which only the gate compares with what the boxes evaluate to" "$(grep -c -E '^[0-9]{2} [0-9]{2}$' <<<"$hours")" 1
    compared="its quiet hours, $window, were not compared with the boxes': nothing evaluates here, the gate does"
fi

# ---- the board, drawn by the tasks tool the estate pins ---------------------------------------
# The worlds above pin a stand-in. This one pins the tool the estate's own flake.lock pins,
# which the gate hands over (flake.nix, MW_TASKS_TOOL): the tool has to run on the copy
# merge-watch makes for it, draw inside the block merge-watch takes for the board, and what is
# pushed has to be what the same tool draws in a plain checkout. A workstation is handed
# nothing, and says so on the last line.
if [ -n "${MW_TASKS_TOOL-}" ]; then
    [ -r "$MW_TASKS_TOOL" ] || { echo "merge-watch self-test: MW_TASKS_TOOL names no readable file: $MW_TASKS_TOOL" && exit 2; }
    REAL=$T/lib-pinned.git
    REAL_REV=$(lib_make "$REAL" "$MW_TASKS_TOOL") || { echo "merge-watch self-test: could not build a repo for the pinned tasks tool" && exit 2; }
    world
    (
        cd "$W/repo" && git switch -qc feature && git rm -q docs/tasks/one.md && lock "$REAL" "$REAL_REV" && cat >docs/tasks/a-task.md <<'TASK' && git add -A && git commit -qm 'a task in the form the pinned tool reads' && git switch -q main
---
title: A task the pinned tool draws
description: "One line for the board"
status: queued
area: repo
type: change
opened: 2026-11-14
---

## What
A task in the form the tasks tool reads, so that its board has a line to draw.
TASK
    ) || exit 2
    P=$(git -C "$W/repo" rev-parse refs/heads/feature)
    run mr feature --title t
    B=$(pushed feature)
    check "the tasks tool the estate pins draws the board that is pushed" 0 "GREEN: !7's gate passed for $B" "the pushed commit is ${P:0:8} with its board drawn on top"
    if ! git clone -q "$W/origin.git" "$W/checkout" || ! (cd "$W/checkout" && git checkout -q "$P" && bash "$MW_TASKS_TOOL" board >/dev/null); then
        echo "merge-watch self-test: the pinned tasks tool did not run in a checkout" && exit 2
    fi
    is "  …and it is what that tool draws in a checkout of the same commit" "$(forge rev-parse "$B:docs/tasks/README.md")" "$(git -C "$W/checkout" hash-object docs/tasks/README.md)"
    is "  …with the task on it" "$(forge show "$B:docs/tasks/README.md" | grep -c -F '[[a-task]]')" 1
    drew="the board was drawn by the tasks tool the estate pins"
else
    drew="the board was drawn by a stand-in: the gate hands over the tasks tool the estate pins"
fi

# ---- and none of it started nix -----------------------------------------------------------------
is "no run above started nix" "$(wc -l <"$MW_NIX_CALLS") $(tr '\n' ';' <"$MW_NIX_CALLS")" "0 "

if [ "$fail" != 0 ]; then
    echo "merge-watch self-test: FAILED — $fail wrong, $pass right"
    exit 1
fi
echo "merge-watch self-test: OK — $pass checks; every ending fired once against a stand-in forge and hub, and none started nix; $compared; $drew"
