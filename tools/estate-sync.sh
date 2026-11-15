#!/usr/bin/env bash
# tools/estate-sync.sh — is the estate in sync with the repo? A HINT for a session
# about to merge, never a gate ([[taskboard-schedule]], Daniel 2026-08-27: a broken
# tip that cannot apply and cannot be overridden is a risk the repo must never
# introduce — so nothing reads this exit code; the FF gate stays the only hard
# boundary and keeps its Owner override).
#
# Three sources, each answered by name; "could not look" prints UNKNOWN, never OK
# (the rollup rule: what a probe could not look at is not a state it learned):
#   forge   git ls-remote origin main deploy      main ≠ deploy → the gate is pending or red
#   hub     https://hub.manamesh.org/api/host     deploy (msa2) + fleet.{nas,kopia}:
#                                                 applied / staged / quarantined vs deploy's tip
#   press   .press, the press's own entry         main closed, a hold, or part 2 or 3 in flight → WARN;
#           (hosts/msa2/press/feed.py)            no entry, one that could not read what it is made
#                                                 from, one that does not say whether main is open, or a
#                                                 word this tool does not know → UNKNOWN. Part 1 in
#                                                 flight is no change in flight: it builds on msa2
#                                                 and touches no box and no repo (ADR-0102).
# The Pis are not read here: they land from their own repos through the Pi lane
# (ADR-0078), and their facts live under /api/host.pis for a hand read.
#
# Output: one OK line, or WARN lines, or UNKNOWN lines. Exit 0 always — the verdict is
# the printed line. It takes no arguments, and refuses any (exit 2) before reading
# anything: an argument it does not understand is a refusal, never something to drop.
set -uo pipefail
if (($# > 0)); then echo "estate-sync: refused — it takes no arguments, not: $*" >&2; exit 2; fi
cd "$(dirname "$0")/.." || exit 2

HUB=${HUB_API:-https://hub.manamesh.org/api/host}
TIMEOUT=${SYNC_TIMEOUT:-8}
warns=0 unknown=0
warn() { echo "WARN: $1"; warns=$((warns + 1)); }
unk() { echo "UNKNOWN: $1"; unknown=$((unknown + 1)); }
short() { printf '%s' "${1:0:7}"; }

# --- forge: main vs deploy ----------------------------------------------------
main="" deploy=""
if refs=$(timeout "$TIMEOUT" git ls-remote origin refs/heads/main refs/heads/deploy 2>/dev/null) && [[ -n $refs ]]; then
    main=$(awk '$2=="refs/heads/main"{print $1}' <<<"$refs")
    deploy=$(awk '$2=="refs/heads/deploy"{print $1}' <<<"$refs")
    if [[ -z $main || -z $deploy ]]; then unk "forge answered without both main and deploy tips"
    elif [[ $main != "$deploy" ]]; then warn "main ≠ deploy — the gate is pending or red (main $(short "$main"), deploy $(short "$deploy"))"
    fi
else
    unk "forge unreachable — main/deploy tips not read (git ls-remote origin)"
fi

# --- hub: host deploy states + the press --------------------------------------
if ! command -v jq >/dev/null 2>&1; then
    unk "jq missing — host deploy states and the press not read"
elif ! body=$(curl -fsS --max-time "$TIMEOUT" "$HUB" 2>/dev/null) || [[ -z $body ]]; then
    unk "hub unreachable ($HUB) — host deploy states and the press not read"
elif ! jq -e 'type == "object" and (.collected_at | type == "string")' <<<"$body" >/dev/null 2>&1; then
    # The hub answers while its container restarts, with something that is not the feed. A
    # body jq cannot read left every check below silent, and silence here printed OK
    # (measured 2026-10-02 on a doctored answer, [[merge-watch]]).
    unk "the hub answered with something that is not the feed ($HUB) — host deploy states and the press not read"
else
    # host <TAB> applied <TAB> staged <TAB> quarantined <TAB> live — absent values are
    # the literal "null", never empty: `read` collapses empty tab fields and the
    # columns shift (measured 2026-08-27: every host read "staged true").
    seen=" "
    while IFS=$'\t' read -r h applied staged quarantined live; do
        seen+="$h "
        if [[ $live == false ]]; then unk "$h: hub holds no live deploy state (last: applied $(short "$applied"))"; continue; fi
        if [[ $quarantined != null ]]; then warn "$h: quarantined $(short "$quarantined") — a landing was rolled back"; fi
        if [[ $staged != null ]]; then warn "$h: staged $(short "$staged"), reboot owed"; fi
        if [[ $applied == null ]]; then
            unk "$h: the feed carries no applied commit for it"
        elif [[ -n $deploy && $applied != "$deploy" ]]; then
            warn "$h: applied $(short "$applied"), deploy is $(short "$deploy") — converging (or stuck: check hosts_$h)"
        fi
    done < <(jq -r '
        def row(h; d; live): [h, (d.applied // "null"), (d.staged // "null"), (d.quarantined // "null"), live] | @tsv;
        row("msa2"; .deploy // {}; (.deploy != null)),
        ((.fleet // {}) | to_entries[] | row(.key; .value; (.value.live // false)))' <<<"$body" 2>/dev/null)
    # The roster is this tool's own: a box the feed does not name was not read, and the OK
    # line below names all three — a dead producer must never quietly shrink the fleet.
    for h in msa2 nas kopia; do
        [[ $seen == *" $h "* ]] || unk "$h: absent from the hub's feed — its deploy state not read"
    done
    # --- the press: its own entry on the feed ------------------------------------------------
    # What holds a landing is a part that changes the estate — part 2 stages every box, part 3
    # reboots them — a main the press has closed, and a hold. An entry that is missing, that
    # says it could not read what it is made from — a part's status, or where the press stands,
    # in which case its `main` is null and never `open` — or that says something this tool does
    # not know is UNKNOWN: whether main is closed was not read. The old press's record
    # (`update_press`) is read here no more; its units are gone.
    press=$(jq -c '.press // null' <<<"$body" 2>/dev/null)
    if [[ -z $press || $press == null ]]; then
        unk "the hub's feed carries no entry of the press — whether a part is running or main is closed was not read"
    elif [[ $(jq -r '.schema // ""' <<<"$press" 2>/dev/null) != press-feed/v1 ]]; then
        unk "the press's entry on the feed is not a press-feed/v1 — whether a part is running or main is closed was not read"
    else
        unread=$(jq -r '.unread // ""' <<<"$press")
        [[ -z $unread ]] || unk "the press could not read its own state — ${unread:0:120}"
        pmain=$(jq -r '.stands.main // ""' <<<"$press")
        case $pmain in
            open) ;;
            closed) warn "main is closed by the press — an update is staged, and nothing lands until part 3 has ended" ;;
            "") unk "the press's entry does not say whether main is open or closed" ;;
            *) unk "the press's entry says main is '$pmain', which this tool does not know" ;;
        esac
        hold=$(jq -r '.stands.hold | if . == null then "" else "\(.box // "?"): \(.why // "it gives no reason")" end' <<<"$press")
        [[ -z $hold ]] || warn "the press is held at $hold"
        flying=$(jq -r '.run | if . != null and .outcome == "running" then (.part | tostring) else "" end' <<<"$press")
        case $flying in
            "" | 1) ;;
            2 | 3) warn "the press's part $flying is running — one change in flight is the press" ;;
            *) unk "the press's entry names a part '$flying' in flight, which this tool does not know" ;;
        esac
    fi
fi

if ((warns == 0 && unknown == 0)); then
    echo "OK: estate in sync — main = deploy = applied on msa2/nas/kopia ($(short "$main")); main is open and no part of the press is changing the estate"
fi
exit 0
