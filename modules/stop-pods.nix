{ config, lib, pkgs, ... }:
# modules/stop-pods.nix — manamesh-stop-pods.service: the estate's ONE way to switch
# every service off ([[msa2-stop-pods-unit]], session 2 of [[estate-safe-shutdown]]).
#
# Three callers want exactly this and no more: the press's 5.2 (the box stays up), the
# estate's shutdown and a hand shutdown via `manamesh-safe-stop`, and eventually a backup window.
# Each did it its own way before this, and all three were slow, silent and force-killing.
#
#   systemctl start --wait manamesh-stop-pods.service
#
# It is deliberately the half that never shuts anything DOWN and never starts anything
# back, so it can be run on a live box any afternoon and the services simply started
# again — which is what makes it the drillable piece, and why all the logic lives here
# rather than in the shutdown wrapper that will call it.
#
# ON EVERY HOST, on purpose. nas and kopia declare no pods and no containers, so the
# derived list is empty and the unit exits green in milliseconds. That is not scaffolding:
# it is what lets `manamesh-safe-stop` be ONE shape on all three boxes rather than a real
# one and a "cheap variant" that drifts from it.
#
# THE ENUMERATION LIVES HERE NOW. It was hosts/msa2/update-press.nix's, built for 5.2 —
# but the press is one caller of three, not the owner. Moved rather than copied: two
# independent enumerators that must agree is the shape of a bug the estate has already
# had twice (backups.nix's serviceUnitsFor header tells that story). The old press read
# `config.manamesh.stopPods.units` until its units went on 2026-11-15 ([[pi-consolidation]]
# #35). The callers now are the estate's shutdown, a hand, and part 3 of the rebuilt press
# since 2026-11-23 (hosts/msa2/press/live.py, [[press-stops-the-services]]): it starts this
# unit, judges its receipt, and its unit's stop step starts again exactly the units the
# receipt says this one stopped — the half this unit never does.
#
# ⚠ NOT A SECOND COPY OF THE LEASH. `systemctl stop` already waits out each unit's own
# `TimeoutStopSec`, which modules/service-pod.nix derives from the same expression as the
# pod's `docker compose down --timeout` (ADR-0007 amendment, 2026-09-05). Nothing here
# names a per-service timeout. What IS derived here is the unit's own TimeoutStartSec —
# see stopBoundSec below, and read it as the same class of bug the leash just fixed.
let
  cfg = config.manamesh.stopPods;

  # The keepUp names resolved to their CURRENT dialect, from the same declarations as the
  # stop list — the ONE place a keep-up unit is ever spelled. Measured 2026-09-02: the
  # press carried its own literal `manamesh-pod-hub.service`, the hub had become
  # `container@hub.service` in session 10, and the first press after it stopped 24 units,
  # asserted the retired name and red-lined with the estate DOWN and the hub container UP.
  # A third literal (ntfy) red-lined the next run the same way. A name that lives in two
  # dialects is resolved at eval; stop_pods.py's own suite fails the BUILD if any service
  # unit name is quoted in its source.
  keepUpUnits = map (name:
    if config.containers ? ${name} then "container@${name}.service"
    else "manamesh-pod-${name}.service") cfg.keepUp;
  keepUpUnresolved = lib.filter (name:
    !(config.containers ? ${name}) && !(config.manamesh.pods.${name}.enable or false))
    cfg.keepUp;

  # Baked at EVAL in BOTH service dialects (ADR-0080 rule 4: every enumeration of
  # services speaks `manamesh-pod-*` AND `container@*`) from config.manamesh.pods +
  # config.containers (the backups.nix serviceUnitsFor idiom) — never a runtime glob:
  # oneshot+RemainAfterExit units report zero `running` on a healthy msa2
  # (docs/runbook-reboot-round.md). NixOS writes lane-1 containers as CONCRETE units,
  # `nameValuePair "container@${name}"`, so the instance name is the unit name.
  stopUnits = lib.concatLists (lib.mapAttrsToList
    (name: pod:
      if pod.instances == { }
      then [ "manamesh-pod-${name}.service" ]
      else map (i: "manamesh-pod-${name}-${i}.service")
        (lib.attrNames (lib.filterAttrs (_: i: i.enable) pod.instances)))
    (lib.filterAttrs (name: pod: pod.enable && !(lib.elem name cfg.keepUp))
      config.manamesh.pods))
  ++ map (name: "container@${name}.service")
    (lib.attrNames (lib.filterAttrs (name: _: !(lib.elem name cfg.keepUp))
      config.containers));

  # ── the wait bound, derived from the units themselves ────────────────────────────────
  #
  # ⚠ WHY THIS IS DERIVED AND NOT TYPED. A oneshot inherits DefaultTimeoutStartUSec —
  # measured 1min 30s on msa2, 2026-09-05 — while the stop it performs can legitimately
  # run to 180 s, one pod holding a full leash. Left alone, systemd would SIGKILL this
  # unit mid-stop and lose the receipt at exactly the moment it is worth having. This is
  # the SAME shape as the bug session 1 found one file over: app/minecraft/compose.yaml
  # declared `stop_grace_period: 120s` against a unit running on systemd's 90 s default,
  # so the declared number was unreachable. Two numbers that must agree, with nothing
  # checking them; deriving both from one expression makes the drift impossible.
  #
  # Read from `config.systemd.services.<u>.serviceConfig.TimeoutStopSec` — the UNIT, not
  # a copy of whatever produced it. Both dialects land here: pod units carry the leash
  # (`leash + 60` = 180 today), lane-1 containers set nothing and ride the manager
  # default below.
  unitName = u: lib.removeSuffix ".service" u;
  declaredStop = u:
    let svc = config.systemd.services.${unitName u} or null;
    in if svc == null then null else (svc.serviceConfig.TimeoutStopSec or null);

  # A form we cannot read must THROW rather than silently drop out of the max — the
  # declaredGraces cross-check in service-pod.nix, for the same reason: the number that
  # falls out is exactly the one that would have been the bound.
  toSec = u: v:
    let s = toString v; in
    if s == "infinity"
    then throw ("stop-pods: ${u} declares TimeoutStopSec=infinity — this unit cannot "
      + "derive a wait bound from it. Give that unit a real stop timeout.")
    else if builtins.match "[0-9]+" s != null then lib.toInt s
    else throw ("stop-pods: ${u} declares TimeoutStopSec=${s}, which this module cannot "
      + "parse — write it as plain seconds, or the wait bound silently drops it "
      + "(modules/stop-pods.nix)");

  # systemd's compiled-in DefaultTimeoutStopSec, which every unit that declares nothing
  # rides. Verified on msa2 2026-09-05: `DefaultTimeoutStopUSec=1min 30s`, and all 12
  # lane-1 containers show exactly that. Named here rather than read, because there is no
  # option to read it from when the estate leaves it at the default — an undeclared
  # number, recorded as such (lane-1 containers have no leash of their own; all 12 reach
  # `System Halt` in 2.6-2.9 s, so it has never been the bound).
  systemdDefaultStopSec = 90;

  declaredStops = lib.filter (x: x != null)
    (map (u: let v = declaredStop u; in if v == null then null else toSec u v) stopUnits);
  stopBoundSec = lib.foldl' (a: b: if b > a then b else a)
    (if stopUnits == [ ] then 0 else systemdDefaultStopSec) declaredStops;

  # The script stops WATCHING here — a little past the longest legitimate stop, so a unit
  # that goes at exactly its leash is still recorded as stopped and not as a survivor.
  waitMaxSec = stopBoundSec + 30;
  # …and systemd may not kill us until the receipt is written, the journal read and the
  # table logged.
  startTimeoutSec = waitMaxSec + 30;

  stopPods = pkgs.runCommand "manamesh-stop-pods"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./stop-pods/stop_pods.py} $out/bin/manamesh-stop-pods
      wrapProgram $out/bin/manamesh-stop-pods \
        --prefix PATH : ${lib.makeBinPath ([ pkgs.python3 pkgs.systemd pkgs.coreutils ]
          # docker only where there IS one: the force-kill read is docker's journal, and
          # stop_pods.py already guards on `shutil.which`. Adding it unconditionally
          # would drag docker into nas's and kopia's closure for a call they never make.
          ++ lib.optional config.virtualisation.docker.enable pkgs.docker)}
    '';
in
{
  options.manamesh.stopPods = {
    keepUp = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      example = [ "hub" "ntfy" ];
      description = ''
        Service NAMES (not unit names) this host must never stop — the visibility pair.
        Each is resolved to its current dialect at eval; an unresolvable name is a build
        failure, so a future move of one between lanes cannot leave a stale unit behind.
        Empty on a host with nothing to keep up.
      '';
    };

    units = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      readOnly = true;
      description = ''
        Every service unit this host stops, both dialects, minus `keepUp`. Read it —
        never re-derive it: two enumerators that must agree is the shape of the bug.
      '';
    };

    keepUpUnits = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      readOnly = true;
      description = "`keepUp` resolved to unit names — the one place they are spelled.";
    };

    progressFile = lib.mkOption {
      type = lib.types.str;
      default = "/run/manamesh-stop-pods.json";
      description = ''
        The live progress surface (schema `stop-pods/v1`), written atomically as the stop
        advances: totals, per-unit state and elapsed, survivors, and the containers docker
        had to force. A single exit code from `systemctl start --wait` can carry none of
        that, which is why the file exists — but the JOURNAL is the durable record, so
        this lives on tmpfs and a stale one can never outlive the boot that wrote it.
      '';
    };
  };

  config = {
    manamesh.stopPods.units = stopUnits;
    manamesh.stopPods.keepUpUnits = keepUpUnits;

    environment.systemPackages = [ stopPods ];

    assertions = [
      {
        assertion = keepUpUnresolved == [ ];
        message = "manamesh.stopPods.keepUp: ${toString keepUpUnresolved} "
          + "is neither a declared container nor an enabled pod on this host — "
          + "manamesh-stop-pods could not keep it up, and would sweep the wall or the "
          + "pager into the outage it is announcing.";
      }
      {
        # Belt to the filter's braces: `stopUnits` already excludes keepUp, so this can
        # only fire if that filter is edited wrong. It is cheap and the failure it
        # prevents is the estate going dark with nothing left to say so.
        assertion = lib.intersectLists keepUpUnits stopUnits == [ ];
        message = "manamesh.stopPods: keep-up unit(s) "
          + "${toString (lib.intersectLists keepUpUnits stopUnits)} are also in the stop "
          + "list — the eval-side exclusion broke.";
      }
    ];

    systemd.services.manamesh-stop-pods = {
      description = "Stop every manamesh service except the keep-up pair";
      # NOT wantedBy anything: this unit is started BY a caller, never by a target. In
      # particular it is not hooked to shutdown.target — ordering a stop of 26 services
      # into the shutdown transaction is how you get an ordering cycle, and systemd breaks those
      # by DELETING an arbitrary job (systemd breaks a cycle by deleting a job).
      # The wrapper calls it explicitly.
      serviceConfig = {
        Type = "oneshot";
        # ⚠ RemainAfterExit is deliberately UNSET. With it, a second
        # `systemctl start --wait` on an already-active unit returns instantly having done
        # nothing — the caller would read "stopped" from a run that never happened. The
        # price is that a successful run leaves `ActiveEnterTimestamp` EMPTY (a plain
        # oneshot goes activating -> inactive and never enters active), so "did it run?"
        # is answered by `ExecMainStartTimestamp` + `Result`, never by the timestamp a
        # failed-unit sweep would read (measured on msa2's CI image loader,
        # hosts/msa2/ci-images.nix).
        TimeoutStartSec = toString startTimeoutSec;
        ExecStart = "${stopPods}/bin/manamesh-stop-pods";
      };
      environment = {
        STOP_UNITS = lib.concatStringsSep " " stopUnits;
        KEEP_UP_UNITS = lib.concatStringsSep " " keepUpUnits;
        PROGRESS_FILE = cfg.progressFile;
        STOP_WAIT_MAX = toString waitMaxSec;
      };
    };
  };
}
