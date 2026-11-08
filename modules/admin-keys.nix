# modules/admin-keys.nix — the two admin stations' SSH keys (ADR-0089), kept in one place.
#
# Not a module: a plain list. modules/base.nix gives it to root on the three flake hosts, and
# tools/installer-stick.nix to root on a box booted from the installer stick. Why the keys are
# passphrase-less, what guards each, and how a lost one is revoked: modules/base.nix, at the
# import.
[
  "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILBnQGQv6COYBStsceXIwuGEFytR/IL8XRC/S0iMISAC daniel@mainpc"
  "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFavEqpfs82SJX0l+uRmcezwtXMOUIV+l2MehZW8VbrG daniel@nixsurfer"
]
