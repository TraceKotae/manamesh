/*
  tests/pod-image-load.nix — pods that load the same image at once all start
  ([[pod-image-load-race]], session 6 of [[press-one-run]]).

  Every pod unit's ExecStartPre checks for each of its images and loads the missing ones
  (modules/service-pod.nix `loadImages`). Pods that share an image start together, and on
  2026-09-13 four of them loaded the netbird sidecar at once: docker 29's containerd image
  store answered one `AlreadyExists` and that pod never started. The loader now takes one
  lock per image around the check and the load. The race itself is timing, so this test
  does not wait for luck: it holds the lock on purpose, and it counts loads, which the lock
  makes exact.

    T0  THE DAEMON IS MSA2'S KIND: the containerd image store, where the race was measured.
        A graph-driver daemon would make every check below say nothing about msa2.
    T1  A LOAD IN FLIGHT IS WAITED FOR: a stand-in holds the shared image's lock the way a
        unit mid-load does; four pod units started together each name the wait and stay
        activating; the image arrives, the holder is SIGKILLed rather than released, and all
        four start with `have` and no load of their own. The sidecar image, which none of
        them has either, is loaded exactly once between them.
    T2  STARTED TOGETHER, ROUND AFTER ROUND: both images removed, the four units started in
        one call — five times. Each image is loaded exactly once per round, nobody meets
        `AlreadyExists`, and every unit ends active. Before the lock, four units that all
        found an image missing loaded it four times; that count is what reds here.
    T3  THE OTHER BODY: a plain archive (the pullImage shape, not executable) takes the
        `docker load -i` branch under the same lock.
    T4  A LOAD THAT FAILS: the unit fails, the loader stops at the failed image, and the lock
        goes with it — the next attempt reaches its own load again instead of waiting.

  The sidecar is the real one: modules/service-pod.nix appends it to every pod, so building
  this test fetches its pullImage like any host build does.

  ⚠ WHAT THIS DOES NOT PROVE: that the estate's pods are all on this loader. They are by
  construction — every `manamesh-pod-*` unit's ExecStartPre is the one script the module
  writes, and no host overrides it (read 2026-09-14) — so there is no per-host declaration
  for an eval check to pin. The live half is msa2's journal at the first press that moves
  a shared image ([[press-one-run-proof]]).

  Not wired into `nix flake check` — the gate's runner has no KVM and a 3 GiB cap
  (tests/README.md).
*/
{ pkgs, lib, ... }:
let
  # The images' set as flake.nix makes it (modules/images-overlay.nix): the module refuses an
  # image without its mark, so the stand-ins are built from it, and the fake below carries it.
  imagePkgs = pkgs.extend (import ../modules/images-overlay.nix);
  shared = imagePkgs.dockerTools.streamLayeredImage {
    name = "t-shared";
    contents = [ pkgs.busybox ];
    config.Cmd = [ "${pkgs.busybox}/bin/sleep" "infinity" ];
  };
  tarball = imagePkgs.dockerTools.buildLayeredImage {
    name = "t-tarball";
    contents = [ pkgs.busybox ];
    config.Cmd = [ "${pkgs.busybox}/bin/sleep" "infinity" ];
  };
  # Not an archive at all: `docker load -i` refuses it.
  broken = (pkgs.writeText "t-broken.tar" "not an image archive\n") // {
    imageName = "t-broken";
    imageTag = "1";
    packageSet = "images";
  };
  sidecar = import ../modules/netbird-sidecar-image.nix { pkgs = imagePkgs; };
  ref = drv: "${drv.imageName}:${drv.imageTag}";

  standIn = dir: images: {
    enable = true;
    # The test decides when a pod starts; nothing starts one at boot.
    autoStart = false;
    inherit dir images;
  };
in
{
  name = "pod-image-load";

  nodes.machine = { ... }: {
    imports = [ ../modules/service-pod.nix ];
    _module.args.imagePkgs = imagePkgs;
    # Every image lands twice in the containerd store (content and unpacked snapshot).
    virtualisation.diskSize = 4096;
    virtualisation.memorySize = 2048;

    manamesh.pods =
      lib.genAttrs [ "a" "b" "c" "d" ] (_: standIn ./pod-image-load/shared [ shared ])
      // {
        e = standIn ./pod-image-load/tarball [ tarball ];
        broken = standIn ./pod-image-load/broken [ broken ];
      };
  };

  testScript = ''
    SHARED = "${ref shared}"
    SIDECAR = "${ref sidecar}"
    TARBALL = "${ref tarball}"
    BROKEN = "${ref broken}"
    LOCKS = "/run/manamesh-image-load"
    FLOCK = "${pkgs.util-linux}/bin/flock"
    FOUR = ["a", "b", "c", "d"]


    def unit(pod):
        return "manamesh-pod-" + pod + ".service"


    def all_four():
        return " ".join(unit(p) for p in FOUR)


    def run_log(pod):
        # The loader's lines from this run of the unit only: a unit started again keeps the
        # history of its earlier runs under the same name.
        inv = machine.succeed(
            "systemctl show -p InvocationID --value " + unit(pod)).strip()
        assert inv, "no invocation recorded for " + unit(pod) + " — its run is unread"
        text = machine.succeed(
            "journalctl --no-pager -o cat _SYSTEMD_INVOCATION_ID=" + inv)
        assert text.strip(), "an empty journal for " + unit(pod) + " — its run is unread"
        return text


    def loads(logs, image):
        return sum(t.count("loading " + image + "\n") for t in logs.values())


    machine.wait_for_unit("docker.service")

    with subtest("T0 the daemon stores images the way msa2's does"):
        status = machine.succeed("docker info --format '{{json .DriverStatus}}'")
        assert "io.containerd.snapshotter.v1" in status, \
            "not the containerd image store msa2 runs: " + status
        print(machine.succeed("docker version --format 'docker {{.Server.Version}}'"))
        for image in (SHARED, SIDECAR, TARBALL, BROKEN):
            machine.fail("docker image inspect -- " + image)

    with subtest("T1 a unit that finds another unit's load in flight waits for it"):
        lock = LOCKS + "/" + SHARED + ".lock"
        machine.succeed("mkdir -p " + LOCKS)
        # A unit mid-load, standing in: it holds the shared image's lock, and it is killed
        # later rather than released, the way TimeoutStartSec ends a load.
        machine.succeed("systemd-run --unit=t-holder " + FLOCK + " " + lock
                        + " ${pkgs.coreutils}/bin/sleep infinity")
        machine.wait_until_fails(FLOCK + " --nonblock " + lock + " true", timeout=60)

        machine.succeed("systemctl start --no-block " + all_four())
        # A unit that is going to wait says so the moment its loader starts; a minute of
        # silence means it went past the lock.
        for p in FOUR:
            machine.wait_until_succeeds(
                "journalctl --no-pager -o cat -u " + unit(p) + " | grep -xF 'waiting for "
                + SHARED + ": another unit holds its lock' >/dev/null", timeout=60)
        for p in FOUR:
            state = machine.succeed(
                "systemctl show -p ActiveState --value " + unit(p)).strip()
            assert state == "activating", unit(p) + " did not wait: " + state

        # The image arrives the way the winning unit would put it there; then the holder dies.
        machine.succeed("${shared} | docker load")
        machine.succeed("systemctl kill --signal=KILL t-holder.service")
        for p in FOUR:
            machine.wait_until_succeeds("systemctl is-active " + unit(p), timeout=240)

        logs = dict((p, run_log(p)) for p in FOUR)
        for p, text in logs.items():
            assert "have " + SHARED + "\n" in text, unit(p) + " never read the image: " + text
            assert "AlreadyExists" not in text, text
        assert loads(logs, SHARED) == 0, \
            "a unit loaded an image the lock holder had already put there: " + str(logs)
        assert loads(logs, SIDECAR) == 1, \
            "four units loaded the sidecar %d times, not once: %s" % (loads(logs, SIDECAR), logs)

    with subtest("T2 units started together load each image exactly once, every round"):
        for rnd in range(1, 6):
            machine.succeed("systemctl stop " + all_four())
            machine.succeed("docker rmi " + SHARED + " " + SIDECAR)
            machine.succeed("systemctl start --no-block " + all_four())
            for p in FOUR:
                machine.wait_until_succeeds("systemctl is-active " + unit(p), timeout=240)
            logs = dict((p, run_log(p)) for p in FOUR)
            for image in (SHARED, SIDECAR):
                n = loads(logs, image)
                assert n == 1, "round %d: %s was loaded %d times: %s" % (rnd, image, n, logs)
            assert not any("AlreadyExists" in t for t in logs.values()), logs
            waits = sum(t.count("waiting for ") for t in logs.values())
            print("round %d: each image loaded once, %d waits named" % (rnd, waits))

    with subtest("T3 a plain archive loads through docker load -i under the same lock"):
        machine.succeed("systemctl start " + unit("e"))
        text = run_log("e")
        assert "loading " + TARBALL + "\n" in text, text
        assert "Loaded image: " + TARBALL in text, text
        assert "have " + SIDECAR + "\n" in text, text

    with subtest("T4 a failed load fails its unit and takes its lock with it"):
        machine.fail("systemctl start " + unit("broken"), timeout=120)
        machine.succeed("systemctl is-failed " + unit("broken"))
        text = run_log("broken")
        assert "loading " + BROKEN + "\n" in text, text
        assert SIDECAR not in text, "the loader went on past a failed load: " + text
        # Released with the failure: the next attempt reaches its own load, never a wait.
        machine.fail("systemctl start " + unit("broken"), timeout=120)
        text = run_log("broken")
        assert "loading " + BROKEN + "\n" in text, text
        assert "waiting for" not in text, "a failed load left its lock held: " + text
  '';
}
