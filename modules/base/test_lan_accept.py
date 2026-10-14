"""The LAN side of every flake host: the mesh's port and nothing else (ADR-0068 amendment #6).

Walks each host's RENDERED firewall — the start script NixOS's firewall module emits, not the
options that feed it — so an accept another module adds (an `openFirewall`, an `extraCommands`
line, a chain hung off INPUT) reds here by host and rule. What a host may accept from outside the
mesh: loopback, replies to its own connections, the mesh's own port on any interface, and — IPv6
only — NixOS's neighbour-discovery ICMPv6 and DHCPv6-client lines. Anything on the mesh interface
is NetBird policy's to decide, not this walk's. The mesh's port and interface are read as each
host's agent is declared (HOSTS_JSON, built by the flake check `host-lan-accept-test`).

A script this walk cannot read — no INPUT hook, no accept rules, not the iptables shape — is a
failure, never a pass: a host moved to another firewall backend must be read again by hand.
"""

import json
import os
import shlex
import unittest

FAMILIES = {"ip46tables": ("v4", "v6"), "iptables": ("v4",), "ip6tables": ("v6",)}
ACCEPTS = {"ACCEPT", "nixos-fw-accept"}
BUILTIN_TARGETS = {"ACCEPT", "DROP", "REJECT", "RETURN", "LOG", "nixos-fw-accept",
                   "nixos-fw-refuse", "nixos-fw-log-refuse"}
VALUED = {"-t", "-i", "-o", "-p", "-s", "-d", "--dport", "--sport", "--ctstate", "--state",
          "--icmp-type", "--icmpv6-type", "-j", "-g", "--log-prefix", "--log-level", "--pkt-type",
          "--limit", "--limit-burst"}


def calls(script):
    """Every iptables call in the script: (families, args), shell plumbing stripped."""
    for raw in script.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            toks = shlex.split(line)
        except ValueError:
            continue
        if not toks or toks[0] not in FAMILIES:
            continue
        args = []
        for t in toks[1:]:
            if t in ("||", "&&", "|", ";") or t.startswith("2>") or t.startswith(">"):
                break
            if t != "-w":
                args.append(t)
        yield FAMILIES[toks[0]], args


def parse(args):
    """One rule as {table, op, chain, opts, other}; None for a call that adds no rule."""
    table, op, chain, opts, other = "filter", None, None, {}, []
    i = 0
    while i < len(args):
        t = args[i]
        if t == "!" and i + 2 < len(args) and args[i + 1] in VALUED:
            # `! -i wt0` is every interface BUT the mesh: kept as its own key, so it can
            # never read as the option it negates
            opts["!" + args[i + 1]] = args[i + 2]
            i += 3
            continue
        if t in ("-A", "-I") and i + 1 < len(args):
            op, chain = t, args[i + 1]
            i += 2
            if op == "-I" and i < len(args) and args[i].isdigit():
                i += 1
            continue
        if t == "-t" and i + 1 < len(args):
            table = args[i + 1]
            i += 2
            continue
        if t == "-m" and i + 1 < len(args):
            i += 2  # a match module's name; its options follow on their own
            continue
        if t in VALUED and i + 1 < len(args):
            opts[t] = args[i + 1]
            i += 2
            continue
        other.append(t)  # a negation, an unknown option: never part of an allowed shape
        i += 1
    if op is None:
        return None
    return {"table": table, "op": op, "chain": chain, "opts": opts, "other": other}


def walk(script, mesh_port, mesh_iface):
    """(accepted, violations): what the host takes from outside the mesh, and what it must not."""
    rules = []  # (family, rule)
    for fams, args in calls(script):
        r = parse(args)
        if r is None or r["table"] != "filter":
            continue
        for fam in fams:
            rules.append((fam, r))
    violations, accepted = [], []
    for fam in ("v4", "v6"):
        mine = [r for f, r in rules if f == fam]
        hooked = any(r["chain"] == "INPUT" and r["opts"].get("-j") == "nixos-fw" for r in mine)
        if not hooked:
            violations.append(f"{fam}: INPUT never jumps to nixos-fw — unread, not the shape this walk reads")
            continue
        if not any(r["chain"] == "nixos-fw" and r["opts"].get("-j") == "nixos-fw-log-refuse"
                   and not r["opts"].keys() - {"-j"} and not r["other"] for r in mine):
            violations.append(f"{fam}: nixos-fw does not end in nixos-fw-log-refuse — no default deny")
        # chains reachable from INPUT, following jumps to chains this script defines
        reach, todo = set(), ["INPUT"]
        while todo:
            c = todo.pop()
            if c in reach or c == "nixos-fw-accept":
                continue
            reach.add(c)
            for r in mine:
                if r["chain"] == c:
                    tgt = r["opts"].get("-j") or r["opts"].get("-g")
                    if tgt and tgt not in BUILTIN_TARGETS:
                        todo.append(tgt)
        mesh_door = False
        for r in mine:
            if r["chain"] not in reach or (r["opts"].get("-j") or r["opts"].get("-g")) not in ACCEPTS:
                continue
            o, extra = r["opts"], set(r["opts"]) - {"-j", "-g"}
            shape = None
            if o.get("-i") == mesh_iface:
                shape = "mesh interface"
            elif o.get("-i") == "lo" and extra == {"-i"} and not r["other"]:
                shape = "loopback"
            elif (extra == {"--ctstate"} and not r["other"]
                  and set(o["--ctstate"].split(",")) == {"ESTABLISHED", "RELATED"}):
                shape = "replies"
            elif (extra == {"-p", "--dport"} and not r["other"]
                  and o["-p"] == "udp" and o["--dport"] == str(mesh_port)):
                shape, mesh_door = "the mesh's port", True
            elif (fam == "v6" and extra == {"-p"} and not r["other"]
                  and o["-p"] in ("icmpv6", "ipv6-icmp")):
                shape = "ICMPv6 (neighbour discovery)"
            elif (fam == "v6" and extra == {"-d", "-p", "--dport"} and not r["other"]
                  and o["-d"] == "fe80::/64" and o["-p"] == "udp" and o["--dport"] == "546"):
                shape = "DHCPv6 client"
            text = " ".join(f"{k} {v}" for k, v in o.items()) + (" " + " ".join(r["other"]) if r["other"] else "")
            if shape is None:
                violations.append(f"{fam}: {r['chain']} accepts from the LAN: {text.strip()}")
            else:
                accepted.append(f"{fam}: {shape}")
        if not mesh_door:
            violations.append(f"{fam}: udp/{mesh_port} is not accepted on the LAN — the mesh's direct "
                              "path between the boxes would fall to the relay")
    return accepted, violations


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


if __name__ == "__main__":
    unittest.main()
