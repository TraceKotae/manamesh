{ config, lib, pkgs, ... }:
# hosts/msa2/board-stats.nix — manamesh's own task board, for the hub's board page.
#
# The agenda-stats mold with one thing removed and one added. Removed: everything
# secret-shaped. This collector reads LOCAL FILES — the deploy checkout every host
# already keeps (modules/deploy-pull.nix) — so there is no sops template, no token, no
# `network-online` ordering and no forge dependency. The wall shows the board the
# estate is RUNNING, which lags `main` by the fast-forward gap; the page's source line
# says so rather than implying it is current.
#
# Added: `git`, declared in the wrapper's PATH beside python. The collector shells out
# for the checkout's sha and commit date, and a tool that inherits such a binary from
# whoever happened to call it is how prefetch-yarn-deps bit the press — it worked in
# every dev shell and failed in the unit. If git ever goes missing the collector says
# so in `source.error` and still publishes the board.
#
# ⭐ Two payloads, one feed. /api/board is the board (1.9 MB on 2026-12-03, written at
# every read); /api/board/closed is the chronicle of every closed task (9.1 MB, 814 tasks
# that day, written only when a closed task changes, fetched only when a [[wiki-link]]
# reaches one — [[board-chronicle-rewritten-every-run]]). One demand log, one TTL, one
# collector — the reader's lazy fetch pokes the same file the board's poll does, so
# opening a link can never find the feed switched off.
let
  cfg = config.manamesh.boardStats;
  demand = config.manamesh.hubDemand;

  src = ./board-stats;

  board-stats = pkgs.runCommand "board-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/board_stats.py $out/bin/board-stats
      wrapProgram $out/bin/board-stats \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.git ]}
    '';
in
{
  options.manamesh.boardStats = {
    enable = lib.mkEnableOption "The task board, as JSON for the hub's board page";

    repo = lib.mkOption {
      type = lib.types.str;
      default = "${config.manamesh.deployPull.workDir}/repo";
      description = ''
        The checkout to read. Derived from deployPull rather than written out, so the
        two cannot drift: this is the same tree the host converges from, and reading
        any other one would put a board on the wall that no host is running.

        ⭐ Its BRANCH comes from the same place, and for a sharper reason: deploy-pull
        pins the tree with `checkout --force --detach`, so the checkout is on no branch
        at all and `git rev-parse --abbrev-ref HEAD` answers the literal string "HEAD".
        The first live render said `HEAD 00744ec` on the one line whose job is naming
        where the board came from. The collector takes the name from here and VERIFIES
        it against `origin/<branch>` before printing it.
      '';
    };

    intervalSeconds = lib.mkOption {
      type = lib.types.int;
      default = 300;
      description = ''
        How often to re-read the board while its page is open. Seconds rather than a
        systemd duration string because the demand gate needs the same number (see
        agenda-stats.nix): the page re-polls every 60 s and each poll pokes the path
        unit, so without a matching `--min-interval` this feed would rebuild five
        times more often than it wants to.

        Five minutes is how old the board grows while nothing lands. A landing does not
        wait for it: deploy-pull moves the checkout within seconds of the forge's poke, and
        the gate's `--source` (below) reads the board again at the first fetch after that.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ board-stats ];

    systemd.services.board-stats = {
      description = "Refresh the task board snapshot (hub board page)";
      # The path unit below starts this at every fetch of the page, the gate's skips included;
      # the start limit sized for that is the gate's (hub-demand.nix, which holds every demand
      # collector to it).
      unitConfig = demand.collectorStartLimit;
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "board-stats";
        # Local files only — no API to wait on. Generous anyway: the chronicle reads
        # every closed task's file, 814 of them on 2026-12-03, and a cold page cache is
        # the slow case.
        TimeoutStartSec = "120s";
        # ExecCondition, never ExecStartPre: systemd records a failed condition as a
        # clean SKIP, so a board nobody is looking at never appears in
        # `systemctl --failed` (agenda-stats.nix carries the same note).
        #
        # ⭐ `--source` is the checkout's HEAD, which deploy-pull rewrites only when a landing
        # reaches this host (measured 2026-11-24: written at the checkout, and left alone by a
        # tick that moved nothing). A board read before it moved is out of date however young
        # it is, so the first fetch after a landing reads it again — a tap shows the landing
        # seconds later — while the minimum interval still spares the re-reads when nothing has
        # moved ([[board-fresh-on-open]], Daniel's call). Before it, a tap within 280 s of the
        # last read showed that read, whatever had landed since.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due board --demand-ttl ${toString demand.ttl.board} --output /var/lib/board-stats/latest.json --min-interval ${toString (cfg.intervalSeconds - 20)} --source ${cfg.repo}/.git/HEAD";
        ExecStart = "${board-stats}/bin/board-stats --repo ${cfg.repo} --branch ${config.manamesh.deployPull.branch} --output /var/lib/board-stats/latest.json";
      };
    };

    # ⭐⭐ PathModified, NOT PathChanged. PathChanged waits for IN_CLOSE_WRITE and nginx
    # NEVER closes its log file — the unit would simply never fire, and the board page
    # would look permanently stale with nothing anywhere reporting a fault.
    systemd.paths.board-stats = {
      description = "Read the board the moment its page asks for it";
      wantedBy = [ "paths.target" ];
      pathConfig = {
        PathModified = "${demand.directory}/board.log";
        Unit = "board-stats.service";
      };
    };

    # The path unit is the responsiveness; this is the cadence AND the backstop for a
    # lost inotify watch. Gated by the same condition, so a closed page costs nothing.
    systemd.timers.board-stats = {
      description = "Periodic task board snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "3min";
        # OnUnitInactiveSec: a skipped run never enters `active` (see hoststats.nix).
        OnUnitInactiveSec = "${toString cfg.intervalSeconds}s";
        AccuracySec = "20s";
      };
    };
  };
}
