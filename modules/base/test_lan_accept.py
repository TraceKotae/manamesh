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
ip46tables -P FORWARD DROP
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

    def test_a_forward_accept_a_module_adds_reds(self):  # an extraCommands line on a flake host
        v = lan("ip46tables -A FORWARD -p tcp --dport 80 -j ACCEPT")
        self.assertEqual(v, ["v4: FORWARD forwards from the LAN: -p tcp --dport 80 -j ACCEPT",
                             "v6: FORWARD forwards from the LAN: -p tcp --dport 80 -j ACCEPT"])

    # Where a forwarded packet ENDS (ADR-0068 #11): what no rule claims takes FORWARD's policy.

    def test_forward_left_at_its_accept_policy_reds(self):  # the module shape before #11
        v = lan(base=BASE.replace("ip46tables -P FORWARD DROP\n", ""))
        self.assertEqual(v, [
            f"{fam}: a packet from the LAN can reach the end of FORWARD and take its ACCEPT policy "
            "— the box hands on what no rule allows" for fam in ("v4", "v6")])

    def test_an_ipv4_only_drop_policy_leaves_ipv6_red(self):
        v = lan(base=BASE.replace("ip46tables -P FORWARD DROP\n", "iptables -w -P FORWARD DROP\n"))
        self.assertEqual(len(v), 1, v)
        self.assertTrue(v[0].startswith("v6: a packet from the LAN can reach the end of FORWARD"))

    def test_the_last_policy_set_is_the_one_read(self):  # a later line puts ACCEPT back
        v = lan("iptables -w -P FORWARD ACCEPT")
        self.assertEqual(len(v), 1, v)
        self.assertTrue(v[0].startswith("v4: a packet from the LAN can reach the end of FORWARD"))


# A live table as a box serves it (`iptables -S`, both families), read 2026-10-14 from wallpi's
# facts — the shape every Pi, nixci, nas and kopia hold; msa2's adds MANAMESH-HOST before nixos-fw.
# FORWARD's policy is DROP as ADR-0068 #11 sets it; every box read ACCEPT before
# (test_a_box_as_measured_before_the_drop_policy_reds).
LIVE_V4 = """\
-P INPUT ACCEPT
-P FORWARD DROP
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


def accepting(table):
    """The table with FORWARD's policy at ACCEPT, as every box held it before ADR-0068 #11."""
    return [line.replace("-P FORWARD DROP", "-P FORWARD ACCEPT") for line in table]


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

    def test_a_box_as_measured_before_the_drop_policy_reds(self):  # all eight, 2026-10-16
        v = live_walk(v4=accepting(LIVE_V4), v6=accepting(LIVE_V6))[1]
        self.assertEqual(v, [
            f"{fam}: a packet from the LAN can reach the end of FORWARD and take its ACCEPT policy "
            "— the box hands on what no rule allows" for fam in ("v4", "v6")])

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


# The FORWARD side of a box that runs docker 29, read 2026-10-16 from forgepi's facts — its forge
# network's bridge beside docker0; nixci holds the same with docker0 alone, and msa2 adds its own
# chains (below). No port was published on any of the three that day.
DOCKER_V4 = """\
-N DOCKER
-N DOCKER-BRIDGE
-N DOCKER-CT
-N DOCKER-FORWARD
-N DOCKER-INTERNAL
-N DOCKER-USER
-N MANAMESH-LAN
-A FORWARD -j DOCKER-USER
-A FORWARD -j DOCKER-FORWARD
-A DOCKER ! -i docker0 -o docker0 -j DROP
-A DOCKER ! -i br-74eafb7de5bd -o br-74eafb7de5bd -j DROP
-A DOCKER-BRIDGE -o docker0 -j DOCKER
-A DOCKER-BRIDGE -o br-74eafb7de5bd -j DOCKER
-A DOCKER-CT -o docker0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
-A DOCKER-CT -o br-74eafb7de5bd -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
-A DOCKER-FORWARD -j DOCKER-CT
-A DOCKER-FORWARD -j DOCKER-INTERNAL
-A DOCKER-FORWARD -j DOCKER-BRIDGE
-A DOCKER-FORWARD -i docker0 -j ACCEPT
-A DOCKER-FORWARD -i br-74eafb7de5bd -j ACCEPT
-A DOCKER-USER -j MANAMESH-LAN
-A MANAMESH-LAN -s 172.16.0.0/12 -d 192.168.0.0/16 -m limit --limit 6/hour --limit-burst 3 \
-m comment --comment "manamesh: sampled record of a denied reach" -j LOG --log-prefix "manamesh-lan-deny: "
-A MANAMESH-LAN -s 172.16.0.0/12 -d 192.168.0.0/16 -m comment --comment \
"manamesh: private space off-limits to containers" -j DROP
""".splitlines()
DOCKER_V6 = [line for line in DOCKER_V4 if "MANAMESH" not in line and "br-" not in line
             and "docker0" not in line]
# msa2's own chains on its FORWARD side (hosts/msa2/container-egress.nix), two of each kind.
MSA2_FORWARD = [
    "-N MANAMESH-MESH",
    "-N MANAMESH-VETH",
    "-N MANAMESH-VETH-FWD",
    "-A FORWARD -j MANAMESH-VETH-FWD",
    "-A DOCKER-USER -j MANAMESH-MESH",
    "-A DOCKER-USER -j MANAMESH-VETH",
    "-A MANAMESH-MESH -s 172.16.0.0/12 -d 100.64.0.0/10 -m comment --comment "
    "\"manamesh: a container reaches the mesh by its own interface or not at all\" -j DROP",
    "-A MANAMESH-MESH -d 100.64.0.0/10 -i br-+ -m comment --comment "
    "\"manamesh: a container reaches the mesh by its own interface or not at all\" -j DROP",
    "-A MANAMESH-VETH -s 172.16.0.0/12 -o ve-+ -m comment --comment "
    "\"manamesh: container-land may not enter a lane-1 cable\" -j DROP",
    "-A MANAMESH-VETH-FWD -i ve-ntfy -m comment --comment \"manamesh: ntfy container egress\" -j ACCEPT",
    "-A MANAMESH-VETH-FWD -o ve-ntfy -m conntrack --ctstate RELATED,ESTABLISHED -m comment "
    "--comment \"manamesh: ntfy container return path\" -j ACCEPT",
    "-A MANAMESH-VETH-FWD -i ve-claudeusage -m comment --comment "
    "\"manamesh: claudeusage container egress\" -j ACCEPT",
    "-A MANAMESH-VETH-FWD -o ve-claudeusage -m conntrack --ctstate RELATED,ESTABLISHED -m comment "
    "--comment \"manamesh: claudeusage container return path\" -j ACCEPT",
]
# docker 29's two lines for `-p 8080:80` on docker0 — the accept is the filter table's half (its
# DNAT is the nat table's, which no box serves)
PUBLISHED = "-A DOCKER -d 172.16.0.2/32 ! -i docker0 -o docker0 -p tcp -m tcp --dport 80 -j ACCEPT"


def docker_box(*extra, v4=DOCKER_V4):
    """A docker box's v4 table: wallpi's INPUT side and docker's FORWARD side, extra lines first
    in their chains — where docker puts a published port's accept, ahead of its drop."""
    return list(extra) + LIVE_V4 + v4


class TheForwardedPath(unittest.TestCase):
    """What a packet from the LAN meets on its way through a box (ADR-0068 #10)."""

    def doors(self, *extra, v4=DOCKER_V4, v6=None):
        return live_walk(v4=docker_box(*extra, v4=v4),
                         v6=LIVE_V6 + (DOCKER_V6 if v6 is None else v6))[1]

    def test_a_docker_box_as_measured_passes(self):
        accepted, violations = live_walk(v4=docker_box(), v6=LIVE_V6 + DOCKER_V6)
        self.assertEqual(violations, [])
        self.assertIn("v4: forwarded replies", accepted)

    def test_msa2s_chains_as_measured_pass(self):
        self.assertEqual(self.doors(*MSA2_FORWARD), [])

    def test_a_published_port_reds_by_chain_and_rule(self):
        self.assertEqual(self.doors(PUBLISHED), [
            "v4: DOCKER forwards from the LAN: -d 172.16.0.2/32 ! -i docker0 -o docker0 -p tcp "
            "--dport 80 -j ACCEPT"])

    def test_a_published_port_on_ipv6_reds(self):  # a network with IPv6 on gets docker's v6 jumps
        v = self.doors(v6=DOCKER_V6 + [
            "-A DOCKER-BRIDGE -o docker0 -j DOCKER",
            "-A DOCKER -d fd00::2/128 ! -i docker0 -o docker0 -p tcp -m tcp --dport 80 -j ACCEPT"])
        self.assertEqual(len(v), 1, v)
        self.assertTrue(v[0].startswith("v6: DOCKER forwards from the LAN"))

    def test_a_forward_accept_put_by_hand_reds(self):  # the drill's other shape
        self.assertEqual(self.doors("-A FORWARD -i wlo1 -j ACCEPT"),
                         ["v4: FORWARD forwards from the LAN: -i wlo1 -j ACCEPT"])

    def test_new_connections_to_a_bridge_by_state_red(self):
        v = self.doors("-A DOCKER-CT -o docker0 -m conntrack --ctstate NEW,RELATED,ESTABLISHED -j ACCEPT")
        self.assertEqual(len(v), 1, v)
        self.assertIn("DOCKER-CT forwards from the LAN", v[0])

    def test_a_wildcard_or_unknown_interface_may_be_the_lans(self):
        for iface in ("br-+", "ve-+", "forge0"):
            with self.subTest(iface=iface):
                self.assertEqual(len(self.doors(f"-A FORWARD -i {iface} -j ACCEPT")), 1)

    def test_a_jump_only_a_container_takes_is_not_followed(self):
        side = ["-N side", "-A side -j ACCEPT"]
        self.assertEqual(self.doors("-A FORWARD -i docker0 -j side", *side), [])
        v = self.doors("-A FORWARD ! -i docker0 -j side", *side)
        self.assertEqual(v, ["v4: side forwards from the LAN: -j ACCEPT"])

    def test_a_forwarded_target_it_does_not_know_is_unread(self):
        v = self.doors("-A DOCKER-USER -j SOMEWHERE")
        self.assertEqual(len(v), 1, v)
        self.assertIn("DOCKER-USER jumps to SOMEWHERE", v[0])
        self.assertIn("unread", v[0])

    # Where a forwarded packet ENDS (ADR-0068 #11).

    def end(self, *extra, v4=DOCKER_V4):
        """The docker box's v4 verdicts with FORWARD's policy at ACCEPT, extra lines first."""
        return live_walk(v4=accepting(docker_box(*extra, v4=v4)), v6=LIVE_V6 + DOCKER_V6)[1]

    def test_an_accept_policy_hands_on_what_no_rule_claims(self):  # nixci and forgepi, before
        self.assertEqual(self.end(), [
            "v4: a packet from the LAN can reach the end of FORWARD and take its ACCEPT policy "
            "— the box hands on what no rule allows"])

    def test_msa2s_cables_under_an_accept_policy_red(self):  # a new connection to a lane-1 cable
        self.assertEqual(len(self.end(*MSA2_FORWARD)), 1)

    def test_a_refusal_every_lan_packet_meets_ends_it_too(self):
        self.assertEqual(self.end(v4=DOCKER_V4 + ["-A FORWARD -j DROP"]), [])

    def test_a_refusal_one_interface_meets_does_not(self):  # another LAN leg passes it
        self.assertEqual(len(self.end(v4=DOCKER_V4 + ["-A FORWARD -i wlo1 -j DROP"])), 1)

    def test_a_return_before_the_refusal_reds(self):
        v = self.end(v4=["-A FORWARD -s 192.168.36.0/24 -j RETURN"] + DOCKER_V4 + ["-A FORWARD -j DROP"])
        self.assertEqual(len(v), 1, v)
        self.assertIn("end of FORWARD", v[0])

    def test_a_return_into_the_drop_policy_is_no_door(self):  # it ends in the refusal
        self.assertEqual(self.doors("-A DOCKER-USER -s 192.168.36.0/24 -j RETURN"), [])


if __name__ == "__main__":
    unittest.main()
