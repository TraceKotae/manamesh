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
# THE LEVEL ([[reduce-log-noise]], 2026-11-25). Every NetBird client the estate runs logs
# warnings and errors only: this agent, each NixOS container's client (refused below at any
# other level) and each pod's sidecar (modules/service-pod.nix, "the sidecar's level"). At
# INFO they wrote about 40 % of msa2's journal text and more than half of nas's and kopia's,
# measured 2026-11-25, and the lines that matter drowned in them. What warn gives up: a
# connection to NetBird's management, signal or relay that drops still logs, but the line
# saying it came back is INFO; and the relay a client draws (`chosen home Relay server`) is
# INFO too — `netbird status -d` names it. To read more from one client for a while, raise it
# at runtime: `netbird-mesh debug log level info` on a host, `netbird-<client> …` inside a
# container (`nixos-container run <container> -- …`), `docker exec <svc>-sidecar netbird …` in a
# pod. NetBird keeps that only until the client restarts, which puts warn back.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.netbirdHost;
in {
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

  config = lib.mkMerge [ (lib.mkIf cfg.enable {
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
  })

  # "The level", above: every NetBird client declared on this host or in one of its containers,
  # whether or not the host runs the agent. A container whose clients cannot be read fails the
  # evaluation rather than passing it.
  {
    assertions =
      let
        clients =
          lib.mapAttrsToList (n: c: { where = "services.netbird.clients.${n}"; inherit (c) logLevel; })
            config.services.netbird.clients
          ++ lib.concatLists (lib.mapAttrsToList
            (cn: ct: lib.mapAttrsToList
              (n: c: { where = "containers.${cn}: services.netbird.clients.${n}"; inherit (c) logLevel; })
              ct.config.services.netbird.clients)
            config.containers);
        off = builtins.filter (c: c.logLevel != "warn") clients;
      in
      [{
        assertion = off == [ ];
        message = ''
          ${config.networking.hostName}: NetBird clients that do not log at "warn":
          ${lib.concatMapStringsSep "\n" (c: "  ${c.where}.logLevel = \"${c.logLevel}\"") off}
          Every NetBird client the estate runs logs warnings and errors only; at INFO they wrote
          about half of the boxes' journals (modules/netbird-host.nix, "The level"). Declare
          `logLevel = "warn";` on the client. To read more from one client while debugging, raise
          it at runtime (`netbird-<client> debug log level info`); its next restart puts warn back.
        '';
      }];
  }
  ];
}
