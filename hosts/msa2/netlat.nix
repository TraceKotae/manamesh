# hosts/msa2/netlat.nix — round-trip time + jitter for the hub's third internet dial.
#
# The WAN dials say how much of the line is in use. They cannot say why everything feels
# laggy, because a saturated line and a responsive one show the same Mbit/s. This is the
# missing half: latency measured from msa2, rendered beside the throughput rings so that
# when the line chokes the WAN ring fills AND this one reddens — cause next to effect.
# That is bufferbloat, and it is the most useful single number the panel can gain.
#
# ⭐⭐ PACING IS DELIBERATE (Daniel, 2026-08-03: "only ping every couple of seconds, not
# at near realtime (500ms)"). Ten echoes two seconds apart is a 20 s sample per minute —
# gentler than `ping`'s own default of one per second — and plenty for a stable median
# and an honest IPDV.
#
# ⭐⭐ And it is DEMAND-GATED on the `host` feed, which is what the home screen polls: no
# home screen, no packets at all. The trade is stated in netlat.py — this cannot tell you
# whether the line was bad at 3 a.m. It is a now instrument; overnight history is Gatus's
# job, not the wall's.
#
# Relayed into /api/host by hoststats (the kestra-stats/ci-stats mold) rather than earning
# a route: eight numbers belong beside the vitals at the same 10 s cadence, and the pod's
# /api allowlist stays at four.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.netlat;
  demand = config.manamesh.hubDemand;

  netlat = pkgs.runCommand "netlat"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./netlat}/netlat.py $out/bin/netlat
      wrapProgram $out/bin/netlat --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';
in
{
  options.manamesh.netlat = {
    enable = lib.mkEnableOption "WAN latency + jitter export (hub internet dial)";

    anchor = lib.mkOption {
      type = lib.types.str;
      default = "1.1.1.1";
      description = ''
        The internet target. Anycast and always up, so a bad reading means the line and
        not the destination. Daniel's pick 2026-08-02 (the alternatives considered were
        9.9.9.9 and the ISP's own first hop).
      '';
    };

    count = lib.mkOption {
      type = lib.types.int;
      default = 10;
      description = "Echoes per sample. Ten gives a stable median and a real IPDV.";
    };

    spacing = lib.mkOption {
      type = lib.types.str;
      default = "2";
      description = ''
        Seconds between echoes. Two, on purpose: a wall panel is not a monitoring probe,
        and sub-second pinging would put a packet on the wire every half second forever
        for a number nobody reads that fast.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ netlat ];

    systemd.services.netlat = {
      description = "Sample WAN latency + jitter (hub internet dial)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "netlat";
        # ~22 s for a 10x2s sample, plus headroom for a fully lossy window where every
        # echo waits out its timeout.
        TimeoutStartSec = "90s";
        # No home screen, no packets. `host` is the home screen's feed.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due host --demand-ttl ${toString demand.ttl.host}";
        ExecStart = "${netlat}/bin/netlat --anchor ${cfg.anchor} --count ${toString cfg.count} --spacing ${cfg.spacing} --output /var/lib/netlat/latest.json --history /var/lib/netlat/history.json";
        # ⭐ Raw ICMP sockets need CAP_NET_RAW. Granted ambiently rather than by running
        # as root: this is the ONLY privilege it holds, and everything else is locked
        # off below. (The alternative — widening net.ipv4.ping_group_range — would have
        # handed the capability to every process on the box instead of this one.)
        AmbientCapabilities = [ "CAP_NET_RAW" ];
        CapabilityBoundingSet = [ "CAP_NET_RAW" ];
        DynamicUser = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateDevices = true;
        NoNewPrivileges = true;
        RestrictAddressFamilies = [ "AF_INET" "AF_INET6" "AF_NETLINK" ];
        SystemCallFilter = [ "@system-service" ];
      };
    };

    systemd.timers.netlat = {
      description = "Periodic WAN latency sample";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "4min";
        # OnUnitInactiveSec because runs are SKIPPED when nobody is looking — an
        # OnUnitActiveSec timer would re-fire in a loop (see hoststats.nix). 40 s plus
        # the ~22 s sample is roughly a one-minute beat.
        OnUnitInactiveSec = "40s";
        AccuracySec = "5s";
      };
    };
  };
}
