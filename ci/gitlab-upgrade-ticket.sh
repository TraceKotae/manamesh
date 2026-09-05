#!/usr/bin/env bash
# ci/gitlab-upgrade-ticket.sh — msa2's gitlab-ee + gitlab-runner ADMISSION TICKET
# ([[gitlab-pod-lane]] PR 2). The port of forgepi's proven ci/upgrade-ticket.sh to this
# repo's venue: same fail-closed contract — RED means "this merge is not admissible yet",
# never "try anyway", and anything unreadable (the upstream stop list, a version string)
# is UNKNOWN, and unknown parks ([[one-press-estate-update]]'s rule).
#
# It blocks any merger for free: the forge merges `ff` with pipeline-must-succeed, so a
# red here is simply an unmergeable MR — true for a hand bump today and for the one-press
# update job when it lands (ADR-0073; the train it originally served retired 2026-08-18).
#
# The checks:
#
#   1. NO DOWNGRADE — omnibus does not support them; the revert path is the kopia restore
#      PAIR (msa2 NVMe DB + nas /tank/gitlab), never a version rollback through the pin.
#   2. NO UNVISITED REQUIRED STOP between current and target — computed live against
#      upstream's authoritative config/upgrade_path.yml (gitlab-org/gitlab; the
#      support-toolbox copy is legacy). Target == a stop is admissible; skipping past one
#      is unsupported, not merely risky.
#   3. RUNNER PAIRING for the RESULTING pair. ⭐ THE ONE PLACE THIS PORT DIVERGES: forgepi
#      read $CI_RUNNER_VERSION because nixci runs one gitlab-runner daemon serving both
#      instances, so the executing runner WAS the paired one. Here both images are declared
#      in THIS repo — the compose pin pre-migration, the pullImage recipe (image.nix)
#      after it ([[gitlab-update-path]]); either way pairing is a pure file parse — no
#      API, no credential, no runtime lookup. It is evaluated on the pair this MR
#      RESULTS IN, so a runner-only MR is gated too.
#
# The skew floor is INHERITED from the pair venue, not independently re-derived: upstream
# publishes no exact window ("the GitLab Runner major.minor version should stay in sync
# with the GitLab major and minor version"; minor updates are backward compatible —
# docs.gitlab.com/runner, quoted by forgepi's script 2026-08-13). So: same major hard,
# runner at most 2 minors BEHIND the target (GitLab's current+2 backport window), runner
# ahead-in-minor allowed. Ahead is a real state HERE too, and not an exotic one: the two
# pins live in separate files and nothing forces one MR to move both, so whichever bump
# lands first leaves the pair briefly skewed by design.
#
# NOT here — the switch-side preflight ([[gitlab-pod-lane]] PR 3): background migrations
# drained and a fresh kopia-backup-gitlab. Those anchor at the deploy-apply that actually
# recreates the pod, not at the merge. Until PR 3 lands they are attended; the admissible
# receipt below says so out loud rather than letting the green imply otherwise.
#
# TEETH, PROVEN EVERY RUN. forgepi proved its red once, by hand, with scratch MRs. This
# gate follows THIS repo's house mold instead (needs-lint, gatus-config):
# a seeded case matrix runs on every pipeline and the job fails if any case returns the
# wrong verdict — so a refactor that quietly guts the checker cannot pass. The one-time
# real-MR drill still happens, because a seeded matrix proves the logic, not the wiring.
#
# Tool note: pure-bash parsing throughout, no awk and no sed — inherited from forgepi
# (its pinned gate image had neither) and kept because it costs nothing and the gate's
# image is free to change under us.

set -uo pipefail

UPGRADE_PATH_URL="https://gitlab.com/gitlab-org/gitlab/-/raw/master/config/upgrade_path.yml"
SERVER_COMPOSE="app/gitlab/compose.yaml"
RUNNER_COMPOSE="app/gitlab-runner/compose.yaml"
SERVER_NIX="app/gitlab/image.nix"
RUNNER_NIX="app/gitlab-runner/image.nix"
SERVER_IMAGE="gitlab/gitlab-ee"
RUNNER_IMAGE="gitlab/gitlab-runner"
RUNNER_MINOR_LAG_MAX=2

die()  { echo "TICKET RED: $*" >&2; exit 1; }
note() { echo "ticket: $*"; }

# ⚠ REFUSE BY NAME, AT THE CHEAPEST POINT. `show_or_empty` below swallows git's stderr on
# purpose — a file that does not exist at a rev IS an empty blob here — but that tolerance
# cannot tell "this rev has no such file" from "git is not installed", and on 2026-09-05 it
# reported the second as `no parsable pin in the compose file or the image.nix recipe`,
# blaming the pin for a binary that was never there (the gate image lost git on 2026-09-04
# and this job had not run since). A guard that swallows errors so it can never block must
# still say which failure it is having; this is that line.
command -v git >/dev/null 2>&1 || die "git is not on PATH — this script reads the MR base's \
pins with \`git show\`, and the gate image carries only busybox, bash and nix. Add \
nixpkgs#git to the job's nix shell (ci/forge-gate.yml). NOTHING about the pins was read."

# stdin: a compose.yaml; $1: the image name → "X.Y.Z", or "UNPARSABLE" (≠1 matching line
# or an odd shape). Handles both pin shapes: `gitlab-ee:19.2.1-ee.0@sha256:…` and
# `gitlab-runner:v19.2.1@sha256:…` — digest first, then the -ee suffix, then the `v`.
extract_version() {
  local img=$1 lines n v
  lines=$(grep -E "^[[:space:]]*image:[[:space:]]*${img}:" || true)
  n=$(printf '%s\n' "$lines" | grep -c '^..*$')
  if [ "$n" -ne 1 ]; then echo "UNPARSABLE"; return 0; fi
  v=${lines#*"${img}:"}
  v=${v%%@*}                                  # strip the digest
  v=${v%%-*}                                  # 19.2.1-ee.0 → 19.2.1
  v=${v#v}                                    # v19.2.1 → 19.2.1 (runner tags carry it)
  if [[ $v =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then printf '%s\n' "$v"; else echo "UNPARSABLE"; fi
}

# stdin: an image.nix; $1: field name → its double-quoted value, or "UNPARSABLE" (≠1
# matching line / no quoted value). The recipe files keep one attr per line, literal
# strings only, exactly so this stays a pure-bash grep ([[gitlab-update-path]] MR 2a).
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

# stdin: an image.nix → "X.Y.Z" from finalImageTag, or "UNPARSABLE". Tag shapes:
# `19.2.2-ee.0-<digest12>` (server) and `v19.2.1-<digest12>` (runner) — the digest
# suffix is the pin half of "the tag IS the pin" (ADR-0075); the version parse is the
# same strip chain the compose shape uses.
extract_nix_version() {
  local v
  v=$(extract_nix_field finalImageTag)
  if [ "$v" = "UNPARSABLE" ]; then echo "UNPARSABLE"; return 0; fi
  v=${v%%-*}
  v=${v#v}
  if [[ $v =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then printf '%s\n' "$v"; else echo "UNPARSABLE"; fi
}

# $1 compose text, $2 image.nix text, $3 image name → the version, or "UNPARSABLE".
# The pin has two legal homes during and after the migration ([[gitlab-update-path]]):
# the compose pin (pre-migration revs) or the pullImage recipe (post-migration revs).
# First parse wins, so the migration MR itself (base = compose shape, head = nix shape)
# is gated like any other version question.
pick_version() {
  local compose=$1 nixf=$2 img=$3 v
  v=$(printf '%s\n' "$compose" | extract_version "$img")
  if [ "$v" = "UNPARSABLE" ]; then
    v=$(printf '%s\n' "$nixf" | extract_nix_version)
  fi
  printf '%s\n' "$v"
}

# $1 an image.nix path in this checkout. finalImageTag must end with imageDigest's
# first 12 hex — a stale suffix would let the one-way door miss a digest-only refresh
# (the door compares name:tag, hosts/msa2/gitlab-upgrade-preflight.sh), so mismatch is
# RED here, where the recipe is being merged.
check_tag_digest() {
  local f=$1 tag dig
  [ -r "$f" ] || return 0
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

# "X.Y" or "X.Y.Z" → sortable int (minor <100, patch <1000 — true for GitLab).
enc_mm()   { local M=${1%%.*} r=${1#*.}; echo $(( 10#$M * 100 + 10#${r%%.*} )); }
enc_full() { local M=${1%%.*} r=${1#*.}; local m=${r%%.*} p=${r#*.}; echo $(( 10#$M * 100000 + 10#$m * 1000 + 10#$p )); }

# --- the stop list: fail-closed fetch + parse ------------------------------------
if ! stops_raw=$(curl -fsSL --max-time 30 "$UPGRADE_PATH_URL"); then
  die "upgrade_path.yml unfetchable from $UPGRADE_PATH_URL — the stop list is UNKNOWN; park until it reads"
fi
# Entries look like:  "- major: 19"  /  "  minor: 2"  /  "  comments: …".  State machine:
# a minor line binds only to the immediately-preceding unbound major line, so stray
# "minor:"-looking text inside a comments block cannot mint a stop.
stops=()
pending_major=""
while IFS= read -r ln; do
  if [[ $ln =~ ^-[[:space:]]+major:[[:space:]]*([0-9]+)[[:space:]]*$ ]]; then
    pending_major="${BASH_REMATCH[1]}"
  elif [[ -n $pending_major && $ln =~ ^[[:space:]]+minor:[[:space:]]*([0-9]+)[[:space:]]*$ ]]; then
    stops+=("$pending_major.${BASH_REMATCH[1]}")
    pending_major=""
  fi
done <<< "$stops_raw"
# Schema canary (forgepi's, kept): 17.5 is the stop that set the x.2/5/8/11 rule and is
# history upstream keeps. Its absence means the file's shape changed under us → UNKNOWN,
# which must fail loudly rather than silently admitting everything with an empty list.
canary_ok=""
for s in "${stops[@]:-}"; do [ "$s" = "17.5" ] && canary_ok=1; done
[ -n "$canary_ok" ] || die "upgrade_path.yml parsed to ${#stops[@]} stops without the 17.5 canary — schema drift; the stop list is UNKNOWN"
note "stop list: ${#stops[@]} required stops parsed (17.5 canary present)"

# --- the verdict, as one pure function over versions -----------------------------
# $1 current server, $2 target server, $3 resulting runner.
# Prints the reason; returns 0 = admissible, 1 = refused.
verdict() {
  local os=$1 ns=$2 nr=$3
  local os_f ns_f os_mm ns_mm s s_mm rest s_major s_minor r_major r_minor lag

  os_f=$(enc_full "$os"); ns_f=$(enc_full "$ns")
  if [ "$ns_f" -lt "$os_f" ]; then
    echo "DOWNGRADE $os → $ns — unsupported by omnibus; the revert path is the kopia restore pair, never a version rollback through the pin"
    return 1
  fi

  if [ "$ns_f" -gt "$os_f" ]; then
    os_mm=$(enc_mm "$os"); ns_mm=$(enc_mm "$ns")
    for s in "${stops[@]}"; do
      s_mm=$(enc_mm "$s")
      if [ "$s_mm" -gt "$os_mm" ] && [ "$s_mm" -lt "$ns_mm" ]; then
        echo "unvisited REQUIRED STOP $s between $os and $ns — land $s first (one stop at a time; update-guide.md's version-upgrade corollary)"
        return 1
      fi
    done
  fi

  # Pairing on the RESULTING pair — evaluated even when the server does not move, because
  # a runner-only MR can break it just as effectively.
  s_major=${ns%%.*}; rest=${ns#*.}; s_minor=${rest%%.*}
  r_major=${nr%%.*}; rest=${nr#*.}; r_minor=${rest%%.*}
  if [ "$r_major" -ne "$s_major" ]; then
    echo "runner $nr vs server $ns: MAJOR mismatch — the pair must move together"
    return 1
  fi
  lag=$(( s_minor - r_minor ))
  if [ "$lag" -gt "$RUNNER_MINOR_LAG_MAX" ]; then
    echo "runner $nr is $lag minors behind server $ns (floor: $RUNNER_MINOR_LAG_MAX) — move $RUNNER_COMPOSE in this MR, or land its own MR first"
    return 1
  fi

  echo "server $os → $ns crosses no unvisited stop; runner $nr paired (lag $lag ≤ $RUNNER_MINOR_LAG_MAX)"
  return 0
}

# --- red-on-seeded: the gate proves its own teeth on every run -------------------
SELFTEST_FAILS=0
_case() {  # $1 green|red, $2 current server, $3 target server, $4 runner, $5 label
  local out rc
  out=$(verdict "$2" "$3" "$4"); rc=$?
  if [ "$1" = green ] && [ "$rc" -ne 0 ]; then
    echo "SELFTEST FAIL [$5]: expected ADMISSIBLE, got refusal: $out" >&2; SELFTEST_FAILS=1
  elif [ "$1" = red ] && [ "$rc" -eq 0 ]; then
    echo "SELFTEST FAIL [$5]: expected REFUSAL, got: $out" >&2; SELFTEST_FAILS=1
  fi
}
# Deliberately written against the LIVE stop list, not a frozen fixture: these cases hold
# for any 19.x stop set of the x.2/5/8/11 shape, and if upstream ever changes that shape
# the canary above has already parked the run.
_case green 19.2.1 19.2.2 19.2.1  "legal patch, runner in step"
_case green 19.2.1 19.5.0 19.5.0  "target IS the required stop 19.5"
_case green 19.2.1 19.4.0 19.2.1  "runner exactly at the 2-minor floor"
_case green 19.2.1 19.4.0 19.5.0  "runner ahead in minor (its MR landed first)"
_case red   19.2.1 19.1.0 19.2.1  "downgrade"
_case red   19.2.1 19.6.0 19.6.0  "crosses unvisited stop 19.5"
_case red   19.1.0 19.3.0 19.3.0  "crosses 19.2 with neither endpoint a stop"
_case red   19.2.1 19.4.0 19.1.0  "runner 3 minors behind the target"
_case red   19.2.1 19.2.2 18.9.0  "runner major mismatch"

# The recipe-shape parsers, over the shapes the pin actually takes ([[gitlab-update-path]]).
_parse() {  # $1 expected, $2 input, $3 label
  local got
  got=$(printf '%s\n' "$2" | extract_nix_version)
  if [ "$got" != "$1" ]; then
    echo "SELFTEST FAIL [$3]: expected '$1', got '$got'" >&2; SELFTEST_FAILS=1
  fi
}
_parse 19.2.2 '  finalImageTag = "19.2.2-ee.0-b3c42ad987fe";' "nix server tag"
_parse 19.2.1 '  finalImageTag = "v19.2.1-558e321ec186";'     "nix runner tag (v prefix)"
_parse UNPARSABLE 'imageName = "gitlab/gitlab-ee";'           "nix file without finalImageTag"
_parse UNPARSABLE '  finalImageTag = tag;'                    "nix tag not a literal string"
_pick=$(pick_version '    image: gitlab/gitlab-ee:19.2.1-ee.0@sha256:aaa' '  finalImageTag = "19.9.9-ee.0-abc";' "$SERVER_IMAGE")
[ "$_pick" = 19.2.1 ] || { echo "SELFTEST FAIL [pick prefers compose]: got '$_pick'" >&2; SELFTEST_FAILS=1; }
# shellcheck disable=SC2016  # the un-expanded ${VAR} IS the post-migration compose shape
_pick=$(pick_version '    image: ${GITLAB_EE_IMAGE:?}' '  finalImageTag = "19.2.2-ee.0-b3c";' "$SERVER_IMAGE")
[ "$_pick" = 19.2.2 ] || { echo "SELFTEST FAIL [pick falls to recipe]: got '$_pick'" >&2; SELFTEST_FAILS=1; }

[ "$SELFTEST_FAILS" = 0 ] || die "seeded ticket cases returned the wrong verdict — the gate lost its teeth"
note "seeded case matrix: verdict 9/9 + parser 6/6 correct"

# --- the real versions: MR base vs this MR ---------------------------------------
base_sha=${CI_MERGE_REQUEST_DIFF_BASE_SHA:-}
[ -n "$base_sha" ] || die "CI_MERGE_REQUEST_DIFF_BASE_SHA unset — not an MR pipeline?"

# A missing file at a rev is an empty blob here (pre-migration revs have no image.nix,
# post-migration compose has no pin) — pick_version needs ONE of the pair to parse, and
# the UNPARSABLE die below names both homes when neither does (incl. the GIT_DEPTH case,
# where every git show comes back empty).
show_or_empty() { git show "$base_sha:$1" 2>/dev/null || true; }

old_srv=$(pick_version "$(show_or_empty "$SERVER_COMPOSE")" "$(show_or_empty "$SERVER_NIX")" "$SERVER_IMAGE")
old_run=$(pick_version "$(show_or_empty "$RUNNER_COMPOSE")" "$(show_or_empty "$RUNNER_NIX")" "$RUNNER_IMAGE")
new_srv=$(pick_version "$(cat "$SERVER_COMPOSE" 2>/dev/null || true)" "$(cat "$SERVER_NIX" 2>/dev/null || true)" "$SERVER_IMAGE")
new_run=$(pick_version "$(cat "$RUNNER_COMPOSE" 2>/dev/null || true)" "$(cat "$RUNNER_NIX" 2>/dev/null || true)" "$RUNNER_IMAGE")

for pair in "MR base server:$old_srv" "MR base runner:$old_run" \
            "this MR server:$new_srv" "this MR runner:$new_run"; do
  [ "${pair##*:}" != "UNPARSABLE" ] || die "${pair%:*} — no parsable pin in the compose file or the image.nix recipe (GIT_DEPTH must be 0 for MR base reads). Fix the pin or this parser."
done

# Recipe-shape pins additionally prove tag↔digest consistency in this checkout.
check_tag_digest "$SERVER_NIX"
check_tag_digest "$RUNNER_NIX"

if [ "$old_srv" = "$new_srv" ] && [ "$old_run" = "$new_run" ]; then
  note "no version move (server $old_srv, runner $old_run both unchanged — a digest refresh or another key in these files). ADMISSIBLE."
  exit 0
fi
note "server $old_srv → $new_srv, runner $old_run → $new_run"

reason=$(verdict "$old_srv" "$new_srv" "$new_run") || die "$reason"

# --- admissible ------------------------------------------------------------------
new_mm=$(enc_mm "$new_srv")
next_stop=""
for s in "${stops[@]}"; do
  s_mm=$(enc_mm "$s")
  if [ "$s_mm" -gt "$new_mm" ]; then
    if [ -z "$next_stop" ] || [ "$s_mm" -lt "$(enc_mm "$next_stop")" ]; then next_stop="$s"; fi
  fi
done
note "ADMISSIBLE: $reason (next stop ahead: ${next_stop:-none known})."
note "The other half is automatic since [[gitlab-pod-lane]] PR 3: msa2's deploy-apply runs"
note "  hosts/msa2/gitlab-upgrade-preflight.sh before the switch that recreates the pod —"
note "  migrations drained + a fresh kopia-backup-gitlab PAIR bought at that moment, or it"
note "  declines to switch. This gate is stop-safety; that one is the one-way door."
