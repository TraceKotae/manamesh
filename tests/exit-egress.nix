/*
  tests/exit-egress.nix — the exit node's egress, MEASURED: the Mullvad tunnel, the steering
  rule, SNAT, the KILL SWITCH and the handshake watchdog that app/exit/egress.nix declares,
  exercised on real kernel WireGuard links across three VMs ([[service-shape-migrate-exit]]).

  Topology — two vlans, every link a real WireGuard tunnel (snakeoil keys, exit-egress-snakeoil.nix):

      phone ───vlan1───► exit ───vlan2───► mullvad  ("the ISP" and "the internet" at once)
       wg0  ⇐ mesh ⇒  wt0 ┊ mlv0 ⇐ tunnel ⇒ wg0 ── 203.0.113.10 / 2001:db8::10 (on lo)

  The phone plays an opted-in device: its wg0 is the mesh link (the exit's end is a plain
  WireGuard interface NAMED wt0 — the module cares about the name only, netbird owns the real
  one), and it routes the "internet" prefixes into the mesh, as NetBird's exit-node route does.
  mullvad plays two parts: the Mullvad server behind mlv0, AND the exit's ISP — the exit's
  uplink default route points at mullvad's eth1, so a packet that LEAKS around the tunnel
  arrives there in PLAINTEXT, where tcpdump can see it. That is the leak detector, and T5
  proves the detector itself once, by removing the kill switch and watching the leak appear.

    T0  READY: the exit's job queue is empty once multi-user.target is up — the steering unit
        and the tunnel units wait for nothing (a wait in the boot transaction deadlocks a
        container's veth; new-service-onboarding.md §2, measured 2026-08-30).
    T1  the tunnel handshakes; the dedicated table holds both default routes; the main table
        never learns mlv0; both steering rules are in place.
    T2  a phone packet to the internet goes THROUGH the tunnel: ping answers, and the ISP side
        saw no plaintext ICMP from the phone — only WireGuard UDP.
    T3  the same for IPv6 (the docker pod could never forward v6 — its /proc/sys was read-only).
    T5  KILL SWITCH: tunnel link down → the ping fails, the drop counter moves, the ISP saw NO
        plaintext. Then the detector's own sad path: flush the forward chain → the SAME ping
        LEAKS to the ISP in plaintext → nftables restarted → the drop is back.
    T6  the tunnel unit restarts over its own interface (nixpkgs' `ip link add` is not
        idempotent; the unit's ExecStopPost deletes the link): one mlv0, a fresh handshake, the
        peer unit re-adds the routes, ping works.
    T7  the WATCHDOG: green now; the server goes away → past handshakeMaxAge it FAILS with a
        named reason and appears in `list-units --state=failed` (what msa2's health publisher
        reads); the server returns → green again, out of the failed list.
    T8  the steering rule outlives the mesh interface: wt0 deleted → the rule is still there;
        wt0 back → ping works. netbird creates the real wt0 seconds after the steering unit
        ran, and this is why that unit needs no wait.

  (T4, reverse-path filtering, is not a runtime scenario: the module sets `loose`, the
  firewall is ON in every node here, and T2/T3 cross the filter — under the NixOS default
  `strict` both directions drop; see egress.nix §5.) Not wired into `nix flake check`
  (tests/README.md says why); the pure-eval half is checks.exit-invariants.
*/
{ pkgs, lib, ... }:
let
  keys = import ./exit-egress-snakeoil.nix;
  # Mesh addresses in the real mesh's 100.94/16; tunnel addresses are the compose-era Mullvad ones.
  phoneMesh4 = "100.94.0.10";
  phoneMesh6 = "fdeb:4d7e::10";
  exitMesh4 = "100.94.0.1";
  exitMesh6 = "fdeb:4d7e::1";
  exitTun4 = "10.71.60.216";
  exitTun6 = "fc00:bbbb:bbbb:bb01::8:3cd7";
  srvTun4 = "10.71.60.1";
  srvTun6 = "fc00:bbbb:bbbb:bb01::1";
  inet4 = "203.0.113.10";
  inet6 = "2001:db8::10";
  addr = a: p: [{ address = a; prefixLength = p; }];
in
{
  name = "exit-egress";

  nodes = {
    phone = { ... }: {
      virtualisation.vlans = [ 1 ];
      networking.interfaces.eth1.ipv4.addresses = lib.mkForce (addr "192.168.1.10" 24);
      networking.wireguard.interfaces.wg0 = {
        ips = [ "${phoneMesh4}/16" "${phoneMesh6}/64" ];
        privateKey = keys.phone.privateKey;
        allowedIPsAsRoutes = false;
        peers = [{
          name = "exit";
          publicKey = keys.exitWt0.publicKey;
          endpoint = "192.168.1.20:51820";
          allowedIPs = [ "0.0.0.0/0" "::/0" ];
          persistentKeepalive = 5;
        }];
        # NetBird's 0.0.0.0/0 + ::/0 exit-node route, narrowed to the test's "internet" so the
        # test's own vlan stays reachable.
        postSetup = ''
          ${pkgs.iproute2}/bin/ip route add ${inet4}/32 dev wg0
          ${pkgs.iproute2}/bin/ip -6 route add ${inet6}/128 dev wg0
        '';
      };
      environment.systemPackages = [ pkgs.wireguard-tools ];
    };

    exit = { ... }: {
      imports = [ ../app/exit/egress.nix ];
      virtualisation.vlans = [ 1 2 ];
      networking.interfaces.eth1.ipv4.addresses = lib.mkForce (addr "192.168.1.20" 24);
      networking.interfaces.eth2.ipv4.addresses = lib.mkForce (addr "192.168.2.20" 24);
      networking.interfaces.eth2.ipv6.addresses = lib.mkForce (addr "2001:db8:2::20" 64);
      # The "WAN": default via the ISP (mullvad's eth1), v4 AND v6 — where a leak would surface.
      networking.defaultGateway = { address = "192.168.2.30"; interface = "eth2"; };
      networking.defaultGateway6 = { address = "2001:db8:2::30"; interface = "eth2"; };
      # The mesh link's listen port (netbird's openFirewall does this in the container).
      networking.firewall.allowedUDPPorts = [ 51820 ];
      # The mesh link, standing in for netbird's wt0: same NAME, a real kernel WireGuard interface.
      networking.wireguard.interfaces.wt0 = {
        ips = [ "${exitMesh4}/16" "${exitMesh6}/64" ];
        listenPort = 51820;
        privateKey = keys.exitWt0.privateKey;
        peers = [{
          name = "phone";
          publicKey = keys.phone.publicKey;
          allowedIPs = [ "${phoneMesh4}/32" "${phoneMesh6}/128" ];
        }];
      };
      # The module under test, with the container's values except: a snakeoil key FILE (the
      # container's is a sops path), the stub server's endpoint, and a 15 s handshake limit so T7
      # fires in seconds (the container's 180 is pinned by checks.exit-invariants).
      manamesh.exit = {
        privateKeyFile = toString (pkgs.writeText "exit-mlv0-snakeoil.key" keys.exitMlv0.privateKey);
        peer.publicKey = keys.mullvad.publicKey;
        peer.endpoint = "192.168.2.30:51819";
        addresses = [ "${exitTun4}/32" "${exitTun6}/128" ];
        handshakeMaxAge = 15;
        ipv6Forwarding = true;
      };
      environment.systemPackages = [ pkgs.wireguard-tools pkgs.nftables ];
    };

    mullvad = { ... }: {
      virtualisation.vlans = [ 2 ];
      networking.interfaces.eth1.ipv4.addresses = lib.mkForce (addr "192.168.2.30" 24);
      networking.interfaces.eth1.ipv6.addresses = lib.mkForce (addr "2001:db8:2::30" 64);
      networking.firewall.allowedUDPPorts = [ 51819 ];
      networking.wireguard.interfaces.wg0 = {
        ips = [ "${srvTun4}/32" "${srvTun6}/128" ];
        listenPort = 51819;
        privateKey = keys.mullvad.privateKey;
        peers = [{
          name = "exit";
          publicKey = keys.exitMlv0.publicKey;
          # The exit's tunnel addresses — what its SNAT stamps — so the reply routes back in.
          allowedIPs = [ "${exitTun4}/32" "${exitTun6}/128" ];
        }];
      };
      # "The internet": one v4 and one v6 address, local to this box.
      networking.localCommands = ''
        ${pkgs.iproute2}/bin/ip addr add ${inet4}/32 dev lo
        ${pkgs.iproute2}/bin/ip -6 addr add ${inet6}/128 dev lo
      '';
      environment.systemPackages = [ pkgs.wireguard-tools pkgs.tcpdump ];
    };
  };

  testScript = ''
    import re

    PHONE4, PHONE6 = "${phoneMesh4}", "${phoneMesh6}"
    INET4, INET6 = "${inet4}", "${inet6}"

    def handshake_age(node, iface):
        out = node.succeed(f"wg show {iface} latest-handshakes").split()
        ts = int(out[1]) if len(out) > 1 else 0
        now = int(node.succeed("date +%s").strip())
        return None if ts == 0 else now - ts

    def wait_handshake(node, iface, limit=30):
        node.wait_until_succeeds(
            f"test \"$(( $(date +%s) - $(wg show {iface} latest-handshakes | awk '{{print $2}}') ))\" -lt {limit}",
            timeout=90,
        )

    def isp_capture_start():
        # tcpdump on the ISP side: plaintext ICMP from the phone's MESH address is a leak —
        # a forwarded packet keeps its source unless it left through the tunnel (SNAT).
        mullvad.succeed(
            "rm -f /tmp/cap.pcap; "
            f"(tcpdump -i eth1 -n -U -w /tmp/cap.pcap '(icmp and src host {PHONE4}) or (icmp6 and src host {PHONE6})' "
            ">/tmp/cap.log 2>&1 &) ; sleep 1"
        )

    def isp_capture_stop():
        mullvad.succeed("pkill -INT tcpdump; sleep 1")
        rc, out = mullvad.execute("tcpdump -r /tmp/cap.pcap -n 2>/dev/null | wc -l")
        return int(out.strip() or 0)

    def drop_counter():
        out = exit.succeed("nft list chain inet exit forward")
        m = re.search(r"counter packets (\d+)", out)
        return int(m.group(1)) if m else -1

    def failed_units(node):
        return node.succeed("systemctl list-units --state=failed --no-legend --plain --no-pager").strip()

    start_all()
    for n in (phone, exit, mullvad):
        n.wait_for_unit("multi-user.target")

    with subtest("T0: the exit's boot job queue is empty — nothing here waits"):
        exit.wait_for_unit("wireguard-mlv0.target")
        exit.wait_for_unit("exit-steer.service")
        exit.wait_for_unit("nftables.service")
        jobs = exit.succeed("systemctl list-jobs --no-legend --plain --no-pager").strip()
        assert jobs == "", f"jobs still queued after multi-user.target: {jobs!r}"
        print("=== T0: job queue empty ===")

    with subtest("T1: tunnel up, routes in table 100 only, both steering rules present"):
        wait_handshake(exit, "mlv0")
        t100 = exit.succeed("ip route show table 100")
        t100v6 = exit.succeed("ip -6 route show table 100")
        assert "default dev mlv0" in t100, f"v4 default not in table 100: {t100!r}"
        assert "default dev mlv0" in t100v6, f"v6 default not in table 100: {t100v6!r}"
        main = exit.succeed("ip route show")
        assert "mlv0" not in main, f"mlv0 leaked into the MAIN table: {main!r}"
        rules = exit.succeed("ip rule show") + exit.succeed("ip -6 rule show")
        assert rules.count("iif wt0 lookup 100") == 2, f"steering rules: {rules!r}"
        fwd = exit.succeed("sysctl -n net.ipv4.conf.all.forwarding net.ipv6.conf.all.forwarding").split()
        assert fwd == ["1", "1"], f"forwarding: {fwd}"
        print(f"=== T1: table 100 = {t100.strip()!r} | {t100v6.strip()!r}; forwarding {fwd} ===")

    with subtest("T2: a phone packet reaches the internet THROUGH the tunnel, nothing in plaintext at the ISP"):
        wait_handshake(phone, "wg0")
        isp_capture_start()
        phone.succeed(f"ping -c 2 -W 3 {INET4}")
        leaked = isp_capture_stop()
        assert leaked == 0, f"ISP saw {leaked} plaintext packets from the phone during a normal ping"
        print("=== T2: v4 ping through the tunnel, 0 plaintext at the ISP ===")

    with subtest("T3: IPv6 the same way"):
        isp_capture_start()
        phone.succeed(f"ping -6 -c 2 -W 3 {INET6}")
        leaked = isp_capture_stop()
        assert leaked == 0, f"ISP saw {leaked} plaintext v6 packets from the phone"
        print("=== T3: v6 ping through the tunnel, 0 plaintext at the ISP ===")

    with subtest("T5: the KILL SWITCH — tunnel down, traffic dropped, nothing leaks; then the detector proven"):
        before = drop_counter()
        exit.succeed("ip link set mlv0 down")
        isp_capture_start()
        phone.fail(f"ping -c 2 -W 2 {INET4}")
        phone.fail(f"ping -6 -c 2 -W 2 {INET6}")
        leaked = isp_capture_stop()
        after = drop_counter()
        assert after > before, f"drop counter did not move ({before} -> {after})"
        assert leaked == 0, f"LEAK: the ISP saw {leaked} plaintext packets with the tunnel down"
        print(f"=== T5a: tunnel down: dropped {after - before}, 0 plaintext at the ISP ===")
        # the detector's own sad path — without the kill switch the same packet DOES reach the ISP
        exit.succeed("nft flush chain inet exit forward")
        isp_capture_start()
        phone.fail(f"ping -c 2 -W 2 {INET4}")
        leaked = isp_capture_stop()
        assert leaked > 0, "the leak detector saw nothing with the kill switch REMOVED — it is not a detector"
        print(f"=== T5b: kill switch removed: the ISP saw {leaked} plaintext packets — the detector works ===")
        exit.succeed("systemctl restart nftables.service")
        assert "counter packets" in exit.succeed("nft list chain inet exit forward"), "drop rule not back after restart"
        isp_capture_start()
        phone.fail(f"ping -c 2 -W 2 {INET4}")
        leaked = isp_capture_stop()
        assert leaked == 0, f"LEAK after the nftables restart: {leaked}"
        print("=== T5c: kill switch back, 0 plaintext ===")

    with subtest("T6: the tunnel unit restarts cleanly over its own interface"):
        exit.succeed("systemctl restart wireguard-mlv0.service")
        exit.wait_for_unit("wireguard-mlv0-peer-egress.service")
        links = exit.succeed("ip -brief link show type wireguard")
        assert links.count("mlv0") == 1, f"mlv0 count after restart: {links!r}"
        wait_handshake(exit, "mlv0")
        assert "default dev mlv0" in exit.succeed("ip route show table 100"), "routes not re-added by the peer unit"
        phone.succeed(f"ping -c 2 -W 3 {INET4}")
        print("=== T6: restart clean, handshake fresh, forwarding back ===")

    with subtest("T7: the watchdog fails with a named reason when the tunnel goes stale, and recovers"):
        exit.succeed("systemctl start exit-tunnel-watch.service")
        assert "exit-tunnel-watch" not in failed_units(exit)
        mullvad.succeed("systemctl stop wireguard-wg0.service")
        exit.sleep(20)  # handshakeMaxAge is 15 s here
        age = handshake_age(exit, "mlv0")
        exit.fail("systemctl start exit-tunnel-watch.service")
        # the script's OWN last line (systemd's "Failed to start" wrapper lines follow it)
        journal = exit.succeed(
            "journalctl -b -u exit-tunnel-watch.service --no-pager -o cat | grep 'exit-tunnel-watch:' | tail -1"
        )
        assert "last handshake" in journal and "limit 15s" in journal, f"unnamed failure: {journal!r}"
        failed = failed_units(exit)
        assert "exit-tunnel-watch.service" in failed, f"not in the failed list the publisher reads: {failed!r}"
        print(f"=== T7a: stale by {age}s -> FAILED, named; failed list: {failed.strip()!r} ===")
        mullvad.succeed("systemctl start wireguard-wg0.service")
        exit.succeed("systemctl restart wireguard-mlv0.service")  # a fresh session handshakes at once
        wait_handshake(exit, "mlv0")
        exit.succeed("systemctl start exit-tunnel-watch.service")
        assert "exit-tunnel-watch" not in failed_units(exit), "still failed after recovery"
        print("=== T7b: recovered -> green, out of the failed list ===")

    with subtest("T8: the steering rule outlives the mesh interface"):
        exit.succeed("systemctl stop wireguard-wt0.service")
        exit.fail("ip link show wt0")
        rules = exit.succeed("ip rule show")
        # the kernel keeps the rule and shows it `[detached]` until a device of that name returns
        assert re.search(r"iif wt0 (\[detached\] )?lookup 100", rules), f"steering rule vanished with wt0: {rules!r}"
        print(f"=== T8a: wt0 gone, rule kept: {[l for l in rules.splitlines() if 'wt0' in l]} ===")
        exit.succeed("systemctl start wireguard-wt0.service")
        phone.succeed("systemctl restart wireguard-wg0.service")  # fresh session on the mesh stub
        wait_handshake(phone, "wg0")
        phone.succeed(f"ping -c 2 -W 3 {INET4}")
        print("=== T8b: wt0 back, forwarding works with the rule that was never re-added ===")

    with subtest("end: nothing failed inside the exit"):
        failed = failed_units(exit)
        assert failed == "", f"failed units at the end: {failed!r}"
  '';
}
