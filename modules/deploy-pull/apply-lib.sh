# shellcheck shell=bash
# apply-lib.sh — what the deploy apply asks before it may blame a sha. Sourced by
# modules/deploy-pull.nix's applyScript; ./apply-harness.sh proves every branch at BUILD
# (apply-lib.nix runs it inside the derivation that ships this file, so `nix flake check`
# and every host's own converge fail on a broken branch — the forge-retry.sh mold).
#
# A quarantine says "this sha is bad: never apply it again" (ADR-0020 §2). The 2026-09-13
# update set a good landing aside twice for failures that were not the sha's own
# ([[press-one-run]] session 5) — one per function below.
#
# ⭐ build_toplevel — A SHA THE GATE BUILT FAILS TO BUILD HERE ONLY FOR THIS HOST'S REASONS.
# `deploy` advances only after main's `nix flake check`, which builds every host's toplevel
# (flake.nix `checks.x86_64-linux.<host>`), so a build failure on the host is its line, its
# disk or its memory. Measured 2026-09-13: msa2's build of a1e952b failed once after
# 11 min 24 s on a line the press had saturated — the error thrown away, the sha
# quarantined — and the same build passed by hand five minutes later
# ([[deploy-apply-build-error-discarded]]). So the build keeps nix's error lines for the
# journal and is retried: nix keeps every path it already fetched or built, so a retry pays
# only for what is left. Past the bound the caller still quarantines: three failures,
# minutes apart, are not a blip — and the bound is what keeps finite the one case the
# gate cannot vouch for, a host that builds differently from the gate's container.
#
# ⭐ same_generation — A SWITCH ONTO THE GENERATION ALREADY RUNNING HAS NOTHING TO ROLL BACK
# TO. Every prose-only sha builds the running toplevel, and so does every post-reboot
# finalize; a rollback would re-switch the same path and a quarantine would mark a running
# sha bad. Measured 2026-09-13 (press 3): Nextcloud reconcilers the boot had started failed
# on a pending upgrade one second into the finalize switch, which exited 4, "rolled back"
# to itself and quarantined the sha msa2 was running ([[msa2-fstrim-activation-quarantine]];
# on 2026-09-06 the same, through fstrim).
#
# Seams (env, for the harness — the unit never sets them): DEPLOY_BUILD_ATTEMPTS (attempts
# in all, default 3), DEPLOY_BUILD_SLEEP (seconds between them, default 300),
# DEPLOY_LOG_TAG (the journal prefix, default deploy-apply). Log lines go to STDERR so the
# caller captures the path: `new=$(build_toplevel "$nix" "$ref") || new=""`.

# build_toplevel NIX FLAKEREF — build FLAKEREF with NIX and print its store path. At most
# DEPLOY_BUILD_ATTEMPTS attempts, DEPLOY_BUILD_SLEEP s apart, each failure logged with nix's
# own error lines; returns 1 after the last. An exit 0 that prints no path is a failure
# (absent ≠ fine).
build_toplevel() {
  local nix="$1" ref="$2"
  local max="${DEPLOY_BUILD_ATTEMPTS:-3}" pause="${DEPLOY_BUILD_SLEEP:-300}" tag="${DEPLOY_LOG_TAG:-deploy-apply}"
  local n=0 rc out why errf
  errf=$(mktemp) || errf=""
  while :; do
    n=$((n + 1))
    rc=0
    if [ -n "$errf" ]; then
      out=$("$nix" build --no-link --print-out-paths "$ref" 2>"$errf") || rc=$?
    else
      out=$("$nix" build --no-link --print-out-paths "$ref") || rc=$?
    fi
    if [ "$rc" = 0 ] && [ -n "$out" ]; then
      if [ -n "$errf" ]; then rm -f "$errf"; fi
      printf '%s\n' "$out"
      return 0
    fi
    if [ "$rc" = 0 ]; then why="exit 0, no store path"; else why="exit $rc"; fi
    if [ "$n" -ge "$max" ]; then
      echo "[$tag] build attempt $n/$max failed ($why) — giving up after $((n - 1)) × $pause s waited:" >&2
      _build_error_lines "$errf"
      if [ -n "$errf" ]; then rm -f "$errf"; fi
      return 1
    fi
    echo "[$tag] build attempt $n/$max failed ($why) — the gate built this toplevel, so suspect this host's line, disk or memory; retrying in $pause s:" >&2
    _build_error_lines "$errf"
    sleep "$pause"
  done
}

# The excerpt, sized for the sentence and not the screen: from nix's first `error:` line,
# at most 30 lines; with no `error:` line, the last 20 lines of whatever it printed. One
# process per read — no `| head`, whose early close would fail the pipeline under pipefail.
_build_error_lines() {
  local errf="$1" lines="" l
  if [ -z "$errf" ]; then
    echo "    (no temp file for the build's stderr: its lines went to the journal unfiltered)" >&2
    return 0
  fi
  lines=$(awk '/^error:/ {f = 1} f {print; if (++c == 30) exit}' "$errf") || lines=""
  if [ -z "$lines" ]; then lines=$(tail -n 20 "$errf") || lines=""; fi
  if [ -z "$lines" ]; then
    echo "    (nix printed nothing)" >&2
    return 0
  fi
  while IFS= read -r l; do echo "    $l" >&2; done <<<"$lines"
}

# same_generation NEW PROFILE CURRENT — true when NEW is both the generation the PROFILE link
# names and the one the CURRENT link runs, each resolved to the end. A link that does not
# resolve answers "not the same", which keeps the caller's rollback and quarantine — the
# unread case falls to the old, safe side.
same_generation() {
  local new="$1" prof cur
  [ -n "$new" ] || return 1
  prof=$(readlink -e "$2") || return 1
  cur=$(readlink -e "$3") || return 1
  [ "$new" = "$prof" ] && [ "$new" = "$cur" ]
}
