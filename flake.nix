{
  description = "manamesh — NetBird meshnet of self-hosted services on NixOS (GitOps)";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-25.11";
    disko = { url = "github:nix-community/disko"; inputs.nixpkgs.follows = "nixpkgs"; };
  };
  outputs = { self, nixpkgs, disko, ... }:
    let
      mkHost = name: nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [
          disko.nixosModules.disko
          ./modules/base.nix
          ./modules/disko.nix
          ./modules/service-pod.nix
          ./modules/netbird-host.nix
          ./hosts/${name}/configuration.nix
        ];
      };
    in {
      nixosConfigurations = {
        msa2  = mkHost "msa2";
        nas   = mkHost "nas";
        kopia = mkHost "kopia";
      };
    };
}
