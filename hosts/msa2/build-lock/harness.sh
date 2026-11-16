#!/usr/bin/env bash
# harness.sh — fires every ending of build-lock.sh, at BUILD (default.nix runs it inside the
# derivation that ships the lib, so `nix flake check` and msa2's own converge fail on a broken
# lock — never the first morning two builds meet). Under the options the cache builder's unit
# script runs with: `set +e` after NixOS's prepended `set -e`, then `set -uo pipefail`.
#
#   bash harness.sh path/to/build-lock.sh       (flock, coreutils on PATH)
set -e
set +e
set -uo pipefail
lib="$1"
tmp=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null; rm -rf "$tmp"' EXIT
lock="$tmp/build.lock"
err="$tmp/err"

pass=0; fail=0
ok()  { pass=$((pass + 1)); echo "ok   $1"; }
bad() { fail=$((fail + 1)); echo "FAIL $1"; }
check() { local name="$1"; shift; if "$@"; then ok "$name"; else bad "$name"; fi; }

# A holder that is another process: it takes the lock, says who it is, and keeps it for $1 s.
hold() { # <seconds> <who>
  ( exec 8>>"$lock"; flock 8; printf '%s\n' "$2" > "$lock"; : > "$tmp/held"; sleep "$1" ) &
  while [ ! -e "$tmp/held" ]; do sleep 0.05; done
  rm -f "$tmp/held"
}

# Each case in a subshell of its own: the lock is held on the shell's descriptor 9 until that
# shell ends, as it is in the unit.

# 1. free: taken at once, silently, and the file names the holder.
( . "$lib"; build_lock_take "$lock" 5 first 2>"$err"; rc=$?
  [ "$rc" = 0 ] || exit 1
  [ ! -s "$err" ] || exit 2
  grep -q '^first, pid [0-9][0-9]*$' "$lock" || exit 3
  # …and while this shell lives, nobody else gets it.
  flock --nonblock "$lock" true && exit 4
  exit 0 ); rc=$?
check "free: taken at once, silent, the holder named, and held (rc $rc)" [ "$rc" = 0 ]

# 2. the holder's shell ended: the lock went with it, and the line it left names nobody.
check "the holder gone: the lock is free again" flock --nonblock "$lock" true

# 3. held, then let go inside the wait: waits, says whom it waits for, takes it.
hold 1 "the press's part 1, run 20261116T064501Z, pid 4711"
( . "$lib"; BUILD_LOCK_TAG=nixcache-build build_lock_take "$lock" 20 second 2>"$err"; rc=$?
  [ "$rc" = 0 ] || exit 1
  grep -q "^\[nixcache-build\] msa2's build lock is held by the press's part 1, run 20261116T064501Z, pid 4711 — waiting up to 20 s$" "$err" || exit 2
  grep -q "^\[nixcache-build\] msa2's build lock was free after [0-9][0-9]* s$" "$err" || exit 3
  grep -q '^second, pid [0-9][0-9]*$' "$lock" || exit 4
  exit 0 ); rc=$?
check "held, then let go: waited, named the holder, took it (rc $rc)" [ "$rc" = 0 ]
wait

# 4. held past the wait: refused, the holder named, nothing held, the holder's line untouched.
hold 3 "the press's part 1, run 20261116T064501Z, pid 4711"
( . "$lib"; build_lock_take "$lock" 0.3 third 2>"$err"; rc=$?
  [ "$rc" = 1 ] || exit 1
  [ "$BUILD_LOCK_HOLDER" = "the press's part 1, run 20261116T064501Z, pid 4711" ] || exit 2
  grep -q '^the press.s part 1' "$lock" || exit 3
  # descriptor 9 is closed again: this shell holds nothing it could pass on.
  { : >&9; } 2>/dev/null && exit 4
  exit 0 ); rc=$?
check "held past the wait: refused, the holder named, nothing held (rc $rc)" [ "$rc" = 0 ]
wait

# 5. a holder that left no line: the waiter says so and never invents a name.
: > "$lock"
( exec 8>>"$lock"; flock 8; : > "$tmp/held"; sleep 2 ) &
while [ ! -e "$tmp/held" ]; do sleep 0.05; done; rm -f "$tmp/held"
( . "$lib"; build_lock_take "$lock" 0.2 fourth 2>"$err"; rc=$?
  [ "$rc" = 1 ] || exit 1
  [ -z "$BUILD_LOCK_HOLDER" ] || exit 2
  grep -q "held by a build that has not said who it is" "$err" || exit 3
  exit 0 ); rc=$?
check "a holder that left no line: said so, no name invented (rc $rc)" [ "$rc" = 0 ]
wait

# 6. a lock that cannot be opened: not free — the caller is told it could not ask.
( . "$lib"; build_lock_take "$tmp/no-such-folder/build.lock" 1 fifth 2>"$err"; rc=$?
  [ "$rc" = 2 ] || exit 1
  [ -n "$BUILD_LOCK_WHY" ] || exit 2
  exit 0 ); rc=$?
check "a lock that cannot be opened: could not ask, never free (rc $rc)" [ "$rc" = 0 ]

echo "build-lock harness: $pass passed, $fail failed"
[ "$fail" = 0 ]
