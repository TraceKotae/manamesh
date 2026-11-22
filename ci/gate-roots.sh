#!/usr/bin/env bash
# ci/gate-roots.sh <flake-check log> <root dir> — what the forge gate's flake-check keeps on nixci's
# /nix volume: a root for every check it built, the three hosts' systems among them, read from the
# check's own log so that nothing is evaluated a second time ([[flake-check-evaluates-once]],
# [[gate-keeps-check-results]]; ADR-0070's amendment of 2026-11-15). ci/forge-gate.yml calls it.
#
# THE LOG. `nix flake check` prints, for each check, `checking derivation checks.x86_64-linux.<name>...`
# and then `derivation evaluated to <drv>` — the pair tools/merge-watch.sh also reads off the job's
# trace. nix may put a warning between the two; the next `checking` line ends the wait. A devShell
# prints the same pair under its own prefix and the check never builds it, so only checks count; a
# build log's lines carry their builder's `<name>> ` in front and never match, and neither do the
# bare output paths `--print-out-paths` prints after `all checks passed!`.
#
# THE ROOTS. A check's outputs come from `nix-store --query --outputs`, which reads the derivation
# and evaluates nothing (1.0 s for 80 checks on nixci, against 44 s for evaluating the three systems
# again). Each is linked as <dir>/<check>, an output other than `out` as <dir>/<check>-<output>.
# A finished check is mostly an empty file, so keeping all of them costs nothing measurable (80 checks
# on 2026-11-15: the 77 outputs beyond the three systems took under 1 MiB together); what it saves is
# running them all again after nixci's Monday collection (2026-10-19: 105 derivations in 1565 s).
#
# TWO VERDICTS. Every check rooted, or REFUSED with exit 1 and nothing linked: a log that names no
# check, a check without its derivation, a name this reading does not take, no system for msa2, nas
# or kopia, a derivation the store cannot answer for, or an output it does not hold. A zero taken
# for fine would let Monday's collection delete the systems' closures (125 GiB) and the next merge
# request run cold. ci/gate-roots.nix fires each refusal in the gate.
set -euo pipefail
[ $# -eq 2 ] || { echo "usage: gate-roots.sh <flake-check log> <root dir>" >&2; exit 2; }
log=$1 dir=$2
refuse() { echo "gate-roots: REFUSED — $*; nothing rooted" >&2; exit 1; }
# Read once, and a read that fails is a refusal; every count below reads this copy, so a count
# can only be a count, never a read that failed (errexit-lint's rule).
text=$(cat "$log") || refuse "cannot read $log"

prefix='checking derivation checks.x86_64-linux.'
pairs=$(printf '%s\n' "$text" | awk -v p="$prefix" '
    /^checking / { name = "" }
    index($0, p) == 1 && /\.\.\.$/ { name = substr($0, length(p) + 1); name = substr(name, 1, length(name) - 3) }
    name != "" && /^derivation evaluated to \/nix\/store\/[^ ]+\.drv$/ { print name, $4; name = "" }
')
named=$(printf '%s\n' "$text" | grep -c "^checking derivation checks\.x86_64-linux\." || true)
paired=$(printf '%s\n' "$pairs" | grep -c . || true)
[ "$named" -gt 0 ] || refuse "the log names no check (has nix changed how it words them?)"
[ "$paired" -eq "$named" ] || refuse "$named checks named, $paired with their derivation"
for h in msa2 nas kopia; do
    grep -q "^$h /nix/store/[^ ]*-nixos-system-$h-[^ ]*\.drv$" <<<"$pairs" || refuse "no system for $h"
done

links=()
while read -r name drv; do
    [[ $name =~ ^[A-Za-z_][A-Za-z0-9_\'-]*$ ]] || refuse "a check name this reading does not take: $name"
    base=${drv##*/}
    base=${base#*-}
    base=${base%.drv}
    outs=$(nix-store --query --outputs "$drv") || refuse "the store cannot say what $drv builds"
    [ -n "$outs" ] || refuse "$drv names no output"
    for out in $outs; do
        o=${out##*/}
        links+=("$name${o#*-"$base"} $out")
    done
done <<<"$pairs"
nix-store --check-validity "${links[@]#* }" || refuse "an output the check built is not in the store"

mkdir -p "$dir"
for l in "${links[@]}"; do ln -sfn "${l#* }" "$dir/${l%% *}"; done
echo "gc roots: $paired checks, ${#links[@]} outputs, under $dir"
