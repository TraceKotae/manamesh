# hosts/msa2/hoststats.nix — msa2 vitals + job board as JSON (hub dashboard card).
#
# The omada-stats sibling: a ~5 s timer refreshes /var/lib/hoststats/latest.json
# (schema hoststats/v11), and the hub pod bind-mounts the directory read-only —
# the file IS the contract (no mesh hop, no bearer, nothing listening). Carries
# NO secrets by construction: host vitals, unit states, the collector relays.
# The fast beat is safe because the file is TWO LANES (hoststats.py): each tick
# reads /proc and relays sibling files; the expensive probes (disk, tank, nas,
# kopia, backup stamps) refresh on their own 60 s TTL inside the script and are
# carried in between — so the tick costs ~1.3 s, most of it the 1 s cpu window.
#
# ⭐ The /tank probe runs as a killed-after-2s child, never statvfs in-process —
# a frozen hard-NFS mount would D-state the collector (see hoststats.py).
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.hostStats;
  demand = config.manamesh.hubDemand;

  src = ./hoststats;

  # The backup job table is the single source of truth (modules/backup-jobs.nix); bake
  # the list at eval — the backup-reporter idiom — so the stamps this collector reports
  # can never drift from the units backups.nix actually generates.
  backupJobs = lib.concatStringsSep " " (lib.attrNames config.manamesh.backups.jobs);

  # The card queue's directory, from the card's one declaration (modules/gpu.nix `queueDir`)
  # — a name that lives in the nix and in the collector is resolved here, once, never spelled
  # twice. Empty on a host with no card, which the collector reports as no queue at all.
  gpuQueueDir = lib.optionalString (config.manamesh.gpu.dgpu != null) config.manamesh.gpu.dgpu.queueDir;

  # The rebuilt press's entry on the feed, from the press's one declaration (press.nix
  # `feedFile`) on the same terms: resolved here, spelled nowhere in the collector. Empty
  # on a host with no press, which the collector reports as no entry at all.
  pressFeed = lib.optionalString config.manamesh.press.enable config.manamesh.press.feedFile;

  # The units that start hoststats when they end — none, by the assertion below.
  chainers = lib.attrNames (lib.filterAttrs
    (_: s: lib.elem "hoststats.service" (s.onSuccess ++ s.onFailure
      ++ lib.toList (s.unitConfig.OnSuccess or [ ]) ++ lib.toList (s.unitConfig.OnFailure or [ ])))
    config.systemd.services);

  # No checkPhase here on purpose: this suite is gated by `checks.hub-collector-tests`
  # in flake.nix, with five other collectors', and running it a second time on every
  # msa2 build buys nothing. (Claimed ungated on 2026-08-28 after grepping only `ci/`
  # for unittest — the estate keeps its Python suites in the flake's `checks`, and the
  # gate proved it by running them twice.)
  hoststats = pkgs.runCommand "hoststats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/hoststats.py $out/bin/hoststats
      wrapProgram $out/bin/hoststats \
        --set MANAMESH_BACKUP_JOBS "${backupJobs}" \
        --set MANAMESH_GPU_QUEUE_DIR "${gpuQueueDir}" \
        --set MANAMESH_PRESS_FEED "${pressFeed}" \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.docker pkgs.systemd pkgs.coreutils ]}
    '';
in
{
  options.manamesh.hostStats = {
    enable = lib.mkEnableOption "host vitals + job-board export (hub dashboard card)";
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ hoststats ];

    # Its timer is its only trigger. Until 2026-11-26 ci-stats, bambu-stats and statuspage-stats
    # also started it with OnSuccess=, so their fresh payload reached /api/host at once; systemd
    # then warned on every run — it cannot tell which of several sources to hand the unit — and a
    # burst of starts tripped its start limit, which paged ([[hoststats-start-limit-pages]]). Its
    # next tick, about every 5 s while the hub is open, folds a fresh payload in.
    assertions = [{
      assertion = chainers == [ ];
      message = "hoststats.service is started by its timer alone (hosts/msa2/hoststats.nix), but the "
        + "OnSuccess= or OnFailure= of ${lib.concatStringsSep ", " chainers} starts it too.";
    }];

    systemd.services.hoststats = {
      description = "Refresh the msa2 vitals/job-board snapshot (hub dashboard card)";
      after = [ "docker.service" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "hoststats";
        # A fast tick is ~1.3 s (the 1 s cpu window dominates; the docker-stats
        # sample retired with the containers section). A heavy tick adds the
        # probe timeouts: the tank frozen, the kopia box asleep AND every Pi dark was
        # ~15 s with four Pis, and each Pi since adds its 2 s pihealth fetch (they join
        # the kopia one from [[pi-kernel-lag-visibility]]) — the 45 s ceiling still clears that.
        # MEASURED 2026-08-25 over 2595 ticks of one boot, a window that INCLUDES
        # hours with every Pi unreachable: median 1.27 s, p95 1.41 s, max 9.3 s.
        TimeoutStartSec = "45s";
        # Nobody looking at /api/host ⇒ the fast lane rests — but never fully:
        # `--stale-floor 120` runs the collector regardless of demand once the payload
        # is 2 min old. The original reader that forced this was the update train's
        # landing evidence (retired 2026-08-18, ADR-0073; caught live 2026-08-12 —
        # the moment the wall stopped polling, the fleet evidence froze and an
        # unattended landing would have parked unknown). The floor STAYS: the one-press
        # update job is the same class of unpolled machine reader, and 120 s of
        # worst-case staleness costs one ~1.3 s tick. Revisit when the press lands
        # if its evidence comes from elsewhere. ExecCondition rather than ExecStartPre: systemd
        # records a failed condition as a SKIP, not a failure, so an idle collector
        # never reaches `systemctl --failed` and never pages the health publisher.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due host --demand-ttl ${toString demand.ttl.host} --output /var/lib/hoststats/latest.json --stale-floor 120";
        ExecStart = "${hoststats}/bin/hoststats --output /var/lib/hoststats/latest.json";
      };
    };

    systemd.timers.hoststats = {
      description = "Periodic msa2 vitals snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min";
        # ⭐ OnUnitInactiveSec, NOT OnUnitActiveSec, now that runs can be SKIPPED. A
        # condition-skipped unit never enters `active`, so an OnUnitActiveSec timer
        # would keep computing its next elapse from the last REAL run — a time already
        # in the past — and re-fire in a tight loop. InactiveEnterTimestamp advances on
        # every attempt, skipped or not.
        # 4 s + a ~1.3 s run ≈ 5-6 s effective — the v4 fast lane (Daniel 2026-08-12:
        # cpu/memory refresh fast; the heavy lane keeps its own 60 s TTL in-script).
        OnUnitInactiveSec = "4s";
        AccuracySec = "1s";
      };
    };
  };
}
