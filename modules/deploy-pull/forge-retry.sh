# shellcheck shell=bash
# forge-retry.sh — sourced by modules/deploy-pull.nix's unit script (the same text
# lives in watchpi's manamesh-reconcile; keep the two byte-identical).
#
# ⭐ A DARK FORGE IS A WAIT, NOT A FAILURE — bounded. Every forgepi landing reboots the
# box (manamesh [[pi-self-reboot-on-kernel]], 2026-08-27) and the forge is dark 4 min 03 s
# per reboot (measured 2026-08-27); its self-update ticks *:11/15, so half its landings
# reboot on a :26/:56 tick whose window covers deploy-pull's :30/:00 one. An unretried
# ls-remote there turned every such landing into a failed unit on msa2, nas AND kopia,
# three red hosts_* rows (which page on the first red — the dead-man rule, correct for a
# host's own faults) and three pages for nothing (measured 2026-08-28 00:30Z). The
# longest DESIGNED absence is the gitlab-ee image-moving recreate, 7 min 07 s (measured
# 2026-08-26); 16 × 30 s = 8 min covers it. Past the bound the caller still fails BY NAME
# — the bound is what keeps a forge that is genuinely gone from hiding behind "retrying".
# The four Pi self-updates carry the same loop at 12 × 30 s ([[forge-away-puller-reds]]).
#
# Seams (env, for the harness — the unit never sets them): FORGE_RETRY_MAX (sleeps,
# default 16), FORGE_RETRY_SLEEP (seconds, default 30); FORGE_RETRY_TAG is the journal
# prefix (default `deploy-pull`; watchpi's reconcile sets its own). Log lines go to STDERR
# so a caller may capture the command's stdout: `sha=$(forge_retry ls-remote ls_remote_sha …)`.

# forge_retry LABEL CMD [ARGS…] — run CMD until it exits 0, sleeping FORGE_RETRY_SLEEP
# between attempts, at most FORGE_RETRY_MAX sleeps (so MAX+1 attempts). Returns 0 on the
# first success, 1 after the bound — with the giving-up line naming LABEL and the count.
forge_retry() {
  local label="$1"; shift
  local n=0 max="${FORGE_RETRY_MAX:-16}" pause="${FORGE_RETRY_SLEEP:-30}" tag="${FORGE_RETRY_TAG:-deploy-pull}"
  until "$@"; do
    n=$((n + 1))
    if [ "$n" -gt "$max" ]; then
      echo "[$tag] $label: giving up after $n attempts, $max × $pause s waited — forge dark for real? token revoked? mesh down?" >&2
      return 1
    fi
    echo "[$tag] $label attempt $n failed (forge dark? a forgepi reboot darkens it ~4 min, a gitlab image hop ~7) — retrying in $pause s ($n/$max)" >&2
    sleep "$pause"
  done
}

# ls_remote_sha REPO BRANCH — print the tip of origin's BRANCH, or fail. An ls-remote
# that exits 0 with NOTHING (the branch absent, an auth redirect eating the output) is a
# failure here on purpose: the caller's `[ -n "$remote_sha" ]` guard is the bound's exit,
# never a retry's success (the "does this tool distinguish absent from fine" rule).
ls_remote_sha() {
  local s
  s=$(git -C "$1" ls-remote origin "refs/heads/$2" | cut -f1) || return 1
  [ -n "$s" ] || return 1
  echo "$s"
}
