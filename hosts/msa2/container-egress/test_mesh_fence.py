"""A container reaches the mesh by its own mesh interface or not at all — the fourth chain,
walked the way its siblings are: against the RENDERED unit script, for a table of packets.

ADR-0068's first three chains close the LAN, the other workloads on the box and msa2's own
doors, and none of them names the mesh. So a container with no mesh interface of its own — a
Kestra sandbox task, a CI job, any seat in the second before its sidecar has made one — sent
a request for a mesh address out by its default route; msa2 forwarded and masqueraded it out
of msa2's OWN mesh interface, and it arrived as msa2, with every grant of msa2's host peer.
Measured on msa2, 2026-10-05, from a plain container on docker's default bridge: Gatus, the
NAS's ssh port, GitLab, ntfy, the forge and Kestra's door all answered.

And this suite's sibling REQUIRED that: `test_the_mesh` asserted that a container's packet to
100.94.182.150:8080 falls through, as "where NetBird policy is the boundary". It is — for a
packet that enters the mesh through a peer of its own. What a pod sends into its own mesh
interface never comes this way at all: it leaves the pod's namespace as WireGuard to a relay
or a peer's public address. A packet from container-land that msa2 is asked to FORWARD to the
mesh is, without exception, somebody borrowing msa2's identity.

MANAMESH-MESH (amendment #4) therefore has no exception to test. A packet is a container's
when it carries a pool address OR arrives on a container's interface; it is bound for the
mesh when it names the mesh's address space OR would leave by msa2's mesh interface; every
pairing is dropped behind a log line sampled per flow.
"""

import ipaddress
import itertools
import os
import re
import unittest

CHAIN = "MANAMESH-MESH"
SIBLINGS = ("MANAMESH-LAN", "MANAMESH-VETH")

# The seats, as measured on msa2 (2026-10-05): a street and its pod, docker's default bridge,
# the CI street, Kestra's street (kestra-exec, whose bridge tasks leave from it), a lane-1
# cable, and the uplink.
STREET, POD = "br-dbd931f1f56f", "172.16.16.2"            # silverbullet-sync's seat
DOCKER0, DOCKER0_CTR = "docker0", "172.17.0.2"            # where the fence's reporter knocks
CI_STREET, CI_JOB = "br-f01ea7289621", "172.16.0.5"
KESTRA_STREET, KESTRA_EXEC = "br-f485bb0d513c", "172.16.6.2"
CANARY_STREET, CANARY = "br-8aa4b0a13bea", "172.16.1.2"
CABLE, CABLE_CTR = "ve-hub", "172.31.246.2"
UPLINK = "enp3s0"

# What they asked, all answered before the chain: Gatus on the Pi, the NAS's sshd, GitLab,
# ntfy, the forge, Kestra's door — mesh addresses msa2's own peer may reach.
GATUS, NAS, GITLAB, NTFY, FORGE, KESTRA = (
    "100.94.182.150", "100.94.1.94", "100.94.197.53", "100.94.40.26", "100.94.117.57",
    "100.94.231.201")


def _env(name):
    value = os.environ.get(name)
    if not value:
        raise AssertionError(
            f"{name} is unset — this suite must be handed the rendered unit script, its "
            "preStop and msa2's mesh interface as evaluated. It fails loudly rather than "
            "skipping: a policy test that quietly does not run is the failure it exists to prevent."
        )
    return value


def mesh_if():
    return _env("MESH_IFACE")


def _text(var):
    with open(_env(var), encoding="utf-8") as fh:
        return re.sub(r"\\\n\s*", " ", fh.read())


def _rules(chain=CHAIN):
    parsed = []
    for line in _text("EGRESS_RULES").splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if not line.startswith(f"iptables -A {chain} "):
            continue

        def arg(flag):
            m = re.search(rf" {flag} (\S+)", line)
            return m.group(1) if m else None

        parsed.append({
            "raw": line, "src": arg("-s"), "dst": arg("-d"), "iface_in": arg("-i"),
            "iface_out": arg("-o"), "target": arg("-j"),
        })
    if not parsed:
        raise AssertionError(f"no `-A {chain}` rules found in the rendered script")
    return parsed


def _iface_matches(pattern, name):
    if pattern.endswith("+"):
        return name.startswith(pattern[:-1])
    return name == pattern


def _matches(rule, src, dst, iface_in, iface_out):
    if rule["src"] and ipaddress.ip_address(src) not in ipaddress.ip_network(rule["src"]):
        return False
    if rule["dst"] and ipaddress.ip_address(dst) not in ipaddress.ip_network(rule["dst"]):
        return False
    if rule["iface_in"] and not _iface_matches(rule["iface_in"], iface_in):
        return False
    if rule["iface_out"] and not _iface_matches(rule["iface_out"], iface_out):
        return False
    return True


def verdict(src, dst, iface_in, iface_out, chains=(CHAIN,)):
    """Walk the chain(s) as the kernel would. Returns (verdict, lines logged, deciding rule)."""
    logged = 0
    for chain in chains:
        for rule in _rules(chain):
            if not _matches(rule, src, dst, iface_in, iface_out):
                continue
            if rule["target"] == "LOG":
                logged += 1
                continue
            return rule["target"], logged, rule
    return "FALLTHROUGH", logged, None


class TestAContainerDoesNotReachTheMeshAsMsa2(unittest.TestCase):
    """Every row answered on msa2 at 15:34Z on 2026-10-05, before the chain."""

    def assertDropped(self, src, dst, iface_in, iface_out=None):
        got, logged, _ = verdict(src, dst, iface_in, iface_out or mesh_if())
        self.assertEqual(got, "DROP", f"{src} via {iface_in} -> {dst}")
        self.assertEqual(logged, 1, f"{src} -> {dst}: a dropped packet writes one line, not {logged}")

    def test_the_canarys_own_request(self):
        # The one that was leaning on the hole: 172.16.1.2 -> Gatus, completed, every tick.
        self.assertDropped(CANARY, GATUS, CANARY_STREET)

    def test_docker0_to_everything_msa2_may_reach(self):
        for dst in (GATUS, NAS, GITLAB, NTFY, FORGE, KESTRA):
            self.assertDropped(DOCKER0_CTR, dst, DOCKER0)

    def test_a_ci_job(self):
        for dst in (GATUS, NAS, GITLAB, NTFY, FORGE, KESTRA):
            self.assertDropped(CI_JOB, dst, CI_STREET)

    def test_a_kestra_bridge_task(self):
        # Nested in kestra-exec, so it leaves from kestra-exec's street address.
        for dst in (GATUS, NAS, GITLAB, NTFY, FORGE, KESTRA):
            self.assertDropped(KESTRA_EXEC, dst, KESTRA_STREET)

    def test_a_seat_in_the_second_before_its_sidecar_has_an_interface(self):
        # silverbullet-sync's worker, 2026-10-04: its first connection left from the street.
        self.assertDropped(POD, GITLAB, STREET)
        self.assertDropped(POD, NTFY, STREET)

    def test_a_lane_1_cable(self):
        # Never answered — a cable is masqueraded out of the uplink alone — and no longer sent.
        self.assertDropped(CABLE_CTR, GATUS, CABLE)

    def test_an_address_in_the_mesh_space_nobody_holds(self):
        self.assertDropped(POD, "100.94.250.250", STREET)
        self.assertDropped(POD, "100.127.255.254", STREET, UPLINK)

    def test_the_mesh_space_wherever_it_would_leave(self):
        # Every sidecar asks 100.100.100.200 at its start — a cloud's metadata address, in the
        # shared space and not in the estate's block, so it leaves by the uplink. Dropped by
        # its address: expected background in the log, like the githubpi trickle.
        self.assertDropped(CANARY, "100.100.100.200", CANARY_STREET, UPLINK)

    def test_msa2s_mesh_interface_whatever_the_address(self):
        # A network NetBird routes to msa2 one day would have addresses nobody listed here.
        self.assertDropped(POD, "203.0.113.9", STREET)
        self.assertDropped(CABLE_CTR, "198.18.0.1", CABLE)

    def test_a_street_named_nobody_expected_is_caught_by_its_address(self):
        self.assertDropped("172.20.0.2", GATUS, "foo0")

    def test_a_source_the_pool_does_not_hold_is_caught_by_its_interface(self):
        # An address is only what the sender says. From a container's interface, none helps.
        for iface, src in ((STREET, "198.51.100.7"), (DOCKER0, "169.254.7.7"),
                           (CABLE, "100.94.12.253"), ("br-neverseen", "192.0.2.9")):
            self.assertDropped(src, GATUS, iface)
            self.assertDropped(src, "203.0.113.9", iface)

    def test_a_container_that_does_not_exist_yet(self):
        self.assertDropped("172.16.200.2", GITLAB, "br-000000000000")
        self.assertDropped("172.31.199.2", GITLAB, "ve-notyet")


class TestWhatAContainerKeeps(unittest.TestCase):
    """The paths a pod has, none of which is this chain's to touch."""

    def falls_through(self, src, dst, iface_in, iface_out):
        got, logged, _ = verdict(src, dst, iface_in, iface_out)
        self.assertEqual((got, logged), ("FALLTHROUGH", 0), f"{src} via {iface_in} -> {dst} via {iface_out}")

    def test_the_internet(self):
        self.falls_through(POD, "1.1.1.1", STREET, UPLINK)
        self.falls_through(CABLE_CTR, "1.1.1.1", CABLE, UPLINK)

    def test_its_own_mesh_traffic_which_is_wireguard_to_a_public_address(self):
        # What a pod sends into its OWN mesh interface leaves its namespace as this.
        self.falls_through(POD, "35.190.0.1", STREET, UPLINK)
        self.falls_through(CABLE_CTR, "35.190.0.1", CABLE, UPLINK)

    def test_a_street_among_itself(self):
        self.falls_through(POD, "172.16.16.3", STREET, STREET)

    def test_the_answer_coming_back_from_the_internet(self):
        self.falls_through("35.190.0.1", POD, UPLINK, STREET)


class TestNotThisChainsBusiness(unittest.TestCase):
    def test_what_arrives_from_the_mesh_is_others_to_drop(self):
        # Measured 2026-10-05: NetBird's own table drops what arrives on msa2's mesh interface
        # to be forwarded unless it answers a connection, and docker's raw table drops a
        # packet for a container's address that arrives on any interface but its bridge.
        got, _, _ = verdict("100.94.223.50", POD, mesh_if(), STREET)
        self.assertEqual(got, "FALLTHROUGH")

    def test_the_lan_is_still_the_first_chains(self):
        got, _, rule = verdict(POD, "192.168.0.2", STREET, UPLINK, chains=(CHAIN,) + SIBLINGS)
        self.assertEqual(got, "DROP")
        self.assertIn("MANAMESH-LAN", rule["raw"])


class TestTheShape(unittest.TestCase):
    """Structure, asserted directly — the verdicts above depend on it holding."""

    def test_only_logs_and_drops_and_it_ends_in_a_drop(self):
        rules = _rules()
        self.assertEqual({r["target"] for r in rules}, {"LOG", "DROP"})
        self.assertEqual(rules[-1]["target"], "DROP")

    def test_nothing_narrows_a_deny(self):
        # No protocol, no port, no state, no rate: a `-p tcp` here would leave every UDP
        # service on the mesh reachable as msa2, and a `--ctstate NEW` would read as tidy.
        for rule in [r for r in _rules() if r["target"] == "DROP"]:
            for narrowing in (" -p ", "--dport", "--sport", "-m u32", "-m limit", "-m hashlimit",
                              "-m state", "-m conntrack", "-m owner", "-m mark"):
                self.assertNotIn(narrowing, rule["raw"], f"deny narrowed by {narrowing!r}")

    def test_no_rule_is_negated(self):
        # The walker above does not read `!`, so a negated match would be walked as its
        # opposite. None is needed; none is allowed.
        for rule in _rules():
            self.assertNotIn("!", rule["raw"].split(" -m comment")[0], rule["raw"])

    def test_every_deny_says_whose_packet_and_where_to(self):
        for rule in [r for r in _rules() if r["target"] == "DROP"]:
            self.assertTrue(rule["src"] or rule["iface_in"], f"deny with no source key: {rule['raw']}")
            self.assertTrue(rule["dst"] or rule["iface_out"], f"deny with no destination key: {rule['raw']}")
            self.assertFalse(rule["src"] and rule["iface_in"], f"two source keys narrow each other: {rule['raw']}")
            self.assertFalse(rule["dst"] and rule["iface_out"], f"two destination keys narrow each other: {rule['raw']}")

    def test_every_pairing_of_source_and_destination_is_there(self):
        denies = [r for r in _rules() if r["target"] == "DROP"]
        sources = {("-s", r["src"]) if r["src"] else ("-i", r["iface_in"]) for r in denies}
        dests = {("-d", r["dst"]) if r["dst"] else ("-o", r["iface_out"]) for r in denies}
        have = {((("-s", r["src"]) if r["src"] else ("-i", r["iface_in"])),
                 (("-d", r["dst"]) if r["dst"] else ("-o", r["iface_out"]))) for r in denies}
        self.assertEqual(have, set(itertools.product(sources, dests)))
        # ...and the keys are the ones the header promises, the mesh interface as evaluated.
        self.assertEqual(sources, {("-s", "172.16.0.0/12"), ("-i", "br-+"), ("-i", "docker0"), ("-i", "ve-+")})
        self.assertEqual(dests, {("-d", "100.64.0.0/10"), ("-o", mesh_if())})

    def test_the_mesh_space_holds_the_estates_own_block(self):
        spaces = {r["dst"] for r in _rules() if r["dst"]}
        self.assertTrue(any(ipaddress.ip_network("100.94.0.0/16").subnet_of(ipaddress.ip_network(s))
                            for s in spaces), spaces)

    def test_every_deny_follows_its_own_log_line_sampled_per_flow(self):
        rules = _rules()
        for i, rule in enumerate(rules):
            if rule["target"] != "DROP":
                continue
            log = rules[i - 1]
            self.assertEqual(log["target"], "LOG", f"a deny with no log line before it: {rule['raw']}")
            for key in ("src", "dst", "iface_in", "iface_out"):
                self.assertEqual(log[key], rule[key], f"the log line is keyed differently: {log['raw']}")
            self.assertIn("-m hashlimit", log["raw"], f"unrated LOG rule: {log['raw']}")
            self.assertIn("--hashlimit-mode srcip,dstip,dstport", log["raw"])
            self.assertIn("--hashlimit-htable-max", log["raw"], "an unbounded table is a way to fill memory")
            self.assertIn('--log-prefix "manamesh-mesh-deny: "', log["raw"])

    def test_one_table_for_the_whole_chain(self):
        names = set(re.findall(r"--hashlimit-name (\S+)", "\n".join(r["raw"] for r in _rules())))
        self.assertEqual(len(names), 1, f"one flow, one budget, whichever pairing saw it: {names}")


class TestItIsHookedAndUnhooked(unittest.TestCase):
    def test_hooked_into_docker_user_idempotently_at_a_position_that_always_exists(self):
        script = _text("EGRESS_RULES")
        self.assertIn(f"iptables -C DOCKER-USER -j {CHAIN}", script)
        self.assertIn(f"iptables -I DOCKER-USER 1 -j {CHAIN}", script)

    def test_rebuilt_from_scratch_on_every_start(self):
        self.assertRegex(_text("EGRESS_RULES"), rf"iptables -N {CHAIN} 2>/dev/null \|\| iptables -F {CHAIN}")

    def test_the_units_stop_takes_every_chain_it_made_away(self):
        # A chain left hooked after a stop is a policy nobody can find in the tree.
        stop = _text("EGRESS_PRESTOP")
        made = set(re.findall(r"iptables -N (MANAMESH-[A-Z-]+)", _text("EGRESS_RULES")))
        self.assertIn(CHAIN, made)
        for chain in sorted(made):
            for step in (f"iptables -D DOCKER-USER -j {chain}", f"iptables -F {chain}", f"iptables -X {chain}"):
                self.assertIn(step, stop, f"the unit's stop leaves {chain} behind")


if __name__ == "__main__":
    unittest.main()
