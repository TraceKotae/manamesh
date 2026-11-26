# hosts/msa2/nextcloud-ready.nix — the ONE readiness wait every nextcloud reconciler unit runs
# (nextcloud-users, nextcloud-previews, nextcloud-webhooks): a shell snippet imported into each
# unit's `script`, parameterized by the unit's name for its log line.
#
# WHY ONE SNIPPET. Each of the three units used to carry its own copy of the same loop —
# `occ status | jq -e '.installed == true'`, 300 × 2 s, `exit 1` on timeout — and the copy IS
# the bug: `installed` is TRUE during `occ upgrade`, so at a version move every copy broke on
# its first iteration, ran an occ verb a mid-upgrade Nextcloud refuses ("only a limited number
# of commands are available"), and FAILED the unit. One failed unit fails the switch (status
# 4), deploy-pull rolls back, and the rollback stops the container mid-migration — the one-way
# door, measured 2026-08-17 as a 12-minute outage and a quarantined sha
# ([[nextcloud-upgrade-rollback-door]]; the code half is [[nextcloud-webhook-readiness-defer]]).
# Three copies meant three triggers for the same door — the fix is the class: one snippet, one
# predicate, one posture.
#
# THE PREDICATE: installed AND out of maintenance AND no DB upgrade pending — the three fields
# `occ status --output=json` already returns (measured on 34.0.3: `{"installed":true, …,
# "maintenance":false, "needsDbUpgrade":false, …}`) — AND the installed code IS the image's:
# `occ status`'s `version` equals the image's own /usr/src/nextcloud/version.php, the file
# the image's entrypoint compares to decide an upgrade. Without that fourth term the three
# fields describe the OLD install for the seconds the entrypoint spends copying the new code
# in: it keeps the old version.php until last and turns maintenance on only afterwards.
# Measured 2026-09-23 at the 34.0.4 → 35.0.0 boot ([[nextcloud-ready-version-window]]): the
# copy began 19:06:22.9Z, users/previews/webhooks started 19:06:23Z, the old predicate said
# ready, previews' second occ call hit a half-copied tree and webhooks got a 502 — two failed
# units, and the press's 6-gatus waited out its 30 min on them. "Not yet" is told apart from
# "broken".
#
# THE POSTURE: past the budget the unit DEFERS — a `DEFER:` line naming what was not ready,
# exit 0, nothing pushed to Gatus — and converges at the next switch that changes it, or at
# boot. A not-ready Nextcloud (mid-upgrade, maintenance mode, a slow first
# `maintenance:install`) is "not mine to do yet", never "this failed"
# (a gate has three verdicts — proceed, refuse, defer); every unit's pod-down
# branch already takes exactly this posture.
# One not-ready reason is a defect, not timing, and FAILS the unit at the budget: an image whose
# version cannot be read with the rest of the predicate true — the gate could no longer tell
# a version move from ready, and a silent defer would hide that forever. What a unit checks
# AFTER readiness may still fail it on purpose — webhooks' classProbe (a declared event class
# the image does not ship) is a real defect and stays FATAL.
#
# THE SEAM: NC_READY_WAIT_S overrides the 600 s budget (a DR rebuild's first boot runs
# `maintenance:install` for minutes) so the defer branch can be DRILLED in seconds — a runtime
# drop-in, recipe in app/nextcloud/README.md — because a failure branch that has never executed
# is unshipped code. The press's PRESS_DRILL / PI_ROUND_MAX_S seams are the precedent. An
# unparsable value fails the loop's arithmetic loudly rather than unbounding the wait. Every
# branch runs at build against a stub `occ` in checks.nextcloud-ready-tests
# (./nextcloud-ready-tests.nix).
{ pkgs, occ, unit }:
let
  # Every caller's `occ` is "<docker> exec -u 33 nextcloud-app php occ"; the image's version is
  # read through the same door. Another shape is an eval error here, never a gate that reads
  # nothing.
  inContainer =
    assert pkgs.lib.assertMsg (pkgs.lib.hasSuffix " php occ" occ)
      "nextcloud-ready.nix: occ must end in ' php occ' (got: ${occ})";
    pkgs.lib.removeSuffix " php occ" occ;
  jq = "${pkgs.jq}/bin/jq";
in
''
  nc_ready() {
    nc_why="occ status unreadable (container down, or its code mid-copy)"
    nc_st=$(${occ} status --output=json 2>/dev/null) || return 1
    nc_why="not installed, in maintenance, or a DB upgrade pending"
    printf '%s' "$nc_st" \
      | ${jq} -e '.installed == true and .maintenance == false and .needsDbUpgrade == false' >/dev/null \
      || return 1
    nc_why="the image's version unreadable (/usr/src/nextcloud/version.php)"
    nc_img=$(${inContainer} php -r 'require "/usr/src/nextcloud/version.php"; echo implode(".", $OC_Version);' 2>/dev/null) \
      || return 1
    [ -n "$nc_img" ] || return 1
    nc_why="installed code $(printf '%s' "$nc_st" | ${jq} -r '.version // "?"') is not the image's $nc_img — a version move copying in"
    printf '%s' "$nc_st" | ${jq} -e --arg img "$nc_img" '.version == $img' >/dev/null
  }
  nc_wait_s="''${NC_READY_WAIT_S:-600}"
  nc_waited=0
  until nc_ready; do
    if [ "$nc_waited" -ge "$nc_wait_s" ]; then
      case "$nc_why" in
        "the image's version unreadable"*)
          echo "FAIL: ${unit}: $nc_why after ''${nc_wait_s}s while occ reports ready — the gate cannot tell a version move from ready (hosts/msa2/nextcloud-ready.nix)" >&2
          exit 1 ;;
      esac
      echo "DEFER: nextcloud not ready after ''${nc_wait_s}s ($nc_why) — ${unit} skips this run; re-runs on the next switch/boot (hosts/msa2/nextcloud-ready.nix)" >&2
      exit 0
    fi
    sleep 2
    nc_waited=$((nc_waited + 2))
  done
''
