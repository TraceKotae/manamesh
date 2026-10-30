#!/usr/bin/env bash
# tools/tasks.sh — the task board's tool, the copy this repo pins (`tools/tasks.sh manual`).
set -euo pipefail
cd "$(dirname "$0")/.."
pin='(builtins.fetchTree (builtins.fromJSON (builtins.readFile ./flake.lock)).nodes.estate-lib.locked).outPath'
nix=(nix --extra-experimental-features 'nix-command flakes' eval --impure --raw --expr "$pin")
lib=$("${nix[@]}" --offline 2>/dev/null) || lib=$("${nix[@]}") || {
    echo "tools/tasks.sh: cannot read the estate-lib flake.lock pins. With the forge dark, a clone runs too: from this repo, bash /path/to/estate-lib/tasks/tasks.sh" >&2
    exit 1
}
if [[ -n ${CI:-} ]]; then echo "tools/tasks.sh: running $lib/tasks/tasks.sh" >&2; fi
exec bash "$lib/tasks/tasks.sh" "$@"
