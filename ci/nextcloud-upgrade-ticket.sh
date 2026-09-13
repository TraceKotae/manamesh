#!/usr/bin/env bash
# ci/nextcloud-upgrade-ticket.sh — nextcloud's ADMISSION TICKET ([[nextcloud-major-picker]],
# session 26 of [[estate-nix-native]]): the gitlab ticket's mold (ci/gitlab-upgrade-ticket.sh)
# on the second path-ruled service. Same fail-closed contract — RED means "this merge is not
# admissible yet", never "try anyway"; anything unreadable is UNKNOWN, and unknown parks.
#
# THE PATH RULE. Nextcloud walks majors ONE AT A TIME: its docker entrypoint refuses a
# two-major jump on data-ful state before it touches anything ("It is only possible to
# upgrade one major version at a time"), and it refuses a downgrade the same way. The press's
# walker cannot propose a skip by construction (`pick_major` asks for N+1 only —
# hosts/msa2/update-press/update-press.py), so this ticket exists for the HAND MR: a recipe
# edited by a person, or a walker regression, is parked here rather than refused on the box
# with the service down until someone reverts.
#
# The checks, over app/nextcloud/image.nix at the MR base and at this MR's head:
#
#   1. NO DOWNGRADE of the major — the revert path is the kopia restore PAIR (msa2's
#      /var/lib/nextcloud + nas's /tank/nextcloud, the same night's snapshots — the README's
#      Backup section), never a version rollback through the pin.
#   2. NO SKIP — the head's major is at most the base's + 1.
#   3. CONTRACT ↔ PIN — the `trackedTag`'s major (`35-fpm`) equals the pin's
#      (`finalImageTag = "35.0.0-fpm-<12hex>"`): a hop that moved one line and not the other
#      would have the walker refresh a different major than the one running.
#   4. TAG ↔ DIGEST — finalImageTag ends with imageDigest's first 12 hex (the tag IS the pin,
#      ADR-0075; the gitlab ticket's check, kept verbatim).
#
# NOT here: the switch-side door. Session 27 of the goal answered it
# ([[nextcloud-upgrade-rollback-door]]): a press landing is stage-only — backups first, the
# new generation activated by a reboot, `occ upgrade` at boot with no switch in flight — and
# the three reconcilers DEFER while it runs, so no unit can fail the switch on timing.
#
# TEETH, PROVEN EVERY RUN: a seeded case matrix runs on every pipeline and the job fails if
# any case returns the wrong verdict (the house mold — the gitlab ticket, needs-lint). No
# upstream fetch: the rule is arithmetic on two majors, so this ticket needs no network and
# no credential. Pure bash, no awk/sed — inherited from the mold and kept for the same reason.

set -uo pipefail

RECIPE="app/nextcloud/image.nix"

die()  { echo "TICKET RED: $*" >&2; exit 1; }
note() { echo "ticket: $*"; }

# stdin: an image.nix; $1: field name → its double-quoted value, or "UNPARSABLE" (≠1
# matching line / no quoted value). One attr per line, literal strings — the recipe
# contract every ticket and the walker parse.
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

# $1: a tag or label → its MAJOR, or "UNPARSABLE". The shapes this recipe takes: the
# tracked tag `34-fpm`, the pin label `34.0.3-fpm-0646501a46b5` (and `34-fpm-<hex>`, the
# label before the walker's first move). The leading numeric run before the first `-`
# is the version; its first component is the major. A floating name (`alpine`) has none.
major_of() {
  local v=${1%%-*}
  if [[ $v =~ ^[0-9]+(\.[0-9]+)*$ ]]; then printf '%s\n' "${v%%.*}"; else echo "UNPARSABLE"; fi
}

# $1 base major, $2 head major, $3 head trackedTag major. Prints the reason;
# returns 0 = admissible, 1 = refused. Pure — the seeded matrix runs it.
verdict() {
  local om=$1 nm=$2 tm=$3
  if [ "$nm" -lt "$om" ]; then
    echo "DOWNGRADE $om → $nm — Nextcloud refuses it and so does this ticket; the revert path is the kopia restore PAIR (app/nextcloud/README.md §Backup), never a version rollback through the pin"
    return 1
  fi
  if [ $(( nm - om )) -gt 1 ]; then
    echo "SKIP $om → $nm — Nextcloud walks majors one at a time; land $(( om + 1 )) first (one hop per press: the walker proposes N+1 only)"
    return 1
  fi
  if [ "$tm" -ne "$nm" ]; then
    echo "trackedTag major $tm ≠ pin major $nm — the contract line and the pin must move together (the walker would refresh major $tm while $nm runs)"
    return 1
  fi
  if [ "$nm" -eq "$om" ]; then
    echo "major $om unchanged (a patch move, a digest refresh, or another key); trackedTag agrees"
  else
    echo "major hop $om → $nm is the one legal step; trackedTag agrees"
  fi
  return 0
}

# $1 an image.nix path in this checkout: finalImageTag must end with imageDigest's first
# 12 hex — the gitlab ticket's check, verbatim.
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

# --- red-on-seeded: the gate proves its own teeth on every run -------------------
SELFTEST_FAILS=0
_case() {  # $1 green|red, $2 base major, $3 head major, $4 head trackedTag major, $5 label
  local out rc
  out=$(verdict "$2" "$3" "$4"); rc=$?
  if [ "$1" = green ] && [ "$rc" -ne 0 ]; then
    echo "SELFTEST FAIL [$5]: expected ADMISSIBLE, got refusal: $out" >&2; SELFTEST_FAILS=1
  elif [ "$1" = red ] && [ "$rc" -eq 0 ]; then
    echo "SELFTEST FAIL [$5]: expected REFUSAL, got: $out" >&2; SELFTEST_FAILS=1
  fi
}
_case green 34 34 34 "same major (patch move / digest refresh)"
_case green 34 35 35 "the one legal hop"
_case red   34 36 36 "a two-major skip"
_case red   34 33 33 "downgrade"
_case red   34 35 34 "pin hopped, trackedTag left behind"
_case red   34 34 35 "trackedTag hopped, pin left behind"

_parse() {  # $1 expected, $2 input, $3 label
  local got
  got=$(major_of "$2")
  if [ "$got" != "$1" ]; then
    echo "SELFTEST FAIL [$3]: expected '$1', got '$got'" >&2; SELFTEST_FAILS=1
  fi
}
_parse 34 "34-fpm"                    "tracked tag"
_parse 34 "34.0.3-fpm-0646501a46b5"   "pin label after the first move"
_parse 34 "34-fpm-0646501a46b5"       "pin label before the first move"
_parse 35 "35.0.0-fpm-555555555555"   "the hop's label"
_parse UNPARSABLE "alpine"            "a floating name has no major"
_parse UNPARSABLE "v1.2.3-fpm"        "a v-prefixed version is not this recipe's shape"
_f=$(printf '  trackedTag = "34-fpm";\n' | extract_nix_field trackedTag)
[ "$_f" = 34-fpm ] || { echo "SELFTEST FAIL [field parse]: got '$_f'" >&2; SELFTEST_FAILS=1; }
_f=$(printf '  trackedTag = tag;\n' | extract_nix_field trackedTag)
[ "$_f" = UNPARSABLE ] || { echo "SELFTEST FAIL [field not a literal]: got '$_f'" >&2; SELFTEST_FAILS=1; }

[ "$SELFTEST_FAILS" = 0 ] || die "seeded ticket cases returned the wrong verdict — the gate lost its teeth"
note "seeded case matrix: verdict 6/6 + parser 8/8 correct"

# --- the real recipe: MR base vs this MR ------------------------------------------
# The gitlab ticket's guard, carried over (2026-09-13, [[nextcloud-ticket-git]]): without it
# a missing git hid behind the `git show … 2>/dev/null` below, and this ticket blamed
# GIT_DEPTH for a read it never made — on the first press that moved the recipe.
command -v git >/dev/null 2>&1 || die "git is not on PATH — this script reads the MR base's \
recipe with \`git show\`, and the gate image carries only busybox, bash and nix. Add \
nixpkgs#git to the job's nix shell (ci/forge-gate.yml). NOTHING about the recipe was read."

base_sha=${CI_MERGE_REQUEST_DIFF_BASE_SHA:-}
[ -n "$base_sha" ] || die "CI_MERGE_REQUEST_DIFF_BASE_SHA unset — not an MR pipeline?"

base_txt=$(git show "$base_sha:$RECIPE" 2>/dev/null) \
  || die "$RECIPE unreadable at the MR base $base_sha (GIT_DEPTH must be 0) — the base major is UNKNOWN; park until it reads"
[ -r "$RECIPE" ] || die "$RECIPE missing in this checkout — the recipe is the version's only home (ADR-0075)"

old_major=$(major_of "$(printf '%s\n' "$base_txt" | extract_nix_field finalImageTag)")
new_major=$(major_of "$(extract_nix_field finalImageTag < "$RECIPE")")
tracked_major=$(major_of "$(extract_nix_field trackedTag < "$RECIPE")")
for pair in "MR base pin major:$old_major" "this MR pin major:$new_major" \
            "this MR trackedTag major:$tracked_major"; do
  [ "${pair##*:}" != "UNPARSABLE" ] || die "${pair%:*} — UNPARSABLE in $RECIPE (a bounded \`<major>-fpm\` tracked tag and a \`<version>-fpm-<12hex>\` label are the contract). Fix the recipe or this parser."
done

check_tag_digest "$RECIPE"

note "base major $old_major → this MR major $new_major (trackedTag major $tracked_major)"
reason=$(verdict "$old_major" "$new_major" "$tracked_major") || die "$reason"
note "ADMISSIBLE: $reason."
note "The other half needs no door: a press landing is stage-only and the reconcilers DEFER"
note "  through occ upgrade ([[nextcloud-upgrade-rollback-door]]); the kopia pair taken at 5.3"
note "  is the revert path."
