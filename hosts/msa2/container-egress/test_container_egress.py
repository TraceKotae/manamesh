"""What a container can reach, decided by walking the rules the unit really installs.

This suite exists because the first version of `container-egress.nix` was wrong in a way
that read as correct. It enumerated the network gear from the addresses the Omada
controller advertises — and the SG2008P holds a second management leg, on msa2's own
subnet, that the controller's device inventory never mentions. The file was named
container-egress.nix, its header described blocking the gear, its rules loaded cleanly,
and a container could still fetch the switch's web UI:

    $ wget -S http://192.168.28.2/          # from inside hub-nginx, rule ACTIVE
      HTTP/1.1 200 OK
      Server: Web Switch

⭐ No test over a LIST of addresses would have caught that, because the list was
faithfully implemented — the list WAS the bug. So this suite does not check which rules
exist. It walks them like the kernel does and asserts the VERDICT for a table of
destinations, including addresses nobody ever wrote down. `192.168.28.2` is in that table
now, but so is `192.168.99.99`, on a VLAN that does not exist: the property being pinned
is that the answer for an unknown address is DROP.

Deliberately run against the RENDERED script from the evaluated NixOS config, not against
the .nix source. A test reading the source could pass while an interpolation, an
`optionals` guard or a reordering changed what systemd actually executes.
"""

import ipaddress
import os
import re
import unittest

CHAIN = "MANAMESH-LAN"
# A container: some pod's bridge address inside ADR-0063's pool.
CONTAINER = "172.16.18.2"


def _script():
    path = os.environ.get("EGRESS_RULES")
    if not path:
        raise AssertionError(
            "EGRESS_RULES is unset — this suite must be handed the rendered unit script. "
            "It fails loudly rather than skipping: a policy test that quietly does not "
            "run is exactly the failure mode it was written to prevent."
        )
    with open(path, encoding="utf-8") as fh:
        return re.sub(r"\\\n\s*", " ", fh.read())


def _rules():
    """The `-A CHAIN` rules the unit installs, in order, parsed into match dicts."""
    parsed = []
    for line in _script().splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if not line.startswith(f"iptables -A {CHAIN} "):
            continue
        src = re.search(r"-s (\S+)", line)
        dst = re.search(r"-d (\S+)", line)
        proto = re.search(r"-p (\S+)", line)
        dport = re.search(r"--dport (\S+)", line)
        target = re.search(r"-j (\S+)", line)
        parsed.append({
            "raw": line,
            "src": src.group(1) if src else None,
            "dst": dst.group(1) if dst else None,
            "proto": proto.group(1) if proto else None,
            "dport": int(dport.group(1)) if dport else None,
            "target": target.group(1) if target else None,
            "sampled": " -m limit " in line,
        })
    if not parsed:
        raise AssertionError(f"no `-A {CHAIN}` rules found in the rendered script")
    return parsed


def verdict(dst, proto="tcp", dport=None, src=CONTAINER):
    """Walk the chain the way the kernel would: first terminating match wins.

    Returns (verdict, logged). "FALLTHROUGH" means the chain did not match at all — the
    packet returns to DOCKER-USER and is handled as it would have been without us, which
    is the correct answer for the internet, the mesh, and container-to-container.
    """
    logged = False
    for rule in _rules():
        if rule["src"] and ipaddress.ip_address(src) not in ipaddress.ip_network(rule["src"]):
            continue
        if rule["dst"] and ipaddress.ip_address(dst) not in ipaddress.ip_network(rule["dst"]):
            continue
        if rule["proto"] and rule["proto"] != proto:
            continue
        if rule["dport"] is not None and rule["dport"] != dport:
            continue
        if rule["target"] == "LOG":
            logged = True
            continue
        return rule["target"], logged
    return "FALLTHROUGH", logged


class TestTheGearIsUnreachable(unittest.TestCase):
    """The triangle, including the address that proved a list cannot be the boundary."""

    def test_the_switch_leg_the_inventory_never_reported(self):
        # THE regression pin. Not because this address belongs in a list — because it is
        # the one that proved the list was not the boundary. It answered 200 OK to every
        # pod on the box while the enumerated rule was live.
        self.assertEqual(verdict("192.168.28.2", "tcp", 80)[0], "DROP")
        self.assertEqual(verdict("192.168.28.2", "tcp", 443)[0], "DROP")

    def test_the_controller_switch_and_ap(self):
        for dst, port in (("192.168.0.2", 443), ("192.168.0.2", 8043),
                          ("192.168.0.3", 80), ("192.168.0.4", 80)):
            self.assertEqual(verdict(dst, "tcp", port)[0], "DROP", f"{dst}:{port}")

    def test_every_router_leg_present_and_future(self):
        # The u32 rule that used to carry this is gone; the deny covers the legs because
        # it covers the space. A leg on a VLAN nobody has created yet is covered too.
        for leg in ("192.168.0.1", "192.168.28.1", "192.168.13.1", "192.168.77.1"):
            self.assertEqual(verdict(leg, "tcp", 443)[0], "DROP", leg)

    def test_no_exception_can_rescue_the_gear(self):
        # Even on the exact protocol and port the mesh underlay is allowed to use.
        for dst in ("192.168.0.2", "192.168.0.3", "192.168.0.4", "192.168.28.2"):
            self.assertEqual(verdict(dst, "udp", 51820)[0], "DROP", dst)


class TestTheAnswerForAnUnknownAddressIsDrop(unittest.TestCase):
    """Completeness by construction — the property the enumerated version lacked."""

    def test_addresses_nobody_wrote_down(self):
        for dst in (
            "192.168.13.2",    # the unidentified wired device on its own VLAN
            "192.168.25.3",    # nas — reachable only because the router says so today
            "192.168.35.5",    # wallpi
            "192.168.99.99",   # a VLAN that does not exist
            "10.10.10.10",     # empty space, denied before anything moves in
        ):
            self.assertEqual(verdict(dst, "tcp", 80)[0], "DROP", dst)

    def test_a_second_management_leg_on_any_subnet_would_be_covered(self):
        # The shape of the bug, generalised: same device, undisclosed address, any VLAN.
        for dst in ("192.168.22.2", "192.168.27.2", "192.168.30.2", "192.168.35.2"):
            self.assertEqual(verdict(dst, "tcp", 80)[0], "DROP", dst)


class TestContainersGetNoP2P(unittest.TestCase):
    """The design (Daniel, 2026-08-03): the msa2-nas-kopia trio is the estate's only
    sanctioned direct lane, and that trio is HOST traffic, which never reaches this
    FORWARD chain. A container gets no LAN path at all — not even the mesh underlay."""

    def test_the_one_measured_p2p_path_is_denied_like_everything_else(self):
        # githubpi was P2P host/host at 471µs from five sidecars. Denying its underlay
        # demotes that pair to Relayed on purpose; nothing here is an oversight.
        self.assertEqual(verdict("192.168.0.5", "udp", 51820)[0], "DROP")

    def test_githubpi_tcp_services_too(self):
        # ssh, and the Gatus port netbird/policies.tf grants to scar_hub alone — both
        # were reachable from EVERY pod over the LAN before this policy.
        self.assertEqual(verdict("192.168.0.5", "tcp", 22)[0], "DROP")
        self.assertEqual(verdict("192.168.0.5", "tcp", 8080)[0], "DROP")

    def test_the_denied_underlay_is_logged(self):
        # NetBird retries the LAN host candidate on an hourly backoff, so this fires as
        # steady background — it is the policy's own receipt that it is still in force.
        result, logged = verdict("192.168.0.5", "udp", 51820)
        self.assertEqual(result, "DROP")
        self.assertTrue(logged, "the denied underlay must be visible — see logDenied")


class TestWhatMustNotBeTouched(unittest.TestCase):
    """The three paths a pod legitimately has. Breaking any of these is an outage."""

    def test_the_internet(self):
        self.assertEqual(verdict("1.1.1.1", "tcp", 443)[0], "FALLTHROUGH")
        self.assertEqual(verdict("8.8.8.8", "udp", 53)[0], "FALLTHROUGH")

    def test_the_mesh(self):
        # 100.94.0.0/16, where NetBird policy is the boundary and remains so.
        self.assertEqual(verdict("100.94.131.135", "tcp", 8080)[0], "FALLTHROUGH")

    def test_container_to_container(self):
        # ⭐ `net.bridge.bridge-nf-call-iptables = 1` means same-bridge traffic traverses
        # FORWARD, so a "deny RFC1918" that included 172.16/12 would cut every pod's
        # app->db link. This is the test that stops someone tidying the pool into
        # privateSpaces.
        self.assertEqual(verdict("172.16.18.3", "tcp", 5432)[0], "FALLTHROUGH")
        self.assertEqual(verdict("172.16.22.5", "tcp", 5432)[0], "FALLTHROUGH")
        self.assertEqual(verdict("172.17.0.2", "tcp", 80)[0], "FALLTHROUGH")

    def test_traffic_that_is_not_from_a_container(self):
        # The policy constrains pods, not the LAN. A phone reaching the controller is
        # none of this file's business — and the host's own omada collector depends on
        # exactly that (it is a host timer; FORWARD never sees it).
        self.assertEqual(verdict("192.168.0.2", "tcp", 443, src="192.168.30.9")[0],
                         "FALLTHROUGH")


class TestTheShapeThatMakesItComplete(unittest.TestCase):
    """Structure, asserted directly — the verdicts above depend on it holding."""

    def test_the_chain_ends_in_denies_and_every_one_is_unconditional(self):
        # There are no narrowed DROPs any more — the gear rules and the u32 router-leg
        # rule are gone, because the space covers them. A `-p tcp` creeping onto a deny
        # would leave every UDP service on the LAN reachable, which is precisely the
        # silent hole this replaces.
        rules = _rules()
        self.assertEqual(rules[-1]["target"], "DROP")
        for rule in [r for r in rules if r["target"] == "DROP"]:
            self.assertIsNotNone(rule["dst"])
            for narrowing in (" -p ", "--dport", "--sport", "-m u32", "-m limit", "-m state"):
                self.assertNotIn(narrowing, rule["raw"],
                                 f"deny narrowed by {narrowing!r}: {rule['raw']}")

    def test_nothing_is_ever_permitted(self):
        # ⭐ The invariant that replaced the exception. A RETURN or ACCEPT here would be a
        # LAN path for a container, which ADR-0068 says there is none of — and it is the
        # kind of line that arrives as a small, reasonable-looking fix for a peer that
        # "should really be direct". If that day comes it should be an ADR amendment, not
        # a rule; this assertion is what forces the conversation.
        permits = [r for r in _rules() if r["target"] in ("RETURN", "ACCEPT")]
        self.assertEqual(permits, [], f"a container was granted a LAN path: {permits}")

    def test_the_log_is_sampled(self):
        # An unrated LOG in the forward path is a way to fill a disk, not a control.
        for rule in _rules():
            if rule["target"] == "LOG":
                self.assertTrue(rule["sampled"], f"unrated LOG rule: {rule['raw']}")


class TestItIsActuallyHookedUp(unittest.TestCase):
    def test_hooked_into_docker_user_idempotently(self):
        script = _script()
        self.assertIn(f"iptables -C DOCKER-USER -j {CHAIN}", script)
        self.assertIn(f"iptables -I DOCKER-USER 1 -j {CHAIN}", script)

    def test_the_old_chain_is_removed_on_the_way_in(self):
        # #789's chain was MANAMESH-GEAR. A switch runs the NEW unit's preStop, which no
        # longer knows that name — so without this migration the old chain stays hooked
        # into DOCKER-USER until a reboot, quietly enforcing a policy this file does not
        # describe. Safe to delete once every host has switched past ADR-0068.
        script = _script()
        self.assertIn("iptables -D DOCKER-USER -j MANAMESH-GEAR", script)
        self.assertIn("iptables -X MANAMESH-GEAR", script)


if __name__ == "__main__":
    unittest.main()
