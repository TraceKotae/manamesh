---
title: Every estate box asks the house's resolver, and none a resolver that hides where the house is
description: "msa2 runs on systemd's built-in list and the other boxes on what DHCP hands out, Cloudflare first everywhere; each box asks the house's resolver, with a second server that still shows where the house is, and msa2's lane-1 containers, which reach no private address, ask that second server until each moves to docker"
area: mesh
type: change
parent: boxes-stay-on-mesh
status: dropped
priority: front
size: 1
adr: "ADR-0004, ADR-0068, ADR-0080"
blocked-by: house-resolver-lan-door
opened: 2026-11-15
closed: 2026-11-29
---

## What

Each estate box — msa2, nas, kopia, forgebee, wallbee, nixci and probepi — and every service on them asks the house's
resolver for names, so each NetBird client is handed a relay near the house whenever it connects. A box keeps a second
server for when the resolver is away, one that still tells NetBird's servers where the house is, because NetBird keeps
the servers it read at its start and a box that cannot reach them loses its relays. msa2's lane-1 containers cannot
reach the LAN, so they ask that second server until each moves to docker.

## Done means

Every estate client of NetBird holds a relay in Europe, and so does every path it relays.

## Log
- 2026-11-15 — opened from session #1 of [[boxes-stay-on-mesh]] ([[mesh-home-relay-far-away]]'s closing Log).
  Priority front carried from [[mesh-home-relay-far-away]].
  - `[M]` Who asks whom today: msa2's resolved has no server of its own and runs on systemd's built-in list (Cloudflare,
    Google and Quad9 by turns), its pods through it (NetBird's forwarder → Docker's → msa2's stub, from the host side);
    each lane-1 container runs a resolved of its own on the same list, eight of them on Quad9 since msa2's boot; nas asks
    `1.1.1.1` then `9.9.9.9` and kopia `1.1.1.1` then `8.8.8.8`, from DHCP; wallbee, forgebee and nixci `1.1.1.1` then
    `9.9.9.9`, from NetworkManager, behind NetBird's forwarder; probepi `1.1.1.1` then `9.9.9.9` on its Wi-Fi.
  - `[R]` NetBird reads a box's servers once, at its start, for its own relay, STUN and TURN lookups, and a server it
    cannot reach leaves the relays unreachable until it restarts ([[watchpi-standby-netbird-dns]],
    [[wallpi-fallback-cable-dns]]); `[M]` systemd-resolved stays on whichever server answered — the lane-1 containers on
    Quad9 for a day; `[R]` msa2 drops every call from a container to its host but the mesh's port (ADR-0068, Daniel
    2026-09-29), and a container reaches no private address.
  - `[M]` A second server that shows where the house is: Google (8.8.8.8) and Quad9's 9.9.9.11 pass the house's /24 on,
    and drew Frankfurt at every one of the session's samples (that Log).
  - Daniel's positions in the session, before the resolver of the house's own was chosen: a resolver on the box itself
    *"makes sense"* on msa2 and on forgebee, *"I doubt it does"* on wallbee, *"i dont know"* on probepi.
- 2026-11-29 — **dropped** at the close of session #7 of [[boxes-stay-on-mesh]]: each box asks a resolver of its own
  instead (Daniel: *"1. per box"*, [[far-relay-worth-it]]'s closing Log). Its work moves to [[own-resolver-msa2]],
  [[own-resolver-lane1]], [[own-resolver-nas-kopia]], [[own-resolver-box-repos]] and [[own-resolver-probepi]], and
  its reads of who asks whom are carried there and into [[far-relay-worth-it]]'s closing Log.
