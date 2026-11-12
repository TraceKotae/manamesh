# modules/gear-doors.nix — the look at the network gear's own doors from this box's network (LAN #21,
# ADR-0004 #7). Every 30 min the probe (./gear-doors/probe.sh) asks the router, the switch, the
# controller and the access point on each door it knows, from the network this box's default route
# is on, and writes what answered — no verdict: msa2's `lan-gear-doors` reads every box's look and
# holds it to control/lan/doors.nix (hosts/msa2/lan-gear-doors.nix).
#
# A box here looks only if doors.nix names it as a lookout, and whether it asks the switch's own
# address (.2) is that file's word for its network — resolved once, at eval. The boxes in repos of
# their own that look — probepi, buildpi until 2026-11-12, wallbee since — carry the probe byte for byte.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.gearDoors;
  doors = import ../control/lan/doors.nix;
  host = config.networking.hostName;
  nets = lib.attrNames (lib.filterAttrs (_: box: box == host) doors.lookouts);
  switchLeg = nets != [ ] && lib.elem (lib.head nets) doors.switchLegs;
in
{
  options.manamesh.gearDoors = {
    enable = lib.mkEnableOption "the 30-minute look at the network gear's doors from this box's network";
    output = lib.mkOption {
      type = lib.types.str;
      description = ''
        Where the look is written, whole and then renamed into place — on the road msa2 already
        reads this box by. The directory must exist; the box's own config says how.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [{
      assertion = lib.length nets == 1;
      message = "gear-doors: ${host} looks, so control/lan/doors.nix must name it as the lookout of exactly one network";
    }];

    systemd.services.gear-doors = {
      description = "Look at the network gear's doors from this box's network (LAN #21)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.bash pkgs.coreutils pkgs.gawk pkgs.iproute2 pkgs.iputils pkgs.jq ];
      serviceConfig = {
        Type = "oneshot";
        # Every door asked at once, each given 3 s: a look takes a few seconds.
        TimeoutStartSec = "2min";
        ExecStart = "${pkgs.bash}/bin/bash ${./gear-doors/probe.sh} ${cfg.output} ${if switchLeg then "1" else "0"}";
      };
    };

    systemd.timers.gear-doors = {
      description = "Look at the network gear's doors every 30 min";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        # OnActiveSec, not OnBootSec: never into a switch's own window (the lan-accept lesson).
        OnActiveSec = "4min";
        OnUnitActiveSec = "30min";
        RandomizedDelaySec = "2min";
        AccuracySec = "1min";
      };
    };
  };
}
