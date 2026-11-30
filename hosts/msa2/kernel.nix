{ pkgs, ... }:
# msa2's kernel (ADR-0097): nixpkgs' newest line, not its default.
#
# msa2 moved to it for a bug only a newer line fixed then: the speech engine's model load needs
# 342981fff328 (hosts/msa2/dgpu.md). 6.18 has carried it since 6.18.63, and the estate's 6.18 since
# the press of 2026-11-29; msa2 stays on the newest line by Daniel's call (ADR-0097's amendment of
# 2026-11-22). This name follows the line, so the press moves it with no hand, and it never becomes
# a `throw` the way a short-lived line's own name does. nas and kopia cannot follow: ZFS refuses a
# line it does not know yet.
#
# The way back from a bad line is deleting the kernelPackages line. 6.18 is always there, and it has
# neither of the card's two kernel faults: the speech fix is in it, and the read-around fault of 7.2
# and later (ADR-0098) never was.
{
  boot.kernelPackages = pkgs.linuxPackages_latest;

  # A panic resets the box instead of sitting on the screen for ever, and so does a failed initrd,
  # which would otherwise wait in emergency mode (the shape the Pis' tryboot.nix drilled, and what
  # [[boot-counting]] found missing here). Behind one try at a generation
  # (docs/runbook-reboot-round.md) that reset lands on the generation before it, so a kernel that
  # panics needs nobody at the console.
  boot.kernelParams = [ "panic=10" "boot.panic_on_fail" ];

  # A freeze resets the box too (ADR-0097, amendment 2026-11-05). systemd feeds the chipset's
  # SP5100 TCO watchdog, so a kernel that stops scheduling is reset when the timer runs out, and
  # behind one try it comes back on the generation before. Fired 2026-11-05: left unfed, msa2 reset
  # itself, and its next boot read "hardware watchdog timer expired". A hard lockup, one CPU stuck
  # with interrupts off, may leave PID 1 running on the others and the watchdog fed, so the NMI
  # watchdog (on by default) panics instead, and panic=10 resets.
  #
  # From about 4 s after the kernel starts: the driver loaded in the initrd puts the device there
  # when the system's systemd starts, and it takes it at once. The initrd's own systemd retries a
  # missing device only every 5 s (systemd's watchdog.c) and is gone after 3.5 s, so on a normal
  # boot it never takes it; an initrd that runs longer would.
  #
  # 10 minutes, not seconds: PID 1 arms recording-ingest.path's watch on /tank, a hard NFS mount, at
  # every reload, so while nas is away a reload can hold PID 1 inside NFS. A nas reboot must not
  # reset msa2; a freeze still ends in minutes rather than when someone walks to the box.
  boot.initrd.kernelModules = [ "sp5100_tco" ];
  boot.initrd.systemd.settings.Manager.RuntimeWatchdogSec = "10min";
  systemd.settings.Manager.RuntimeWatchdogSec = "10min";
  boot.kernel.sysctl."kernel.hardlockup_panic" = 1;
}
