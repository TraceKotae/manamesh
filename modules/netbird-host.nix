# modules/netbird-host.nix — the host-level NetBird agent (ADR-0004 "host plane":
# NFS, backups, admin SSH over the overlay). Kernel WireGuard with the listen port
# PINNED to 51820 so the storage triangle can hole-punch through the router's single
# inter-subnet rule. Distinct from the per-service sidecars (ADR-0003).
#
# The setup key is a per-host sops secret (secrets/hosts/<host>.yaml: netbird_setup_key)
# decrypted at activation by the host's own SSH->age key (ADR-0009). Login enrolls a
# fresh host; once enrolled the host reconnects from persisted state and login no-ops.
# (One-off keys are spent at first use and a host's SSH->age key changes on reinstall,
# so the sops'd key is for the current host, not hands-off disaster recovery.)
#
# THE LEVEL ([[reduce-log-noise]]). Every NetBird client the estate runs logs warnings and
# errors only — in this repo this agent, each NixOS container's client and each pod's sidecar
# (modules/service-pod.nix, "the sidecar's level"). The rule, why it holds, what warn gives up
# and how to read more from one client while debugging live once for the estate, in
# estate-lib's netbird-level.nix, which this module imports for every flake host: it refuses a
# client on the host or in one of its containers at any other level, whether or not the host
# runs the agent.
{ config, lib, pkgs, estate-lib, ... }:
let
  cfg = config.manamesh.netbirdHost;
in {
  imports = [ "${estate-lib}/netbird-level.nix" ]; # "The level", above

  options.manamesh.netbirdHost = {
    enable = lib.mkEnableOption "the host-level NetBird agent (overlay infra plane)";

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

    hardened = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Run the agent sandboxed as a non-root user (upstream `hardened`). The sandbox
        cannot bind :53 or program systemd-resolved (D-Bus/polkit denies the non-root
        user), so a host that must RESOLVE mesh names (split-DNS) needs `false` — the
        agent then runs as root, the same posture as nixmain's stock client. Keep
        `true` wherever host-side mesh DNS isn't needed (nas/kopia).
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    services.netbird.ui.enable = false;

    # Per-host setup key from sops, decrypted via the host's SSH->age key (ADR-0009).
    sops.secrets.netbird_setup_key.sopsFile = ../secrets/hosts/${config.networking.hostName}.yaml;

    services.netbird.clients.mesh = {
      port = cfg.wireguardPort;
      interface = "wt0";
      logLevel = "warn"; # "The level", above
      autoStart = true;
      hardened = cfg.hardened;
      openFirewall = true; # inbound UDP 51820 for hole-punching (ADR-0004)
      login = {
        enable = true;
        setupKeyFile = config.sops.secrets.netbird_setup_key.path;
      };
      environment = lib.optionalAttrs (cfg.managementUrl != null) {
        NB_MANAGEMENT_URL = cfg.managementUrl;
      };
    };
  };
}
