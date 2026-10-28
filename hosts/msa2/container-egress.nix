# hosts/msa2/container-egress.nix — a container may not reach private address space, its
# neighbours, its host, or the mesh as its host. Four chains; each has its own section below.
#
# The estate rule this enforces: a pod's paths are the internet and the mesh ports
# NetBird grants it. The LAN in between is not one of them — and until this file existed
# nothing enforced that. Every pod on msa2 sits on a docker bridge in 172.16/12
# (ADR-0063) behind an ordinary MASQUERADE, so it inherits the host's whole LAN reach for
# free. No container escape is required for any of it. ADR-0068 records the decision.
#
# ⭐⭐⭐ WHY THIS IS A DEFAULT-DENY AND NOT A LIST OF ADDRESSES.
# The first version of this file (#789) enumerated the network gear: the three
# management addresses the Omada controller advertises, plus a u32 rule matching every
# router leg. That list was implemented faithfully, it was live, and it was incomplete
# the day it shipped:
#
#     $ wget -S http://192.168.28.2/          # from inside hub-nginx, #789 ACTIVE
#       HTTP/1.1 200 OK
#       Server: Web Switch
#
# The SG2008P holds a SECOND management leg, on msa2's own subnet. The controller's
# device inventory reports that switch only as `192.168.0.3` and says nothing about
# `.28.2` — so no block list derived from the inventory, which is the only list you can
# build programmatically, could ever have contained it. Same device, confirmed three
# ways: ARP for `.28.2` returns the switch's MAC (`00:00:5e:00:53:07`), its web root is
# byte-identical to `.0.3`'s (sha256 `86a6d5c6…`, 2504 bytes, `Server: Web Switch`), and
# the controller at `.0.2` fingerprints completely differently (`Server: nginx`, 301,
# 178 bytes). One third of the router/controller/switch triangle was reachable from every
# pod on the box while a file named `container-egress.nix` said otherwise.
#
# ⭐⭐ THE TRANSFERABLE LESSON — a boundary derived from an inventory is only as complete
# as the inventory, and network gear does not have to tell you all of its addresses. So
# the gear addresses are GONE from the ruleset; they are not a longer list now, they are
# not rules at all — the gear survives only as prose, here, where a reader looks for it.
# For the record it is `.0.2` (OC200), `.0.3` and `.28.2` (the SAME switch), `.0.4` (AP),
# and every `192.168.X.1` router leg. The deny covers all of them without being told they
# exist, which is exactly the point: so does it cover the next address nobody knows about.
#
# ⭐⭐ THERE IS NO EXCEPTION — AND ONE WAS MEASURED, SO THIS IS A DECISION, NOT AN
# OVERSIGHT. Each sidecar runs its own NetBird, so a WireGuard tunnel to a LAN-LOCAL peer
# leaves the container as 172.16.x -> 192.168.x and this policy denies it. Measured
# 2026-08-03 with `netbird status -d` inside five sidecars (hub, gitlab, nextcloud,
# jellyfin, kestra), exactly one peer was taking that path:
#
#     githubpi   P2P  host/host  172.16.18.2:51820 -> 192.168.0.5:51820   471µs
#     msa2       P2P  host/prflx 172.16.18.2:51820 -> 172.16.18.1:51820   (bridge gw)
#     nixmain, wallpi, kestra, obsidianai, gitlab-runner, phones, iPad    Relayed
#     meglaptop  P2P across the WAN, public addresses — no LAN involvement
#
# Daniel's call, 2026-08-03: **containers get no P2P at all; the msa2-nas-kopia trio is
# the estate's one sanctioned direct lane, and that is the design.** So githubpi's pair
# demotes to Relayed and the LAN keeps no container-shaped hole in it. Three things make
# that cheap rather than merely acceptable:
#
#   1. The resilience argument does not survive the topology. Keeping a P2P LAN path was
#      supposed to protect the wall's estate rollup through a WAN outage — but **wallpi
#      itself reaches the hub pod Relayed** (212 ms, measured the same day). The link
#      this would have protected has an unprotected link in front of it. And the wall's
#      behaviour there is not a loss of information: it goes STALE, with the offline
#      banner and per-card ageing that the panel was built to show. ⭐ Daniel: "the wall
#      doesn't go blind, it goes stale — that's the signal." A fresher estate card behind
#      a dead link would say nothing the staleness does not already say.
#   2. Alerting is push over the WAN (ntfy + Mailgun). A WAN outage means no alerts
#      regardless of how any two peers inside the house are talking.
#   3. The trio is untouched by construction, not by exemption: DOCKER-USER is a FORWARD
#      chain, and msa2 <-> nas <-> kopia is HOST traffic (OUTPUT). Nothing here can reach
#      it — which is also why the host's own omada collector still works.
#
# ⭐ Daniel, 2026-09-29, on the call's wording: "perhaps the wording is too strong. msa2 gets
# p2p connections to nas and kopia, this includes its containers (and needs to for speed) as
# otherwise all drive reads of nas traverse the relay." They get it through their host:
# msa2's own agent is P2P to nas and to kopia over the LAN, /tank is its NFS mount over the
# nas tunnel, and every container that reads the NAS binds that mount (measured 2026-09-29).
# What a container does not get is a LAN path of its own; none of the three chains here
# touches the trio's lane.
#
# ⭐ Consequence to expect, so it does not read as a fault later: every pod's pair with
# githubpi becomes Relayed, which includes **Gatus probing the pods** — the monitoring
# plane's transport moves to the relay for container endpoints. Host-level traffic to
# githubpi (the gatus-push timers) is OUTPUT and keeps its direct path. NetBird retries a
# failed host candidate on an hourly backoff, so `manamesh-lan-deny:` lines naming
# `DST=192.168.0.5 DPT=51820` are the EXPECTED background of this policy working, not an
# anomaly. Anything else in that log is worth reading.
#
# ⭐⭐ WHY 172.16/12 IS NOT IN `privateSpaces`, THOUGH IT IS RFC1918. It is the container
# pool itself, and `net.bridge.bridge-nf-call-iptables = 1` (docker's default, verified
# on msa2) means same-bridge traffic traverses FORWARD — so denying it would drop every
# pod's app->db link. `10.0.0.0/8` IS denied: the estate has no 10.x today (verified, no
# route on msa2), which is exactly why it costs nothing to deny it before one exists.
# That is the same reasoning as the deny itself — cover the space, not the inventory.
#
# ⭐⭐ THE SECOND CHAIN — THE SAME RULE, ONE HOP INWARD (amended 2026-08-29, ADR-0068 #2).
# Lane 1 (ADR-0080) put a second kind of workload on this box: nspawn containers on veth
# "cables" (`ve-<name>`, 172.31.25x.0/24) beside the docker streets. Every one of them was
# proven over the mesh; nobody asked the cable side. Measured 2026-08-29 with a throwaway
# container on the CI street and a transient unit inside claudeusage:
#
#     pod   -> pod on another street   closed   (docker's own DOCKER chain: ! -i br-X -o br-X DROP)
#     cable -> pod                     closed   (the same rule)
#     pod   -> cable                   OPEN     claude-usage :8080 and vaultwarden :443 answered
#     cable -> cable                   OPEN     claudeusage reached vaultwarden :443
#
# Two consequences of the two open rows: obsidianai <-> claude-usage had gone P2P host/host
# over that path (the "no container P2P" decision above, silently untrue), and
# vaultwarden's acc_vaultwarden — Daniel's devices ONLY — was bypassed on the cable side.
# Daniel, 2026-08-29: every workload-to-workload path is declarative NetBird policy, and
# relayed traffic between two containers on one machine is the posture, not a cost.
#
# So MANAMESH-VETH sits beside MANAMESH-LAN in DOCKER-USER (which FORWARD jumps to for
# EVERY forwarded packet, cable-to-cable included — measured in the live chain order):
# nothing from container-land (172.16/12) may enter a cable (-o ve-+), and nothing from a
# cable may reach container-land (-i ve-+). Keyed on the INTERFACE PREFIX, not a member
# list — the same lesson as the gear above: a container that does not exist yet is
# covered the day it does. Untouched by construction: the internet and the WireGuard /
# relay return path (public sources), the host's own lanes (OUTPUT and INPUT never traverse
# FORWARD), and docker's streets among themselves (no ve- on either side). Expect
# `manamesh-veth-deny:` lines for DPT=51820 as pod and container peers retry their host
# candidates and settle on the relay — the policy's receipt, like the githubpi trickle.
# A service's inbound consumers are therefore exactly the peers netbird/ grants; a
# host-side consumer with no identity of its own (a CI job) borrows its runner's
# ([[ci-reach-via-runner]]).
#
# ⭐⭐ THE THIRD CHAIN — THE HOST ITSELF (amended 2026-09-29, ADR-0068 #3).
# Both chains above sit in FORWARD, and a packet a container sends to msa2 ITSELF never
# passes FORWARD: every address the host holds is delivered locally (PREROUTING -> INPUT).
# So every container reached whatever the host firewall opens on all interfaces — tcp/22,
# udp/51820 and ping — and sshd answered. Measured 2026-09-28/29 from inside a pod and a
# lane-1 container:
#
#     silverbullet-app -> 192.168.28.3:22 and 172.17.0.1:22   SSH-2.0-OpenSSH_10.5
#     hub -> 172.31.246.1:22, its cable's host end            SSH-2.0-OpenSSH_10.5
#     hub -> fe80::5077:16ff:fec8:fe89%eth0, port 22          SSH-2.0-OpenSSH_10.5
#
# The last row is one neither chain above could see: a cable carries IPv6 link-local on both
# ends, and both chains are IPv4 (docker pods have IPv6 off on eth0; a cable does not). And
# the host holds more addresses than anyone lists — the LAN address, docker0, every street's
# gateway, every cable's host end, the mesh address, fe80 on every cable and street, and until
# 2026-10-28 a 169.254 address dhcpcd put on each docker veth (modules/base.nix) — the gear
# lesson once more. So
# MANAMESH-HOST, at the top of INPUT for IPv4 AND IPv6, keys on where a packet COMES FROM,
# never on the host address it names: a container's interface (br-+, docker0, ve-+), or, for
# IPv4, a container-land source on any interface but loopback — a street with a name nobody
# expected is still in the pool. Two things pass; everything else is dropped behind a
# sampled log line (`manamesh-host-deny:`, unicast only — a cable's multicast is noise):
#   * a REPLY. The host still calls its containers — the users checks through a pod's
#     nginx, its mesh agent dialling their tunnels — and a container answering is no call.
#   * the mesh's own port, udp `manamesh.netbirdHost.wireguardPort`, which WireGuard and
#     NetBird's ICE share. Measured 2026-09-29 (`netbird status -d`): gitlab, kestra, hub,
#     games, jellyfin and ntfy run their tunnel to msa2's own agent P2P over the local path,
#     and what rides a tunnel is NetBird policy. ⭐ Daniel, 2026-09-29: "going with 51820 as
#     the only allowed port is the correct approach."
# The chain never ACCEPTs: a RETURN hands the packet back to the host firewall, which still
# decides — so this chain can only take away. ssh, ping, rpcbind, the Nix cache, a port the
# host opens tomorrow: a container reaches none of them. Expect `manamesh-host-deny:` lines
# for UDP 5351 and 1900 as a sidecar starts — its NetBird asking its gateway for a port
# mapping (NAT-PMP, UPnP), refused before this chain too (seen 2026-09-29 as silverbullet and
# meshcanary came up) — the policy's receipt, like the githubpi trickle. Its own unit, NOT part of
# docker.service like the first two: INPUT is not docker's, and lane-1 containers keep
# running when docker stops. It is ordered before docker and every container@ unit, so no
# container starts on a boot without it, and an assertion fails the build if a lane-1
# container would arrive on anything but its own ve- cable.
#
# ⭐⭐ THE FOURTH CHAIN — THE MESH, AS MSA2 (amended 2026-10-05, ADR-0068 #4).
# The three chains above close the LAN, the other workloads and msa2's own doors. None named
# the mesh, and docker's chains accept whatever leaves a bridge. So a container with no mesh interface of
# its own — a Kestra sandbox task, a CI job, any seat in the second before its sidecar has
# made one — sent a request for a mesh address out by its default route, msa2 forwarded it
# and docker masqueraded it out of msa2's OWN mesh interface, and it arrived as msa2, with
# every grant of msa2's host peer and none of its own. Measured 2026-10-05, before this chain:
#
#     docker0, a plain container  ->  Gatus :8080, nas :22, GitLab, ntfy, the forge, Kestra  ALL ANSWERED
#     the CI street               ->  the same six                                           ALL ANSWERED
#     a Kestra bridge task        ->  the same six                                           ALL ANSWERED
#     a lane-1 cable              ->  the same six                                           none (below)
#
# The one thing that turned out to lean on it was the mesh canary: its request was answered
# through msa2's established tunnel on every tick for eight weeks, which is what a signal
# outage would have looked like too (hosts/msa2/meshcanary-probe.nix). And the policy check
# beside this file REQUIRED the hole: `test_the_mesh` asserted that a container's packet to
# 100.94.182.150:8080 falls through, as "where NetBird policy is the boundary". It is — for
# a packet that enters the mesh through a peer of its own. What a pod sends into its own mesh
# interface never passes this box's FORWARD with a mesh address on it: it leaves the pod's
# namespace as WireGuard to a relay or to a peer's public address. A packet from
# container-land that msa2 is asked to forward to the mesh is always a borrowed identity, so
# MANAMESH-MESH has no exception, as the first chain has none.
#
# What it keys on, and why each key is doubled:
#   * WHOSE PACKET — a pool address (-s 172.16/12), or any container's interface (br-+,
#     docker0, ve-+). An address is only what the sender says: the third chain's lesson.
#   * WHERE TO — the mesh's address space (-d 100.64.0.0/10, the shared space NetBird draws
#     from; the estate's block is 100.94.0.0/16 inside it), or msa2's own mesh interface,
#     whatever the address. ⭐ Daniel, 2026-10-05: "both". The interface is read from the
#     host's NetBird client as declared, never typed here.
# Every pairing drops behind a log line (`manamesh-mesh-deny:`). ⭐ Daniel, the same day, to
# refusing instead — an answer would spare a starting seat its wait: "dropped is better from
# a security point correct? if yes -> drop". It is: msa2 answers nothing, and a deny here is
# never narrowed by protocol, which a reset for TCP would have needed.
#
# The log is sampled PER FLOW, not from one shared budget like its siblings': the fence's
# own reporter knocks at this chain every five minutes on purpose, and would otherwise be
# every line it ever wrote.
#
# ⭐ What to expect in that log, so it does not read as a fault:
#   * `SRC=172.17.0.x DST=100.94.182.150 DPT=8080` every five minutes — the reporter's knock,
#     the chain's own receipt (the row `mesh_container-fence` is what it concludes).
#   * `DST=100.100.100.200 DPT=80` at every sidecar's start — the NetBird agent asking a
#     cloud's metadata address, which sits in the shared space and leaves by the uplink.
#   * a seat's street address to GitLab, ntfy or another mesh service in the second after its
#     pod starts — a seat that dialled before its sidecar had made the interface. Before this
#     chain that first connection was answered as msa2 and then went dead under the seat when
#     its own routes arrived (silverbullet-sync, 2026-10-04: six and a half minutes without a
#     sync); now it is never made, and what the seat does next is its own retry.
# Anything else is a container asking for the mesh as its host, and worth reading.
#
# Untouched by construction: the internet and the WireGuard and relay packets that ARE a
# pod's mesh traffic (public addresses), the host's own lanes (OUTPUT never passes FORWARD —
# msa2's pushes to Gatus, its NFS mount, its backups), and what ARRIVES from the mesh, which
# others drop: NetBird's own table refuses to forward what comes in on the mesh interface
# unless it answers a connection, and docker's raw table drops a packet for a container's
# address that arrives on any interface but its bridge (both read on msa2, 2026-10-05).
#
# LIMITS, stated rather than implied.
#   * The fourth chain takes a NEW connection, not one that is already open: NetBird keeps a
#     rule above DOCKER-USER that accepts established traffic leaving by the mesh interface
#     (read on msa2 and fired in the rig, 2026-10-05). A connection a container held through
#     msa2 when the chain landed lived on until it closed; none can begin since.
#   * A lane-1 cable never had this path in practice — its masquerade is keyed on the uplink,
#     so its packets left msa2's mesh interface with their own source and the far peer's
#     WireGuard dropped them (measured: no answer before the chain either). The chain drops
#     them all the same, here, where it can be read.
#   * KNOWN GAP, measured 2026-09-29 in a VM: a hand `systemctl stop docker` unhooks the first
#     two chains (this unit is PartOf docker), and they stay off when docker comes back — by
#     hand or by any docker call waking its socket — until the next boot. Lane-1 containers
#     run on without them meanwhile, and the fourth chain goes with the first two. A restart
#     or a crash of dockerd is fine. The third chain is its own unit and stays.
#     [[container-fence-docker-stop]] is the fix. Since 2026-10-05 a missing chain is at least
#     named by the row `mesh_container-fence` (below, READ BACK) — which is not the fix, and
#     not that task's "seen" half either: Daniel left the task as written that day, and it
#     asks for msa2's own health row. The row's `not-hooked` red was fired at build only.
#   * The first two chains are FORWARD-path only. `network_mode: host` containers bypass
#     all three — they ARE the host — as does the host itself: omada-stats is a host timer
#     and is deliberately unaffected — it still reaches the OC200 and the gateway.
#   * The host's own addresses are the third chain's, never the first two's: a packet to
#     one of them is delivered locally and does not traverse FORWARD.
#   * The forwarding chains — the first, second and fourth — are IPv4 only, and that is
#     currently complete: no docker network on msa2 has IPv6 enabled (verified 2026-08-03), so
#     a bridged container has no v6 path off its bridge — its only v6 address is the mesh ULA
#     on wt0 — and msa2 forwards no IPv6 at all (`net.ipv6.conf.all.forwarding = 0`, measured
#     2026-10-05). If docker IPv6 is ever turned on, they need an ip6tables twin: FORWARD's
#     v6 policy is DROP (ADR-0068 #11), but docker accepts what leaves its bridges before a
#     packet reaches it. That condition is no longer only written here: the
#     fence's reporter reads the switch on every look and the row turns red,
#     `ipv6-forwarding-on`, the day it is on. The third chain has its twin already — a
#     cable's link-local reaches the host.
#   * Keyed on the SOURCE being a docker pool, which ADR-0063 pins to 172.16/12. An
#     assertion below fails the build if a declared pool escapes `containerSources`, so
#     the two cannot drift apart silently.
#
# ⭐⭐ READ BACK (2026-10-05, ADR-0068 #4). For two months nothing asked the live box whether
# any of this was in place, and a container with no mesh interface of its own reached the mesh
# as msa2 the whole time — the mesh canary was answered that way on every tick. So
# hosts/msa2/container-fence-reporter.nix looks every five minutes: each chain in `hooks`
# below is asked for where it hangs, one real request is fired from a throwaway container at
# a mesh address — the fourth chain's own packet, every look — and msa2's IPv6 forwarding is
# read (the forwarding chains are IPv4, complete only while that is off). What it finds is
# the Gatus row `mesh_container-fence`. `hooks` is this module's own word for what it
# installs; the policy check holds it to the two scripts.
#
# OPS.
#   journalctl -u container-fence-reporter -n 5           # the last looks, one line each
#   iptables -S MANAMESH-LAN                              # the live policy, in order
#   iptables -S MANAMESH-VETH                             # the cable half (ADR-0068 #2)
#   journalctl -k --since -24h | grep manamesh-lan-deny   # what was denied (sampled)
#   journalctl -k --since -24h | grep manamesh-veth-deny  # local paths denied (sampled)
#   iptables -S MANAMESH-HOST; ip6tables -S MANAMESH-HOST # the host itself (ADR-0068 #3)
#   journalctl -k --since -24h | grep manamesh-host-deny  # calls to the host refused (sampled)
#   iptables -nvxL MANAMESH-MESH                          # the mesh as msa2 (ADR-0068 #4), with
#                                                         # what each pairing has dropped
#   journalctl -k --since -24h | grep manamesh-mesh-deny  # who asked (sampled per flow)
#   hosts/msa2/container-egress/rig.sh start.sh stop.sh   # real packets, off the box (its header)
#   docker exec gitlab-sidecar netbird status -d          # no peer P2P over a LAN address;
#                                                         # msa2's own agent is, over the
#                                                         # mesh's port (#3)
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.containerEgress;

  chain = "MANAMESH-LAN";
  vethChain = "MANAMESH-VETH";

  declaredPools =
    map (p: p.base)
      (config.virtualisation.docker.daemon.settings.default-address-pools or [ ]);

  # ORDER IS THE POLICY, and there is very little of it: a sampled log of what is about
  # to be denied, then the deny. No RETURN, no ACCEPT, no host, no port — a container has
  # no path into private address space at all, which is the property that cannot rot.
  rules =
    let
      forEachSource = f: lib.concatMap f cfg.containerSources;
    in
    lib.optionals cfg.logDenied (forEachSource (src: map (space:
      ''iptables -A ${chain} -s ${src} -d ${space} \
          -m limit --limit 6/hour --limit-burst 3 \
          -m comment --comment "manamesh: sampled record of a denied reach" \
          -j LOG --log-prefix "manamesh-lan-deny: " --log-level 4''
    ) cfg.privateSpaces))
    ++ forEachSource (src: map (space:
      ''iptables -A ${chain} -s ${src} -d ${space} \
          -m comment --comment "manamesh: private space off-limits to containers" -j DROP''
    ) cfg.privateSpaces);

  # The second chain (header: THE SECOND CHAIN). Two matches per container-land space,
  # one per direction, keyed on the veth prefix; a sampled LOG ahead of each DROP, exactly
  # the LAN chain's shape. No port, no protocol, no member list.
  vethMatches = lib.concatMap (space: [
    { m = "-o ve-+ -s ${space}"; why = "container-land may not enter a lane-1 cable"; }
    { m = "-i ve-+ -d ${space}"; why = "a lane-1 cable may not reach container-land"; }
  ]) cfg.containerSources;
  vethRules =
    lib.optionals cfg.logDenied (map (x:
      ''iptables -A ${vethChain} ${x.m} \
          -m limit --limit 6/hour --limit-burst 3 \
          -m comment --comment "manamesh: sampled record of a denied local path" \
          -j LOG --log-prefix "manamesh-veth-deny: " --log-level 4''
    ) vethMatches)
    ++ map (x:
      ''iptables -A ${vethChain} ${x.m} \
          -m comment --comment "manamesh: ${x.why}" -j DROP''
    ) vethMatches;

  # The third chain (header: THE THIRD CHAIN), for iptables AND ip6tables. Keyed on where a
  # packet comes from, never on the host address it names. The interface patterns are the
  # runtimes' own names (docker's user and default bridges, nspawn's cable), not a choice of
  # ours, so they are not an option; IPv4 adds container-land by address on any other
  # interface but loopback — IPv6 has no pool, a cable's only v6 is link-local.
  hostChain = "MANAMESH-HOST";
  containerInterfaces = [ "br-+" "docker0" "ve-+" ];
  # The one door: the port the host's own mesh agent listens on, resolved here at eval —
  # never typed a second time (modules/netbird-host.nix, ADR-0004).
  meshPort = toString config.manamesh.netbirdHost.wireguardPort;
  hostMatches = family:
    map (i: "-i ${i}") containerInterfaces
    ++ lib.optionals (family == "iptables") (map (src: "! -i lo -s ${src}") cfg.containerSources);
  # ORDER: the two things that pass, then per key a sampled LOG (unicast only — a cable's
  # multicast is noise, not a knock) and its DROP. RETURN, never ACCEPT: the packet goes back
  # to the host firewall, which still decides — this chain can only take away.
  # IPv6 adds the neighbour discovery a link needs before it carries anything, the door
  # included: without a container's advertisement the host cannot send it a reply (fired in
  # the rig, 2026-09-29 — the cable's v6 mesh port went dark once the host's cache went stale).
  hostRules = family: [
    ''${family} -A ${hostChain} -m conntrack --ctstate ESTABLISHED,RELATED \
        -m comment --comment "manamesh: a reply to the host's own call" -j RETURN''
    ''${family} -A ${hostChain} -p udp --dport ${meshPort} \
        -m comment --comment "manamesh: the mesh's port, the one door (ADR-0068 #3)" -j RETURN''
  ] ++ lib.optionals (family == "ip6tables") (map (type:
    ''${family} -A ${hostChain} -p ipv6-icmp --icmpv6-type ${type} \
        -m comment --comment "manamesh: the link's neighbour discovery, not a call" -j RETURN''
  ) [ "neighbour-solicitation" "neighbour-advertisement" ])
  ++ lib.concatMap (m:
    lib.optional cfg.logDenied
      ''${family} -A ${hostChain} ${m} -m pkttype --pkt-type unicast \
          -m limit --limit 6/hour --limit-burst 3 \
          -m comment --comment "manamesh: sampled record of a refused call" \
          -j LOG --log-prefix "manamesh-host-deny: " --log-level 4''
    ++ [ ''${family} -A ${hostChain} ${m} \
          -m comment --comment "manamesh: a container may not call its host" -j DROP'' ]
  ) (hostMatches family);

  # The fourth chain (header: THE FOURTH CHAIN). A packet is a container's when it carries a
  # pool address OR arrives on a container's interface — the third chain's two keys, for the
  # third chain's reason: an address is only what the sender says. It is bound for the mesh
  # when it names the mesh's address space OR would leave by msa2's own mesh interface, which
  # is read from the host's NetBird client as declared (modules/netbird-host.nix) and never
  # typed here. Every pairing of the two gets a sampled LOG and a DROP, the first pair that
  # matches being the one line a packet writes.
  meshChain = "MANAMESH-MESH";
  hostMeshInterface = config.services.netbird.clients.mesh.interface;
  meshFrom = map (src: "-s ${src}") cfg.containerSources
    ++ map (i: "-i ${i}") containerInterfaces;
  meshTo = map (space: "-d ${space}") cfg.meshSpaces
    ++ [ "-o ${hostMeshInterface}" ];
  meshMatches = lib.concatMap (from: map (to: "${from} ${to}") meshTo) meshFrom;
  # Sampled PER FLOW, where the first three chains share one budget: the fence's own reporter
  # knocks here every five minutes on purpose, and under a shared 6/hour it alone would be
  # every line this chain ever wrote. hashlimit keeps a budget for each source, destination
  # and port (6 an hour, three at once, an hour's memory by its default), for at most 256
  # flows at a time — a container sweeping the mesh's space fills the table and is then
  # dropped unlogged, which bounds what it can write to the journal.
  meshRules =
    lib.concatMap (m:
      lib.optional cfg.logDenied
        ''iptables -A ${meshChain} ${m} \
            -m hashlimit --hashlimit-upto 6/hour --hashlimit-burst 3 \
            --hashlimit-mode srcip,dstip,dstport --hashlimit-name manamesh-mesh \
            --hashlimit-htable-max 256 \
            -m comment --comment "manamesh: sampled record of a container reaching for the mesh as its host" \
            -j LOG --log-prefix "manamesh-mesh-deny: " --log-level 4''
      ++ [ ''iptables -A ${meshChain} ${m} \
            -m comment --comment "manamesh: a container reaches the mesh by its own interface or not at all" -j DROP'' ]
    ) meshMatches;

  # A lane-1 container that arrives on anything but its own ve-<name> cable would call its
  # host unfenced — the chain keys on the cable's name.
  offCable = lib.filter (n:
    let c = config.containers.${n}; in
    !(c.privateNetwork && c.hostBridge == null && c.extraVeths == { }
      && c.macvlans == [ ] && c.interfaces == [ ])
  ) (lib.attrNames config.containers);
in
{
  options.manamesh.containerEgress = {
    enable = lib.mkEnableOption ''
      denying container-originated traffic to private address space, with no exception.
      Internet egress and mesh traffic are untouched; a LAN-local mesh peer simply
      becomes Relayed like every other peer
    '';

    containerSources = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ "172.16.0.0/12" ];
      description = ''
        The docker address pools (ADR-0063). Matching on the SOURCE rather than the
        interface keeps this correct as bridges come and go — a pod restart renumbers its
        bridge, and ADR-0063's reboot behaviour recreates networks wholesale. An
        assertion fails the build if dockerd is told to use a pool that is not covered
        here, so a pool change cannot silently shrink the policy.
      '';
    };

    privateSpaces = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ "192.168.0.0/16" "10.0.0.0/8" ];
      description = ''
        The address space containers are denied. `192.168.0.0/16` is the estate's LAN;
        `10.0.0.0/8` is empty here and is denied precisely because it is empty — a VLAN
        added there later is covered the day it appears, with no edit and no symptom to
        notice.

        ⭐ `172.16.0.0/12` is deliberately absent even though it is RFC1918: it is the
        container pool itself, and same-bridge traffic traverses FORWARD, so denying it
        would cut every pod's app-to-database link. See the header.
      '';
    };

    vethIsolation = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Deny every local path between container-land and a lane-1 container's veth cable,
        in both directions (the MANAMESH-VETH chain; header: THE SECOND CHAIN). A lane-1
        service is then reachable over the mesh only, so its inbound consumers are exactly
        the peers `netbird/` grants. Off is the rollback lever, not a mode.
      '';
    };

    meshFence = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Drop what a container sends for the mesh THROUGH msa2 — to the mesh's address space,
        or out of msa2's own mesh interface (the MANAMESH-MESH chain; header: THE FOURTH
        CHAIN). A container then reaches the mesh by its own mesh interface, under its own
        peer's policies, or not at all. Off is the rollback lever, not a mode.
      '';
    };

    meshSpaces = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ "100.64.0.0/10" ];
      description = ''
        The address space the mesh hands out, denied to container-originated traffic that
        msa2 would forward. `100.64.0.0/10` is the whole shared space NetBird draws from; the
        estate's own block is `100.94.0.0/16` inside it (measured on msa2, 2026-10-05), and
        the wider one is named for the first chain's reason: cover the space, not the
        inventory. The chain keys on msa2's mesh interface as well, so a network NetBird
        routes there one day is covered whatever its addresses.
      '';
    };

    hostDoors = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Refuse every call a container makes to msa2 itself — any of its addresses, any
        port, IPv4 and IPv6 — except the mesh's own port (the MANAMESH-HOST chain, in its
        own unit; header: THE THIRD CHAIN). The host still answers: a reply to a call it
        made passes. Off is the rollback lever, not a mode.
      '';
    };

    hooks = lib.mkOption {
      type = lib.types.listOf (lib.types.attrsOf lib.types.str);
      readOnly = true;
      internal = true;
      default = lib.optionals cfg.enable (
        [ { family = "iptables"; parent = "DOCKER-USER"; chain = chain; } ]
        ++ lib.optional cfg.vethIsolation { family = "iptables"; parent = "DOCKER-USER"; chain = vethChain; }
        ++ lib.optional cfg.meshFence { family = "iptables"; parent = "DOCKER-USER"; chain = meshChain; }
        ++ lib.optionals cfg.hostDoors (map
          (family: { inherit family; parent = "INPUT"; chain = hostChain; })
          [ "iptables" "ip6tables" ])
      );
      description = ''
        Every chain this module installs, with the chain it hangs from and its family — the
        list `hosts/msa2/container-fence-reporter.nix` asks the live box for on every look
        (the row `mesh_container-fence`). Read-only: it follows the levers above, so a chain
        added here is watched without an edit there, and the policy check holds this list
        and the two unit scripts to each other.
      '';
    };

    logDenied = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = ''
        Log a sampled line (6/hour) for traffic the deny is about to drop — the only
        visibility there is into what containers reach for, since nothing here can be
        reached. It turns "a pod tried to talk to the controller" into an event rather
        than a non-event.

        ⭐ Expect a steady trickle of `DST=192.168.0.5 DPT=51820`: that is NetBird
        retrying githubpi's LAN host candidate on its hourly backoff and being denied,
        which is this policy working as designed. Anything else in the log is worth
        reading.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = lib.all (pool: lib.elem pool cfg.containerSources) declaredPools;
        message = ''
          manamesh.containerEgress: dockerd is configured with an address pool that
          containerSources does not cover (declared: ${lib.concatStringsSep ", " declaredPools};
          covered: ${lib.concatStringsSep ", " cfg.containerSources}). Containers in the
          uncovered pool would reach the LAN unfiltered. Add the pool to
          containerSources, or keep ADR-0063's 172.16.0.0/12.
        '';
      }
      {
        assertion = !cfg.hostDoors || offCable == [ ];
        message = ''
          manamesh.containerEgress: lane-1 container(s) ${lib.concatStringsSep ", " offCable}
          reach the host on something other than their own ve-<name> cable (privateNetwork
          off, a hostBridge, extraVeths, macvlans or moved interfaces). MANAMESH-HOST keys on
          the cable's name (header: THE THIRD CHAIN), so such a container would call its host
          unfenced. Give it its own cable, or widen the chain's keys on purpose and say why.
        '';
      }
    ];

    # A named chain rather than rules spliced into DOCKER-USER directly: it makes the
    # whole policy greppable in one place (`iptables -S MANAMESH-LAN`), and it lets a
    # re-run rebuild the policy atomically without having to know which of its own rules
    # it added last time.
    systemd.services.manamesh-container-egress = {
      description = "Deny container-originated traffic to private address space";
      after = [ "docker.service" ];
      requires = [ "docker.service" ];
      wantedBy = [ "multi-user.target" ];
      # DOCKER-USER is created by dockerd, and dockerd recreates it on restart — so this
      # must re-run whenever docker does, not just at boot.
      partOf = [ "docker.service" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      path = [ pkgs.iptables ];
      script = ''
        set -eu

        # MIGRATION (#789 -> ADR-0068): the chain used to be called MANAMESH-GEAR. A
        # switch installs this unit's new definition before stopping the old one, so the
        # old preStop no longer knows that name — without this, the previous chain would
        # stay hooked into DOCKER-USER until a reboot, enforcing a stale policy nobody
        # can see in this file. Tolerant of every state, including "already gone".
        iptables -D DOCKER-USER -j MANAMESH-GEAR 2>/dev/null || true
        iptables -F MANAMESH-GEAR 2>/dev/null || true
        iptables -X MANAMESH-GEAR 2>/dev/null || true

        # Build (or rebuild) our own chain from scratch — idempotent by construction.
        iptables -N ${chain} 2>/dev/null || iptables -F ${chain}

        ${lib.concatStringsSep "\n" rules}

        # DOCKER-USER belongs to dockerd, and `requires`+`after` should mean it exists by
        # now — but "docker.service is active" and "dockerd has finished writing its
        # iptables chains" are not the same instant. Create it tolerantly rather than bet
        # on that: under `set -e` a missing chain would fail this unit, and a failed
        # activation rolls the whole deploy back and can quarantine the host. dockerd is
        # equally tolerant of finding the chain already there.
        iptables -N DOCKER-USER 2>/dev/null || true

        # Hook it in exactly once, at the top. `-C` is the idempotence test; without it a
        # docker restart would stack a second jump every time.
        iptables -C DOCKER-USER -j ${chain} 2>/dev/null \
          || iptables -I DOCKER-USER 1 -j ${chain}

        # The second chain, rebuilt the same way and hooked right behind the first. Both
        # chains only ever DROP, so their order decides nothing but the log line's name.
        ${lib.optionalString cfg.vethIsolation ''
          iptables -N ${vethChain} 2>/dev/null || iptables -F ${vethChain}
          ${lib.concatStringsSep "\n" vethRules}
          iptables -C DOCKER-USER -j ${vethChain} 2>/dev/null \
            || iptables -I DOCKER-USER 2 -j ${vethChain}
        ''}
        ${lib.optionalString (!cfg.vethIsolation) ''
          # vethIsolation is off: leave no stale copy of the chain behind.
          iptables -D DOCKER-USER -j ${vethChain} 2>/dev/null || true
          iptables -F ${vethChain} 2>/dev/null || true
          iptables -X ${vethChain} 2>/dev/null || true
        ''}

        # The fourth chain, rebuilt the same way. Hooked at the top like the first: all
        # three only ever DROP, so their order decides nothing, and position 1 exists
        # whatever the other levers say.
        ${lib.optionalString cfg.meshFence ''
          iptables -N ${meshChain} 2>/dev/null || iptables -F ${meshChain}
          ${lib.concatStringsSep "\n" meshRules}
          iptables -C DOCKER-USER -j ${meshChain} 2>/dev/null \
            || iptables -I DOCKER-USER 1 -j ${meshChain}
        ''}
        ${lib.optionalString (!cfg.meshFence) ''
          # meshFence is off: leave no stale copy of the chain behind.
          iptables -D DOCKER-USER -j ${meshChain} 2>/dev/null || true
          iptables -F ${meshChain} 2>/dev/null || true
          iptables -X ${meshChain} 2>/dev/null || true
        ''}
      '';
      # Leaving the rules in place on stop would make a `systemctl stop` look like it did
      # nothing; unhooking makes the switch honest and keeps a rollback clean.
      preStop = ''
        iptables -D DOCKER-USER -j ${chain} 2>/dev/null || true
        iptables -F ${chain} 2>/dev/null || true
        iptables -X ${chain} 2>/dev/null || true
        iptables -D DOCKER-USER -j ${vethChain} 2>/dev/null || true
        iptables -F ${vethChain} 2>/dev/null || true
        iptables -X ${vethChain} 2>/dev/null || true
        iptables -D DOCKER-USER -j ${meshChain} 2>/dev/null || true
        iptables -F ${meshChain} 2>/dev/null || true
        iptables -X ${meshChain} 2>/dev/null || true
      '';
    };

    # The third chain (header: THE THIRD CHAIN) — its own unit, because INPUT is not docker's
    # and lane-1 containers keep running when docker stops: a unit PartOf docker would open
    # the host to them for as long as docker is down. Ordered before docker and every lane-1
    # container, so none starts on a boot without it. The firewall's own start and reload
    # only add and remove their own jumps in INPUT (firewall-start and its reload, read on
    # msa2 2026-09-29), so a hook at the top survives them.
    systemd.services.manamesh-host-doors = lib.mkIf cfg.hostDoors {
      description = "Refuse a container's calls to its own host, but the mesh's port";
      wantedBy = [ "multi-user.target" ];
      before = [ "docker.service" ]
        ++ map (n: "container@${n}.service") (lib.attrNames config.containers);
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
      };
      path = [ pkgs.iptables ];
      script = ''
        set -eu
      '' + lib.concatMapStrings (family: ''

        # ${family}: rebuild the chain from scratch, then hook it in once, at the top.
        ${family} -N ${hostChain} 2>/dev/null || ${family} -F ${hostChain}
        ${lib.concatStringsSep "\n" (hostRules family)}
        ${family} -C INPUT -j ${hostChain} 2>/dev/null \
          || ${family} -I INPUT 1 -j ${hostChain}
      '') [ "iptables" "ip6tables" ];
      preStop = lib.concatMapStrings (family: ''
        ${family} -D INPUT -j ${hostChain} 2>/dev/null || true
        ${family} -F ${hostChain} 2>/dev/null || true
        ${family} -X ${hostChain} 2>/dev/null || true
      '') [ "iptables" "ip6tables" ];
    };
  };
}
