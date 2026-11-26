# app/exit/egress.nix — the exit node's EGRESS as one NixOS module with two consumers: the
# lane-1 container (container.nix) and the VM test (tests/exit-egress.nix) — the obsidianai
# units-tie.nix pattern: one definition, so the test proves the thing the container runs.
#
# What the retired app/exit/entrypoint.sh did with 90 lines of shell, restated as declarations:
#
#     device --mesh--> wt0 --[steer + SNAT + kill-switch]--> mlv0 --> Mullvad --> internet
#
#   1. mlv0 — the Mullvad tunnel: `networking.wireguard.interfaces` (the NixOS module — its
#      interface unit creates the link, loads the key from a FILE, adds the addresses; its peer
#      unit sets the peer and writes `ip route replace 0.0.0.0/0 dev mlv0 table 100` per allowed
#      IP because `table` is set). The MAIN table never learns mlv0: the mesh underlay and the
#      Mullvad handshake keep the real uplink, so devices still hole-punch Direct to this peer
#      (ADR-0037's fourth rejected alternative is exactly "default route = Mullvad").
#   2. exit-steer — `iif wt0 lookup 100` (v4 + v6): ONLY traffic that ARRIVED on the mesh
#      interface is routed by table 100, i.e. into the tunnel. A oneshot with a preStop; it
#      never waits for anything, because a wait in the boot transaction is exactly what deadlocks
#      a container's READY (new-service-onboarding.md §2, measured 2026-08-30). The kernel
#      accepts an `iif` rule for a device that does not exist yet and attaches it when the
#      device appears — pinned by the VM test (T8), because netbird creates wt0 seconds after
#      this unit ran.
#   3. table inet exit — SNAT onto mlv0's Mullvad address, and the KILL SWITCH: anything that
#      came in on wt0 and would leave by any interface but mlv0 is DROPPED. A dead tunnel fails
#      CLOSED — the device loses internet, nothing ever leaves msa2's uplink with its home address
#      (ADR-0037). `networking.nftables.tables` deletes and re-creates only ITS tables, so
#      netbird's own rules survive a reload; NixOS's firewall does not filter FORWARD by default
#      (`filterForward = false`), so the drop here is the only forward policy. Counted, so the
#      test and a human can read the drop happening.
#   4. exit-tunnel-watch — the failure signal the pod never had. The docker HEALTHCHECK asked the
#      same question (a handshake in the last 180 s) and NOTHING read its answer (measured
#      2026-08-30: hoststats dropped the unhealthy count on purpose, Gatus had no row). Here a
#      1-min timer FAILS a unit instead, and a failed inner unit is what msa2's health publisher
#      already counts (`systemctl -M exit list-units --state=failed`) — hosts_msa2 reds
#      `exit-inner-1-failed`. Signal only: the pod did not self-heal a dead tunnel either;
#      WireGuard re-handshakes on its own (persistent keepalive).
#   5. Forwarding + reverse-path filtering, owned HERE. Both are required and the second is the
#      trap the docker pod never had: the estate holds every firewall to STRICT rpfilter
#      (estate-lib's reverse-path.nix, ADR-0068 #13 — 26.05's default too), and a strict
#      reverse lookup for a mesh packet ("would I route its source out the interface it came
#      in on?") walks the same `iif wt0` rule into table 100 → mlv0 ≠ wt0 → DROP; Mullvad's
#      return traffic on mlv0 fails the same way against the main table's uplink default.
#      `loose` asks only "is the source routable at all". `services.netbird.useRoutingFeatures`
#      would set the same two things, but it couples v4 and v6 forwarding into one switch and
#      this module wants the v6 half to be a visible decision (`ipv6Forwarding`) — so one owner,
#      this file, with the netbird knob left alone.
#
# What it does NOT own: the mesh interface itself (netbird, in the container; a stub WireGuard
# link in the test), the `wireguard` kernel module on the HOST (the guest cannot modprobe;
# container.nix declares it), and the private key's provenance (a sops path in the container, a
# snakeoil file in the test).
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.exit;
  tun = cfg.tunnelInterface;
  mesh = cfg.meshInterface;
  table = toString cfg.table;
in
{
  options.manamesh.exit = {
    privateKeyFile = lib.mkOption {
      type = lib.types.str;
      description = "Path to the Mullvad WireGuard private key (a sops secret path in the container; read by root at unit start, never copied).";
    };
    peer = {
      publicKey = lib.mkOption {
        type = lib.types.str;
        description = "The Mullvad server's WireGuard public key (non-secret, git-visible — the compose-era MULLVAD_PEER_PUBLIC_KEY).";
      };
      endpoint = lib.mkOption {
        type = lib.types.str;
        example = "185.213.154.66:51819";
        description = "The Mullvad server's endpoint as IP:port — an IP literal on purpose: a hostname would make the peer unit resolve (and retry forever) before the network is up.";
      };
    };
    addresses = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      example = [ "10.71.60.216/32" "fc00:bbbb:bbbb:bb01::8:3cd7/128" ];
      description = "This peer's Mullvad-side addresses on the tunnel interface (the compose-era MULLVAD_ADDRESS). SNAT stamps forwarded traffic with these.";
    };
    meshInterface = lib.mkOption {
      type = lib.types.str;
      default = "wt0";
      description = "The interface forwarded traffic ARRIVES on — the netbird client's wt0. Only traffic from here is steered into the tunnel, and only this traffic is subject to the kill switch.";
    };
    tunnelInterface = lib.mkOption {
      type = lib.types.str;
      default = "mlv0";
      description = "The Mullvad WireGuard interface's name.";
    };
    table = lib.mkOption {
      type = lib.types.int;
      default = 100;
      description = "The dedicated routing table holding the tunnel's default routes; the main table never does.";
    };
    persistentKeepalive = lib.mkOption {
      type = lib.types.int;
      default = 25;
      description = "WireGuard persistent keepalive toward Mullvad (seconds) — keeps the NAT mapping and the handshake fresh with no device traffic.";
    };
    handshakeMaxAge = lib.mkOption {
      type = lib.types.int;
      default = 180;
      description = "exit-tunnel-watch fails when the tunnel's last handshake is older than this (seconds). 180 = the retired docker HEALTHCHECK's number; the test lowers it to fire the branch quickly.";
    };
    ipv6Forwarding = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Forward devices' IPv6 through the tunnel too. The docker pod could not (its /proc/sys
        was read-only, so the entrypoint's write failed and devices' v6 was silently dropped —
        measured 2026-08-30); a container's is writable. Either way the kill switch is an
        `inet` table, so v6 that cannot go through mlv0 is dropped, never leaked.
      '';
    };
  };

  config = {
    # 5. — see the header. mkOverride 90 beats the netbird module's 97 should a consumer ever
    # flip useRoutingFeatures on as well: this file is the one owner of these two values.
    boot.kernel.sysctl = {
      "net.ipv4.conf.all.forwarding" = lib.mkOverride 90 true;
      "net.ipv6.conf.all.forwarding" = lib.mkOverride 90 cfg.ipv6Forwarding;
    };
    # Forced: estate-lib's reverse-path.nix holds every host and container to "strict" (ADR-0068 #13).
    networking.firewall.checkReversePath = lib.mkForce "loose";

    # 1. the tunnel — nixpkgs' module, key from a file, routes into the dedicated table only.
    networking.wireguard.interfaces.${tun} = {
      ips = cfg.addresses;
      privateKeyFile = cfg.privateKeyFile;
      table = table;
      allowedIPsAsRoutes = true;
      peers = [{
        name = "egress"; # a stable unit name (wireguard-mlv0-peer-egress) whatever the key
        publicKey = cfg.peer.publicKey;
        endpoint = cfg.peer.endpoint;
        allowedIPs = [ "0.0.0.0/0" "::/0" ];
        persistentKeepalive = cfg.persistentKeepalive;
      }];
    };

    # 2. steering. `del` before `add` makes a restart idempotent; the `|| true` guards the
    # deletion of a rule whose expected state is "not there yet" — never a read
    # (a sentinel, never a bare `|| true`; the `add` below is the policy, and it
    # cannot pass while failing).
    systemd.services.exit-steer = {
      description = "exit: steer traffic arriving on ${mesh} into table ${table} (the Mullvad tunnel)";
      wantedBy = [ "multi-user.target" ];
      after = [ "network-pre.target" ];
      path = [ pkgs.iproute2 ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      script = ''
        for v in -4 -6; do
          ip $v rule del iif ${mesh} lookup ${table} pref 100 2>/dev/null || true
          ip $v rule add iif ${mesh} lookup ${table} pref 100
        done
      '';
      preStop = ''
        for v in -4 -6; do
          ip $v rule del iif ${mesh} lookup ${table} pref 100 2>/dev/null || true
        done
      '';
    };

    # 3. SNAT + the kill switch. The table's name and both rules are the retired entrypoint's,
    # verbatim (`nft list table inet exit` on the pod, 2026-08-30), plus a counter on the drop.
    networking.nftables.enable = true;
    networking.nftables.tables.exit = {
      family = "inet";
      content = ''
        chain postrouting {
          type nat hook postrouting priority srcnat; policy accept;
          oifname "${tun}" masquerade
        }
        chain forward {
          type filter hook forward priority filter; policy accept;
          iifname "${mesh}" oifname != "${tun}" counter drop
        }
      '';
    };

    # 4. the watchdog. Every exit names its reason; `unread` (wg could not answer) is its own
    # verdict, distinct from "never handshaked" (0) and from "stale" — the rollup rule.
    systemd.services.exit-tunnel-watch = {
      description = "exit: the Mullvad tunnel handshaked within ${toString cfg.handshakeMaxAge}s (fails otherwise — hosts_msa2 reads it)";
      path = [ pkgs.wireguard-tools pkgs.gawk pkgs.coreutils ];
      serviceConfig.Type = "oneshot";
      script = ''
        ts=$(wg show ${tun} latest-handshakes 2>/dev/null | awk 'NR==1{print $2}') || ts=unread
        case "$ts" in
          ""|unread) echo "exit-tunnel-watch: ${tun} is unreadable or has no peer"; exit 1 ;;
        esac
        if [ "$ts" -eq 0 ]; then
          echo "exit-tunnel-watch: ${tun} has never handshaked"; exit 1
        fi
        age=$(( $(date +%s) - ts ))
        if [ "$age" -ge ${toString cfg.handshakeMaxAge} ]; then
          echo "exit-tunnel-watch: last handshake ''${age}s ago (limit ${toString cfg.handshakeMaxAge}s) — the tunnel is dead, forwarded traffic is being dropped"; exit 1
        fi
        echo "exit-tunnel-watch: ok — last handshake ''${age}s ago"
      '';
    };
    systemd.timers.exit-tunnel-watch = {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "2min"; # the first handshake needs the mesh + the uplink up; do not red a fresh boot
        OnUnitActiveSec = "1min";
        AccuracySec = "10s";
      };
    };
  };
}
