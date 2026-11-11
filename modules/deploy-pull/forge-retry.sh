# shellcheck shell=bash
# forge-retry.sh — the estate's bounded wait. Sourced by modules/deploy-pull.nix's unit
# script and by hosts/msa2/pibuilder-fetch.nix (the Pi lane's copy, added 2026-08-28).
#
# ⚠ THE PACT — THREE COPIES SINCE 2026-11-11. This text lives in manamesh at
# modules/deploy-pull/forge-retry.sh and, at modules/manamesh-reconcile/forge-retry.sh, in
# watchpi's repo and in forgebee's — the applier's module carried it there with the mesh's
# Terraform (manamesh [[applier-on-forge]]) — and the three are BYTE-IDENTICAL. The
# 2026-08-28 drift — this copy's FORGE_RETRY_HINT / FORGE_RETRY_GAVE_UP seams, added so a
# second caller can say why ITS dependency is dark — closed when watchpi took the edit at
# its next touch ([[watchpi-applier-pristine-checkout]]), exactly as this paragraph then
# said it would. An edit to one copy is an edit to all three, in the same session; a copy
# that must drift says so HERE, with the reason and the date. Do not "fix" a divergence by
# reverting the seam: the Pi lane needs it, and a journal that blames the forge for a
# buildpi reboot is the misleading-signal class this estate spends its sessions removing.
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
# ⭐ A REBOOTING buildpi IS THE SAME SHAPE, one box further out ([[pibuilder-fetch-buildpi-reboot]],
# 2026-08-28). buildpi self-reboots after every landing it takes, and msa2's pibuilder-fetch
# copies from it over ssh-ng: a reboot mid-copy killed the copy and FAILED the unit, so
# hosts_msa2 — which pages on the first red — paged for a healthy estate on every press that
# moves nixpkgs. Measured 2026-08-28: copy started 13:43:00Z, `Connection closed by remote
# host` + `Nix daemon disconnected unexpectedly` at 13:43:11Z, unit failed 13:43:12Z; buildpi's
# sshd and nix-daemon.socket were back at 13:43:35Z and network-online at 13:43:39Z — **~28 s
# dark**, and its last three reboots show a 13–15 s journal gap each. The Pi lane therefore
# takes 16 × 15 s = 4 min, ~8× the measured window, at a finer grain than the forge's 30 s
# because the window it covers is one eighth as long.
#
# Seams (env, for the harness — the unit never sets them): FORGE_RETRY_MAX (sleeps,
# default 16), FORGE_RETRY_SLEEP (seconds, default 30); FORGE_RETRY_TAG is the journal
# prefix (default `deploy-pull`; watchpi's reconcile sets its own); FORGE_RETRY_HINT and
# FORGE_RETRY_GAVE_UP are the "why might this be dark" clauses the retry line and the
# giving-up line carry, both defaulting to the forge's own reasons — a caller waiting on
# something ELSE sets them, because the reader of a journal at 03:00 acts on that clause,
# and "forge dark?" sends them to the wrong box. Log lines go to STDERR so a caller may
# capture the command's stdout: `sha=$(forge_retry ls-remote ls_remote_sha …)`.

# forge_retry LABEL CMD [ARGS…] — run CMD until it exits 0, sleeping FORGE_RETRY_SLEEP
# between attempts, at most FORGE_RETRY_MAX sleeps (so MAX+1 attempts). Returns 0 on the
# first success, 1 after the bound — with the giving-up line naming LABEL and the count.
forge_retry() {
  local label="$1"; shift
  local n=0 max="${FORGE_RETRY_MAX:-16}" pause="${FORGE_RETRY_SLEEP:-30}" tag="${FORGE_RETRY_TAG:-deploy-pull}"
  local hint="${FORGE_RETRY_HINT:-forge dark? a forgepi reboot darkens it ~4 min, a gitlab image hop ~7}"
  local gave="${FORGE_RETRY_GAVE_UP:-forge dark for real? token revoked? mesh down?}"
  until "$@"; do
    n=$((n + 1))
    if [ "$n" -gt "$max" ]; then
      echo "[$tag] $label: giving up after $n attempts, $max × $pause s waited — $gave" >&2
      return 1
    fi
    echo "[$tag] $label attempt $n failed ($hint) — retrying in $pause s ($n/$max)" >&2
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
