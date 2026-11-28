# 4. All-mesh connectivity: host vs. sidecar planes, per-box subnets, pinned UDP 51820, microseg sequencing

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

The three hosts (msa2, nas, kopia) interconnect for storage (NAS NFS, data-heavy) and backups (kopia). That traffic is carried over the NetBird overlay rather than the bare LAN, for a uniform encrypted access model. Each box sits in its **own subnet**, with the router enforcing inter-subnet ACLs; the router supports **single-port rules only**. The home LAN runs **microsegmentation** (default-deny between subnets).

## Decision

- **Two planes.** Each host runs a **host-level NetBird agent** for infrastructure traffic — NFS, backups, admin SSH — over the overlay. Separately, msa2 runs **one sidecar agent per service** (ADR-0003) for friend-facing traffic. NFS is mounted by the msa2 *host* (host plane) and bind-mounted into pods as plain volumes; pods never mount the NAS over the mesh themselves.
- **Direct P2P pinned to one port.** NetBird host/host direct connections ride the fixed WireGuard port, so **pin it to UDP 51820** on every peer (`NB_WIREGUARD_PORT` / `WgPort`) and allow exactly **UDP 51820, bidirectional, between the storage subnets** on the router. Each box being the sole peer in its subnet avoids the same-port-behind-one-NAT collision that forces relays.
- **Outbound to NetBird cloud:** single-port rules — TCP 443 (management/signal/relay) and UDP 3478 (STUN), optionally UDP 80/443/5555 for traversal. **No inbound WAN ports** (NetBird hole-punches).
- **Sequencing:** bring the three boxes onto the mesh with microseg **off**, then enable microseg, then **verify** P2P is still Direct.

## Consequences

- Storage protocols (NFS/SMB/kopia/SSH) **never appear on the wire** between subnets — only WireGuard does. The underlay ACL is a single UDP port; the overlay (NetBird policy) governs who-talks-to-what.
- Overlay and underlay form complementary defense-in-depth.
- Only the nas–msa2–kopia triangle uses direct P2P (LAN speed); friends are relayed by design (acceptable — internet-bound anyway).
- Storage I/O traverses WireGuard on the NAS CPU. The NAS sustains 1G line rate, and kernel WireGuard (ChaCha20, no AES-NI needed) is expected to hold near gigabit — **to be confirmed by benchmark**. Tuning: NFSv4.2/TCP, `nconnect`, kernel WG; **no krb5p** (redundant atop WireGuard).

## Verification (run after enabling microseg)

Force re-negotiation first, so a stale stateful-firewall conntrack entry doesn't mask a broken rule:

1. `sudo netbird down && sudo netbird up` on each box.
2. `netbird status -d` → for each peer: **Direct**, endpoint `<peer-ip>:51820` (not Relayed). Cross-check `sudo wg show`.
3. `iperf3` across the link → near line rate (proves both "went direct" and "NAS CPU keeps up").

Repeat for msa2↔nas and msa2↔kopia. Relayed-after-re-handshake ⇒ the 51820 rule isn't effective both ways, or the port isn't actually pinned.

## Alternatives considered

- **Storage over the bare LAN** — faster (no crypto) but a separate unencrypted trust domain and a second access model. Rejected for a uniform encrypted overlay.
- **Open the ephemeral range (49152–65535)** — NetBird's catch-all for *unpinned* ports; impossible here (router does single ports) and unnecessary once 51820 is pinned.
- **One VLAN for the triangle** (no inter-box rules) — simpler, but rejected: each box gets its own subnet for isolation.

## Amendments

*(Amended 2026-10-15 #1 — **the direct lane is the estate's, not the triangle's.** Daniel,
2026-10-14, reversing his 2026-08-03 *"no P2P besides the trio"*: every network that holds
estate compute carries the mesh's port to every other, so any two estate boxes can pair
directly over the LAN, not only msa2, nas and kopia — the Pis included, which until now
relayed through Frankfurt. Networks are numbered by how a device attaches: **1x** behind the
router's own ports, **2x** on a switch port, **3x** on Wi-Fi; the estate's are 22 (the admin
port), 25 nas, 26, 27 kopia, 28 msa2 and **36 HouseWiFi**, the Pis' own Wi-Fi, which is
not a guest network and gives every box a key of its own bound to its MAC (PPSK). Two premises
above were never the gear's and are corrected here: the udp/51820 allow is a **switch** rule —
an IP-and-port group, `Tailscale Port for Switch VLANs` — not a router rule; and "each box the
sole peer in its subnet" no longer holds on 36, where several Pis share one subnet, which costs
nothing on the LAN (nothing NATs between 36 and the other estate networks, so host candidates
pair directly) and changes nothing for peers outside the house. What makes a shared segment
safe is not the segment: every box accepts nothing from the LAN but the mesh's port
(ADR-0068 #6 and #7, read back by #9), WireGuard answers no stranger, and a box's Wi-Fi key is
revoked alone. Every other pair of networks stays denied in both directions; a network born
in this rework is denied every private address but its own — the management LAN included —
through an IP group of its own (`Not 31`, `Not 36`), because a switch rule names at most ten
destination networks and the estate has nineteen. 36 joined the direct lane in the place of
21, a number with no network behind it, because the group holds eight entries. The rest of
the management LAN closes in session #6 of [[lan-topology-rework]] and is recorded here then.
The network's intended shape — networks, rules, ports, Wi-Fi — is
[`control/lan/README.md`](../../control/lan/README.md). Verified 2026-10-15 from NixMain on 36
with its own key: DHCP and the internet through 36; the controller, the router, the switch
and the access point filtered, the router's leg on 28 and the triangle's SSH as well; and
msa2, nas and kopia direct within five seconds, `192.168.36.2:51820` to each box's own
address. Each Pi proves it again as it moves (session #5). Task: [[lan-gear-additive]].)*

*(Amended 2026-10-16 #2 — **the power plugs join 36.** Daniel, 2026-10-16 (*"36 it is."*): the
two Shelly plugs that power the estate's boxes and its network gear leave the smart-home
network's shared key for HouseWiFi, each on a key of its own bound to its MAC, so a
stranger is turned away at the join instead of only being heard about. They are 36's first
members that run no estate firewall, so #1's premise — every box on the shared segment
accepts nothing from the LAN but the mesh's port — does not cover them: each answers its own
web API behind its password, and anything on 36 can reach that API. What still holds: nothing
outside 36 reaches them, a key is revoked alone, and nixci's job containers — the one thing on
36 that runs other people's code — reach no private address, because since nixci's `4f32e15`
every network docker makes there comes from the fence's own source range, as on msa2 and
forgepi. Verified 2026-10-16: both plugs on 36 at their reserved addresses, answering buildpi
and refusing it without the password. The plugs: `control/lan/README.md`. Task:
[[lan-power-plugs]].)*

*(Amended 2026-10-16 #3 — **the management LAN answers the admin port alone.** Session #6 of
[[lan-topology-rework]]: the router, the controller, the switch and the access point
(`192.168.0.0/24`) no longer answer any network but 22, the admin port, and TempM, the
management Wi-Fi that is that network itself. Four switch rules do it, first match wins: two
permits that leave msa2's `omada-stats` exactly what it reads — 28 → `192.168.0.1` udp/161
(SNMP) and 28 → `192.168.0.2` tcp/443 (the Open API) — then `Mgmt closed`, every private
source but 22 and the management LAN (the IP group `Not 22`) → the management LAN, and
`Switch legs closed`, TCP from 25–28, 30 and 35 to the switch's own address on each of them
(`.2`, left from its configuration before the controller), which served its login page and SSH.
The switch keeps no state, so the estate boxes' WireGuard replies to NixMain on TempM drop as
well: NixMain pairs relayed until TempM goes (Daniel: *"accept"*). Not closed: the router's own
address on each network, which still answers SSH and its login page (Daniel: *"b"*) — the
switch is full (a rule matching ports past its budget is refused with `-33620`, more entries
with `-33611`), and the router's own rule toward its "management page" dropped ping and DNS to
the router as well, on every network, until it was removed (22:43:25–22:46:55Z). SSH goes with
device SSH in #7; the rest is [[wired-gateway-only]]'s. Verified 2026-10-16 by the sweep — from
nas, watchpi's wire, kopia, msa2, buildpi, and watchpi's Wi-Fi on 31 and on the guest network:
the management LAN filtered, the switch's legs filtered, DNS and the internet answering;
`omada-stats` reading both; and from nixsurfer on port 2 the controller (Daniel). The rules:
`control/lan/README.md`. Task: [[lan-mgmt-close]].)*

*(Amended 2026-10-17 #4 — **the router answers the networks as their gateway alone, over
IPv4.** Session #20 of [[lan-topology-rework]]: from every network but 22 and the management
LAN, the router's own address answers DHCP, DNS over UDP, ping and the way out, and drops every
TCP port — its SSH, its login page and DNS over TCP among them. Why a door and not a password:
the router's own logins take the site's device account, one password for the router, the
switch and the access point, with no second factor the controller shows, and the realistic
attack needs no password — TP-Link's 2025 advisory for this model, the ER7412-M2,
names commands run without a login through its web management (CVE-2025-6542) and hidden root
logins in its SSH (CVE-2025-7851), found as variants of an earlier partial fix; the router runs
a build past the fixed one. One rule does it, the router's own: `Router TCP closed`, TCP from
`Not 22` to the rule editor's "Gateway Management" destination, so the router's own ports and
every network added later are covered, and the full switch spends none of its last room. Daniel had
first chosen a switch rule (*"3. lets go with the switch rule"*), because the router's own rule
with all protocols had dropped ping and DNS (#3); limited to TCP, it was proven on 27 alone
(*"lets try B first."*) and then shipped (*"Good lets ship B."*). The switch rule was not built,
and 23's and 24's rule pairs stay. **Not closed: IPv6.** IPv6 is off for every network, yet the
router keeps a link-local address on each and answers SSH and its login page there on every
network but the guest one, whose isolation filters it, and no rule in controller 6.2.14.11
matches IPv6 — Daniel: *"Make sure to take note of the ipv6 gap
that leaves, but right now thats most likely the best we can do."* ([[lan-router-ipv6-doors]]).
SSH goes with device SSH in #7, on both families. The router's UPnP was found off. Verified
2026-10-17 by the sweep — from nas, watchpi's wire, kopia, msa2, buildpi and watchpi's Wi-Fi on
31: the router's own address answering ping, DNS over UDP and the internet and filtering every
TCP port; on the guest network all of it filtered but DNS and the internet, as before; no Gatus
probe failing and none of msa2's direct paths reconnecting; `omada-stats` reading both doors;
from NixMain on TempM the router and the controller; and from nixsurfer on port 2 both (Daniel:
*"yes i can reach both."*). The rule:
`control/lan/README.md`. Task: [[wired-gateway-only]].)*

*(Amended 2026-10-18 #5 — **the smart-home network gives each device a key of its own.** Session
#23 of [[lan-topology-rework]]: SmartWiFi (31) leaves the old TP-Link extender's one shared
key — which whoever once held it could join with, and reach the printers — for PPSK, one key per
device bound to its MAC, as HouseWiFi has (#1): the Bambu A1, the Bambu H2D, the HP and
probepi. A leaked key now joins no other device, and 31's members are the profile's list, which
[[lan-stranger-alert]] can read. ADR-0093 #3's key of probepi's own is this. Daniel took the move
step by step (*"L1 step by step"*) and, after a first switch locked 31's devices out for ten
minutes and was undone, its revised order (*"revised plan ok"*): this access point offers a MAC
bound to an entry that entry's key alone, so the printers were bound and re-keyed at their
screens while probepi crossed on temporary entries bound to no MAC, and every write to a live
profile drops its devices for a few seconds — the rules of the move are `control/lan/README.md`,
"Changing it". Verified 2026-10-18: each device joined on its own key — probepi's trial boot on
its first try, the printers re-keyed at their screens — and the extender's key, its last entry
gone, joins nothing: watchpi's radio, holding it and then the A1's key, could not even associate.
Task: [[lan-iot-wifi-keys]].)*
*(Amended 2026-10-18 #6 — **a stranger on 36 or 31 is heard about.** Session #15 of
[[lan-topology-rework]]: Daniel hears on ntfy (`manamesh-alerts`, a page) when a device that does
not belong there is on HouseWiFi (36) or the smart-home network 31 — its Wi-Fi and the Hue's
switch port alike — or a member of one is seen on the other; never through a Gatus row, so the
network gear gains no say over updates. Who belongs is `control/lan/members.nix`, checked at
build. msa2 asks the controller once an hour (Daniel: *"+1h it is"*), through `omada-stats`' Open
API app at its Viewer role, which stands, and reads two lists: who is connected now, and the
known clients, which keep each device's last network after it has left — so a visit between two
checks is still paged, and the hour sets only how late (*"i will most likely not see it at all
until hours later"*). The controller's trouble never fails the check: three checks in a row that
cannot read it make one note, reading again another; a fault in the check's own code fails its
unit (*"as recommended"*). Not seen: a device of ours with one MAC on every network that visits
and joins another network between two checks, a visit while the controller is off, a stopped
timer — `docs/runbook-omada-stats.md`, "The stranger check". Verified 2026-10-18: on 31 the first
check paged the record of probepi's wire, a visit made before any check ran; on 36 a device on a
temporary key under a random MAC was paged while it was on and given its quiet line once it had
gone; a wrong pin drew the note and the right pin its recovery — each read back from ntfy. Task:
[[lan-stranger-alert]].)*

*(Amended 2026-10-23 #7 — **the gear's doors are watched from the boxes.** Session #21 of
[[lan-topology-rework]] (Daniel: *"1-3 as recommended; 4. ok"*). Since #3 and #4 the gear's own
doors answer the admin port alone, and nothing on the gear says when one opens again — a rule lost
to a restored backup, a firmware update, a slip. So a box on each network the estate has a box on —
nas on 25, watchpi's wire on 26, kopia on 27, msa2 on 28, probepi on 31, buildpi on 36 — looks at
them every 30 min from there: the management LAN's four addresses, the router's and the switch's own
address on its network, both their IPv6 link-locals and the router's SNMP; and msa2 looks at every
address the router holds on its internet side — the PPPoE address and the DSL VLAN's own, both global
— learned from the router's own SNMP at each check, never from an echo service (Daniel, 2026-10-22),
and named by its interface, never by the address. A box writes what answered and no verdict; msa2 holds every look to
`control/lan/doors.nix` once an hour — every door closed but the ones that file names, each with
why — and pages Daniel on ntfy (`manamesh-alerts`) when a door answers that the file does not name,
says once when a named one stops answering, and notes a lookout it could not read three checks in a
row; never a Gatus row, so the gear gains no say over updates (#6's rule). A look counts only when
its box reached the router at all — its own address and its link-local answer ping — so a box that
lost its link reads unread, never "all closed". Named as answering: msa2's two reads (#3), the switch's
ping on its own addresses, the router's login page over IPv6 (#4's gap, [[lan-router-ipv6-doors]]),
and the router's SNMP agent, which answers an SNMPv3 request without credentials on its own address
on every network — measured from all six on 2026-10-23, `Router TCP closed` matching TCP alone — and
is guarded by its passphrase only; whether to close it to all but msa2's read is a question for #7
([[lan-rework-finish]]). Not named, so paged while it answers: the router's SSH on its link-local,
open while device SSH is on, until #7. The watch cannot see a door that opens and shuts between two
looks, a network no lookout sits on (22, the management LAN, the guest network, the router's sealed
free ports), or a door of a kind no look asks. Verified 2026-10-23: every lookout's look came in by
its road — the Pis' inside their facts through hoststats' cache, nas's on the tank, kopia's from its
server, msa2's own — and the first check paged the one door that answers and the record keeps closed,
the router's SSH on its link-local from 25, 26, 27, 28, 31 and 36, read back from ntfy; it also found
the router holding two global addresses, so each is looked at by its interface; the unread note and
its recovery fired by the runbook's drill and were read back from ntfy. The quiet line fires live when
device SSH goes off in #7. The record: `control/lan/doors.nix`; how it runs:
`docs/runbook-omada-stats.md`, "The doors watch". Task: [[lan-gear-doors-watch]].)*

*(Amended 2026-10-29 #8 — **the power plugs are reached from Daniel's two desks, through buildpi.**
Session #17 of [[lan-topology-rework]]. #2 put the plugs on 36, where nothing outside 36 reached
them; now NixMain and nixsurfer open both plugs' pages from wherever they are, and nothing else on 36
is reached. The NetBird network `plugs` routes each plug's reserved address alone — `192.168.36.20/32`
(plug-gear) and `.21/32` (plug-estate) — through buildpi, a box on 36 behind neither plug, with
masquerade, so a plug sees buildpi's address; one policy, `acc_plugs_tcp`, opens tcp/80 to
`acc_plugs` under the `acc_baseline` floor — the printers' mold (ADR-0093's amendment, ADR-0013's
`res_` class). buildpi forwards in both families with FORWARD's policy DROP (ADR-0068 #11): from the
LAN side it hands on replies alone, from the mesh only what NetBird's filter accepts. **Daniel,
2026-10-29:** buildpi alone (*"1. buildpi, no second router"*); the two desks, not his phone (*"2.
nixmain and nixsurfer - no phone (pixel6)"*); both plugs on both (*"3. a"*), though plug-gear's page
can switch off the network that carries it, after which only its button or its own timer brings it
back; port 80 alone (*"4. ok port 80"*); and **no failure signal of its own** (*"5. no alert as
recommended."*): a dead route shows when it is used, buildpi's own rows watch the box, and a row on
the plugs would give them the say over updates that #6 keeps from the gear. While buildpi is dark the
pages are too; the way in is then a tunnel through another box on 36 (`control/lan`, "The power
plugs"). Rejected: a second router — a second box that forwards, for pages used rarely; a proxy on a
box — a service where the platform already routes. Verified 2026-10-29: buildpi's forwarding landed
first (buildpi !52), and before the route existed NetBird's forward filter already dropped whatever
came from wt0 ungranted; the network's apply created its eight objects and changed nothing else, read
by a whole-object diff; from NixMain and nixsurfer only the two plugs ride `wt0` — NixMain's WireGuard
peer for buildpi carries no other address on 36 — both pages answered, and port 81, which the plugs
refuse at once from 36, was dropped at buildpi; msa2 holds no route to them; one echo request wallpi
sent from 36 through buildpi toward the mesh was dropped by FORWARD's policy, while its IPv6 twin never
left wallpi — neighbour discovery between two Wi-Fi clients on 36 failed — so that branch is unfired;
Daniel opened both pages and signed in from both desks. The network: `netbird/networks.tf`; the plugs:
`control/lan/README.md`. Task: [[lan-power-plugs]].)*

*(Amended 2026-11-12 #9 — **wallbee routes the power plugs and looks at the gear from 36, in buildpi's
place.** Session #7 of [[pi-consolidation]]. #8's route and #7's look from 36 were buildpi's, and
buildpi retires once no Pi needs it. Both move to wallbee, the Beelink that drives the wall and carries
the watch-tower, which stands on 36: the `plugs` network keeps one router — wallbee, on the same router
object — and its two resources, its masquerade and `acc_plugs_tcp` as they were; 36's lookout in
`control/lan/doors.nix` is wallbee, whose look msa2 reads from its facts server beside its filter table.
wallbee forwards in both families with FORWARD's policy DROP, as buildpi did (ADR-0068 #11). **Daniel,
2026-11-12:** wallbee, not route36pi, the reaper's old board planned for the job (*"1. B - wallbee is not
on a plug"*, *"2. not on a plug"*), on the agent's proposal: the board had been chosen so the plugs could
move before the Beelinks arrived, and they have; a box already on 36 does the job, so no Pi joins the
estate for it; and the router of the plugs must stand on 36 behind neither plug, which wallbee does. Not
taken, the agent's weighing: route36pi as planned — a single-purpose router, more isolated, for one more
box to keep updated; forgebee — the forge and the mesh's applier, whose loss blocks every fix; nixci —
on no plug too, but the estate's CI box. While wallbee is dark the pages are too; the way in is a tunnel
through another box on 36 (`control/lan`, "The power plugs"). Verified 2026-11-12: wallbee's forwarding
landed first (wallbee !16), and before the route NetBird's forward filter there already dropped whatever
came from wt0 ungranted; the apply wrote the router's peer and the network's description and nothing
else, read by a whole-object diff; from NixMain both pages answered through wallbee, whose filter accepts
tcp/80 from the two desks alone, and port 81 was dropped there; msa2 holds no route to the plugs, the
Gatus pod's packets to them died at the fence, and one echo nixci sent from 36 through wallbee toward the
mesh was dropped by FORWARD's policy; msa2's doors watch reads 36 from wallbee. The network:
`netbird/networks.tf`; the plugs: `control/lan/README.md`; the box: wallbee's README. Task:
[[plugs-on-wallbee]].)*

*(Amended 2026-11-24 #10 — **the boxes on 36 keep to the access point's 5 GHz radio, with NetworkManager's
own fallback to 2.4 GHz and a way back.** Session #18 of [[ongoing-fixes]]. 36 is one network on both of
the access point's radios, and a dual-band client picks between them by signal. On the evening of
2026-11-24 forgebee sat on the 2.4 GHz radio for four hours and lost its internet paths a minute or two
at a time, and the forge — whose mesh paths are all relayed (ADR-0068) — dropped off the mesh with each,
while the boxes on 5 GHz kept theirs ([[forge-sidecar-mesh-drops]]). nixci, forgebee and wallbee now run
estate-lib's `wifi.nix`: two profiles of 36 — 5 GHz alone, preferred, given up after two failed joins,
and 2.4 GHz alone, below it, tried forever — so NetworkManager falls back by itself whenever no 5 GHz
radio is in sight, and `wifi-5ghz`, every 15 minutes, brings a box it finds on 2.4 GHz back to 5 GHz
when that radio is in sight; finding a box so twice in a row with no way back, it fails, and the box's
host row turns red. **Daniel, 2026-11-24:** the box held to 5 GHz, of that, a cable to switch port 6 and
band steering on the access point (*"1A"*); the same for wallbee and nixci, wallbee first (*"2 its the
same fix, land it for wallbee and nixci also. Wallbee is the ideal canary for this so start there."*);
then *"should the switch fail we require a fallback so the box doesnt strand without net"*, and of the
three shapes the agent laid out — NetworkManager's fallback and a way back in estate-lib, the fallback
alone, band steering instead — *"option 1 in full tonight."* Not taken, the agent's weighing: a lock
alone, which strands a box whenever the 5 GHz radio is gone — at every restart of the access point, whose
5 GHz radio waits out a radar check on its channel; the fallback alone, which the first such restart
would undo, since NetworkManager never leaves a working connection for a better one; band steering, a
nudge the controller gives every dual-band device and the repo would not hold; a cable, which wallbee's
wall cannot take. Verified 2026-11-24: on simulated radios (estate-lib's `vmTests.wifi`), the 5 GHz
radio's loss fallen back from within 20 s, its return not taken by NetworkManager for 60 s, and the way
back; the same test without the 2.4 GHz profile left the box on no network for 420 s; on wallbee, its
2.4 GHz profile brought up by hand and `wifi-5ghz` bringing it back in 10 s; on all three, the 5 GHz
limit read from the running connection after one reconnect each, the forge dark for one probe during
forgebee's. The module: estate-lib's README; the radios: `control/lan/README.md`. Task:
[[wifi-5ghz-fallback]].)*

*(Amended 2026-11-28 #11 — **the Hue bridge alone on network 23, which reaches nothing local; 23 leaves
the direct lane.** Session #27 of [[lan-topology-rework]]. Daniel, 2026-11-21: *"the hue should now have
just the minimum reach it needs locally - which should be none. Everything is controlled to the internet
and an infected/rogue bridge cannot go into the local net."* The bridge takes its firmware online and its
app answers through Philips' cloud, so it keeps the internet; it was to move alone onto 35 (*"T2 yes sounds
good."*). Read before it moved, from a laptop on its switch port: on 35, nothing of the estate answered,
but every guest on 30 received what the laptop sent — pings, TCP and UDP, read on a guest — while the
access point dropped the guests' replies, and the router's 30 and 1x addresses and the switch's own
`.30.2` answered: no switch or router rule names 35 and 30 against each other, and the access point's
guest isolation filters only what a guest sends. On 31 the bridge had reached no guest at all. Of the
agent's three options — 23 taken off the direct lane, 35 with a router rule pair against 30, 35 as it was
— Daniel took the first (*"1. as recommended"*). 23 sits in every switch pair: denied to and from 22,
24–28, 30 and 35 by name, 31 and 36 by their `Not N` groups, the management LAN by `Mgmt closed` and the
1x family on the switch and the router; its one opening was the direct lane's udp/51820 group, which it
left — an edit that freed entries on the full switch. Sweeping 23 found the switch holding an address of
its own there too, `.23.2`, its login page and SSH open; the agent's fix, one more switch rule denying TCP
from 23 to that address alone (*"1. ok lets try it"*), went in as `Switch leg 23 closed`; the switch's
leftover addresses themselves are [[switch-own-legs]]. Not taken: 35 with a router rule pair — the
router's room unread, every router-rule change resets connections through it, and the switch's own
addresses on 35 and 30 would stay; 35 as it was — worse for the guests than 31. **What the bridge reaches
from 23:** the router's `.23.1` for DHCP, DNS, ping and its SNMP agent, the router's login page over its
IPv6 link-local (#4's gap, and its SSH while device SSH is on), and the switch's `.23.2` on ping and SNMP;
nothing else, and nothing reaches it. **The stranger check does not watch 23** (Daniel's *"6. a"*, and *"no 23 should not be watched by
the stranger check. (because its wired only)"*): a
device plugged into port 4 in the bridge's place was paged as a stranger on 31 (#6) and now lands on 23,
where nothing local answers, unpaged — the signal #6 gave for that port is gone, said plainly. 31 is
SmartWiFi's Wi-Fi alone, its devices each on a key bound to their MAC (#5). 23 has no lookout of
#7's, the bridge running none. Verified 2026-11-28 from nixsurfer on port 4: the gear's doors from 35 and
from 23 as #4 and #7 record them for every network; on 35 a guest on 30 (NixMain on GuestWiFi) captured
every packet sent and its replies never arrived, on 23 it captured none; msa2 captured 37 packets from 23
on udp/51820 before the group edit and none after, its own direct paths unchanged; the switch's `.23.2`
open on 22, 80 and 443 before its rule and filtered after. Both port moves and the three switch writes
went through the controller's web API on the temporary account, each read back. Then the bridge on port 4:
DHCP's `192.168.23.4`, Philips' lookup naming that address once it checked in, and the app switching the
lights (Daniel). The route's removal landed as manamesh !1940 (ADR-0093 #11). The network's state:
`control/lan/README.md`. Task: [[hue-internet-only]].)*
