# control/lan/doors.nix — the network gear's own doors as the estate means them, seen from each
# network an estate box looks from (LAN #21, ADR-0004 #7).
#
# Every box named below runs the gear-doors probe every 30 min (modules/gear-doors/probe.sh, copied
# byte for byte into probepi's and wallbee's repos) and writes what it reached of the
# router, the switch, the controller and the access point from its own network. msa2's
# `lan-gear-doors` reads those looks hourly, looks at the router's WAN-side addresses itself, and pages
# Daniel on ntfy where a look differs from this file — never through a Gatus row
# (hosts/msa2/lan-gear-doors.nix; docs/runbook-omada-stats.md, "The doors watch").
#
# Every door a box looks at must stay CLOSED — no answer, or an ICMP error — unless `answers` names
# it. A door that answers and is not named is paged; one that is named and stops answering is said
# once, as a record to bring up to date. The door names are the probe's keys: `mgmt-1`…`mgmt-4` the
# management LAN's 192.168.0.1–.4 (router, controller, switch, access point), `router` and `switch`
# their own address on the box's network (.1 and .2), `router-ll` and `switch-ll` their IPv6
# link-locals, `wan` each address the router holds on its internet side; each with `ping`,
# `tcp/<port>` or `udp/161`.
{
  # The network a box looks from — the third octet of its own address — and the box. A box seen
  # looking from another network is read as not looking from this one.
  lookouts = {
    "25" = "nas";
    # 26 has no lookout since watchpi, whose wire it was, gave Gatus to wallbee and went off
    # ([[watchtower-on-beelink]]; Daniel, 2026-11-07: "the 26 just becomes unused then").
    "27" = "kopia";
    "28" = "msa2";
    "31" = "probepi";
    # wallbee since 2026-11-12, with the plugs' route — buildpi's until then ([[plugs-on-wallbee]]).
    "36" = "wallbee";
  };

  # Where the switch has an address of its own (.2), left from its configuration before the
  # controller (control/lan/README.md, "Rules", 7). Its doors are looked at there and nowhere else:
  # on 31 and 36 the switch has no leg (the .2 there was the Hue's and buildpi's). It has a .2 on 23,
  # 26, 30 and 35 as well, where no box looks — 23 holds the Hue bridge alone (ADR-0004 #11) — so those
  # legs' doors are not looked at.
  switchLegs = [ "25" "27" "28" ];

  # The doors that answer on purpose or by an accepted gap, each with why. "*" holds wherever a
  # box looks at that door; a network's own entries add to it. `router ping`, `router-ll ping` and
  # `wan ping` are the looks' own controls — a look whose box did not reach the router at all is
  # unread, never "all closed" — and are not doors (hosts/msa2/lan-gear-doors/lan_gear_doors.py).
  answers = {
    "*" = {
      "switch ping" = "the switch's own .2 answers ping; only its TCP is closed (control/lan, Rules, 7)";
      "router udp/161" = "the router's SNMP agent answers an unauthenticated SNMPv3 request on its address on every network, and the `wallpi` passphrase is all that guards it; closing it to all but msa2's read is a question for LAN #7 ([[lan-rework-finish]])";
      "router-ll tcp/80" = "the router's login page over IPv6 — no rule this controller offers matches IPv6 ([[lan-router-ipv6-doors]])";
      "router-ll tcp/443" = "the same page over HTTPS ([[lan-router-ipv6-doors]])";
    };
    "28" = {
      "mgmt-1 udp/161" = "omada-stats reads the router by SNMP (control/lan, Rules, 5)";
      "mgmt-2 tcp/443" = "omada-stats reads the controller's Open API (control/lan, Rules, 5)";
    };
    # The router's WAN-side addresses — every global address in its IP-MIB, today the PPPoE
    # address on pe-wan1_poe and the DSL VLAN's own on inf.7 (2026-10-23) — looked at from msa2,
    # each by its interface: every TCP door closed, as its .1's ([[lan-gear-doors-watch]]).
    "wan" = { };
  };
}
