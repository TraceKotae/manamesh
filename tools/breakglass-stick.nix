# tools/breakglass-stick.nix — the offline live image the break-glass key is made and used on.
#
# A machine booted from this stick mounts no disk and joins no network: it runs from memory,
# asks for no address, and carries `age`, `sops` and the ceremony script
# (tools/breakglass-ceremony.sh, on the PATH as `breakglass`). Power-off forgets everything.
# The stick holds no secret, so it is not kept: it is built again from the repo's own
# nixpkgs pin the day it is needed (ADR-0009).
#
#   nix build -f tools/breakglass-stick.nix                       # from the repo root
#   nix build -f tools/breakglass-stick.nix --arg drillFile ./secrets/hello.yaml
#       the same image with one sops file aboard at /etc/breakglass/drill.yaml for
#       `breakglass drill` — ciphertext only, so it travels the way the repo does
#   sudo dd if=result/iso/<name>.iso of=/dev/<the stick> bs=4M conv=fsync status=progress
#
# Not a flake output, on purpose: `nix flake check` evaluates every output on the gate, and
# a whole live system is a second NixOS eval the gate has no use for.
{ drillFile ? null }:
let
  lock = builtins.fromJSON (builtins.readFile ../flake.lock);
  nixpkgs = builtins.fetchTree lock.nodes.${lock.nodes.root.inputs.nixpkgs}.locked;

  stick = import "${nixpkgs}/nixos/lib/eval-config.nix" {
    system = "x86_64-linux";
    modules = [
      "${nixpkgs}/nixos/modules/installer/cd-dvd/installation-cd-minimal.nix"
      ({ pkgs, lib, ... }: {
        environment.systemPackages = [
          # writeShellApplication runs shellcheck over the script at build time, so a stick
          # cannot be written with a script that does not pass it.
          (pkgs.writeShellApplication {
            name = "breakglass";
            runtimeInputs = with pkgs; [ age sops iproute2 coreutils gnugrep gnused ];
            text = builtins.readFile ./breakglass-ceremony.sh;
          })
          pkgs.age
          pkgs.sops
          # for `breakglass with-key tools/sops-rekey.sh …` against a copy of a repo
          pkgs.git
        ];
        environment.etc = lib.optionalAttrs (drillFile != null) {
          "breakglass/drill.yaml".source = drillFile;
        };

        # No network, by construction: nothing asks for an address, nothing joins a wireless
        # network and nothing listens, so a cable left in changes nothing. The script
        # refuses a machine that has an address anyway — this is the default, that the rule.
        networking.useDHCP = lib.mkForce false;
        networking.wireless.enable = lib.mkForce false;
        networking.networkmanager.enable = lib.mkForce false;
        services.openssh.enable = lib.mkForce false;

        # The key is read off a plate and typed back: a large console font, and the layout
        # of the keyboards it is typed on (`sudo loadkeys us` for another one).
        console = {
          earlySetup = true;
          packages = [ pkgs.terminus_font ];
          font = "ter-v24n";
          keyMap = "de";
        };

        services.getty.helpLine = lib.mkForce ''

          This is the break-glass stick. It runs from memory: no disk, no network.

              breakglass make                 make a new key and check its copies
              breakglass drill FILE           prove that a copy opens a sops file
                                              (/etc/breakglass/drill.yaml when one is aboard)
              breakglass with-key COMMAND     use the key: the recovery itself

          Keyboard layout: German. For another keyboard:  sudo loadkeys us
          When done:  sudo poweroff
        '';

        # zstd instead of the default xz: the image is built the day it is used, and nobody
        # is waiting for the smallest possible file.
        isoImage.squashfsCompression = "zstd -Xcompression-level 6";
      })
    ];
  };
in
# The config rides along so the claims above can be read back from the build itself:
#   nix eval -f tools/breakglass-stick.nix config.networking.useDHCP
stick.config.system.build.isoImage // { inherit (stick) config; }
