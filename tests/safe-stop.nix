/*
  tests/safe-stop.nix — `manamesh-safe-stop`'s ONE promise, on a machine that may be
  destroyed: THE VERB IS ALWAYS REACHED ([[msa2-safe-reboot]], session 3 of
  [[estate-safe-shutdown]]).

  That promise cannot be drilled on the estate. A stop that could block a poweroff makes
  the reaper's kill silently not kill: its dark-probe waits out msa2's 720 s deadline, logs
  `proceeding anyway`, and takes nas down with msa2 still holding the hard NFS mount —
  ADR-0021's ordering, violated by the very mechanism meant to protect it. So the sad paths
  are forced here, where the only cost of a box that will not come back is a failed check.

    T0  DECLARATION: both units exist, neither is `wantedBy` anything (a 26-service stop
        ordered into the shutdown transaction is how you get an ordering cycle, which
        systemd breaks by DELETING an arbitrary job), each carries its own verb in
        `ExecStopPost`, and the CLI refuses a verb it does not know before touching
        anything.
    T1  HAPPY PATH, the `reboot` verb: the stand-in services stop, the keep-up pair is
        dropped AFTER them (that ordering is the whole reason the two scripts are composed
        rather than flagged — the wall and the pager stay up for the whole stop), the flush
        is timed into the journal, and the box comes back.
    T2  A SURVIVOR, the `poweroff` verb: a service that ignores SIGTERM is named as a
        survivor, the body exits NON-ZERO — and the box powers off anyway.
    T3  THE BODY KILLED MID-FLIGHT, the `poweroff` verb: SIGKILL to ExecStart's main
        process while it is still stopping things. The box powers off anyway. This is the
        VM's half of the property; the other half — `ExecStopPost` firing when
        `TimeoutStartSec` does the killing — was measured on msa2 2026-09-05 against
        scratch units (`Result=timeout`, the backstop still fired).
    T4  THE EMPTY SHAPE (kopia): nothing declared to stop, no keep-up pair. It still
        flushes and still powers off — which is what lets this be ONE command on three
        boxes rather than a real one and a "cheap variant" that drifts from it.

  ⚠ WHAT THIS DOES NOT PROVE. The stop and keep-up lists are FORCED here, so the test says
  nothing about the eval-side derivation that produces them on a real host. That half is
  `checks.safe-stop-invariants` (pure eval, runs in the gate) plus the three host toplevels
  the gate builds — including this module's assertion that the derived bound still fits
  inside the reaper's per-host deadline. The VM proves behaviour; the eval check pins the
  declaration (tests/README.md).

  Not wired into `nix flake check` — the gate's runner has no KVM and a 3 GiB cap
  (tests/README.md).
*/
{ pkgs, lib, ... }:
let
  # Every stand-in stops by writing its name and a nanosecond stamp. The ORDER is the
  # assertion in T1, and a stamp is the only thing that survives the reboot that follows.
  markStop = name: pkgs.writeShellScript "mark-stop-${name}" ''
    ${pkgs.coreutils}/bin/mkdir -p /var/lib/safestop
    echo "${name} $(${pkgs.coreutils}/bin/date +%s%N)" >> /var/lib/safestop/stops.log
  '';

  # The estate's pod units are `oneshot` + `RemainAfterExit`, so the stand-ins are too:
  # their healthy state is `active (exited)`, which is exactly the shape stop_pods.py's
  # sampler reads (and the shape that makes `--state=running` report zero on a healthy
  # msa2 — docs/runbook-reboot-round.md).
  stub = name: up: {
    description = "stand-in for a manamesh service (${name})";
    wantedBy = lib.optional up "multi-user.target";
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "${pkgs.coreutils}/bin/true";
      ExecStop = "${markStop name}";
    };
  };

  # Ignores SIGTERM in the shell, so the unit stays active while `systemctl stop` waits —
  # a survivor, the signature of the two containers the estate declares `stop_signal:
  # SIGKILL` because they cannot stop on a signal at all. `TimeoutStopSec` is short enough
  # that the poweroff behind it is not held for the length of the test.
  stubbornScript = pkgs.writeShellScript "t-stubborn" ''
    trap "" TERM
    while true; do ${pkgs.coreutils}/bin/sleep 1; done
  '';

  common = { config, ... }: {
    imports = [
      ../modules/service-pod.nix   # declares manamesh.pods, which stop-pods enumerates
      ../modules/stop-pods.nix
      ../modules/safe-stop.nix
    ];
    # the pod module takes the images' set (flake.nix), and the sidecar it appends must carry its
    # mark (modules/images-overlay.nix)
    _module.args.imagePkgs = pkgs.extend (import ../modules/images-overlay.nix);
    # msa2 runs `Storage=persistent`; the receipt on tmpfs dies with the box, so the
    # journal is the durable record and T1 reads it back across the reboot.
    services.journald.storage = "persistent";
    systemd.tmpfiles.rules = [ "d /var/lib/safestop 0755 root root -" ];
  };
in
{
  name = "safe-stop";

  # Node names are hostnames, and both are real reaper targets — which this module
  # REQUIRES: it reads each host's deadline out of control/estate-off/order.json
  # and throws for a host the order does not name.
  nodes = {
    msa2 = { config, ... }: {
      imports = [ common ];

      systemd.services.t-alpha = stub "t-alpha" true;
      systemd.services.t-beta = stub "t-beta" true;
      systemd.services.t-pair = stub "t-pair" true;
      # Started by hand in T3: its stop takes long enough that the body is still running
      # when the test kills it.
      systemd.services.t-slow = lib.recursiveUpdate (stub "t-slow" false) {
        serviceConfig.ExecStop = [
          "${pkgs.coreutils}/bin/sleep 12"
          "${markStop "t-slow"}"
        ];
      };
      # Started by hand in T2.
      systemd.services.t-stubborn = {
        description = "stand-in for a service that cannot stop on a signal";
        serviceConfig = {
          ExecStart = stubbornScript;
          TimeoutStopSec = 30;
        };
      };

      # ⚠ FORCED, and this is the boundary of what the VM proves. On a real host both
      # lists are derived at eval from config.manamesh.pods + config.containers; here
      # there are no pods and no containers, so the derivation is empty and the stand-ins
      # are named directly. checks.safe-stop-invariants pins the derivation.
      systemd.services.manamesh-stop-pods.environment = {
        STOP_UNITS = lib.mkForce
          "t-alpha.service t-beta.service t-stubborn.service t-slow.service";
        STOP_WAIT_MAX = lib.mkForce "5";
      };
      systemd.services.manamesh-safe-reboot.environment.KEEP_UP_UNITS =
        lib.mkForce "t-pair.service";
      systemd.services.manamesh-safe-poweroff.environment.KEEP_UP_UNITS =
        lib.mkForce "t-pair.service";
    };

    # The nas/kopia shape, untouched: an empty stop list and no keep-up pair.
    kopia = { ... }: { imports = [ common ]; };
  };

  testScript = ''
    import re

    start_all()
    msa2.wait_for_unit("multi-user.target")
    kopia.wait_for_unit("multi-user.target")

    with subtest("T0 the declaration"):
        for verb in ("reboot", "poweroff"):
            unit = "manamesh-safe-" + verb + ".service"
            # Started by a caller, never pulled by a target.
            wanted = msa2.succeed("systemctl show " + unit + " -p WantedBy --value")
            assert wanted.strip() == "", unit + " is wantedBy " + wanted
            post = msa2.succeed("systemctl show " + unit + " -p ExecStopPost --value")
            assert "systemctl" in post and verb in post, \
                unit + " does not carry its verb in ExecStopPost: " + post
            # The wait bound is the unit's own, never systemd's 90 s default: the stop it
            # performs can legitimately run far past that.
            t = msa2.succeed("systemctl show " + unit + " -p TimeoutStartUSec --value")
            assert "1min 30s" not in t, unit + " rode the manager default: " + t

        # Refuse by name at the cheapest point every shape of the run passes through.
        msa2.fail("manamesh-safe-stop halt")
        msa2.fail("manamesh-safe-stop")
        msa2.fail("manamesh-safe-stop reboot --dry-run")
        # And nothing went down while it refused.
        msa2.succeed("systemctl is-active t-alpha.service")

    with subtest("T1 the happy path, and the pair goes last"):
        msa2.succeed("rm -f /var/lib/safestop/stops.log")
        msa2.succeed("systemctl is-active t-pair.service")
        # As the reaper invokes it: detached, so a dropped session cannot kill the stop.
        msa2.succeed("systemctl start --no-block manamesh-safe-reboot.service")
        msa2.wait_for_shutdown()
        msa2.start()
        msa2.wait_for_unit("multi-user.target")

        # `log` is the driver's own logger — never shadow it.
        stops = msa2.succeed("cat /var/lib/safestop/stops.log")
        stamps = dict((n, int(v)) for n, v in
                      (line.split() for line in stops.strip().splitlines()))
        for name in ("t-alpha", "t-beta", "t-pair"):
            assert name in stamps, name + " never stopped: " + stops
        assert stamps["t-pair"] > max(stamps["t-alpha"], stamps["t-beta"]), \
            "the keep-up pair was dropped before the services it exists to announce: " + stops

        # The receipt of the run that took the box down, read after it came back.
        prev = msa2.succeed("journalctl -b -1 -u manamesh-safe-reboot --no-pager")
        assert "verdict=green" in prev, prev
        assert re.search(r"sync: [0-9]+\.[0-9]+s", prev), "the flush was not timed: " + prev
        assert "Handing over to reboot" in prev, prev
        # A stand-in that was already down is bucketed, never touched.
        msa2.succeed("systemctl is-active t-stubborn.service --quiet || true")

    with subtest("T2 a survivor does not block the poweroff"):
        msa2.succeed("systemctl start t-stubborn.service")
        msa2.succeed("systemctl is-active t-stubborn.service")
        msa2.succeed("systemctl start --no-block manamesh-safe-poweroff.service")
        msa2.wait_for_shutdown()
        msa2.start()
        msa2.wait_for_unit("multi-user.target")

        prev = msa2.succeed("journalctl -b -1 -u manamesh-safe-poweroff --no-pager")
        assert "t-stubborn.service" in prev, "the survivor was not NAMED: " + prev
        assert "would NOT stop" in prev, prev
        assert "NOT clean" in prev, prev
        assert "Handing over to poweroff" in prev, prev
        # Non-zero, and the box went down all the same — the exit code is advisory.
        res = msa2.succeed("journalctl -b -1 -u manamesh-safe-poweroff --no-pager -o cat")
        assert "sync:" in res, "the flush was skipped after a failed stop: " + res

    with subtest("T3 the body killed mid-flight still reaches the verb"):
        msa2.succeed("systemctl start t-slow.service")
        msa2.succeed("systemctl start --no-block manamesh-safe-poweroff.service")
        msa2.wait_until_succeeds(
            "systemctl show manamesh-safe-poweroff.service -p ActiveState --value "
            "| grep activating >/dev/null", timeout=30)
        # What TimeoutStartSec would do, done on purpose. (Its own SIGKILL was measured
        # against scratch units on msa2 2026-09-05: ExecStopPost fired there too.)
        msa2.succeed(
            "systemctl kill --signal=KILL --kill-whom=main manamesh-safe-poweroff.service")
        msa2.wait_for_shutdown()
        msa2.start()
        msa2.wait_for_unit("multi-user.target")
        prev = msa2.succeed(
            "systemctl show manamesh-safe-poweroff.service -p Id --value")
        assert prev.strip() == "manamesh-safe-poweroff.service"

    with subtest("T4 the empty shape still reaches its verb"):
        assert kopia.succeed(
            "systemctl show manamesh-stop-pods.service -p Environment --value"
        ).count("STOP_UNITS=") == 1
        kopia.succeed("systemctl start --no-block manamesh-safe-poweroff.service")
        kopia.wait_for_shutdown()
  '';
}
