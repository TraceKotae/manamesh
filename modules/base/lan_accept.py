"""What a box accepts from outside the mesh: the mesh's port and nothing else (ADR-0068 #6, #9),
and what it forwards: nothing a rule does not allow (#10, #11).

One rule, read two ways. The gate walks every flake host's RENDERED firewall with it
(test_lan_accept.py, the flake check `host-lan-accept-test`), and msa2's lan-accept-reporter
walks every estate box's LIVE table with it (hosts/msa2/lan-accept-check) — so the five boxes
in repos of their own keep no copy of the rule, only the table it is read from.

What a box may accept from outside the mesh: loopback, replies to its own connections, the
mesh's own port on any interface, and — IPv6 only — NixOS's neighbour-discovery ICMPv6 and
DHCPv6-client lines. Anything on the mesh interface is NetBird policy's to decide, not this
walk's: a rule that only the mesh's packets can match is skipped, and so is a chain that only
such a rule jumps to.

A table this walk cannot read — no INPUT hook, a line it cannot split, a target it does not
know, not the iptables shape — is a violation, never a pass.

WHERE A PACKET CAN END. A live table can do what the module's script never does: a jump into
nixos-fw that only some packets take, a RETURN that hands a packet back to INPUT after that
jump, a refuse chain that no longer drops. Each lets a LAN packet fall off the end of INPUT and
take the chain's policy — ACCEPT, on NixOS. So the walk also follows where a packet from the
LAN can end, conservatively: a rule with any match may or may not match, and a path that MIGHT
reach the policy is a violation.

WHAT A BOX FORWARDS (ADR-0068 #10). A port a container publishes never meets INPUT: docker
rewrites the packet's destination to the container and passes it through FORWARD, where its own
chains accept it. So the walk reads FORWARD too, for a packet that came in from the LAN, and
reds every accept such a packet can meet — a published port is one — save the one shape a
forwarded packet from the LAN may take: a reply to a connection made from inside. A rule that
only a packet entering on the mesh's interface, loopback or a container's own side can match —
docker's bridges and a NixOS container's cable, by the names they are given — is skipped, the way
INPUT skips the mesh's.

WHERE A FORWARDED PACKET ENDS (ADR-0068 #11). One that no rule claims takes FORWARD's policy, so
every box holds that policy at DROP, in both families, whether it forwards today or not: the walk
cannot see a box's forwarding switch, and the day a box starts to forward — a routing peer, a new
runtime — it starts from a refusal. A box whose FORWARD lets a packet from the LAN reach the end
under an ACCEPT policy is red, followed the way INPUT's end is.

The input is iptables calls, one per line, each led by its command (`ip46tables`, `iptables`,
`ip6tables`): a rendered firewall-start script as it stands, or a live `iptables -S` dump with
each line prefixed by its family's command (`live()`).
"""

import re
import shlex

FAMILIES = {"ip46tables": ("v4", "v6"), "iptables": ("v4",), "ip6tables": ("v6",)}
ACCEPTS = {"ACCEPT", "nixos-fw-accept"}
# Userspace decides these packets' fate, and this walk cannot see what it decides: an accept.
QUEUES = {"QUEUE", "NFQUEUE"}
DROPS = {"DROP", "REJECT"}
# Targets that act and let the packet go on to the next rule.
CONTINUES = {"LOG", "NFLOG", "MARK", "CONNMARK", "AUDIT", "TRACE"}
BUILTIN_CHAINS = {"INPUT", "FORWARD", "OUTPUT", "PREROUTING", "POSTROUTING"}
VALUED = {"-t", "-i", "-o", "-p", "-s", "-d", "--dport", "--sport", "--ctstate", "--state",
          "--icmp-type", "--icmpv6-type", "-j", "-g", "--log-prefix", "--log-level", "--pkt-type",
          "--limit", "--limit-burst", "--comment", "--reject-with", "--queue-num"}
# Options that say what a rule does or what it is called, never which packets it matches.
NOT_MATCHES = {"-j", "-g", "--comment", "--log-prefix", "--log-level", "--reject-with",
               "--queue-num"}
# A container's own side, which a packet from the LAN never enters on: docker's bridges as docker
# names them, and a NixOS container's cable. A wildcard (`br-+`, `ve-+`) could name a LAN bridge,
# so it is never one of them.
CONTAINER_SIDE = re.compile(r"docker0|br-[0-9a-f]{12}|ve-[^+]+")


def calls(script):
    """Every iptables call in the script: (families, args, line) — args None for a call this
    walk could not split, which `walk` reports rather than skips. Shell plumbing stripped."""
    for raw in script.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        first = line.split(None, 1)[0]
        try:
            toks = shlex.split(line)
        except ValueError:
            if first in FAMILIES:
                yield FAMILIES[first], None, line
            continue
        if not toks or toks[0] not in FAMILIES:
            continue
        args = []
        for t in toks[1:]:
            if t in ("||", "&&", "|", ";") or t.startswith("2>") or t.startswith(">"):
                break
            if t != "-w":
                args.append(t)
        yield FAMILIES[toks[0]], args, line


def parse(args):
    """One call as {table, op, chain, …}: a rule (-A/-I, with its position), a chain (-N) or a
    policy (-P); None for a call that adds none of them."""
    table, op, chain, pos, policy, opts, other = "filter", None, None, None, None, {}, []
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
                pos = int(args[i])
                i += 1
            continue
        if t in ("-N", "-P") and i + 1 < len(args):
            op, chain = t, args[i + 1]
            i += 2
            if op == "-P" and i < len(args):
                policy = args[i]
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
    return {"table": table, "op": op, "chain": chain, "pos": pos, "policy": policy,
            "opts": opts, "other": other}


def live(filter_v4, filter_v6):
    """A live table — `iptables -S` and `ip6tables -S`, one line per item — in the form
    `walk` reads: each line led by its family's command."""
    return "\n".join(["iptables " + line for line in filter_v4]
                     + ["ip6tables " + line for line in filter_v6])


def target(rule):
    return rule["opts"].get("-j") or rule["opts"].get("-g")


def unconditional(rule):
    """Every packet matches it: no option but what it does and what it is called."""
    return not (set(rule["opts"]) - NOT_MATCHES) and not rule["other"]


def kind(tgt, chains):
    if tgt is None:
        return "continue"  # a rule with no target counts packets and lets them go on
    if tgt in ACCEPTS or tgt in QUEUES:
        return "accept"
    if tgt in DROPS:
        return "drop"
    if tgt == "RETURN":
        return "return"
    if tgt in CONTINUES:
        return "continue"
    if tgt in chains:
        return "chain"
    return "unknown"


def may_end(chain, chains, skip, memo):
    """Can a packet from the LAN that enters `chain` leave it without a verdict — fall off its
    end, or meet a RETURN? Conservative: a rule with any match may or may not match. `skip`
    names the rules no such packet can match (the mesh's own, on INPUT)."""
    if chain in memo:
        return memo[chain]
    memo[chain] = True  # a loop iptables itself refuses; while walked, it may end
    result = True
    for r in chains.get(chain, []):
        if skip(r):
            continue  # no packet from the LAN matches it
        k, tgt = kind(target(r), chains), target(r)
        if k == "return":
            break  # a packet may leave here
        if k in ("accept", "drop"):
            if unconditional(r):
                result = False
                break
            continue
        if k == "chain":
            sub = may_end(tgt, chains, skip, memo)
            if "-g" in r["opts"]:  # the goto'd chain's end is this chain's end
                if sub:
                    break
                if unconditional(r):
                    result = False
                    break
                continue
            if not sub and unconditional(r):
                result = False
                break
    memo[chain] = result
    return result


def rule_text(rule):
    """A rule as the walk names it: its options and what it does, its comment left out."""
    text = " ".join(f"! {key[1:]} {v}" if key.startswith("!") else f"{key} {v}"
                    for key, v in rule["opts"].items() if key != "--comment")
    return (text + (" " + " ".join(rule["other"]) if rule["other"] else "")).strip()


def reached(start, chains, skip):
    """The chains a packet from the LAN can reach from `start`, following jumps to chains this
    table defines — never through a rule that `skip` says no such packet can match."""
    reach, todo = set(), [start]
    while todo:
        c = todo.pop()
        if c in reach or c in ACCEPTS:
            continue
        reach.add(c)
        for r in chains.get(c, []):
            if skip(r):
                continue
            if kind(target(r), chains) == "chain":
                todo.append(target(r))
    return reach


def walk(script, mesh_port, mesh_iface):
    """(accepted, violations): what the box takes from outside the mesh, and what it must not."""
    rules, violations = [], []  # (family, parsed call)
    for fams, args, line in calls(script):
        if args is None:
            for fam in fams:
                violations.append(f"{fam}: a line this walk cannot split — unread: {line[:160]}")
            continue
        r = parse(args)
        if r is None or r["table"] != "filter":
            continue
        for fam in fams:
            rules.append((fam, r))
    accepted = []

    def mesh_only(r):  # only the mesh's packets match it
        return r["opts"].get("-i") == mesh_iface

    for fam in ("v4", "v6"):
        chains, policies = {}, {}
        for f, r in rules:
            if f != fam:
                continue
            if r["op"] == "-P":
                if r["policy"]:
                    policies[r["chain"]] = r["policy"]
                continue
            mine = chains.setdefault(r["chain"], [])
            if r["op"] == "-A":
                mine.append(r)
            elif r["op"] == "-I":
                mine.insert(max(0, (r["pos"] or 1) - 1), r)
        hooked = any(target(r) == "nixos-fw" for r in chains.get("INPUT", []))
        if not hooked:
            violations.append(f"{fam}: INPUT never jumps to nixos-fw — unread, not the shape this walk reads")
            continue
        deny = any(target(r) == "nixos-fw-log-refuse" and unconditional(r)
                   for r in chains.get("nixos-fw", []))
        if not deny:
            violations.append(f"{fam}: nixos-fw does not end in nixos-fw-log-refuse — no default deny")
        # chains a LAN packet can reach from INPUT — never through a rule that only the mesh's
        # packets match
        reach = reached("INPUT", chains, mesh_only)
        mesh_door = False
        for c in sorted(reach):
            for r in chains.get(c, []):
                o, k, text = r["opts"], kind(target(r), chains), rule_text(r)
                if o.get("-i") == mesh_iface:
                    if k == "accept":
                        accepted.append(f"{fam}: mesh interface")
                    continue
                if k == "unknown":
                    violations.append(f"{fam}: {c} jumps to {target(r)}, a target this walk does "
                                      f"not know — unread: {text}")
                    continue
                if k != "accept":
                    continue
                extra, shape = set(o) - NOT_MATCHES, None
                if o.get("-i") == "lo" and extra == {"-i"} and not r["other"]:
                    shape = "loopback"
                elif (extra == {"--ctstate"} and not r["other"]
                      and set(o["--ctstate"].split(",")) == {"ESTABLISHED", "RELATED"}):
                    shape = "replies"
                elif (extra == {"-p", "--dport"} and not r["other"] and target(r) not in QUEUES
                      and o["-p"] == "udp" and o["--dport"] == str(mesh_port)):
                    shape, mesh_door = "the mesh's port", True
                elif (fam == "v6" and extra == {"-p"} and not r["other"]
                      and o["-p"] in ("icmpv6", "ipv6-icmp")):
                    shape = "ICMPv6 (neighbour discovery)"
                elif (fam == "v6" and extra == {"-d", "-p", "--dport"} and not r["other"]
                      and o["-d"] == "fe80::/64" and o["-p"] == "udp" and o["--dport"] == "546"):
                    shape = "DHCPv6 client"
                if shape is None:
                    violations.append(f"{fam}: {c} accepts from the LAN: {text}")
                else:
                    accepted.append(f"{fam}: {shape}")
        if not mesh_door:
            violations.append(f"{fam}: udp/{mesh_port} is not accepted on the LAN — the mesh's direct "
                              "path between the boxes would fall to the relay")
        # where a LAN packet can end: one that falls off INPUT takes its policy
        policy = policies.get("INPUT", "ACCEPT")
        if deny and policy == "ACCEPT" and may_end("INPUT", chains, mesh_only, {}):
            memo = {}
            if not any(target(r) == "nixos-fw" and unconditional(r) for r in chains["INPUT"]):
                why = "INPUT's jump to nixos-fw does not take every packet"
            elif may_end("nixos-fw", chains, mesh_only, memo):
                why = "nixos-fw can hand a packet back to INPUT (a RETURN, or a refuse chain that no longer drops)"
            else:
                why = "INPUT can end before its jump to nixos-fw (a RETURN)"
            violations.append(f"{fam}: a packet from the LAN can reach the end of INPUT and take its "
                              f"ACCEPT policy — {why}")
        forwarded(fam, chains, policies.get("FORWARD", "ACCEPT"), mesh_iface, accepted, violations)
    return accepted, violations


def forwarded(fam, chains, policy, mesh_iface, accepted, violations):
    """What a packet from the LAN can meet on its way THROUGH the box (ADR-0068 #10): every
    accept is a door but a reply's — a port a container publishes is one. And where it ends
    (#11): one that no rule claims takes FORWARD's policy, which must be DROP."""
    def not_from_lan(r):
        i = r["opts"].get("-i")
        return i is not None and (i in (mesh_iface, "lo") or bool(CONTAINER_SIDE.fullmatch(i)))

    for c in sorted(reached("FORWARD", chains, not_from_lan)):
        for r in chains.get(c, []):
            if not_from_lan(r):
                continue
            o, k, text = r["opts"], kind(target(r), chains), rule_text(r)
            if k == "unknown":
                violations.append(f"{fam}: {c} jumps to {target(r)}, a target this walk does not "
                                  f"know — unread: {text}")
                continue
            if k != "accept":
                continue
            if ("--ctstate" in o and set(o) - NOT_MATCHES <= {"--ctstate", "-o"} and not r["other"]
                    and set(o["--ctstate"].split(",")) == {"ESTABLISHED", "RELATED"}):
                accepted.append(f"{fam}: forwarded replies")
            else:
                violations.append(f"{fam}: {c} forwards from the LAN: {text}")
    # a packet that no rule claims takes FORWARD's policy: ACCEPT hands it on
    if policy != "DROP" and may_end("FORWARD", chains, not_from_lan, {}):
        violations.append(f"{fam}: a packet from the LAN can reach the end of FORWARD and take its "
                          f"{policy} policy — the box hands on what no rule allows")
