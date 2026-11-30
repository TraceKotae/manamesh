# control/lan — the home network the estate's boxes sit on

The house's network is TP-Link Omada gear: a router, a controller that manages the rest, one
switch and one Wi-Fi access point. It is the one part of the estate not built from this
repository — its settings live in the controller, behind a sealed password — so this page is
where its intended shape is written down: which networks exist, who may reach whom, and how
it is changed. The estate does not trust it with anything but carrying WireGuard: every box
accepts nothing from the LAN except the mesh's own port (ADR-0068 #6, #7) and forwards nothing
no rule allows — FORWARD's policy is DROP on every box (#11) — read back by #9–#11.

The decisions are [ADR-0004](../../docs/adr/0004-all-mesh-connectivity.md) (the direct lane
between estate boxes, amendment #1 of 2026-10-15; the management LAN's close, #3 of 2026-10-16) and
[ADR-0068](../../docs/adr/0068-container-lan-default-deny.md) (what a box itself accepts). The
models, firmware and the stats msa2 reads from the gear are
[`docs/runbook-omada-stats.md`](../../docs/runbook-omada-stats.md).

## The internet line

DSL, through a DrayTek modem in modem mode, on the wall opposite the estate's and on no battery: the
router itself dials PPPoE on VLAN 7 and holds the public IPv4, and its WAN port is `eth0` (Daniel,
2026-11-07 and 2026-11-26; which of the router's interfaces holds what:
[`docs/runbook-omada-stats.md`](../../docs/runbook-omada-stats.md), «The WAN interface»). What the
line carries is what msa2's speed test measures each morning (`hosts/msa2/speedtest.nix`). The
fibre's termination point, a METZ CONNECT box, is already in the estate's room; the move onto
NetCom BW's fibre is [[fibre-line]].

## Networks

A network's number says how a device attaches, and so which rules hold it: **1x** behind the
router's own ports, **2x** on a switch port, **3x** on Wi-Fi. Each network is its own
`192.168.<n>.0/24`, the router its `.1`, DHCP from the router.

| VLAN | name | attach | who is on it | may reach |
|---|---|---|---|---|
| 1 | management | router, switch port 3 | router `.1`, controller `.2`, switch `.3`, AP `.4` — each address held by a DHCP reservation, through a cold start of all four too (2026-10-16) | answers 22 and TempM alone since 2026-10-16 — and msa2 on the router's SNMP and the controller's HTTPS |
| 22 | admin | switch port 2 | nixsurfer, Daniel's seat | internet; estate networks on the mesh's port; the management LAN |
| 25, 27, 28 | nas, kopia, msa2 | switch ports 5, 7, 8 | one box each | internet; estate networks on the mesh's port; 28 also `192.168.0.1` udp/161 and `192.168.0.2` tcp/443 (`omada-stats`) |
| 26 | watchpi | switch port 6 | no device since watchpi retired (2026-11-13; its wire `.3` from 2026-10-16) — kept, unused (Daniel, 2026-11-07: *"the 26 just becomes unused then"*) | as 25 |
| 36 | HouseWiFi | Wi-Fi | nixci `.4` since 2026-10-15; the power plugs `plug-gear` `.20` and `plug-estate` `.21` since 2026-10-16 (reserved — [The power plugs](#the-power-plugs)); forgebee `.8` and wallbee `.9` since 2026-11-09 (DHCP). buildpi `.2`, forgepi `.3`, watchpi's standby Wi-Fi `.5`, wallpi `.7` and route36pi, which never joined, held keys here until their boxes retired: the five left the controller's `HouseWiFi` PPSK profile in one save, by Daniel on its page, on 2026-11-13 ([[pi-consolidation]] #8) | as 25; never the management LAN |
| 31 | SmartWiFi | Wi-Fi | the Bambu A1, the Bambu H2D and the HP since 2026-10-16 — the A1 `.3`, the H2D `.5` and the HP `.7` reserved since 2026-10-17 ([The printers](#the-printers)); probepi, the printers' Pi and the only estate box here, since 2026-10-17 (DHCP; ADR-0093). The Hue bridge was here on switch port 4 from 2026-10-15 until 2026-11-28 | internet only — no other network, never the management LAN |
| 30 | GuestWiFi | Wi-Fi | guests — Daniel's and Robin's phones and PCs, Robin's iPad — the Ecovacs vacuum and the GL.iNet travel router, whose own Wi-Fi, BenchWiFi, is the bench network: a rescue card or installer stick joins it, and a station on it reaches them (`box-offboarding.md` §8; its cable was wallpi's fallback until 2026-10-24) | internet only (a guest network) — but not shut to 35 (below) |
| 35 | SpareWiFi | none | nothing — its SSID was deleted on 2026-10-16, the network kept unused (Daniel) | internet, and 30 one way: no rule names 35 and 30 against each other, so a device on a cable in 35 reaches every guest on 30, whose replies the access point drops — measured 2026-11-28 ([[hue-internet-only]]); not for a device that must reach nothing local |
| 10, 12–17, 19 | the 1x family | router ports | nothing of the estate since 2026-10-16 — 14 was watchpi's wire, 13 the Hue's; kept, unused | internet; no other 1x, 2x, 30 or 35 network |
| 23 | the Hue | switch port 4 | the Hue bridge alone, since 2026-11-28 (DHCP, `.4`) — [The Hue](#the-hue) | internet only — off the direct lane since 2026-11-28, no other network, never the management LAN |
| 24 | spare | none | nothing | as 25 |

The estate networks — 22, 25–28 and 36 — reach each other on **udp/51820 only**, so any two
estate boxes can pair directly; every other pair of networks is denied in both directions but
30 and 35, which no rule names against each other (2026-11-28).
No network but 22 reaches the management LAN (since 2026-10-16, ADR-0004 #3). On every other
network the router's own address there answers DHCP, DNS, ping and the way out, and since
2026-10-17 nothing over TCP — no SSH, no login page, no DNS over TCP (ADR-0004 #4); 22 and
the management LAN keep all of it, and a guest network's isolation filters even ping. Its
SNMP agent answers there too, over UDP: an SNMPv3 request without credentials draws its
report on every network a box looks from, and the `wallpi` passphrase is all that guards
what it tells (2026-10-23, ADR-0004 #7). `wallpi` is the SNMPv3 user's name, from the wall's
Pi that first read the router; msa2 reads its counters as it now (`hosts/msa2/omada-stats.nix`),
and the name stays though wallpi is retired (Daniel, 2026-11-30).
**Over IPv6 the router still answers:** IPv6 is off for every network, yet the router
keeps a link-local address on each, `fe80::ee75:cff:fee8:5ab4`, and its login page answers
there to any device on 23, 25–28, 31, 35 and 36 — no rule this controller offers matches IPv6
([[lan-router-ipv6-doors]]); the guest network's isolation filters it there too (2026-10-17).
Device SSH is on: Daniel switched it back on on 2026-10-17 for [[probepi]]'s controller
writes, and it stays on until [[lan-topology-rework]] and [[probepi]] are done (*"keep it on
until both goals are done"*, 2026-10-18) — while it is, the router's link-local answers 22 as
well (from msa2 on 28, 2026-10-18). Off, the router, the controller, the switch and the access
point refuse 22 even from the management LAN, and the router's link-local refuses it on every
network read (25, 27, 28 and 36; 2026-10-17).

A network's DHCP also names its DNS servers: 26 and 23 hand out the router (`192.168.26.1`,
`192.168.23.1` — the Hue bridge, handed it, reached its cloud from 23 on 2026-11-28), 36
hands out `1.1.1.1` and `9.9.9.9` — it was made in 35's shape, and stays so at Daniel's call
(both read on watchpi, 2026-10-16). Since 2026-10-17 26's lookups reach the router over UDP
alone. From 36 the router's own addresses on other networks are filtered, its DNS included,
so a box with legs on two networks asks servers either leg reaches: watchpi's wire and Wi-Fi
both asked `1.1.1.1` and `9.9.9.9` whatever their networks handed out, from 2026-11-06 until it
retired (its `modules/wifi.nix`). NetBird keeps the servers it read at its start for its own lookups, and
the router 26 hands out had left the mesh's relays unreachable on watchpi's standby
([[watchpi-standby-netbird-dns]]; wallpi's fallback cable, [[wallpi-fallback-cable-dns]]).

31 carries a 2.4 GHz-only client cleanly: watchpi's radio joined in 2.9 s and reached the
router, the internet and every device on 31 without a lost packet (2026-10-16). A dual-band
client fared worse there: NixMain's USB adapter needed all three authentication tries on
every join and lost DHCP answers. Why was never found; NixMain holds no key on 31 any more,
and every device that does joins cleanly ([[lan-iot-wifi-gateway]], closed 2026-10-23).

The controller names each device it serves once the device is identified (2026-10-16). The
H2D and the Ecovacs carry the same maker's Wi-Fi module and differ only by MAC, so the name is
what keeps them apart; phones take a new MAC per network and keep their own hostname.

## Rules

The router and the switch each hold a list, first match wins.

- **Router**: each 1x network is denied to and from the other 1x networks, 22–28, 30 and 35;
  then `Router TCP closed` (since 2026-10-17): deny TCP from the IP group `Not 22` to the
  router itself — the rule editor's "Gateway Management" destination, LAN to LAN — so every
  router address drops every TCP port from every network but 22 and the management LAN, a
  network added later included, while ping, DHCP and DNS over UDP pass — and the router's
  SNMP, which no rule closes. IPv4 only, like every rule this controller offers.
- **Switch** (bound to all eight ports, so Wi-Fi traffic meets it on port 3):
  1. permit udp, source and destination in the IP-and-port group
     `Tailscale Port for Switch VLANs` — 22, 24–28 and 36, port 51820 — the direct lane; 23 left
     it on 2026-11-28, when it became the Hue's network;
  2. deny between the IP groups `Gateway VLANs` (1x) and `SwitchVLANs` (21–28);
  3. for 22–28, a pair `N` / `N_reverse` denying it to and from the other networks by name;
  4. for 31 and 36, a pair `N` / `N inbound` denying it to and from the IP group `Not N` —
     every private address but its own network: the rest of `192.168.0.0/16` in eight
     subnets, `10.0.0.0/8` and `172.16.0.0/12`. The management LAN is in it, and so is any
     network added later;
  5. permit 28 to the IP-and-port groups `msa2 to router SNMP` (`192.168.0.1`, udp 161) and
     `msa2 to controller API` (`192.168.0.2`, tcp 443) — what msa2's `omada-stats` reads;
  6. `Mgmt closed`: deny the IP group `Not 22` — every private address but 22 and the
     management LAN — to the management LAN;
  7. `Switch legs closed`: deny tcp from 25–28, 30 and 35 to the IP group `Switch legs`. The
     switch has an address of its own, `.2`, on each of those networks, left from its
     configuration before the controller and not shown in it, and it served its login page and
     SSH there; its address on the management LAN is `.0.3`;
  8. `Switch leg 23 closed` (since 2026-11-28): deny tcp from 23 to the IP group `Switch leg 23`,
     `192.168.23.2/32` — the switch's own address on 23, found when the Hue's network was swept
     from a cable there: its login page and SSH answered until this rule. Its ping and its SNMP
     agent still answer there, as on `.35.2`; whether it holds a `.2` on 24 as well is unread
     ([[switch-own-legs]]).

The controller's limits shape these: a rule names at most 10 destination networks, an IP group
holds at most 15 subnets, the IP-and-port group at most 8 — the direct lane's holds seven since 23
left it, so one more network fits before entries must merge (22 and 24–28 are `192.168.22.0/24`,
`192.168.24.0/22` and `192.168.28.0/24`). `_reverse` names belong to rules the controller pairs itself. A new
network gets its own `Not N` pair. **The switch is full** (2026-10-16): a rule that matches
ports past its budget is refused (`-33620`, *port count exceeds the ACL limit* — one network
with three ports went in, two did not, nor four networks, nor `Not 22`), and so is one that adds
more entries than are left (`-33611`) — a group of N subnets against M addresses costs N×M. The
next rule means freeing room first, for instance by merging the per-network pairs of 3. Rule 8
went in on 2026-11-28 — one network against one address — after 23 had left the direct lane's
group, which freed entries; whether it would have fitted without that is unread. The
switch filters what is addressed to itself as well (its legs, 2026-10-16), and it keeps no
state, so a deny toward a network drops the replies to it too: NixMain on TempM pairs relayed
with the estate's boxes since the close.

The router's own rule toward its "management page" (a gateway rule with destination type 5)
covers everything addressed to the router, not only the page. With all protocols, ping and DNS
to the router failed on every network (2026-10-16, removed after three and a half minutes),
and the rule's arrival reset msa2's connections through the router. Limited to TCP, it drops
TCP alone — proven on 27 first (2026-10-17) — and no Gatus probe failed and none of msa2's
direct paths reconnected as it came and as the proving rule went. No rule of the router's or
the switch's matches IPv6: a switch rule takes an EtherType only between two MAC groups, and a
MAC group is a list, with no "any device" (controller 6.2.14.11, its rule editor). The router's
UPnP is off (read 2026-10-17), so no device can ask it to open a port to the internet.

## Switch ports

| port | profile | |
|---|---|---|
| 1 | All | trunk to the router |
| 2 | 22 | admin seat |
| 3 | All | trunk to the access point, which takes its power over this cable — at 1000 Mbit/s since 2026-11-30, when its 15 cm patch cable was swapped for one of another make: the old one, of the model most of the gear's patch cables are (the trunk on port 1 among them, at 1000), had held the link at 100 since at least 2026-10-16, through power cycles and a cold start, with ports, access point and settings unchanged. Wi-Fi to a wired box then: nixci on 5 GHz pulled from msa2 at 86 Mbit/s before the swap and 337 after, forgebee at 249 ([[ap-uplink-gigabit]]; how both are read: [`docs/runbook-omada-stats.md`](../../docs/runbook-omada-stats.md), «Reading a link») |
| 4 | 23 | the Hue bridge alone (on 23 since 2026-11-28; on 31 from 2026-10-15 through a VLAN override) — the port follows its profile, no override, and with it spanning tree is off, as on ports 5, 7 and 8 |
| 5, 7, 8 | 25, 27, 28 | nas, kopia, msa2 |
| 6 | 26 | empty since watchpi retired (2026-11-13; its wire from 2026-10-16) |

## Wi-Fi

| SSID | network | security |
|---|---|---|
| HouseWiFi | 36 | PPSK: one key per device, bound to its MAC; a box's key lives in that box's repo, a power plug's in Daniel's Vaultwarden |
| SmartWiFi | 31 | PPSK since 2026-10-18: one key per device, bound to its MAC — the A1, the H2D and the HP, their keys in Daniel's Vaultwarden, and probepi, its key in its repo ([[lan-iot-wifi-keys]]); until then the old TP-Link extender's one key; 2.4 GHz only, not a guest network |
| GuestWiFi | 30 | WPA2, guest network |
| TempM | 1 | the management Wi-Fi: on during the rework, then normally off — switched on from the admin port when the gear must be managed from elsewhere |

The access point carries HouseWiFi on both its radios: 2.4 GHz as `00-00-5E-00-53-09` on
channel 11, and 5 GHz as `00-00-5E-00-53-0A` on channel 100, which the radio must watch for radar
before it may send (read from forgebee, 2026-11-24). A restart can move both: after the access
point's on 2026-11-30 they were 6 and 104, the 5 GHz one again watched for radar, at 80 MHz (the
controller's radio read, 11 and 100 just before). A dual-band client picks between them by
signal. On the evening of 2026-11-24 forgebee, on the 2.4 GHz radio at −68 dBm, lost its internet
paths a minute or two at a time for four hours, while the boxes on 5 GHz kept theirs, and so did
probepi on 31, 2.4 GHz alone, at −50 dBm ([[forge-sidecar-mesh-drops]]). So the estate's boxes on 36 —
nixci, forgebee and wallbee — keep to the 5 GHz radio while it is there, fall back to the 2.4 GHz one
by themselves while it is not, and are brought back within 15 minutes, a box left on 2.4 GHz with no
way back red on its host row: estate-lib's `wifi.nix` ([[wifi-5ghz-fallback]]). Their signals on
5 GHz that night: nixci −38 dBm, wallbee −68, forgebee −76. A boot can still land on the 2.4 GHz
radio and stay there until the way back first runs, five minutes after the boot: forgebee did on
2026-11-25, its first scan probably taken before it heard the 5 GHz radio, which a client may only
listen for on a channel watched for radar ([[wifi-5ghz-evening-readback]]).

The access point's restart of 2026-11-30, when its cable was swapped (Changing it), ran the fallback
on all three outside a VM for the first time: each came back on the 2.4 GHz radio while the 5 GHz one
listened for radar, and the way back took wallbee and forgebee to channel 104 at 12:07 and 12:09Z,
each off the network for about a second. nixci's scans, taken while joined to the 2.4 GHz radio,
never listed that radio — four in 33 minutes, which listed the GL.iNet's on channel 36 — so its way
back never tried, and its row paged at 12:32Z; a join asked for by name scanned unjoined and took it
there in 9 s. Since then the way back joins whether or not its scan saw the radio (estate-lib's
`wifi.nix`, [[ap-uplink-gigabit]]): fired on nixci that afternoon, the 5 GHz radio gone from its list
2 min 21 s after it was put on the 2.4 GHz one, it was back in about a second. Where no 5 GHz radio
answers at all, each run's join costs about half a minute off the network before NetworkManager falls
back by itself (32 and 33 s in the module's VM test), and the second such run reds the box's row.

## The power plugs

Two Shelly Plug M Gen3 (`S3PL-30110EU`, firmware 2.1.0 since 2026-10-16) sit between the wall
and the house's machines. **`plug-estate`** (`00-00-5E-00-53-02`, `192.168.36.21`, ~120 W) powers msa2 with its
GPU dock, nas and kopia — the Pis, nixci and wallbee are on no smart plug (Daniel, 2026-10-16, 2026-11-07 and 2026-11-12; forgebee's feed is unrecorded); **`plug-gear`** (`00-00-5E-00-53-03`, `192.168.36.20`, ~20 W)
powers the router, the controller, the switch and the access point — switched off, the
network goes with it, and only its button or its own timer (below) brings it back. Each joins
HouseWiFi on a key of its own and answers its web API behind a password (user `admin`);
both live in Daniel's Vaultwarden. Their cloud, Bluetooth RPC, MQTT and setup hotspot are off —
firmware 2.x has no global Bluetooth switch any more; it scans only when a component asks, and
none does — they run no schedule, script or webhook, and they have no second Wi-Fi to fall
back on: the fallback is disabled, and the key it held cannot be erased through the API.
Matter is on, with no fabric and not commissionable.

They are the first members of 36 that run no estate firewall: a box on 36 reaches them, and
from outside 36 only Daniel's two desks do — NixMain and nixsurfer, through wallbee, on
tcp/80 alone (`netbird/networks.tf`, `acc_plugs_tcp`; ADR-0004 #8 and #9). wallbee routes them
since 2026-11-12, buildpi before it: a box on 36 on no smart plug, so switching either plug off
never takes the way back down with it ([[plugs-on-wallbee]]). Each desk opens
`http://192.168.36.20/` (plug-gear) or `http://192.168.36.21/` (plug-estate) from wherever it
is and signs in; a plug sees wallbee's address, never the desk's. **plug-gear's page can switch
off the network that carries it**, and from then on only its button or its own timer (below)
brings it back. While wallbee is dark the pages are too, and nothing says so (no alert, at
Daniel's call): the way in is then a tunnel through another box on 36, such as
`ssh -N -L 8080:192.168.36.21:80 daniel@nixci` and `http://localhost:8080/` — through nixci
and through forgebee on 2026-11-12 the page answered and a call without the password got 401.

**After a power cut both stay off, and the network with them**, and that is intended (Daniel,
2026-10-16): their power-on state is `off` — the update to 2.1.0 rewrote the old default
`match_input` to `off` on both, with the same effect. A firmware update does not cut the
power: the plug reboots in about twelve seconds and keeps its output as it was — the gear
behind plug-gear never missed a ping through it, and plug-estate, off before, came back off
(2026-10-16, [[lan-plugs-firmware]]). Still, **a plug is restarted only after everything
behind it has been shut down safely** (Daniel, 2026-10-16). Changing a plug's Wi-Fi or setting
its password does not restart it either: their own uptime kept counting through both
(2026-10-16).

`Switch.Set` with `toggle_after` is the plug's own flip-back timer: `id=0&on=false&toggle_after=30`
switches its side off and back on thirty seconds later with no network in between; the plug
then reports `source: timer`, and its own uptime runs on. That is how the gear was
cold-started from afar on 2026-10-16 ("Changing it"). With every box behind it shut down,
plug-estate still reads about 18 W. When its power returns, nas starts by itself, while kopia
and msa2 wait for their power buttons (Daniel, 2026-10-16) — as do nixci and the Pis after a
poweroff — and msa2's GPU dock follows msa2 with no button of its own (Daniel, 2026-11-07;
[ADR-0082](../../docs/adr/0082-msa2-discrete-gpu-oculink.md)). After a power cut the Pis start as
soon as the wall has power again, and nixci waits for its button (Daniel, 2026-11-07); the whole
restart, in order, is "After a power cut" in
[`docs/runbook-reboot-round.md`](../../docs/runbook-reboot-round.md).

A call that needs the password goes as `GET /rpc/<Method>` with HTTP digest auth; `POST /rpc`
with digest answers 400, on 1.8.99 and on 2.1.0 alike (2026-10-16).

## The printers

Three printers live on 31, each on a DHCP reservation at the address it had: the A1 `.3`, the
H2D `.5` and the HP `.7` (2026-10-17, through the `claude` account). Nothing outside 31 reaches
them but through probepi: a seat in `acc_printers` reaches each printer on the ports its policy
opens, and nothing else on 31 (ADR-0093's amendment, `netbird/networks.tf`); the H2D's route
came with its LAN-only mode (2026-10-18). Each joins SmartWiFi on a key of its own (Wi-Fi,
above). What each answered on 2026-10-17 and 2026-10-18 ([[lan-printing-local]]; probepi,
[[probepi-printing]]):

- **The HP**, an OfficeJet Pro 9120e (`00-00-5E-00-53-0D`): prints over IPP at
  `ipp://<addr>/ipp/print` (ipps on 631 too) through a driverless CUPS queue made from that
  address alone — it takes no PDF, so CUPS converts; scans over eSCL at `http://<addr>/eSCL`,
  plain HTTP, where a 503 for the next page means the scanner is still warming up, and over
  HTTPS on 443 as well, under a certificate of its own (`CN=HPID99FEB.lan`). 80, 9100 and 3910
  answer too. Its own Wi-Fi Direct network (`DIRECT-EC-HP OfficeJet Pro 9120e`, channel 6), a way to
  it that never joined 31, is off since 2026-10-18 (Daniel) — absent from two scans from NixMain
  that listed channel 6's networks.
- **The Bambu A1** (`00-00-5E-00-53-06`, firmware 01.08.01.00), in **LAN-only mode** since
  2026-10-17 (Daniel): MQTT on 8883 (TLS, user `bblp`, its access code); a job's file over
  FTPS on 990, whose data connection takes the lowest free port from 2024 — one per transfer
  at once: twenty in a row took 2024, four at once 2024–2027 — not the 50000–50100 Bambu
  documents; its camera on 6000. 3000 answers too, in a protocol of its own (not TLS), and 3002
  serves TLS: Bambu Studio adds a printer it does not know yet over 3000 on Linux and over 3002
  on Windows (both 2.8.2.61, 2026-10-17). It announces itself
  every ~11 s to UDP 2021 and answers no direct search.
- **The Bambu H2D** (`00-00-5E-00-53-0B`, firmware 01.04.00.00), in **LAN-only mode** since
  2026-10-18 (Daniel): MQTT on 8883 and FTPS on 990, as the A1 — but its FTPS data connections
  use extended passive mode on a port drawn at random from 50000–50100, Bambu's documented
  range (nine listings from probepi, in a row and four at once); 3000 and 3002, as the A1; and
  two camera ports, 322 (RTSP over TLS, the camera of Bambu's X1 class) and 6000 — Bambu Studio's
  view opened both (probepi's counters, 2026-10-18). It announces
  itself every ~5 s and answers a direct search, but no ping (from probepi).

In cloud mode Bambu Studio sends a job through Bambu's cloud even with the printer's own path
open — three sends of three — and the printer keeps the file in its SD card's `/cache/`; in
LAN-only mode the job goes straight to the printer. A plain MQTT client reads a print's progress
with the access code in either mode, no Developer Mode. Leaving LAN-only mode cost the A1 a
re-pair by its QR code and a new access code. Bambu Studio tries a cloud printer's local address
on its own, for status and camera.

**Their firmware** moves from a USB stick or a microSD card, never through Bambu's cloud, so LAN-only
mode is never left for an update (ADR-0093's amendment #9). Daniel updates when he wants to, every few
months; nothing says that a release exists. The package is the printer's own from Bambu's firmware
download page (`bambulab.com/en/support/firmware-download/a1`, `…/h2d`), copied as downloaded — never
renamed or unpacked — to the root of the A1's microSD card or of the H2D's USB stick (FAT32), and
installed on the printer's screen under Settings → Firmware → Update Offline: about 20 minutes on the
A1, 20–30 on the H2D, the power left on (Bambu's wiki, *Firmware Upgrade via microSD Card* and *Offline
Firmware Update Guide for H2 Series*). Bambu publishes a package some time after the release, and a
release without one waits for it: on 2026-10-25 the newest were the A1's 01.08.00.00 and the H2D's
01.03.00.00, both older than what the printers run, and the A1's 01.08.01.00 still had none. No
offline update has been made here yet. After the first, the printer's LAN-only switch says whether the
mode survived it, and the wall whether the access code did: a refused code draws that printer red and
says so once on ntfy (probepi's runbook, "A printer's access code").

probepi reads the Bambus' progress for the wall that way, from its own address on 31: a look every
15 min while a printer is idle, hanging up between looks, and a print followed on the line until it
ends (probepi's `modules/bambu-report.nix`; the lanes, [[probepi-wall]]; the follow,
[[printer-progress-pace]]). A held connection runs at the printer's pace: the H2D sends its whole
state, 24 KB, about once a second, idle or printing, and the A1 a report about every two seconds
while idle (2026-10-22 and 2026-10-23). **The A1 takes four MQTT clients at once and refuses a
fifth** — the fifth's TLS handshake times out, and the four connected keep their connections: a
seat's Bambu Studio and three of probepi's, 2026-10-23. A print probepi follows takes one of the
four, so three seats may watch an A1 print at once; the H2D's limit is unmeasured. It checks each
printer's certificate against the CAs Bambu Studio ships and against the printer's serial — the
one name a Bambu certificate carries — before it sends the code, and keeps each code in its
`secrets/printers.yaml`. A wrong code is refused with CONNACK 5, not authorized (both printers,
2026-10-22). So a re-pair means probepi takes the new code too (its runbook, "A printer's access
code"); until it does, the wall shows that printer red and ntfy says so once.

**The cameras**, as probepi read them on 2026-10-23 with the reader's own codes ([[printer-camera-on-wall]]).
The A1's camera on 6000 sends the chain its MQTT sends — its leaf under `BBL CA`, the serial its only
name — then takes an 80-byte login (`bblp` and the access code) and sends 1536×1080 colour JPEGs about
every 2.5 s, each behind a 16-byte header, the first about 2.5 s after the login; it served two viewers
at once, the same frames to both, and a seat's Bambu Studio kept its stream through stills probepi
took beside it. Its view is the bed and much of the room in front of it. The H2D's camera ports, 322
and 6000, send the leaf its MQTT sends but not the intermediate (`BBL Device CA O1C2-V2`, which 8883
sends and which `BBL CA2 RSA` signs), so a client that checks the chain needs that intermediate from
elsewhere; its 6000 answered the A1's camera login with 24 bytes and hung up — it is not that camera.
Its camera is RTSP over TLS on 322 (LIVE555 2023.03.30, Digest): H.264 High at 1680×1080 and 30 fps, a
key frame about every second, the first 0.1–0.9 s after PLAY, about 2 Mbit/s, the view inside the
chamber. **Its RTSP server stops every viewer's video when one viewer leaves** — by TEARDOWN, or by
hanging up without one: a seat's Bambu Studio view froze until it reconnected by itself two minutes
later, a second probepi session stopped 0.1 s after the first one's TEARDOWN, and a viewer that kept
its session alive got its last packet 2 ms after another closed its socket with no TEARDOWN, then
nothing for 150 s (2026-10-23); a viewer joining paused the others for half a second. probepi reads
both cameras for the wall: the H2D's first key frame per still, which openh264 makes a picture on
probepi — so each H2D still freezes a seat watching that camera until it reconnects, as Daniel
accepted (ADR-0093's amendments #4 and #5). It takes a still only while the hub's home page is open
somewhere, so with the wall off or on another tile a seat keeps its picture: probepi opens no camera
from about two minutes after the page closes (ADR-0093's amendment #6). And it hands msa2 a camera
live on its wt0:8734 for as long as msa2 asks (ADR-0093's amendment #7): one session per camera from
probepi, a still skipped while the live one runs, and the live one's end freezing a seat watching the
H2D as a still's does. msa2 shares that one session among every page that watches the camera — the
hub's cams page, which decodes it in the browser (amendment #8) — and hangs up ten seconds after the
last one leaves.

**A seat** names the printers by address, because mDNS does not cross the mesh: the HP prints at
`ipps://192.168.31.7/ipp/print` and scans at `https://192.168.31.7/eSCL`, and Bambu Studio adds the
A1 and the H2D by address and access code. The NixOS seats declare the HP in their own repos — nixsurfer (its
ADR-0027) and NixMain (TraceKotae/TracesZaneyOS, its ADR 0009): a driverless CUPS queue that a
oneshot builds after boot, never at activation, since building it must reach the printer; and the
HP as a fixed sane-airscan device, its file placed with `mkAfter`, since `services.ipp-usb` adds
sane-airscan's own empty one after it. A Windows seat is set up by hand (WinMain, 2026-10-17; Robin's PC,
2026-10-22): Windows' own IPP class driver at `https://192.168.31.7:631/ipp/print`, and NAPS2's ESCL
driver by Manual IP — `192.168.31.7`, the port blank, HTTPS — rather than HP Smart. HP's Print Support
Apps stay off the seat: HP Smart and HP Print Support Application each hook every job to the HP
(`windows.printSupportWorkflow`), and on Robin's PC they held every job in the queue while Windows only
polled the printer's state; there both are removed and deprovisioned, and Windows' automatic download of
device apps is off (`PreventDeviceMetadataFromNetwork = 1`) so that it does not fetch HP's app again. Every seat takes the HP's
own certificate as it comes. A NixOS seat's CUPS keeps it from the first job only until cups stops: its
print backend runs as `cups` with `HOME=/tmp`, so the copy is `/tmp/.cups/ssl/192.168.31.7.crt` in
cups.service's private `/tmp` — not `/etc/cups/ssl`, which stays empty — and every restart or reboot
forgets it (measured on NixMain 2026-11-29, read in CUPS 2.4.19's source; each seat's ADR, revised that
day). While the copy is kept, a new certificate stops the queue; once cups has restarted, resuming the
queue takes the new one.

## The Hue

The Hue bridge, a Hue Bridge v2 (`00-00-5E-00-53-16`, bridge ID `ecb5fafffea931bf`), is wired to switch
port 4 and sits **alone on network 23** since 2026-11-28, on an address DHCP deals (`.4` at the move; no
reservation). Daniel wants it to reach the internet and nothing local, so that a rogue bridge cannot go
into the house (*"the hue should now have just the minimum reach it needs locally - which should be
none"*, 2026-11-21). From 23 it reaches the router's `.23.1` — DHCP, DNS, ping and its SNMP agent — the
router's login page over its IPv6 link-local — the router's doors every network has (doors.nix) — and
the switch's own `.23.2` on ping and SNMP, as its `.35.2` answers (Rules, 8). No estate box, plug, printer, guest or the management LAN
answers there, nor the router's and the switch's addresses on any other network, and nothing reaches the
bridge — read from a laptop on port 4 before the bridge went in, and from a guest on 30 and from msa2
watching for what crossed (2026-11-28, [[hue-internet-only]]). It was to go onto 35, Daniel's first pick;
from a cable there every guest on 30 received what was sent, so it went onto 23 instead, taken off the
direct lane (Daniel: *"1. as recommended"*).

**The app reaches it through Philips' cloud alone**, from home or away: no network, the phones' included,
has a way to the bridge itself. The route through probepi that Daniel's and Robin's phones had from
2026-11-21 went with the move (ADR-0093 #11). Hue's own lookup, `https://discovery.meethue.com/`, names the
bridge's address to an asker from the house's public address — `192.168.23.4` once it had checked in from
23. After an hour off the network it checked in only after a power cycle: ten minutes on 23 with traffic
and no check-in, then back within minutes of the cycle (2026-11-28). The bridge takes its firmware over
the internet alone, a release every few weeks — `swversion` 1978545030 on 2026-11-06, 1978688000
(Philips' release of 2026-11-12) on 2026-11-21 — and Philips' release notes name no way to update it
offline, nor a setting that turns its cloud off. What the app does only on the bridge's own network, such
as pairing new lights, has no way in now; whether pairing needs it is unread (Philips' pages do not say).

## Changing it

The controller's admin password is sealed beside the router (ADR-0068 #1(b)); no estate
token can change the network. During [[lan-topology-rework]] a temporary controller account
and the agent's write tool did, each change announced, read back and journaled; both go when
the rework ends. The controller's web API takes the body its own editor sends, not the shape
a read returns. Back the controller up before and after a change — its own backup, settings
only, taken by hand on the controller's page: driven through its API, *"the controller backup …
is known to fail"* (Daniel, 2026-11-09). After the gear's cold start (2026-10-16) every backup asked for that evening sat at 0%;
the next day each finished at once again, from the controller's page and through its API, the
controller up since the cold start (2026-10-17; the cause unread). A device that moves
networks moves in its own repo when the move is a box's, and one that joins 36 or 31 for good
gets its line in [`members.nix`](members.nix) in the same change — or the stranger check pages
it (What reads it).

Adding, removing or changing an SSID re-provisions the radios it is on, and their clients drop
— for how long varies. Creating HouseWiFi on both bands cost every client about a minute
and a half (94 s, 2026-10-15). Creating SmartWiFi on 2.4 GHz alone restarted that radio
alone: its clients were off ~12 s, the radio moved from channel 1 to 11, and the 5 GHz clients
— NixMain on TempM, three of the Pis — kept every packet; deleting SpareWiFi cost NixMain 7 s
and the forge and the builder one Gatus probe each (both 2026-10-16). A client may come back on
the other band. Adding a key to HouseWiFi's PPSK profile re-provisions no other SSID:
NixMain's Wi-Fi on TempM stayed associated and every ping to the router answered through
watchpi's key going in and through wallpi's (2026-10-16) — but it drops HouseWiFi's own
devices, as such a write drops SmartWiFi's (below): adding a test key disconnected
watchpi's Wi-Fi for 7 s, and it rejoined on its own key by itself; the forge, CI and the
builder took no failed Gatus probe (2026-10-18). A key just added can still refuse a device's first join:
`plug-estate` tried three minutes after its key went in, was refused and fell back to
SmartWiFi by itself; the same join eleven minutes after the add went through
(2026-10-16).

Moving an SSID onto one key per device (SmartWiFi, 2026-10-18) is the controller's own
edit, in place: the security changes, the radio restarts, nothing else on the SSID moves — and
the old shared key stays stored on it, read back, though it is not what admits anyone. On a
PPSK profile **a MAC bound to an entry is offered that entry's key alone**: with every
device's MAC bound to its new key, each was refused its old one, though the old key was still
in the profile as an entry bound to no MAC — such an entry takes only devices whose MAC is
bound to nothing, and once no entry is unbound, a device whose MAC no entry names cannot even
associate: watchpi's radio, holding the old key and then the A1's, never got past "trying to
associate" (2026-10-18). **Every write to the profile of an SSID in use drops that SSID's
devices for a few seconds** — probepi for 6–7 s at each of four writes, and the HP once — and
each rejoins by itself on whatever entry still takes its key; a device a write leaves with no
such entry stays out. So a box that must keep its network through the move — probepi — joins
on a temporary entry bound to no MAC (`temp-…`), first with the old key, then with its new
one, and its MAC is bound once it runs on that key; a printer, whose key is typed at its
screen, is simply bound and re-keyed with someone standing at it. A device refused again
and again on a PPSK network stopped seeing both PPSK networks for at least 25 minutes, while it
still saw the guest network on the same radio — the A1, whose old key kept retrying; likely a
lockout of its MAC on the access point, and how long one lasts is unread (2026-10-18). Through all of it
the controller's client list showed 31's four devices for some five minutes after they had
dropped: a device's own log is the witness of a join, never that list.

The access point takes its power from switch port 3 over its cable, so pulling that cable is
its power cycle. Done on 2026-10-16, it took every Wi-Fi client off for about a minute and a
half — NixMain lost TempM 17:20:20–17:21:46Z, and the forge's Gatus row was red for one probe
two minutes later — and every SSID came back with its clients: all seventeen, the Pis and both
power plugs among them, were associated again when read five and a half minutes after the cut.
Until it reconnects, the controller shows it at status 13 with the uptime it had before the
cut; its own uptime, once it reads connected again, is the witness that it restarted.

Gatus and the estate's off-switch check run on Wi-Fi boxes now (wallbee, forgebee), so a cut blinds
them too. At the cable swap of 2026-11-30 — the access point up again at 12:03Z ([[ap-uplink-gigabit]])
— Gatus failed its probes from 12:02 to 12:06Z with no page, and forgebee's `estate-off-check`,
started inside the cut, found no route to any box in three tries over 180 s and paged
`hosts/forgebee` at 12:06:38Z, until its next run passed at 12:32Z. The boxes on 36 came back on the
2.4 GHz radio (Wi-Fi, above).

A cold start of all four — plug-gear's power off for thirty seconds by its own timer,
2026-10-16 21:14Z — took the network about six minutes: HouseWiFi carried again about
three and three-quarter minutes after the power came back, TempM a minute later, and the
router, the controller and the internet answered NixMain six minutes after the cut; the
access point re-provisioned once more as the controller came up, a drop of about ten seconds.
Every device came back at its reserved address, the controller's whole configuration read back
unchanged, and the access point's link on port 3 came back at 100 Mbit/s again — its patch
cable's fault, found on 2026-11-30 (Switch ports).

**Firmware and restarts.** The gear takes its firmware by itself: the controller's Periodic
Upgrade (Global View → Firmware → Periodic Upgrade) checks every day on the Stable channel — the
router at 05:00, the switch at 05:15, the access point at 05:45 — and a device that finds a newer
release installs it and restarts. It stood before Daniel read it back on 2026-11-21, and the
access point's move to 1.3.13 came by it: nixci and probepi lost the access point in the same
second, 04:45:49 UTC on 2026-10-20, while the wired boxes kept their links. The controller itself
is in no schedule; its own upgrade is by hand and changes its certificate
([`docs/runbook-omada-stats.md`](../../docs/runbook-omada-stats.md)). The router and the switch
also restart on the 1st of each month at 07:15, `MonthlyRestart` (`DailyRestart` at 04:30 until
2026-11-21, which ran inside the backups), and the access point restarts with the switch, whose
port 3 powers it.

The schedules read in the site's time zone, Berlin, yet both upgrades on record came an hour later
in UTC than summer time puts their hours — the router's at ~04:05 UTC on 2026-08-31, the access
point's at 04:45 UTC on 2026-10-20 — so the controller seems to keep UTC+1 all year (inferred from
those two, if their hours were the same then). The checks then run at 04:00–04:45 UTC and the
restart at 06:15 UTC: after the backups (03:05–03:55 UTC), inside Gatus's maintenance window
(03:00–07:00 UTC, no pages) and before 06:45 UTC, when the press's part 1 ran by itself until
2026-11-30. Were the controller to follow summer
time, the checks would fall among the backups from late March. A firmware move that opens a door
is paged by the doors watch, and one that renumbers the router's SNMP table is said by
`omada-stats` (What reads it); a schedule that disappears says nothing — a controller upgrade
removed one once (Daniel, 2026-10-17) — so both are read again after every controller upgrade
(the runbook's checklist).

The controller hangs off a router port on the management LAN and runs on a USB power lead, in
a mount behind another box. It dropped out four times on 2026-10-14/15, three of them off the
network entirely; the longest, an hour and a half, ended only when the lead was replugged.
Daniel's prime suspect is
that lead, pulled taut by another cable; it was freed on 2026-10-15, after which a bare cable
and the Hue went into switch ports 4 and 6 without a drop; none is on record after
2026-10-15 ([[lan-controller-drops]], watched until 2026-10-23). While it is gone the gear
keeps forwarding and the access point keeps its SSIDs and keys — three boxes joined
HouseWiFi during a drop — but nothing can be changed,
and msa2's `omada-stats` fails (`hosts_msa2` red); how a drop reads is the runbook's "Exit 3
for minutes". The controller's client list is no witness of a short absence: a client's
uptime there kept counting through watchpi's reboot and its change of SSID (2026-10-16).

The router and the switch each have a port 4: name the device with the port. A switch port's
network is its profile unless the port's own VLAN override is on, and the network must be
allowed on the port before either takes; the controller flags a mismatch as a network
conflict on the port. A box whose wire lands on the wrong network keeps its old address and
loses its default route there — watchpi's Wi-Fi leg did not take over on 2026-10-15. Through the
controller's web API a port takes a new profile in the body its own editor sends with the VLAN
override switched off: port 4 to 35 and then to 23 on 2026-11-28, each read back, where the same
edit with the override left on had answered `-1001` on 2026-10-15 and was made in the UI.

## What reads it

- msa2's `omada-stats` reads the router by SNMP and the controller's inventory
  ([`docs/runbook-omada-stats.md`](../../docs/runbook-omada-stats.md)) — through the two
  permits of rule 5, the only doors the management LAN keeps for any network but 22.
- msa2's stranger check (`lan-stranger`, hourly, the same app) reads the controller's two
  client lists — who is connected now, and the known clients, which keep a device's last
  network after it has left — and pages Daniel on ntfy when a device
  [`members.nix`](members.nix) does not name is on 36 or 31, or a member of one is seen on the
  other; never a Gatus row (ADR-0004 #6). A visit between two checks is still paged; what it
  cannot see is the runbook's "The stranger check". 23, the Hue bridge's alone, is not watched,
  since it is wired only (Daniel, 2026-11-28): a device plugged into port 4 in the bridge's place
  lands where nothing local answers, and is not paged (ADR-0004 #11).
- msa2's doors watch (`lan-gear-doors`, hourly) holds every lookout's look at the gear's own
  doors — a box on each of 25, 27, 28, 31 and 36 looks every 30 min; 26 has had no lookout since
  watchpi, whose wire it was, gave Gatus to wallbee ([[watchtower-on-beelink]]), and 23 holds the
  Hue bridge alone, which runs none — and msa2's own look
  at the router's WAN-side addresses to [`doors.nix`](doors.nix), and pages Daniel on ntfy where a
  door differs; never a Gatus row (ADR-0004 #7). Which doors answer on purpose, and why, is
  that file; how the watch reads and what it cannot see, the runbook's "The doors watch".
- `hosts_lan-accept` reads every box's own LAN-side list, wherever the box sits, and what
  it forwards from the LAN — a port a container publishes is red there, and so is a box whose
  FORWARD would hand on a packet no rule allows (its policy not DROP).
- Nothing reads the gear's settings back yet ([[triangle-config-fingerprint]]).

## The way back in

nixsurfer on port 2 reaches the controller and the router's own page whatever else is closed —
Daniel opened the controller from there with the management LAN closed (2026-10-16), and both
with the router closed to every other network (2026-10-17); TempM, switched on from there,
lets another device manage it.
