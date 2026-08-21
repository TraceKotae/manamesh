#!/usr/bin/env bash
# tools/tasks.sh — the task queue's one tool. Tasks are plain markdown files
# in docs/tasks/ (slug = filename, one file per task; closed tasks live in
# docs/tasks/done/). The format is the law in docs/tasks/README.md; this
# script only reads it — plus `new`/`close`/`board`, which write the same
# plain files a human would. Ported from edgewalk's tasks.sh 2026-08-03.
#
#   tasks.sh list            the live board (stdout)
#   tasks.sh lint            validate every task file + board freshness
#   tasks.sh new SLUG [TYPE] scaffold a task (change|bug|chore|verify|watch|investigate|epic)
#   tasks.sh close SLUG [dropped]  close a task and move it to done/
#   tasks.sh board           regenerate the board block in docs/tasks/README.md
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
BEGIN_MARK='<!-- BOARD:BEGIN — generated: tools/tasks.sh board — edit task files, not this block -->'
END_MARK='<!-- BOARD:END -->'

TYPES="change bug chore verify watch investigate epic"
STATUSES="queued active blocked done dropped"
PRIORITIES="front next later"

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

slug_of() { local b; b=$(basename "$1"); printf '%s' "${b%.md}"; }

in_list() {
    local x=$1 w; shift
    for w in "$@"; do
        if [[ $x == "$w" ]]; then return 0; fi
    done
    return 1
}

# ---- load every task into parallel maps -------------------------------------
declare -A F_TITLE F_DESC F_STATUS F_TYPE F_PRIO F_AREA F_PARENT F_BLOCK F_OPENED F_CLOSED F_LIVE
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
        F_LIVE[$s]=$live
        if [[ $live == yes ]]; then LIVE_SLUGS+=("$s"); else DONE_SLUGS+=("$s"); fi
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
    return 0
}

exists() { [[ -n ${F_LIVE[$1]:-} ]]; }

# ---- the board ---------------------------------------------------------------
icon() {
    case ${F_STATUS[$1]} in
        active) printf '●' ;;
        blocked) printf '◌' ;;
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

emit_tree() { # emit_tree SLUG [PAD] [DEPTH] — the task and its live descendants, alpha order per level
    local s=$1 pad=${2-} d=${3-0} c
    task_line "$pad" "$s"
    if ((d >= 32)); then return 0; fi # never hang on a parent cycle — rejecting those is lint's job
    for c in "${LIVE_SLUGS[@]}"; do
        if [[ ${F_PARENT[$c]} == "$s" ]]; then emit_tree "$c" "$pad    " $((d + 1)); fi
    done
    return 0
}

board_text() {
    local prio s any epics printed
    for prio in front next later; do
        any=""
        for s in "${LIVE_SLUGS[@]}"; do
            if [[ ${F_TYPE[$s]} == watch || ${F_TYPE[$s]} == epic ]]; then continue; fi
            if is_child "$s"; then continue; fi
            if [[ ${F_PRIO[$s]:-later} != "$prio" ]]; then continue; fi
            if [[ -z $any ]]; then printf '### %s\n' "${prio^}"; any=1; fi
            emit_tree "$s"
        done
        if [[ -n $any ]]; then printf '\n'; fi
    done
    epics=""
    for s in "${LIVE_SLUGS[@]}"; do
        if [[ ${F_TYPE[$s]} != epic ]]; then continue; fi
        if [[ -z $epics ]]; then printf '### Epics\n'; epics=1; fi
        emit_tree "$s"
    done
    if [[ -n $epics ]]; then printf '\n'; fi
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

cmd_list() { board_text; }

# ---- lint --------------------------------------------------------------------
ERRS=0
err() { echo "lint: $1" >&2; ERRS=$((ERRS + 1)); return 0; }
date_ok() { [[ $1 =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; }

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

cmd_lint() {
    local s v p n deps bt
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
        # an epic is intent before decomposition — it can never be the change in flight
        if [[ ${F_TYPE[$s]} == epic && ${F_STATUS[$s]} == active ]]; then err "$s: an epic is never active — break it into session-sized tasks first"; fi
        if [[ -n ${F_PRIO[$s]} ]] && ! in_list "${F_PRIO[$s]}" $PRIORITIES; then err "$s: bad priority '${F_PRIO[$s]}'"; fi
        if [[ -n ${F_OPENED[$s]} ]] && ! date_ok "${F_OPENED[$s]}"; then err "$s: bad opened date '${F_OPENED[$s]}'"; fi
        if [[ -n ${F_CLOSED[$s]} ]] && ! date_ok "${F_CLOSED[$s]}"; then err "$s: bad closed date '${F_CLOSED[$s]}'"; fi

        # plain-words opener ([[tasks-plain-summary]], Daniel 2026-08-21): a live
        # task's body starts with `## What` — 2–3 sentences anyone can read, the
        # body twin of the board's one-line description. done/ is history and
        # keeps its original text.
        if [[ ${F_LIVE[$s]} == yes ]] && ! what_ok "$DIR/$s.md"; then
            err "$s: body must open with a non-empty '## What' plain-language section"
        fi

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

    # at most one change in flight (CLAUDE.md): active = THE change in flight
    v=0
    for s in "${LIVE_SLUGS[@]}"; do
        if [[ ${F_STATUS[$s]} == active ]]; then v=$((v + 1)); fi
    done
    if ((v > 1)); then err "$v tasks active — at most one change in flight"; fi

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

    if ((ERRS > 0)); then echo "lint: FAIL — $ERRS error(s)"; exit 1; fi
    echo "tasks: OK — ${#LIVE_SLUGS[@]} live, ${#DONE_SLUGS[@]} done, board fresh"
}

# ---- new / close ---------------------------------------------------------------
cmd_new() {
    local slug=$1 type=$2 f=$DIR/$1.md today
    if ! in_list "$type" $TYPES; then echo "new: bad type '$type' (want: $TYPES)" >&2; exit 1; fi
    if [[ -e $f || -e $DONE/$slug.md ]]; then echo "new: $slug already exists" >&2; exit 1; fi
    today=$(date +%F)
    cat > "$f" <<EOF
---
title: $slug
description: ""
area: ""
type: $type
status: queued
priority: later
opened: $today
---

## What

## Goal

## Why now

## Done means

## Log
- $today — opened.
EOF
    echo "new: $f (fill title/description/area, then: tools/tasks.sh board)"
}

cmd_close() {
    local slug=$1 st=$2 f=$DIR/$1.md today tmp
    if [[ $st != done && $st != dropped ]]; then echo "close: second arg must be 'dropped'" >&2; exit 1; fi
    if [[ ! -f $f ]]; then echo "close: no live task '$slug'" >&2; exit 1; fi
    today=$(date +%F)
    tmp=$(mktemp)
    awk -v st="$st" -v today="$today" '
        NR==1 { print; if ($0=="---") infm=1; next }
        infm==1 && $0=="---" { print "closed: " today; print; infm=2; next }
        infm==1 && /^status:/ { print "status: " st; next }
        infm==1 && /^closed:/ { next }
        { print }' "$f" > "$tmp"
    mkdir -p "$DONE"
    mv "$tmp" "$DONE/$slug.md"
    rm "$f"
    echo "close: $slug → $DONE/ ($st). Add a closing Log line."
}

# ---- main ---------------------------------------------------------------------
cmd=${1:-list}
case $cmd in
    list)  load_all; cmd_list ;;
    lint)  load_all; cmd_lint ;;
    board) load_all; cmd_board ;;
    new)   if [[ $# -lt 2 ]]; then echo "usage: tasks.sh new SLUG [TYPE]" >&2; exit 1; fi
           cmd_new "$2" "${3:-chore}" ;;
    close) if [[ $# -lt 2 ]]; then echo "usage: tasks.sh close SLUG [dropped]" >&2; exit 1; fi
           cmd_close "$2" "${3:-done}"
           load_all; cmd_board ;;
    *)     sed -n '2,14p' "$0"; exit 1 ;;
esac
