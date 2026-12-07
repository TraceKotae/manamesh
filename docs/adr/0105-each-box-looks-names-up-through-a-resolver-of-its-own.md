# 105. Each box looks names up through a resolver of its own

> **Condensed for this public copy**: the decision, its reasons and its amendments as they stood
> when the copy was cut, on 2026-12-06. Its [full record](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/0105-each-box-looks-names-up-through-a-resolver-of-its-own.md)
> adds the evidence, the rollout and the calls as they were made.

- Status: Accepted — Daniel's calls of 2026-11-29 and 2026-11-30 (*"having internal resolvers is
  the only solution that fits my mindset"*); amended 2026-11-30, 2026-12-01 (twice) and 2026-12-04
  (twice)
- Date: 2026-11-30
- Deciders: Daniel
- Anchors: [0002](0002-netbird-hosted-business-as-code.md) (NetBird, hosted),
  [0004](0004-all-mesh-connectivity.md) (the LAN takes the mesh's port alone),
  [0025](0025-monorepo-mirror-and-registry-pull-path.md) (msa2's split horizon),
  [0033](0033-observability-gatus-ntfy.md) (the push row), [0068](0068-container-lan-default-deny.md)
  (containers reach no private address), [0080](0080-two-lane-service-shapes.md) (which lane)

## Context

Two NetBird peers that cannot reach each other directly talk through one of NetBird's relays, and
every client is handed the same name, `relay.netbird.io`, which Route 53 answers by where the asking
resolver seems to be. From the house's own address it answers Frankfurt. Public resolvers that hide
the house, Cloudflare and plain Quad9, now and then answered Madrid or Chicago, and a client keeps
what it drew until it connects again. Two peers in the house cross the relay twice a round trip:
about 22 ms through Frankfurt, 82 through Madrid, 214 through Chicago (2026-11-29). And because every
box asked public resolvers, an outside company saw every lookup the estate made.

A box's resolver can also take it off the mesh. NetBird finds its management and its relays by name,
at every start and every relay re-dial, and the LAN takes the mesh's port alone (ADR-0068 #6, #7): a
box that can look up no name is reached at its console.

## Decision

1. **Every box runs unbound**, which looks every name up from the root servers itself and checks
   the signatures on the answers, and the box asks it and nothing else.
2. **No public resolver stands in, but for NetBird's own names.** `netbird.io` goes to the box's
   resolver first and, when it does not answer, to Google's 8.8.8.8 and Quad9's 9.9.9.11, which pass
   the house's /24 on and so draw Frankfurt too. So the box's own resolver can never take it off the
   mesh. On msa2 this is resolved's delegate (`systemd.dns-delegate(5)`).
3. **What shows it fails.** The Gatus row `mesh_relays` turns red when a box's lookup answers no
   public name, or when a NetBird client there holds a relay outside Frankfurt — the one city
   allowed. A line in the deploy health check rolls back a switch that leaves the box unable to look
   up a name its resolver holds itself; it needs no internet, so a landing during a WAN outage is not
   rolled back for it.
4. **On a box, unbound is a NixOS service on the host, not a pod.** ADR-0080 weighs every app the
   same way: docker, unless nix offers a big advantage. The advantage here: unbound is the box's own
   lookup. sshd, nix, deploy-pull, NetBird's agent and docker's lookups for every pod all rest on it,
   so in a pod the box could look nothing up whenever docker is down, and at boot until docker had started. And one configuration serves boxes and containers that run no
   docker. Containers get no new reach for it: unbound listens on the host's loopback alone, which
   no container reaches (ADR-0068 stands as it is).

## Consequences

- From msa2, Route 53 sees the house itself, and a relay outside Frankfurt is the resolver path
  failing, which the row names by box and client.
- resolved stays on whichever server last answered. After unbound fails to answer once, NetBird's
  names may sit on Google or Quad9 until resolved next reloads or the box reboots. unbound starts
  before NetBird's agent, so a boot does not move them there.
- With unbound down, a box looks up only the mesh's names and NetBird's, and everything else on it
  that needs a name fails until unbound is back. systemd restarts it after 5 s; the row says
  `<box>-resolver-silent` at once.
- A zone whose signatures are broken does not resolve on the estate.
- ACME's propagation check on msa2 still asks Cloudflare, the zone's own DNS host: it must see the
  public `manamesh.org`, which resolved sends to the mesh. It is the one other public lookup msa2
  makes.
- msa2 has no IPv6 route, so its unbound asks over IPv4 alone.

## Alternatives considered

Accepting a far relay now and then; a row only; an automatic redraw; resolvers that pass the house's
subnet on; and one resolver for the house, on a Pi on the LAN, which Daniel chose on 2026-11-15 and
replaced with a resolver on every box on 2026-11-29. Technitium on every box, which Daniel knows
well: its settings are made in its own console, outside the repo, where unbound's whole configuration
is Nix.

## Amendments

### 2026-11-30 — msa2's lane-1 containers run it too, and msa2's health check asks each

A lane-1 container reaches msa2 on the mesh's port alone (ADR-0068 #3), so msa2's unbound cannot
serve it. Each container runs unbound on its own loopback, in decision 2's shape, and its lookups
leave through msa2's NAT from the house's address. Decision 3, for a container: msa2's health check
asks each one for the name its unbound holds itself, so a switch that leaves one container unable to
look names up rolls msa2 back whole, and the row reads each container's lookup and relay by its name.
msa2's build refuses a container that runs a NetBird client and no resolver of its own. A landing that
changes a container's system restarts the whole container, so its client draws its relay again — and,
as any restart of a mesh peer, needs NetBird's management to answer at that moment. A unit that looks
a name up as it starts orders itself after `nss-lookup.target`: with no public server behind
resolved, a lookup made while unbound is still starting fails at once.

### 2026-12-01 — nas and kopia run it too, with the resolved the module brings

nas and kopia ran no resolved; glibc asked the public servers their lease named. Decision 2, for a box
without resolved: the module brings it, so every box has msa2's shape — the same delegate for
NetBird's names, the same health line, the same row read — and every flake host turns the module on
from `modules/base.nix`. The lease's servers stay out because resolved refuses them while polkit is
off; the module refuses a box that turns polkit on without turning dhcpcd's hook off. nas's and
kopia's agents still program no mesh zone, so the mesh names those boxes call stay pinned in their
hosts files. Each box writes what the row reads of it where msa2 already reads its facts, and msa2's
look judges them as its own.

### 2026-12-01 — the boxes in repos of their own, and the module in estate-lib

forgebee, wallbee and nixci run NetworkManager, and their NetBird agent was their resolver, forwarding
what the mesh does not hold to the lease's public servers. The module, the facts and the look move to
estate-lib (ADR-0096 §1: a file two repos run lives there); estate-lib holds no address, so each repo
hands in its own. NetworkManager hands resolved nothing: the module sets it so on a box that runs it,
and refuses one that forces it back. Decision 3, for such a box, is the row alone — its self-update
has no health check and no rollback — and the delegate keeps the box on the mesh, so a fix still
lands. On wallbee and forgebee, docker's pinned servers go with the box's resolver, so a pod asks the
box's resolved through the host, as msa2's pods do. forgebee, the estate's second ACME issuer, keeps
its propagation check on Cloudflare, as msa2 does.

### 2026-12-04 — nixci's gate jobs ask nixci's resolver, and docker's own servers are refused

nixci's gate jobs rode docker's default bridge, where docker cannot reach the host's resolver and
falls back to Google's pair, so they kept docker's pin to public servers, the last on the estate.
Every gate job now runs on a docker network of its own — the GitLab runner's `FF_NETWORK_PER_BUILD`,
which a check in nixci's flake holds — where docker asks resolved's stub from the host's side: a job's lookups go through nixci's unbound, and
the pins go. Each network takes a /24 of the pool ADR-0063 pins, which the fence keys on. A job can now resolve the mesh's names
nixci holds, which grants no reach it did not have. Decision 3, for docker: estate-lib's module
refuses docker's own `dns` setting on a box that runs it, since it would hand every container a
resolver the row cannot see. What no build sees, and the row cannot either, is a container on docker's default bridge, which asks
Google's pair and still draws Frankfurt; none on the estate runs there. A runner killed mid-job leaves its job's network behind, and nothing collects
it.

### 2026-12-04 — probepi runs it too, and the time servers' names skip the signature check

probepi, a Raspberry Pi 3, has no clock chip: each boot starts at systemd's built-in date and the time
it last saved, until NTP sets the clock — after a lookup. unbound holds each signature's dates against
that clock, so after a power cut longer than about a day it refuses every answer, the time servers'
names too, and the clock is never set. Decision 1, narrowed: the names a box's timesyncd asks for are
looked up without the signature check (unbound's `domain-insecure`), and no other name is. It gives up
nothing: the pool's zone carries no signatures to check, and timesyncd's NTP is unauthenticated, so a
forged answer is no worse than a forged NTP reply. The rule is the module's, for every box that runs timesyncd, since a box whose clock battery dies would
lose the mesh the same way: msa2, nas and kopia take it with this repository's move of its pins, nixci,
wallbee and forgebee with the next move of theirs. probepi takes wallbee's shape;
decision 3 for it is the row alone.
