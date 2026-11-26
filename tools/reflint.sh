#!/usr/bin/env bash
# tools/reflint.sh — reference-integrity lint for the repo-as-memory
# ([[ref-integrity-lint]]). In a repo whose premise is "the repo is the only
# memory", a renamed file is silent memory corruption: the pointer keeps
# reading as authoritative while pointing at nothing. Six checks:
#
#   1. every relative markdown link in every .md resolves
#      (skips docs/tasks/done/ and docs/adr/ bodies — historical records keep
#      their original text; docs/adr/README.md IS checked, it's the live index)
#   2. docs/adr/README.md's index matches the directory both ways
#   3. task `adr:` anchors name real ADRs (live queue only)
#   4. backtick path mentions in CLAUDE.md exist
#      (path-shaped spans: /-joined, or a bare `*.md` name, which is a doc at the
#      repo's root — CLAUDE.md is mostly pointers since [[claude-md-trunk]], and
#      `update-guide.md` is one as much as `docs/README.md` is; placeholders like
#      `app/<svc>/` are ignored; deliberate historical mentions live in
#      ci/reflint-waivers.txt, and a waiver whose token no longer appears is
#      itself an error — the list only shrinks, the declared-pin mold)
#   5. CLAUDE.md stays short, narrow and undated ([[claude-md-plain]],
#      [[claude-md-trunk]]): at most CLAUDE_MD_LINE_BUDGET lines (default below),
#      no line wider than CLAUDE_MD_WIDTH characters, and no YYYY-MM-DD stamp.
#      The file every session loads grew 220 → 793 lines in sixteen days
#      after its last cull, one dated story at a time; the budget makes a
#      line in cost a line out, the width keeps the budget from being met by
#      widening lines, and a date is the tell of a story that belongs in the
#      chronicle. The env overrides exist for the fixture run.
#   6. tools/README.md names every tool in tools/, and every tool it names exists
#      ([[tools-readme]]) — the ADR-index mold, both directions. An entry is a
#      heading `### `tools/<name>` …`; the prefix is what makes it one, so the
#      note's commands from elsewhere on the estate never count.
#   7. every ADR-NNNN that CLAUDE.md names is an ADR in docs/adr/
#      ([[claude-md-trunk]]) — the pointers that are not paths.
#   8. nothing outside the files that describe CLAUDE.md names it ([[claude-md-trunk]]):
#      every session reads it, so a comment states its reason in its own words.
#
#   reflint.sh [--root DIR]   # --root: run checks 1, 4, 5, 6, 7 and 8 against DIR instead
#                             # (the fixture inversion in ci/forge-gate.yml)
#
# Any other argument is refused (exit 2): a mistyped --root used to run the
# repo checks and say OK about a tree nobody asked for.
#
# Plain bash + grep/sed only — runs anywhere, no flake.
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C

ROOT=.
FIXTURE=0
refuse() { echo "reflint: refused — it takes [--root DIR], not: $*" >&2; exit 2; }
case $# in
  0) ;;
  2) if [ "$1" = "--root" ]; then ROOT=$2; FIXTURE=1; else refuse "$@"; fi ;;
  *) refuse "$@" ;;
esac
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
      */*) : ;;                                             # /-joined
      *.md) : ;;                                            # a doc at the root
      *) continue ;;
    esac
    grep -Eq '^[A-Za-z0-9._/-]+$' <<<"$span" || continue
    grep -q '[A-Za-z]' <<<"$span" || continue    # no bare subnets
    if [ -f "$WAIVERS" ] && grep -qxF "$span" "$WAIVERS"; then continue; fi
    [ -e "$ROOT/$span" ] || err "CLAUDE.md: path mention does not exist ($span)"
  done < <(grep -o '`[^`]*`' "$cmd_file" | sed 's/^`//; s/`$//' | sort -u)
done

# ---- 5. CLAUDE.md stays short, narrow and undated ----------------------------
# The budget is the trunk's length when it landed, rounded up to the next ten (Daniel,
# [[claude-md-trunk]]): 216 lines → 220. Before it, 260 → 270 with [[claude-md-truth]],
# after edits from 09-13 on had held 260 by widening lines (92 → 113 characters) — a
# budget kept that way is not one, hence the width, at the trunk's 94 plus room.
# Characters, not bytes: under LC_ALL=C a "—" is three, so the UTF-8 continuation
# bytes (0x80–0xBF) are dropped before the count.
CLAUDE_MD_LINE_BUDGET=${CLAUDE_MD_LINE_BUDGET:-220}
CLAUDE_MD_WIDTH=${CLAUDE_MD_WIDTH:-100}
for cmd_file in "$ROOT/CLAUDE.md"; do
  [ -f "$cmd_file" ] || continue
  lines=$(wc -l < "$cmd_file")
  [ "$lines" -le "$CLAUDE_MD_LINE_BUDGET" ] \
    || err "CLAUDE.md is over its line budget ($lines > $CLAUDE_MD_LINE_BUDGET) — a line in costs a line out"
  # the strip runs on its own: in a pipe into grep, a failed sed would read as "no wide line"
  if stripped=$(sed 's/[\x80-\xBF]//g' "$cmd_file"); then
    while IFS= read -r wide; do
      err "CLAUDE.md: line ${wide%%:*} is wider than $CLAUDE_MD_WIDTH characters — wrap it; a wide line is a budget kept by widening"
    done < <(grep -n ".\{$((CLAUDE_MD_WIDTH + 1)),\}" <<< "$stripped")
  else
    err "CLAUDE.md: width unread — sed could not strip its multibyte characters"
  fi
  while IFS= read -r hit; do
    err "CLAUDE.md: date stamp at $hit — a story goes to the chronicle, an operating fact to its front door"
  done < <(grep -noE '\b20[0-9]{2}-[0-9]{2}-[0-9]{2}\b' "$cmd_file")
done

# ---- 6. tools/README.md and tools/ agree, both ways ---------------------------
# sed, not grep, reads the entries: a note with none must still reach the checks below
# and name every tool, not end the run in set -e's silence.
if [ -d "$ROOT/tools" ]; then
  note="$ROOT/tools/README.md"
  if [ ! -f "$note" ]; then
    err "tools/ has no README.md — every tool gets an entry in its note"
  else
    listed=$(sed -n 's/^### `tools\/\([^`][^`]*\)`.*/\1/p' "$note" | sort -u)
    while IFS= read -r f; do
      name=$(basename "$f")
      grep -qxF "$name" <<< "$listed" \
        || err "tools/$name has no entry in tools/README.md (a tool without an entry)"
    done < <(find "$ROOT/tools" -maxdepth 1 -type f ! -name README.md | sort)
    while IFS= read -r name; do
      [ -n "$name" ] || continue
      [ -f "$ROOT/tools/$name" ] \
        || err "tools/README.md has an entry for tools/$name, which does not exist (an entry without its tool)"
    done <<< "$listed"
  fi
fi

# ---- 7. every ADR CLAUDE.md names exists --------------------------------------
# An ADR number is a pointer that check 4 cannot see: no slash, no backticks.
for cmd_file in "$ROOT/CLAUDE.md"; do
  [ -f "$cmd_file" ] || continue
  while IFS= read -r num; do
    found=no
    for adr in "$ROOT/docs/adr/${num#ADR-}"-*.md; do [ -f "$adr" ] && found=yes; done
    [ "$found" = yes ] || err "CLAUDE.md: $num names no ADR in docs/adr/"
  done < <(grep -oE '\bADR-[0-9]{4}\b' "$cmd_file" | sort -u)
done

# ---- 8. nothing outside the files that describe CLAUDE.md names it -------------
# A comment that cites "(CLAUDE.md)" outlives the line it pointed at: the 09-06 cull left
# comments citing lessons it had removed, one of them a line that was false
# ([[claude-md-trunk]]). Every session reads CLAUDE.md at its start, so nothing needs to
# point at it (Daniel): a comment states its reason in its own words, or points at the
# lesson's home — an ADR, a doc, a task. Not read, each for its reason: the task files
# and ADR bodies keep their text by law (history in transit; records amended, never
# rewritten); this file, the gate, the waivers and the two notes that describe CLAUDE.md
# speak of it as a file; obsidianai, its agent box, silverbullet-sync and estate-graph's
# self-test mean another CLAUDE.md.
CITE_SKIP='^(docs/tasks/|docs/adr/[0-9]|CLAUDE\.md$|ci/reflint-fixture/|ci/reflint-waivers\.txt$|tools/reflint\.sh$|ci/forge-gate\.yml$|docs/README\.md$|tools/README\.md$|app/obsidianai/|hosts/msa2/obsidianai-box/|app/silverbullet-sync/|tools/estate-graph\.py$)'
if [ -f "$ROOT/CLAUDE.md" ]; then
  # dot-directories are skipped as a class: .git, and the worktrees tools park under .claude
  hits=$(grep -rnIH --exclude-dir='.?*' 'CLAUDE\.md' "$ROOT") \
    || [ $? -eq 1 ] || err "check 8 unread — the search for mentions of CLAUDE.md failed"
  # the sentinel: the notes that describe CLAUDE.md always name it, so a search that finds
  # no mention at all did not look — never "nothing names it"
  [ -n "$hits" ] || err "check 8 unread — the search found no mention of CLAUDE.md anywhere"
  while IFS= read -r hit; do
    [ -n "$hit" ] || continue
    file=${hit%%:*}; rest=${hit#*:}; line=${rest%%:*}
    rel=${file#"$ROOT"/}
    [[ $rel =~ $CITE_SKIP ]] && continue
    err "$rel:$line names CLAUDE.md — every session reads it; state the reason in its own words"
  done <<< "$hits"
fi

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
