{
  description = "manamesh — NetBird meshnet of self-hosted services on NixOS (GitOps)";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-25.11";
    # Independent (no `follows`) — used ONLY to pull a fresher `netbird` than
    # 25.11 ships (0.60.2 lags upstream ~0.72 badly). See netbirdFromUnstable.
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    disko = { url = "github:nix-community/disko"; inputs.nixpkgs.follows = "nixpkgs"; };
    sops-nix = { url = "github:Mic92/sops-nix"; inputs.nixpkgs.follows = "nixpkgs"; };
  };
  outputs = { self, nixpkgs, nixpkgs-unstable, disko, sops-nix, ... }:
    let
      # Overlay ONLY `netbird` (not netbird-ui) from unstable. The stable module
      # is kept; netbird-host.nix sets ui.enable = false so the GUI wrapper (which
      # breaks against unstable netbird-ui) is never built.
      netbirdFromUnstable = _final: prev: {
        inherit (import nixpkgs-unstable { inherit (prev) system config; }) netbird;
      };
      mkHost = name: nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [
          { nixpkgs.overlays = [ netbirdFromUnstable ]; }
          disko.nixosModules.disko
          sops-nix.nixosModules.sops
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

      # `nix develop` — project tooling for the secrets workflow (declarative +
      # reproducible vs ad-hoc `nix shell`). YubiKey decrypt also needs pcscd at
      # the system level (handle the scdaemon/CCID gotcha when decrypting).
      devShells.x86_64-linux.default =
        let pkgs = nixpkgs.legacyPackages.x86_64-linux;
        in pkgs.mkShell {
          packages = with pkgs; [ sops age ssh-to-age age-plugin-yubikey jq ];
          shellHook = ''
            git config --local core.hooksPath .githooks 2>/dev/null || true
          '';
        };
    };
}
