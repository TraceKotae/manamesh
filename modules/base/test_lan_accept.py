"""The LAN side of every flake host: the mesh's port and nothing else (ADR-0068 amendment #6).

Walks each host's RENDERED firewall — the start script NixOS's firewall module emits, not the
options that feed it — so an accept another module adds (an `openFirewall`, an `extraCommands`
line, a chain hung off INPUT) reds here by host and rule. The mesh's port and interface are read
as each host's agent is declared (HOSTS_JSON, built by the flake check `host-lan-accept-test`).
The rule itself is ./lan_accept.py, which msa2's lan-accept-reporter also walks every box's LIVE
table with (ADR-0068 #9); this suite fires every branch of it, rendered and live.

A script this walk cannot read — no INPUT hook, no accept rules, not the iptables shape — is a
failure, never a pass: a host moved to another firewall backend must be read again by hand.
"""

import json
import os
import unittest

from lan_accept import live, walk


def script_of(exec_start):
    """`@/nix/store/…-firewall-start/bin/firewall-start firewall-start` → the script's text."""
    path = exec_start.split()[0].lstrip("@")
    with open(path) as fh:
        return fh.read()


class TheHosts(unittest.TestCase):
    """Every flake host, as rendered at this commit."""

    def test_each_host_takes_the_mesh_port_and_nothing_else(self):
        with open(os.environ["HOSTS_JSON"]) as fh:
            hosts = json.load(fh)
        self.assertTrue(hosts, "no flake host was handed to the walk — unread, not green")
        for name, h in sorted(hosts.items()):
            with self.subTest(host=name):
                accepted, violations = walk(script_of(h["start"]), h["meshPort"], h["meshIface"])
                print(f"{name}: {sorted(set(accepted))}")
                self.assertEqual(violations, [], f"{name}'s LAN side: {violations}")


# A script in the module's own shape, which each sad path below bends one way.
BASE = """\
ip46tables -N nixos-fw-accept
ip46tables -A nixos-fw-accept -j ACCEPT
ip46tables -N nixos-fw-refuse
ip46tables -A nixos-fw-refuse -j DROP
ip46tables -N nixos-fw-log-refuse
ip46tables -A nixos-fw-log-refuse -j nixos-fw-refuse
ip46tables -N nixos-fw
ip46tables -A nixos-fw -i lo -j nixos-fw-accept
ip46tables -A nixos-fw -m conntrack --ctstate ESTABLISHED,RELATED -j nixos-fw-accept
ip46tables -A nixos-fw -p tcp --dport 22 -j nixos-fw-accept -i wt0
ip46tables -A nixos-fw -p udp --dport 51820 -j nixos-fw-accept
ip6tables -A nixos-fw -p icmpv6 --icmpv6-type redirect -j DROP
ip6tables -A nixos-fw -p icmpv6 -j nixos-fw-accept
ip6tables -A nixos-fw -d fe80::/64 -p udp --dport 546 -j nixos-fw-accept
{extra}
ip46tables -A nixos-fw -j nixos-fw-log-refuse
ip46tables -A INPUT -j nixos-fw
"""


def lan(extra="", base=BASE):
    return walk(base.replace("{extra}", extra), 51820, "wt0")[1]


class TheWalk(unittest.TestCase):
    """Every branch of the walk, fired: what it lets through and what it refuses."""

    def test_the_module_shape_passes(self):
        self.assertEqual(lan(), [])

    def test_ssh_on_every_interface_reds(self):  # services.openssh.openFirewall = true
        v = lan("ip46tables -A nixos-fw -p tcp --dport 22 -j nixos-fw-accept")
        self.assertEqual(len(v), 2, v)  # both families
        self.assertIn("--dport 22", v[0])

    def test_ipv4_ping_reds(self):  # networking.firewall.allowPing = true
        v = lan("iptables -w -A nixos-fw -p icmp --icmp-type echo-request -j nixos-fw-accept")
        self.assertEqual(len(v), 1, v)
        self.assertTrue(v[0].startswith("v4:"))

    def test_a_lan_interface_door_reds(self):
        v = lan("ip46tables -A nixos-fw -p tcp --dport 80 -j nixos-fw-accept -i enp3s0")
        self.assertEqual(len(v), 2, v)

    def test_an_extra_commands_accept_on_input_reds(self):
        v = lan("iptables -w -I INPUT 1 -p tcp --dport 8080 -j ACCEPT")
        self.assertEqual(len(v), 1, v)
        self.assertIn("INPUT accepts", v[0])

    def test_a_chain_hung_off_input_is_walked(self):
        v = lan("iptables -N lan-door\niptables -A lan-door -s 192.168.0.0/16 -j ACCEPT\n"
                "iptables -A INPUT -j lan-door")
        self.assertEqual(len(v), 1, v)
        self.assertIn("lan-door accepts", v[0])

    def test_new_connections_by_state_red(self):
        v = lan("ip46tables -A nixos-fw -m conntrack --ctstate NEW,ESTABLISHED -j nixos-fw-accept")
        self.assertEqual(len(v), 2, v)

    def test_a_negated_match_is_never_an_allowed_shape(self):
        v = lan("ip46tables -A nixos-fw ! -i wt0 -p udp --dport 51820 -j nixos-fw-accept")
        self.assertEqual(len(v), 2, v)

    def test_ipv4_has_no_icmp_exemption(self):
        v = lan("iptables -w -A nixos-fw -p icmp -j nixos-fw-accept")
        self.assertEqual(len(v), 1, v)

    def test_anything_on_the_mesh_interface_is_policys(self):
        self.assertEqual(lan("ip46tables -A nixos-fw -p tcp --dport 2049 -j nixos-fw-accept -i wt0"), [])

    def test_a_missing_mesh_port_reds(self):
        v = lan(base=BASE.replace("ip46tables -A nixos-fw -p udp --dport 51820 -j nixos-fw-accept\n", ""))
        self.assertEqual(len(v), 2, v)
        self.assertIn("relay", v[0])

    def test_the_mesh_port_is_the_agents(self):  # 51820 declared, 51821 opened
        v = walk(BASE.replace("{extra}", ""), 51821, "wt0")[1]
        self.assertEqual(len(v), 4, v)  # 51820 is a LAN door, 51821 is missing, both families

    def test_rules_in_other_tables_are_not_input(self):
        self.assertEqual(lan("ip46tables -t mangle -A PREROUTING -p tcp --dport 22 -j ACCEPT"), [])

    def test_a_script_it_cannot_read_reds(self):
        v = walk("#!/bin/sh\nnft -f /etc/nftables.conf\n", 51820, "wt0")[1]
        self.assertEqual(len(v), 2, v)
        self.assertIn("unread", v[0])

    def test_no_default_deny_reds(self):
        v = lan(base=BASE.replace("ip46tables -A nixos-fw -j nixos-fw-log-refuse\n", ""))
        self.assertEqual(len(v), 2, v)

    # Where a LAN packet can END (ADR-0068 #9): a live table can let one fall off INPUT and
    # take its ACCEPT policy without a single accept rule anywhere.

    def test_a_jump_into_the_firewall_that_not_every_packet_takes_reds(self):
        v = lan(base=BASE.replace("ip46tables -A INPUT -j nixos-fw\n",
                                  "ip46tables -A INPUT -i enp3s0 -j nixos-fw\n"))
        self.assertEqual(len(v), 2, v)
        self.assertIn("does not take every packet", v[0])

    def test_a_return_in_input_before_the_jump_reds(self):
        v = lan("iptables -w -I INPUT 1 -s 192.168.0.0/16 -j RETURN")
        self.assertEqual(len(v), 1, v)
        self.assertIn("INPUT can end before its jump", v[0])

    def test_a_return_in_nixos_fw_reds(self):
        v = lan("ip46tables -A nixos-fw -p tcp --dport 80 -j RETURN")
        self.assertEqual(len(v), 2, v)
        self.assertIn("nixos-fw can hand a packet back", v[0])

    def test_a_refuse_chain_that_no_longer_drops_reds(self):
        v = lan(base=BASE.replace("ip46tables -A nixos-fw-refuse -j DROP\n", ""))
        self.assertEqual(len(v), 2, v)
        self.assertIn("ACCEPT policy", v[0])

    def test_an_accept_in_the_refuse_chain_reds(self):
        v = lan("iptables -w -I nixos-fw-refuse 1 -p tcp --dport 8080 -j ACCEPT")
        self.assertEqual(len(v), 1, v)
        self.assertIn("nixos-fw-refuse accepts", v[0])

    def test_a_drop_policy_makes_the_fall_through_harmless(self):
        v = lan("iptables -w -P INPUT DROP", base=BASE.replace(
            "ip46tables -A INPUT -j nixos-fw\n", "ip46tables -A INPUT -i enp3s0 -j nixos-fw\n"))
        self.assertEqual(len(v), 1, v)  # v6 keeps its ACCEPT policy
        self.assertTrue(v[0].startswith("v6:"))

    def test_a_chain_called_before_the_jump_may_return_into_input(self):  # msa2's MANAMESH-HOST
        self.assertEqual(lan(
            "iptables -w -N host-fence\n"
            "iptables -w -A host-fence -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN\n"
            "iptables -w -A host-fence -i docker0 -j DROP\n"
            "iptables -w -I INPUT 1 -j host-fence"), [])

    def test_a_goto_whose_chain_returns_ends_the_caller(self):
        v = lan("iptables -w -N side\niptables -w -A side -p tcp --dport 80 -j RETURN\n"
                "iptables -w -I nixos-fw 1 -p tcp -g side")
        self.assertEqual(len(v), 1, v)
        self.assertIn("nixos-fw can hand a packet back", v[0])

    def test_what_only_the_mesh_can_match_is_policys(self):  # NetBird's own INPUT lines
        self.assertEqual(lan("iptables -w -I INPUT 1 -i wt0 -j ACCEPT\n"
                             "iptables -w -I INPUT 1 -i wt0 -j RETURN\n"
                             "iptables -w -N mesh-acl\niptables -w -A mesh-acl -j ACCEPT\n"
                             "iptables -w -I INPUT 1 -i wt0 -j mesh-acl"), [])

    def test_a_line_it_cannot_split_reds(self):
        v = lan('iptables -w -A nixos-fw -p tcp --dport 80 -m comment --comment "open -j nixos-fw-accept')
        self.assertEqual(len(v), 1, v)
        self.assertIn("cannot split", v[0])

    def test_a_target_it_does_not_know_reds(self):
        v = lan("iptables -w -A nixos-fw -p tcp --dport 80 -j SOMEWHERE")
        self.assertEqual(len(v), 1, v)
        self.assertIn("does not know", v[0])

    def test_a_queue_to_userspace_is_an_accept(self):  # even on the mesh's own port
        v = lan("iptables -w -A nixos-fw -p udp --dport 51820 -j NFQUEUE --queue-num 1")
        self.assertEqual(v, ["v4: nixos-fw accepts from the LAN: -p udp --dport 51820 -j NFQUEUE --queue-num 1"])

    def test_a_comment_changes_no_shape(self):
        self.assertEqual(lan(base=BASE.replace(
            "ip46tables -A nixos-fw -p udp --dport 51820 -j nixos-fw-accept\n",
            'ip46tables -A nixos-fw -p udp --dport 51820 -m comment --comment "the mesh" -j nixos-fw-accept\n')), [])


# A live table as a box serves it (`iptables -S`, both families), read 2026-10-14 from wallpi's
# facts — the shape every Pi, nixci, nas and kopia hold; msa2's adds MANAMESH-HOST before nixos-fw.
LIVE_V4 = """\
-P INPUT ACCEPT
-P FORWARD ACCEPT
-P OUTPUT ACCEPT
-N nixos-fw
-N nixos-fw-accept
-N nixos-fw-log-refuse
-N nixos-fw-refuse
-A INPUT -i wt0 -j ACCEPT
-A INPUT -j nixos-fw
-A FORWARD -o wt0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
-A FORWARD -i wt0 -j ACCEPT
-A nixos-fw -i lo -j nixos-fw-accept
-A nixos-fw -m conntrack --ctstate RELATED,ESTABLISHED -j nixos-fw-accept
-A nixos-fw -i wt0 -p tcp -m tcp --dport 22 -j nixos-fw-accept
-A nixos-fw -i wt0 -p tcp -m tcp --dport 8733 -j nixos-fw-accept
-A nixos-fw -p udp -m udp --dport 51820 -j nixos-fw-accept
-A nixos-fw -i wt0 -p udp -m udp --dport 5353 -j nixos-fw-accept
-A nixos-fw -i wt0 -p udp -m udp --dport 22054 -j nixos-fw-accept
-A nixos-fw -j nixos-fw-log-refuse
-A nixos-fw-accept -j ACCEPT
-A nixos-fw-log-refuse -m pkttype ! --pkt-type unicast -j nixos-fw-refuse
-A nixos-fw-log-refuse -j nixos-fw-refuse
-A nixos-fw-refuse -j DROP
""".splitlines()
LIVE_V6 = [line for line in LIVE_V4 if line != "-A nixos-fw -j nixos-fw-log-refuse"] + [
    "-A nixos-fw -p ipv6-icmp -m icmp6 --icmpv6-type 137 -j DROP",
    "-A nixos-fw -p ipv6-icmp -m icmp6 --icmpv6-type 139 -j DROP",
    "-A nixos-fw -p ipv6-icmp -j nixos-fw-accept",
    "-A nixos-fw -d fe80::/64 -p udp -m udp --dport 546 -j nixos-fw-accept",
    "-A nixos-fw -j nixos-fw-log-refuse",
]
MSA2_INPUT = [
    "-N MANAMESH-HOST",
    "-A MANAMESH-HOST -m conntrack --ctstate RELATED,ESTABLISHED -m comment --comment "
    "\"manamesh: a reply to the host\\'s own call\" -j RETURN",
    "-A MANAMESH-HOST -p udp -m udp --dport 51820 -m comment --comment "
    "\"manamesh: the mesh\\'s port, the one door (ADR-0068 #3)\" -j RETURN",
    "-A MANAMESH-HOST -i docker0 -m pkttype --pkt-type unicast -m limit --limit 6/hour "
    "--limit-burst 3 -m comment --comment \"manamesh: sampled record of a refused call\" "
    "-j LOG --log-prefix \"manamesh-host-deny: \"",
    "-A MANAMESH-HOST -i docker0 -m comment --comment \"manamesh: a container may not call its host\" -j DROP",
]


def live_walk(v4=LIVE_V4, v6=LIVE_V6):
    return walk(live(v4, v6), 51820, "wt0")


def with_input(table, *lines):
    """The table with lines placed just before INPUT's jump into nixos-fw, as `-I` would."""
    out = []
    for line in table:
        if line == "-A INPUT -j nixos-fw":
            out.extend(lines)
        out.append(line)
    return out


class TheLiveTables(unittest.TestCase):
    """A box's table as netfilter holds it — the form msa2's reporter reads off every box."""

    def test_a_box_as_measured_passes(self):
        accepted, violations = live_walk()
        self.assertEqual(violations, [])
        self.assertIn("v6: DHCPv6 client", accepted)

    def test_msa2s_fence_chain_before_the_jump_passes(self):
        table = [line for line in LIVE_V4 if not line.startswith("-A INPUT -j nixos-fw")]
        table = MSA2_INPUT + table + ["-A INPUT -j MANAMESH-HOST", "-A INPUT -j nixos-fw"]
        self.assertEqual(live_walk(v4=table)[1], [])

    def test_a_door_opened_by_hand_reds(self):  # the drill: `iptables -I nixos-fw 1 …`
        table = ["-A nixos-fw -p tcp -m tcp --dport 65000 -j nixos-fw-accept" if line == "-N nixos-fw"
                 else line for line in LIVE_V4]
        table.insert(3, "-N nixos-fw")
        v = live_walk(v4=table)[1]
        self.assertEqual(v, ["v4: nixos-fw accepts from the LAN: -p tcp --dport 65000 -j nixos-fw-accept"])

    def test_an_accept_put_on_input_by_hand_reds(self):
        v = live_walk(v6=with_input(LIVE_V6, "-A INPUT -s 192.168.36.0/24 -j ACCEPT"))[1]
        self.assertEqual(len(v), 1, v)
        self.assertTrue(v[0].startswith("v6: INPUT accepts"))

    def test_a_return_put_on_input_by_hand_reds(self):
        v = live_walk(v4=with_input(LIVE_V4, "-A INPUT -p tcp -m tcp --dport 80 -j RETURN"))[1]
        self.assertEqual(len(v), 1, v)
        self.assertIn("ACCEPT policy", v[0])

    def test_a_flushed_firewall_reds(self):  # `iptables -F nixos-fw`
        v = live_walk(v4=[line for line in LIVE_V4 if not line.startswith("-A nixos-fw ")])[1]
        self.assertIn("v4: nixos-fw does not end in nixos-fw-log-refuse — no default deny", v)

    def test_an_empty_table_is_unread(self):
        v = live_walk(v4=[], v6=[])[1]
        self.assertEqual(len(v), 2, v)
        self.assertIn("unread", v[0])


if __name__ == "__main__":
    unittest.main()
