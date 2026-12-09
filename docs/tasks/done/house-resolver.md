---
title: A resolver of the house's own answers the estate's lookups from the house's address
description: "A Pi on the house's LAN runs Technitium and looks names up from the root servers itself for the estate's networks alone, so NetBird's relays are drawn for where the house is and no outside resolver sees the estate's lookups — a Raspberry Pi 5 on Raspberry Pi OS or a Raspberry Pi 3 on NixOS, Daniel's call from what Technitium needs"
area: lan
type: change
parent: boxes-stay-on-mesh
status: dropped
priority: front
size: 1
adr: "ADR-0002, ADR-0004, ADR-0068, ADR-0078"
blocked-by: far-relay-worth-it
opened: 2026-11-15
closed: 2026-11-29
---

## What

Every estate box asks a public resolver for names today, and the resolver it asks decides which of NetBird's relay
servers its clients are handed — now and then one in Chicago or Madrid. A small computer in the house runs a DNS server,
Technitium, that looks names up from the root servers itself, so the answers are drawn for where the house is and no
outside company sees the estate's lookups. It answers the estate's networks and nobody else. Whether it is a Raspberry
Pi 5 on Raspberry Pi OS or a Raspberry Pi 3 on NixOS is Daniel's call, from what Technitium needs.

## Done means

The house's resolver answers the estate's networks from the house's own address, and Route 53 hands it Frankfurt.

## Log
- 2026-11-15 — opened from session #1 of [[boxes-stay-on-mesh]], which answered [[mesh-home-relay-far-away]] (its
  closing Log has the reads). Daniel, of the ways laid out there: *"I dont like either design. What about a local
  technitium resolver, perhaps on one of the raspi 5s (running raspios)."* — on the LAN, not on the mesh (*"b)"*), and:
  *"raspi 5, technitium, raspios OR raspi 3, technitium, nixos -> tbd, depending on technitiums needs."* The spare Pis:
  *"there is no more xypi - all of them were wiped and i cannot tell them apart physically"* — so the box is a new one,
  with a name of its own. Priority front carried from [[mesh-home-relay-far-away]] (Daniel, 2026-10-13).
  - `[R]` Technitium, read 2026-11-15: an armv7 CPU or newer and .NET 10 (nixpkgs 15.6.2 builds for aarch64); no
    official RAM floor, 150–300 MB measured by a third party with blocklists and a full cache; its settings live in its
    own folder in an undocumented format, with no file it reads at start, and are set through its HTTP API
    (`/api/settings/set`, with a token); with no forwarder it resolves from the root servers, recursion limited to
    listed networks (`recursion: UseSpecifiedNetworkACL`); QNAME minimisation on by default; DNSSEC validation can be
    switched off; statistics go to disk unless `enableInMemoryStats`. Sources: technitium.com/dns, its `APIDOCS.md`,
    blog.technitium.com (the Linux install).
  - `[R]` The Pi 3 on NixOS has a shape on the estate: probepi is a Raspberry Pi 3 Model B+ on NixOS, running from its
    SD card, U-Boot with the tryboot fallback, its systems prebuilt on msa2 (ADR-0078) — and the Pi lane's inputs stand
    still until the rebuilt press takes the Pis in (ADR-0102's amendment of 2026-11-13). A Pi 3 has no clock of its own,
    so DNSSEC validation would refuse answers after a power cut until its time is set; a Pi 5 has one, with its
    battery. Raspberry Pi OS would make the first estate box neither declared in a repo nor moved by the press — the
    departure was named to Daniel before his call above.
  - Open for the session, the agent's list: one resolver with a second server on each box, or two of the estate's own;
    where it sits — 36, HouseWiFi, where forgebee, wallbee and nixci are, is the agent's reading of Daniel's
    "House-VLAN"; Technitium's settings pushed from the repo through its API, or set by hand; and the ADR.
- 2026-11-15 — waits on [[far-relay-worth-it]], where Daniel weighs whether a slow relay now and then is worth this
  at all (*"what we are doing right now feels like overengineering in hindsight"*).
- 2026-11-29 — **dropped** at the close of session #7 of [[boxes-stay-on-mesh]] ([[far-relay-worth-it]]'s closing Log):
  Daniel chose a resolver on every box over one on the LAN — *"1. per box"*, *"3. id say all boxes"*. `[R]` A box's
  containers reach a resolver only through their host, so a resolver on the LAN would have needed each host's part
  anyway, and the LAN door and a new box beside it. Technitium, which this task named, gave way to unbound for the
  boxes' own resolvers — Daniel: *"unbound"* ([[own-resolver-msa2]]).
