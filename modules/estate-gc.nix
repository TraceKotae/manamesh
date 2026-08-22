{ config, lib, pkgs, ... }:
# modules/estate-gc.nix — the estate's one garbage collector (ADR-0079).
#
# Weekly, Mon 02:30 local, THE SAME CLOCK ON EVERY HOST (Daniel, 2026-08-22) —
# inside the deploy quiet window (00:00–06:00, ADR-0018), clear of the 03:00
# backup window (ADR-0011). Persistent=true is what "same time" means for the
# kopia box: asleep at 02:30, it runs the missed timer right after its 02:55
# RTC wake. Replaces msa2's `nix.gc` (30d, no floor) — this module retains 90
# days AND always current + one generation back, and on docker hosts prunes
# images against a keep-set DERIVED from the retained generations, so the
# prune can never eat a rollback ([[docker-retention-90d]]'s trap). Volumes
# are never pruned (nb-state = mesh peer identity). The logic + receipt
# contract live in ./estate-gc/estate_gc.py; its suite runs in `nix flake
# check` (estate-gc-tests).
#
# Failure is honest: a held phase writes its reason into the receipt
# (/var/lib/estate-gc/receipt.json — the wall's cleanup rows read it via
# hoststats/hubstats) and exits red, so the failed-units check on the host
# health push sees a GC that could not do its job. The receipt's age is the
# rot detector: the wall marks a host overdue when the newest receipt is
# older than the weekly cadence plus slack.
let
  cfg = config.manamesh.estateGc;
in
{
  options.manamesh.estateGc = {
    enable = lib.mkEnableOption "weekly estate GC (nix generations + store, 90d/keep-2)";
    docker = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = ''
        Also prune docker images (msa2 — the estate's only docker host).
        Keep-set = every image any retained generation can ask for
        (pod-unit <NAME>_IMAGE env + literal compose pins) + images of
        existing containers + anything tagged/loaded in the last 90 days.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.services.estate-gc = {
      description = "Estate GC: nix generations + store${lib.optionalString cfg.docker " + docker images"} (90d, keep 2)";
      # nix-env/nix-store for the trim + GC; docker only where the phase runs.
      path = [ config.nix.package ] ++ lib.optional cfg.docker pkgs.docker;
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "estate-gc";
        ExecStart = "${pkgs.python3}/bin/python3 ${./estate-gc/estate_gc.py}"
          + lib.optionalString cfg.docker " --docker";
        # The store GC scans millions of inodes; keep the pods ahead of it
        # (the nixcache containment idiom — pods weight 100 win contention).
        CPUWeight = 30;
        IOSchedulingClass = "idle";
      };
    };

    systemd.timers.estate-gc = {
      description = "Weekly estate GC (one clock fleet-wide, ADR-0079)";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = "Mon 02:30";
        Persistent = true; # the kopia box is asleep at 02:30; it catches up at wake
        AccuracySec = "1min";
      };
    };
  };
}
