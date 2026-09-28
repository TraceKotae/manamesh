#!/usr/bin/env bash
# ci/authentik-upgrade-ticket.sh — authentik's ADMISSION TICKET ([[press-release-lines]], session 4 of
# [[authentik-sign-in]]): nextcloud's mold (ci/nextcloud-upgrade-ticket.sh) on the third path-ruled
# service. Same fail-closed contract — RED means "this merge is not admissible yet", never "try anyway";
# anything unreadable is UNKNOWN, and unknown parks.
#
# THE PATH RULE. Authentik's release lines are taken in order, from the newest patch of the current one
# (upstream's upgrade.mdx), and an older image only WARNS on a newer database (lifecycle/migrate.py) — so
# a move backwards starts, runs on a schema it does not know, and the way back is the Kopia restore
# (app/authentik/README.md §Backup and restore), never a version rollback through the pin. The press's
# walker cannot propose one (`line_target_refusal`, hosts/msa2/update-press/update-press.py); this ticket
# exists for the HAND MR — above all the revert of a press MR after its move landed, which is the
# natural reflex when a new version misbehaves and exactly the move that must not happen.
#
# The checks, over app/authentik/image.nix at the MR base and at this MR's head:
#
#   1. NO DOWNGRADE of the version — compared by number, never as text (2026.10 is above 2026.8).
#   2. CONTRACT ↔ PIN — the `trackedTag` line (`2026.8`) is the pin's line
#      (`finalImageTag = "2026.8.3-<12hex>"`): a hop that moved one line and not the other would have the
#      walker refresh a different line than the one running.
#   3. TAG ↔ DIGEST — finalImageTag ends with imageDigest's first 12 hex (the tag IS the pin, ADR-0075;
#      the gitlab ticket's check, kept verbatim). A pin label is exactly `<Y>.<M>.<P>-<12hex>` — a
#      pre-release label (`2026.11.0-rc1-…`) does not parse, so it parks.
#
# NOT here, said so in the output: a SKIPPED line and a hop from a patch that is not its line's newest.
# Both need the registry's tag list, and this ticket reads nothing but the two recipes — a gate that parks
# the press's whole MR on a registry blip would stop every update for a one-recipe cause. The walker
# enforces both for the press (`pick_line`), and the image refuses a skipped line at start, before any
# migration, so a hand skip fails its landing with the database untouched.
#
# TEETH, PROVEN EVERY RUN: a seeded case matrix runs on every pipeline and the job fails if any case
# returns the wrong verdict (the house mold). No network, no credential. Pure bash, no awk/sed —
# inherited from the mold and kept for the same reason.

set -uo pipefail

RECIPE="app/authentik/image.nix"

die()  { echo "TICKET RED: $*" >&2; exit 1; }
note() { echo "ticket: $*"; }

# stdin: an image.nix; $1: field name → its double-quoted value, or "UNPARSABLE" (≠1 matching line / no
# quoted value). One attr per line, literal strings — the recipe contract every ticket and the walker parse.
extract_nix_field() {
  local lines n v
  lines=$(grep -E "^[[:space:]]*$1[[:space:]]*=" || true)
  n=$(printf '%s\n' "$lines" | grep -c '^..*$')
  if [ "$n" -ne 1 ]; then echo "UNPARSABLE"; return 0; fi
  case "$lines" in *\"*\"*) ;; *) echo "UNPARSABLE"; return 0;; esac
  v=${lines#*\"}
  v=${v%%\"*}
  if [ -n "$v" ]; then printf '%s\n' "$v"; else echo "UNPARSABLE"; fi
}

# $1: a pin label → its version `Y.M.P`, or "UNPARSABLE". The shape the walker writes: exactly
# `<Y>.<M>.<P>-<12 hex>` (`2026.8.3-ab9b4e8cc4ab`). Anything else — a pre-release, a `v`, a missing
# digest suffix — is not this recipe's pin.
version_of() {
  if [[ $1 =~ ^([0-9]+)\.([0-9]+)\.([0-9]+)-[0-9a-f]{12}$ ]]; then
    printf '%s.%s.%s\n' "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}"
  else
    echo "UNPARSABLE"
  fi
}

# $1: a trackedTag → the release line `Y.M`, or "UNPARSABLE" (a patch, a name, a shape are not lines).
line_tag_of() {
  if [[ $1 =~ ^[0-9]+\.[0-9]+$ ]]; then printf '%s\n' "$1"; else echo "UNPARSABLE"; fi
}

# $1 $2: two `Y.M.P` versions → prints -1, 0 or 1, comparing each part as a NUMBER.
cmp_versions() {
  local -a a b
  local i
  IFS=. read -r -a a <<< "$1"
  IFS=. read -r -a b <<< "$2"
  for i in 0 1 2; do
    if (( 10#${a[i]} < 10#${b[i]} )); then echo -1; return 0; fi
    if (( 10#${a[i]} > 10#${b[i]} )); then echo 1; return 0; fi
  done
  echo 0
}

# $1 base version, $2 head version, $3 head trackedTag line. Prints the reason; returns 0 = admissible,
# 1 = refused. Pure — the seeded matrix runs it.
verdict() {
  local ov=$1 nv=$2 tl=$3 c
  c=$(cmp_versions "$nv" "$ov")
  if [ "$c" = -1 ]; then
    echo "DOWNGRADE $ov → $nv — an older Authentik only warns on a newer database and runs on it; the way back is the Kopia restore of /var/lib/authentik (app/authentik/README.md §Backup and restore), never the pin"
    return 1
  fi
  if [ "${nv%.*}" != "$tl" ]; then
    echo "trackedTag line $tl ≠ pin line ${nv%.*} — the contract line and the pin move together (the walker would refresh line $tl while ${nv%.*} runs)"
    return 1
  fi
  if [ "$c" = 0 ]; then
    echo "version $ov unchanged (a digest refresh, or another key); trackedTag agrees"
  elif [ "${ov%.*}" = "${nv%.*}" ]; then
    echo "patch move $ov → $nv inside line ${nv%.*}; trackedTag agrees"
  else
    echo "line move ${ov%.*} → ${nv%.*} ($ov → $nv); trackedTag agrees — NOT checked here: that ${nv%.*} is the next line and $ov its line's newest patch (the walker's pick_line enforces both for the press; the image refuses a skipped line at start, before any migration)"
  fi
  return 0
}

# $1 an image.nix path in this checkout: finalImageTag must end with imageDigest's first 12 hex — the
# gitlab ticket's check, verbatim.
check_tag_digest() {
  local f=$1 tag dig
  tag=$(extract_nix_field finalImageTag < "$f")
  dig=$(extract_nix_field imageDigest < "$f")
  if [ "$tag" = "UNPARSABLE" ] || [ "$dig" = "UNPARSABLE" ]; then
    die "$f: finalImageTag or imageDigest is UNPARSABLE — one attr per line, literal quoted strings (this parser is the shape contract)"
  fi
  dig=${dig#sha256:}
  case "$tag" in
    *"${dig:0:12}") ;;
    *) die "$f: finalImageTag '$tag' does not end with imageDigest's first 12 hex ('${dig:0:12}') — the tag IS the pin (ADR-0075); refresh them together" ;;
  esac
}

# --- red-on-seeded: the gate proves its own teeth on every run ------------------------------------
SELFTEST_FAILS=0
CASES=0
_case() {  # $1 green|red, $2 base version, $3 head version, $4 head trackedTag line, $5 label
  local out rc
  CASES=$(( CASES + 1 ))
  out=$(verdict "$2" "$3" "$4"); rc=$?
  if [ "$1" = green ] && [ "$rc" -ne 0 ]; then
    echo "SELFTEST FAIL [$5]: expected ADMISSIBLE, got refusal: $out" >&2; SELFTEST_FAILS=1
  elif [ "$1" = red ] && [ "$rc" -eq 0 ]; then
    echo "SELFTEST FAIL [$5]: expected REFUSAL, got: $out" >&2; SELFTEST_FAILS=1
  fi
}
_case green 2026.8.3  2026.8.3  2026.8  "same version (a digest refresh)"
_case green 2026.8.3  2026.8.4  2026.8  "a patch move"
_case green 2026.8.3  2026.11.0 2026.11 "a line move, the contract moved with it"
_case green 2026.8.3  2026.10.0 2026.10 "10 is above 8 — by number, never as text"
_case green 2025.12.6 2026.2.0  2026.2  "a new year's line"
_case red   2026.8.3  2026.8.2  2026.8  "a patch downgrade"
_case red   2026.11.0 2026.8.3  2026.8  "the revert of a line move"
_case red   2026.10.0 2026.8.3  2026.8  "8 is below 10 — by number, never as text"
_case red   2026.8.3  2026.11.0 2026.8  "pin moved a line, trackedTag left behind"
_case red   2026.8.3  2026.8.3  2026.11 "trackedTag moved a line, pin left behind"

PARSES=0
_parse() {  # $1 expected, $2 function, $3 input, $4 label
  local got
  PARSES=$(( PARSES + 1 ))
  got=$("$2" "$3")
  if [ "$got" != "$1" ]; then
    echo "SELFTEST FAIL [$4]: expected '$1', got '$got'" >&2; SELFTEST_FAILS=1
  fi
}
_parse 2026.8.3   version_of  "2026.8.3-ab9b4e8cc4ab"        "the pin label"
_parse 2026.11.0  version_of  "2026.11.0-444444444444"       "a line hop's label"
_parse UNPARSABLE version_of  "2026.11.0-rc1-444444444444"   "a pre-release label parks"
_parse UNPARSABLE version_of  "2026.8.3"                     "a label without its digest suffix"
_parse UNPARSABLE version_of  "v2026.8.3-ab9b4e8cc4ab"       "a v-prefixed label is not this shape"
_parse 2026.8     line_tag_of "2026.8"                       "the tracked line"
_parse UNPARSABLE line_tag_of "2026.8.3"                     "a patch is not a line"
_parse UNPARSABLE line_tag_of "latest"                       "a floating name is not a line"
_f=$(printf '  trackedTag = "2026.8";\n' | extract_nix_field trackedTag)
PARSES=$(( PARSES + 1 ))
[ "$_f" = 2026.8 ] || { echo "SELFTEST FAIL [field parse]: got '$_f'" >&2; SELFTEST_FAILS=1; }
_f=$(printf '  trackedTag = tag;\n' | extract_nix_field trackedTag)
PARSES=$(( PARSES + 1 ))
[ "$_f" = UNPARSABLE ] || { echo "SELFTEST FAIL [field not a literal]: got '$_f'" >&2; SELFTEST_FAILS=1; }

[ "$SELFTEST_FAILS" = 0 ] || die "seeded ticket cases returned the wrong verdict — the gate lost its teeth"
note "seeded case matrix: verdict $CASES/$CASES + parser $PARSES/$PARSES correct"

# --- the real recipe: MR base vs this MR ------------------------------------------------------
# The gitlab ticket's guard, carried over ([[nextcloud-ticket-git]]): without it a missing git hides
# behind the `git show … 2>/dev/null` below, and the ticket blames GIT_DEPTH for a read it never made.
command -v git >/dev/null 2>&1 || die "git is not on PATH — this script reads the MR base's \
recipe with \`git show\`, and the gate image carries only busybox, bash and nix. Add \
nixpkgs#git to the job's nix shell (ci/forge-gate.yml). NOTHING about the recipe was read."

base_sha=${CI_MERGE_REQUEST_DIFF_BASE_SHA:-}
[ -n "$base_sha" ] || die "CI_MERGE_REQUEST_DIFF_BASE_SHA unset — not an MR pipeline?"

base_txt=$(git show "$base_sha:$RECIPE" 2>/dev/null) \
  || die "$RECIPE unreadable at the MR base $base_sha (GIT_DEPTH must be 0) — the base version is UNKNOWN; park until it reads"
[ -r "$RECIPE" ] || die "$RECIPE missing in this checkout — the recipe is the version's only home (ADR-0075)"

old_version=$(version_of "$(printf '%s\n' "$base_txt" | extract_nix_field finalImageTag)")
new_version=$(version_of "$(extract_nix_field finalImageTag < "$RECIPE")")
tracked_line=$(line_tag_of "$(extract_nix_field trackedTag < "$RECIPE")")
for pair in "MR base pin version:$old_version" "this MR pin version:$new_version" \
            "this MR trackedTag line:$tracked_line"; do
  [ "${pair##*:}" != "UNPARSABLE" ] || die "${pair%:*} — UNPARSABLE in $RECIPE (a \`<Y>.<M>\` tracked tag and a \`<Y>.<M>.<P>-<12hex>\` label are the contract; a pre-release pin parks here). Fix the recipe or this parser."
done

check_tag_digest "$RECIPE"

note "base version $old_version → this MR version $new_version (trackedTag line $tracked_line)"
reason=$(verdict "$old_version" "$new_version" "$tracked_line") || die "$reason"
note "ADMISSIBLE: $reason."
note "The switch-side half needs no door here: a press landing is staged for its reboot, after its Kopia"
note "  snapshot of /var/lib/authentik — the way back — and the declarations check reds a downgrade."
