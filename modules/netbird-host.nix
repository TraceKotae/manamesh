# modules/netbird-host.nix — the host-level NetBird agent (ADR-0004 "host plane":
# NFS, backups, admin SSH over the overlay). Kernel WireGuard with the listen port
# PINNED to 51820 so the storage triangle can hole-punch through the router's single
# inter-subnet rule. This is distinct from the per-service sidecars (ADR-0003), which
# are containers on msa2 with their own mesh identities.
#
# Built on nixpkgs `services.netbird.clients.<name>`: declarative WG port + automated
# login via a setup-key file. We do NOT set `services.netbird.enable` (that would add a
# second "default" client on the same port) — defining the client is enough.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.netbirdHost;
in {
  options.manamesh.netbirdHost = {
    enable = lib.mkEnableOption "the host-level NetBird agent (overlay infra plane)";

    setupKeyFile = lib.mkOption {
      type = lib.types.str;
      description = ''
        Path to a file containing ONLY the raw setup key (not `NB_SETUP_KEY=…`),
        consumed by `netbird up --setup-key-file`. A sops secret in Phase 3;
        interim, a root-only file placed out-of-band on the host.
      '';
    };

    wireguardPort = lib.mkOption {
      type = lib.types.port;
      default = 51820;
      description = "Pinned WireGuard listen port (ADR-0004); must match the router's single-port rule.";
    };

    managementUrl = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      description = "Override the hosted default (api.netbird.io) only for a custom NetBird tenant.";
    };
  };

  config = lib.mkIf cfg.enable {
    # CLI-only: the GUI wrapper breaks against the unstable-netbird overlay (and
    # headless hosts don't need it). Required when `netbird` comes from unstable.
    services.netbird.ui.enable = false;

    services.netbird.clients.mesh = {
      port = cfg.wireguardPort;
      interface = "wt0";
      autoStart = true;
      hardened = true;
      openFirewall = true; # inbound UDP 51820 for hole-punching (underlay; ADR-0004)
      login = {
        enable = true;
        setupKeyFile = cfg.setupKeyFile;
      };
      environment = lib.optionalAttrs (cfg.managementUrl != null) {
        NB_MANAGEMENT_URL = cfg.managementUrl;
      };
    };
  };
}
