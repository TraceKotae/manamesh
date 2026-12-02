# 68. Containers are denied private address space — no LAN path, no exception

- Status: Accepted
- Date: 2026-08-03
- Deciders: Daniel
- Anchors: 0013 (the access-control model this makes enforceable at the LAN), 0063 (the
  docker pools this keys on), 0003 (per-service pod: each sidecar runs its own NetBird,
  which is what made a LAN path possible at all), 0004 (pinned UDP 51820), 0037 (the exit
  node, unaffected — its routing peer forwards to Mullvad, never to the LAN)

## Context

Every pod on msa2 sits on a docker bridge in `172.16/12` behind an ordinary MASQUERADE,
so it inherits the host's entire LAN reach for free — no container escape required.
Measured from inside `hub-nginx`, a container whose whole job is to read three local files
and reverse-proxy two mesh peers, it could reach the OC200's login page, the gateway, and
the switch.

**The estate's stated access model is NetBird policy.** Pods get named peers and named
ports, and `netbird/policies.tf` reads like the boundary. For any peer that is also
LAN-local, it was not: a container could take the LAN path and no ACL was consulted.
Concretely, the hub pod is authorized for exactly `scar_hub → githubpi:8080` over the
mesh, and could reach that same Pi's **ssh** — and that same `:8080` from every *other*
pod — over the LAN.

The first attempt (#789) enumerated the gear: the three management addresses the Omada
controller advertises, plus a u32 rule matching every router leg. It was implemented
faithfully, it went live, and it was incomplete the day it shipped:

```
$ wget -S http://192.168.28.2/          # from inside hub-nginx, #789 active
  HTTP/1.1 200 OK
  Server: Web Switch
```

The SG2008P holds a **second management leg on msa2's own subnet**. The controller's
device inventory reports that switch only as `192.168.0.3`, so no block list derived from
the inventory — the only list you can build programmatically — could ever have contained
it. Same device, confirmed three ways: ARP for `.28.2` returns the switch's MAC
(`00:00:5e:00:53:07`), its web root is byte-identical to `.0.3`'s (sha256 `86a6d5c6…`,
2504 bytes), and the controller at `.0.2` fingerprints completely differently (`nginx`,
301, 178 bytes). One third of the router/controller/switch triangle was reachable from
every pod on the box while a file named `container-egress.nix` said otherwise.

⭐ **The transferable lesson: a boundary derived from an inventory is only as complete as
the inventory, and network gear does not have to tell you all of its addresses.**

A sweep of `1-254` on both container-reachable VLANs (508 addresses, ICMP plus ports
22/80/443/8080) found a container could reach exactly three: githubpi `.0.5`, the switch
leg `.28.2`, and msa2 itself `.28.3`. Everything else — nas, kopia, nixmain, wallpi,
nixci, the wifi VLANs — was already unreachable **via the OC200's inter-VLAN ACLs**, which
are not declarative, not backed up, not reviewable, and are the first thing a compromised
controller would edit. The estate's main lateral-movement control was a vendor appliance's
UI state.

## Decision

Deny private address space to container-originated traffic in `DOCKER-USER`, via a named
`MANAMESH-LAN` chain. The whole policy:

```
LOG   -s 172.16.0.0/12 -d {192.168.0.0/16, 10.0.0.0/8}   sampled, 6/hour
DROP  -s 172.16.0.0/12 -d {192.168.0.0/16, 10.0.0.0/8}   the boundary
```

- **No exception, and one was measured — so this is a decision, not an oversight.**
  `netbird status -d` inside five sidecars showed exactly one peer taking a LAN path:
  githubpi, `172.16.18.2:51820 → 192.168.0.5:51820`, 471µs. Denying its underlay demotes
  that pair to Relayed on purpose. **Daniel, 2026-08-03: containers get no P2P at all;
  the msa2-nas-kopia trio is the estate's one sanctioned direct lane, and that is the
  design.** Three things make that cheap rather than merely tolerable:
  1. The resilience argument does not survive the topology. A P2P LAN path was supposed to
     keep the wall's estate rollup alive through a WAN outage — but **wallpi reaches the
     hub pod Relayed** (212 ms), so the link this protects sits behind an unprotected one.
     And the wall's behaviour in that state is not a loss of information: it goes stale,
     with the offline banner and per-card ageing it was built to show. *"The wall doesn't
     go blind, it goes stale — that's the signal."*
  2. Alerting is push over the WAN (ntfy + Mailgun). A WAN outage means no alerts
     regardless of how two peers inside the house are talking.
  3. The trio is untouched **by construction, not by exemption**: `DOCKER-USER` is a
     FORWARD chain and msa2 ↔ nas ↔ kopia is host traffic (OUTPUT). The same fact is why
     the host's own omada collector still reaches the OC200.
- **The gear addresses stop being rules at all.** They survive as prose in the module
  header, where a reader looks for them. The deny covers them without being told they
  exist — which is the point, because so does it cover the next address nobody knows about.
- **`10.0.0.0/8` is denied although the estate has no 10.x** — precisely because it has
  none. A VLAN created there later is covered the day it appears, with no edit and no
  symptom to notice. `172.16/12` is deliberately *not* denied: it is the container pool
  itself, and `bridge-nf-call-iptables = 1` means same-bridge traffic traverses FORWARD,
  so denying it would cut every pod's app→database link.
- **A sampled log (6/hour) sits above the deny** — the only visibility into what
  containers reach for, since nothing here can be reached. Expect a steady trickle of
  `DST=192.168.0.5 DPT=51820`: NetBird retrying githubpi's host candidate on its hourly
  backoff and being refused, i.e. the policy's own receipt. Anything else is worth reading.
- **An assertion binds the policy to reality**: a docker address pool that escapes
  `containerSources` fails the build, so ADR-0063's pool and this rule cannot drift.
- **The test walks the rendered rules** and asserts verdicts for a table of destinations
  including addresses nobody wrote down — because no test over a *list* would have caught
  the bug that motivated this, the list having been faithfully implemented. It also pins
  that nothing is ever permitted: a `RETURN` or `ACCEPT` in this chain fails the gate, so
  re-granting a container a LAN path has to be an ADR amendment rather than a small,
  reasonable-looking rule.

### Alternatives rejected

- **Extend the block list with `.28.2`.** The narrow fix for the narrow finding, and it
  reproduces the reasoning error: the next undisclosed address is not covered either.
- **Keep a measured exception for githubpi** — either all-UDP (#792, since closed) or
  UDP/51820 only. Both preserve a 471µs path nothing needs at that speed, and both leave a
  container-shaped hole in the LAN that has to be re-justified every time the topology
  changes. The tight variant additionally fails *silently*, demoting to a relay with no
  symptom.
- **A "door pod"** fronting all egress. Apps share their sidecar's netns (ADR-0003), so a
  door can only sit in front of sidecars, where it becomes a mesh-wide SPOF and degrades
  NAT traversal for every peer.

## Consequences

- **NetBird policy is now the boundary it reads like**, for LAN-local peers as well as
  remote ones. That answers question 1 of `docs/tasks/lan-trust-model.md` — "should
  NetBird policy be the *actual* boundary?" — with *enforced*, for containers. The same
  task's questions 2–5, and the host-level half of question 1, stay open.
- **Every pod's pair with githubpi becomes Relayed, which includes Gatus probing the pod
  endpoints**: the monitoring plane's transport for container services moves to the relay.
  Host-level traffic to githubpi (the `gatus-push` timers) is OUTPUT and keeps its direct
  path. Latency per probe rises from ~0.5 ms to ~200 ms, which no check cares about.
- **New behaviour during a WAN outage**: Gatus previously kept probing pods successfully
  over the LAN and recorded them up; now those checks fail for the duration. No alert can
  be delivered during the outage either way. Expect, on recovery, a short burst of
  resolved notifications and — because the update train's §1 gate reads Gatus `results` —
  a possible parked train until the next tick. The train needs the WAN itself, so it could
  not have run during the outage regardless.
- **Container DNS is unaffected**, verified rather than assumed: a pod resolves via its
  sidecar's NetBird resolver, which falls back to docker's embedded server forwarding to
  `host(127.0.0.53)` → systemd-resolved → 1.1.1.1. No query egresses to a LAN address.
- IPv4 only, and complete today: no docker network on msa2 has IPv6, so a bridged
  container has no v6 path off its bridge. Enabling docker IPv6 later requires an
  ip6tables twin — the v6 FORWARD policy is ACCEPT.
- The estate still depends on the router's invisible inter-VLAN ACLs for everything that
  is *not* a container (phones, winmain, IoT). This puts a local floor under that
  dependency; it does not remove it. `docs/tasks/triangle-known-good-backup.md` and
  `docs/tasks/triangle-config-fingerprint.md` stay open.
- `192.168.28.3` — msa2's own address — is delivered via INPUT, so a container still
  reaches its host exactly as it does through the bridge gateway. Inherent to bridged
  networking, and stated in the module's LIMITS rather than left looking like a gap.
- Rollback is `manamesh.containerEgress.enable = false`: the unit unhooks its chain on
  stop, so a revert leaves no rules behind. The unit is `partOf docker.service`, so a
  dockerd restart re-installs the policy rather than dropping it.
- Migration: #789's chain was `MANAMESH-GEAR`. The new unit deletes it on the way in,
  because a switch runs the *new* preStop, which would not know the old name — otherwise a
  stale chain would stay hooked into `DOCKER-USER` until a reboot.

*(Amended 2026-08-04 #1 — the two questions this ADR left implicit, decided rather than
inherited, closing `docs/tasks/lan-trust-model.md`. **(a) The scope is containers, and
that is a decision, not an artefact.** `DOCKER-USER` is a FORWARD chain and host traffic
is OUTPUT, so hosts kept their LAN paths by construction — which is not the same as
having chosen it. Daniel's call: hosts keep their direct lanes, consistent with "the
msa2-nas-kopia trio is the estate's one sanctioned direct lane". Extending the deny to
hosts would move `gatus-push` and possibly the backup lanes onto the relay; that would be
its own ADR and its own staged change, not a quiet widening of this one. **(b) The
residual dependency on the OC200's inter-VLAN ACLs is accepted and documented, not
closed.** Everything that is not a container — phones, winmain, IoT, and the wired device
on VLAN 13 (the Philips Hue bridge, identified by Daniel 2026-08-04; the estate's own
data could not name it) — still rests on vendor UI state that is not declarative, not
backed up and not reviewable. The estate's position is now explicit: the repo enforces a
floor where it owns the host; the fabric's segmentation is the vendor's, and that is a
known, recorded dependency rather than an assumed safety. Making the fabric declarative was considered and
rejected for now — it fights the triangle's nature, which is deliberately sealed and
manual; `docs/tasks/triangle-known-good-backup.md` is the piece that pays off first.)*

*(Amended 2026-08-29 #2 — **the same rule, one hop inward: no local path between two
workloads on one box, either.** Lane 1 (ADR-0080) put a second kind of workload on msa2 —
nspawn containers on veth "cables" (`ve-<name>`, `172.31.25x.0/24`) beside the docker
streets — and nobody asked the cable side. Measured 2026-08-29 with transient probes:
pod→pod across streets is closed (docker's own `DOCKER` chain, `! -i br-X -o br-X -j DROP`)
and cable→pod is closed by the same rule, but **pod→cable was open** — claude-usage `:8080`
and vaultwarden `:443` both answered a container on the CI street — and **cable→cable was
open** (claudeusage reached vaultwarden's `:443`). Two consequences: obsidianai ↔
claude-usage had gone **P2P host/host** over that path, so the "containers get no P2P"
decision above was silently untrue; and vaultwarden's `acc_vaultwarden` ("Daniel's devices
only") was bypassed on the cable side. Daniel, 2026-08-29: *every workload-to-workload path
is declarative NetBird policy; relayed traffic between two containers on one machine is the
posture, not a cost.* So the fence grows a second chain, `MANAMESH-VETH`, beside
`MANAMESH-LAN` in `DOCKER-USER` (which FORWARD jumps to for every forwarded packet,
cable-to-cable included): nothing from container-land (`172.16/12`) may enter a cable
(`-o ve-+`), and nothing from a cable may reach container-land (`-i ve-+`) — keyed on the
interface prefix so a container that does not exist yet is covered the day it does, with
the same sampled log (`manamesh-veth-deny:`) and the same rule-walking test. Untouched by
construction: the internet and the WireGuard/relay return path (public sources), the host's
own lanes (OUTPUT and INPUT never traverse FORWARD), and docker's streets among themselves.
Expected new background: `DPT=51820` denials as pod and container peers retry their host
candidates and settle on the relay — the policy's receipt, as the githubpi trickle is for
the LAN. **Still open, recorded rather than implied:** workloads reach the host's own doors
locally (`:22` answered on a cable) and hosts keep their LAN lanes — the host-side half of
"policy = reachability" stays parked behind amendment (a) and is measured first when picked
up. The CI street (`manamesh-ci`) is the one deliberate local path left; its disposition is
[[ci-reach-via-runner]] — the jobs' reach moves behind their runner's mesh identity.
Task: [[container-local-path-deny]].)*

*(Amended 2026-09-29 #3 — **the host itself: a container calls its own host on the mesh's port
and nowhere else.** The parked half above, picked up at Daniel's call of 2026-09-28 (*"2 as a task
in front"*) after a SilverBullet session found `:22` answering from inside the new pod. Both chains
sit in FORWARD, and a packet a container sends to msa2 itself never passes FORWARD — every address
the host holds is delivered locally, through INPUT — so every container reached whatever the host
firewall opens on all interfaces: `tcp/22`, `udp/51820` and ping. Measured 2026-09-28/29: sshd
answered from inside a pod (the LAN address, docker0) and from inside a lane-1 container over its
cable's IPv4 host end **and over IPv6 link-local** — a cable carries fe80 at both ends, and both
chains above are IPv4 (docker pods have IPv6 off). The host's addresses are an inventory nobody
holds whole — the LAN address, docker0, every street's gateway, every cable's host end, a 169.254
address dhcpcd puts on each docker veth, the mesh address, fe80 on every cable and street — so the
third chain, `MANAMESH-HOST` at the top of INPUT for IPv4 and IPv6, keys on where a packet comes
from: a container's interface (`br-+`, `docker0`, `ve-+`), or for IPv4 a container-land source on
any interface but loopback. It drops the packet behind the same sampled log
(`manamesh-host-deny:`, unicast only) unless it is a reply to the host's own call, is addressed to
the mesh's own port, or — IPv6 only — is the neighbour discovery a link needs before it carries
anything, that port included. **Daniel, 2026-09-29: *"going with 51820 as the only allowed port is
the correct approach."*** WireGuard and NetBird's ICE share it; six containers (gitlab, kestra, hub,
games, jellyfin, ntfy) ran their tunnel to msa2's own agent P2P over the local path when measured,
and what rides a tunnel is NetBird policy. sshd's journal back to 2026-09-15 showed no container on
`:22` but the probes, so the drop landed without a log-only soak (Daniel: *"land directly"*). The
chain never ACCEPTs — a RETURN hands the packet back to the host firewall, which still decides — and
the rule-walking test pins its three kinds of RETURN, so a new door is an amendment here, not a
rule. It runs in its own unit, not tied to docker (lane-1 containers keep running when docker
stops), ordered before docker and every lane-1 container; an assertion refuses a lane-1 container
that would arrive on anything but its own cable. **On this ADR's own wording**, Daniel, 2026-09-29:
*"perhaps the wording is too strong. msa2 gets p2p connections to nas and kopia, this includes its
containers (and needs to for speed) as otherwise all drive reads of nas traverse the relay."*
Measured the same day: msa2's agent is P2P to nas and to kopia over the LAN, `/tank` is msa2's NFS
mount over the nas tunnel, and the twelve containers that read the NAS bind that mount — none of
the three chains touches that lane. Still open, recorded rather than implied: what each host
accepts from the LAN is [[host-lan-accept-list]]'s, and nixci's gate runs its containers beside the
same open `:22` — [[nixci-container-host-door-deny]], a change in nixci's repo.
Task: [[container-host-door-deny]].)*

*(Amended 2026-10-05 #4 — **a container reaches the mesh through its own mesh interface or not at
all, and the fence is read back.** Session 8 of [[research-silverbullet]], task
[[container-mesh-as-host]]. The three chains above close the LAN, the other workloads and msa2's own
doors; none names the mesh. So a container with no mesh interface of its own — a Kestra sandbox
task, a CI job, any seat in the second before its sidecar has made one — sent a request for a mesh
address out by its default route, msa2 forwarded and masqueraded it out of msa2's own mesh
interface, and it arrived as msa2, with every grant of msa2's host peer: the ssh port of nas, kopia,
forgepi and buildpi, GitLab, the forge, ntfy, Jellyfin, Kestra's door, Gatus (`netbird/`, read
2026-10-05). Measured on msa2 that day: `FORWARD` accepts by default, docker masquerades a street's
packets out of any interface but its own bridge, msa2's mesh interface carries `100.94.0.0/16`, and
msa2 forwards no IPv6. The policy check itself had pinned the hole as correct — `test_the_mesh`
required a container's packet to `100.94.182.150:8080` to pass, as "where NetBird policy is the
boundary".
**Who used the path:** the mesh canary, on every tick, without anyone knowing (ADR-0072's amendment
of the same day) — the reason this is more than tidiness; and silverbullet-sync's first second
after each start. Nothing else is known to: Kestra's four sandbox tasks with a network call public
hosts only, CI jobs reach GitLab, the registry, whisper and claude through street aliases, the pin
job and the flow that needed the forge went with the update train on 2026-08-18, and a read-only
watch of msa2's connection table from 15:07Z named no other source. **Daniel's calls, 2026-10-05,
his words:** the fence drops and does not refuse — *"dropped is better from a security point
correct? if yes -> drop"*, and it is: msa2 answers nothing, and the chain stays under its siblings'
rule that a deny is never narrowed; it keys on the mesh's address space and on msa2's mesh
interface — *"both"*; it lands in two steps, seen first — *"two is ok"*; and it gets a standing
probe that may page him — *"ye, ping me as much as you need."* **The first step, landed with this
amendment: the fence is read back.** msa2's `container-fence-reporter` looks every five minutes and
pushes the row `mesh_container-fence`: every chain this module declares is asked for where it
hangs (the module's own list, `manamesh.containerEgress.hooks`, which the policy check holds to
the two unit scripts), a throwaway container on docker's default bridge asks Gatus on the Pi by
its mesh address while msa2 asks the same itself, and msa2's IPv6 forwarding is read, since the
forwarding chains are IPv4. Answered for the container is red; unanswered for it and answered for
msa2 is the fence holding; a look that could not be made pushes nothing for ten minutes and is
red by name after. Until then nothing read a fence back — [[container-fence-docker-stop]]'s
missing chains would have gone unseen — and the row would name them within a look. That does not
settle that task: asked the same day whether the row is the "show up on msa2's health row" it
calls for, Daniel left the task as written (*"lets go with c for now."*), so both of its halves —
the chains kept up whatever docker does, and a missing one seen on msa2's own health row — stay
that task's, and the row's `not-hooked` red has been fired at build only, never on msa2. The row
lands red, `reached-as-host`, because the hole
is open: its red is fired by the fault itself — `reached-as-host` from its first look, 15:31:55Z,
and on the row from 15:37:03Z, once the Pi had loaded it. **The second step is the chain,
`MANAMESH-MESH`,** beside the first two in `DOCKER-USER`. A packet is a container's when it
carries a pool address (`-s 172.16.0.0/12`) or arrives on a container's interface (`br-+`,
`docker0`, `ve-+`) — an address is only what the sender says, the third chain's lesson; it is
bound for the mesh when it names the mesh's address space (`-d 100.64.0.0/10`, the shared space
NetBird draws from, wider than the estate's own block for the first chain's reason) or would
leave by msa2's mesh interface, whatever the address — read from the host's NetBird client as
declared, never typed. Every pairing of the two drops behind a log line,
`manamesh-mesh-deny:`, and the rule walk pins that no deny is narrowed, none is negated, every
pairing is present and nothing is ever returned or accepted: there is no exception, because
there is no packet to except. What a pod sends into its own mesh interface never passes this
box's `FORWARD` with a mesh address on it — it leaves the pod's namespace as WireGuard to a
relay or a peer's public address — so a packet from container-land that msa2 is asked to forward
to the mesh is always a borrowed identity. The log is sampled per flow (source, destination and
port, six lines an hour each, 256 flows at most), where its siblings share one budget: the
fence's own reporter knocks at this chain every five minutes on purpose. **Measured before it
landed, msa2, 15:34Z:** a plain container on docker's default bridge, a seat on the CI street and
a Kestra task with `networkMode: bridge` each got an answer from Gatus, the NAS's ssh port,
GitLab, ntfy, the forge and Kestra's door; a lane-1 cable got none — its masquerade is keyed on
the uplink, so its packets left msa2's mesh interface with their own source and the far peer
dropped them. **In the rig** (`hosts/msa2/container-egress/rig.sh`, committed with this
amendment: a rootless namespace on an admin station in msa2's shape, the unit's rendered scripts
run for real): all seven kinds of container-to-mesh request answered before the unit ran and
none after — the four seats, a source the pool does not hold, an address outside the mesh's
space leaving by the mesh interface, an address in it leaving by the uplink — while the
internet from a pod and from a cable, and msa2's own request, stayed answered; a second run left
one hook per chain; the unit's stop left no chain and no jump. **What the chain does not do,
said rather than implied:** it takes a new connection and not one already open — NetBird keeps a
rule above `DOCKER-USER` that accepts established traffic leaving by the mesh interface, and
in the rig a connection opened before the unit ran carried one more exchange after it; and it is
IPv4, like the first two, complete while msa2 forwards no IPv6 — which the row now reads on
every look. It shares the first two chains' unit, so a hand stop of docker takes it away with
them ([[container-fence-docker-stop]]), and the row says so. Not this chain's: what arrives from
the mesh for a container, which NetBird's own table and docker's raw table each drop already
(read on msa2 the same day). **What it costs a seat that dials in its first second:** before,
its first connection was answered as msa2 and went dead under it when its own routes arrived;
now the connection is never made, and the seat waits out its own connect timeout before its
retry — the price of dropping over refusing, taken with that call. **Closed with it,**
[[kestra-sandbox-mesh-fence]] (Daniel: *"yes we can close it."*): the same hole seen from Kestra
on 2026-08-09; ADR-0041 and ADR-0044 each gain a line. Rollback is
`manamesh.containerEgress.meshFence = false`. **Landed 2026-10-05** as !1092 (the row) and !1093
(the chain), and read back from msa2 the same hour: the seats that had been answered at 15:34Z
got no answer at 15:52Z, the internet still did, the row went from `reached-as-host` to green
on its next look, and the first start of a seat under the chain was in the kernel's log as
dropped. Tasks: [[container-mesh-as-host]], whose Log has every measurement, and
[[meshcanary-answered-through-msa2]].)*

*(Amended 2026-10-05 #5 — **a pointer: one pod fences one of its own seats.** This ADR's chains
are msa2's and treat a pod as one sender. silverbullet-sync's pod carries rules of its own
inside its network namespace, keyed on its worker's uid, which keep that seat off the internet,
off loopback and off every resolver while its sidecar keeps what the mesh needs — ADR-0092's
amendment of the same day, `app/silverbullet-sync/fence.nix`. They read this ADR's address space
(`manamesh.containerEgress.meshSpaces`), refuse where these chains drop, because a refusal there
never leaves the pod, and are that pod's alone (Daniel: *"2. this pod alone"*). Nothing in this
ADR's chains changes.)*

*(Amended 2026-10-14 #6 — **a host's own LAN side: the mesh's port and nothing else.** The host
half that #1(a) kept and #3 left open — what a host accepts from the LAN — picked up as the first
session of [[lan-topology-rework]], whose Pi network on a shared Wi-Fi rests on it. Measured that
day on all eight boxes: one LAN-side list everywhere, and none of it chosen — sshd, ping and the
mesh's udp/51820 on every interface, the firewall module's defaults, with IPv6's
neighbour-discovery and DHCPv6-client lines. From the management LAN, sshd answered on msa2, nas
and kopia and on watchpi's wired leg. Nothing used it: nas's and kopia's journals reach back to
their installs (2026-06-06), nixci's to 07-28, wallpi's to 08-01, and each holds LAN logins on its
install day only, then probes — the 09-05 investigation's, and this session's own, which proved a
LAN connect lands in a box's journal before any box's "none" was believed. **Daniel, 2026-10-14:**
no multi-day log soak before closing (*"no multi-day login soak, the rest is ok"*); with no LAN
door left, an admin reaches a host over the mesh or at its console (*"yes, thats ok"*); and the
mesh-interface port lines stay, LAN ping goes, IPv6's link-local echo stays with NixOS's
neighbour-discovery rule (*"ok"*). **On the three flake hosts** (`modules/base.nix`): sshd's door
closes on every interface but the mesh's, ping closes, the mesh's port stays. Mesh traffic never
meets these rules — NetBird puts `-i wt0 -j ACCEPT` at the head of INPUT at runtime (no
NixOS-rendered script holds it) and runs its ACL in a table of its own, from an nftables manager
by its own log line (msa2 carries no `nft` to show the table) — so the modules' `wt0` port lines
are a fallback should NetBird stop putting that rule there, not a second boundary, and sshd gets
one. The flake check `host-lan-accept-test` walks every flake host's rendered firewall and reds on
any other LAN-side accept, by host and rule; it was red on the config the estate ran — exactly
sshd and ping, the doors measured — before it went green. **Still open:** the five boxes in their
own repos take the same list in their own changes, and a check reads every box's list back.
Task: [[host-lan-accept-list]].)*

*(Amended 2026-10-14 #7 — **the five boxes in their own repos take the same list.** wallpi,
buildpi, watchpi, forgepi and nixci close sshd on every interface but the mesh's and close ping,
each in its own repo, as session #2 of [[lan-topology-rework]] — and each was read back on the box.
No box repo's gate renders its firewall (theirs are eval-only), so msa2 built each repo's
`firewall.service` from main and from the branch and #6's walker read them — before each merge on
the Pis, after it on nixci, whose whole system was built and dry-activated on the box first: main
red on exactly the doors measured on the box, the branch green. On nixci and forgepi the list is also what
a container reaches on its host — the mesh's port and replies, #3's posture for msa2 — measured on
nixci from a container of the gate's image on docker0 ([[nixci-container-host-door-deny]]), and on
forgepi from its forge network and its bridge. The four Pis serve their
filter table raw in `pihealth/v1` (`filter_v4`, `filter_v6`, null when unread), for the check that
reads every box's list back — **still open**, with nixci's road to it (it serves no facts) and the
flake hosts' ([[host-lan-accept-list]] part 3). Break-glass with no LAN door, Daniel's calls of the
day: a Pi is repaired from its drive on another machine; nixci gets a console login for root
(ADR-0070 §7's amendment); msa2, nas and kopia get the same ([[flake-host-console]]).)*

*(Amended 2026-10-14 #8 — **root logs in at the flake hosts' consoles, and sshd refuses every
password.** #6 left msa2, nas and kopia no LAN door and a locked root, so a host whose mesh was
down had no shell path at all: the console offered only the boot menu, and rescue and emergency
mode dead-ended on the lock. They take nixci's shape (ADR-0070 §7's amendment), as session #8 of
[[lan-topology-rework]]: root logs in at the console with a password and nowhere else. Each host's
yescrypt hash is a sops file of its own (`secrets/hosts/<host>-console.yaml` — that host's key and
the admin set), rendered before users exist; the passphrases are Daniel's, **one per host**
(*"seperate ones"*). Users turn **immutable** (`users.mutableUsers = false`, *"ok"*), because only
then does a declared hash reach an account that already exists — while users are mutable,
nixpkgs' `update-users-groups.pl` keeps the shadow entry it finds, so root would have stayed
locked. Measured that day before the flip: each host's live users and groups equal the declared
ones and every shadow entry was locked, so the flip changes root's hash alone. sshd's
keyboard-interactive door, NixOS's default, closes beside the password one, as the five box repos
already had it. **kopia has no display output**, and its way in is a graphics card slotted in when
it is needed, not a serial console — Daniel: *"I have a GPU which i can plug into kopia if needed.
Not worth the effort for just a drill."* — and the keyboard test is waived on msa2 and nas too:
*"we wont test the login. I can always get in with physical and a boot usb - thats the "oh shit
everyhing is broken" break glass"*. So the logins are accepted untested; each host holds root's hash
and the console's getty, read back the day it landed. An eval assertion in
`modules/base.nix` reds the gate for a host that loses the way in (the console, immutable users,
root's hash from that secret) or opens a password door (password or keyboard-interactive auth, or
root's login by password). Task: [[flake-host-console]].)*

*(Amended 2026-10-14 #9 — **every box's LAN side is read back.** #6 and #7 left one posture on
eight boxes and nothing reading it back: a door opened by hand, by a runtime or by a box repo's
change would stand unseen, and from session #5 of [[lan-topology-rework]] the Pis and nixci share
a Wi-Fi whose barrier is this list. As that goal's session #3, msa2's `lan-accept-reporter` reads
every box's live filter table, both families, every five minutes, by the road only that box
offers — msa2 its own; nas a file beside its pool file on the tank msa2 mounts; kopia a file
beside its hubstats on :8731; the four Pis the `filter_v4`/`filter_v6` their pihealth facts
already carry, as hoststats fetched them; nixci a new read-only door on wt0:8733 (its repo's
`modules/lan-facts.nix`, granted to msa2 alone by `srv_acc_nixci_facts_tcp`) — and walks each with
the rule #6's gate holds the flake hosts' rendered firewalls to, moved into
`modules/base/lan_accept.py` so both read one copy. The walk learned what a live table can do and
a rendered one does not: a jump into `nixos-fw` that not every packet takes, a RETURN that hands a
packet back to INPUT, a refuse chain that no longer drops — each lets a LAN packet take INPUT's
ACCEPT policy — and it reds a line it cannot split or a target it does not know; every branch is
fired in its suite, and the eight live tables of the day read clean under it. The row
`hosts_lan-accept` is red on a door at once, by box and rule, and until a newer table shows it
gone; red on a box with no table younger than eleven minutes for nine minutes more, silent while
it is held; and never red for wallpi being dark, which it is by design — its last read stands. **Daniel, 2026-10-14:** a normal row,
so it holds the press's 6-gatus drain like every row (*"normal row is ok"*); wallpi alone exempt
from the unread red; nixci gets the door rather than a copy of the rule; and the read is INPUT's
only — a port a container publishes travels FORWARD and stays outside it, its task in the same
goal ([[lan-accept-docker-doors]]; *"as recommended - with the followup task in the same goal
however"*). **Landed 2026-10-14** as !1194 (`4412cf5b`) after nixci !50, the grant applied at
21:05:14Z, and the first look read all eight clean at 21:09:02Z. **Fired once on the estate:** an
accept on tcp/65000 put by hand at the head of `nixos-fw` on msa2, nas, kopia, buildpi and nixci
at 21:10:08Z was red at 21:14:06Z for the four whose tables had been written since, and for all
five at 21:19:17Z, each by box and rule; removed at 21:19:54Z, green at 21:24:32Z. nixci's door
stopped at 21:25:07Z was held twice and red as `unread-25m-nixci-fetch-failed` at 21:45:39Z —
25 minutes after its last table, by the rule above, where the proposal Daniel answered had said
ten — and green again at 21:50:44Z. Daniel kept the longer bound (*"we can keep the longer timings
thats fine"*): a dark box's own `hosts_<box>` row pages first. That red came 15 min 52 s after the
row's previous push, eight seconds inside the 16-minute heartbeat it had, so the heartbeat is 20
minutes. Task:
[[host-lan-accept-list]], part 3.)*

*(Amended 2026-10-16 #10 — **what a box forwards from the LAN is read back too.** #9 read INPUT
alone, and a port a container publishes never meets INPUT: docker rewrites the packet's
destination to the container and passes it through FORWARD, where docker's own chains accept it.
Measured that day as session #9 of [[lan-topology-rework]]: docker 29.8.1 runs on msa2, nixci and
forgepi, the three boxes that forward at all (IPv4 forwarding on there, off on the other five;
IPv6 forwarding off on all eight); no container published a port on any of them; and every box
already serves its whole filter table, docker's chains included, so no producer changed. The walk
in `modules/base/lan_accept.py` now also reads FORWARD for a packet that came in from the LAN — on
any interface but the mesh's, loopback and a container's own side, which is docker's bridges and a
NixOS container's cable by the names they are given, never a wildcard — and reds every accept
such a packet can meet except a reply (`--ctstate RELATED,ESTABLISHED`, to any interface), by box,
chain and rule: `<box> v4: DOCKER forwards from the LAN: -d 172.16.0.2/32 ! -i docker0 -o docker0
-p tcp --dport 80 -j ACCEPT` is a published port. Like INPUT's accepts, each is read wherever it
sits, so a drop placed before one does not hide it. **Not read: where such a packet ends.**
FORWARD's policy is ACCEPT on all eight boxes, and the three that forward hand on whatever no rule
claims — on msa2 that includes a new connection from the LAN to a lane-1 container's cable, which
`MANAMESH-VETH-FWD` opens only to the container's own traffic and its replies (read from the
rules, not fired; only a neighbour on VLAN 28, the router, could send one). **Daniel,
2026-10-16:** the explicit doors now (*"1. a)"*), and the fall-through its own task, next in the
goal and before a Pi routes to the power plugs (*"2. a)"*) — [[lan-forward-default-deny]].
**Landed 2026-10-16** as !1208 (`4abae8db`), msa2 at 17:17:12Z; its first look read all eight
clean. **Fired once on the estate:** a throwaway container publishing tcp/65001 on nixci at
17:24:49Z — docker wrote exactly the shape the suite holds, `-A DOCKER -d 172.16.0.2/32 ! -i
docker0 -o docker0 -p tcp -m tcp --dport 65001 -j ACCEPT`, beside its DNAT — was red by box, chain
and rule at 17:31:19Z, the first look to read a table nixci wrote after it; removed at 17:31:41Z,
green at 17:36:23Z. Task: [[lan-accept-docker-doors]].)*

*(Amended 2026-10-16 #11 — **what no rule allows, no box forwards: FORWARD's policy is DROP on all
eight, and the walk reads where a forwarded packet ends.** #10 read every accept a packet from the
LAN can meet on its way through a box and left where it ends: FORWARD's policy was ACCEPT on all
eight boxes, both families, so the three that forward — msa2, nixci and forgepi, IPv4 only —
handed on whatever no rule claimed; on msa2 that was a new connection from the LAN to a lane-1
container's cable. Measured as session #18 of [[lan-topology-rework]]: the policy's own counter
since each box's boot — msa2 10 IPv4 packets and 328 IPv6 ones in 3 d 21 h (its IPv6 forwarding is
off, so those were frames bridged between containers on docker's bridges, not identified), nixci
and forgepi 0 in 20 h of gate jobs and the forge, the other five 0 — so nothing that should cross
leaned on it; and an echo request buildpi sent from HouseWiFi through nixci and through
forgepi, by a /32 route, was forwarded and answered by each (18:46:52Z, each counter 0 → 1).
**The policy, on every box, in both families:** `ip46tables -P FORWARD DROP` in the firewall's
`extraCommands` — `modules/base.nix` for the flake hosts, each box repo's `configuration.nix` for
the five (nixci !53, forgepi !97, buildpi !42, watchpi !38, wallpi !50). NixOS's iptables
firewall never touches FORWARD or a policy itself (nixpkgs 26.05), and its start and reload both
run these lines, so a reload sets the drop again; nothing restores ACCEPT on a stop, so a box
fails closed. What should cross has an accept of its own: docker's chains for its bridges,
`MANAMESH-VETH-FWD` for the cables, NetBird's two wt0 lines for the mesh and for whatever a
routing peer carries. **Daniel, 2026-10-16:** every box (*"1. all boxes"*), the policy rather than
a refuse chain with a sampled log line (*"2. the more solid default then"*), and msa2's packets
not identified first (*"4. should be fine"*). Rejected: a `DOCKER-USER` rule refusing what enters
on a LAN interface — a list of interface names, the inventory this ADR's first lesson warns of,
gone whenever docker stops ([[container-fence-docker-stop]]), and blind to a box that forwards
without docker, #17's routing peer first; NixOS's `networking.firewall.filterForward`, which the
nftables firewall alone implements; and the three forwarders alone — no producer serves a box's
forwarding switch, so the walk cannot tell who forwards, and a box that starts to forward starts
from the refusal. **The walk** (`modules/base/lan_accept.py`) reads FORWARD's policy and follows a
packet from the LAN through FORWARD the way #9 follows INPUT, skipping what only the mesh,
loopback or a container's own side can send: a box where one can reach the chain's end under an
ACCEPT policy is red by family — `<box> v4: a packet from the LAN can reach the end of FORWARD and
take its ACCEPT policy — the box hands on what no rule allows` — in the gate for the flake hosts'
rendered firewalls and on `hosts_lan-accept` for all eight live. The reporter's "cannot see" line
loses where a forwarded packet ends. **Fired before it landed:** the branch's walk read all
eight live tables red on FORWARD's end alone, both families (18:50Z); this change's first
pipeline, the walk without the hosts' policy line (!1210, pipeline 3648), red
`host-lan-accept-test` for msa2, nas and kopia the same way and on nothing else; buildpi's echo
request through nixci and through forgepi, forwarded and answered before, was refused after
each box's landing (18:54:21Z, 19:01:20Z), its counter moving under DROP; and a docker restart
on nixci (18:54:33Z) left the policy and its fence in place. **Landed 2026-10-16** as !1210
(`472d836c`), msa2 at 19:40:21Z. **Fired on the estate by the landing itself:** msa2's reporter, on
the new walk before nas and kopia had switched, read their old tables and was red at 19:41:17Z for
exactly those two, v4 and v6, on FORWARD's end; green at 19:44:06Z, its first look after both had
switched. Task: [[lan-forward-default-deny]].)*

*(Amended 2026-10-23 #12 — **two local paths for obsidianai's agent box (ADR-0095 §5).** The vault
assistant's agent runs each run in a small VM with no network card (`app/obsidianai-box`,
`hosts/msa2/obsidianai-box.nix`). It is reached, and reaches out, by two paths on msa2 that no NetBird
policy can carry, because neither end has a mesh identity — recorded here as the CI street and the
`/tank` lane are. **The box's socket:** a unix socket systemd owns, `/run/obsidianai-box-socket/box.sock`,
its folder bound read-only into the obsidianai container and into nothing else, admitting root and the
group `obsidianai-box-client`, which inside the container is the worker unit's alone — the shape of
the hub's imagegen-control socket (ADR-0067's amendment of 2026-09-27). **The box's relays to its
doors:** host processes on msa2, run as the box's uid 2100 for one run's life, from the box's vsock to
squid at `172.30.0.2:3128` (a chat room's box alone) and to the gateway at `172.30.1.2:8081`. They leave
msa2's host on OUTPUT, and their answers come back as the replies `MANAMESH-HOST` lets in (#3), so no
chain changes; what holds them to those two addresses is the run's own unit — systemd's
`IPAddressDeny=any` with the two doors allowed, on the run's cgroup, every process of the box inside it.
Nothing else reaches either door (ADR-0095 §4; [[obsidianai-way-out-declared]]). Task:
[[obsidianai-box-declared]].)*

*(Amended 2026-11-14 #13 — **reverse-path filtering stays strict, on every box and in every
container.** A box's firewall drops a packet whose source it would not route back out of the
interface the packet came in on — a forged source, from the LAN, the mesh or a container's own cable.
NixOS 26.05 filters that way by default; 26.11 makes `networking.firewall.checkReversePath = "loose"`
the default (its release notes), which takes any source the box can route at all. Measured against
26.11's parent, the flake's `nixpkgs-unstable` pin: msa2, nas, kopia and eleven of the twelve lane-1
containers would have gone from strict to loose — the twelfth, the exit container, already is — with
nothing in the repos changed. Daniel: *"keep strict. yes it should go into estate lib"*. **The rule:** estate-lib's
`reverse-path.nix` holds the box's firewall and the firewall of every NixOS container it declares to
`"strict"`, a plain value, so a box or a container that needs loose says `lib.mkForce "loose"` where a
review sees it — the exit container does (`app/exit/egress.nix` §5; its gate check still asserts
loose). NixOS's netbird module sets loose itself when its routing features are on; a box that turns
them on fails its evaluation on the conflict until it says which it wants. **On 26.05 it changes no
system:** both releases write the same rule for "strict" as for 26.05's `true`, and msa2's, nas's and
kopia's toplevels evaluate to the same derivations with and without it. Its test reads the value and
the rule the firewall's start script writes on a fixture box and its container, both releases, and was
watched failing with the module set to loose. The box repos take it with their pin of estate-lib.
Task: [[release-2611-upgrade]].)*

*(Amended 2026-12-02 #14 — **a third local path for obsidianai: msa2's room-delete socket.** The vault
assistant's bot ends a workspace by having its Matrix room deleted, and Synapse's admin API answers on
its pod's loopback alone (ADR-0029), so no NetBird policy can carry the call — the API is not on the
mesh, and stays off it. **The room-delete socket:** a unix socket systemd owns,
`/run/matrix-room-delete-socket/room-delete.sock`, its folder bound read-only into the obsidianai
container and into nothing else, admitting root and the group `matrix-room-delete-client` (2102),
which inside the container is the api unit's alone — the agent box's shape (#12). Each connection
starts a root handler on msa2 with no capability, no address and no writable path but its own token's
folder, which deletes the rooms it is handed inside Synapse's pod through `docker exec` as `@svc-admin`
— only a room `@obsidianai` made that is neither a Space nor a room with an alias. The gate holds the
path's two ends together: the socket msa2 listens on is the one the api unit is handed, its folder is
bound read-only by obsidianai's container alone, and its group is the api unit's alone, by the same
number on both sides (`checks.matrix-room-delete`). ADR-0030's amendment of the day; task:
[[obsidianai-room-delete-refused]].)*
