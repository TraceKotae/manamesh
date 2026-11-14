# modules/estate-off.nix — the estate's shutdown onto a flake host (ADR-0026 and its amendments
# of 2026-11-14, [[fleet-off-button]]). The user, its two words and its scoped sudo are
# estate-lib's estate-off.nix, which nixci, probepi and wallbee take too; this file hands it the
# two things that are this estate's:
#
#   the runner's key   read out of the order (control/estate-off/order.json, `runner.key`): the
#                      public half of the key forgebee's run logs in with. Its private half was
#                      born on forgebee and exists nowhere else.
#   what `off` means   on a host that runs services, the prepared stop: `off` starts
#                      manamesh-safe-poweroff.service without waiting (modules/safe-stop.nix) —
#                      every service stopped, the wall and the pager dropped, a flush, and a
#                      poweroff that the unit's ExecStopPost carries whatever the stop did.
#
# It replaced modules/reaper-target.nix, the retired reaper's user. ⚠ The retired user's uid stays
# recorded in each box's /var/lib/nixos/uid-map, and NixOS never hands a recorded uid to a new
# user: on msa2 that uid, 1000, is also the number several containers' data is owned by
# (hosts/msa2/services.nix), and it now belongs to no login.
#
# Reading it on a box — `ready` changes nothing, so the lane may be tried:
#
#   cat /etc/ssh/authorized_keys.d/estate-off      # the one key and its forced command
#   sudo -l -U estate-off                          # the one command sudo allows it
#   sudo -u estate-off env SSH_ORIGINAL_COMMAND=ready estate-off-dispatch
#
# and from forgebee, as the run itself logs in: `sudo systemctl start estate-off-check`, whose
# journal names a box that would not take its shutdown (forgebee's README).
{ estate-lib, ... }:
let
  order = builtins.fromJSON (builtins.readFile ../control/estate-off/order.json);
in
{
  imports = [ "${estate-lib}/estate-off.nix" ];

  manamesh.estateOff = {
    enable = true;
    authorizedKey = order.runner.key or (throw
      "estate-off: control/estate-off/order.json names no runner.key — the public half of the key forgebee's run logs in with (forgebee: sudo cat /var/lib/estate-off/id_ed25519.pub)");
    # estate-lib refuses the build of a host that does not declare this unit.
    offUnit = "manamesh-safe-poweroff.service";
  };
}
