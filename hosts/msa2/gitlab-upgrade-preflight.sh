#!/usr/bin/env bash
# hosts/msa2/gitlab-upgrade-preflight.sh — the ONE-WAY DOOR ([[gitlab-pod-lane]] PR 3).
#
# A gitlab-ee image move is a data migration. Its revert path is a kopia restore PAIR
# (msa2 NVMe DB + nas /tank/gitlab), never a git revert of the pin — so before the switch
# that recreates the pod on a new image, this proves, in order:
#
#   1. migrations DRAINED on the RUNNING instance — `batched_background_migrations WHERE
#      status NOT IN (3,6)` reads 0. Batched is the only migration kind on 19.x: the prose
#      check the old runbook carried (`Gitlab::BackgroundMigration.remaining`) does not
#      exist any more, which forgepi's first --drill discovered by refusing on it.
#      Verified live on msa2's 19.2.1 (2026-08-13): the query returns 0.
#   2. a FRESH backup bought NOW — `systemctl start --wait kopia-backup-gitlab.service`
#      (stop → snapshot msa2 /var/lib/gitlab → trigger nas /tank/gitlab → start; exit 0 IS
#      the snapshot proof, ADR-0011). The pod bounces ~33 s for it (measured 2026-08-13 on
#      an incremental pair; a cold first pair is minutes) and again at the
#      switch: two windows, priced in, consistency over uptime.
#
# It runs at the SWITCH, not at the merge, for the reason forgepi's does: merge ≠ switch,
# and "a fresh backup" means fresh against the migration, not against the merge. The
# pre-merge half is `ci/gitlab-upgrade-ticket.sh` (stop-safety + runner pairing); the two
# are deliberately different questions asked at different times.
#
# ⭐ THE VENUE DIFFERENCE FROM forgepi, AND WHAT IT CHANGES. forgepi is single-purpose: a
# refusal there fails one self-update unit. msa2 is the estate's compute host, and a
# refusal here holds up EVERY msa2 deploy. So this script does NOT inherit forgepi's
# refuse-and-fail contract wholesale. It distinguishes two answers:
#
#   * DEFER (exit 75) — "not yet, ask again next tick": migrations still draining, the pod
#     mid-restart, the backup failed. Nothing is quarantined; deploy-pull retries on its
#     own (poke, or the 30-min fallback) and a transient cause heals with no human. It is
#     NOT silent: the hook writes $STATE/deferred, deploy-pull's reporter turns that into a
#     RED `deploy_msa2` naming the reason, which pages and parks the train's merging — the
#     estate genuinely is not converging, and saying so is the point. There is deliberately
#     no grace window: a green tile that means "stuck but recently" is the signal shape this
#     repo keeps deleting.
#   * REFUSE (exit 1) — quarantine the sha, a human decides. Reserved for causes retrying
#     cannot fix: an unparsable pin, a gitlab move riding a reboot-required sha, or
#     MAX_ATTEMPTS deferrals of the same target (three failures is not transient).
#
# Buying the backup ITSELF is what keeps either outcome rare: the refusal reason is never
# merely "no backup yet".
#
# ⚠ KNOWN COUPLING, named rather than papered over: the backup needs the kopia box awake.
# It is today (idle-shutdown is deferred, `hosts/kopia/power.nix` only ARMS the RTC wake —
# repo reachable from msa2 at 22:37Z, measured 2026-08-13). If the idle-shutdown watcher
# ever ships, a gitlab landing outside the backup window would defer until the box wakes.
# That is the correct behaviour, but it would make deferrals routine instead of rare, and
# this comment is where that trade is written down.
#
# TEETH, PROVEN EVERY RUN. The three verdict functions are pure over their inputs, and a
# seeded case matrix runs them on every gate pipeline (`--self-test`, the house mold from
# needs-lint / gatus-config / gitlab-upgrade-ticket) — a refactor that guts a check cannot
# stay green. `--drill` is the other half: it forces the real checks against the real
# instance, which is how the seat itself — psql reachable, backup unit buyable — gets
# proven rather than assumed.
#
# Usage:
#   gitlab-upgrade-preflight <repo> <state> <target-sha> <reboot-required> [press-stage]   (deploy-pull)
#   gitlab-upgrade-preflight --drill [<repo>]     force the checks against the live pod
#   gitlab-upgrade-preflight --self-test          the seeded matrix, no side effects
#
# The GUP_TEST_* seams (empty in production — `hosts/msa2/forge-version-watch.nix`'s
# FVW_TEST_* precedent) let a drill force a refusal on purpose without breaking anything.

set -o errexit -o nounset -o pipefail

COMPOSE_REL="app/gitlab/compose.yaml"
IMAGE_NIX_REL="app/gitlab/image.nix"
SERVER_IMAGE="gitlab/gitlab-ee"
POD_UNIT="manamesh-pod-gitlab.service"
CONTAINER="gitlab"
BACKUP_UNIT="kopia-backup-gitlab.service"
MAX_ATTEMPTS=3

# Test seams: production leaves all three empty.
GUP_TEST_RUNNING="${GUP_TEST_RUNNING:-}"     # pretend this is the running image ref
GUP_TEST_BATCHED="${GUP_TEST_BATCHED:-}"     # pretend psql answered this
GUP_TEST_BACKUP_RC="${GUP_TEST_BACKUP_RC:-}" # pretend the backup unit exited this

export PATH="$PATH:/run/current-system/sw/bin"   # docker + systemctl (deploy-pull's PATH)

note() { echo "preflight: $*"; }

# --- pure verdicts (the seeded matrix runs exactly these) -------------------------

# stdin: a compose.yaml → the full pinned ref `name:tag@sha256:…`, or UNPARSABLE.
# The whole ref is the unit of comparison, not the version: a digest-only refresh of the
# same tag recreates the pod and migrates just as thoroughly as a version bump.
image_ref() {
  local lines n v
  lines=$(grep -E "^[[:space:]]*image:[[:space:]]*${SERVER_IMAGE}:" || true)
  n=$(printf '%s\n' "$lines" | grep -c '^..*$' || true)
  if [ "$n" -ne 1 ]; then echo UNPARSABLE; return 0; fi
  v=${lines#*image:}
  v=${v%%#*}                 # a trailing comment is not part of the ref
  v=${v//[[:space:]]/}
  if [ -n "$v" ]; then printf '%s\n' "$v"; else echo UNPARSABLE; fi
}

# stdin: a pullImage recipe (image.nix) → "finalImageName:finalImageTag", or UNPARSABLE.
# That name:tag is exactly what `docker inspect .Config.Image` reports once the pod runs
# a store-loaded image (modules/service-pod.nix renders it into the compose env), and
# the tag embeds the digest's first 12 hex (enforced at merge by the ticket's
# check_tag_digest) — so a digest-only refresh still MOVES this ref and the door still
# sees it. One attr per line, literal quoted strings: the recipe's shape contract.
nix_field() {  # $1 field name; stdin → quoted value or UNPARSABLE
  local lines n v
  lines=$(grep -E "^[[:space:]]*$1[[:space:]]*=" || true)
  n=$(printf '%s\n' "$lines" | grep -c '^..*$' || true)
  if [ "$n" -ne 1 ]; then echo UNPARSABLE; return 0; fi
  case "$lines" in *\"*\"*) ;; *) echo UNPARSABLE; return 0;; esac
  v=${lines#*\"}
  v=${v%%\"*}
  if [ -n "$v" ]; then printf '%s\n' "$v"; else echo UNPARSABLE; fi
}
nix_image_ref() {
  local content name tag
  content=$(cat)
  name=$(printf '%s\n' "$content" | nix_field finalImageName)
  tag=$(printf '%s\n' "$content" | nix_field finalImageTag)
  if [ "$name" = UNPARSABLE ] || [ "$tag" = UNPARSABLE ]; then echo UNPARSABLE; return 0; fi
  printf '%s:%s\n' "$name" "$tag"
}

# The pin has two legal homes during and after [[gitlab-update-path]]'s migration:
# both ref call sites below try the compose shape first, then the recipe shape. The
# migration landing itself (running = compose ref, target = recipe ref) deliberately
# reads as a door and buys the checks — same bytes, but proven, not assumed.

# $1 running ref (or UNKNOWN), $2 target ref (or UNPARSABLE), $3 reboot-required (0|1),
# $4 press-stage (0|1 — deploy-pull sets 1 on the press's stage-only landing).
# Prints the reason; 0 = no door, 1 = door (run the checks), 2 = defer, 3 = refuse.
door() {
  local run=$1 tgt=$2 reb=$3 press=${4:-0}
  if [ "$tgt" = UNPARSABLE ]; then
    echo "no parsable ${SERVER_IMAGE} pin in the target checkout — the pin's shape changed; fix the pin or this parser"
    return 3
  fi
  if [ "$run" = UNKNOWN ]; then
    echo "the running gitlab image is unreadable and the deployed pin could not vouch for it — cannot prove this switch is not a one-way door"
    return 2
  fi
  if [ "$run" = "$tgt" ]; then
    echo "gitlab image unchanged ($tgt) — no one-way door in this sha"
    return 0
  fi
  if [ "$reb" = 1 ] && [ "$press" != 1 ]; then
    echo "gitlab image MOVES ($run -> $tgt) inside a REBOOT-REQUIRED sha — the migration would run at the reboot, hours after any backup this switch could buy. Split it: land the kernel and the gitlab bump as separate shas"
    return 3
  fi
  if [ "$press" = 1 ]; then
    # The press's orchestrated reboot ([[gitlab-update-path]] MR 4, the estate-nix-
    # native 📌 reconciliation): backups run between this stage and the reboot that
    # activates it, so the reboot-required refusal is lifted — the drained check and
    # this stage's own backup pair still run (cheap, and no reliance on ladder order).
    echo "gitlab image MOVES ($run -> $tgt) inside a PRESS stage-only landing — door covered by the run's ladder; running the checks now anyway"
    return 1
  fi
  echo "gitlab image MOVES: $run -> $tgt"
  return 1
}

# $1 the batched-migration count as read (or anything non-numeric = unreadable).
mig_gate() {
  case "$1" in
    0)             echo "migrations drained (batched=0)"; return 0 ;;
    ''|*[!0-9]*)   echo "batched background migrations UNREADABLE ('$1') — pod down, mid-restart, or psql refused"; return 1 ;;
    *)             echo "$1 batched background migrations still unfinished — let them drain, then this retries by itself"; return 1 ;;
  esac
}

# $1 the backup unit's exit code.
backup_gate() {
  if [ "$1" = 0 ]; then
    echo "fresh ${BACKUP_UNIT} bought (msa2 DB + nas /tank/gitlab, one stopped window)"
    return 0
  fi
  echo "${BACKUP_UNIT} FAILED (rc=$1) — never open a one-way door without a fresh restore pair (is the kopia box awake? journalctl -u ${BACKUP_UNIT})"
  return 1
}

# --- the seeded matrix ------------------------------------------------------------
self_test() {
  local fails=0 cases=0 out rc
  _door() {  # $1 expected rc, $2..$5 inputs (run tgt reb press), $6 label
    cases=$((cases + 1))
    out=$(door "$2" "$3" "$4" "${5:-0}") && rc=0 || rc=$?
    if [ "$rc" != "$1" ]; then
      echo "SELFTEST FAIL [$6]: expected rc $1, got $rc: $out" >&2; fails=1
    fi
  }
  _gate() {  # $1 fn, $2 expected rc, $3 input, $4 label
    cases=$((cases + 1))
    out=$("$1" "$3") && rc=0 || rc=$?
    if [ "$rc" != "$2" ]; then
      echo "SELFTEST FAIL [$4]: expected rc $2, got $rc: $out" >&2; fails=1
    fi
  }
  local A="gitlab/gitlab-ee:19.2.1-ee.0@sha256:aaa"
  local B="gitlab/gitlab-ee:19.2.2-ee.0@sha256:bbb"
  local A2="gitlab/gitlab-ee:19.2.1-ee.0@sha256:ccc"   # same tag, new digest — still a door
  _door 0 "$A"     "$A"  0 0 "image unchanged"
  _door 1 "$A"     "$B"  0 0 "version move"
  _door 1 "$A"     "$A2" 0 0 "digest-only refresh of the same tag is still a migration"
  _door 3 "$A"     "$B"  1 0 "move inside a reboot-required sha"
  _door 0 "$A"     "$A"  1 0 "reboot-required but the image does not move"
  _door 2 UNKNOWN  "$B"  0 0 "running image unreadable"
  _door 3 "$A"     UNPARSABLE 0 0 "target pin unparsable"
  # The press reconciliation ([[gitlab-update-path]] MR 4): the marker's orchestrated
  # reboot lifts ONLY the reboot-required refusal — checks still run, and nothing
  # else changes under press=1.
  _door 1 "$A"     "$B"  1 1 "move inside a PRESS stage-only landing runs the checks"
  _door 0 "$A"     "$A"  1 1 "press landing without an image move is still no door"
  _door 3 "$A"     UNPARSABLE 1 1 "unparsable target refuses even under press"
  _gate mig_gate    0 0     "migrations drained"
  _gate mig_gate    1 7     "migrations still running"
  _gate mig_gate    1 ""    "migrations unreadable (empty)"
  _gate mig_gate    1 "ERROR:  relation does not exist" "migrations unreadable (psql error)"
  _gate backup_gate 0 0     "backup succeeded"
  _gate backup_gate 1 1     "backup failed"

  # The parser, over the shapes the pin actually takes.
  local p
  p=$(printf '    image: %s\n' "$A" | image_ref); cases=$((cases + 1))
  [ "$p" = "$A" ] || { echo "SELFTEST FAIL [parse pinned ref]: got '$p'" >&2; fails=1; }
  p=$(printf 'services:\n  gitlab:\n    image: %s  # pinned\n' "$A" | image_ref); cases=$((cases + 1))
  [ "$p" = "$A" ] || { echo "SELFTEST FAIL [parse with trailing comment]: got '$p'" >&2; fails=1; }
  p=$(printf '    image: postgres:17\n' | image_ref); cases=$((cases + 1))
  [ "$p" = UNPARSABLE ] || { echo "SELFTEST FAIL [no gitlab line]: got '$p'" >&2; fails=1; }
  p=$(printf '    image: %s\n    image: %s\n' "$A" "$B" | image_ref); cases=$((cases + 1))
  [ "$p" = UNPARSABLE ] || { echo "SELFTEST FAIL [two gitlab lines]: got '$p'" >&2; fails=1; }

  # The recipe shape ([[gitlab-update-path]]).
  local N='  finalImageName = "gitlab-ee";
  finalImageTag = "19.2.2-ee.0-b3c42ad987fe";'
  p=$(printf '%s\n' "$N" | nix_image_ref); cases=$((cases + 1))
  [ "$p" = "gitlab-ee:19.2.2-ee.0-b3c42ad987fe" ] || { echo "SELFTEST FAIL [parse recipe ref]: got '$p'" >&2; fails=1; }
  p=$(printf '  finalImageName = "gitlab-ee";\n' | nix_image_ref); cases=$((cases + 1))
  [ "$p" = UNPARSABLE ] || { echo "SELFTEST FAIL [recipe missing tag]: got '$p'" >&2; fails=1; }
  p=$(printf '  finalImageTag = someVar;\n  finalImageName = "x";\n' | nix_image_ref); cases=$((cases + 1))
  [ "$p" = UNPARSABLE ] || { echo "SELFTEST FAIL [recipe tag not literal]: got '$p'" >&2; fails=1; }

  if [ "$fails" != 0 ]; then
    echo "PREFLIGHT SELFTEST FAILED — the one-way door lost a check" >&2
    exit 1
  fi
  note "seeded case matrix: $cases/$cases correct"
  # The real repo's pin must parse — in WHICHEVER home it currently lives — or the gate
  # is proving a check the estate no longer feeds: these are the same files deploy-apply
  # reads on the box.
  if [ -r "$COMPOSE_REL" ] || [ -r "$IMAGE_NIX_REL" ]; then
    p=UNPARSABLE
    if [ -r "$COMPOSE_REL" ]; then p=$(image_ref < "$COMPOSE_REL"); fi
    if [ "$p" = UNPARSABLE ] && [ -r "$IMAGE_NIX_REL" ]; then p=$(nix_image_ref < "$IMAGE_NIX_REL"); fi
    [ "$p" != UNPARSABLE ] || { echo "PREFLIGHT SELFTEST FAILED: neither $COMPOSE_REL nor $IMAGE_NIX_REL parses" >&2; exit 1; }
    note "live pin parses: $p"
  fi
}

# --- the real checks, in order ----------------------------------------------------
# 0 = passed, 1 = migrations gate refused, 2 = backup gate refused. The two are distinct
# because they defer under different names, and a Gatus error string that says which is
# the difference between "wait" and "go look at kopia".
run_checks() {
  local batched rc reason brc=0
  if [ -n "$GUP_TEST_BATCHED" ]; then
    batched=$GUP_TEST_BATCHED
    note "TEST SEAM: batched=$batched"
  elif ! batched=$(docker exec "$CONTAINER" gitlab-psql -t -A -c \
      "SELECT count(*) FROM batched_background_migrations WHERE status NOT IN (3,6);" 2>&1); then
    batched="query failed: $(printf '%s' "$batched" | tail -n1)"
  fi
  batched=${batched//[[:space:]]/}
  reason=$(mig_gate "$batched") && rc=0 || rc=$?
  note "$reason"
  [ "$rc" = 0 ] || return 1

  note "buying a fresh backup pair now (stop -> snapshot -> start, ~33 s incremental)…"
  if [ -n "$GUP_TEST_BACKUP_RC" ]; then
    brc=$GUP_TEST_BACKUP_RC
    note "TEST SEAM: backup rc=$brc"
  else
    systemctl start --wait "$BACKUP_UNIT" || brc=$?
  fi
  reason=$(backup_gate "$brc") && rc=0 || rc=$?
  note "$reason"
  [ "$rc" = 0 ] || return 2
  return 0
}

# --- modes ------------------------------------------------------------------------
case "${1:-}" in
  --self-test)
    self_test
    exit 0
    ;;
  --drill)
    note "DRILL: forcing the real checks regardless of any image move"
    drill_rc=0
    run_checks || drill_rc=$?
    if [ "$drill_rc" = 0 ]; then
      note "DRILL PASSED — the door may open"
      exit 0
    fi
    echo "PREFLIGHT DRILL REFUSED (phase $drill_rc: 1=migrations, 2=backup)" >&2
    exit 1
    ;;
esac

REPO=${1:?usage: <repo> <state> <target-sha> <reboot-required> [press-stage]}
STATE=${2:?usage: <repo> <state> <target-sha> <reboot-required> [press-stage]}
TARGET=${3:?usage: <repo> <state> <target-sha> <reboot-required> [press-stage]}
REBOOT=${4:?usage: <repo> <state> <target-sha> <reboot-required> [press-stage]}
PRESS=${5:-0}   # 1 = the press's stage-only landing (deploy-pull's marker branch)

attempts_file="$STATE/preflight-attempts"

clear_state() { rm -f "$attempts_file" "$STATE/deferred"; }

# $1 slug (url-safe, it rides the Gatus error string), $2 the human reason.
defer() {
  local slug=$1 reason=$2 seen="" n=0
  if [ -r "$attempts_file" ]; then read -r seen n < "$attempts_file" || true; fi
  if [ "$seen" != "$TARGET" ]; then n=0; fi
  n=$((n + 1))
  printf '%s %s\n' "$TARGET" "$n" > "$attempts_file"
  if [ "$n" -ge "$MAX_ATTEMPTS" ]; then
    # Clear the counter as we quarantine: deploy-pull will not touch this sha again until
    # a human clears the quarantine, and when they do they mean "try it again", not
    # "refuse on the first tick because the old count is still sitting there".
    clear_state
    echo "PREFLIGHT REFUSED after $n attempts: $reason" >&2
    echo "  three deferrals of the same sha is not transient — quarantining so a human reads it." >&2
    exit 1
  fi
  printf '%s %s %s\n' "$TARGET" "$(date +%s)" "$slug" > "$STATE/deferred"
  note "DEFERRED (attempt $n/$MAX_ATTEMPTS): $reason"
  note "not switching this tick; deploy-pull retries and this heals by itself if the cause was transient."
  exit 75
}

refuse() {
  clear_state
  echo "PREFLIGHT REFUSED: $*" >&2
  exit 1
}

# Not this host's concern: no gitlab pod unit here (nas/kopia, or an off-mode msa2) means
# there is no instance to migrate. A sha that ENABLES gitlab for the first time also lands
# here, correctly — an empty instance has nothing to back up.
if ! systemctl cat "$POD_UNIT" >/dev/null 2>&1; then
  note "$POD_UNIT is not part of this system — no gitlab instance to protect"
  clear_state
  exit 0
fi

target_ref=UNPARSABLE
if [ -r "$REPO/$COMPOSE_REL" ]; then target_ref=$(image_ref < "$REPO/$COMPOSE_REL"); fi
if [ "$target_ref" = UNPARSABLE ] && [ -r "$REPO/$IMAGE_NIX_REL" ]; then
  target_ref=$(nix_image_ref < "$REPO/$IMAGE_NIX_REL")
fi

# The running image is the honest answer to "does this switch move it" — the repo can
# only say what was declared, the daemon says what is actually serving. Fall back to the
# deployed pin when the pod is momentarily unreadable (a restart, the nightly backup
# window): if the pin does not move, there is no door either way and a routine deploy must
# not wait for a pod bounce to finish (the #42 rule — a tick landing inside a restart means
# retry, never a red).
if [ -n "$GUP_TEST_RUNNING" ]; then
  running_ref=$GUP_TEST_RUNNING
  note "TEST SEAM: running=$running_ref"
elif ! running_ref=$(docker inspect -f '{{.Config.Image}}' "$CONTAINER" 2>/dev/null) || [ -z "$running_ref" ]; then
  applied=$(cat "$STATE/applied" 2>/dev/null || echo "")
  deployed_ref=UNPARSABLE
  if [ -n "$applied" ] && git -C "$REPO" cat-file -e "$applied:$COMPOSE_REL" 2>/dev/null; then
    deployed_ref=$(git -C "$REPO" show "$applied:$COMPOSE_REL" | image_ref)
  fi
  if [ "$deployed_ref" = UNPARSABLE ] && [ -n "$applied" ] \
     && git -C "$REPO" cat-file -e "$applied:$IMAGE_NIX_REL" 2>/dev/null; then
    deployed_ref=$(git -C "$REPO" show "$applied:$IMAGE_NIX_REL" | nix_image_ref)
  fi
  if [ "$deployed_ref" != UNPARSABLE ] && [ "$deployed_ref" = "$target_ref" ]; then
    note "gitlab container unreadable (restarting?), but the deployed pin does not move — no door"
    clear_state
    exit 0
  fi
  running_ref=UNKNOWN
fi

reason=$(door "$running_ref" "$target_ref" "$REBOOT" "$PRESS") && verdict=0 || verdict=$?
note "$reason"
case "$verdict" in
  0) clear_state; exit 0 ;;
  2) defer image-unreadable "$reason" ;;
  3) refuse "$reason" ;;
esac

checks_rc=0
run_checks || checks_rc=$?
case "$checks_rc" in
  0) note "PASSED — fresh restore pair bought, the door may open"; clear_state; exit 0 ;;
  1) defer migrations-not-drained "batched background migrations are not drained (or unreadable)" ;;
  *) defer backup-failed "the fresh ${BACKUP_UNIT} could not be bought" ;;
esac
