{
  description = "manamesh — minimal blank NixOS baseline (post-OpenZiti)";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-25.11";
    disko = { url = "github:nix-community/disko"; inputs.nixpkgs.follows = "nixpkgs"; };
  };
  outputs = { self, nixpkgs, disko, ... }:
    let
      mk = name: device: nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [
          disko.nixosModules.disko
          ./disko.nix
          ./base.nix
          { networking.hostName = name; disko.devices.disk.main.device = device; }
        ];
      };
    in {
      nixosConfigurations = {
        msa2  = mk "msa2"  "/dev/nvme0n1";
        nas   = mk "nas"   "/dev/nvme0n1";
        kopia = mk "kopia" "/dev/nvme0n1";
      };
    };
}
