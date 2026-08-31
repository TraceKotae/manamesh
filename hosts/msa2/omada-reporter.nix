{ config, pkgs, ... }:
# hosts/msa2/omada-reporter.nix — the omada snapshot's verdict, pushed to Gatus
# (the ADR-0033 host-push pattern; the nixcache-reporter mold — a REPORTER for an
# on-demand producer, [[omada-wan-failure-signal]]).
#
# What it asserts — the STICKY LAST OUTCOME. The collector is demand-gated
# (hub-demand): it runs only while somebody watches the wall, and it exits 0 even
# when degraded, on purpose. The snapshot's `degraded` list is therefore the only
# durable verdict — and this pushes success=false NAMING it until a later run clears
# it. The incident this exists for: 2026-08-31, the gateway self-upgraded its
# firmware at ~04:05 and renumbered the SNMP table — 12 h of blank WAN dials with
# every unit green. Renumbering now self-heals ([[omada-wan-ifindex-by-name]]); what
# still reds here is what stays loud by design: SNMP dead, the WAN interface name
# gone (gateway replaced), the snapshot missing or unreadable.
#
# Deliberately NOT asserted: staleness. A demand-gated collector has no cadence to
# be late against (the summonable-probe rule), and stale-while-watched is the wall's
# own age chip — visible to exactly the person it concerns. The row's 2h Gatus
# heartbeat watches THIS reporter's 30m cadence: that pair alarms on msa2/reporter
# death, never on collector cadence.
#
# ⚠ A Gatus PULL of /api/omada is forbidden by design, not merely unchosen: every
# GET there feeds the demand contract (app/hub/container.nix — "Gatus probes `/`,
# never /api/*"), so a puller would keep the OC200 polled around the clock.
let
  pi = "100.94.182.150"; # rpi5 control node (Gatus :8080 on wt0); no DNS record -> by IP
  snap = "/var/lib/omada-stats/latest.json";
in
{
  systemd.services.omada-reporter = {
    description = "Push the omada snapshot's degraded verdict to Gatus (ADR-0033)";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.jq pkgs.coreutils ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"

      # Sentinel-guarded reads (NixOS prepends set -e; a bare failing $() aborts one
      # line before the guard written for it). "<unread>" is a VERDICT, not a skip:
      # a missing or unparseable snapshot is itself a fault of the subject.
      deg=$(jq -r '(.degraded // []) | join("; ")' ${snap} 2>/dev/null) || deg="<unread>"
      wan=$(jq -r 'if .wan == null then "null" else "ok" end' ${snap} 2>/dev/null) || wan="<unread>"

      ok=true err=""
      if [ "$deg" = "<unread>" ] || [ "$wan" = "<unread>" ]; then
        ok=false err="snapshot missing or unreadable at ${snap}"
      elif [ -n "$deg" ]; then
        ok=false err="$deg"
      elif [ "$wan" = "null" ]; then
        # By construction wan:null always carries a degraded note; if that pairing
        # ever breaks, say so rather than staying green over a blank dial.
        ok=false err="wan is null with an empty degraded list"
      fi

      err_enc=$(jq -rn --arg e "''${err:0:300}" '$e|@uri') || err_enc=""
      # Best-effort: a failed push (Pi unreachable) is caught by the row's heartbeat,
      # so swallow curl errors and NEVER fail this unit — a failed reporter would
      # otherwise red host-health's failed-units count: an alarm about the alarm.
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/services_omada-stats/external?success=$ok&error=$err_enc" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.omada-reporter = {
    description = "omada snapshot verdict cadence (ADR-0033)";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      # :18/:48, round the clock — off the :00/5 deploy herd and nixcache's :12/:42.
      # The cadence is the REPORTER's, not the collector's: "the last demanded run
      # left the WAN reading broken and nobody has fixed it" is something the night
      # should still be able to say.
      OnCalendar = "*:18/30";
      Persistent = true;
      RandomizedDelaySec = "20s";
    };
  };
}
