# hosts/msa2/omada-stats.nix — export the Omada network's stats as JSON (wallpi hub card).
#
# The hub dashboard's Omada card needs two things the controller will NOT give you from
# one place, so this module wires up two different sources:
#
#   1. Inventory + health  <- the OC200's Open API (client_credentials), 192.168.0.2.
#      Devices (cpu/mem/uptime/status), client counts, PoE draw, gateway temperature.
#
#   2. WAN throughput      <- SNMPv3 on the GATEWAY, 192.168.28.1.
#      NO Omada Open API version exposes live throughput — verified endpoint-by-endpoint
#      on controller 5.14.26.23 AND 6.2.14.11 (the `dashboard/isp-load` series returns
#      points containing only `time`; gateway detail is config-only). SNMP is the only
#      route to "how much traffic right now".
#
# ⭐ TWO ADDRESSING TRAPS, both msa2-side and both invisible from the router:
#
#   * SNMP targets **192.168.28.1**, not 192.168.0.1. The ER7412-M2 answers on every
#     subnet it serves, and msa2 must use its OWN subnet's gateway — because msa2's
#     Docker bridge br-c02d02e60efa holds 192.168.0.1 as a *local* address
#     (`local 192.168.0.1 ... scope host`). Packets to 192.168.0.1 are delivered to msa2
#     itself; a route cannot fix it, since the local table always wins. Pinging it
#     "succeeds" in 0.04ms, which makes this trap look like success.
#
#   * The controller at 192.168.0.2 needs the /32 route below. That address is on-link
#     on the same Docker bridge, where `vault-sidecar` answers ARP for it — msa2 gets
#     its own nginx 404 instead of the controller. Unlike 192.168.0.1 this IS fixable:
#     a /32 beats the bridge's /20 by longest-prefix match. The underlying pool overlap
#     (Docker squatting 192.168.0.0/16 ranges that the LAN also uses, e.g. 192.168.35.x)
#     remains a latent estate-wide landmine — see docs/runbook-omada-stats.md.
#
# ⚠ The Open API token is CREDENTIAL-BEARING, not just telemetry: on controller 6.2 the
# `…/sites/{siteId}/internet` endpoint returns the ISP PPPoE username and password in
# CLEARTEXT. The collector never calls it (guard comment in omada_stats.py), and the
# client secret is treated as a high-value secret accordingly.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.omadaStats;

  src = ./omada-stats;

  # python3 + net-snmp on PATH: the collector shells out to `snmpget` for the WAN
  # counters (implementing SNMPv3 USM in stdlib Python is not worth it).
  omada-stats = pkgs.runCommand "omada-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/omada_stats.py $out/bin/omada-stats
      wrapProgram $out/bin/omada-stats \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.net-snmp ]}
    '';
in
{
  options.manamesh.omadaStats = {
    enable = lib.mkEnableOption "Omada network stats export (hub dashboard card)";

    controller = lib.mkOption {
      type = lib.types.str;
      default = "192.168.0.2";
      description = "OC200 controller address (needs the /32 route; see header).";
    };

    gatewaySnmp = lib.mkOption {
      type = lib.types.str;
      default = "192.168.28.1";
      description = ''
        The router, addressed on THIS host's own subnet. Must NOT be 192.168.0.1 —
        a Docker bridge owns that address locally on msa2 (see the header).
      '';
    };

    certSha256 = lib.mkOption {
      type = lib.types.str;
      default = "22efc91e65bbdf7083e755e79e283ffb0b715ce865ca0c09e1c6ff2658a5f45b";
      description = ''
        Pinned SHA-256 of the controller's self-signed certificate. Deliberately in
        git, not sops: it is not a secret, and keeping it here means a pin change
        shows up in a diff and gets reviewed.

        The controller REGENERATES this on firmware upgrade — it changed during the
        5.14.26.23 -> 6.2.14.11 upgrade. When polling starts failing with a pin
        mismatch after an upgrade, confirm out-of-band, then re-pin with:
          omada-stats --show-pin
        Current cert is valid to 2028-11-03.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    # --- reachability: the controller only (see the header for why .0.1 is hopeless).
    # msa2 uses scripted networking (networking.useDHCP), so this is the right hook.
    networking.interfaces.enp4s0.ipv4.routes = [{
      address = "192.168.0.2";
      prefixLength = 32;
      via = "192.168.28.1";
    }];

    # --- secrets. msa2 decrypts unattended at activation; the admin set recovers.
    sops.secrets."omada_client_id".sopsFile = ../../secrets/hosts/msa2-omada.yaml;
    sops.secrets."omada_client_secret".sopsFile = ../../secrets/hosts/msa2-omada.yaml;
    sops.secrets."omada_snmp_auth_pass".sopsFile = ../../secrets/hosts/msa2-omada.yaml;

    # The collector reads KEY=VALUE config from the environment. Rendered rather than
    # assembled in the unit so the passphrase never appears in a command line or in
    # `systemctl cat` — note it contains shell metacharacters, so it must never be
    # `source`d by a shell (the tool parses it itself).
    sops.templates."omada-stats.env".content = ''
      OMADA_HOST=${cfg.controller}
      OMADA_ID=ed0d554d194ca48005675f3bb0bf4ec3
      OMADA_CERT_SHA256=${cfg.certSha256}
      OMADA_CLIENT_ID=${config.sops.placeholder."omada_client_id"}
      OMADA_CLIENT_SECRET=${config.sops.placeholder."omada_client_secret"}
      OMADA_SNMP_HOST=${cfg.gatewaySnmp}
      OMADA_SNMP_USER=wallpi
      OMADA_SNMP_AUTH_PASS=${config.sops.placeholder."omada_snmp_auth_pass"}
      OMADA_SNMP_WAN_IFINDEX=1026
      OMADA_SNMP_INTERVAL=30
    '';

    environment.systemPackages = [ omada-stats ];

    # --- the export itself: refresh /var/lib/omada-stats/latest.json on a timer.
    # This file IS the export contract (schema omada-stats/v1) — the hub pod will read
    # it (bind mount) rather than each page-load hitting the controller. It carries no
    # secrets by construction; see the `internet` endpoint warning in the header.
    systemd.services.omada-stats = {
      description = "Refresh the Omada network stats snapshot (hub dashboard card)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "omada-stats";
        # A run takes ~35s: the SNMP sampler deliberately waits for the gateway's
        # counters to actually move (they refresh only every ~10-17s), so a short
        # window cannot report a false zero.
        TimeoutStartSec = "3min";
        ExecStart = "${omada-stats}/bin/omada-stats --env-file ${config.sops.templates."omada-stats.env".path} --snapshot --output /var/lib/omada-stats/latest.json";
      };
    };

    systemd.timers.omada-stats = {
      description = "Periodic Omada stats snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "3min";
        OnUnitActiveSec = "2min";
        AccuracySec = "10s";
      };
    };
  };
}
