/*
  tests/obsidianai-unit-tie.nix — the two-unit TIE for obsidianai's lane-1 migration, measured.

  The pod's entrypoint ran the API and the worker under one `wait -n`: if either died, both were
  restarted, and the worker only ever started after the API. app/obsidianai/units-tie.nix
  re-states that promise in systemd terms, and this test kills each half on purpose to prove the
  restatement holds — because the API's startup sweep is the only thing that requeues a job the
  worker died inside, and a half that comes back alone is exactly the failure that never reds.

  Two STUB units carry the tie (imported from the same file the container imports — one
  definition, two consumers) and log every start with a timestamp; the test reads those logs:

    T0  boot: the job queue is EMPTY the moment multi-user.target is active, while the worker's
        wrapper is still waiting — i.e. the worker's wait is no job. This is the property that
        broke twice on 2026-08-30: systemd signals READY when its boot job queue is empty, and
        NixOS configures a container's veth only after READY, so a start-pre that waits for the
        network deadlocks the container (a 90 s stall, then a quarantine). The stub worker
        waits 15 s INSIDE ExecStart, as the real one does; with the same wait in ExecStartPre
        this assertion fails.
    T1  boot: both active, the worker started AFTER the api (systemd's ActiveEnter stamps —
        After= orders unit dispatch; the real worker's own health/mesh waits run inside its
        main process, never before it).
    T2  the api is SIGKILLed: both start again, the worker after the api.
    T3  the worker is SIGKILLed: BOTH start again (the api's start count grows — that is the
        sweep running), the worker after the api.
    T4  `systemctl stop obsidianai-api`: the worker is stopped too.
    T5  `systemctl start obsidianai-api`: both up, worker after api.
    T6  `systemctl restart obsidianai-worker`: the api restarts too (PartOf on the api side).

  Not wired into `nix flake check` (tests/README.md says why); the pure-eval half is
  checks.obsidianai-invariants, which reads the tie back off the real container's units.
*/
{ pkgs, lib, ... }:
let
  tie = import ../app/obsidianai/units-tie.nix;
  # The api stub logs and sleeps. The worker stub first WAITS 15 s inside ExecStart — the shape
  # of the real worker's health/mesh loops — then logs its start: T0 reads the empty job queue
  # during that window, and every later scenario counts the log line as before.
  stub = name: pkgs.writeShellScript "stub-${name}" ''
    ${if name == "worker" then "${pkgs.coreutils}/bin/sleep 15" else ""}
    echo "${name}-start $(${pkgs.coreutils}/bin/date +%s%N)" >> /var/lib/tie/${name}.log
    exec ${pkgs.coreutils}/bin/sleep infinity
  '';
in
{
  name = "obsidianai-unit-tie";

  nodes.machine = { ... }: {
    systemd.tmpfiles.rules = [ "d /var/lib/tie 0755 root root -" ];
    systemd.slices.obsidianai.sliceConfig.MemoryMax = "4G";
    systemd.services.obsidianai-api = tie.api // {
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        Slice = "obsidianai.slice";
        ExecStart = stub "api";
        Restart = "always";
        RestartSec = "1s";
      };
    };
    # NOT wantedBy multi-user — the api's Wants is the worker's only pull at boot (container.nix
    # says why: the container's veth is configured after the inner boot signals READY).
    systemd.services.obsidianai-worker = tie.worker // {
      serviceConfig = {
        Slice = "obsidianai.slice";
        ExecStart = stub "worker";
        Restart = "always";
        RestartSec = "1s";
      };
    };
  };

  testScript = ''
    import time

    def starts(name):
        out = machine.execute(f"cat /var/lib/tie/{name}.log 2>/dev/null")[1]
        return [int(l.split()[1]) for l in out.splitlines() if l.strip()]

    def counts():
        return len(starts("api")), len(starts("worker"))

    def active_enter(unit):
        return int(machine.succeed(
            f"systemctl show {unit} -p ActiveEnterTimestampMonotonic --value").strip())

    def assert_worker_after_api():
        # systemd's OWN start stamps, not the stubs' `date` calls: After= orders the unit
        # dispatch, and a Type=simple api is "active" the instant it is forked — the first run
        # of this test compared the two scripts' clock reads and lost by 124 µs.
        a, w = active_enter("obsidianai-api.service"), active_enter("obsidianai-worker.service")
        assert w >= a, f"worker entered active at {w} µs, before the api's {a} µs"

    def wait_counts(min_api, min_worker, what):
        machine.wait_until_succeeds(
            f"test $(wc -l < /var/lib/tie/api.log) -ge {min_api} && "
            f"test $(wc -l < /var/lib/tie/worker.log) -ge {min_worker}", timeout=60)
        machine.wait_for_unit("obsidianai-api.service")
        machine.wait_for_unit("obsidianai-worker.service")
        print(f"=== {what}: api starts={counts()[0]} worker starts={counts()[1]} ===")

    machine.wait_for_unit("multi-user.target")

    with subtest("T0 boot: the worker's wait is no job — the queue is empty while it waits"):
        jobs = machine.succeed("systemctl list-jobs --no-legend").strip()
        print(f"=== T0 jobs right after multi-user: {jobs!r} ===")
        assert jobs == "", f"the boot transaction still has jobs — a container would not be READY:\n{jobs}"
        st = machine.succeed("systemctl is-active obsidianai-worker.service").strip()
        assert st == "active", f"worker is {st}, not active — its wait is running as a job"
        logged = machine.execute("test -s /var/lib/tie/worker.log")[0] == 0
        print(f"=== T0 worker active={st}, start logged yet={logged} (expect False: still waiting) ===")
        assert not logged, "the worker's wait finished before T0 looked — shorten the check, the property was not observed"

    with subtest("T1 boot: both active, worker after api"):
        wait_counts(1, 1, "T1")
        assert_worker_after_api()
        print(machine.succeed("systemctl show obsidianai-worker.service -p Requires -p After -p PartOf -p BindsTo"))
        print(machine.succeed("systemctl show obsidianai-api.service -p Wants -p PartOf"))

    with subtest("T2 api SIGKILLed: both restart, worker after api"):
        a0, w0 = counts()
        machine.succeed("systemctl kill -s KILL obsidianai-api.service")
        wait_counts(a0 + 1, w0 + 1, "T2")
        assert_worker_after_api()

    with subtest("T3 worker SIGKILLed: BOTH restart (the sweep runs), worker after api"):
        a0, w0 = counts()
        machine.succeed("systemctl kill -s KILL obsidianai-worker.service")
        wait_counts(a0 + 1, w0 + 1, "T3")
        assert_worker_after_api()

    with subtest("T4 stop the api: the worker stops with it"):
        machine.succeed("systemctl stop obsidianai-api.service")
        time.sleep(2)
        st = machine.execute("systemctl is-active obsidianai-worker.service")[1].strip()
        print(f"=== T4 worker state after api stop: {st} ===")
        assert st in ("inactive", "failed"), f"worker still {st} after the api was stopped"

    with subtest("T5 start the api: both up, worker after api"):
        a0, w0 = counts()
        machine.succeed("systemctl start obsidianai-api.service")
        wait_counts(a0 + 1, w0 + 1, "T5")
        assert_worker_after_api()

    with subtest("T6 restart the worker: the api restarts too"):
        a0, w0 = counts()
        machine.succeed("systemctl restart obsidianai-worker.service")
        wait_counts(a0 + 1, w0 + 1, "T6")
        assert_worker_after_api()

    print("=== VERDICT: the tie holds in all six scenarios ===")
  '';
}
