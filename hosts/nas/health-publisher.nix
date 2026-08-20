# hosts/nas/health-publisher.nix — push nas host health to Gatus on the Pi (ADR-0033, Increment 3).
#
# nas is the storage host (ADR-0014): its `tank` ZFS mirror is the thing most worth watching, and
# only nas can see `zpool` state. It POSTs success|failure to Gatus's external endpoint `hosts_nas`
# over the mesh (no internet needed — hosts -> rpi5:8080). A degraded pool / high capacity / failed
# unit pushes success=false; nas fully down (no push) trips Gatus's heartbeat (dead-man's-switch).
{ config, pkgs, ... }:
let
  pi = "100.94.182.150"; # rpi5 control node's stable mesh IP (no DNS record — the whisper-IP precedent); Gatus :8080
in
{
  sops.secrets."GATUS_PUSH_TOKEN".sopsFile = ../../secrets/gatus-push.yaml;

  systemd.services.health-publisher = {
    description = "Push nas host health (ZFS) to Gatus on the Pi (ADR-0033, Increment 3)";
    after = [ "network-online.target" "zfs.target" ];
    wants = [ "network-online.target" ];
    path = [ pkgs.curl pkgs.coreutils pkgs.systemd pkgs.zfs ];
    serviceConfig.Type = "oneshot";
    script = ''
      set -uo pipefail
      tok="$(cat ${config.sops.secrets.GATUS_PUSH_TOKEN.path})"
      err=""
      health=$(zpool list -H -o health tank 2>/dev/null || echo MISSING)
      [ "$health" != "ONLINE" ] && err="''${err}tank-''${health},"
      cap=$(zpool list -H -o capacity tank 2>/dev/null | tr -dc '0-9')
      [ "''${cap:-0}" -ge 85 ] && err="''${err}tank-''${cap}pct,"
      nf=$(systemctl list-units --state=failed --no-legend --plain --no-pager | wc -l)
      [ "''${nf:-0}" -gt 0 ] && err="''${err}''${nf}-failed-units,"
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
