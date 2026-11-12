# hosts/msa2/lan-gear-doors.nix — the doors watch on the network gear (LAN #21, ADR-0004 #7): msa2
# looks at the gear from 28 like every lookout (modules/gear-doors.nix), and once an hour reads every
# lookout's look, looks at the router's WAN-side addresses itself, and holds all of it to
# control/lan/doors.nix — paging Daniel on ntfy where a door differs, never through a Gatus row: the
# gear must gain no say over updates. How it reads and what it cannot see: ./lan-gear-doors's header
# and docs/runbook-omada-stats.md, "The doors watch".
#
# THE ROADS, one per lookout doors.nix names — each the road msa2 already reads that box by: its own
# file here, nas's on the tank msa2 mounts (beside nas-filter.json), kopia's from its hubstats server,
# wallbee's from its lan-facts server beside its filter.json, and the Pis' inside their pihealth facts
# as hoststats last fetched them (no second fetch, no second address list — lan-accept-reporter.nix's
# roads and addresses, for a second document).
{ config, lib, pkgs, ... }:
let
  doors = import ../../control/lan/doors.nix;
  doorsJson = pkgs.writeText "lan-gear-doors.json" (builtins.toJSON doors);
  # kopia's address as the backup client already declares it, never typed a second time
  kopia = builtins.head (builtins.match "[a-z]+://([^:/]+).*" config.manamesh.kopiaClient.serverAddress);
  piCache = "/var/lib/hoststats/pihealth-cache.json";
  own = "/var/lib/gear-doors/latest.json";
  # wallbee's mesh address as lan-accept-reporter.nix already reads the box at, never typed a second time
  wallbee = config.manamesh.lanAcceptReporter.meshAddress.wallbee;

  roads = {
    msa2 = "local:${own}";
    nas = "file:/tank/.hubstats/nas-gear-doors.json";
    kopia = "url:http://${kopia}:8731/gear-doors.json";
    probepi = "pihealth:${piCache}";
    # 36's lookout since 2026-11-12, with the plugs' route — buildpi's until then ([[plugs-on-wallbee]])
    wallbee = "url:http://${wallbee}:8733/gear-doors.json";
  };
  lookouts = lib.unique (lib.attrValues doors.lookouts);

  lan-gear-doors = pkgs.runCommand "lan-gear-doors"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./lan-gear-doors}/lan_gear_doors.py $out/bin/lan-gear-doors
      # net-snmp for the WAN-side addresses, ping for their control, cat for the tank's file
      wrapProgram $out/bin/lan-gear-doors \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.net-snmp pkgs.iputils pkgs.coreutils ]}
    '';

  args = lib.concatStringsSep " " (
    [ "--doors ${doorsJson}" ]
    ++ map (box: "--box ${box}=${roads.${box}}") lookouts
    ++ [
      "--env-file ${config.sops.templates."omada-stats.env".path}"
      "--state /var/lib/lan-gear-doors/state.json"
      "--ntfy https://ntfy.manamesh.org/manamesh-alerts"
    ]
  );
in
{
  # The arguments as rendered, for checks.lan-gear-doors-tests: every lookout read by its road.
  options.manamesh.lanGearDoors.args = lib.mkOption {
    type = lib.types.str;
    readOnly = true;
    internal = true;
    description = "lan-gear-doors' arguments as its unit runs them.";
  };

  config = {
    manamesh.lanGearDoors.args = args;
    # for a check by hand and the runbook's drill (docs/runbook-omada-stats.md, "The doors watch")
    environment.systemPackages = [ lan-gear-doors ];

    assertions = [
      {
        assertion = lib.all (box: lib.hasAttr box roads) lookouts;
        message = "lan-gear-doors: every lookout control/lan/doors.nix names needs a road here (hosts/msa2/lan-gear-doors.nix)";
      }
      {
        # The WAN-side addresses are learned over omada-stats' SNMP credential, from its env file.
        assertion = config.manamesh.omadaStats.enable;
        message = "lan-gear-doors reads the router's SNMP through omada-stats' env file — enable manamesh.omadaStats";
      }
    ];

    # msa2 looks from 28 like every lookout.
    manamesh.gearDoors = {
      enable = true;
      output = own;
    };
    systemd.services.gear-doors.serviceConfig.StateDirectory = "gear-doors";

    systemd.services.lan-gear-doors = {
      description = "Hold every look at the network gear's doors to control/lan/doors.nix (LAN #21)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "lan-gear-doors";
        StateDirectoryMode = "0700";
        # Six reads of at most 5 s and the WAN's SNMP walk and looks: well under a minute.
        TimeoutStartSec = "3min";
        ExecStart = "${lan-gear-doors}/bin/lan-gear-doors ${args}";
      };
    };

    systemd.timers.lan-gear-doors = {
      description = "Hourly doors watch on the network gear";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        # Hourly, the stranger check's pace (Daniel, 2026-10-23: *"4. ok"*): a door that opens is
        # paged within a look and a check — about 1½ h at worst. :27 is off the :00/5 deploy herd,
        # nixcache's :12/:42, omada-reporter's :18/:48 and the stranger check's :33.
        OnCalendar = "*-*-* *:27:00";
        Persistent = true;
        RandomizedDelaySec = "60s";
      };
    };
  };
}
