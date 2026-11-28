# shellcheck shell=bash
# apply-lib.sh — what the deploy apply asks before it may blame a sha. Sourced by
# modules/deploy-pull.nix's applyScript; ./apply-harness.sh proves every branch at BUILD
# (apply-lib.nix runs it inside the derivation that ships this file, so `nix flake check`
# and every host's own converge fail on a broken branch — the forge-retry.sh mold).
#
# A quarantine says "this sha is bad: never apply it again" (ADR-0020 §2). The 2026-09-13
# update set a good landing aside twice for failures that were not the sha's own
# ([[press-one-run]] session 5) — build_toplevel and same_generation below, one each.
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
# ⭐ switch_allowed — THE SWITCH ITSELF SAYS WHETHER A LANDING MAY GO LIVE. A system whose
# `system.switch.inhibitors` differ from the running one's is refused by `switch`
# (modules/deploy-pull.nix declares dhcpcd's and udevd's, nixpkgs dbus's), and a refusal met
# inside the live switch would roll back and quarantine a good landing. `check` asks the same
# question and does nothing else — no activation, no secrets written — so the apply asks it
# first and stages what it hears refused ([[landing-restarts-dhcpcd-live]]).
#
# ⭐ landing_marker — A PRESS LANDING STAGES, HOWEVER MUCH THE LANDING BRINGS. The press's commit
# carries its stage-only marker as a line of its own (ADR-0073's amendment), and the apply looks for
# it in every message the landing brings, so that a commit on top of the press's cannot take it live.
# Until 2026-11-23 the look was `printf '%s' "$msgs" | grep -qFx` under pipefail: grep leaves at its
# first match, the printf still writing fails, and the pipe read as "no marker" — so the more a
# landing brought, the less it was found. Measured with GNU grep 3.12 and SIGPIPE ignored, as systemd
# starts the unit: a marker followed by 90 KB of older messages was found 20 times in 20, by 120 KB
# 13, by 200 KB never; 120 KB was five days of that week's landings, so a box that far behind would
# have switched a press's commit live before its backups ([[grep-q-under-pipefail]]). The look is now
# bash's own match — no pipe, no process, no temp file — and a landing it cannot read is `unread`,
# never "no marker": the caller defers it (ADR-0008's amendment of 2026-11-23).
#
# ⭐ landing_forward — A BOX TAKES ONLY A FAST-FORWARD OF WHAT IT APPLIED. `deploy` moves one way,
# forward through the forge's gate, and since 2026-11-28 the forge refuses the rest: a push from
# below Maintainer and every force push ([[deploy-gate-only]], ADR-0070's amendment of that day).
# Until then a box took whatever `deploy` named — the fetch is `--force`, the checkout detached — so
# a force push of any commit would have been built and switched on every box. Now a TARGET that does
# not descend from the applied commit is `no`, and the caller builds nothing (ADR-0008's amendment of
# 2026-11-28): the box's own half of the rule, which holds where the forge's does not. A box's first
# landing, and an empty applied file, have nothing to move on from — landing_marker reads them the
# same way — and a file or a commit it cannot read is `unread`, never `yes`.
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

# switch_allowed STC — true when STC's `check` exits 0. Anything else is a no, with its reason
# on stderr: 1 is the switch's refusal, and any other exit (100: another switch holds the lock)
# is a question it could not answer, which falls to the same safe side — the landing stages,
# and the next landing asks again. The excerpt is the lines that name what moved; the check's
# advice on forcing a switch stays out of a journal nobody is forcing anything from.
switch_allowed() {
  local stc="$1" tag="${DEPLOY_LOG_TAG:-deploy-apply}" rc=0 out lines l
  out=$("$stc" check 2>&1) || rc=$?
  if [ "$rc" = 0 ]; then return 0; fi
  if [ "$rc" = 1 ]; then
    echo "[$tag] the switch refuses this system live:" >&2
  else
    echo "[$tag] could not ask the switch (exit $rc), so this system is not known to be safe live:" >&2
  fi
  lines=$(grep -F -e ' -> ' <<<"$out") || lines="$out"
  if [ -z "$lines" ]; then lines="(it printed nothing)"; fi
  while IFS= read -r l; do echo "    $l" >&2; done <<<"$lines"
  return 1
}

# landing_marker GIT REPO APPLIED_FILE TARGET MARKER — whether MARKER is a line of its own in a
# message the landing brings: every commit after the one APPLIED_FILE names up to TARGET, when that
# one is an ancestor of TARGET; TARGET's alone when it is not, and on a host's first landing, when
# APPLIED_FILE does not exist. Prints one word — `yes`, `no` or `unread` — and returns 0; an unread
# says why on stderr, below git's own words. An APPLIED_FILE that is there but empty, which a power cut
# in the middle of its write leaves, names no start and reads TARGET's alone, as an absent one does:
# refusing it would hold the box until a hand came, where the next landing it applies rewrites it.
landing_marker() {
  local git="$1" repo="$2" afile="$3" target="$4" marker="$5" tag="${DEPLOY_LOG_TAG:-deploy-apply}"
  local applied="" rc=1 msgs
  if [ -e "$afile" ] && ! applied=$(cat "$afile"); then
    echo "[$tag] $afile is there but could not be read, so where this landing starts is unknown" >&2
    echo unread
    return 0
  fi
  if [ -n "$applied" ]; then
    rc=0
    "$git" -C "$repo" merge-base --is-ancestor "$applied" "$target" || rc=$?
  fi
  case "$rc" in
    0) if ! msgs=$("$git" -C "$repo" log --format=%B "$applied..$target"); then
         echo "[$tag] git could not read the messages of $applied..$target" >&2
         echo unread
         return 0
       fi ;;
    1) if ! msgs=$("$git" -C "$repo" log --format=%B -1 "$target"); then
         echo "[$tag] git could not read the message of $target" >&2
         echo unread
         return 0
       fi ;;
    *) echo "[$tag] git could not say whether $applied is an ancestor of $target (exit $rc)" >&2
       echo unread
       return 0 ;;
  esac
  if [[ $'\n'$msgs$'\n' == *$'\n'"$marker"$'\n'* ]]; then echo yes; else echo no; fi
}

# landing_forward GIT REPO APPLIED_FILE TARGET — whether TARGET is a fast-forward of the commit
# APPLIED_FILE names: that commit itself, or one that descends from it. Prints one word — `yes`, `no`
# or `unread` — and returns 0; an unread says why on stderr, below git's own words. An APPLIED_FILE
# that does not exist, or is there but empty, names no start: `yes`.
landing_forward() {
  local git="$1" repo="$2" afile="$3" target="$4" tag="${DEPLOY_LOG_TAG:-deploy-apply}"
  local applied="" rc=0
  if [ -e "$afile" ] && ! applied=$(cat "$afile"); then
    echo "[$tag] $afile is there but could not be read, so what this landing moves on from is unknown" >&2
    echo unread
    return 0
  fi
  if [ -z "$applied" ]; then
    echo yes
    return 0
  fi
  "$git" -C "$repo" merge-base --is-ancestor "$applied" "$target" || rc=$?
  case "$rc" in
    0) echo yes ;;
    1) echo no ;;
    *) echo "[$tag] git could not say whether $applied is an ancestor of $target (exit $rc)" >&2
       echo unread ;;
  esac
}
