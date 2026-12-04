# 105. Each box looks names up through a resolver of its own

- Status: Accepted — Daniel's calls of 2026-11-29, at session 7 of [[boxes-stay-on-mesh]]
  ([[far-relay-worth-it]]'s closing Log has them in full): *"having internal resolvers is the only
  solution that fits my mindset"*, *"1. per box"*, *"3. id say all boxes"*, *"unbound"*, and for a
  resolver that is down *"as recommended."*; and of 2026-11-30, at session 9: *"1 as recommended
  then."* (decision 4), *"only frankfurt."* (decision 3), *"as recommended"* (ACME, below)
- Date: 2026-11-30
- Deciders: Daniel
- Anchors: [0002](0002-netbird-hosted-business-as-code.md) (NetBird, hosted),
  [0004](0004-all-mesh-connectivity.md) (the LAN takes the mesh's port alone),
  [0025](0025-monorepo-mirror-and-registry-pull-path.md) (msa2's split horizon),
  [0033](0033-observability-gatus-ntfy.md) (the push row), [0068](0068-container-lan-default-deny.md)
  (containers reach no private address), [0080](0080-two-lane-service-shapes.md) (which lane)

## Context

Two NetBird peers that cannot reach each other directly talk through one of NetBird's relay
servers, and every client is handed the same URL, `rels://relay.netbird.io:443`. Route 53 answers
that name by where the asking resolver seems to be. From the house's own address it answers
Frankfurt. Cloudflare and plain Quad9 hide the house, and now and then answer Madrid or Chicago, and
the client keeps what it drew until it connects again. Two peers in the house cross the relay twice
a round trip: about 22 ms through Frankfurt, 82 through Madrid, 214 through Chicago (2026-11-29;
[[mesh-home-relay-far-away]] and [[far-relay-worth-it]] have every measurement). Every box asked
public resolvers, so an outside company also saw every lookup the estate made.

A box's resolver can also take it off the mesh. NetBird finds its management and its relays by
name, at every start and every relay re-dial, and the LAN takes the mesh's port alone (ADR-0068 #6,
#7): a box that can look up no name is reached at its console.

## Decision

1. **Every box runs unbound**, which looks every name up from the root servers itself and checks
   the signatures on the answers, and the box asks it and nothing else. msa2 first (2026-11-30),
   then msa2's lane-1 containers, nas and kopia, forgebee, wallbee and nixci, and probepi once its
   clock is safe ([[boxes-stay-on-mesh]] #10–#13).
2. **No public resolver stands in, but for NetBird's own names.** `netbird.io` goes to the box's
   resolver first and, when it does not answer, to Google's 8.8.8.8 and Quad9's 9.9.9.11, which pass
   the house's /24 on and so draw Frankfurt too. So the box's own resolver can never take it off the
   mesh. On msa2 this is resolved's delegate (`systemd.dns-delegate(5)`); a box without resolved
   gets its own shape in its session.
3. **What shows it fails.** The Gatus row `mesh_relays` turns red when a box's lookup answers no
   public name, or when a NetBird client there holds a relay outside Frankfurt — the one city
   allowed. A line in the deploy health check rolls back a switch that leaves the box unable to look
   up a name its resolver holds itself; it needs no internet, so a landing during a WAN outage is
   not rolled back for it.
4. **On a box, unbound is a NixOS service on the host, not a pod.** ADR-0080, amended on
   2026-09-29, weighs every app the same way: docker, unless nix offers a big advantage, named in
   its ADR. The advantage here: unbound is the box's own lookup. sshd, nix, deploy-pull, NetBird's
   agent and docker's lookups for every pod all rest on it, so in a pod the box could look nothing
   up whenever docker is down, and at boot until docker had started. And one configuration serves
   boxes and containers that run no docker. Containers get no new reach for it: a pod sends no
   lookup to its host, dockerd asks resolved's stub on its behalf from the host's side, and unbound
   listens on the host's loopback alone, which no container reaches (ADR-0068 stands as it is).

## Consequences

- From msa2, Route 53 sees the house itself, and a relay outside Frankfurt is the resolver path
  failing, which the row names by box and client.
- resolved stays on whichever server last answered. After unbound fails to answer once, NetBird's
  names may sit on Google or Quad9 until resolved next reloads or the box reboots. unbound starts
  before NetBird's agent, so a boot does not move them there.
- With unbound down, a box looks up only the mesh's names and NetBird's, and everything else on it
  that needs a name fails until unbound is back. systemd restarts it after 5 s. The row says
  `<box>-resolver-silent` at once.
- A zone whose signatures are broken does not resolve on the estate.
- ACME's propagation check on msa2 still asks Cloudflare, the zone's own DNS host
  (`hosts/msa2/tls.nix`): it must see the public `manamesh.org`, which resolved sends to the mesh
  (Daniel, 2026-11-30: *"as recommended"*). It is the one other public lookup msa2 makes.
- msa2 has no IPv6 route, so its unbound asks over IPv4 alone. The fibre line may bring IPv6
  ([[fibre-line]]).
- probepi, a Pi 3 with no clock, would refuse every signed answer after a power cut until its time
  is set, so its clock is made safe first ([[own-resolver-probepi]]).

## Alternatives considered

Accepting a far relay now and then, a row only, an automatic redraw, resolvers that pass the house's
subnet on, and one resolver for the house on a Pi on the LAN, which Daniel chose on 2026-11-15 and
replaced with a resolver on every box on 2026-11-29 ([[far-relay-worth-it]]'s table). Technitium on
every box, which Daniel knows well: its settings are made in its own console, outside the repo, where
unbound's whole configuration is Nix.

## Amendment (2026-11-30): msa2's lane-1 containers run it too, and msa2's health check asks each ([[own-resolver-lane1]])

A lane-1 container reaches msa2 on the mesh's port alone (ADR-0068 #3), so msa2's unbound cannot
serve it, and each ran a resolved of its own on systemd's built-in list of public servers — two of
the nine clients held Madrid on the day (2026-11-30). Decision 1 named them next. Each container
imports `modules/own-resolver.nix` into its own configuration and runs unbound on its own loopback,
in decision 2's shape: resolved inside asks it alone, and NetBird's names alone fall back to Google
and Quad9's 9.9.9.11. Its lookups leave through msa2's NAT from the house's address, the exit
container's too — only traffic that arrives on its mesh interface goes into the Mullvad tunnel.

- **Decision 3, for a container.** A container has no deploy health check of its own. msa2's asks
  each container that runs the resolver for the name its unbound holds itself, from outside
  (`systemd-run -M`, with `--collect`), so a switch that leaves one container unable to look names
  up rolls msa2 back whole — Daniel, 2026-11-30: *"ok"*. The row reads each such container from
  inside, through its leader's namespaces and with no unit started there: its lookup
  (`<box>-<container>-resolver-silent`) and its client's relay, by the container's name.
- **Landed in two steps**, by the agent's plan Daniel took (*"go"*): claudeusage alone first, the
  other eight after it.
- **No lane-1 container goes without one.** msa2's build refuses a container that runs a NetBird
  client and no resolver of its own (an assertion in `modules/own-resolver.nix`), so a new lane-1
  service cannot draw its relays through a public list by omission.
- A landing that changes a container's system restarts the whole container (nixpkgs' `container@`
  units restart on it), so its client draws its relay again through the resolver the landing brings
  — and, as any restart of a mesh peer, needs NetBird's management to answer at that moment
  ([[landing-restarts-peer-in-netbird-outage]]).
- **A unit that looks a name up as it starts orders itself after `nss-lookup.target`**, as
  systemd.special(7) has it; unbound starts before that target. With no public server behind
  resolved, a lookup made while unbound is still starting fails at once, where a public server
  used to answer after a retry: at the first landing claude-usage's meter, ordered after
  `network-online.target` alone, asked five seconds before its container's unbound had started
  and read the failure as an expired login. The meter and the `claude` door, the two lane-1 units
  that call out at their start, carry the order; the lane-1 template says it.

## Amendment (2026-12-01): nas and kopia run it too, with the resolved the module brings ([[own-resolver-nas-kopia]])

nas and kopia ran no resolved: glibc asked the public pair their lease named — nas `1.1.1.1` and
`9.9.9.9`, kopia `1.1.1.1` and `8.8.8.8` (measured 2026-12-01) — and decision 2 left a box without
resolved a shape of its own. Daniel's calls of 2026-12-01, on the agent's plan: *"1. a"*, *"2. a -
its important to stop containers on msa2 that rely on the nas before the reboot."*, *"3. a"*,
*"4. a"*, *"5. as recommended."*

- **Decision 2, for a box without resolved: the module brings it** (*"1. a"*). Every box has
  msa2's shape — the same delegate for NetBird's names, the same health line, the same row read —
  and every flake host turns the module on from `modules/base.nix`. The other way weighed: unbound
  as glibc's only server and NetBird's agent given a `resolv.conf` of its own with the public pair;
  it would have gone live at a switch, restarted both agents, and been a second shape to keep.
- **The landing stages, and goes live at a reboot.** Turning resolved on swaps the `resolvconf`
  NixOS puts on dhcpcd's path, so dhcpcd's unit changes, and deploy-pull's switch refusal stages
  the landing (ADR-0021's amendment). Each box takes it at the reboot that follows, and nas's only
  once msa2's services are stopped, by the reboot round's rule.
- **The lease's servers stay out because resolved refuses them** (*"3. a"*). dhcpcd hands the
  servers its lease names to resolved through systemd's `resolvconf`, and resolved refuses —
  polkit is off, and NixOS's rule that would let dhcpcd through is a polkit rule. Measured on msa2,
  whose lease names the router, `192.168.28.1`: `Failed to set DNS configuration: Access denied`.
  That refusal had kept msa2's unbound alone since decision 1, undeclared. The module now refuses
  a box that turns polkit on without turning dhcpcd's hook off (`nohook resolv.conf`); the hook
  stays on while polkit is off, because turning it off is itself a change to dhcpcd's unit, which
  would owe msa2 a reboot.
- **nas's and kopia's agents still program no mesh zone.** They run hardened, and resolved refuses
  them as it refuses dhcpcd, so the mesh names those boxes call stay pinned in their hosts files.
- **The row joins them in a landing of its own, after their reboots** (*"4. a"*, *"5. as
  recommended."*): each box writes what the row would read of it — its lookup and its agent's
  relay — where msa2 already reads its facts (nas onto the tank, kopia on its wt0:8731 server, the
  roads of `hosts_lan-accept`), and msa2's look judges them as its own. Not in one landing with
  the resolver: msa2 switches live where nas and kopia stage, so the row would have read facts
  not yet written and turned red. Between the two landings the resolvers are read by hand.

## Amendment (2026-12-01): the boxes in repos of their own, and the module in estate-lib ([[own-resolver-box-repos]])

forgebee, wallbee and nixci run NetworkManager, not dhcpcd; their NetBird agent was the box's
resolver, its stub written into `resolv.conf`, forwarding what the mesh does not hold to the Wi-Fi
lease's `1.1.1.1` and `9.9.9.9`; and their pods asked the same pair, pinned in Docker's settings
(measured 2026-12-01). Daniel's calls of 2026-12-01, on the agent's plan: *"1. a as recommended"*,
*"2. as recommended."*, *"3. a as recommended"*, *"4. a as recommended"*.

- **The module, the facts and the look live in estate-lib** (ADR-0096 §1: a file two repos run
  moves there): `own-resolver.nix`, `mesh-relay-facts.nix` and `mesh-relay-check/`, whose suite runs
  when a box builds the checker. estate-lib holds no address (its README, «The rules», which its gate's
  `no-addresses` holds — the agent's plan had the public pair moving there, and the rule refuses it),
  so each repo hands in the loopback, its block and the public pair — manamesh's in
  `modules/own-resolver.nix` — and the mesh's zone, which no probe name may be in. On a box that runs
  docker the facts read each running pod's sidecar too, as msa2's look reads its own.
- **NetworkManager hands resolved nothing.** NixOS's resolved module asks it to hand resolved each
  connection's servers (`networking.networkmanager.dns = "systemd-resolved"`), NetworkManager does it
  beside any other mode while its `[main] systemd-resolved` is true, and resolved takes them from it
  as root, where it refuses dhcpcd. The module sets `dns=none` and `systemd-resolved=false` on a box
  that runs it, and refuses one that forces either back.
- **Decision 3, for a box in a repo of its own** (*"4. a"*): its self-update has no health check and
  no rollback (estate-lib's `self-update.nix`), so the row alone shows its resolver failing — its facts
  say `lookup SILENT` within five minutes, and `mesh_relays` reds `<box>-resolver-silent`. The delegate
  keeps the box on the mesh, so a fix still lands.
- **Such a box takes its resolver at a reboot** (*"3. a"*). Its agent picks how it programs the box's
  DNS when it starts, so a switch would leave the host without the mesh's names until the agent
  restarted; and on a box that runs pods, dropping Docker's pin restarts docker and every pod. So the
  merge's squash message carries the press's stage marker (estate-lib's `press-note.nix`) — a
  departure: the marker is the press's to write — the box stages it, and its lane's `reboot`, sent by
  hand from msa2, boots it, forgebee's through its own unit, which stops the forge and snapshots it.
- **nixci's gate jobs keep Docker's pin for now** (*"2."*). They run on Docker's default bridge, which
  has no resolver of Docker's own: Docker drops a loopback server there and falls back to Google's pair
  (moby 29.9.3, `TransformForLegacyNw`), so dropping the pin would move them to Google, not to nixci's
  resolver. A task of its own moves them onto networks of their own, with a proof run of each gate
  ([[nixci-gate-jobs-own-resolver]]).
- **In two sessions** (*"1. a"*): nixci first, beside the move, and then wallbee and forgebee with their
  pods' sidecars.
- **wallbee's and forgebee's pods** (session 14; Daniel's call of 2026-12-01, *"3. b + a"*): Docker's
  pin goes with the box's resolver, so a pod asks the box's resolved through the host, as msa2's pods
  do. The row reads the box's lookup and each sidecar's relay, not where a pod's lookups go: a pin put
  back, or a pod on Docker's default bridge, would ask a public resolver and still draw Frankfurt,
  since Google passes the house's /24 on. The records say so (`netbird/README.md`, «Relays»), and
  estate-lib's `own-resolver.nix` will refuse Docker's own servers at build on a box that runs it,
  when nixci drops the last pin ([[nixci-gate-jobs-own-resolver]]). forgebee, the estate's second ACME
  issuer, keeps its propagation check on Cloudflare, as msa2's does (Consequences): it is the one public
  lookup that box makes by name.

## Amendment (2026-12-04): nixci's gate jobs ask nixci's resolver, and docker's own servers are refused ([[nixci-gate-jobs-own-resolver]])

nixci's gate jobs rode docker's default bridge, where docker cannot reach the host's resolver — it
drops a loopback server and falls back to Google's pair — so they kept docker's pin to Cloudflare and
Quad9, the last on the estate (the amendment of 2026-12-01, *"2."*). Daniel's calls of 2026-12-04, on
the agent's plan: *"1. a"*, *"2. a"*, then *"go"*.

- **Every gate job on a docker network of its own.** nixci's runner sets `FF_NETWORK_PER_BUILD` in
  `[runners.feature_flags]`: it makes a bridge network for each job, its services answering by their
  aliases there, and removes it at the job's end — GitLab's recommended mode, and in that section no
  job's variables can turn it off. The flag reaches the section only through `register`, and spelled
  `NAME=true` it writes a wrong key without a word, so a check in nixci's flake runs each entry's
  flags through the pinned binary and reds unless it lands. Each network takes a /24 of the pool
  ADR-0063 pins, which the fence keys on; msa2's LAN read-back counts a job's bridge as a container's
  side (a table taken mid-job walked clean). A runner killed mid-job leaves its job's network behind,
  and nothing collects it.
- **docker's own servers go, and the runner's host pins with them** (*"1. a"*). On such a network
  docker asks resolved's stub from the host's side — `ExtServers: [host(127.0.0.53)]` in a running
  job — so a job's lookups go through nixci's unbound, and the mesh's through NetBird's agent on wt0:
  the forge's and msa2's GitLab's names need no pin. A job can now resolve the mesh's names nixci
  holds; that grants no reach, since a job leaves the box as nixci and reached the same peers by
  address before (ADR-0068).
- **Decision 3, for docker: its own servers are refused.** estate-lib's `own-resolver.nix` refuses
  `virtualisation.docker.daemon.settings.dns` on a box that runs it, which would hand every container
  a resolver in the box's place, asked from inside it, where the row cannot see — fired on fixture
  boxes and on nixci's real configuration with the pin put back. Every repo whose boxes run docker
  took it the same day: manamesh, nixci, wallbee and forgebee (*"2. a"*). What no build sees is a
  container on docker's default bridge, which asks Google's pair and still draws Frankfurt; none on
  the estate does (read 2026-12-04).
- **Two live landings on nixci**, each at a tick started by hand with no job running: the runner
  restarts at the first, docker and its fence at the second. No reboot: neither NetBird's agent nor
  resolved changes.
- **Proved on both sides of the move:** the forge gate's every job on networks of its own first,
  through the flag as a CI variable in a draft merge request, authentik-walk's PostgreSQL as `db`
  among them; then every gate on nixci once on the final setup — manamesh's, estate-lib's, wallbee's,
  forgebee's, probepi's and press-drill's.

## Amendment (2026-12-04): probepi runs it too, and the time servers' names skip the signature check ([[own-resolver-probepi]])

probepi, a Raspberry Pi 3, has no clock chip. Each boot starts at systemd's built-in date — 2026-03-17
for its systemd — and takes the time it saved on its card, every minute, until it went down; NTP sets
it once the network is up, after a lookup of `0.nixos.pool.ntp.org` (measured 2026-12-04). unbound
holds each signature's dates against that clock, with a day's grace at most, so after a power cut
longer than about a day it refuses every answer, the time servers' names too — the pool's zone is
unsigned, but proving that takes .org's dated signatures — and the clock is never set. On a fresh
card the clock stays older than NetBird's certificates (issued 2026-10-30 and 2026-11-24), and the
agent cannot log in either. systemd's own way out does not reach unbound: timesyncd asks resolved not
to check its lookups, and resolved passes that on upstream only when it checks signatures itself,
which the estate's does not (systemd 260.5). Daniel's calls of 2026-12-04, on the agent's plan:
*"1. yes, allow a narrow skip signatures skip"*, *"2. a"*, *"3. a"*, *"4. a yes im in reach of
probepi"*, then *"understood. go"*.

- **Decision 1, narrowed: the time servers' names are looked up without the signature check, and no
  other name is** (*"1. yes, allow a narrow skip signatures skip"*). estate-lib's `own-resolver.nix`
  hands unbound exactly the names the box's timesyncd asks for — NixOS's `servers` and
  `fallbackServers` — as `domain-insecure`: unbound still asks the root servers for them itself,
  and leaves their answers unchecked. Their lookup needs no clock, so NTP sets the clock once the
  network is up, and every other answer is checked from then on. It gives up nothing: the pool's
  zone carries no signatures to check, and timesyncd's NTP is unauthenticated, so a forged answer is
  no worse than a forged NTP reply. Measured with unbound 1.26.2, its clock set back five days and
  eight months: without the rule the pool's name, `github.com` and `relay.netbird.io` were refused
  (`signature before inception date … for DS org.`); with it the pool's name answered and the other
  two were still refused.
- **On every box that runs timesyncd** (*"2. a"*). The loop is the module's, not probepi's: a box
  whose clock battery dies starts at the built-in date and would lose the mesh the same way, and a
  clock chip only hides it. A NixOS container runs no timesyncd, so no container's configuration
  changes. msa2, nas and kopia take it with this repo's pin move, unbound restarting at the switch;
  nixci, wallbee and forgebee with the next move of their pins.
- **probepi's shape is wallbee's:** the module and the facts with its repo's addresses,
  NetworkManager handing resolved nothing — the Wi-Fi's lease names Cloudflare and Quad9 — and the
  facts written beside its pihealth facts on wt0:8733, which the row reads from the landing after
  the box's own. Decision 3 for it is the row alone, as the amendment of 2026-12-01 has it for every
  box in a repo of its own: its trial boot's health check could ask the resolver, but a reverted
  trial is switched to live again at its next tick, so the line would buy a reboot, not a rollback.
- **probepi takes it the way every landing reaches it** (*"3. a"*): switched, then booted once as a
  trial by its own self-reboot. No press marker: its agent already programmed resolved, and it runs
  no docker — the two reasons the other boxes in repos of their own took theirs staged.
- **Fired once on purpose** (*"4. a"*; [[own-resolver-probepi]]'s Log has the reads): the rule's
  refusals at build; the loop on probepi's own `unbound.conf` with unbound's clock set back; the row
  red with probepi's unbound stopped, 19 s; and a power cut with the box's saved time five days back.
  It was on the mesh 49 s after the power returned, its clock still five days behind — unbound
  refused NetBird's names and resolved sent them to Google, which a refusal does as silence does —
  and NTP set the clock through unbound at +63 s.
