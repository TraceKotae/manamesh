# shellcheck shell=bash
# build-lock.sh — msa2's one build lock, for a unit's shell script. Sourced by the cache
# builder (hosts/msa2/nixcache.nix); the press's part 1 keeps the same lock from its own
# program (hosts/msa2/press/prepare.py, `take_build_lock`).
#
# WHY ONE LOCK. Two units build on msa2 under the same memory caps: the cache builder and the
# press's part 1, each up to 48 GiB of the box's 91, each sixteen compilers wide. The caps do
# not bound what a build asks for, only how hard it is punished past them (nixcache.nix's
# header), so two builds at once can stall each other at full CPU with nothing red. They take
# turns instead: whichever starts second waits for the first (Daniel, 2026-11-16).
#
# THE LOCK is the kernel's, on one file whose path the module resolves once
# (`manamesh.nixcache.buildLock`): held for as long as the holder's process lives and gone
# with it however it ends, so a build that died never holds the next one off. The holder
# writes one line into the file saying who it is, and a waiter reads that line to say whom
# it waits for. The line is read only while the lock is held: one left behind names nobody.
#
# build_lock_take LOCK WAIT_S WHO — take the lock, waiting up to WAIT_S seconds for a holder.
#   0  held from here on, on this shell's descriptor 9, until the shell ends
#   1  the wait ran out: BUILD_LOCK_HOLDER is the holder's own line, or empty when it left none
#   2  the lock could not be opened or asked: BUILD_LOCK_WHY says why, and nothing is held —
#      a caller that could not ask must not go on as if the lock were free
# Its lines go to stderr under BUILD_LOCK_TAG (default `build-lock`).
build_lock_take() {
  local lock="$1" wait_s="$2" who="$3" tag="${BUILD_LOCK_TAG:-build-lock}" began rc
  BUILD_LOCK_HOLDER=""
  BUILD_LOCK_WHY=""
  if ! exec 9>>"$lock"; then
    BUILD_LOCK_WHY="the lock $lock could not be opened"
    return 2
  fi
  rc=0
  flock --nonblock --conflict-exit-code 75 9 || rc=$?
  if [ "$rc" = 75 ]; then
    BUILD_LOCK_HOLDER=$(head -c 200 "$lock" 2>/dev/null | tr -d '\n') || true
    echo "[$tag] msa2's build lock is held by ${BUILD_LOCK_HOLDER:-a build that has not said who it is} — waiting up to $wait_s s" >&2
    began=$SECONDS
    rc=0
    flock --timeout "$wait_s" --conflict-exit-code 75 9 || rc=$?
    if [ "$rc" = 75 ]; then
      BUILD_LOCK_HOLDER=$(head -c 200 "$lock" 2>/dev/null | tr -d '\n') || true
      exec 9>&-
      return 1
    fi
    [ "$rc" = 0 ] && echo "[$tag] msa2's build lock was free after $((SECONDS - began)) s" >&2
  fi
  if [ "$rc" != 0 ]; then
    BUILD_LOCK_WHY="flock on $lock exited $rc"
    exec 9>&-
    return 2
  fi
  printf '%s, pid %s\n' "$who" "$$" > "$lock"
  return 0
}
