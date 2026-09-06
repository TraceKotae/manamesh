# hosts/msa2/hub-demand.nix — collect only what someone is actually looking at.
#
# Every hub collector used to run forever: hoststats every 30 s, kestra and ci every
# minute, omada every two, agenda every five — all night, whether or not a browser
# existed anywhere on the mesh. Daniel, 2026-08-02: "ideally we only emit pings while
# the homescreen is active… the same is true for the other stats."
#
# ⭐⭐ THE MECHANISM IS THE PAGE'S OWN POLL. No beacon, no endpoint, no daemon: the hub
# container's nginx writes a one-byte line to `<feed>.log` in this directory on every
# `/api/*` request, and the FILE'S MTIME is the signal. Data leaves the host through a
# bind mount; demand arrives through one. The container gains exactly one writable
# mount, holding bytes nothing ever parses.
#
# Each collector then carries an `ExecCondition` — chosen over ExecStartPre precisely
# because systemd records a failed ExecCondition as a clean SKIP rather than a failure,
# so a gated-off collector never lands in `systemctl --failed` and never pages the
# health publisher.
#
# ⚠ WHAT MAKES THE WALL STOP ASKING: nothing on the page — the plug. A blanked kiosk
# goes on polling (wlopm does not set `document.hidden`), so app.js carried a quiet
# window until 2026-08-22; it went with wallpi's night blanking, because the wall is a
# 24/7 live panel that Daniel powers off when he wants it dark. An unpowered box makes
# no requests, so these mtimes age out on their own and every collector idles. A wall
# left on overnight collects all night: a bill, not a fault.
#
# ⚠ AND: demand can come from a MACHINE. The speedtest quiet gate reads the Omada
# snapshot at 06:12 UTC with nobody awake; `hub-demand poke omada` is how it says so.
# Without that it would read a stale file, silently conclude the line was quiet, and
# poison the WAN baseline it exists to produce — the exact silent-degradation shape
# this estate keeps getting bitten by.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.hubDemand;

  hub-demand = pkgs.runCommand "hub-demand"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./hub-demand}/hub_demand.py $out/bin/hub-demand
      wrapProgram $out/bin/hub-demand --prefix PATH : ${lib.makeBinPath [ pkgs.python3 ]}
    '';
in
{
  options.manamesh.hubDemand = {
    enable = lib.mkEnableOption "demand-gating for the hub's collectors";

    directory = lib.mkOption {
      type = lib.types.str;
      default = "/var/lib/hub-demand";
      description = ''
        Where the hub container's nginx records who asked for what. Bind-mounted into
        that container READ-WRITE (app/hub/container.nix) — its only writable mount.
      '';
    };

    package = lib.mkOption {
      type = lib.types.package;
      default = hub-demand;
      internal = true;
      description = "The gate itself, so collector modules can reference one build.";
    };

    # Every gate in one place, because the numbers only make sense against each other:
    # each TTL is about three times the cadence at which the PAGE asks for that feed,
    # so one dropped request (the wall's wifi wobbles under load) can never read as
    # "nobody is looking".
    ttl = lib.mkOption {
      type = lib.types.attrsOf lib.types.int;
      default = { host = 45; omada = 120; agenda = 180; board = 180; };
      description = "Seconds since a feed was last requested before its collector idles.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];

    # ⭐ Owned by the CONTAINER's nginx uid, on both sides of the bind. The pod era ran
    # this dir 0755 root:root because the vendor image's nginx master was uid 0; the
    # lane-1 nginx (app/hub/container.nix, 2026-08-30) runs master, `-t` AND reload as
    # `nginx` — uid 60, static in nixpkgs (ids.nix; the tls.nix group precedent) — and a
    # bind mount carries raw numbers, so the dir and every log it must open are owned 60
    # here. The three logs are PRE-CREATED (one `f` per declared feed) so a root-side
    # creator — `hub-demand poke` on a fresh box — can never hand nginx a root-owned file
    # it fails to open at the next start (`nginx: [emerg]`, the whole container red); the
    # `Z` line fixed the pod era's root-owned files once and keeps sweeping strays.
    # Root-side readers and writers (the collectors' mtime reads, poke's utime, the
    # truncate) bypass DAC and never cared. If the inner web server's uid ever moves,
    # THIS is the block that breaks — and the symptom is nginx refusing to start, not the
    # pod era's silent idle.
    systemd.tmpfiles.rules =
      let nginxUid = toString config.ids.uids.nginx;
      in [
        "d ${cfg.directory} 0755 ${nginxUid} ${nginxUid} -"
        "Z ${cfg.directory} - ${nginxUid} ${nginxUid} -"
      ] ++ map (feed: "f ${cfg.directory}/${feed}.log 0644 ${nginxUid} ${nginxUid} -")
        (lib.attrNames cfg.ttl);
  };
}
