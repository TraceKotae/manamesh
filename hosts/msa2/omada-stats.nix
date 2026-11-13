# hosts/msa2/omada-stats.nix — export the Omada network's stats as JSON (the hub's network card).
# The same tool also runs the hourly stranger check on 36 and 31 (`lan-stranger`, below).
#
# The hub dashboard's Omada card needs two things the controller will NOT give you from
# one place, so this module wires up two different sources:
#
#   1. Inventory + health  <- the OC200's Open API (client_credentials), 192.168.0.2.
#      Devices (cpu/mem/uptime/status), client counts, PoE draw.
#
#   2. WAN throughput      <- SNMPv3 on the GATEWAY, 192.168.0.1 (ADDRESSING below).
#      NO Omada Open API version exposes live throughput — verified endpoint-by-endpoint
#      on controller 5.14.26.23 AND 6.2.14.11 (the `dashboard/isp-load` series returns
#      points containing only `time`; gateway detail is config-only). SNMP is the only
#      route to "how much traffic right now".
#      ⭐ The IDENTITY is the interface NAME (OMADA_SNMP_WAN_IFNAME=eth0); the
#      ifIndex is only a seed. The gateway renumbered its whole SNMP table on the
#      unattended 2026-08-31 firmware upgrade to 1.2.1 (eth0 1026 -> 2, the old
#      +1024 offset gone), so the collector verifies the name every run and
#      re-resolves the index itself when the table moves (resolve_wan_ifindex).
#      Changing WHICH name to trust still takes the runbook's load test — offload
#      hides from passive samples.
#
# ⭐ ADDRESSING (post ADR-0063 — the docker pools no longer squat the LAN):
#
#   * SNMP targets **192.168.0.1** — the router's canonical management address, chosen
#     for durability: it survives msa2 being replugged onto a different port/VLAN,
#     where the per-subnet gateway leg (192.168.28.1) would silently stop being ours.
#     Only reachable since ADR-0063 (a docker bridge used to hold .0.1 as a *local*
#     address — unfixable by routing). The router also answers on every subnet leg it
#     serves, so <own-gw> remains the fallback if VLAN ACLs ever pinch .0.1.
#   * The controller at 192.168.0.2 is an ordinary LAN host via the default gateway.
#   * Since 2026-10-16 the management LAN answers msa2 on exactly these two doors —
#     udp/161 to .0.1 and tcp/443 to .0.2, two switch permits above the close
#     (control/lan/README.md, "Rules"; ADR-0004 #3). A new target needs its own permit.
#     HISTORY: before ADR-0063 a docker bridge squatted 192.168.0.0/20; the /32
#     host-route workaround SEVERED whichever container held .0.2 (the 2026-08-01
#     ytqueue incident), its boot-time add lost a race against dhcpcd, and living in
#     `networking.interfaces` dragged route config into the initrd (an ADR-0021 reboot
#     per edit). If the collector ever exits 4 (pin mismatch) after a boot, suspect a
#     pool-squat REGRESSION first — runbook triage — never re-pin blind.
#
# ⚠ The Open API token is CREDENTIAL-BEARING, not just telemetry: on controller 6.2 the
# `…/sites/{siteId}/internet` endpoint returns the ISP PPPoE username and password in
# CLEARTEXT. The collector never calls it (guard comment in omada_stats.py), and the
# client secret is treated as a high-value secret accordingly.
#
# ⭐⭐ ROLE: the Open API app is **Viewer**, by decision (2026-08-03), and every call the
# collector makes works at that role. The reasoning is worth keeping, because the app was
# briefly elevated and the elevation looked harmless:
#   * The controller admin password is held PHYSICALLY — sealed beside the router with
#     intrusion detection, deliberately not on the estate. The Open API's reprogramming
#     verbs (DHCP options, DNS, NAT/port-forwarding, firewall, VLANs, port mirroring,
#     admin users) are not in the northbound API at all; they need that password.
#   * So this token is the ONLY remote door into the router/controller/switch triangle —
#     and the write surface behind it still includes FIRMWARE INSTALL and per-port PoE.
#   * The triangle is also outside BOTH safety nets: it is not declarative (no rebuild
#     from git) and it is not covered by the estate's power-cut containment, since it is
#     what everything implicitly trusts when the power comes back. See
#     KNOWN-DEFERRED-TODOS.md, "The router/controller/switch triangle".
# What the elevation bought was one gateway temperature on the wall. A test now refuses
# any request the fake controller does not expect, so a re-elevating call fails in CI.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.omadaStats;
  demand = config.manamesh.hubDemand;

  src = ./omada-stats;

  # python3 + net-snmp on PATH: the collector shells out to `snmpget`/`snmpwalk`
  # for the WAN counters (implementing SNMPv3 USM in stdlib Python is not worth it).
  #
  # No checkPhase here on purpose: the suite is gated by `checks.hub-collector-tests`
  # in flake.nix — which also copies THIS FILE in beside it (TestTokenCacheLocation
  # asserts facts about the unit, not the code). Running it again on every msa2 build
  # buys nothing — and running it from ${src} alone FAILS that test. Same claim was
  # wrongly re-derived twice from a ci/-only grep (2026-08-28 hoststats, 2026-08-31
  # here): the estate keeps its Python suites in the flake's `checks`.
  omada-stats = pkgs.runCommand "omada-stats"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      install -Dm755 ${src}/omada_stats.py $out/bin/omada-stats
      wrapProgram $out/bin/omada-stats \
        --prefix PATH : ${lib.makeBinPath [ pkgs.python3 pkgs.net-snmp ]}
    '';

  # Who belongs on 36 and 31 (the stranger check below): checked here at eval, handed to the
  # check as JSON — the list's one home is control/lan/members.nix.
  members = import ../../control/lan/members.nix;
  memberMacs = lib.concatMap lib.attrNames (lib.attrValues members);
  membersJson = pkgs.writeText "lan-members.json" (builtins.toJSON members);
in
{
  options.manamesh.omadaStats = {
    enable = lib.mkEnableOption "Omada network stats export (hub dashboard card)";

    controller = lib.mkOption {
      type = lib.types.str;
      default = "192.168.0.2";
      description = "OC200 controller address (ordinary LAN routing; see the header's addressing note).";
    };

    gatewaySnmp = lib.mkOption {
      type = lib.types.str;
      default = "192.168.0.1";
      description = ''
        The router's canonical management address — durable across msa2 being
        replugged onto another port/VLAN (a per-subnet gateway leg like 192.168.28.1
        would silently stop being ours). Reachable only since ADR-0063 removed the
        docker-bridge squat on .0.1; see the header.
      '';
    };

    inventoryMaxAge = lib.mkOption {
      type = lib.types.int;
      default = 300;
      description = ''
        How long the controller half of a snapshot (devices, PoE, client counts and
        top talkers) may be carried over before the OC200 is asked again. In between,
        a run talks ONLY to the gateway over SNMP and makes no Open API call at all.

        Why this exists: the OC200 is a small ARM box, and at the old
        every-2-minutes rate the collector spent ~4,300 requests and ~4,300 TLS
        handshakes a day on data that changes on a scale of minutes. WAN throughput
        is the one thing that genuinely needs the 2-minute beat, and it does not
        come from the controller.

        The page reads `inventory_at` separately from `collected_at` and greys the
        rows this feeds on their own clock, so raising this stays honest on the wall.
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

    strangers.enable = lib.mkEnableOption ''
      the hourly stranger check (LAN #15, ADR-0004 #6): a device on HouseWiFi (36) or the
      smart-home network 31 that control/lan/members.nix does not name, or a member seen on
      the other of the two, is paged to Daniel on ntfy — never through Gatus'';
  };

  config = lib.mkIf cfg.enable {
    # NO host route here — ADR-0063 renumbered the docker pools, so the controller is
    # ordinary LAN routing. (A /32 was tried and reverted: it severed whichever
    # container held .0.2, and its residence in `networking.interfaces` baked route
    # config into the initrd. Do not bring it back — see the runbook.)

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
      OMADA_SNMP_WAN_IFNAME=eth0
      OMADA_SNMP_WAN_IFINDEX=2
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
        # ⭐ The access token lives HERE, on tmpfs — never in StateDirectory, because
        # /var/lib/omada-stats is bind-mounted into the hub pod and "the pod holds no
        # tokens" is a design invariant of app/hub. This one is not telemetry-grade
        # either: the Open API's `…/sites/{id}/internet` returns the ISP PPPoE
        # password in cleartext, so the token is a credential. A unit test pins the
        # location. RuntimeDirectoryPreserve is what makes it survive at all — a
        # oneshot's RuntimeDirectory is removed the moment the run ends, so without
        # it the cache would be deleted before the next run could ever read it.
        RuntimeDirectory = "omada-stats";
        RuntimeDirectoryMode = "0700";
        RuntimeDirectoryPreserve = "yes";
        # A run takes ~35s: the SNMP sampler deliberately waits for the gateway's
        # counters to actually move (they refresh only every ~10-17s), so a short
        # window cannot report a false zero.
        TimeoutStartSec = "3min";
        # Nobody looking at /api/omada ⇒ neither the controller nor the gateway is
        # touched at all. A skipped ExecCondition is a SKIP, never a failure.
        ExecCondition = "${demand.package}/bin/hub-demand --dir ${demand.directory} due omada --demand-ttl ${toString demand.ttl.omada}";
        ExecStart = "${omada-stats}/bin/omada-stats --env-file ${config.sops.templates."omada-stats.env".path} --snapshot --output /var/lib/omada-stats/latest.json --token-cache /run/omada-stats/token.json --inventory-max-age ${toString cfg.inventoryMaxAge}";
      };
    };

    systemd.timers.omada-stats = {
      description = "Periodic Omada stats snapshot";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "3min";
        # OnUnitInactiveSec because runs can now be SKIPPED — see the note in
        # hoststats.nix. 90 s + the ~32 s SNMP sample preserves the ~2 min beat.
        OnUnitInactiveSec = "90s";
        AccuracySec = "10s";
      };
    };

    # --- the stranger check (LAN #15, ADR-0004 #6): who is on 36 or 31 that does not belong.
    # The same tool, env file and token as the export above, in a unit of its own: hourly,
    # never demand-gated, and never a Gatus row — the gear must not gain a say over updates.
    # The controller's trouble exits 0 (one ntfy note after three checks in a row); a fault
    # of the check's own fails the unit, which msa2's health row reads like any failed unit.
    # How it reads, and what it cannot see: docs/runbook-omada-stats.md, "The stranger check".
    assertions = lib.optionals cfg.strangers.enable [{
      assertion = lib.all (n: lib.elem n [ "31" "36" ]) (lib.attrNames members)
        && lib.all (mac: builtins.match "([0-9A-F]{2}-){5}[0-9A-F]{2}" mac != null) memberMacs
        && lib.length memberMacs == lib.length (lib.unique memberMacs);
      message = ''control/lan/members.nix: the networks are "31" and "36", each MAC upper case with dashes, and on one network only'';
    }];

    systemd.services.lan-stranger = lib.mkIf cfg.strangers.enable {
      description = "Page a stranger on HouseWiFi (36) or the smart-home network (31)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        StateDirectory = "lan-stranger";
        StateDirectoryMode = "0700";
        # The export's token cache, shared on purpose: one app, one token, never two
        # minted against each other. Same tmpfs, same mode, kept between runs.
        RuntimeDirectory = "omada-stats";
        RuntimeDirectoryMode = "0700";
        RuntimeDirectoryPreserve = "yes";
        TimeoutStartSec = "2min";
        ExecStart = "${omada-stats}/bin/omada-stats --env-file ${config.sops.templates."omada-stats.env".path} --strangers --members ${membersJson} --state /var/lib/lan-stranger/state.json --ntfy https://ntfy.manamesh.org/manamesh-alerts --token-cache /run/omada-stats/token.json";
      };
    };

    systemd.timers.lan-stranger = lib.mkIf cfg.strangers.enable {
      description = "Hourly stranger check on 36 and 31";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        # Hourly by Daniel's call (2026-10-18): the known-clients list keeps a visit made
        # between two checks, so the beat sets how late a page comes, not whether. :33 is off
        # the :00/5 deploy herd, nixcache's :12/:42 and omada-reporter's :18/:48.
        OnCalendar = "*-*-* *:33:00";
        Persistent = true;
        RandomizedDelaySec = "60s";
      };
    };
  };
}
