#!/usr/bin/env bash
# tools/reflint.sh — reference-integrity lint for the repo-as-memory
# ([[ref-integrity-lint]]). In a repo whose premise is "the repo is the only
# memory", a renamed file is silent memory corruption: the pointer keeps
# reading as authoritative while pointing at nothing. Four checks:
#
#   1. every relative markdown link in every .md resolves
#      (skips docs/tasks/done/ and docs/adr/ bodies — historical records keep
#      their original text; docs/adr/README.md IS checked, it's the live index)
#   2. docs/adr/README.md's index matches the directory both ways
#   3. task `adr:` anchors name real ADRs (live queue only)
#   4. backtick path mentions in CLAUDE.md exist
#      (path-shaped spans only; placeholders like `app/<svc>/` are ignored;
#      deliberate historical mentions live in ci/reflint-waivers.txt, and a
#      waiver whose token no longer appears is itself an error — the list
#      only shrinks, the declared-pin mold)
#
#   reflint.sh [--root DIR]   # --root: run checks 1+4 against DIR instead
#                             # (the fixture inversion in ci/forge-gate.yml)
#
# Plain bash + grep/sed only — runs anywhere, no flake.
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C

ROOT=.
FIXTURE=0
if [ "${1:-}" = "--root" ]; then ROOT=${2:?--root needs a dir}; FIXTURE=1; fi
WAIVERS=ci/reflint-waivers.txt

ERRS=0
err() { echo "reflint: $1"; ERRS=$((ERRS + 1)); }

# ---- 1. relative markdown links resolve --------------------------------------
# Inline links only: [text](target). Skips absolute URLs/paths, mailto:,
# pure-fragment links; strips #fragment and a trailing "title".
while IFS= read -r file; do
  dir=$(dirname "$file")
  # one target per line; tolerate several links on one source line
  while IFS= read -r target; do
    case "$target" in
      http://*|https://*|mailto:*|'#'*|/*) continue ;;
      *'{'*) continue ;;                      # template placeholder, not a link
    esac
    target=${target%%#*}                      # drop fragment
    target=${target%% \"*}                    # drop "title"
    [ -n "$target" ] || continue
    [ -e "$dir/$target" ] || err "$file: dead link ($target)"
  done < <(sed '/^ *```/,/^ *```/d' "$file" | sed 's/`[^`]*`//g' \
             | grep -o ']([^)]*)' | sed 's/^](//; s/)$//')
done < <(find "$ROOT" -name '*.md' \
           -not -path '*/.git/*' \
           -not -path '*/docs/tasks/done/*' \
           \( -not -path '*/docs/adr/*' -o -name 'README.md' \) \
           -not -path '*/.terraform/*' \
           -not -path '*/.pytest_cache/*' \
           -not -path '*/ci/reflint-fixture/*')

# ---- 4. CLAUDE.md backtick paths exist ---------------------------------------
# A span counts as a path when it is /-joined, plain-charset, has a letter,
# and isn't an IP/subnet. Spaces, globs and <placeholders> disqualify.
for cmd_file in "$ROOT/CLAUDE.md"; do
  [ -f "$cmd_file" ] || continue
  while IFS= read -r span; do
    case "$span" in
      /*) continue ;;                                       # absolute = URL path
      */*) : ;; *) continue ;;                              # must be /-joined
    esac
    printf '%s' "$span" | grep -Eq '^[A-Za-z0-9._/-]+$' || continue
    printf '%s' "$span" | grep -q '[A-Za-z]' || continue    # no bare subnets
    if [ -f "$WAIVERS" ] && grep -qxF "$span" "$WAIVERS"; then continue; fi
    [ -e "$ROOT/$span" ] || err "CLAUDE.md: path mention does not exist ($span)"
  done < <(grep -o '`[^`]*`' "$cmd_file" | sed 's/^`//; s/`$//' | sort -u)
done

# stale waivers: a waived token no longer mentioned is residue — remove it
if [ "$FIXTURE" -eq 0 ] && [ -f "$WAIVERS" ]; then
  while IFS= read -r w; do
    case "$w" in ''|'#'*) continue ;; esac
    grep -qF "\`$w\`" CLAUDE.md || err "waiver stale ($w no longer in CLAUDE.md)"
  done < "$WAIVERS"
fi

# ---- 2 + 3 run against the real repo only ------------------------------------
if [ "$FIXTURE" -eq 0 ]; then
  # ADR index ↔ directory, both ways
  for f in docs/adr/[0-9]*.md; do
    base=$(basename "$f")
    grep -qF "$base" docs/adr/README.md || err "ADR unindexed ($base)"
  done
  while IFS= read -r ref; do
    [ -e "docs/adr/$ref" ] || err "ADR index row is dead ($ref)"
  done < <(grep -oE '[0-9]{4}-[A-Za-z0-9-]+\.md' docs/adr/README.md | sort -u)

  # task adr: anchors name real ADRs
  for t in docs/tasks/*.md; do
    [ "$(basename "$t")" = "README.md" ] && continue
    while IFS= read -r num; do
      ls "docs/adr/${num#ADR-}"-*.md >/dev/null 2>&1 \
        || err "$t: adr anchor names no ADR ($num)"
    done < <(sed -n '/^---$/,/^---$/p' "$t" | grep '^adr:' \
               | grep -oE 'ADR-[0-9]{4}' || true)
  done
fi

if [ "$ERRS" -gt 0 ]; then echo "reflint: FAIL — $ERRS error(s)"; exit 1; fi
echo "reflint: OK"
