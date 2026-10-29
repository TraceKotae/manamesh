#!/usr/bin/env bash
# tools/tasks.sh — the task queue's one tool. Tasks are plain markdown files
# in docs/tasks/ (slug = filename, one file per task; closed tasks live in
# docs/tasks/done/). The format is the law in docs/tasks/README.md; this
# script only reads it — plus `new`/`close`/`board`, which write the same
# plain files a human would. Ported from edgewalk's tasks.sh 2026-08-03;
# goals + sessions added 2026-08-27 ([[taskboard-schedule]]).
#
#   tasks.sh list [--live]   the board (stdout); --live appends the estate-sync hint
#   tasks.sh lint [--no-live] validate every task file + board freshness (+ the hint, off in CI)
#   tasks.sh next [GOAL]     the next session of every active/planned goal (or one goal)
#   tasks.sh brief GOAL#N|SLUG  the session pack: goal What + Briefing, the session, its tasks,
#                            earlier sessions' records, closed blockers' closing lines
#   tasks.sh stats           size estimates vs sessions actually taken, same-day closes (from done/)
#   tasks.sh new SLUG [TYPE] scaffold a task (change|bug|chore|verify|watch|investigate|goal)
#   tasks.sh close SLUG [dropped] [sessions=N]  close a task and move it to done/
#   tasks.sh board           regenerate the board block in docs/tasks/README.md
#
# An argument a command does not take is refused (exit 2) before anything is read — a
# mistyped `lint --no-live` used to run the network hint, and `list --liv` drew the board
# without the one line it was asked for. `new` and `close` stamp dates in UTC.
#
# Plain bash + POSIX awk only (mawk-compatible) — runs anywhere, no flake.
set -euo pipefail
cd "$(dirname "$0")/.."

# Bytewise collation everywhere — the board must generate identically on
# every machine and in CI, or lint's freshness check lies.
export LC_ALL=C

DIR=docs/tasks
DONE=$DIR/done
README=$DIR/README.md
SYNC=tools/estate-sync.sh
BEGIN_MARK='<!-- BOARD:BEGIN — generated: tools/tasks.sh board — edit task files, not this block -->'
END_MARK='<!-- BOARD:END -->'

TYPES="change bug chore verify watch investigate goal"
STATUSES="queued active blocked done dropped"
PRIORITIES="front next later"
SESSION_STATUSES="planned running done dropped"
KINDS="build attend plan verify"

# fm FILE KEY — first value of KEY in the YAML frontmatter, quotes stripped.
fm() {
    awk -v key="$2" '
        NR==1 { if ($0=="---") infm=1; next }
        infm && $0=="---" { exit }
        infm {
            i = index($0, ":"); if (i==0) next
            k = substr($0, 1, i-1); gsub(/^[ \t]+|[ \t]+$/, "", k)
            if (k != key) next
            v = substr($0, i+1); gsub(/^[ \t]+|[ \t]+$/, "", v)
            gsub(/^"|"$/, "", v)
            print v; exit
        }' "$1"
}

# section FILE "## Heading" — the body of one `## ` section (to the next `## `)
section() {
    awk -v h="$2" '
        BEGIN { fm = 0; on = 0 }
        fm < 2 { if ($0 == "---") fm++; next }
        /^## / { on = ($0 == h); next }
        on' "$1"
}

slug_of() { local b; b=$(basename "$1"); printf '%s' "${b%.md}"; }

in_list() {
    local x=$1 w; shift
    for w in "$@"; do
        if [[ $x == "$w" ]]; then return 0; fi
    done
    return 1
}

# links_in TEXT — the slugs of every [[wikilink]] in TEXT, space-separated
links_in() {
    printf '%s' "$1" | awk '
        { s = $0
          while (match(s, /\[\[[^]]*\]\]/)) {
              printf "%s ", substr(s, RSTART + 2, RLENGTH - 4)
              s = substr(s, RSTART + RLENGTH) } }'
}

# ---- load every task into parallel maps -------------------------------------
declare -A F_TITLE F_DESC F_STATUS F_TYPE F_PRIO F_AREA F_PARENT F_BLOCK F_OPENED F_CLOSED F_SIZE F_SESSIONS F_LIVE
LIVE_SLUGS=() DONE_SLUGS=()

load() {
    local live=$1 f s; shift
    for f in "$@"; do
        s=$(slug_of "$f")
        F_TITLE[$s]=$(fm "$f" title)
        F_DESC[$s]=$(fm "$f" description)
        F_STATUS[$s]=$(fm "$f" status)
        F_TYPE[$s]=$(fm "$f" type)
        F_PRIO[$s]=$(fm "$f" priority)
        F_AREA[$s]=$(fm "$f" area)
        F_PARENT[$s]=$(fm "$f" parent)
        F_BLOCK[$s]=$(fm "$f" blocked-by)
        F_OPENED[$s]=$(fm "$f" opened)
        F_CLOSED[$s]=$(fm "$f" closed)
        F_SIZE[$s]=$(fm "$f" size)
        F_SESSIONS[$s]=$(fm "$f" sessions)
        F_LIVE[$s]=$live
        if [[ $live == yes ]]; then LIVE_SLUGS+=("$s"); else DONE_SLUGS+=("$s"); fi
    done
    return 0
}

# ---- sessions: blocks under a goal's `## Sessions` ---------------------------
# A session is a literal Claude-session plan, a block inside its goal:
#   ### N · Title — planned|running|done|dropped
#   tasks: [[slug]] (part 1 of 2), [[other]]
#   kind: build|attend|plan|verify
#   precondition: …      exit: …      after: [[slug]]      record: … (when done)
# sessions_of FILE GOAL emits TSV rows: S goal n status title / K goal n key value /
# B goal - - <malformed heading>.
sessions_of() {
    awk -v g="$2" '
        BEGIN { fm = 0; insess = 0; n = "" }
        fm < 2 { if ($0 == "---") fm++; next }
        /^## / { insess = ($0 == "## Sessions"); n = ""; next }
        !insess { next }
        /^### / {
            n = ""
            if (NF >= 5 && $2 ~ /^[0-9]+$/ && $3 == "\302\267" && $(NF-1) == "\342\200\224") {
                n = $2; st = $NF; t = ""
                for (i = 4; i <= NF - 2; i++) t = t (i > 4 ? " " : "") $i
                printf "S\t%s\t%s\t%s\t%s\n", g, n, st, t
            } else {
                printf "B\t%s\t-\t-\t%s\n", g, $0
            }
            next
        }
        n != "" && /^[a-z]+: / {
            i = index($0, ":"); k = substr($0, 1, i - 1); v = substr($0, i + 1)
            sub(/^[ \t]+/, "", v)
            printf "K\t%s\t%s\t%s\t%s\n", g, n, k, v
        }' "$1"
}

declare -A S_STATUS S_TITLE S_TASKS S_KEY G_SESS
SESS_BAD=()

load_sessions() {
    local s kind g n a b id
    for s in "${LIVE_SLUGS[@]}"; do
        if [[ ${F_TYPE[$s]} != goal ]]; then continue; fi
        G_SESS[$s]=""
        while IFS=$'\t' read -r kind g n a b; do
            id="$g#$n"
            case $kind in
                S) S_STATUS[$id]=$a; S_TITLE[$id]=$b; S_TASKS[$id]=""; G_SESS[$g]+="$n " ;;
                K) S_KEY["$id:$a"]=$b
                   if [[ $a == tasks ]]; then S_TASKS[$id]=$(links_in "$b"); fi ;;
                B) SESS_BAD+=("$g: malformed session heading (want '### N · Title — status'): $b") ;;
            esac
        done < <(sessions_of "$DIR/$s.md" "$s")
    done
    return 0
}

load_all() {
    local lf=() df=()
    mapfile -t lf < <(find "$DIR" -maxdepth 1 -name '*.md' ! -name README.md | sort)
    if [[ -d $DONE ]]; then
        mapfile -t df < <(find "$DONE" -maxdepth 1 -name '*.md' | sort)
    fi
    if ((${#lf[@]} > 0)); then load yes "${lf[@]}"; fi
    if ((${#df[@]} > 0)); then load no "${df[@]}"; fi
    load_sessions
    return 0
}

exists() { [[ -n ${F_LIVE[$1]:-} ]]; }
is_goal() { [[ ${F_TYPE[$1]:-} == goal ]]; }

# the sessions of GOAL that are not dropped, in file order
sessions_live() {
    local g=$1 n
    for n in ${G_SESS[$g]:-}; do
        if [[ ${S_STATUS["$g#$n"]} != dropped ]]; then printf '%s ' "$n"; fi
    done
}
# the running session of GOAL, else the first planned one, else nothing
session_next() {
    local g=$1 n
    for n in ${G_SESS[$g]:-}; do
        if [[ ${S_STATUS["$g#$n"]} == running ]]; then printf '%s' "$n"; return 0; fi
    done
    for n in ${G_SESS[$g]:-}; do
        if [[ ${S_STATUS["$g#$n"]} == planned ]]; then printf '%s' "$n"; return 0; fi
    done
    return 0
}
# the sessions (goal#n) that list SLUG, in board order
sessions_of_task() {
    local t=$1 g n x
    for g in "${LIVE_SLUGS[@]}"; do
        if ! is_goal "$g"; then continue; fi
        for n in ${G_SESS[$g]:-}; do
            for x in ${S_TASKS["$g#$n"]}; do
                if [[ $x == "$t" ]]; then printf '%s#%s ' "$g" "$n"; fi
            done
        done
    done
    return 0
}

# ---- the board ---------------------------------------------------------------
icon() {
    case ${F_STATUS[$1]} in
        active) printf '●' ;;
        blocked) printf '◌' ;;
        *) printf '○' ;;
    esac
}
sicon() {
    case $1 in
        done) printf '✓' ;;
        running) printf '●' ;;
        dropped) printf '✗' ;;
        *) printf '○' ;;
    esac
}

task_line() { # task_line INDENT SLUG
    local pad=$1 s=$2 line
    line="$pad- $(icon "$s") [[$s]] — ${F_AREA[$s]}: ${F_DESC[$s]}"
    if [[ -n ${F_BLOCK[$s]} ]]; then line+=" *(blocked-by: ${F_BLOCK[$s]})*"; fi
    printf '%s\n' "$line"
}

# A task renders under its parent iff the parent is live; children take the
# parent's board slot, so a child's own priority is ignored in rendering.
is_child() {
    local p=${F_PARENT[$1]}
    [[ -n $p && ${F_LIVE[$p]:-} == yes ]]
}

emit_children() { # emit_children SLUG PAD DEPTH — the live descendants of SLUG, alpha order per level
    local s=$1 pad=$2 d=$3 c
    if ((d >= 32)); then return 0; fi # never hang on a parent cycle — rejecting those is lint's job
    for c in "${LIVE_SLUGS[@]}"; do
        if [[ ${F_PARENT[$c]} == "$s" ]]; then
            # an EPIC — a goal nested under a goal (2026-09-06, the GPU arc): its own
            # sessions and its own lane, rendered under its parent at the child indent
            if is_goal "$c"; then emit_goal "$c" "$pad" $((d + 1)); continue; fi
            task_line "$pad" "$c"
            emit_children "$c" "$pad    " $((d + 1))
        fi
    done
    return 0
}

emit_tree() { # emit_tree SLUG [PAD] — the task and its live descendants
    task_line "${2-}" "$1"
    emit_children "$1" "${2-}    " 1
}

# one goal on the board: its line, a sessions summary, the sessions, then its task tree.
# emit_goal SLUG [PAD] [DEPTH] — PAD/DEPTH are set when the goal is an epic nested under
# another goal; a top-level goal renders at column 0.
emit_goal() {
    local g=$1 pad=${2-} d=${3:-0} n id total=0 done_=0 nxt line links x
    if ((d >= 32)); then return 0; fi # a parent cycle through goals — rejecting those is lint's job
    task_line "$pad" "$g"
    for n in $(sessions_live "$g"); do
        total=$((total + 1))
        if [[ ${S_STATUS["$g#$n"]} == done ]]; then done_=$((done_ + 1)); fi
    done
    nxt=$(session_next "$g")
    if ((total == 0)); then
        line="$pad    sessions: none yet — intent before decomposition"
    else
        line="$pad    sessions: $total · $done_ done"
        if [[ -n $nxt ]]; then
            line+=" · $([[ ${S_STATUS["$g#$nxt"]} == running ]] && printf running || printf next) #$nxt ${S_TITLE["$g#$nxt"]}"
        fi
    fi
    printf '%s\n' "$line"
    for n in ${G_SESS[$g]:-}; do
        id="$g#$n"
        links=""
        for x in ${S_TASKS[$id]}; do links+="${links:+, }[[$x]]"; done
        printf '%s    - %s #%s %s%s\n' "$pad" "$(sicon "${S_STATUS[$id]}")" "$n" "${S_TITLE[$id]}" "${links:+ → $links}"
    done
    emit_children "$g" "$pad    " $((d + 1))
}

board_text() {
    local prio s any printed grp
    # Goals first: active, then planned (has sessions), then intent (none yet); alpha within
    any=""
    for grp in active planned intent; do
        for s in "${LIVE_SLUGS[@]}"; do
            if ! is_goal "$s"; then continue; fi
            if is_child "$s"; then continue; fi # an epic renders under its parent, never at the top
            case $grp in
                active)  [[ ${F_STATUS[$s]} == active ]] || continue ;;
                planned) [[ ${F_STATUS[$s]} != active && -n $(sessions_live "$s") ]] || continue ;;
                intent)  [[ ${F_STATUS[$s]} != active && -z $(sessions_live "$s") ]] || continue ;;
            esac
            if [[ -z $any ]]; then printf '### Goals\n'; any=1; fi
            emit_goal "$s"
        done
    done
    if [[ -n $any ]]; then printf '\n'; fi
    for prio in front next later; do
        any=""
        for s in "${LIVE_SLUGS[@]}"; do
            if [[ ${F_TYPE[$s]} == watch ]] || is_goal "$s"; then continue; fi
            if is_child "$s"; then continue; fi
            if [[ ${F_PRIO[$s]:-later} != "$prio" ]]; then continue; fi
            if [[ -z $any ]]; then printf '### %s\n' "${prio^}"; any=1; fi
            emit_tree "$s"
        done
        if [[ -n $any ]]; then printf '\n'; fi
    done
    printed=""
    for s in "${LIVE_SLUGS[@]}"; do
        if [[ ${F_TYPE[$s]} != watch ]]; then continue; fi
        if [[ -z $printed ]]; then printf '### Watches\n'; printed=1; fi
        task_line "" "$s"
    done
    if [[ -n $printed ]]; then printf '\n'; fi
    printf '### Done\n%s closed records in [done/](done/).\n' "${#DONE_SLUGS[@]}"
    return 0
}

current_board_block() {
    awk -v b="$BEGIN_MARK" -v e="$END_MARK" '
        $0==b {inb=1; next} $0==e {inb=0} inb' "$README"
    return 0
}

cmd_board() {
    local bf tmp
    bf=$(mktemp) tmp=$(mktemp)
    board_text > "$bf"
    awk -v b="$BEGIN_MARK" -v e="$END_MARK" -v bf="$bf" '
        $0==b { print; while ((getline line < bf) > 0) print line; skip=1; next }
        $0==e { skip=0 }
        !skip' "$README" > "$tmp"
    mv "$tmp" "$README"
    rm -f "$bf"
    echo "board: regenerated in $README"
}

# The estate-sync hint: advisory, never a verdict. Prints OK / WARN / UNKNOWN
# lines from tools/estate-sync.sh; exit status is never affected. Skipped in CI
# (an UNKNOWN on every gate run is noise that trains reading past it).
sync_hint() {
    if [[ -x $SYNC ]]; then "$SYNC" || true
    else echo "UNKNOWN: $SYNC missing — no estate-sync hint"; fi
}

cmd_list() {
    board_text
    if [[ ${1-} == --live ]]; then printf '\n'; sync_hint; fi
}

# ---- next / brief / stats ------------------------------------------------------
session_block() { # session_block GOAL N — the block as written (heading + key lines)
    local g=$1 n=$2 id="$1#$2" k
    printf '### %s · %s — %s\n' "$n" "${S_TITLE[$id]}" "${S_STATUS[$id]}"
    for k in tasks kind precondition exit after record; do
        if [[ -n ${S_KEY["$id:$k"]:-} ]]; then printf '%s: %s\n' "$k" "${S_KEY["$id:$k"]}"; fi
    done
}

cmd_next() {
    local want=${1-} g n id any=""
    if [[ -n $want ]] && ! is_goal "$want"; then echo "next: '$want' is not a live goal" >&2; exit 1; fi
    for g in "${LIVE_SLUGS[@]}"; do
        if ! is_goal "$g"; then continue; fi
        if [[ -n $want && $g != "$want" ]]; then continue; fi
        n=$(session_next "$g")
        if [[ -z $n ]]; then
            if [[ -n $want ]]; then echo "[[$g]]: no session planned — intent before decomposition"; fi
            continue
        fi
        id="$g#$n"
        any=1
        printf '%s [[%s]] #%s · %s — %s%s\n' "$(sicon "${S_STATUS[$id]}")" "$g" "$n" "${S_TITLE[$id]}" \
            "${S_STATUS[$id]}" "${S_KEY["$id:kind"]:+ (${S_KEY["$id:kind"]})}"
        printf '    tasks: %s\n' "${S_KEY["$id:tasks"]:-—}"
        if [[ -n ${S_KEY["$id:precondition"]:-} ]]; then printf '    precondition: %s\n' "${S_KEY["$id:precondition"]}"; fi
        if [[ -n ${S_KEY["$id:exit"]:-} ]]; then printf '    exit: %s\n' "${S_KEY["$id:exit"]}"; fi
    done
    if [[ -z $any ]]; then echo "next: no goal has a session planned"; fi
}

# last dated Log line of a task file (the closing line of a done task)
last_log_line() { grep '^- 20[0-9][0-9]-' "$1" | tail -1; }

brief_session() { # brief_session GOAL N
    local g=$1 n=$2 id="$1#$2" m t f x
    printf '━━ goal [[%s]] — %s\n\n## What\n' "$g" "${F_TITLE[$g]}"
    section "$DIR/$g.md" "## What"
    printf '\n## Briefing\n'
    section "$DIR/$g.md" "## Briefing"
    printf '\n━━ session\n'
    session_block "$g" "$n"
    printf '\n━━ earlier sessions of this goal\n'
    for m in ${G_SESS[$g]}; do
        if ((m >= n)); then break; fi
        printf -- '- #%s %s — %s%s\n' "$m" "${S_TITLE["$g#$m"]}" "${S_STATUS["$g#$m"]}" \
            "${S_KEY["$g#$m:record"]:+: ${S_KEY["$g#$m:record"]}}"
    done
    for t in ${S_TASKS[$id]}; do
        if [[ ${F_LIVE[$t]:-} == yes ]]; then f=$DIR/$t.md; else f=$DONE/$t.md; fi
        printf '\n━━ task [[%s]] (%s)\n' "$t" "$f"
        cat "$f"
        for x in $(printf '%s' "${F_BLOCK[$t]:-}" | tr ',' ' ') ${S_KEY["$id:after"]:+$(links_in "${S_KEY["$id:after"]}")}; do
            if [[ -f $DONE/$x.md ]]; then
                printf '\n   ↳ closed predecessor [[%s]]: %s\n' "$x" "$(last_log_line "$DONE/$x.md")"
            elif [[ -f $DIR/$x.md ]]; then
                printf '\n   ↳ predecessor [[%s]] still live (%s): %s\n' "$x" "${F_STATUS[$x]}" "$(last_log_line "$DIR/$x.md")"
            fi
        done
    done
}

cmd_brief() {
    local t=$1 g n ids
    if [[ $t == *#* ]]; then
        g=${t%%#*} n=${t#*#}
        if ! is_goal "$g" || [[ -z ${S_STATUS["$g#$n"]:-} ]]; then echo "brief: no session '$t'" >&2; exit 1; fi
        brief_session "$g" "$n"
        return 0
    fi
    if ! exists "$t"; then echo "brief: no task '$t'" >&2; exit 1; fi
    if is_goal "$t"; then
        n=$(session_next "$t")
        if [[ -z $n ]]; then printf '## What\n'; section "$DIR/$t.md" "## What"; printf '\n(no session planned)\n'; return 0; fi
        brief_session "$t" "$n"; return 0
    fi
    ids=$(sessions_of_task "$t")
    if [[ -z $ids ]]; then
        echo "(not scheduled in any goal — the task file alone)"; echo
        cat "$DIR/$t.md"; return 0
    fi
    for g in $ids; do brief_session "${g%%#*}" "${g#*#}"; printf '\n'; done
}

cmd_stats() {
    local s est act n=0 sized=0 both=0 sum_e=0 sum_a=0 over=0 under=0 exact=0
    for s in "${DONE_SLUGS[@]}"; do
        n=$((n + 1))
        est=${F_SIZE[$s]} act=${F_SESSIONS[$s]}
        if [[ -n $est ]]; then sized=$((sized + 1)); fi
        if [[ -n $est && -n $act ]]; then
            both=$((both + 1)); sum_e=$((sum_e + est)); sum_a=$((sum_a + act))
            if ((act > est)); then over=$((over + 1)); elif ((act < est)); then under=$((under + 1)); else exact=$((exact + 1)); fi
        fi
    done
    echo "closed: $n · with a size estimate: $sized · with size AND sessions recorded: $both"
    # The law used to quote "55 of the first 133 closed the day they opened" — a tally
    # that rotted the day it was written. Count it here instead ([[taskboard-size-calibration]]).
    local same=0 dated=0
    for s in "${DONE_SLUGS[@]}"; do
        if [[ -n ${F_OPENED[$s]} && -n ${F_CLOSED[$s]} ]]; then
            dated=$((dated + 1))
            if [[ ${F_OPENED[$s]} == "${F_CLOSED[$s]}" ]]; then same=$((same + 1)); fi
        fi
    done
    echo "closed the day they opened: $same of $dated dated"
    if ((both > 0)); then
        echo "estimated $sum_e sessions, took $sum_a — exact $exact · over $over · under $under"
    else
        echo "no calibration yet — record sessions=N at close (tools/tasks.sh close SLUG sessions=N)"
    fi
}

# ---- lint --------------------------------------------------------------------
ERRS=0 WARNS=0
err() { echo "lint: $1" >&2; ERRS=$((ERRS + 1)); return 0; }
warn() { echo "lint: WARN $1" >&2; WARNS=$((WARNS + 1)); return 0; }
date_ok() { [[ $1 =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; }
int_ok() { [[ $1 =~ ^[0-9]+$ ]]; }

# first body content is `## What` and the section has at least one non-blank
# line before the next heading
what_ok() {
    awk '
        BEGIN { fm = 0; started = 0; inwhat = 0; ok = 0 }
        fm < 2      { if ($0 == "---") fm++; next }
        !started    { if ($0 ~ /^[[:space:]]*$/) next
                      if ($0 == "## What") inwhat = 1
                      started = 1; next }
        inwhat && !ok { if ($0 ~ /^#/) inwhat = 0
                        else if ($0 !~ /^[[:space:]]*$/) ok = 1 }
        END { exit !ok }
    ' "$1"
}

# the position (1-based, FILE order) of session NUM in GOAL — the schedule is the file
# order, never the number: numbers keep their identity across a reorder (the taskboard
# law; measured 2026-09-03 when the walker's session 27 moved ahead of the picker's 26 and
# the number comparison called the picker "before its blocker" while the file said after)
session_pos() {
    local g=$1 want=$2 n i=0
    for n in ${G_SESS[$g]:-}; do
        i=$((i + 1))
        if [[ $n == "$want" ]]; then printf '%s' "$i"; return 0; fi
    done
    return 0
}

# first session number (in file order) of GOAL that lists SLUG, or nothing
first_session_with() {
    local g=$1 t=$2 n x
    for n in ${G_SESS[$g]:-}; do
        if [[ ${S_STATUS["$g#$n"]} == dropped ]]; then continue; fi
        for x in ${S_TASKS["$g#$n"]}; do
            if [[ $x == "$t" ]]; then printf '%s' "$n"; return 0; fi
        done
    done
    return 0
}

lint_sessions() {
    local g n id x m st running seen b msg k line p
    for line in "${SESS_BAD[@]:-}"; do if [[ -n $line ]]; then err "$line"; fi; done
    for g in "${LIVE_SLUGS[@]}"; do
        if ! is_goal "$g"; then continue; fi
        running=0 seen=" "
        for n in ${G_SESS[$g]:-}; do
            id="$g#$n" st=${S_STATUS[$id]} p=$(session_pos "$g" "$n")
            if [[ $seen == *" $n "* ]]; then err "$g#$n: duplicate session number"; fi
            seen+="$n "
            if ! in_list "$st" $SESSION_STATUSES; then err "$id: bad session status '$st' (want: $SESSION_STATUSES)"; fi
            if [[ $st == running ]]; then running=$((running + 1)); fi
            k=${S_KEY["$id:kind"]:-}
            if [[ -n $k ]] && ! in_list "$k" $KINDS; then err "$id: bad kind '$k' (want: $KINDS)"; fi
            if [[ $st == done && -z ${S_KEY["$id:record"]:-} ]]; then err "$id: done without a record: line"; fi
            if [[ $st != dropped && -z ${S_TASKS[$id]} ]]; then err "$id: no tasks: [[link]] — a session plans work on tasks"; fi
            for x in ${S_TASKS[$id]}; do
                if ! exists "$x"; then err "$id: tasks: '$x' does not exist"; fi
            done
            for x in $(links_in "${S_KEY["$id:after"]:-}"); do
                if ! exists "$x"; then err "$id: after: '$x' does not exist"
                elif [[ ${F_LIVE[$x]} == yes ]]; then
                    m=$(first_session_with "$g" "$x")
                    if [[ -z $m ]]; then
                        if [[ -z $(sessions_of_task "$x") ]]; then warn "$id: after: '$x' is live and scheduled nowhere"; fi
                    elif (($(session_pos "$g" "$m") >= p)); then err "$id: after: '$x' is scheduled in this goal at #$m — not earlier (file order is the schedule)"; fi
                fi
            done
            # parked intent rots: a planned/running session whose every task has closed
            if [[ $st == planned || $st == running ]]; then
                b=0
                for x in ${S_TASKS[$id]}; do if [[ ${F_LIVE[$x]:-} == yes ]]; then b=1; fi; done
                if ((b == 0)) && [[ -n ${S_TASKS[$id]} ]]; then err "$id: $st, but every task it lists is closed — mark it done (with a record:) or dropped"; fi
            fi
            # the schedule never places a blocked task before its blocker (Daniel, 2026-08-27):
            # a live blocker scheduled LATER in the same goal is an error; one scheduled
            # nowhere is a warning (nothing can order it); one in another goal is that
            # goal's order to keep — the cross-goal case is a note, not a verdict.
            # "Later" is FILE order (session_pos), never the number — see session_pos.
            if [[ $st == dropped ]]; then continue; fi
            for x in ${S_TASKS[$id]}; do
                if ! exists "$x" || [[ ${F_LIVE[$x]} != yes ]]; then continue; fi
                for b in $(printf '%s' "${F_BLOCK[$x]:-}" | tr ',' ' '); do
                    if ! exists "$b" || [[ ${F_LIVE[$b]} != yes ]]; then continue; fi
                    m=$(first_session_with "$g" "$b")
                    if [[ -n $m ]]; then
                        if (($(session_pos "$g" "$m") > p)); then err "$id schedules '$x' before its blocker '$b' (#$m, later in file order)"; fi
                    elif [[ -z $(sessions_of_task "$b") ]]; then
                        warn "$id: '$x' is blocked by '$b', which is scheduled nowhere"
                    fi
                done
            done
        done
        if ((running > 1)); then err "$g: $running sessions running — at most one per goal (a goal is one lane)"; fi
        if [[ ${F_STATUS[$g]} == active && $running == 0 ]]; then err "$g: goal is active but no session is running"; fi
        if [[ ${F_STATUS[$g]} != active && $running == 1 ]]; then err "$g: a session is running but the goal is not active"; fi
    done
    return 0
}

# ---- the task form ([[task-format-law]], Daniel 2026-09-06) -------------------
# A task is a goal you pick up: the route is designed in the session that does the
# work, so a live task carries What, an optional one-line Done means and its Log — and
# nothing an agent would have to invent before the work (a route, criteria). A goal
# adds Briefing and Sessions. Tasks written under the old form keep their text behind
# an `*Old form:` note (the exemption; docs/tasks/README.md) and drain as they close;
# a task opened after the change cannot claim the note. done/ is history, unchecked.
FORM_CHANGED=2026-09-06
form_ok() { # form_ok SLUG
    local s=$1 f=$DIR/$1.md h allowed form
    if awk '/^\*Old form:/ { found = 1; exit } END { exit !found }' "$f"; then
        if [[ -n ${F_OPENED[$s]} && ${F_OPENED[$s]} > "$FORM_CHANGED" ]]; then
            err "$s: opened ${F_OPENED[$s]}, after the form changed ($FORM_CHANGED) — it cannot carry the old-form note; write it in the task form"
        fi
        return 0
    fi
    if is_goal "$s"; then allowed="|What|Done means|Briefing|Sessions|Log|" form="What, Done means, Briefing, Sessions, Log"
    else allowed="|What|Done means|Log|" form="What, Done means, Log"; fi
    while IFS= read -r h; do
        if [[ $allowed != *"|$h|"* ]]; then
            err "$s: '## $h' is not in the task form ($form) — reasoning goes in the Log (docs/tasks/README.md)"
        fi
    done < <(awk 'BEGIN { fm = 0 } fm < 2 { if ($0 == "---") fm++; next } /^## / { print substr($0, 4) }' "$f")
    # Done means, when present, is one line: the outcome, never a list of criteria
    if section "$f" "## Done means" | awk '/^[[:space:]]*([-*]|[0-9]+[.)])[[:space:]]/ { found = 1; exit } END { exit !found }'; then
        err "$s: Done means is one line — the outcome, not a list"
    fi
    return 0
}

cmd_lint() {
    local s v p n deps bt unscheduled
    for s in "${DONE_SLUGS[@]}"; do
        if in_list "$s" "${LIVE_SLUGS[@]:-}"; then err "$s: exists in both $DIR/ and $DONE/"; fi
    done

    for s in "${LIVE_SLUGS[@]}" "${DONE_SLUGS[@]}"; do
        if [[ -z ${F_TITLE[$s]} ]]; then err "$s: missing title"; fi
        if [[ -z ${F_DESC[$s]} ]]; then err "$s: missing description"; fi
        if [[ -z ${F_AREA[$s]} ]]; then err "$s: missing area"; fi
        if [[ -z ${F_STATUS[$s]} ]]; then err "$s: missing status"
        elif ! in_list "${F_STATUS[$s]}" $STATUSES; then err "$s: bad status '${F_STATUS[$s]}'"; fi
        if [[ -n ${F_TYPE[$s]} ]] && ! in_list "${F_TYPE[$s]}" $TYPES; then err "$s: bad type '${F_TYPE[$s]}'"; fi
        if [[ -n ${F_PRIO[$s]} ]] && ! in_list "${F_PRIO[$s]}" $PRIORITIES; then err "$s: bad priority '${F_PRIO[$s]}'"; fi
        if [[ -n ${F_OPENED[$s]} ]] && ! date_ok "${F_OPENED[$s]}"; then err "$s: bad opened date '${F_OPENED[$s]}'"; fi
        if [[ -n ${F_CLOSED[$s]} ]] && ! date_ok "${F_CLOSED[$s]}"; then err "$s: bad closed date '${F_CLOSED[$s]}'"; fi
        if [[ -n ${F_SIZE[$s]} ]] && ! int_ok "${F_SIZE[$s]}"; then err "$s: size must be a session count, got '${F_SIZE[$s]}'"; fi
        if [[ -n ${F_SESSIONS[$s]} ]] && ! int_ok "${F_SESSIONS[$s]}"; then err "$s: sessions must be a count, got '${F_SESSIONS[$s]}'"; fi
        if is_goal "$s" && [[ -n ${F_SIZE[$s]} ]]; then err "$s: a goal has no size — its sessions carry the sizes"; fi

        # plain-words opener ([[tasks-plain-summary]], Daniel 2026-08-21): a live
        # task's body starts with `## What` — 2–3 sentences anyone can read, the
        # body twin of the board's one-line description. done/ is history and
        # keeps its original text.
        if [[ ${F_LIVE[$s]} == yes ]] && ! what_ok "$DIR/$s.md"; then
            err "$s: body must open with a non-empty '## What' plain-language section"
        fi
        # the task form — What, an optional one-line Done means, Log (form_ok above)
        if [[ ${F_LIVE[$s]} == yes ]]; then form_ok "$s"; fi

        # status ↔ location agreement
        if [[ ${F_LIVE[$s]} == yes ]]; then
            if in_list "${F_STATUS[$s]}" done dropped; then err "$s: status '${F_STATUS[$s]}' but file is live (move to $DONE/)"; fi
        else
            if ! in_list "${F_STATUS[$s]}" done dropped; then err "$s: in $DONE/ but status '${F_STATUS[$s]}'"; fi
            if [[ -z ${F_CLOSED[$s]} ]]; then err "$s: in $DONE/ without a closed date"; fi
        fi

        # links resolve
        p=${F_PARENT[$s]}
        if [[ -n $p ]] && ! exists "$p"; then err "$s: parent '$p' does not exist"; fi
        # an epic (a goal with a parent) nests under an ARC, never under a task
        if [[ -n $p ]] && exists "$p" && is_goal "$s" && ! is_goal "$p"; then err "$s: a goal's parent must be a goal — an epic nests under an arc, not under a task"; fi
        if [[ -n ${F_BLOCK[$s]} ]]; then
            IFS=', ' read -ra deps <<< "${F_BLOCK[$s]}"
            for v in "${deps[@]}"; do
                if [[ -n $v ]] && ! exists "$v"; then
                    err "$s: blocked-by '$v' does not exist"
                # A blocker that has CLOSED is not a blocker, and leaving it in the
                # front matter makes the board render a ready task as blocked — which
                # is how a session skips work that is actually next. Only live tasks
                # gate; clearing this is part of closing the blocker (2026-08-09,
                # found when forge-manamesh-cutover closed and its dependent still
                # read as blocked).
                elif [[ -n $v && ${F_LIVE[$s]} == yes && ${F_LIVE[$v]:-} != yes ]]; then
                    err "$s: blocked-by '$v' is closed — remove it (the blocker is done)"
                fi
            done
        fi

        # parent chains terminate
        p=$s n=0
        while [[ -n ${F_PARENT[$p]:-} ]] && exists "${F_PARENT[$p]}"; do
            p=${F_PARENT[$p]} n=$((n + 1))
            if ((n > 32)); then err "$s: parent cycle"; break; fi
        done
    done

    lint_sessions

    # `active` = being worked in a session. A scheduled task is active only inside a
    # RUNNING session (the goal is its lane); unscheduled work keeps the old shape —
    # at most one unscheduled task active at a time. Landing on the estate is NOT a
    # file fact (worktrees cannot see each other): that is the estate-sync hint.
    unscheduled=""
    for s in "${LIVE_SLUGS[@]}"; do
        if [[ ${F_STATUS[$s]} != active ]] || is_goal "$s"; then continue; fi
        v=""
        for p in $(sessions_of_task "$s"); do
            if [[ ${S_STATUS[$p]} == running ]]; then v=1; fi
        done
        if [[ -n $v ]]; then continue; fi
        if [[ -n $(sessions_of_task "$s") ]]; then
            err "$s: active, but none of its sessions is running ($(sessions_of_task "$s"))"
        else
            unscheduled+="$s "
        fi
    done
    n=$(printf '%s' "$unscheduled" | wc -w)
    if ((n > 1)); then err "$n unscheduled tasks active ($unscheduled) — at most one outside a running session; schedule them under a goal"; fi

    # every live task renders somewhere — the board must never hide a filed task
    bt=$(board_text)
    for s in "${LIVE_SLUGS[@]}"; do
        if [[ $bt != *"[[$s]]"* ]]; then err "$s: renders nowhere on the board"; fi
    done

    # the committed board must match the tasks — regenerate deliberately:
    # tools/tasks.sh board
    if [[ "$(current_board_block)" != "$bt" ]]; then
        err "board block in $README is stale — run tools/tasks.sh board"
    fi

    if [[ -z ${CI:-} && ${1-} != --no-live ]]; then sync_hint; fi
    if ((ERRS > 0)); then echo "lint: FAIL — $ERRS error(s)${WARNS:+, $WARNS warning(s)}"; exit 1; fi
    echo "tasks: OK — ${#LIVE_SLUGS[@]} live, ${#DONE_SLUGS[@]} done, board fresh${WARNS:+ ($WARNS warning(s))}"
}

# ---- new / close ---------------------------------------------------------------
cmd_new() {
    local slug=$1 type=$2 f=$DIR/$1.md today
    if ! in_list "$type" $TYPES; then echo "new: bad type '$type' (want: $TYPES)" >&2; exit 1; fi
    if [[ -e $f || -e $DONE/$slug.md ]]; then echo "new: $slug already exists" >&2; exit 1; fi
    today=$(date -u +%F)
    if [[ $type == goal ]]; then
        cat > "$f" <<EOF
---
title: $slug
description: ""
area: ""
type: goal
status: queued
priority: later
opened: $today
---

## What

## Briefing

## Sessions

## Log
- $today — opened.
EOF
        echo "new: $f — a goal: say the whole arc in ## What, plain words, and fill title/description/area. Add ## Done means (one line, the outcome) only if you know it; sessions come when it decomposes. Then: tools/tasks.sh board"
        return 0
    fi
    # A task is a goal you pick up (the task form, docs/tasks/README.md): the scaffold
    # asks for the goal in plain words and nothing else — no criteria, no route. Those
    # are designed in the session that does the work; asked for before it, an agent
    # invents them ([[task-format-law]]).
    cat > "$f" <<EOF
---
title: $slug
description: ""
area: ""
type: $type
status: queued
priority: later
size: 1
opened: $today
---

## What

## Log
- $today — opened.
EOF
    echo "new: $f — say the goal in ## What, plain words, and fill title/description/area. Add ## Done means (one line, the outcome) only if you know it; never steps or criteria — the route belongs to the session that does the work. Then: tools/tasks.sh board"
}

cmd_close() {
    local slug=$1 st=$2 sess=${3-} f=$DIR/$1.md today tmp
    if [[ $st != done && $st != dropped ]]; then echo "close: second arg must be 'dropped'" >&2; exit 1; fi
    if [[ ! -f $f ]]; then echo "close: no live task '$slug'" >&2; exit 1; fi
    if [[ -n $sess ]] && ! int_ok "$sess"; then echo "close: sessions must be a count (sessions=N)" >&2; exit 1; fi
    today=$(date -u +%F)
    tmp=$(mktemp)
    awk -v st="$st" -v today="$today" -v sess="$sess" '
        NR==1 { print; if ($0=="---") infm=1; next }
        infm==1 && $0=="---" { if (sess != "" && !seen) print "sessions: " sess; print "closed: " today; print; infm=2; next }
        infm==1 && /^status:/ { print "status: " st; next }
        infm==1 && /^closed:/ { next }
        infm==1 && /^sessions:/ { if (sess != "") { print "sessions: " sess; seen=1; next } }
        { print }' "$f" > "$tmp"
    mkdir -p "$DONE"
    mv "$tmp" "$DONE/$slug.md"
    rm "$f"
    echo "close: $slug → $DONE/ ($st). Add a closing Log line — and, if a session lists it, its record:."
}

# ---- main ---------------------------------------------------------------------
# usage [CMD] — the header's command lines (all of them, or CMD's), to stderr. awk, not
# grep: a match of none must not turn a refusal into set -e's exit 1.
usage() {
    awk -v c="${1-}" 'index($0, "#   tasks.sh " c (c == "" ? "" : " ")) == 1 {
        sub(/^#   /, "usage: "); print }' "$0" >&2
}
# refuse CMD ARG… — an argument a command does not take is a refusal, never something to
# drop (CLAUDE.md): nothing is read or written, exit 2.
refuse() {
    local c=$1; shift
    if (($# == 0)); then echo "tasks.sh $c: refused — an argument is missing" >&2
    else echo "tasks.sh $c: refused — it does not take: $*" >&2; fi
    usage "$c"
    exit 2
}

cmd=${1:-list}
if (($# > 0)); then shift; fi
case $cmd in
    list)  if (($# > 1)) || { (($# == 1)) && [[ $1 != --live ]]; }; then refuse list "$@"; fi
           load_all; cmd_list "${1-}" ;;
    lint)  if (($# > 1)) || { (($# == 1)) && [[ $1 != --no-live ]]; }; then refuse lint "$@"; fi
           load_all; cmd_lint "${1-}" ;;
    next)  if (($# > 1)); then refuse next "$@"; fi
           load_all; cmd_next "${1-}" ;;
    brief) if (($# != 1)); then refuse brief "$@"; fi
           load_all; cmd_brief "$1" ;;
    stats) if (($# > 0)); then refuse stats "$@"; fi
           load_all; cmd_stats ;;
    board) if (($# > 0)); then refuse board "$@"; fi
           load_all; cmd_board ;;
    new)   if (($# < 1 || $# > 2)); then refuse new "$@"; fi
           cmd_new "$1" "${2:-chore}" ;;
    close) if (($# < 1)); then refuse close "$@"; fi
           slug=$1; shift
           st=done sess=""
           for a in "$@"; do
               case $a in
                   dropped) st=dropped ;;
                   sessions=*) sess=${a#sessions=} ;;
                   *) refuse close "$a" ;;
               esac
           done
           cmd_close "$slug" "$st" "$sess"
           load_all; cmd_board ;;
    *)     echo "tasks.sh: no command '$cmd'" >&2; usage; exit 2 ;;
esac
