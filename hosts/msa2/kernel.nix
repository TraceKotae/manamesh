{ pkgs, ... }:
# msa2's kernel (ADR-0097): nixpkgs' newest line, not its default.
#
# msa2 is the one box with a bug a newer line fixes: the speech engine's model load needs
# 342981fff328 (hosts/msa2/dgpu.md), which is in 7.x and in no 6.18 release. This name follows the
# line, so the press moves it with no hand, and it never becomes a `throw` the way a short-lived
# line's own name does. nas and kopia cannot follow: ZFS refuses a line it does not know yet.
#
# The way back from a bad line is deleting the kernelPackages line. 6.18 is always there, and it
# still has the bug.
{
  boot.kernelPackages = pkgs.linuxPackages_latest;

  # A panic resets the box instead of sitting on the screen for ever, and so does a failed initrd,
  # which would otherwise wait in emergency mode (the shape the Pis' tryboot.nix drilled, and what
  # [[boot-counting]] found missing here). Behind one try at a generation
  # (docs/runbook-reboot-round.md) that reset lands on the generation before it, so a kernel that
  # panics needs nobody at the console.
  boot.kernelParams = [ "panic=10" "boot.panic_on_fail" ];
}
