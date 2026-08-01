# 63. Docker address pools renumbered off the LAN (172.16/12)

- Status: Accepted
- Date: 2026-08-01
- Deciders: Daniel
- Anchors: 0016 (the compose pods whose networks this renumbers), 0045 (games-control's
  live-restore, which makes the landing non-disruptive), 0021 (the reboot-staging this
  un-triggers), 0062 (wallpi, whose wired subnet the squat shadowed)

## Context

msa2 never set `default-address-pools`, so dockerd carved its built-in `192.168.0.0/16`
into per-network /20 bridges that collide with the home LAN: VLAN 1 (`192.168.0.x` —
the Omada controller and gateway), the wifi VLAN (`192.168.35.x`) and wallpi's wired
subnet (`192.168.8.x`). Docker only avoids subnets that are *directly connected* on the
host, so everything reachable via the default gateway was fair game. Consequences
accumulated:

- 2026-06: msa2→nixmain P2P impossible (nixmain's subnet swallowed by a bridge) —
  NetBird permanently relayed; worked around with a temp route for a 1 TB upload.
- 2026-08-01 (omada-stats, #700): the OC200 at `192.168.0.2` resolved onto a bridge
  (msa2 got its own nginx 404 in 2 ms) and `192.168.0.1` was held as a *local* address —
  unfixable by any route. The `/32` host-route workaround beat the bridge for
  host-originated traffic, but on the first post-reap boot it **severed the container
  that happened to hold `.0.2`** (ytqueue's sidecar: conntrack un-NATs replies to dst
  `.0.2`, the `/32` sent them out to the LAN; deaf pod, Management reconnected 5 s
  after `ip route del`). The holder varies per boot, so a boot-reliable `/32` means a
  random pod severed on every boot (#705 closed unmerged for exactly this). The route
  also lived in `networking.interfaces`, which is baked into stage-1 — every edit
  rebuilt the initrd and staged an ADR-0021 reboot.

## Decision

Set `virtualisation.docker.daemon.settings.default-address-pools =
[{ base = "172.16.0.0/12"; size = 24; }]` on msa2 (4096 /24 networks; intersects
neither the mesh `100.94.0.0/16` nor the LAN `192.168.0.0/16`) and recreate every
compose network under it. **No host routes into the LAN exist for reaching LAN hosts** —
they are reached via ordinary routing, full stop. The omada collector drops its `/32`,
and its SNMP target moves to `192.168.0.1` — the router's canonical management address,
now reachable, and durable across msa2 being replugged onto another port/VLAN (a
per-subnet gateway leg would silently stop being ours).

Landing mechanics: `live-restore = true` (already active) means the dockerd restart
keeps containers running; each pod lands on a `172.16.x/24` bridge at its next
stop→start (`ExecStop` is `compose down`, which frees the old network). Executed as one
attended all-pods bounce in a maintenance window on 2026-08-01.

## Consequences

- `192.168.*` is a real LAN address again on msa2: the OC200 and gateway are reachable
  plainly, msa2↔wallpi and msa2↔nixmain can hold direct paths, and the wifi VLAN is
  unshadowed.
- The omada collector needs no route → `networking.interfaces` stays untouched → its
  edits no longer rebuild the initrd or stage reboots.
- **Invariant for review: no docker network on msa2 may ever carry a `192.168.*`
  subnet.** The omada runbook's exit-4 triage is the tripwire that notices a
  regression (the collector's cert pin fails closed against whatever container answers
  in the controller's place).
- Rollback = revert the pools setting + the same bounce; the old subnets return.
