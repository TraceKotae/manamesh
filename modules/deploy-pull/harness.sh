#!/usr/bin/env bash
# harness.sh — proves every branch of forge-retry.sh, at BUILD (deploy-pull.nix runs it
# inside the runCommand that ships the lib, so `nix flake check` and every host's own
# converge fail on a broken bound — never the next forgepi reboot, which used to be the
# first place this code ran; the update-press convention). Runs under the unit's own
# shell options (`set -e` from NixOS's prepend, `-uo pipefail` from the script): a repro
# that copies the script but not the wrapper's options proves nothing.
#
#   bash harness.sh path/to/forge-retry.sh
set -euo pipefail
lib="$1"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# A stub `git` on PATH: its answer is chosen by GIT_STUB_MODE, so the ls-remote wrapper
# meets a real pipeline (`git … | cut -f1`) in every shape the forge can produce.
# The stub's shebang is THIS bash (`$BASH`), never `/usr/bin/env`: the nix sandbox has no
# /usr/bin, and a stub that cannot exec makes every "must fail" check pass for the wrong
# reason (measured on the first build 2026-08-28 — 3 FAILs, the ok-mode ones).
mkdir -p "$tmp/bin"
printf '#!%s\n' "$BASH" > "$tmp/bin/git"
cat >> "$tmp/bin/git" <<'EOF'
case "${GIT_STUB_MODE:-}" in
  ok)    printf 'deadbeef\trefs/heads/deploy\n' ;;
  empty) exit 0 ;;                                       # exits 0, prints nothing
  fail)  echo "fatal: unable to access: 502 Bad Gateway" >&2; exit 128 ;;
  flaky) c=$(cat "$GIT_STUB_COUNT" 2>/dev/null || echo 0); c=$((c + 1)); echo "$c" > "$GIT_STUB_COUNT"
         if [ "$c" -ge 3 ]; then printf 'cafe1234\trefs/heads/deploy\n'; else echo "fatal: refused" >&2; exit 128; fi ;;
  *)     echo "stub git: GIT_STUB_MODE unset" >&2; exit 99 ;;
esac
EOF
chmod +x "$tmp/bin/git"
export PATH="$tmp/bin:$PATH"

# shellcheck disable=SC1090
. "$lib"
export FORGE_RETRY_SLEEP=0
unset FORGE_RETRY_MAX

pass=0; fail=0
ok()  { pass=$((pass + 1)); echo "ok   $1"; }
bad() { fail=$((fail + 1)); echo "FAIL $1"; }
check() { local name="$1"; shift; if "$@"; then ok "$name"; else bad "$name"; fi; }
not_grep() { ! grep -q "$@"; }
err="$tmp/err"

# --- forge_retry ------------------------------------------------------------------
# 1. first-try success: exit 0, silent.
rc=0; forge_retry t true 2>"$err" || rc=$?
check "first attempt succeeds: rc 0" [ "$rc" = 0 ]
check "  no log line" [ ! -s "$err" ]

# 2. success after failures: the flaky command fails twice, then passes.
cnt="$tmp/cnt"; rm -f "$cnt"
# errexit-ok: the stub's own call counter — no file yet is no call yet, so 0 is the true count
flaky() { c=$(cat "$cnt" 2>/dev/null || echo 0); c=$((c + 1)); echo "$c" > "$cnt"; [ "$c" -ge 3 ]; }
rc=0; forge_retry t flaky 2>"$err" || rc=$?
check "succeeds on attempt 3: rc 0" [ "$rc" = 0 ]
check "  two attempt lines logged" [ "$(grep -c 'attempt [0-9]* failed' "$err")" = 2 ]
check "  no giving-up line" not_grep 'giving up' "$err"

# 3. the bound, at a small MAX: MAX sleeps, MAX+1 attempts, then rc 1 by name.
rc=0; FORGE_RETRY_MAX=3 forge_retry probe false 2>"$err" || rc=$?
check "exhaustion at MAX=3: rc 1" [ "$rc" = 1 ]
check "  three attempt lines" [ "$(grep -c 'attempt [0-9]* failed' "$err")" = 3 ]
check "  giving-up line names the label and the count" grep -q '^\[deploy-pull\] probe: giving up after 4 attempts' "$err"

# 4. the SHIPPED bound: defaults are 16 sleeps × 30 s = 8 min — the number the session
#    chose against the 7:07 image-moving absence. An edit that moves it fails here.
rc=0; forge_retry t false 2>"$err" || rc=$?
check "default MAX: 17 attempts, 16 waits" grep -q 'giving up after 17 attempts, 16 × 0 s waited' "$err"
check "  16 attempt lines at the default MAX" [ "$(grep -c 'attempt [0-9]* failed' "$err")" = 16 ]
#    The default SLEEP (30 s) without sleeping: MAX=0 gives up before the first pause,
#    and the giving-up line states the pause it would have used.
rc=0
# shellcheck disable=SC2016 # single quotes are the point: the inner bash sources $0
FORGE_RETRY_MAX=0 env -u FORGE_RETRY_SLEEP bash -c '. "$0"; forge_retry t false' "$lib" 2>"$err" || rc=$?
check "default SLEEP is 30 s (stated, never slept)" grep -q 'giving up after 1 attempts, 0 × 30 s waited' "$err"
check "  and that is rc 1 too" [ "$rc" = 1 ]
#    The hint seams. Both log lines carry a "why might this be dark" clause; the DEFAULTS
#    are watchpi's exact strings (an un-updated watchpi must keep printing byte-identical
#    output), and a caller waiting on something other than the forge overrides them.
rc=0; FORGE_RETRY_MAX=1 forge_retry t false 2>"$err" || rc=$?
check "default HINT is the forge's own reasons" \
  grep -q 'attempt 1 failed (forge dark? a forgepi reboot darkens it ~4 min, a gitlab image hop ~7)' "$err"
check "default GAVE_UP is the forge's own reasons" \
  grep -q 'giving up after 2 attempts, 1 × 0 s waited — forge dark for real? token revoked? mesh down?' "$err"
rc=0; FORGE_RETRY_MAX=1 FORGE_RETRY_HINT="buildpi reboots after every landing, ~28 s dark" \
  FORGE_RETRY_GAVE_UP="buildpi down for real?" forge_retry copy false 2>"$err" || rc=$?
check "HINT overrides the retry line" grep -q 'attempt 1 failed (buildpi reboots after every landing, ~28 s dark)' "$err"
check "GAVE_UP overrides the giving-up line" grep -q 'waited — buildpi down for real?$' "$err"
check "  and the forge wording is GONE from both" not_grep 'forge dark' "$err"
check "  the bound still fires: rc 1" [ "$rc" = 1 ]

#    The journal prefix seam (watchpi's reconcile carries this file byte-identical).
rc=0; FORGE_RETRY_TAG=reconcile FORGE_RETRY_MAX=1 forge_retry pull false 2>"$err" || rc=$?
check "FORGE_RETRY_TAG names the caller in both lines" [ "$(grep -c '^\[reconcile\] pull' "$err")" = 2 ]

# --- ls_remote_sha -----------------------------------------------------------------
check "ls_remote_sha prints the tip" [ "$(GIT_STUB_MODE=ok ls_remote_sha "$tmp" deploy)" = deadbeef ]
rc=0; out=$(GIT_STUB_MODE=empty ls_remote_sha "$tmp" deploy) || rc=$?
check "ls-remote that exits 0 with nothing is a FAILURE (absent ≠ fine)" [ "$rc" = 1 ]
check "  (prints nothing)" [ -z "$out" ]
rc=0; out=$(GIT_STUB_MODE=fail ls_remote_sha "$tmp" deploy 2>/dev/null) || rc=$?
check "ls-remote that dies is a failure" [ "$rc" = 1 ]

# --- the unit's own call shape ------------------------------------------------------
# Exactly the line deploy-pull.nix runs: capture stdout, sentinel on failure, guard.
rm -f "$cnt"; export GIT_STUB_COUNT="$cnt"
remote_sha=$(GIT_STUB_MODE=flaky forge_retry ls-remote ls_remote_sha "$tmp" deploy 2>"$err") || remote_sha=""
check "unit shape: sha captured through two dark attempts" [ "$remote_sha" = cafe1234 ]
check "  log lines went to stderr, not into the sha" [ "$(grep -c 'attempt' "$err")" = 2 ]
remote_sha=$(GIT_STUB_MODE=fail FORGE_RETRY_MAX=2 forge_retry ls-remote ls_remote_sha "$tmp" deploy 2>"$err") || remote_sha=""
check "unit shape: past the bound the sentinel is empty and the guard fires" [ -z "$remote_sha" ]
guard=0; [ -n "$remote_sha" ] || guard=1
check "  ([ -n \"\$remote_sha\" ] is the exit, as before)" [ "$guard" = 1 ]
check "  giving-up line present" grep -q 'ls-remote: giving up after 3 attempts, 2 × 0 s waited' "$err"

echo "forge-retry harness: $pass passed, $fail failed"
[ "$fail" = 0 ]
