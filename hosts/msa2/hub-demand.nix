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
# ⚠ BUT A SKIP IS ANY EXIT FROM 1 TO 254, so the gate skips with 1 and answers what it
# cannot answer — a bad feed name, a refused argument, a log it cannot read, a crash —
# with 255, the one exit that fails the unit (hub_demand.py, `CANNOT_ANSWER`): a gate that
# breaks fails its collector, where it used to rest it for good with nothing failed
# ([[hub-demand-error-reads-as-skip]]). A misspelt feed is no error to the gate — its log
# is simply not there, which reads as nobody asking — so the build refuses it (below).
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

    # ⭐ A path unit on a demand log starts its collector at EVERY fetch of its page, and a
    # start the gate turns away still counts against systemd's start limit — whose default,
    # 5 in 10 s, fails the collector at the sixth fetch AND the path unit with it, which then
    # watches nothing until the next switch: the page refreshes on its timer alone, and
    # hosts_msa2 is red ([[hub-demand-start-limit]]; fired in a lab on systemd 260.5, the
    # version msa2 runs, never seen live). 60 in 60 s is out of reach of a page's fetches and still fails a page
    # stuck re-fetching in a loop within the minute, loudly — the numbers the obsidianai
    # gateway's reload took for the same fault (obsidianai-doors.nix; Daniel, 2026-11-23).
    collectorStartLimit = lib.mkOption {
      type = lib.types.attrsOf lib.types.int;
      default = { StartLimitIntervalSec = 60; StartLimitBurst = 60; };
      readOnly = true;
      internal = true;
      description = "The unitConfig of every service a path unit on a demand log starts.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];

    # The class, not the instance: every service a path unit on a demand log starts carries
    # collectorStartLimit, or msa2's build stops here — a collector added later cannot take
    # systemd's 5 in 10 s by leaving the line out.
    assertions =
      let
        watched = p: lib.concatMap (k: lib.toList (p.pathConfig.${k} or [ ])) [ "PathModified" "PathChanged" ];
        onDemand = lib.filterAttrs (_: p: lib.any (lib.hasPrefix "${cfg.directory}/") (watched p)) config.systemd.paths;
        started = name: p: lib.removeSuffix ".service" (p.pathConfig.Unit or "${name}.service");
        # A unit's ExecCondition as one string, read here and nowhere else, so its store paths'
        # context is dropped.
        condition = s: builtins.unsafeDiscardStringContext (toString (s.serviceConfig.ExecCondition or ""));
        gated = lib.filterAttrs (_: s: lib.hasInfix "/bin/hub-demand " (condition s)) config.systemd.services;
        feedOf = s:
          let m = builtins.match ".*/bin/hub-demand (.* )?due ([^ ]+).*" (condition s);
          in if m == null then null else lib.elemAt m 1;
      in
      lib.mapAttrsToList
        (name: p:
          let svc = started name p; in {
            assertion = lib.all
              (k: (config.systemd.services.${svc}.unitConfig.${k} or null) == cfg.collectorStartLimit.${k})
              (lib.attrNames cfg.collectorStartLimit);
            message = "hub-demand: ${name}.path watches a demand log, so ${svc}.service starts at every fetch of its page and needs `unitConfig = config.manamesh.hubDemand.collectorStartLimit;` — systemd's default of 5 starts in 10 s fails it, and the path unit with it, at the sixth fetch (hosts/msa2/hub-demand.nix).";
          })
        onDemand
      # The class again: every gate asks for a feed declared here, whose log tmpfiles makes at boot
      # (below). One not declared has no log, which the gate reads as nobody asking — a misspelt
      # feed would rest its collector forever with nothing failed ([[hub-demand-error-reads-as-skip]]).
      ++ lib.mapAttrsToList
        (name: s:
          let feed = feedOf s; in {
            assertion = feed != null && lib.hasAttr feed cfg.ttl;
            message =
              if feed == null
              then "hub-demand: ${name}.service's ExecCondition runs the gate but not as `due <feed>` — a collector's condition is the gate's `due` (hosts/msa2/hub-demand.nix)."
              else "hub-demand: ${name}.service's ExecCondition asks for the feed `${feed}`, which manamesh.hubDemand.ttl does not declare — no log is made for it at boot, so its gate would read nobody asking, forever; declare it there with the TTL its page needs (hosts/msa2/hub-demand.nix).";
          })
        gated;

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
    # truncate) bypass DAC and never cared — and since this folder is the container's to
    # write in, none of them follows a link in a log's place (hub_demand.py's `open_log`,
    # [[hub-demand-root-follows-links]]); tmpfiles' f, z and Z lines follow none either
    # (tmpfiles.d(5)). If the inner web server's uid ever moves,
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
