# 68. Containers are denied private address space — no LAN path, no exception

> **Condensed for this public copy**: the decision, its reasons and its amendments as they stood
> when the copy was cut, on 2026-12-06. Its [full record](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/0068-container-lan-default-deny.md)
> adds every measurement, each landing and drill, and the calls as they were made.

- Status: Accepted; amended fourteen times, #1 to #14, from 2026-08-04 to 2026-12-02
- Date: 2026-08-03
- Deciders: Daniel
- Anchors: [0013](0013-access-control-model.md) (the access model this makes enforceable at the
  LAN), [0063](0063-docker-pool-renumbering.md) (the docker pools this keys on),
  [0003](0003-per-service-pod.md) (each sidecar runs its own NetBird, which made a LAN path possible
  at all), [0004](0004-all-mesh-connectivity.md) (pinned UDP 51820),
  [0037](0037-mullvad-exit-node.md) (the exit node, unaffected)

## Context

Every pod on msa2 sits on a docker bridge in `172.16/12` behind ordinary masquerading, so it
inherited the host's whole LAN reach — no container escape required. From inside `hub-nginx`, a
container whose whole job is to read three local files and proxy two mesh peers, the network
controller's login page, the gateway and the switch all answered.

**The estate's stated access model is NetBird policy**, and `netbird/policies.tf` reads like the
boundary. For a peer that is also on the LAN, it was not: the hub pod, granted exactly one port on the
Pi that ran Gatus over the mesh, could reach that Pi's ssh over the LAN — and that same port from every
other pod.

The first fix enumerated the gear: the management addresses the controller advertises, plus a rule
for every router leg. It was implemented faithfully, and it was incomplete the day it shipped: the
switch holds a second management leg on msa2's own subnet, which the controller's inventory never
lists, so no block list built from the inventory — the only list that can be built by program —
could ever have held it. Same device, confirmed three ways: its MAC, its web root, and the controller
answering quite differently.

⭐ **The transferable lesson: a boundary derived from an inventory is only as complete as the
inventory, and network gear does not have to tell you all of its addresses.**

A sweep of both networks a container could reach found three addresses open to it. Everything else
was closed only by the controller's inter-VLAN ACLs — vendor UI state, not declarative, not backed
up, not reviewable, and the first thing a compromised controller would edit.

## Decision

Deny private address space to traffic from containers, in docker's `DOCKER-USER` chain, through a
named chain, `MANAMESH-LAN`. The whole policy:

```
LOG   -s 172.16.0.0/12 -d {192.168.0.0/16, 10.0.0.0/8}   sampled, 6/hour
DROP  -s 172.16.0.0/12 -d {192.168.0.0/16, 10.0.0.0/8}   the boundary
```

- **No exception, and one was measured — so this is a decision, not an oversight.** Inside five sidecars,
  exactly one peer was reached by a LAN path — the Pi, in 471 µs; the deny demotes that pair to NetBird's
  relay on purpose.
  **Daniel, 2026-08-03: containers get no P2P at all; the msa2–nas–kopia trio is the estate's one
  sanctioned direct lane, and that is the design.** It is cheap: the wall reaches the hub relayed
  anyway, and in an outage *"the wall doesn't go blind, it goes stale — that's the signal."*; alerting needs the WAN
  regardless of how two peers in the house talk; and the trio is untouched by construction, since
  `DOCKER-USER` is a FORWARD chain and the trio's traffic is the hosts' own.
- **The gear's addresses stop being rules at all.** The deny covers them without being told they
  exist — and so covers the next address nobody knows about.
- **`10.0.0.0/8` is denied although the estate has no 10.x**, precisely because it has none: a
  network made there later is covered the day it appears. `172.16/12` is not denied — it is the
  container pool itself, and an app's link to its database on the same bridge passes FORWARD.
- **A sampled log sits above the deny**, the only view of what containers reach for.
- **An assertion binds the policy to reality**: a docker address pool outside `containerSources`
  fails the build, so ADR-0063's pools and this rule cannot drift apart.
- **The test walks the rendered rules** against a table of destinations, addresses nobody wrote down
  among them, and fails on any `RETURN` or `ACCEPT` in the chain — so giving a container a LAN path
  back takes an amendment here, not a small, reasonable-looking rule.

## Alternatives considered

- **Adding the missed address to the block list** — the narrow fix for the narrow finding, and the
  same reasoning error: the next undisclosed address is not covered either.
- **A measured exception for the Pi's one path** — it keeps a path nothing needs at that speed, and a
  container-shaped hole to re-justify at every change of topology; its tight variant would fail
  silently, demoting to the relay with no symptom.
- **A "door pod" in front of all egress** — apps share their sidecar's network namespace (ADR-0003),
  so a door could front only the sidecars, and would become a single point of failure for the mesh.

## Consequences

- NetBird policy is now the boundary it reads like, for containers, LAN-local peers included.
- Every pod's pair with the Pi goes relayed, Gatus's probes of the pods among them: about 0.5 ms
  becomes about 200 ms, which no check cares about. During a WAN outage those probes fail where they
  used to pass over the LAN; no alert could be delivered then either way.
- Container DNS is unaffected, verified rather than assumed: no query leaves for a LAN address.
- IPv4 only, and complete: no docker network on msa2 has IPv6. Turning docker's IPv6 on would need an
  ip6tables twin.
- Everything that is not a container still rests on the router's inter-VLAN ACLs (#1).
- Rollback is one option, `manamesh.containerEgress.enable = false`; the unit unhooks its chain when it stops, and a docker restart puts the policy back rather than dropping
  it. A hand stop of docker, though, unhooks the chains that ride its unit, and they stay off until the
  next boot — a known gap; the fence's row (#4) names a chain that is not hooked.

## Amendments

Numbered as the rest of this repository cites them.

### #1 · 2026-08-04 — the scope is containers, and the vendor's ACLs are an accepted dependency

The two questions this ADR left implicit, decided. **(a)** The scope is containers by decision, not as
an artefact of FORWARD: hosts keep their direct lanes, Daniel's call; widening the deny to hosts would
be a change of its own (#6 later closed their LAN doors). **(b)** Everything that is not a container —
phones, PCs, IoT — still rests on the controller's ACLs: accepted and recorded, not closed. The repo
enforces a floor where it owns the host; the fabric's segmentation is the vendor's, and making it
declarative was weighed and set aside, since it fights the network's deliberately sealed, manual
nature.

### #2 · 2026-08-29 — no local path between two workloads on one box, either

Lane 1 (ADR-0080) put nspawn containers on veth "cables" beside docker's bridges, and nobody had asked
the cable side: pod to cable and cable to cable were open. Two containers had gone P2P over it, so
"containers get no P2P" was silently untrue, and a door meant for Daniel's devices alone answered a
container on a cable. Daniel: *every workload-to-workload path is declarative NetBird policy; relayed
traffic between two containers on one machine is the posture, not a cost.* A second chain,
`MANAMESH-VETH`, lets nothing from container-land enter a cable and nothing from a cable reach
container-land, keyed on the interface prefix, so a container that does not exist yet is covered the day it does.
The CI street (`manamesh-ci`) is the one deliberate local path left between workloads.

### #3 · 2026-09-29 — the host itself: a container calls its own host on the mesh's port and nowhere else

A packet a container sends to its own host never passes FORWARD — every address the host holds is
delivered through INPUT — so every container reached whatever the host opens on all interfaces — ssh, the mesh's port and ping —
over IPv4, and a lane-1 container over IPv6 link-local too, since a cable carries it (docker's pods have
IPv6 off). The host's addresses are an inventory
nobody holds whole, so a third chain, `MANAMESH-HOST`, at the top of INPUT for both families, keys on
where a packet comes from — a container's interface, or a container-land source — and drops it unless
it is a reply to the host, is bound for the mesh's own port (Daniel: *"going with 51820 as the only
allowed port is the correct approach."*), or is the neighbour discovery an IPv6 link needs. It never accepts: it hands the packet back to the host firewall, which still decides, and the rule walk
pins its three kinds of return, so a new door is an amendment here, not a rule. An assertion refuses a
lane-1 container that would arrive on anything but its own cable. The trio's lane is
untouched — msa2's NFS mount of nas's `/tank`, which twelve containers read through, rides msa2's own
tunnel; Daniel, on this ADR's wording: *"msa2 gets p2p connections to nas and kopia, this includes its
containers (and needs to for speed)"*.

### #4 · 2026-10-05 — a container reaches the mesh through its own mesh interface or not at all, and the fence is read back

A container with no mesh interface of its own — a Kestra task, a CI job, any seat in the second before
its sidecar has made one — could send a request for a mesh address by its default route; msa2
forwarded and masqueraded it out of its own mesh interface, and it arrived as msa2, with every grant of
msa2's host peer. The mesh canary did so on every tick (ADR-0072's amendment of the same day). A fourth
chain, `MANAMESH-MESH`, drops every packet from container-land — a pool source, or a container's
interface — bound for the mesh — its address space, or leaving by msa2's mesh interface — behind a log
sampled per flow, with no exception. Daniel chose dropping over refusing: msa2 then answers nothing.
The row `mesh_container-fence` reads the fence back every five minutes: where every chain hangs, a
throwaway container asking Gatus by its mesh address while msa2 asks the same, and whether msa2
forwards IPv6. The chain stops new connections, not one already open, and is IPv4 — complete while
msa2 forwards no IPv6, which the row reads.

### #5 · 2026-10-05 — a pointer: one pod fences one of its own seats

silverbullet-sync's pod keeps its worker off the internet, off loopback and off every resolver by rules
inside its own network namespace, keyed on the worker's uid (ADR-0092's amendment of the same day).
They read this ADR's address space and refuse where these chains drop, and they are that pod's alone.
Nothing in this ADR's chains changes.

### #6 · 2026-10-14 — a host's own LAN side: the mesh's port and nothing else

Measured on all eight boxes: one LAN-side list everywhere, none of it chosen — ssh, ping and the mesh's
port on every interface — and nothing used it. On the three flake hosts ssh now closes on every
interface but the mesh's, ping closes, and the mesh's port stays; an admin reaches a host over the mesh
or at its console. The flake check `host-lan-accept-test` walks every flake host's rendered firewall and
reds on any other LAN-side accept, by host and rule.

### #7 · 2026-10-14 — the five boxes in their own repos take the same list

Each closes ssh on every interface but the mesh's and closes ping, in its own repo, read back against
its rendered firewall before or after its merge. On the boxes that run containers, the list is also what a container reaches on its host: the mesh's port
and replies, #3's posture. With no LAN door, a Pi is repaired from its drive on another machine, and
nixci has a console login for root.

### #8 · 2026-10-14 — root logs in at the flake hosts' consoles, and sshd refuses every password

With no LAN door and a locked root, a host whose mesh was down had no shell path at all. Root now logs
in at the console with a passphrase — Daniel's, one per host — and nowhere else; each host's hash is a
sops file of its own, users are immutable so the declared hash takes effect, and sshd closes its
keyboard-interactive door beside the password one. An evaluation assertion reds the gate for a host
that loses the way in at its console or opens a password door. The logins were accepted untested, and kopia has no display output: its way in is a graphics card
slotted in when it is needed. Under it all is physical access and a boot stick, Daniel's break-glass.

### #9 · 2026-10-14 — every box's LAN side is read back

msa2's `lan-accept-reporter` reads every box's live filter table, both families, every five minutes,
by the road each box offers, and walks it with the rule #6's gate uses — one copy,
`modules/base/lan_accept.py`. The live walk also catches what only a live table can do: a jump not
every packet takes, a `RETURN` back into INPUT's accepting policy. The row `hosts_lan-accept` is red on
a door at once, by box and rule, and red on a box gone unread; a normal row, so it holds the press like
every row.

### #10 · 2026-10-16 — what a box forwards from the LAN is read back too

A port a container publishes never meets INPUT: docker rewrites the packet and passes it through
FORWARD, where docker's own chains accept it. The walk now reads FORWARD too, for a packet that came in
from the LAN, and reds every accept such a packet can meet except a reply — a published port among
them — by box, chain and rule.

### #11 · 2026-10-16 — what no rule allows, no box forwards: FORWARD's policy is DROP on all eight

FORWARD's policy was ACCEPT on every box, so the boxes that forward handed on whatever no rule claimed —
on msa2, a new connection from the LAN to a lane-1 container's cable. Now it is DROP on every box, in
both families — Daniel's call for the more solid default over a refusing chain — and what should cross
has an accept of its own: docker's chains, the cables' chain, NetBird's lines for the mesh. Nothing
restores ACCEPT on a stop, so a box fails closed, and the walk reds a box where a packet from the LAN
can reach FORWARD's end under an ACCEPT policy. Rejected: a refusal keyed on LAN interface names, the
inventory this ADR's lesson warns of; and the policy on the forwarding boxes alone, since nothing says
which boxes forward.

### #12 · 2026-10-23 — two local paths for obsidianai's agent box (ADR-0095 §5)

The vault assistant's agent runs each run in a small VM with no network card. Two paths reach it that no NetBird policy can carry, because neither end has a mesh identity — recorded
here as the CI street and the trio's `/tank` lane are: a unix socket systemd owns, bound
read-only into the obsidianai container alone and admitting its worker alone; and host relays, for one
run's life, from the VM's vsock to its two doors, squid and the model gateway — held to those two
addresses by the run's own unit (`IPAddressDeny=any`, the two doors allowed). No chain changes.

### #13 · 2026-11-14 — reverse-path filtering stays strict, on every box and in every container

NixOS 26.11 makes loose reverse-path filtering the default, which takes any source a box can route at
all: msa2, nas, kopia and eleven of the twelve lane-1 containers would have gone loose with nothing in
the repos changed. Daniel: *"keep strict. yes it should go into estate lib"*. estate-lib's
`reverse-path.nix` holds every box and every container it declares to strict, and one that needs loose says so where a review sees it — the exit container does. NixOS's netbird
module sets loose itself when its routing features are on, so a box that turns them on fails its
evaluation on the conflict until it says which it wants.

### #14 · 2026-12-02 — a third local path for obsidianai: msa2's room-delete socket

The bot ends a workspace by having its Matrix room deleted, and Synapse's admin API answers on its pod's
loopback alone, off the mesh. A unix socket systemd owns, bound read-only into the obsidianai container
alone and admitting its api unit alone, starts a handler with no capability, no address and no writable
path but its token's folder, which deletes only rooms the bot made that are neither a Space nor a room
with an alias. The gate holds the path's two ends together (`checks.matrix-room-delete`).
