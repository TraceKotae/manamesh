---
title: Is it safe for msa2's containers to reach each other directly on the mesh's port?
description: "Two containers on msa2 reach each other through one of NetBird's relays — about 22 ms a round trip through Frankfurt, 82 through Madrid, 214 through Chicago — while each already reaches msa2 itself directly on the mesh's port. Before any door opens between them, the security of letting a workload reach its neighbours' mesh port is read, for Daniel's call"
area: mesh
type: investigate
parent: boxes-stay-on-mesh
status: done
size: 1
adr: "ADR-0068, ADR-0013, ADR-0080"
opened: 2026-11-29
sessions: 1
closed: 2026-11-29
---

## What

Two services on msa2 that talk to each other do it through one of NetBird's relay servers in another city. That
has been the posture since August, when the local paths between containers were closed because they slipped past the
mesh's access rules — while each container still reaches msa2 itself directly, on the mesh's port alone. Opening that
same port between the containers would let them reach each other directly too, many times faster and whatever relay
was drawn, with the mesh's rules still deciding what passes. Before anything changes, Daniel wants to know what it
would expose: what a container that has been broken into could do through its neighbours' mesh port that it cannot do
today.

## Done means

Daniel has decided, with the security read in hand, whether workloads on one box may reach each other on the mesh's port.

## Log
- 2026-11-29 — opened at Daniel's word in session #7 of [[boxes-stay-on-mesh]] ([[far-relay-worth-it]]), after the
  agent laid out direct paths between msa2's containers as one answer to relays far away: *"File a task for the P2P
  connection of containers, i want to investigate security first."* What that session read:
  - `[R]` **What stands.** ADR-0068 #2 (2026-08-29) closed every local path between two workloads on one box — docker
    streets and lane-1 cables — because they slipped past NetBird policy (claude-usage reached vaultwarden's `:443`
    past `acc_vaultwarden`); Daniel: *"every workload-to-workload path is declarative NetBird policy; relayed traffic
    between two containers on one machine is the posture, not a cost."* ADR-0068 #3 (2026-09-29) let a container reach
    its own host on the mesh's port alone, on the reasoning that what rides a tunnel is NetBird policy; Daniel:
    *"going with 51820 as the only allowed port is the correct approach."* The rule walk fails the gate on an accept or
    a return in the workload chains, so a door between workloads is an ADR-0068 amendment, never a rule.
  - `[M]` **What pairs how today** (GitLab's sidecar, `netbird status -d`): msa2's own agent P2P, through #3's door;
    gitlab-runner P2P host/host over the CI street both sit on (`172.16.3.2:51820` → `172.16.0.4:51820`), the one
    deliberate local path #2 left; every other peer Relayed — ntfy, Kestra, SilverBullet, its sync worker and
    obsidianai on msa2 itself, and every other box and device.
  - `[M]` **Where a door would sit.** msa2's `FORWARD` runs `DOCKER-USER` (`MANAMESH-MESH`, `-LAN`, `-VETH`) before
    `DOCKER-FORWARD`, where docker's own `! -i br-X -o br-X -j DROP` keeps the streets apart, and
    `MANAMESH-VETH-FWD` after both.
  - `[M]` **What it would buy.** A relayed pair on msa2 crosses to the relay and back twice a round trip; a TCP connect
    from msa2 took about 11 ms to a Frankfurt relay, 41 to Madrid and 107 to Chicago, so about 22, 82 and 214 ms a
    round trip, against well under a millisecond on a bridge (ADR-0068 measured 471 µs for a LAN pair). That morning
    eight of msa2's 30 clients held a relay in Madrid.
  - `[I]` **What it would not change.** Paths that leave the box stay relayed: containers are denied the LAN, the guest
    Wi-Fi reaches no estate network, and two containers on different boxes have no address the other can reach.
  - **Not read — the security questions, the agent's list, none tried:** what a container that has been broken into
    reaches through a neighbour's NetBird socket that it cannot reach today — WireGuard and ICE share it, so what each
    answers to a packet without a key or without the session's credentials; whether the receiving peer's NetBird ACL
    is the boundary inside every tunnel, as #3 relies on; what a sidecar's `NET_ADMIN` and docker's default
    capabilities let a container forge on a bridge; whether a packet crossing streets arrives masqueraded, and the
    pair still forms; and what fails silently if the door breaks — the pairs fall back to relays, today's state.
- 2026-11-29 — **session #8 of [[boxes-stay-on-mesh]]: the read**, from NixMain, on msa2 10:55–11:12Z. Daniel narrowed
  it to reach — *"Lets focus fully on the reach one container has towards the others and if it increases."* — and set
  speed aside: *"Given the incoming upgrade to fibre (600Mbit down, 300Mbit up) the speed increase will happen either
  way."* The vantage: code running in one workload on msa2, with no escape. Every probe was a read or a throwaway
  container on docker's default bridge entered from the host; nothing in the repo or on the box changed.
  - `[M]` **What a container reaches of the others today.** msa2's own NetBird socket on udp/51820 (#3), over which
    seven workloads hold a direct tunnel to msa2's agent (games, hub, gitlab, gitlab-runner, jellyfin, kestra, ntfy;
    0.3–0.5 ms). Between docker networks docker drops twice: in raw, a packet for a container's address that arrives
    off its own bridge (one rule per address, 27), and in filter, anything entering another bridge; cables are #2's
    chain. Two docker networks hold more than one workload: the CI street, #2's deliberate path, and Kestra's.
  - `[R]` `[M]` **Inside a pod nothing filters the docker side.** NetBird's rules match `wt0` alone (vaultwarden's
    table), and pods listen on all interfaces with postgres, redis, php-fpm, GitLab's sshd and more, so msa2's rules
    are all that stands between those and a neighbour. A lane-1 container's own firewall takes udp/51820 and ping from
    its cable and nothing else (claude's table).
  - `[M]` `[R]` **What a neighbour's 51820 is.** In all 29 workload namespaces with a NetBird client (20 pods, 9 lane-1
    containers), as on the host: kernel WireGuard holds the port, and NetBird a raw socket to which a kernel filter
    passes STUN packets for that port alone (`sharedsock/stun_filter_linux.go`,
    `client/iface/device/device_kernel_unix.go:102`) — 0.82.0 everywhere, kernel 7.3.1: the code that already answers on
    msa2's own socket. A neighbour's WireGuard holds only the peers a policy pairs it with: msa2's agent lists 17.
  - **What it answers a stranger: nothing.** `[M]` From a throwaway container to msa2's agent through #3's door
    (11:06Z): junk, a STUN request without credentials, one with wrong credentials and three handshakes from an unknown
    key got no reply — 0 handshakes, 0 bytes back, every probe in the host's capture; the same STUN request was answered
    by stun.netbird.io, and the same tooling completed a handshake with a throwaway peer that knew its key. `[R]` Kernel
    WireGuard drops an unknown key silently and answers a stranger only with a cookie, under load, and only one that
    knows its public key (`receive.c:92-156`, `noise.c:589-629`, v7.3.1); NetBird's mux hands STUN only to a session it
    knows, and ICE answers only its own username with its password's integrity (`client/iface/udpmux/`, netbirdio/ice
    `agent.go:1096-1192`).
  - `[M]` **Behind it, the neighbour's policy decides, on every path** (11:08Z). gitlab-runner → GitLab, a direct
    tunnel between two workloads over the CI street: 443 connected; 22, 80 and 8060 were dropped — GitLab's NetBird drop
    counter 0 → 9. games → msa2, direct over games' cable: 8720 connected; 8722, 22, 111 and 5000 reached msa2's `wt0`
    and got no answer, and sshd logged nothing. gitlab-runner → claude, relayed: 8200 connected, 5355 dropped. `[R]` The
    rules key on `wt0` and on the address inside the tunnel, never on the tunnel's path.
  - `[M]` **Forging** (11:07Z, 11:10Z). msa2's strict reverse-path check (#13) runs on routed and on bridged traffic: a
    source forged from another docker network, from 10.0.0.0/8 or as NetBird's STUN server was dropped — five more on
    the rule's counter for every five sent — towards msa2 and towards a neighbour on the same bridge; an address forged
    inside the sender's own network passed (the neighbour took five from `172.17.0.250`, held by nobody). Nothing
    filters a bridge's frames below IP: msa2 has no bridge or netdev table. `[R]` NetBird's mux takes a STUN server's
    mapped-address answer on its source address alone (`client/iface/udpmux/universal.go:186-196`); #13 is what keeps a
    container from setting a neighbour's public address that way.
  - **What the door adds, by its shape** — the agent's reading:
    - *Routed*: every workload keeps its own network, and udp/51820 opens between networks and cables, keyed on
      container interfaces at both ends. A container gains its neighbours' NetBird sockets and nothing else — no service
      behind one that its policy does not grant — and ICMP from a workload with nothing on the port tells it which
      addresses live (`[M]` on a bridge, `[I]` routed). To exist the door passes docker's two drops and #2's chain, each
      with an accept ahead of rules docker rewrites; if those go, docker's drops stand and the pairs go back to the
      relays — closed on failure.
    - *One network every sidecar shares*: the same, plus layer 2 among all of them — forged neighbour addresses (`[M]`)
      and ARP (`[I]`), enough to get between two neighbours' tunnels (ciphertext only) or push them back to the relays.
      Under docker's default only a fence rule keeps the other ports shut, and it would share the fence's known gap
      ([[container-fence-docker-stop]]): every port of every sidecar's namespace open — open on failure. Lane-1
      containers cannot join it (the cable assertion in `hosts/msa2/container-egress.nix`).
  - **The answer, the agent's:** the routed door, exact to the port, does not widen what a broken-into container reaches
    as a service. What grows is the number of NetBird sockets in its reach — msa2's one today, all 29 then, the same
    code, silent to every stranger probe — floods at bridge speed against them, and which neighbour addresses are live.
    A bug in WireGuard's or NetBird's pre-auth code would be reachable in more places, and msa2's own socket, which
    every container reaches today, is the worst of them: a bug in the host's agent is msa2's root, in a sidecar's one
    pod's mesh identity and namespace. The shared network does widen reach, and fails open.
  - **What the door would buy**, asked by Daniel before his call — *"and what would that buy is in terms of
    reliability/speed etc.. Lets assume the fibre speed of 600MBit and 300Mbit"* (11:22–11:26Z):
    - `[M]` 28 pairs of msa2's workloads hold a tunnel. 8 are direct — msa2's agent with seven workloads, and
      gitlab-runner with GitLab — and move about 1.5 GiB a day; 20 are relayed, every pair across docker networks or
      cables, and move about 70 MiB a day together: obsidianai with matrix and with tts the most, most of the rest
      keepalives alone.
    - `[M]` One round trip: 0.12 ms direct, about 19 ms relayed through Frankfurt; a fresh TLS connection to GitLab:
      10 ms direct, 42 ms relayed. The DSL line is about 5 ms of the 10 to a Frankfurt relay (mtr), so `[I]` fibre
      would bring a relayed round trip to roughly 12–16 ms. A direct tunnel on msa2 carried 2.2 Gbit/s (kernel
      WireGuard between two throwaway containers), where a relayed one shares the uplink — 39 Mbit/s today, 300 on
      fibre — with every byte crossing the house line up and down.
    - `[I]` A relayed pair of workloads needs the internet line and NetBird's relays, a direct one once paired should
      not — [[mesh-without-internet]] measures it. People reach pods across the internet, through a relay or the
      house's public address (containers have no LAN path, #1), so in an outage the door keeps only box-internal calls
      alive. In a NetBird management outage both kinds keep their tunnels and a restarted client stays off either way
      ([[landing-restarts-peer-in-netbird-outage]]). NetBird's relays have IPv6 addresses `[M]`, so whether DS-Lite's
      carrier NAT sits in a relayed path on fibre is [[fibre-line]]'s first read.
- 2026-11-29 — **closed: relayed stays.** Daniel, with the read and its numbers in hand: *"1. relayed"* — workloads on
  one box keep reaching each other through NetBird's relays, and ADR-0068 #2 stands unchanged; the scope and the place
  of a build fell away with it. The agent had recommended the routed door on the reach alone, then relayed once the
  numbers were in. What outlives the task —
  what answers on a client's port, where its policy holds, what a container can forge — is in `netbird/README.md`,
  «What answers on a client's port».
