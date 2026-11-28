#!/usr/bin/env bash
# apply-harness.sh — proves every branch of apply-lib.sh, at BUILD (apply-lib.nix runs it
# inside the derivation that ships the lib, so `nix flake check` and every host's own
# converge fail on a broken branch). Runs under `set -euo pipefail`, stricter than the
# apply's own `set -uo pipefail`: a function that survives errexit here survives the unit.
#
#   bash apply-harness.sh path/to/apply-lib.sh
set -euo pipefail
lib="$1"
tmp=$(mktemp -d)
tmp=$(readlink -e "$tmp")   # same_generation compares resolved paths: the fixtures must be too
trap 'rm -rf "$tmp"' EXIT

# A stub `nix`: NIX_STUB_MODE picks its answer, and every mode first prints nix-shaped
# progress to stderr, so the excerpt rule meets the noise it will meet on a host. The
# shebang is THIS bash, never /usr/bin/env — the nix sandbox has no /usr/bin (forge-retry's
# harness measured what a stub that cannot exec does to "must fail" checks).
stub="$tmp/nix"
printf '#!%s\n' "$BASH" > "$stub"
cat >> "$stub" <<'EOF'
[ "$1 $2 $3" = "build --no-link --print-out-paths" ] || { echo "stub nix: unexpected arguments: $*" >&2; exit 99; }
echo "these 3 paths will be fetched (1.20 MiB download, 4.10 MiB unpacked):" >&2
echo "copying path '/nix/store/aaaa-noise' from 'https://cache.nixos.org'..." >&2
fail() {
  echo "error: unable to download 'https://cache.nixos.org/nar/x.nar.zst': Timeout was reached (28)" >&2
  echo "error: some substitutes for the outputs of derivation '/nix/store/bbbb-x.drv' failed (usually happens due to networking issues); try '--fallback' to build derivation from source" >&2
  exit 1
}
case "${NIX_STUB_MODE:-}" in
  ok)    echo "/nix/store/cccc-nixos-system-test" ;;
  fail)  fail ;;
  empty) exit 0 ;;                         # exits 0, prints no path
  quiet) exit 1 ;;                         # dies with no `error:` line
  long)  echo "error: builder for '/nix/store/dddd-x.drv' failed with exit code 2;" >&2
         for i in $(seq 1 60); do echo "       > build line $i" >&2; done
         exit 1 ;;
  flaky) c=$(cat "$NIX_STUB_COUNT" 2>/dev/null || echo 0); c=$((c + 1)); echo "$c" > "$NIX_STUB_COUNT"
         if [ "$c" -ge 3 ]; then echo "/nix/store/cccc-nixos-system-test"; else fail; fi ;;
  *)     echo "stub nix: NIX_STUB_MODE unset" >&2; exit 99 ;;
esac
EOF
chmod +x "$stub"

# A stub `switch-to-configuration`: STC_STUB_MODE picks its answer, each in the words the pin's
# check uses (nixos/modules/system/activation/switchable-system.nix). ci/switch-guard.nix fires
# the real check; this holds what the apply does with each answer.
stc="$tmp/switch-to-configuration"
printf '#!%s\n' "$BASH" > "$stc"
cat >> "$stc" <<'EOF'
[ "$*" = check ] || { echo "stub stc: unexpected arguments: $*" >&2; exit 99; }
case "${STC_STUB_MODE:-}" in
  ok)     echo -n "Checking switch inhibitors..." >&2; echo " done" >&2 ;;
  refuse) cat >&2 <<'WORDS'
Checking switch inhibitors...
There are changes to critical components of the system:

dhcpcd.service : /nix/store/aaaa-unit-dhcpcd.service -> /nix/store/bbbb-unit-dhcpcd.service

Switching into this system is not recommended.
You probably want to run 'nixos-rebuild boot' and reboot your system instead.

If you really want to switch into this configuration directly, then
you can set NIXOS_NO_CHECK=1 to ignore pre-switch checks.

WARNING: doing so might cause the switch to fail or your system to become unstable.

Pre-switch check 'switchInhibitors' failed
Pre-switch checks failed
WORDS
          exit 1 ;;
  locked) echo "Could not acquire lock" >&2; exit 100 ;;
  silent) exit 3 ;;
  *)      echo "stub stc: STC_STUB_MODE unset" >&2; exit 99 ;;
esac
EOF
chmod +x "$stc"

# shellcheck disable=SC1090
. "$lib"
export DEPLOY_BUILD_SLEEP=0
unset DEPLOY_BUILD_ATTEMPTS DEPLOY_LOG_TAG

pass=0; fail=0
ok()  { pass=$((pass + 1)); echo "ok   $1"; }
bad() { fail=$((fail + 1)); echo "FAIL $1"; }
check() { local name="$1"; shift; if "$@"; then ok "$name"; else bad "$name"; fi; }
not_grep() { ! grep -q "$@"; }
not_() { ! "$@"; }
err="$tmp/err"
cnt="$tmp/cnt"; export NIX_STUB_COUNT="$cnt"
ref=".#nixosConfigurations.test.config.system.build.toplevel"
path=/nix/store/cccc-nixos-system-test

# --- build_toplevel ----------------------------------------------------------------
# 1. first attempt succeeds: the path on stdout, nothing logged.
rc=0; out=$(NIX_STUB_MODE=ok build_toplevel "$stub" "$ref" 2>"$err") || rc=$?
check "first attempt succeeds: rc 0" [ "$rc" = 0 ]
check "  prints the store path" [ "$out" = "$path" ]
check "  logs nothing" [ ! -s "$err" ]

# 2. a blip: two failures, then the build passes.
rm -f "$cnt"
rc=0; out=$(NIX_STUB_MODE=flaky build_toplevel "$stub" "$ref" 2>"$err") || rc=$?
check "a blip: rc 0 on attempt 3" [ "$rc" = 0 ]
check "  prints the store path" [ "$out" = "$path" ]
check "  two retry lines, numbered, naming the host as the suspect" \
  [ "$(grep -c '^\[deploy-apply\] build attempt [12]/3 failed (exit 1) — the gate built this toplevel, so suspect this host' "$err")" = 2 ]
check "  each carries nix's own error line" [ "$(grep -c '^    error: unable to download' "$err")" = 2 ]
check "  the progress noise stays out" not_grep 'copying path' "$err"
check "  no giving-up line" not_grep 'giving up' "$err"

# 3. the bound: every attempt fails — rc 1 after three, the error of the last one kept.
rc=0; out=$(NIX_STUB_MODE=fail build_toplevel "$stub" "$ref" 2>"$err") || rc=$?
check "persistent failure: rc 1" [ "$rc" = 1 ]
check "  prints no path" [ -z "$out" ]
check "  three attempts logged" [ "$(grep -c 'build attempt [123]/3 failed' "$err")" = 3 ]
check "  the giving-up line states the SHIPPED bound (3 attempts)" \
  grep -q '^\[deploy-apply\] build attempt 3/3 failed (exit 1) — giving up after 2 × 0 s waited:$' "$err"
check "  every attempt keeps both of nix's error lines" [ "$(grep -c '^    error: some substitutes' "$err")" = 3 ]

# 4. the default SLEEP (300 s), stated and never slept: one attempt gives up before any pause.
rc=0
# shellcheck disable=SC2016 # single quotes are the point: the inner bash sources $0
DEPLOY_BUILD_ATTEMPTS=1 NIX_STUB_MODE=fail env -u DEPLOY_BUILD_SLEEP bash -c '. "$0"; build_toplevel "$1" x' "$lib" "$stub" 2>"$err" >/dev/null || rc=$?
check "default SLEEP is 300 s (stated, never slept)" grep -q 'giving up after 0 × 300 s waited' "$err"
check "  and that is rc 1" [ "$rc" = 1 ]

# 5. an exit 0 that prints no path is a failure (absent ≠ fine).
rc=0; out=$(NIX_STUB_MODE=empty DEPLOY_BUILD_ATTEMPTS=1 build_toplevel "$stub" "$ref" 2>"$err") || rc=$?
check "exit 0 with no path: rc 1" [ "$rc" = 1 ]
check "  named as such" grep -q 'failed (exit 0, no store path)' "$err"
check "  and nix's last lines stand in for the missing error" grep -q '^    copying path' "$err"

# 6. a death with no `error:` line: the tail of what nix printed is the excerpt.
rc=0; out=$(NIX_STUB_MODE=quiet DEPLOY_BUILD_ATTEMPTS=1 build_toplevel "$stub" "$ref" 2>"$err") || rc=$?
check "quiet death: rc 1" [ "$rc" = 1 ]
check "  the tail stands in for the error" grep -q '^    these 3 paths will be fetched' "$err"

# 7. the excerpt is sized for the sentence: at most 30 lines from the first `error:`.
rc=0; out=$(NIX_STUB_MODE=long DEPLOY_BUILD_ATTEMPTS=1 build_toplevel "$stub" "$ref" 2>"$err") || rc=$?
check "a long builder log: rc 1" [ "$rc" = 1 ]
check "  excerpt starts at the error line" grep -q "^    error: builder for" "$err"
check "  and stops at 30 lines" [ "$(grep -c '^    ' "$err")" = 30 ]

# 8. the journal prefix seam.
rc=0; DEPLOY_LOG_TAG=apply-test DEPLOY_BUILD_ATTEMPTS=1 NIX_STUB_MODE=fail build_toplevel "$stub" "$ref" >/dev/null 2>"$err" || rc=$?
check "DEPLOY_LOG_TAG names the caller" grep -q '^\[apply-test\] build attempt 1/1 failed' "$err"

# 9. the temp file for the build's stderr does not outlive the call.
before=$(find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'tmp.*' -type f 2>/dev/null | wc -l)
rc_ok=0; NIX_STUB_MODE=ok build_toplevel "$stub" "$ref" >/dev/null 2>&1 || rc_ok=$?
rc_fail=0; DEPLOY_BUILD_ATTEMPTS=1 NIX_STUB_MODE=fail build_toplevel "$stub" "$ref" >/dev/null 2>&1 || rc_fail=$?
after=$(find "${TMPDIR:-/tmp}" -maxdepth 1 -name 'tmp.*' -type f 2>/dev/null | wc -l)
check "no temp file left behind, on success or failure" [ "$before" = "$after" ]
check "  (the two calls did succeed and fail)" [ "$rc_ok:$rc_fail" = "0:1" ]

# --- same_generation ------------------------------------------------------------------
mkdir -p "$tmp/store/aaaa-nixos-system-a" "$tmp/store/bbbb-nixos-system-b"
A="$tmp/store/aaaa-nixos-system-a"; B="$tmp/store/bbbb-nixos-system-b"
ln -s "$A" "$tmp/system-7-link"; ln -s system-7-link "$tmp/profile"   # a chain, like the real profile
ln -s "$B" "$tmp/system-8-link"; ln -s system-8-link "$tmp/profile-b"
ln -s "$A" "$tmp/current-a"; ln -s "$B" "$tmp/current-b"
check "same: the profile and the running system both are NEW" same_generation "$A" "$tmp/profile" "$tmp/current-a"
check "not same: NEW staged in the profile, another generation running (reboot debt)" \
  not_ same_generation "$A" "$tmp/profile" "$tmp/current-b"
check "not same: NEW running, the profile names another generation" not_ same_generation "$B" "$tmp/profile" "$tmp/current-b"
check "not same: a new toplevel, neither link names it" not_ same_generation "$tmp/store/cccc-new" "$tmp/profile" "$tmp/current-a"
check "not same: NEW is the unresolved link text, not the store path" not_ same_generation "$tmp/profile" "$tmp/profile" "$tmp/current-a"
check "unread profile answers not-same (the safe side)" not_ same_generation "$A" "$tmp/missing" "$tmp/current-a"
check "unread current answers not-same (the safe side)" not_ same_generation "$A" "$tmp/profile" "$tmp/missing"
check "an empty NEW is not-same" not_ same_generation "" "$tmp/profile" "$tmp/current-a"
check "  (a second profile chain resolves too)" same_generation "$B" "$tmp/profile-b" "$tmp/current-b"

# --- switch_allowed -------------------------------------------------------------------
rc=0; STC_STUB_MODE=ok switch_allowed "$stc" 2>"$err" || rc=$?
check "the switch allows it: rc 0" [ "$rc" = 0 ]
check "  logs nothing" [ ! -s "$err" ]

rc=0; STC_STUB_MODE=refuse switch_allowed "$stc" 2>"$err" || rc=$?
check "the switch refuses it: rc 1" [ "$rc" = 1 ]
check "  says so" grep -q '^\[deploy-apply\] the switch refuses this system live:$' "$err"
check "  names what moved" \
  grep -q '^    dhcpcd.service : /nix/store/aaaa-unit-dhcpcd.service -> /nix/store/bbbb-unit-dhcpcd.service$' "$err"
check "  the check's advice on forcing it stays out" not_grep 'NIXOS_NO_CHECK' "$err"

rc=0; STC_STUB_MODE=locked switch_allowed "$stc" 2>"$err" || rc=$?
check "another switch holds the lock: rc 1, the safe side" [ "$rc" = 1 ]
check "  not called a refusal" not_grep 'refuses' "$err"
check "  the exit and the reason named" grep -q '^\[deploy-apply\] could not ask the switch (exit 100)' "$err"
check "  the switch's own words kept" grep -q '^    Could not acquire lock$' "$err"

rc=0; STC_STUB_MODE=silent switch_allowed "$stc" 2>"$err" || rc=$?
check "a death with no words: rc 1" [ "$rc" = 1 ]
check "  said to be silent" grep -q '^    (it printed nothing)$' "$err"

rc=0; switch_allowed "$tmp/no-such-switch" 2>"$err" || rc=$?
check "a system with no switch: rc 1" [ "$rc" = 1 ]
check "  named as a question it could not answer" grep -q 'could not ask the switch (exit 127)' "$err"

rc=0; DEPLOY_LOG_TAG=apply-test STC_STUB_MODE=refuse switch_allowed "$stc" 2>"$err" || rc=$?
check "DEPLOY_LOG_TAG names the caller here too" grep -q '^\[apply-test\] the switch refuses' "$err"

# --- the apply's own call shape -------------------------------------------------------
# Exactly the line deploy-pull.nix runs: capture stdout, sentinel on failure, guard.
rm -f "$cnt"
new=$(NIX_STUB_MODE=flaky build_toplevel "$stub" "$ref" 2>"$err") || new=""
check "unit shape: the path is captured through two failed attempts" [ "$new" = "$path" ]
check "  the log lines went to stderr, not into the path" [ "$(grep -c 'build attempt' "$err")" = 2 ]
new=$(NIX_STUB_MODE=fail build_toplevel "$stub" "$ref" 2>"$err") || new=""
guard=0; [ -n "$new" ] || guard=1
check "unit shape: past the bound the sentinel is empty and the guard fires" [ "$guard" = 1 ]
ask_stage() { local r=$1; if [ "$r" = 0 ] && ! switch_allowed "$stc"; then r=1; fi; echo "$r"; }
check "unit shape: a live landing the switch refuses becomes a stage" \
  [ "$(STC_STUB_MODE=refuse ask_stage 0 2>/dev/null)" = 1 ]
check "unit shape: a live landing the switch allows stays live" [ "$(STC_STUB_MODE=ok ask_stage 0)" = 0 ]
check "unit shape: a landing already staging stays one" [ "$(STC_STUB_MODE=nonsense ask_stage 1)" = 1 ]
check "  and never asks (the stub would have said why it could not answer)" \
  [ -z "$(STC_STUB_MODE=nonsense ask_stage 1 2>&1 >/dev/null)" ]

# --- landing_marker -------------------------------------------------------------------
# A real repository, as the host's checkout is: base (the applied commit) → a commit whose message
# is 1 MB of older history → the press's commit, its marker a line of its own → a commit on top.
# A git that refuses `log` stands in for a checkout that cannot be read.
REAL_GIT=$(command -v git)
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 REAL_GIT
marker='Manamesh-Press: stage-only'
repo="$tmp/repo"
g() { git -C "$repo" -c user.name=harness -c user.email=harness@example.invalid -c commit.gpgsign=false "$@"; }
git init -q -b deploy "$repo"
g commit -q --allow-empty -m "base"
base=$(g rev-parse HEAD)
head -c 1048576 /dev/zero | tr '\0' x | fold -w 79 > "$tmp/older-msg"
g commit -q --allow-empty -F "$tmp/older-msg"
printf 'press: the update of the day\n\nthe line %s below is the marker\n%s\n' "$marker" "$marker" > "$tmp/press-msg"
g commit -q --allow-empty -F "$tmp/press-msg"
press=$(g rev-parse HEAD)
g commit -q --allow-empty -m "docs: a commit on top of the press's"
top=$(g rev-parse HEAD)
g checkout -q -b side "$base"
printf 'docs: a side line that names %s inside a sentence\n\n%s, but not alone\n' "$marker" "$marker" > "$tmp/side-msg"
g commit -q --allow-empty -F "$tmp/side-msg"
side=$(g rev-parse HEAD)
g checkout -q deploy
printf '%s\n' "$base" > "$tmp/applied-base"
printf '%s\n' "$press" > "$tmp/applied-press"
printf '%s\n' "$side" > "$tmp/applied-side"
printf '%s\n' 0123456789abcdef0123456789abcdef01234567 > "$tmp/applied-unknown"
: > "$tmp/applied-empty"
mkdir "$tmp/applied-dir"
gitstub="$tmp/git-log-refused"
printf '#!%s\n' "$BASH" > "$gitstub"
cat >> "$gitstub" <<'EOF'
for a in "$@"; do if [ "$a" = log ]; then echo "fatal: (stub) log refused" >&2; exit 128; fi; done
exec "$REAL_GIT" "$@"
EOF
chmod +x "$gitstub"
lm() { landing_marker "${LM_GIT:-git}" "$repo" "$1" "$2" "$marker" 2>"$err"; }
# The line deploy-pull.nix ran until 2026-11-23, under the unit's pipefail.
old_pipe_finds() {
  local msgs
  msgs=$(git -C "$repo" log --format=%B "$1")
  ( set -o pipefail; printf '%s' "$msgs" 2>/dev/null | grep -qFx "$marker" )   # errexit-ok: the shape this harness proves wrong, kept so the case shows it
}

check "the press's commit at the tip, 1 MB of older messages after its marker: yes" \
  [ "$(lm "$tmp/applied-base" "$press")" = yes ]
check "  the old pipe loses that same marker (the case is big enough to matter)" \
  not_ old_pipe_finds "$base..$press"
check "a commit on top of the press's cannot take it live: yes" [ "$(lm "$tmp/applied-base" "$top")" = yes ]
check "the commit on top alone: no" [ "$(lm "$tmp/applied-press" "$top")" = no ]
check "  and nothing said" [ ! -s "$err" ]
check "a host's first landing reads the tip alone: the press's commit, yes" \
  [ "$(lm "$tmp/no-such-file" "$press")" = yes ]
check "  the commit on top, no" [ "$(lm "$tmp/no-such-file" "$top")" = no ]
check "an empty applied file names no start and reads the tip alone, as an absent one" \
  [ "$(lm "$tmp/applied-empty" "$press"):$(lm "$tmp/applied-empty" "$top")" = yes:no ]
check "an applied commit off the landing's line reads the tip alone: yes" [ "$(lm "$tmp/applied-side" "$press")" = yes ]
check "  and no" [ "$(lm "$tmp/applied-side" "$top")" = no ]
check "the marker named inside a line, or with more after it, is no marker" \
  [ "$(lm "$tmp/applied-base" "$side")" = no ]
check "an applied file that cannot be read: unread" [ "$(lm "$tmp/applied-dir" "$press")" = unread ]
check "  said why" grep -q "^\[deploy-apply\] $tmp/applied-dir is there but could not be read" "$err"
check "an applied commit the checkout does not hold: unread" [ "$(lm "$tmp/applied-unknown" "$press")" = unread ]
check "  git's exit named" grep -q "^\[deploy-apply\] git could not say whether 0123456789abcdef.* is an ancestor of $press (exit 128)" "$err"
check "a range git cannot read: unread" [ "$(LM_GIT="$gitstub" lm "$tmp/applied-base" "$press")" = unread ]
check "  said why, below git's own words" grep -q "^\[deploy-apply\] git could not read the messages of $base..$press" "$err"
check "  git's own line kept" grep -q '^fatal: (stub) log refused' "$err"
check "a tip git cannot read: unread" [ "$(LM_GIT="$gitstub" lm "$tmp/no-such-file" "$press")" = unread ]
check "  said why" grep -q "^\[deploy-apply\] git could not read the message of $press" "$err"
# Exactly the line deploy-pull.nix runs.
landing=$(landing_marker git "$repo" "$tmp/applied-base" "$top" "$marker" 2>/dev/null) || landing=unread
check "unit shape: the word is captured" [ "$landing" = yes ]
landing=$(landing_marker "$gitstub" "$repo" "$tmp/applied-base" "$top" "$marker" 2>/dev/null) || landing=unread
check "unit shape: an unread range is the word unread, never no" [ "$landing" = unread ]

# --- landing_forward ------------------------------------------------------------------
# The same repository: base → older → press → top on `deploy`, and `side` off base. A git that refuses
# merge-base stands in for a checkout that cannot answer.
printf '%s\n' "$top" > "$tmp/applied-top"
mbstub="$tmp/git-merge-base-refused"
printf '#!%s\n' "$BASH" > "$mbstub"
cat >> "$mbstub" <<'EOF'
for a in "$@"; do if [ "$a" = merge-base ]; then echo "fatal: (stub) merge-base refused" >&2; exit 128; fi; done
exec "$REAL_GIT" "$@"
EOF
chmod +x "$mbstub"
lf() { landing_forward "${LF_GIT:-git}" "$repo" "$1" "$2" 2>"$err"; }

check "a landing that moves on from the applied commit: yes" [ "$(lf "$tmp/applied-base" "$top")" = yes ]
check "  and nothing said" [ ! -s "$err" ]
check "the applied commit itself: yes" [ "$(lf "$tmp/applied-press" "$press")" = yes ]
check "a host's first landing has nothing to move on from: yes" [ "$(lf "$tmp/no-such-file" "$top")" = yes ]
check "an empty applied file names no start, as an absent one: yes" [ "$(lf "$tmp/applied-empty" "$top")" = yes ]
check "a rewind to a commit behind the applied one: no" [ "$(lf "$tmp/applied-top" "$base")" = no ]
check "  and nothing said — the caller says it" [ ! -s "$err" ]
check "a commit off the applied one's line: no" [ "$(lf "$tmp/applied-side" "$press")" = no ]
check "  either way round" [ "$(lf "$tmp/applied-press" "$side")" = no ]
check "an applied file that cannot be read: unread" [ "$(lf "$tmp/applied-dir" "$top")" = unread ]
check "  said why" grep -q "^\[deploy-apply\] $tmp/applied-dir is there but could not be read" "$err"
check "an applied commit the checkout does not hold: unread" [ "$(lf "$tmp/applied-unknown" "$top")" = unread ]
check "  git's exit named" grep -q "^\[deploy-apply\] git could not say whether 0123456789abcdef.* is an ancestor of $top (exit 128)" "$err"
check "a git that cannot answer: unread" [ "$(LF_GIT="$mbstub" lf "$tmp/applied-base" "$top")" = unread ]
check "  git's own line kept" grep -q '^fatal: (stub) merge-base refused' "$err"
# Exactly the line deploy-pull.nix runs.
forward=$(landing_forward git "$repo" "$tmp/applied-base" "$top" 2>/dev/null) || forward=unread
check "unit shape: a fast-forward is the word yes" [ "$forward" = yes ]
forward=$(landing_forward git "$repo" "$tmp/applied-top" "$base" 2>/dev/null) || forward=unread
check "unit shape: a rewind is the word no" [ "$forward" = no ]
forward=$(landing_forward "$mbstub" "$repo" "$tmp/applied-base" "$top" 2>/dev/null) || forward=unread
check "unit shape: a check that could not look is unread, never yes" [ "$forward" = unread ]

echo "apply-lib harness: $pass passed, $fail failed"
[ "$fail" = 0 ]
