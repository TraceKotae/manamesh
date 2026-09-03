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
# "maintenance":false, "needsDbUpgrade":false, …}`). "Not yet" is now told apart from "broken".
#
# THE POSTURE: past the budget the unit DEFERS — a `DEFER:` line, exit 0, nothing pushed to
# Gatus — and converges at the next switch that changes it, or at boot. A not-ready Nextcloud
# (mid-upgrade, maintenance mode, a slow first `maintenance:install`) is "not mine to do yet",
# never "this failed" (CLAUDE.md's best-effort lesson); every unit's pod-down branch already
# takes exactly this posture. What a unit checks AFTER readiness may still fail it on purpose —
# webhooks' classProbe (a declared event class the image does not ship) is a real defect and
# stays FATAL.
#
# THE SEAM: NC_READY_WAIT_S overrides the 600 s budget (a DR rebuild's first boot runs
# `maintenance:install` for minutes) so the defer branch can be DRILLED in seconds — a runtime
# drop-in, recipe in app/nextcloud/README.md — because a failure branch that has never executed
# is unshipped code. The press's PRESS_DRILL / PI_ROUND_MAX_S seams are the precedent. An
# unparsable value fails the loop's arithmetic loudly rather than unbounding the wait.
{ pkgs, occ, unit }:
''
  nc_ready() {
    ${occ} status --output=json 2>/dev/null \
      | ${pkgs.jq}/bin/jq -e '.installed == true and .maintenance == false and .needsDbUpgrade == false' >/dev/null
  }
  nc_wait_s="''${NC_READY_WAIT_S:-600}"
  nc_waited=0
  until nc_ready; do
    if [ "$nc_waited" -ge "$nc_wait_s" ]; then
      echo "DEFER: nextcloud not ready after ''${nc_wait_s}s (mid-upgrade or maintenance?) — ${unit} skips this run; re-runs on the next switch/boot (hosts/msa2/nextcloud-ready.nix)" >&2
      exit 0
    fi
    sleep 2
    nc_waited=$((nc_waited + 2))
  done
''
