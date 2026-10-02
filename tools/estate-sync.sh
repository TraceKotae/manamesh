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
#   press   update_press.point / verdict          a point with no verdict IS a run (app/hub/README.md)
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
    point=$(jq -r '.update_press.point // ""' <<<"$body" 2>/dev/null)
    verdict=$(jq -r '.update_press.verdict // ""' <<<"$body" 2>/dev/null)
    pipoint=$(jq -r '.update_press.pi_round.point // ""' <<<"$body" 2>/dev/null)
    piverdict=$(jq -r '.update_press.pi_round.verdict // ""' <<<"$body" 2>/dev/null)
    if [[ -n $point && -z $verdict ]]; then warn "press running at $point — one change in flight is the press"; fi
    if [[ -n $pipoint && -z $piverdict ]]; then warn "Pi round running at $pipoint"; fi
fi

if ((warns == 0 && unknown == 0)); then
    echo "OK: estate in sync — main = deploy = applied on msa2/nas/kopia ($(short "$main")); no press running"
fi
exit 0
