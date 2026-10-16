# control/lan — the home network the estate's boxes sit on

The house's network is TP-Link Omada gear: a router, a controller that manages the rest, one
switch and one Wi-Fi access point. It is the one part of the estate not built from this
repository — its settings live in the controller, behind a sealed password — so this page is
where its intended shape is written down: which networks exist, who may reach whom, and how
it is changed. The estate does not trust it with anything but carrying WireGuard: every box
accepts nothing from the LAN except the mesh's own port (ADR-0068 #6, #7, read back by #9).

The decisions are [ADR-0004](../../docs/adr/0004-all-mesh-connectivity.md) (the direct lane
between estate boxes; amendment #1, 2026-10-15) and
[ADR-0068](../../docs/adr/0068-container-lan-default-deny.md) (what a box itself accepts). The
models, firmware and the stats msa2 reads from the gear are
[`docs/runbook-omada-stats.md`](../../docs/runbook-omada-stats.md).

## Networks

A network's number says how a device attaches, and so which rules hold it: **1x** behind the
router's own ports, **2x** on a switch port, **3x** on Wi-Fi. Each network is its own
`192.168.<n>.0/24`, the router its `.1`, DHCP from the router.

| VLAN | name | attach | who is on it | may reach |
|---|---|---|---|---|
| 1 | management | router, switch port 3 | router `.1`, controller `.2`, switch `.3`, AP `.4` — each address held by a DHCP reservation | open to every network but 31 and 36 until session #6 closes it to 22 and TempM |
| 22 | admin | switch port 2 | nixsurfer, Daniel's seat | internet; estate networks on the mesh's port; the management LAN |
| 25, 27, 28 | nas, kopia, msa2 | switch ports 5, 7, 8 | one box each | internet; estate networks on the mesh's port |
| 26 | watchpi | switch port 6 | watchpi's wire `.3` since 2026-10-16 (DHCP) | as 25 |
| 36 | HouseWiFi | Wi-Fi | buildpi `.2`, forgepi `.3`, nixci `.4` since 2026-10-15; watchpi's standby Wi-Fi `.5` and wallpi `.6` — its only carrier, on 2.4 GHz — since 2026-10-16 (DHCP) | as 25; never the management LAN |
| 31 | SmartWiFi | Wi-Fi, switch port 4 | the Hue bridge (port 4, since 2026-10-15); the Bambu A1, the Bambu H2D, the HP and the two Shelly plugs since 2026-10-16 — the Shellys' own setup hotspots off, each managed from a device joined to 31 (Daniel) | internet only — no other network, never the management LAN |
| 30 | GuestWiFi | Wi-Fi | guests — Daniel's and Robin's phones and PCs, Robin's iPad — the Ecovacs vacuum and the GL.iNet travel router | internet only (a guest network) |
| 35 | SpareWiFi | none | nothing — its SSID was deleted on 2026-10-16, the network kept unused (Daniel) | internet only (a guest network) |
| 10, 12–17, 19 | the 1x family | router ports | nothing of the estate since 2026-10-16 — 14 was watchpi's wire, 13 the Hue's; kept, unused | internet; no other 1x, 2x, 30 or 35 network |
| 23, 24 | spare | none | nothing | as 25 |

The estate networks — 22, 25–28 and 36 — reach each other on **udp/51820 only**, so any two
estate boxes can pair directly; every other pair of networks is denied in both directions.
Until session #6, every network but 31 and 36 also reaches the management LAN: no rule names
it yet, which is the leak #6 closes.

A network's DHCP also names its DNS servers: 26 hands out the router (`192.168.26.1`), 36
hands out `1.1.1.1` and `9.9.9.9` — it was made in 35's shape, and stays so at Daniel's call
(both read on watchpi, 2026-10-16). From 36 the router's own addresses on other networks are filtered, its DNS
included.

The controller names each device it serves once the device is identified (2026-10-16). The
H2D and the Ecovacs carry the same maker's Wi-Fi module and differ only by MAC, so the name is
what keeps them apart; phones take a new MAC per network and keep their own hostname.

## Rules

The router and the switch each hold a list, first match wins.

- **Router** (16 rules): each 1x network is denied to and from the other 1x networks, 22–28,
  30 and 35.
- **Switch** (bound to all eight ports, so Wi-Fi traffic meets it on port 3):
  1. permit udp, source and destination in the IP-and-port group
     `Tailscale Port for Switch VLANs` — 22–28 and 36, port 51820 — the direct lane;
  2. deny between the IP groups `Gateway VLANs` (1x) and `SwitchVLANs` (21–28);
  3. for 22–28, a pair `N` / `N_reverse` denying it to and from the other networks by name;
  4. for 31 and 36, a pair `N` / `N inbound` denying it to and from the IP group `Not N` —
     every private address but its own network: the rest of `192.168.0.0/16` in eight
     subnets, `10.0.0.0/8` and `172.16.0.0/12`. The management LAN is in it, and so is any
     network added later.

The controller's limits shape these: a rule names at most 10 destination networks, an IP group
holds at most 15 subnets, the IP-and-port group at most 8 — it is full, so the next network
on the direct lane means merging entries (22–28 is `192.168.22.0/23`, `192.168.24.0/22` and
`192.168.28.0/24`). `_reverse` names belong to rules the controller pairs itself. A new
network gets its own `Not N` pair; nothing names VLAN 1 for the older networks yet — that is
session #6.

## Switch ports

| port | profile | |
|---|---|---|
| 1 | All | trunk to the router |
| 2 | 22 | admin seat |
| 3 | All | trunk to the access point |
| 4 | 31 | Hue (since 2026-10-15) — the port's own VLAN override set to 31 |
| 5, 7, 8 | 25, 27, 28 | nas, kopia, msa2 |
| 6 | 26 | watchpi's wire (since 2026-10-16) |

## Wi-Fi

| SSID | network | security |
|---|---|---|
| HouseWiFi | 36 | PPSK: one key per box, bound to its MAC; the key lives in that box's repo |
| SmartWiFi | 31 | WPA2 under the key of the TP-Link extender that broadcast the name until 2026-10-16, so its devices rejoined by themselves; 2.4 GHz only, not a guest network |
| GuestWiFi | 30 | WPA2, guest network |
| TempM | 1 | the management Wi-Fi: on during the rework, then normally off — switched on from the admin port when the gear must be managed from elsewhere |

## Changing it

The controller's admin password is sealed beside the router (ADR-0068 #1(b)); no estate
token can change the network. During [[lan-topology-rework]] a temporary controller account
and the agent's write tool did, each change announced, read back and journaled; both go when
the rework ends. The controller's web API takes the body its own editor sends, not the shape
a read returns. Back the controller up before and after a change — its own backup, settings
only. A device that moves networks moves in its own repo when the move is a box's.

Adding, removing or changing an SSID re-provisions the radios it is on, and their clients drop
— for how long varies. Creating HouseWiFi on both bands cost every client about a minute
and a half (94 s, 2026-10-15). Creating SmartWiFi on 2.4 GHz alone restarted that radio
alone: its clients were off ~12 s, the radio moved from channel 1 to 11, and the 5 GHz clients
— NixMain on TempM, three of the Pis — kept every packet; deleting SpareWiFi cost NixMain 7 s
and the forge and the builder one Gatus probe each (both 2026-10-16). A client may come back on
the other band. Adding a key to HouseWiFi's PPSK profile re-provisions nothing: NixMain's
Wi-Fi stayed associated and every ping to the router answered through watchpi's key going in
and through wallpi's (2026-10-16).

The controller hangs off a router port on the management LAN and runs on a USB power lead, in
a mount behind another box. It dropped out four times on 2026-10-14/15, three of them off the
network entirely; the longest, an hour and a half, ended only when the lead was replugged.
Daniel's prime suspect is
that lead, pulled taut by another cable; it was freed on 2026-10-15, after which a bare cable
and the Hue went into switch ports 4 and 6 without a drop ([[lan-controller-drops]], a
standing watch). While it is gone the gear keeps forwarding and the access point keeps its
SSIDs and keys — three boxes joined HouseWiFi during a drop — but nothing can be changed,
and msa2's `omada-stats` fails (`hosts_msa2` red); how a drop reads is the runbook's "Exit 3
for minutes". The controller's client list is no witness of a short absence: a client's
uptime there kept counting through watchpi's reboot and its change of SSID (2026-10-16).

The router and the switch each have a port 4: name the device with the port. A switch port's
network is its profile unless the port's own VLAN override is on, and the network must be
allowed on the port before either takes; the controller flags a mismatch as a network
conflict on the port. A box whose wire lands on the wrong network keeps its old address and
loses its default route there — watchpi's Wi-Fi leg did not take over on 2026-10-15.

## What reads it

- msa2's `omada-stats` reads the router by SNMP and the controller's inventory
  ([`docs/runbook-omada-stats.md`](../../docs/runbook-omada-stats.md)).
- `hosts_lan-accept` reads every box's own LAN-side list, wherever the box sits.
- Nothing reads the gear's settings back yet ([[triangle-config-fingerprint]]).

## The way back in

nixsurfer on port 2 reaches the controller whatever else is closed; TempM, switched on from
there, lets another device manage it.
