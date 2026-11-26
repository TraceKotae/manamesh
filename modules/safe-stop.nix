{ config, lib, pkgs, ... }:
# modules/safe-stop.nix — manamesh-safe-stop: the estate's ONE way to take a box DOWN
# ([[msa2-safe-reboot]], session 3 of [[estate-safe-shutdown]]).
#
#   manamesh-safe-stop reboot | poweroff
#
# Script 2 of the pair. Script 1 (modules/stop-pods.nix) is the half that never shuts
# anything down, so it can be drilled on a live box any afternoon; this is the half that
# does, and it is composed from script 1 rather than flagging it — which is what keeps the
# wall and the pager alive through the whole ~40 s stop of the other 24 units, and drops
# them only in the last moment before the flush.
#
# ⭐ THE VERB IS `ExecStopPost`, NOT THE SCRIPT. Measured on msa2 2026-09-05 against
# scratch units: `ExecStopPost` fires when `ExecStart` is SIGKILLed by its own
# `TimeoutStartSec` (`Result=timeout`) and when it exits non-zero (`Result=exit-code`).
# So "always reaches its verb" is a property of the UNIT, not of a trap somebody has to
# keep correct. It has to be structural: a stop that could block a poweroff would make the
# estate's shutdown silently not shut the box down. forgebee's run holds nas for as long as
# msa2 answers (control/estate-off/README.md); the reaper this was written under waited
# out msa2's deadline, logged `proceeding anyway`, and took nas down with msa2 still
# holding its hard NFS mount — the ADR-0021 ordering all of this protects.
#
# ⚠ NO DRY-RUN FLAG, DELIBERATELY. A file that suppresses the verb is an off switch on the
# estate's shutdown, and one left behind makes it silently not shut the box down. The
# drillable piece is script 1; the sad paths below it are proven in tests/safe-stop.nix,
# where a machine may be destroyed.
#
# ON EVERY HOST, on purpose — the same reason script 1 is. nas and kopia derive an empty
# stop list, so their run is `sync` and the verb, which is exactly what
# docs/runbook-reboot-round.md steps 3-4 do by hand. One shape on three boxes beats a real
# one and a "cheap variant" that drifts from it. The press's part 3 takes nas and kopia down
# through it too: the press's lane names manamesh-safe-reboot.service as its `rebootUnit`
# there (each host's configuration.nix), and checks.safe-stop-invariants refuses a flake host
# whose lane would reboot any other way ([[reboot-trigger-safe-stop]]).
let
  stopCfg = config.manamesh.stopPods;
  host = config.networking.hostName;

  # Script 1's unit. Spelled once, here, and handed to the body in its environment — the
  # body may not know a unit name of its own (the keep-up literals that cost two press
  # runs; a name that lives in two dialects resolved once at eval).
  stopUnit = "manamesh-stop-pods.service";

  # ── the bounds, every one of them derived ───────────────────────────────────────────
  #
  # Not one number below is typed against a unit that already declares it. That is the
  # lesson script 1 was built on and the one session 1 found in app/minecraft: two numbers
  # that must agree, with nothing checking them, and the one that falls out silently is
  # the one that would have been the bound.
  toSec = what: v:
    let s = toString v; in
    if builtins.match "[0-9]+" s != null then lib.toInt s
    else throw ("safe-stop: ${what} declares ${s}, which this module cannot parse — "
      + "write it as plain seconds, or the wait bound silently drops it "
      + "(modules/safe-stop.nix)");

  # Script 1's OWN start bound, read from the unit rather than re-derived from what
  # produced it. msa2 240 s, nas and kopia 60 s (modules/stop-pods.nix derives both).
  stopBoundSec =
    let v = config.systemd.services.manamesh-stop-pods.serviceConfig.TimeoutStartSec or null;
    in if v == null
    then throw ("safe-stop: ${stopUnit} declares no TimeoutStartSec — this module cannot "
      + "bound a wait on a unit with no bound of its own.")
    else toSec stopUnit v;

  # The keep-up pair's stop, from the pair's own units. They go in ONE `systemctl stop`,
  # so the bound is the MAX and never the sum. A unit that declares nothing rides
  # systemd's compiled-in default, verified 1min 30s on msa2 — named here rather than
  # read, because there is no option to read it from when the estate leaves it alone.
  systemdDefaultStopSec = 90;
  declaredPairStop = u:
    let svc = config.systemd.services.${lib.removeSuffix ".service" u} or null; in
    if svc == null then systemdDefaultStopSec
    else toSec u (svc.serviceConfig.TimeoutStopSec or systemdDefaultStopSec);
  pairBoundSec = lib.foldl' (a: b: if b > a then b else a) 0
    (map declaredPairStop stopCfg.keepUpUnits);

  # The flush is the one step nothing else declares a bound for, so this is the only
  # number here that is chosen. It is chosen against the worst case the box's own dirty
  # ceiling allows: `vm.dirty_ratio = 20` on 91 GB is a ~18 GB backlog, and even a
  # pessimistic post-SLC NVMe write rate clears far more than a fifth of that in a minute
  # — while the flush measured 0.00 s idle and 14 ms after a stop pass. Bounded, not
  # unbounded, because being SIGKILLed here costs the log line saying how long it took,
  # and that number is the whole reason the step exists.
  syncBudgetSec = 60;

  startTimeoutSec = stopBoundSec + pairBoundSec + syncBudgetSec;

  # ── the shutdown order's budget, checked rather than remembered ──────────────────────
  #
  # The estate's shutdown gives each box a deadline (control/estate-off/order.json): msa2
  # goes alone, the rest go once msa2 is dark or its deadline has passed, and a box still
  # answering its deadline after its shutdown was sent is sent it again. nas waits for
  # msa2 to be dark however long that takes ([[fleet-off-button]], Daniel 2026-11-14), so
  # an overrun no longer takes nas down under the hard mount the way the reaper's
  # "proceeding anyway" did (ADR-0021) — but a deadline this unit cannot meet is still a
  # number that lies about the box, and the run reads it. The 720 s covered an UNPREPARED
  # shutdown (~8.5 min measured); with this module it covers this unit's bound plus a
  # prepared shutdown, which is far less.
  #
  # The deadline is read out of the order rather than copied, because a copy is the drift
  # this whole file exists to avoid — and because the list has gone stale before (forgepi
  # was an untracked omission from the reaper's TARGETS for weeks). The order lived in
  # the retired reaper's mission script until 2026-11-14 (control/estate-off/README.md).
  order = builtins.fromJSON (builtins.readFile ../control/estate-off/order.json);
  orderDeadlineSec =
    let hits = builtins.filter (b: (b.name or null) == host) (order.boxes or [ ]);
    in
    if builtins.length hits == 1 && builtins.isInt ((builtins.head hits).deadline_s or null)
    then (builtins.head hits).deadline_s
    else throw ("safe-stop: control/estate-off/order.json names ${host} "
      + "${toString (builtins.length hits)} times with a whole-second deadline_s, not "
      + "once. Every host this module ships on is in the estate's shutdown order, and "
      + "its deadline is what bounds this unit — add ${host} to the order, or take this "
      + "module off the host.");

  # What is left of the deadline for the shutdown itself once this unit has had its bound.
  # 150 s against a prepared msa2 reboot measured at 76-92 s, and 36 s on the best run
  # (docs/runbook-reboot-round.md §2) — ~1.6x the worst seen. It is deliberately NOT sized
  # against the unprepared 8.5 min: an unprepared shutdown is the thing this unit removes.
  shutdownBudgetSec = 150;

  # ── the pieces ──────────────────────────────────────────────────────────────────────
  #
  # The body is NOT in systemPackages, on purpose. `manamesh-stop-pods` is, and running it
  # by hand does nothing and exits 0 green because its unit list arrives in the unit's
  # environment (measured on msa2 2026-09-05: 46 containers still up) — fixed in
  # stop_pods.py the same day by refusing an unset list. A binary nobody can reach cannot
  # grow that trap in the first place.
  safeStopBody = pkgs.runCommand "manamesh-safe-stop-body"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${./safe-stop/safe_stop.py} $out/bin/manamesh-safe-stop-body
      wrapProgram $out/bin/manamesh-safe-stop-body \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.systemd pkgs.coreutils ]}
    '';

  verbs = [ "reboot" "poweroff" ];

  mkSafeUnit = verb: lib.nameValuePair "manamesh-safe-${verb}" {
    description = "Stop every service, flush, then ${verb} (manamesh-safe-stop)";
    # NOT wantedBy anything: started by a caller — a human, the estate's shutdown (`off`),
    # the press's lane on nas and kopia (`reboot`, started without waiting) — never by a
    # target. Hooking a 26-service stop into the shutdown
    # transaction is how you get an ordering cycle, and systemd breaks those by DELETING
    # an arbitrary job (systemd breaks a cycle by deleting a job, silently).
    serviceConfig = {
      Type = "oneshot";
      # RemainAfterExit deliberately unset, script 1's reason: with it, a second
      # `start --wait` on an already-active unit returns instantly having done nothing.
      TimeoutStartSec = toString startTimeoutSec;
      ExecStart = "${safeStopBody}/bin/manamesh-safe-stop-body";
      # ⭐ The verb. `--no-block` because this runs INSIDE a unit whose stop the shutdown
      # transaction will want: enqueue the job (`replace-irreversibly`, systemctl's own
      # default for a verb) and let go, rather than waiting on a transaction that is
      # waiting on us.
      ExecStopPost = "${pkgs.systemd}/bin/systemctl --no-block ${verb}";
    };
    environment = {
      STOP_UNIT = stopUnit;
      # The one place the wall's and the pager's unit names are spelled — at eval, from
      # the same declarations script 1 stops everything else from.
      KEEP_UP_UNITS = lib.concatStringsSep " " stopCfg.keepUpUnits;
      PROGRESS_FILE = stopCfg.progressFile;
      VERB = verb;
      STOP_BUDGET = toString stopBoundSec;
      # Never 0 on a host with no pair: the body returns before it uses this, but a 0
      # handed to a subprocess timeout would mean "already expired", and a bound that is
      # only correct because nothing reads it is a trap waiting for the next edit.
      PAIR_BUDGET = toString (if pairBoundSec == 0 then 1 else pairBoundSec);
      SYNC_BUDGET = toString syncBudgetSec;
    };
  };

  cli = pkgs.writeShellScriptBin "manamesh-safe-stop" ''
    set -u
    # Refuse by name at the cheapest point EVERY shape of this passes through — before
    # anything is touched, and before a typo can become a unit name.
    #
    # ⚠ EXACTLY ONE ARGUMENT, and this is not tidiness. The first version read `$1` and
    # ignored the rest, so `manamesh-safe-stop reboot --dry-run` — a flag a reasonable
    # person would assume exists, and the one this command deliberately does NOT have —
    # silently rebooted the box. Caught by tests/safe-stop.nix on its first run. An
    # argument this command does not understand is a refusal, never something to drop.
    if [ "$#" -ne 1 ]; then
      echo "usage: manamesh-safe-stop <reboot|poweroff>   (exactly one argument)" >&2
      echo "  stops every service but the wall and the pager, drops those, flushes," >&2
      echo "  then does the verb. There is no dry run: the drillable half is" >&2
      echo "  \`systemctl start --wait manamesh-stop-pods.service\`, which takes" >&2
      echo "  nothing down. Receipt: journalctl -b -u manamesh-safe-<verb>" >&2
      exit 2
    fi
    verb="$1"
    case "$verb" in
      reboot|poweroff) ;;
      *)
        echo "manamesh-safe-stop: refusing unknown verb '$verb' — nothing touched." >&2
        echo "usage: manamesh-safe-stop <reboot|poweroff>" >&2
        exit 2
        ;;
    esac
    echo "manamesh-safe-stop: starting manamesh-safe-$verb.service — this box is going down."
    ${pkgs.systemd}/bin/systemctl start --wait "manamesh-safe-$verb.service"
    rc=$?
    if [ "$rc" -ne 0 ]; then
      # ⚠ ON THE HAPPY PATH THIS IS NON-ZERO, and systemd prints `Job for
      # manamesh-safe-<verb>.service canceled.` — measured on the live msa2 reboot,
      # 2026-09-06. The verb our own `ExecStopPost` enqueues is `replace-irreversibly`,
      # which cancels the start job this client is waiting on; the unit had already run
      # to completion and logged `clean`. Left unexplained it is an alarming line and a
      # red exit printed on EVERY successful shutdown, which is precisely how a reader
      # gets trained to ignore reds (the FAILED-lie lesson, [[netbird-sidecar-drv]]). The
      # rc is not faked: the verdict lives in the journal, and a programmatic caller should
      # start the unit with `--no-block` and read the receipt, as the estate's shutdown
      # starts it (`off`).
      echo "manamesh-safe-stop: the wait ended rc=$rc — if that was 'Job ... canceled', it is" >&2
      echo "  EXPECTED: the $verb this unit enqueued cancelled the job the client was on." >&2
      echo "  The verdict is the receipt: journalctl -b -u manamesh-safe-$verb" >&2
    fi
    exit "$rc"
  '';
in
{
  config = {
    environment.systemPackages = [ cli ];

    systemd.services = lib.listToAttrs (map mkSafeUnit verbs);

    assertions = [
      {
        assertion = startTimeoutSec + shutdownBudgetSec <= orderDeadlineSec;
        message = "safe-stop: on ${host} this unit's own bound (${toString startTimeoutSec}s "
          + "= ${toString stopBoundSec}s stop + ${toString pairBoundSec}s pair + "
          + "${toString syncBudgetSec}s flush) plus ${toString shutdownBudgetSec}s for the "
          + "shutdown itself exceeds the ${toString orderDeadlineSec}s deadline the estate's "
          + "shutdown order gives this host (control/estate-off/order.json). Past its "
          + "deadline the run sends the box its shutdown again and, for msa2, sends every "
          + "box but nas — so the number must be one the box can keep. Either lower a stop "
          + "leash (modules/service-pod.nix) or raise this host's deadline in the order.";
      }
    ];
  };
}
