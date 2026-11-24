/*
  tests/ci-images-load.nix — the CI tool images' loader loads only what docker lacks
  ([[ci-images-load-skip]], session 2 of [[msa2-unneeded-writes]]).

  hosts/msa2/ci-images.nix runs at every converge and used to load every image every time:
  1.83 GiB to msa2's disk per run, 73 runs in one boot while the images moved three times. It
  now keeps a receipt per image — the store path it loaded and the id docker gave the tag —
  and loads only when the receipt names another store path or docker's tag no longer resolves
  to that id. The tags are fixed, so this is the case the pod loader's skip cannot cover: a
  new image under the same name. Every converge here is a real `switch-to-configuration`
  between specialisations, the path a landing takes, and the witness of a load is docker's
  own: a load re-stamps the tag's LastTagTime, a skip leaves it alone.

    T0  THE DAEMON IS MSA2'S KIND, AND THE BOOT LOADED ALL THREE: the containerd image store;
        the boot's run (wantedBy multi-user.target) loads each image, writes each receipt
        with the id docker shows, and renders one keep-set line per image — two of them
        share a name, as `forge-gate:nix` and `forge-gate:nixci-gate` do.
    T1  A CONVERGE THAT MOVES NO IMAGE LOADS NONE: the same system switched again; the run
        names each image `have`, and docker re-stamps none of them.
    T2  A MOVED IMAGE UNDER ITS FIXED TAG LOADS ALONE: the tag now answers with the new
        image, its receipt names the new store path, and docker re-stamped that tag alone —
        the positive control that makes T1's "re-stamped none" mean something.
    T3  BACK AGAIN: the rollback loads the old image, and the tag answers with it.
    T4  THE DAEMON DECIDES, NOT THE RECEIPT: the tag moved under a receipt that still names
        it (an older loader's rollback), the image removed under its receipt (a hand rmi —
        and the plain-archive body, `docker load -i`), the receipt itself gone: each loads.
    T5  A FAILED LOAD FAILS THE SWITCH, STOPS THERE AND LEAVES NO RECEIPT; the next
        converge runs it again and finds every image held.

  ⚠ WHAT THIS DOES NOT PROVE: the bytes. The VM shows a skip loads nothing; what a run writes
  to msa2's disk is read on the box after the landing (docker.service's io.stat), in
  [[ci-images-load-skip]]'s Log.

  Not wired into `nix flake check` — the gate's runner has no KVM and a 3 GiB cap
  (tests/README.md). The declaration half is the module's own assertion, which every build of
  msa2 evaluates.
*/
{ pkgs, lib, ... }:
let
  # The images' set as flake.nix makes it (modules/images-overlay.nix): the module refuses an
  # image without its mark, so the stand-ins are built from it, and the fake below carries it.
  imagePkgs = pkgs.extend (import ../modules/images-overlay.nix);
  # One name, one fixed tag, two images: a recipe that moved.
  tool = marker: imagePkgs.dockerTools.streamLayeredImage {
    name = "t-tool";
    tag = "ci";
    contents = [ pkgs.busybox (pkgs.writeTextDir "marker" "${marker}\n") ];
    config.Cmd = [ "${pkgs.busybox}/bin/cat" "/marker" ];
  };
  toolA = tool "a";
  toolB = tool "b";
  # The same name under a second tag.
  twin = imagePkgs.dockerTools.streamLayeredImage {
    name = "t-tool";
    tag = "twin";
    contents = [ pkgs.busybox ];
    config.Cmd = [ "${pkgs.busybox}/bin/true" ];
  };
  # A plain archive, the pullImage body: not executable, so `docker load -i`.
  tarball = imagePkgs.dockerTools.buildLayeredImage {
    name = "t-tarball";
    tag = "ci";
    contents = [ pkgs.busybox ];
    config.Cmd = [ "${pkgs.busybox}/bin/true" ];
  };
  # Not an archive at all: `docker load -i` refuses it.
  broken = (pkgs.writeText "t-broken.tar" "not an image archive\n") // {
    imageName = "t-broken";
    imageTag = "ci";
    packageSet = "images";
  };
in
{
  name = "ci-images-load";

  nodes.machine = { ... }: {
    imports = [ ../hosts/msa2/ci-images.nix ];
    virtualisation.docker.enable = true;
    # Every image lands twice in the containerd store (content and unpacked snapshot).
    virtualisation.diskSize = 2048;
    virtualisation.memorySize = 1536;

    manamesh.ciImages = [ toolA twin tarball ];
    specialisation.moved.configuration.manamesh.ciImages = lib.mkForce [ toolB twin tarball ];
    specialisation.broken.configuration.manamesh.ciImages =
      lib.mkForce [ broken toolA twin tarball ];
  };

  testScript = ''
    TOOL = "t-tool:ci"
    TWIN = "t-tool:twin"
    TARBALL = "t-tarball:ci"
    BROKEN = "t-broken:ci"
    ALL = sorted([TOOL, TWIN, TARBALL])
    PATHS = {TOOL: "${toolA}", TWIN: "${twin}", TARBALL: "${tarball}"}
    TOOL_B = "${toolB}"
    UNIT = "manamesh-ci-images.service"
    RECEIPTS = "/var/lib/manamesh-ci-images"
    BOOTED = "/run/booted-system"


    def receipt_path(ref):
        return RECEIPTS + "/" + ref.replace("/", "_").replace(":", "_")


    def cursor():
        out = machine.succeed("journalctl -n 0 --show-cursor --no-pager")
        assert "cursor: " in out, "no journal cursor — every read after it would be unread"
        return out.strip().split("cursor: ", 1)[1]


    def run_since(c):
        # The loader's own lines after the cursor: `have REF` and `loading REF`, one per image.
        text = machine.succeed(
            "journalctl --no-pager -o cat -u " + UNIT + " --after-cursor='" + c + "'")
        verbs = {"loading": [], "have": []}
        for line in text.splitlines():
            for verb in verbs:
                if line.startswith(verb + " "):
                    verbs[verb].append(line[len(verb) + 1:])
        verbs = dict((k, sorted(v)) for k, v in verbs.items())
        assert verbs["loading"] or verbs["have"], \
            "no run of " + UNIT + " after the cursor — it is unread: " + text
        return verbs


    def switch(system, ok=True):
        c = cursor()
        cmd = system + "/bin/switch-to-configuration test"
        if ok:
            machine.succeed(cmd)
        else:
            machine.fail(cmd)
        return run_since(c)


    def start(ok=True):
        c = cursor()
        if ok:
            machine.succeed("systemctl start " + UNIT)
        else:
            machine.fail("systemctl start " + UNIT)
        return run_since(c)


    def image_id(ref):
        return machine.succeed("docker image inspect --format '{{.Id}}' -- " + ref).strip()


    def stamped(ref):
        return machine.succeed(
            "docker image inspect --format '{{.Metadata.LastTagTime}}' -- " + ref).strip()


    def receipt(ref):
        return machine.succeed("cat " + receipt_path(ref)).strip()


    def says(ref):
        return machine.succeed("docker run --rm --network none " + ref).strip()


    machine.wait_for_unit("multi-user.target")

    with subtest("T0 the daemon is msa2's kind, and the boot loaded all three"):
        status = machine.succeed("docker info --format '{{json .DriverStatus}}'")
        assert "io.containerd.snapshotter.v1" in status, \
            "not the containerd image store msa2 runs: " + status
        assert machine.succeed(
            "systemctl show -p Result --value " + UNIT).strip() == "success"
        text = machine.succeed("journalctl --no-pager -o cat -b -u " + UNIT)
        loaded = sorted(l[len("loading "):] for l in text.splitlines() if l.startswith("loading "))
        assert loaded == ALL, "the boot's run loaded " + str(loaded) + ": " + text
        assert "have " not in text, text
        for ref in ALL:
            assert receipt(ref) == PATHS[ref] + " " + image_id(ref), (ref, receipt(ref))
        assert says(TOOL) == "a"
        env = machine.succeed("systemctl show -p Environment --value " + UNIT).split()
        for line in ("T_TOOL_CI_IMAGE=t-tool:ci", "T_TOOL_TWIN_IMAGE=t-tool:twin",
                     "T_TARBALL_CI_IMAGE=t-tarball:ci"):
            assert line in env, "a keep-set line is missing: " + line + " — " + str(env)

    with subtest("T1 a converge that moves no image loads none"):
        stamps = dict((r, stamped(r)) for r in ALL)
        receipts = dict((r, receipt(r)) for r in ALL)
        verbs = switch(BOOTED)
        assert verbs == {"loading": [], "have": ALL}, verbs
        for r in ALL:
            assert stamped(r) == stamps[r], r + " was re-stamped by a converge that moved nothing"
            assert receipt(r) == receipts[r], r

    with subtest("T2 a moved image under its fixed tag loads alone, and the tag follows"):
        stamps = dict((r, stamped(r)) for r in ALL)
        verbs = switch(BOOTED + "/specialisation/moved")
        assert verbs == {"loading": [TOOL], "have": sorted([TWIN, TARBALL])}, verbs
        assert says(TOOL) == "b", "the fixed tag did not follow the moved image"
        assert receipt(TOOL) == TOOL_B + " " + image_id(TOOL), receipt(TOOL)
        assert stamped(TOOL) != stamps[TOOL], \
            "docker did not re-stamp a tag it loaded — T1's witness would be blind"
        for r in (TWIN, TARBALL):
            assert stamped(r) == stamps[r], r

    with subtest("T3 back again: the rollback loads the old image and the tag follows it"):
        verbs = switch(BOOTED)
        assert verbs == {"loading": [TOOL], "have": sorted([TWIN, TARBALL])}, verbs
        assert says(TOOL) == "a"
        assert receipt(TOOL) == PATHS[TOOL] + " " + image_id(TOOL), receipt(TOOL)

    with subtest("T4 the daemon decides, not the receipt"):
        # The tag moved under a receipt that still names it: what a loader older than the
        # receipts does on a rollback.
        machine.succeed("docker tag " + TWIN + " " + TOOL)
        verbs = start()
        assert verbs == {"loading": [TOOL], "have": sorted([TWIN, TARBALL])}, verbs
        assert says(TOOL) == "a"
        # The image removed under its receipt: a hand rmi. The archive body loads with -i.
        machine.succeed("docker rmi " + TARBALL)
        verbs = start()
        assert verbs == {"loading": [TARBALL], "have": sorted([TOOL, TWIN])}, verbs
        assert receipt(TARBALL) == PATHS[TARBALL] + " " + image_id(TARBALL), receipt(TARBALL)
        # The receipt itself gone.
        machine.succeed("rm " + receipt_path(TWIN))
        verbs = start()
        assert verbs == {"loading": [TWIN], "have": sorted([TOOL, TARBALL])}, verbs
        assert receipt(TWIN) == PATHS[TWIN] + " " + image_id(TWIN), receipt(TWIN)

    with subtest("T5 a failed load fails the switch, stops there and leaves no receipt"):
        verbs = switch(BOOTED + "/specialisation/broken", ok=False)
        assert verbs == {"loading": [BROKEN], "have": []}, \
            "the loader went on past a failed load: " + str(verbs)
        machine.succeed("systemctl is-failed " + UNIT)
        machine.fail("test -e " + receipt_path(BROKEN))
        machine.fail("test -e " + receipt_path(BROKEN) + ".new")
        verbs = switch(BOOTED)
        assert verbs == {"loading": [], "have": ALL}, verbs
        assert machine.succeed(
            "systemctl show -p Result --value " + UNIT).strip() == "success"
  '';
}
