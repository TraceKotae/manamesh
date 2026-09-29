"""What a container may ask of msa2 itself, decided by walking the rules the unit installs.

ADR-0068's first two chains sit in FORWARD, and a packet a container sends to msa2 ITSELF
never passes FORWARD: every address the host holds is delivered locally, through INPUT. So
every container reached whatever the host firewall opens on all interfaces — sshd answered
from inside a pod over IPv4, and from inside a lane-1 container over its cable's IPv4 host
end AND over IPv6 link-local, which no IPv4 chain can see (measured 2026-09-28/29). The third
chain, MANAMESH-HOST (amendment #3), keys on where a packet COMES FROM — a container's
interface, or for IPv4 a container-land source — never on which host address it names,
because the host holds more addresses than anyone lists.

Walked the way its siblings are: against the RENDERED unit script, for a table of packets,
asserting the verdict each gets — including interfaces and ports nobody wrote down. A verdict
of RETURN hands the packet back to the host firewall, which still decides; FALLTHROUGH means
no rule here matched, which is the same thing. Only DROP is this chain's own word.
"""

import ipaddress
import os
import re
import unittest

CHAIN = "MANAMESH-HOST"
FAMILIES = ("iptables", "ip6tables")

# A container of each kind, as measured on msa2 (2026-09-29): a docker street and its pod,
# docker's default bridge, and a lane-1 cable with both of its addresses.
STREET, POD = "br-a50136884692", "172.16.8.2"
DOCKER0, DOCKER0_CTR = "docker0", "172.17.0.2"
CABLE, CABLE_CTR, CABLE_CTR_V6 = "ve-hub", "172.31.246.2", "fe80::14e1:70ff:fec1:7f9"
CONTAINERS = (
    ("iptables", STREET, POD),
    ("iptables", DOCKER0, DOCKER0_CTR),
    ("iptables", CABLE, CABLE_CTR),
    ("ip6tables", CABLE, CABLE_CTR_V6),
    ("ip6tables", STREET, "fe80::1"),
    ("ip6tables", DOCKER0, "fe80::2"),
)


def _env(name):
    value = os.environ.get(name)
    if not value:
        raise AssertionError(
            f"{name} is unset — this suite must be handed the rendered unit script and the mesh "
            "port as evaluated. It fails loudly rather than skipping: a policy test that "
            "quietly does not run is the failure mode it exists to prevent."
        )
    return value


def _script():
    with open(_env("HOST_RULES"), encoding="utf-8") as fh:
        return re.sub(r"\\\n\s*", " ", fh.read())


def mesh_port():
    return int(_env("MESH_PORT"))


def _rules(family):
    """The `-A MANAMESH-HOST` rules one family installs, in order, parsed into match dicts."""
    parsed = []
    for line in _script().splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if not line.startswith(f"{family} -A {CHAIN} "):
            continue
        iface = re.search(r"(! )?-i (\S+)", line)
        src = re.search(r" -s (\S+)", line)
        proto = re.search(r" -p (\S+)", line)
        dport = re.search(r" --dport (\S+)", line)
        ctstate = re.search(r" --ctstate (\S+)", line)
        icmpv6 = re.search(r" --icmpv6-type (\S+)", line)
        pkttype = re.search(r" --pkt-type (\S+)", line)
        target = re.search(r" -j (\S+)", line)
        parsed.append({
            "raw": line,
            "iface": iface.group(2) if iface else None,
            "iface_neg": bool(iface and iface.group(1)),
            "src": src.group(1) if src else None,
            "proto": proto.group(1) if proto else None,
            "dport": int(dport.group(1)) if dport else None,
            "ctstate": ctstate.group(1).split(",") if ctstate else None,
            "icmpv6": icmpv6.group(1) if icmpv6 else None,
            "pkttype": pkttype.group(1) if pkttype else None,
            "target": target.group(1) if target else None,
            "sampled": " -m limit " in line,
        })
    if not parsed:
        raise AssertionError(f"no `{family} -A {CHAIN}` rules found in the rendered script")
    return parsed


def _iface_matches(pattern, name):
    """iptables interface matching: a trailing `+` is a prefix wildcard, else exact."""
    if pattern.endswith("+"):
        return name.startswith(pattern[:-1])
    return name == pattern


def _in(addr, net):
    a, n = ipaddress.ip_address(addr), ipaddress.ip_network(net)
    return a.version == n.version and a in n


def verdict(family, iface, src, proto="tcp", dport=None, ctstate="NEW",
            icmpv6=None, pkttype="unicast"):
    """Walk the chain the way the kernel would; the first terminating match wins.
    Returns (verdict, logged)."""
    logged = False
    for rule in _rules(family):
        if rule["ctstate"] and ctstate not in rule["ctstate"]:
            continue
        if rule["iface"] and _iface_matches(rule["iface"], iface) == rule["iface_neg"]:
            continue
        if rule["src"] and not _in(src, rule["src"]):
            continue
        if rule["proto"] and rule["proto"] != proto:
            continue
        if rule["dport"] is not None and rule["dport"] != dport:
            continue
        if rule["icmpv6"] and rule["icmpv6"] != icmpv6:
            continue
        if rule["pkttype"] and rule["pkttype"] != pkttype:
            continue
        if rule["target"] == "LOG":
            logged = True
            continue
        return rule["target"], logged
    return "FALLTHROUGH", logged


class TestTheHostTakesNoCallFromAContainer(unittest.TestCase):

    def test_sshd_from_every_kind_of_container_and_both_families(self):
        # The measured answers, pinned: a pod on its street, and a lane-1 cable over IPv4 AND
        # IPv6 link-local — the one neither FORWARD chain could ever see.
        for family, iface, src in CONTAINERS:
            self.assertEqual(verdict(family, iface, src, "tcp", 22)[0], "DROP",
                             f"{family} {iface} {src}")

    def test_ping_and_every_other_door(self):
        for family, iface, src in CONTAINERS:
            icmp = "icmp" if family == "iptables" else "ipv6-icmp"
            self.assertEqual(verdict(family, iface, src, icmp, icmpv6="echo-request")[0], "DROP",
                             f"{family} {iface} ping")
            for proto, port in (("tcp", 111), ("udp", 111), ("udp", 5353), ("tcp", 5355),
                                ("tcp", 5000), ("tcp", 8720), ("tcp", 8722), ("udp", 53)):
                self.assertEqual(verdict(family, iface, src, proto, port)[0], "DROP",
                                 f"{family} {iface} {proto}/{port}")

    def test_a_port_the_host_opens_tomorrow(self):
        # The property: the answer for a door nobody wrote down is no.
        for family, iface, src in CONTAINERS:
            for proto, port in (("tcp", 12345), ("udp", 60000), ("tcp", 443)):
                self.assertEqual(verdict(family, iface, src, proto, port)[0], "DROP",
                                 f"{family} {iface} {proto}/{port}")

    def test_the_mesh_port_over_tcp_is_no_door(self):
        for family, iface, src in CONTAINERS:
            self.assertEqual(verdict(family, iface, src, "tcp", mesh_port())[0], "DROP")

    def test_a_container_that_does_not_exist_yet(self):
        # Keyed on the runtimes' interface names, not a member list.
        self.assertEqual(verdict("iptables", "ve-newsvc", "172.31.200.2", "tcp", 22)[0], "DROP")
        self.assertEqual(verdict("ip6tables", "ve-newsvc", "fe80::9", "tcp", 22)[0], "DROP")
        self.assertEqual(verdict("iptables", "br-0123456789ab", "172.16.40.2", "tcp", 22)[0],
                         "DROP")

    def test_a_street_named_nobody_expected_is_caught_by_its_address(self):
        # A compose network given a bridge name of its own still takes its subnet from the
        # pool (ADR-0063, asserted in container-egress.nix) — fired in the rig as `foo0`.
        self.assertEqual(verdict("iptables", "foo0", "172.16.30.2", "tcp", 22)[0], "DROP")

    def test_the_refusal_is_logged_but_only_a_knock(self):
        result, logged = verdict("iptables", CABLE, CABLE_CTR, "tcp", 22)
        self.assertEqual((result, logged), ("DROP", True))
        result, logged = verdict("ip6tables", CABLE, CABLE_CTR_V6, "tcp", 22)
        self.assertEqual((result, logged), ("DROP", True))
        # A cable's multicast (resolved's mDNS and LLMNR, IGMP) is dropped unlogged — noise.
        result, logged = verdict("iptables", CABLE, CABLE_CTR, "udp", 5353, pkttype="multicast")
        self.assertEqual((result, logged), ("DROP", False))


class TestTheMeshDoorStaysOpen(unittest.TestCase):
    """Daniel, 2026-09-29: "going with 51820 as the only allowed port is the correct
    approach." WireGuard and NetBird's ICE share it; six containers ran their tunnel to msa2's
    own agent over the local path when measured, and what rides a tunnel is NetBird policy."""

    def test_every_kind_of_container_in_both_families(self):
        for family, iface, src in CONTAINERS:
            self.assertEqual(verdict(family, iface, src, "udp", mesh_port())[0], "RETURN",
                             f"{family} {iface}")

    def test_the_port_is_the_agents_own(self):
        # Resolved at eval from manamesh.netbirdHost.wireguardPort — never typed twice.
        for family in FAMILIES:
            door = [r for r in _rules(family)
                    if r["target"] == "RETURN" and r["proto"] == "udp"]
            self.assertEqual([r["dport"] for r in door], [mesh_port()], family)

    def test_its_neighbours_are_not_doors(self):
        for family, iface, src in CONTAINERS:
            for port in (mesh_port() - 1, mesh_port() + 1):
                self.assertEqual(verdict(family, iface, src, "udp", port)[0], "DROP")

    def test_ipv6_keeps_the_neighbour_discovery_the_door_needs(self):
        # Fired in the rig: without a container's advertisement the host cannot send its
        # reply, and the cable's v6 mesh port went dark once the host's cache went stale.
        for kind in ("neighbour-solicitation", "neighbour-advertisement"):
            self.assertEqual(verdict("ip6tables", CABLE, CABLE_CTR_V6, "ipv6-icmp",
                                     icmpv6=kind, ctstate="INVALID")[0], "RETURN", kind)
        # ...and nothing else of ICMPv6: an echo, a router solicitation, a redirect.
        for kind in ("echo-request", "router-solicitation", "redirect"):
            self.assertEqual(verdict("ip6tables", CABLE, CABLE_CTR_V6, "ipv6-icmp",
                                     icmpv6=kind)[0], "DROP", kind)


class TestTheHostStillCallsItsContainers(unittest.TestCase):

    def test_a_reply_passes(self):
        # The users checks through a pod's nginx, the host's agent dialling a tunnel — the
        # container's answer is no call at all. ICMP errors about the host's own traffic too.
        for family, iface, src in CONTAINERS:
            for state in ("ESTABLISHED", "RELATED"):
                self.assertEqual(verdict(family, iface, src, "tcp", 43210, ctstate=state)[0],
                                 "RETURN", f"{family} {iface} {state}")


class TestNotThisChainsBusiness(unittest.TestCase):
    """Traffic that is not a container's is handed back untouched."""

    def test_the_lan(self):
        self.assertEqual(verdict("iptables", "enp3s0", "192.168.28.50", "tcp", 22)[0],
                         "FALLTHROUGH")
        self.assertEqual(verdict("ip6tables", "enp3s0", "fe80::5", "tcp", 22)[0], "FALLTHROUGH")

    def test_the_mesh(self):
        # Mesh traffic arrives on the host agent's own interface; NetBird policy decides.
        self.assertEqual(verdict("iptables", "wt0", "100.94.1.94", "tcp", 22)[0], "FALLTHROUGH")

    def test_the_host_talking_to_itself(self):
        # Including from one of its own street addresses, which is in the pool.
        self.assertEqual(verdict("iptables", "lo", "127.0.0.1", "tcp", 22)[0], "FALLTHROUGH")
        self.assertEqual(verdict("iptables", "lo", "172.16.8.1", "tcp", 22)[0], "FALLTHROUGH")
        self.assertEqual(verdict("ip6tables", "lo", "::1", "tcp", 22)[0], "FALLTHROUGH")


class TestTheShape(unittest.TestCase):
    """Structure, asserted directly — the verdicts above depend on it holding."""

    def test_nothing_is_ever_accepted(self):
        # A RETURN hands the packet back to the host firewall, which still decides; an
        # ACCEPT here would be a door this chain opened. It can only take away.
        for family in FAMILIES:
            accepts = [r["raw"] for r in _rules(family) if r["target"] == "ACCEPT"]
            self.assertEqual(accepts, [], family)

    def test_the_only_returns(self):
        # Replies, the mesh's port, and (IPv6) the neighbour discovery a link needs. A new
        # RETURN is a new door — an ADR-0068 amendment, not a rule; this is what forces it.
        for family in FAMILIES:
            kinds = []
            for r in [r for r in _rules(family) if r["target"] == "RETURN"]:
                self.assertIsNone(r["iface"], f"a door for one interface only: {r['raw']}")
                self.assertIsNone(r["src"], f"a door for one source only: {r['raw']}")
                if r["ctstate"]:
                    self.assertEqual(sorted(r["ctstate"]), ["ESTABLISHED", "RELATED"], r["raw"])
                    kinds.append("reply")
                elif r["proto"] == "udp":
                    self.assertEqual(r["dport"], mesh_port(), r["raw"])
                    kinds.append("mesh")
                else:
                    self.assertEqual(r["proto"], "ipv6-icmp", r["raw"])
                    kinds.append(r["icmpv6"])
            want = ["reply", "mesh"] + (["neighbour-solicitation", "neighbour-advertisement"]
                                        if family == "ip6tables" else [])
            self.assertEqual(kinds, want, family)

    def test_the_returns_come_before_every_deny(self):
        for family in FAMILIES:
            targets = [r["target"] for r in _rules(family)]
            last_return = max(i for i, t in enumerate(targets) if t == "RETURN")
            first_drop = min(i for i, t in enumerate(targets) if t == "DROP")
            self.assertLess(last_return, first_drop, family)
            self.assertEqual(targets[-1], "DROP", family)

    def test_every_deny_is_keyed_and_nothing_narrows_it(self):
        for family in FAMILIES:
            for r in [r for r in _rules(family) if r["target"] == "DROP"]:
                keyed = (r["iface"] and not r["iface_neg"]) or (r["iface_neg"] and r["src"])
                self.assertTrue(keyed, f"a deny that names no container: {r['raw']}")
                for narrowing in (" -p ", "--dport", "--sport", "--ctstate", "-m limit",
                                  "--pkt-type"):
                    self.assertNotIn(narrowing, r["raw"], f"deny narrowed by {narrowing!r}")

    def test_every_container_interface_is_denied_in_both_families(self):
        for family in FAMILIES:
            keys = {r["iface"] for r in _rules(family)
                    if r["target"] == "DROP" and not r["iface_neg"]}
            self.assertEqual(keys, {"br-+", "docker0", "ve-+"}, family)

    def test_every_deny_is_logged_first_sampled_and_unicast(self):
        for family in FAMILIES:
            rules = _rules(family)
            for i, r in enumerate(rules):
                if r["target"] != "DROP":
                    continue
                log = rules[i - 1]
                self.assertEqual(log["target"], "LOG", f"no LOG ahead of {r['raw']}")
                self.assertEqual((log["iface"], log["iface_neg"], log["src"]),
                                 (r["iface"], r["iface_neg"], r["src"]), "LOG keyed differently")
                self.assertTrue(log["sampled"], f"unrated LOG: {log['raw']}")
                self.assertEqual(log["pkttype"], "unicast", log["raw"])
                self.assertIn('--log-prefix "manamesh-host-deny: "', log["raw"])


class TestItIsHookedAtTheTopOfInput(unittest.TestCase):

    def test_both_families_idempotently(self):
        script = _script()
        for family in FAMILIES:
            self.assertIn(f"{family} -N {CHAIN} 2>/dev/null || {family} -F {CHAIN}", script)
            self.assertIn(f"{family} -C INPUT -j {CHAIN}", script)
            self.assertIn(f"{family} -I INPUT 1 -j {CHAIN}", script)


if __name__ == "__main__":
    unittest.main()
