/*
  tests/estate-off.nix — the estate's shutdown onto a box, on machines that may be destroyed
  ([[fleet-off-button]], ADR-0026's amendments of 2026-11-14).

  What cannot be tried on the estate is tried here: the word that powers a box off, and the
  switch that takes the reaper's user off a box. estate-lib's own test (estate-off-test.nix)
  fires the dispatch against a sudo and a systemctl that only record; this one puts real
  sshd, real sudo and real systemd under it.

    T1  THE SWAP IN ONE SWITCH. A box as the estate ran it until 2026-11-14 — a `reaper`
        user that lingers, its user manager running — is switched to one without that user
        and with `estate-off`. A switch that meets a user manager on its way down has
        failed and rolled back before (estate-lib reboot-lane.nix, kopia 2026-08-23), so
        the switch's own exit status is the first thing read; then nothing failed, the
        reaper's linger is gone, its uid stays recorded and is not handed to the new user.
        The switch back and the switch again are read the same way.
    T2  READY changes nothing: one login over ssh answers `ready <host>`, and the box is
        up afterwards. The question it asks sudo is a real one: sudo allows this user the
        box's own poweroff and refuses it any other.
    T3  ANY OTHER WORD, OR NONE, is refused by name with exit 2, and the box is up
        afterwards — so the runner's key may be tried against a box.
    T4  OFF, on a box whose poweroff is a unit (the flake hosts' prepared stop): the unit
        runs — it leaves a mark the next boot reads — and the box goes dark.
    T5  OFF, on a plain box: it goes dark.

  The key pair is nixpkgs' own test pair, so no private key lives in this repo.
*/
{ estate-lib }:
{ pkgs, lib, ... }:
let
  keys = import "${pkgs.path}/nixos/tests/ssh-keys.nix" pkgs;
  runnerKey = keys.snakeOilEd25519PublicKey;
  systemctl = "/run/current-system/sw/bin/systemctl";
  prepared = "${systemctl} start --no-block manamesh-safe-poweroff.service";
  mark = "/var/lib/estate-off-test-mark";
in
{
  name = "estate-off";

  nodes.box = { config, lib, pkgs, ... }: {
    imports = [ "${estate-lib}/estate-off.nix" ];
    # true: the box as it ran until the swap. The specialisation `after` is the swap.
    options.test.reaper = lib.mkOption { type = lib.types.bool; default = true; };
    config = lib.mkMerge [
      {
        services.openssh.enable = true;
        # A stand-in for modules/safe-stop.nix's unit, which tests/safe-stop.nix proves by
        # itself: it leaves a mark on the disk and powers the box off.
        systemd.services.manamesh-safe-poweroff = {
          path = [ pkgs.coreutils pkgs.systemd ];
          serviceConfig.Type = "oneshot";
          script = ''
            echo prepared > ${mark}
            sync
            systemctl --no-block poweroff
          '';
        };
        specialisation.after.configuration.test.reaper = lib.mkForce false;
      }
      # The reaper's user as modules/reaper-target.nix declared it on every flake host.
      (lib.mkIf config.test.reaper {
        users.users.reaper = {
          isNormalUser = true;
          shell = pkgs.bash;
          linger = true;
          openssh.authorizedKeys.keys = [ ''restrict,command="sudo ${prepared}" ${runnerKey}'' ];
        };
        security.sudo.extraRules = [{
          users = [ "reaper" ];
          commands = [{ command = prepared; options = [ "NOPASSWD" ]; }];
        }];
      })
      (lib.mkIf (!config.test.reaper) {
        manamesh.estateOff = {
          enable = true;
          authorizedKey = runnerKey;
          offUnit = "manamesh-safe-poweroff.service";
        };
      })
    ];
  };

  nodes.plain = { ... }: {
    imports = [ "${estate-lib}/estate-off.nix" ];
    services.openssh.enable = true;
    manamesh.estateOff = { enable = true; authorizedKey = runnerKey; };
  };

  nodes.runner = { ... }: { };

  testScript = ''
    # -n -T: no input and no terminal, as the run and its check log in. ⚠ Without them a login
    # that sends no word hangs this test for ever: the driver's own shell sits on a console, ssh
    # takes that console for its terminal, and the driver never reads its answer again (seen
    # 2026-11-14, twice) — a fault of the harness, and nothing a box does.
    ssh = ("ssh -n -T -i /root/key -o BatchMode=yes -o StrictHostKeyChecking=no "
           "-o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 -o LogLevel=ERROR ")

    start_all()
    box.wait_for_unit("multi-user.target")
    plain.wait_for_unit("multi-user.target")
    runner.wait_for_unit("multi-user.target")
    runner.succeed("install -m 600 ${keys.snakeOilEd25519PrivateKey} /root/key")

    def nothing_failed(machine):
        failed = machine.succeed("systemctl --failed --no-legend --plain").strip()
        assert failed == "", f"failed units: {failed}"

    with subtest("T1 the swap in one switch"):
        base = box.succeed("readlink -f /run/current-system").strip()
        after = box.succeed("readlink -f /run/current-system/specialisation/after").strip()
        uid = box.succeed("id -u reaper").strip()
        box.wait_until_succeeds("test -e /var/lib/systemd/linger/reaper")
        box.wait_for_unit(f"user@{uid}.service")
        runner.fail(ssh + "estate-off@box ready")  # no such user yet: the run's key is refused

        for turn in ("the swap", "the swap again after the way back"):
            print(box.succeed(f"{after}/bin/switch-to-configuration test 2>&1"))
            nothing_failed(box)
            box.fail("id reaper")
            box.fail("test -e /var/lib/systemd/linger/reaper")
            box.succeed(f"grep -q '\"reaper\":{uid}[,}}]' /var/lib/nixos/uid-map")
            new = box.succeed("id -u estate-off").strip()
            assert new != uid, f"{turn}: estate-off was handed the reaper's uid {uid}"
            box.wait_until_succeeds("test -e /var/lib/systemd/linger/estate-off")
            box.wait_for_unit(f"user@{new}.service")
            # A switch with nothing to change, with the removed user's manager possibly still up.
            print(box.succeed(f"{after}/bin/switch-to-configuration test 2>&1"))
            nothing_failed(box)
            if turn == "the swap":
                print(box.succeed(f"{base}/bin/switch-to-configuration test 2>&1"))
                nothing_failed(box)
                assert box.succeed("id -u reaper").strip() == uid, "the reaper did not get its uid back"

    with subtest("T2 ready changes nothing"):
        said = runner.succeed(ssh + "estate-off@box ready").strip()
        assert said == "ready box", said
        box.succeed("sudo -u estate-off sudo -n -l ${prepared}")
        box.fail("sudo -u estate-off sudo -n -l ${systemctl} poweroff")
        box.fail("sudo -u estate-off sudo -n ${systemctl} poweroff")
        box.succeed("test ! -e ${mark}")
        assert runner.succeed(ssh + "estate-off@plain ready").strip() == "ready plain"
        plain.succeed("sudo -u estate-off sudo -n -l ${systemctl} poweroff")
        plain.fail("sudo -u estate-off sudo -n -l ${prepared}")

    with subtest("T3 any other word, or none, is refused"):
        for word in ["", "true", "status", "OFF", "off now", "ready; off", "sh"]:
            rc, out = runner.execute(ssh + f"estate-off@box '{word}' 2>&1")
            assert rc == 2 and "rejected request" in out, f"'{word}' -> exit {rc}: {out}"
        box.succeed("test ! -e ${mark}")
        nothing_failed(box)

    with subtest("T4 off, where the poweroff is a unit"):
        runner.execute(ssh + "estate-off@box off")
        box.wait_for_shutdown()
        box.start()
        box.wait_for_unit("multi-user.target")
        assert box.succeed("cat ${mark}").strip() == "prepared", "the box went down, and not through its unit"

    with subtest("T5 off, on a plain box"):
        runner.execute(ssh + "estate-off@plain off")
        plain.wait_for_shutdown()
  '';
}
