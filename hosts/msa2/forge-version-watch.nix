# hosts/msa2/forge-version-watch.nix — the ADR-0071 pairing invariant's tooth.
#
# ADR-0071 made the forge pair's updates press-fired with an attended gitlab-ee lane,
# which leaves exactly two silent-rot failure modes; one arm per mode:
#
#   1. PAIR SKEW — the forge's LIVE version (`/api/v4/version`, the read-only Reporter
#      cistats token) vs msa2's DEPLOYED declaration (app/gitlab/compose.yaml in the
#      deploy checkout: deployed-state vs live-state, both "as running"). A divergence is
#      only a fault once it PERSISTS — a pair-bump sitting legitimately holds the halves
#      apart for hours — so the tolerance is 7 days, keyed on the version PAIR: the
#      clock resets exactly when someone ACTS on either half (the mirror-watch
#      keyed-on-what-moves-when-fixed lesson), and a forgotten half pages after a week.
#   2. UPSTREAM WINDOW — newest gitlab-ee release (Docker Hub's public tag list;
#      consuming, never hosting — ADR-0070 §9) vs the forge. GitLab backports security
#      fixes to the current + two previous minors; outside that window the forge runs
#      unpatchable code, and the pair-skew arm alone would read both-halves-rotting as
#      healthy. Grace 7 days, keyed on (forge version, newest minor) — a new upstream
#      minor re-arms the clock.
#
#   NOT here: the runner↔server arm. `/runners` is Maintainer-only (measured 2026-08-09,
#   the gitlab-mirror-watch header holds the table), and this box deliberately reads the
#   forge with Reporter. Partially covered by arm 1 — the runner rides nixci's lock,
#   which rides the same presses. Named in [[forge-self-update-owner]]; a credential
#   decision for Daniel, not an oversight.
#
# The failure path is the msa2 chain drilled end to end on 2026-08-09: exit 1 -> failed
# unit -> health-publisher `N-failed-units` -> `hosts_msa2` Gatus -> ntfy + email.
# Unreachable ANYTHING is a clean skip, never a red — the #42 rule, verbatim from the
# mold. The FVW_TEST_* seams exist so the harness can execute this exact script text
# with fake inputs; in production they are all empty.
{ config, pkgs, ... }:
{
  # Same declaration ci-stats.nix carries — duplicated HERE so this module stands alone
  # (the nixci health-publisher lesson: never read a secret another module declares).
  # NixOS merges identical definitions.
  sops.secrets."cistats_forge_token".sopsFile = ../../secrets/hosts/msa2-cistats.yaml;

  systemd.services.forge-version-watch = {
    description = "Watch the forge pair's version skew and the upstream security window (ADR-0071)";
    after = [ "network-online.target" "netbird-mesh.service" ];
    wants = [ "network-online.target" ];
    # gawk was MISSING here until 2026-08-21 — aged()'s `awk '{print $NF}'` only
    # runs when a skew/lag actually exists, and the first genuine skew (the parked
    # forge gitlab hop) hit `awk: command not found`, read the age as infinite and
    # red a 30-minute-old skew as ">7d STALE". The untriggered-branch class: a
    # dependency used only on the sad path is invisible until the sad path is real.
    path = [ pkgs.curl pkgs.jq pkgs.gnugrep pkgs.gnused pkgs.gawk pkgs.coreutils ];
    serviceConfig = {
      Type = "oneshot";
      StateDirectory = "forge-version-watch";
    };
    script = ''
      set -uo pipefail
      state_dir="''${FVW_TEST_STATE:-$STATE_DIRECTORY}"
      now="''${FVW_TEST_NOW:-$(date +%s)}"
      tolerance=604800   # 7 days, both arms — rot clocks, not incident clocks

      # --- inputs (each unreachable/unparseable => that read is skipped, never a red) ---
      # ⚠ The unit script runs under `bash -e` (the NixOS `script =` shebang), so every
      # fallible fetch is if-guarded — the mold's shape, and not cosmetic: a bare
      # `var=$(curl -f …)` DIES with curl's code on an HTTP error instead of skipping
      # (measured 2026-08-11: a forge micro-blip returned an error page, the tick
      # exited 22, and hosts_msa2 went red off a watcher that promised skip-on-
      # unreachable — while the harness had passed, because it ran the same text
      # under plain bash without -e).
      forge_v="''${FVW_TEST_FORGE:-}"
      if [ -z "$forge_v" ]; then
        if ! forge_v=$(curl -sf -m 20 -H "PRIVATE-TOKEN: $(cat ${config.sops.secrets."cistats_forge_token".path})" \
          https://forge.manamesh.org/api/v4/version | jq -r '.version // empty' | sed 's/-ee$//') || [ -z "$forge_v" ]; then
          echo "forge unreachable — skipping this tick"
          exit 0
        fi
      fi

      pin_v="''${FVW_TEST_PIN:-}"
      if [ -z "$pin_v" ]; then
        pin_v=$(grep -om1 'gitlab/gitlab-ee:[0-9][0-9.]*' /var/lib/manamesh/repo/app/gitlab/compose.yaml 2>/dev/null | cut -d: -f2) || pin_v=""
        if [ -z "$pin_v" ]; then
          # The pin's home migrated to the pullImage recipe ([[gitlab-update-path]] MR 2b).
          pin_v=$(grep -om1 'finalImageTag = "[0-9][0-9.]*' /var/lib/manamesh/repo/app/gitlab/image.nix 2>/dev/null | grep -o '[0-9][0-9.]*$') || pin_v=""
        fi
        if [ -z "$pin_v" ]; then
          echo "msa2 pin unreadable (checkout mid-clone?) — skipping this tick"
          exit 0
        fi
      fi

      up_v="''${FVW_TEST_UP:-}"
      if [ -z "$up_v" ]; then
        up_v=$(curl -sf -m 20 "https://hub.docker.com/v2/repositories/gitlab/gitlab-ee/tags?page_size=100&name=-ee.0" \
          | jq -r '.results[].name' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+-ee\.0$' | sed 's/-ee\.0$//' | sort -V | tail -1) || up_v=""
      fi

      minor() { echo "$1" | cut -d. -f1-2; }
      # State files hold "key… epoch"; a changed key resets the clock (someone acted).
      # $1=file $2=key $3=message-if-stale — returns 0 to tolerate, 1 once stale.
      aged() {
        f="$state_dir/$1"; key="$2"
        seen=""; since=0
        # `if`, not `[ … ] && { … }` — a false &&-list at statement level trips -e.
        if [ -r "$f" ]; then since=$(awk '{print $NF}' "$f"); seen=$(sed 's/ [0-9]*$//' "$f"); fi
        if [ "$seen" != "$key" ]; then
          printf '%s %s\n' "$key" "$now" > "$f"
          echo "$3 — first seen or changed, tolerating (7d clock started)"
          return 0
        fi
        age=$(( now - since ))
        if [ "$age" -lt "$tolerance" ]; then
          echo "$3 — ''${age}s into the 7d tolerance"
          return 0
        fi
        return 1
      }

      # --- arm 1: pair skew (live forge vs deployed msa2 declaration) ---
      if [ "$(minor "$forge_v")" = "$(minor "$pin_v")" ]; then
        rm -f "$state_dir/pair"
      else
        if ! aged pair "$forge_v $pin_v" "pair skew: forge $forge_v vs msa2 pin $pin_v"; then
          echo "PAIR SKEW STALE: forge $forge_v vs msa2 gitlab pin $pin_v for >7d — half a pair bump was forgotten (ADR-0071 runbook: forgepi README)" >&2
          exit 1
        fi
        exit 0
      fi

      # --- arm 2: upstream security window (current + two previous minors) ---
      if [ -z "$up_v" ]; then
        echo "in sync at $forge_v; upstream unreadable — window arm skipped this tick"
        exit 0
      fi
      f_maj=$(echo "$forge_v" | cut -d. -f1); f_min=$(echo "$forge_v" | cut -d. -f2)
      u_maj=$(echo "$up_v" | cut -d. -f1);    u_min=$(echo "$up_v" | cut -d. -f2)
      if [ "$f_maj" = "$u_maj" ] && [ "$f_min" -ge $(( u_min - 2 )) ]; then
        rm -f "$state_dir/window"
        echo "in sync at $forge_v; inside the security window (newest $up_v)"
        exit 0
      fi
      if ! aged window "$forge_v $u_maj.$u_min" "outside the security window: forge $forge_v, newest $up_v"; then
        echo "OUT OF SECURITY WINDOW: forge $forge_v vs newest $up_v for >7d — no backports reach this version; press a session and walk the stops (forgepi README runbook)" >&2
        exit 1
      fi
      exit 0
    '';
  };

  systemd.timers.forge-version-watch = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # OnActiveSec, NOT OnBootSec — the mold's #42 lesson: the first run must never
      # land inside the very switch that starts the timer.
      OnActiveSec = "5min";
      # Versions move at press cadence; hourly is generous for a 7-day clock.
      OnUnitActiveSec = "1h";
      RandomizedDelaySec = "2min";
    };
  };
}
