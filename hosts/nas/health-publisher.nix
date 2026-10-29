# hosts/nas/health-publisher.nix — push nas host health to Gatus on the Pi (ADR-0033, Increment 3).
#
# nas is the storage host (ADR-0014): its `tank` ZFS mirror is the thing most worth watching, and
# only nas can see `zpool` state. It POSTs success|failure to Gatus's external endpoint `hosts_nas`
# over the mesh (no internet needed — hosts -> rpi5:8080). A degraded pool / high capacity / failed
# unit pushes success=false; nas fully down (no push) trips Gatus's heartbeat (dead-man's-switch).
{ config, pkgs, estate-lib, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node's stable mesh IP (no DNS record — the whisper-IP precedent); Gatus :8080
in
{
  sops.secrets."GATUS_PUSH_TOKEN".sopsFile = ../../secrets/gatus-push.yaml;

  systemd.services.health-publisher = {
    description = "Push nas host health (ZFS) to Gatus on the Pi (ADR-0033, Increment 3)";
    after = [ "network-online.target" "zfs.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils pkgs.systemd pkgs.zfs
             (import "${estate-lib}/restart-loop-check.nix" { inherit pkgs; }) ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      err=""
      # Every read keeps its status out of errexit's reach and leaves a value the check after it
      # reds on — a read that fails is said on the row, never pushed as "none" and never the end
      # of the run before the push (estate-lib's errexit-lint.py; unit-script-set-e-lint, 2026-10-08).
      health=$(zpool list -H -o health tank 2>/dev/null || echo MISSING)
      [ "$health" != "ONLINE" ] && err="''${err}tank-''${health},"
      cap=$(zpool list -H -o capacity tank 2>/dev/null | tr -dc '0-9') || cap=unread
      case "$cap" in
        "" | *[!0-9]*) [ "$health" = MISSING ] || err="''${err}tank-capacity-unread," ;;
        *) if [ "$cap" -ge 85 ]; then err="''${err}tank-''${cap}pct,"; fi ;;
      esac
      nf=$(systemctl list-units --state=failed --no-legend --plain --no-pager | wc -l) || nf=unread
      case "$nf" in
        0) ;;
        "" | *[!0-9]*) err="''${err}failed-units-unread," ;;
        *) err="''${err}''${nf}-failed-units," ;;
      esac
      # A unit systemd keeps restarting is never failed (estate-lib's restart-loop-check.nix, ADR-0096).
      rl=$(restart-loop-check) || rl="restarts-unread,"
      err="''${err}''${rl}"
      if [ -z "$err" ]; then ok=true; else ok=false; fi
      curl -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
        "http://${pi}:8080/api/v1/endpoints/hosts_nas/external?success=''${ok}&error=''${err}" \
        >/dev/null 2>&1 || true
    '';
  };

  systemd.timers.health-publisher = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnActiveSec = "3min";
      OnUnitActiveSec = "5min";
      RandomizedDelaySec = "20s";
    };
  };
}
