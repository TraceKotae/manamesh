---
title: Every estate box's network reaches the house's resolver, for DNS alone
description: "msa2, nas, kopia and probepi sit on networks that reach the others on the mesh's port alone, through a switch that keeps no state and has no room left; DNS to the house's resolver is let through both ways, and the resolver's own LAN door becomes the one exception to every box taking nothing from the LAN but the mesh's port"
area: lan
type: change
parent: boxes-stay-on-mesh
status: dropped
priority: front
size: 1
adr: "ADR-0004, ADR-0068"
blocked-by: house-resolver
opened: 2026-11-15
closed: 2026-11-29
---

## What

The estate's networks reach each other only on the mesh's port, by design, and every box takes nothing else from the
LAN. The house's resolver needs one exception: each estate box's network may ask it for names, and nothing else
changes. The switch that carries the rules keeps no state, so the answers need a rule of their own, and it has no room
left, which comes first.

## Log
- 2026-11-15 — opened from session #1 of [[boxes-stay-on-mesh]] ([[mesh-home-relay-far-away]]'s closing Log). Daniel
  chose the resolver on the LAN: *"b) Put it on a VLAN that is reachable from every other VLAN, or just the
  House-VLAN"*, then *"b)"*. Priority front carried from [[mesh-home-relay-far-away]].
  - `[R]` What holds today: networks 25, 27, 28 and 36 reach each other on udp/51820 alone and 31 reaches no other
    network (`control/lan/README.md`; ADR-0004 #1); the switch keeps no state, refuses rules past its budget (`-33620`,
    `-33611`; ADR-0004 #3), and #4 kept its last room unspent; every box's LAN side takes the mesh's port alone (ADR-0068
    #6 and #7, read back by #9); a container reaches no private address (ADR-0068); from 36 the router's addresses on
    other networks are filtered, its DNS included, and the router's own address answers DNS over UDP alone, never over
    TCP (ADR-0004 #4).
- 2026-11-15 — Daniel on where the resolver stands, before [[far-relay-worth-it]] was opened: *"i think a cable can
  carry multiple vlans here"* — the agent's reading: switch port 6, the one free port, with a profile carrying the
  estate networks tagged, so each box asks the resolver on its own network and no switch rule is needed (ports 1 and 3
  carry several networks already, `control/lan/README.md`); and *"kopia,nas,msa2,forgebee -> these are the boxes that
  need it right? hesitant to put it on probepis net."* — 25, 27, 28 and 36, where forgebee is with wallbee and nixci,
  and not 31. `[R]` Not read: whether the controller can give a port a profile with a chosen set of networks rather
  than "All", which would also carry the management, guest and 1x networks.
- 2026-11-29 — **dropped** with [[house-resolver]] at the close of session #7 of [[boxes-stay-on-mesh]]: no resolver
  stands on the LAN, so no network needs a door to one ([[far-relay-worth-it]]'s closing Log).
