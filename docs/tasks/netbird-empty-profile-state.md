---
title: A box that lost power while NetBird wrote its profile state never rejoins the mesh
description: "NetBird's client keeps the active profile in active_profile.json; a power cut while it first writes it leaves the file empty, and the 0.71.4 client then refuses to start on every boot — the box stays off the mesh, with no LAN door to repair it through"
area: mesh
type: bug
parent: boxes-stay-on-mesh
status: queued
priority: later
size: 1
adr: "ADR-0004, ADR-0068"
opened: 2026-10-17
---

## What
When a box loses power while the NetBird client is writing its profile state, the file can be left
empty, and the client then refuses to start — on that boot and every boot after. The box is cut off
from the mesh, and since every box takes nothing from the LAN but the mesh's port, the only way back
is its disk on another machine. A power cut must not be able to do that to any box.

## Log
- 2026-10-17 — opened from session #1 of [[probepi]], where it happened (probepi-box's Log has the
  boot record).
  - `[M]` probepi's card, read on nixsurfer: `/var/lib/netbird-mesh/active_profile.json` 0 bytes,
    written on its first boot (2026-03-17 by its unsynced clock) in a run of 21 boots that each reset
    ~20 s in; `config.json` (2001 bytes) beside it intact. Every later boot, the 0.71.4 client
    (stable nixpkgs, `netbird-client-0.71.4-wrapper-mesh`) exited: `FATL
    client/cmd/service_controller.go:66: failed to start daemon: failed to get active profile
    state: failed to read active profile state: unexpected end of JSON input`, restarted until the
    start limit, and `tryboot-health` then read `UNHEALTHY: netbird-mesh.service is not active`.
    Deleting the empty file on the card was the whole repair: the next boot enrolled at once.
  - `[M]` The same reset left `/etc/ssh/ssh_host_rsa_key` 0 bytes beside a whole `.pub`; sshd's
    keygen redoes an empty key, so that one healed itself.
  - `[I]` Not probepi's alone: every box runs a NetBird client with the same state file — the flake
    hosts the unstable overlay's newer client, which may already tolerate it (unread); watchpi and
    probepi stable's 0.71.4.
- 2026-11-15 — joins [[boxes-stay-on-mesh]] as its session #3, from that goal's re-scope (Daniel: *"1-4 as
  recommended"*). `[M]` msa2's sidecars run client 0.82.0 (the canary's `netbird version`, 12:06Z), and `[R]` the
  flake hosts' own client is 0.82.0 by the overlay (ADR-0019); what nixci, forgebee, wallbee and probepi run is
  unread here. Of the boxes the `[I]` above names, watchpi has retired. The failure is read again on today's clients
  before anything is built; [[estate-ups]] will make a cut mid-write rarer, never impossible.
- 2026-11-29 — its priority, the loose end [[probepi-loose-ends]] carried for Daniel since 2026-10-22: in session #24 of
  [[lan-topology-rework]] the agent laid out that Daniel had placed it on 2026-11-15, as session #3 of
  [[boxes-stay-on-mesh]], a `next` goal whose priority its children ride, and proposed keeping that place; Daniel:
  *"6. keep it"*. Read for that call: `[R]` the 0.71.4 client's `GetActiveProfileState`
  (`client/internal/profilemanager/service.go`) writes `active_profile.json` only when it is missing or names no
  profile, and reads it at every other start — so a cut can leave it empty only during a box's first start, or after
  the state directory is made anew; `[M]` probepi still runs 0.71.4 (`netbird-mesh version`, 2026-11-29 10:04Z).
