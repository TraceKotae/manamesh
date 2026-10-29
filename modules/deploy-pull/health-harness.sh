#!/usr/bin/env bash
# health-harness.sh — proves ./health.nix's check at BUILD (health.nix builds the shipped
# script only after this passed). Each case is a script built by the same `text` as the
# shipped one, and each is called the way the apply calls the real one: from a bash WITHOUT
# errexit, inside an `if`, its output captured — the context that made the old check read a
# failing line as healthy.
#
#   bash health-harness.sh FIXTURES-DIR
set -uo pipefail   # the apply's own options: errexit off
fx="$1"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HEALTH_DRILL="$tmp/drill"

pass=0; fail=0
ok()  { pass=$((pass + 1)); echo "ok   $1"; }
bad() { fail=$((fail + 1)); echo "FAIL $1"; }

# verdict FIXTURE — the apply's call shape, verbatim: "healthy", or the last line printed
verdict() {
  local why
  if why=$("$fx/$1" 2>&1); then echo healthy; else echo "${why##*$'\n'}"; fi
}
# expect NAME FIXTURE WANT — WANT is "healthy", or the end of the line naming the failure
expect() {
  local got
  got=$(verdict "$2")
  case "$got" in
    "$3" | *" failed $3") ok "$1" ;;
    *) bad "$1 — got '$got', want '$3'" ;;
  esac
}

expect "every line passes" pass healthy
expect "the first line fails while the rest pass — the line the old check never read" \
  first "(exit 1): test -e /nonexistent/first"
expect "a middle line fails" middle "(exit 1): test -e /nonexistent/middle"
expect "the last line fails" last "(exit 1): test -e /nonexistent/last"
expect "two commands on one line, the first fails" one-line "(exit 1): test -e /nonexistent/a"
expect "the failing command's own exit code is carried" exit-code "(exit 2): ls /nonexistent/rc > /dev/null 2>&1"

# a pipeline fails on any stage (pipefail); bash names its LAST stage, the line number is right
got=$(verdict pipeline)
want=$(grep -n -F 'test -e /nonexistent/p | true' "$fx/pipeline" | cut -d: -f1)
case "$got" in
  "line $want failed (exit 1): "*) ok "a pipeline whose first stage fails, named by its line ($want)" ;;
  *) bad "pipeline — got '$got', want line $want" ;;
esac

# the drill: the first line fails while its file exists, and the check passes again once it is gone
touch "$HEALTH_DRILL"
expect "the drill armed: the check fails at the drill's line" drill "(exit 1): test ! -e \"\$HEALTH_DRILL\""
rm -f "$HEALTH_DRILL"
expect "the drill disarmed: healthy again" drill healthy

# why this file exists, measured each build: in the old shape a failing first line read healthy
# errexit-ok: the old shape, run on purpose to measure it (estate-lib's errexit-lint.py)
if ( set -e
     test -e /nonexistent/first
     true
   ) >/dev/null 2>&1; then old=healthy; else old=unhealthy; fi
if [ "$old" = healthy ]; then
  ok "the old shape, a set -e subshell as the condition, still reads a failing first line as healthy in this bash"
else
  bad "the old shape now reads unhealthy — bash changed; re-read health.nix's header before trusting either"
fi

echo "deploy health harness: $pass passed, $fail failed"
[ "$fail" = 0 ]
