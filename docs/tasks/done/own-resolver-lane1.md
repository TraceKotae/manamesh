---
title: Each of msa2's lane-1 containers looks names up through a resolver of its own
description: "msa2's nine NixOS containers each run a resolver of their own on systemd's built-in list of public servers, and can reach msa2 only on the mesh's port, so msa2's resolver cannot serve them; each runs unbound inside, with the same fallback for NetBird's names and the same row"
area: mesh
type: change
parent: boxes-stay-on-mesh
status: done
size: 1
adr: "ADR-0068, ADR-0080, ADR-0105"
opened: 2026-11-29
sessions: 1
closed: 2026-11-30
---

## What

Nine of msa2's services run as NixOS containers, each with its own lookup on the same list of public servers msa2 used.
They can reach msa2 only on the mesh's port, so msa2's own resolver cannot answer them, and they are staying where they
are. Each container gets a small resolver of its own, built from the same piece of configuration as msa2's, with the
same fallback for NetBird's names, and the row reads them.

## Done means

Each of msa2's lane-1 containers draws its NetBird relay through a resolver of its own.

## Log
- 2026-11-29 — opened at the close of session #7 of [[boxes-stay-on-mesh]] ([[far-relay-worth-it]]'s closing Log), the
  second half of msa2's part of Daniel's *"1. per box"* and *"3. id say all boxes"* (*"unbound"*); its split from
  [[own-resolver-msa2]] and its blocker are the agent's.
  - `[R]` The nine — claude, claudeusage (`app/claude-usage`), dndlog, exit, games, hub, obsidianai, status and vault — each set
    `services.resolved.enable` in their own `app/<svc>/container.nix`, with no shared file between them; a container
    reaches its host on the mesh's port alone (ADR-0068 #3), so Docker's road to the host's resolver does not exist
    for them. They stay in lane 1 ([[docker-lane-migration]]: *"the containers that are little more than nginx stay as
    they are"*).
  - `[M]` claude, games and hub held Madrid on 2026-11-29, drawn at msa2's restart of 2026-11-28; `claudeusage` came
    back unread that day (`netbird-claudeusage status -d` inside it printed no relay; why was not read). exit carries
    the exit node's users' traffic, so its relay is theirs too.
- 2026-11-30 — **session #10 of [[boxes-stay-on-mesh]] starts**, from NixMain. Daniel's calls on the agent's plan:
  *"1. go"* — unbound inside each container from the same module, no door to msa2's (ADR-0068 #3 and ADR-0105 #4
  stand), landed in two steps with claudeusage alone first; *"2. ok"* — msa2's deploy health check asks each container
  that runs the resolver, so a switch that leaves one unable to look names up rolls msa2 back whole; *"3. ok"* — a
  drill on claudeusage, its unbound stopped about 80 s and its client restarted once in the middle; *"4. go
  whenever"* — the second landing, which restarts the other eight, at any hour; then *"go"*. The two steps, the choice
  of claudeusage (on Madrid, so its new draw shows) and the row's way into a container are the agent's. What the
  session read and measured before building:
  - `[M]` msa2, 20:08–20:12Z: none of the nine runs unbound; each one's resolved asks systemd's built-in public list,
    Cloudflare current (`1.0.0.1` or `1.1.1.1`). No container's wt0 carries a DNS server or domain: NetBird programs
    nothing there, which each container's comment does not say (*"is what netbird's DNS integration wants"*) — a
    finding for [[investigate-host-mesh-dns]], logged there.
  - `[M]` The clients' own relays, `status --json` read from the host through `nsenter`: claudeusage and dndlog on
    `streamline-es-mad1-0`, Madrid; claude, exit, games, hub, obsidianai, status and vault on Frankfurt; all nine
    0.83.2, management connected. The entry above's unread claudeusage: its CLI is `netbird-claude-usage`, the client
    named for the service (`netbird/README.md` «Relays»), and it reads.
  - `[R]` `[M]` A landing that changes a container's system restarts the whole container: nixpkgs' `container@` unit
    carries the container's system as a restart trigger (`nixos-containers.nix`, 26.05), all nine keep
    `restartIfChanged = true`, and ntfy's container restarted whole at a landing on 2026-10-12
    ([[landing-restarts-peer-in-netbird-outage]]). So each landing makes the clients it touches draw their relays
    again, through the resolver it brings — and needs NetBird's management up, read by hand before each merge.
  - `[R]` exit: only traffic that arrives on wt0 is steered into the Mullvad tunnel (`app/exit/egress.nix`, the
    `iif wt0` rule); the container's own traffic keeps the main table and leaves by msa2's NAT as every container's
    does, so its unbound asks from the house's address.
  - `[R]` `modules/own-resolver.nix` as #9 left it cannot go into a container: it sets the deploy health check's
    option, which no container has, and orders unbound before `netbird-mesh`, where a container's client is
    `netbird-<client>`. msa2's host has the one client `mesh`, so ordering unbound before every client of the box
    leaves msa2's own unit as it is.
  - `[M]` From the host, `resolvectl query` inside a container answers through `systemd-run -M` and through `nsenter`
    into its mount, network and PID namespaces; without the PID namespace resolved resets the connection. msa2's
    evaluated configuration holds each container's (`config.containers.<name>.config`), so the row and the health
    check take their containers from it. None of the nine binds `/tank`, and all nine start with msa2.
  - `[R]` unbound's unit asks for `CAP_NET_BIND_SERVICE` and `CAP_NET_RAW` alone (nixpkgs 26.05), both in nspawn's
    default set.
- 2026-11-30 — **the first landing, claudeusage alone: !2027** (`1e378c58`), merged 20:55:44Z, msa2 applied it at
  20:58:21Z. `modules/own-resolver.nix` runs inside a container too — unbound before every NetBird client of the system
  it runs in, the deploy health check's line only where deploy-pull exists — and on msa2 asks each container that runs
  it from outside; `mesh_relays` reads each such container from inside. ADR-0105's amendment of 2026-11-30 records it.
  The ways in are the agent's: the row enters a container through its leader's mount, network and PID namespaces, a
  shell there printing the command's exit status on a line of its own (no such line, or 126/127, is unread), no unit
  started inside, the containers read side by side; the health line goes through `systemd-run -M --collect`; a
  container's tokens carry its name.
  - `[M]` Fired at build: every new branch of the look in the suite (62 tests; the sentinel through a real bash; the
    side-by-side read failing on a copy with one worker, `BrokenBarrierError` after 5 s); the container's health line
    where no container runs — `line 5 failed (exit 1): …/systemd-run --machine=claudeusage …` — and the check's own
    red, a vacuous line put in its place: `FAIL: the container claudeusage's resolver line passed where no resolver
    answers`, read back and the file restored.
  - `[M]` On msa2 before the merge request, 20:47–20:51Z: `systemd-run -M` hands back the command's own exit (1, 3; 1
    for a machine that is not there) and `--collect` leaves no failed unit; the sentinel reads `@exit=0`, `@exit=1` for
    a name that does not exist, and nothing when nsenter cannot enter. The branch's system, built there, dry-activated
    against the running one: it would stop and start `container@claudeusage` and nothing else. Its checker by hand, the
    push aimed at a closed port: `red msa2-far-relay-claudeusage-es-mad1 — lookup answered, in 1 of 1 lane-1
    containers; 21 near de-fra`, the far branch on what the client really printed, and claudeusage's journal held no
    line of it. Before the merge: every Gatus row green (83), msa2's agent connected, `api.netbird.io` answering.
  - `[M]` Read back, 20:58Z: msa2 runs the system built and dry-activated before (`7y2z2fmv…`); unbound in claudeusage
    active from 20:58:21Z, no restart; resolved there asks `127.0.0.1` alone, no fallback list, the delegate `netbird`
    on `127.0.0.1` with `8.8.8.8 9.9.9.11` for `~netbird.io`; `github.com`, `cache.nixos.org`,
    `probe.resolver.home.arpa` and `api.netbird.io` answered inside with the cache bypassed; its client connected, 2/2
    peers, its own relay `streamline-de-fra1-6` — Frankfurt, where it held Madrid; deploy-pull `switched to 1e378c58…
    and healthy`, the container's line passing. The row's first look after it, 21:00:58Z, green: `ok — lookup
    answered, in 1 of 1 lane-1 containers; 22 near de-fra`.
  - `[M]` **The drill** (Daniel: *"ok"*), 21:01:27Z to 21:01:51Z, a backstop timer set to start unbound again after
    240 s. With claudeusage's unbound stopped: `github.com` refused inside (`Connection refused` — no public
    fallback), `api.netbird.io` and `relay.netbird.io` answered through the delegate; the deployed health script by
    hand, `line 10 failed (exit 1): …systemd-run --machine=claudeusage … probe.resolver.home.arpa`; a look by hand at
    21:01:48Z, `red msa2-claudeusage-resolver-silent — lookup answered, in 0 of 1 lane-1 containers`, and Gatus held it
    red at 21:01:48Z (UNHEALTHY) and green at 21:01:56Z (HEALTHY). Its client restarted at 21:01:48Z was connected
    three seconds later, 2/2 peers, on `streamline-de-fra1-6`, drawn through the delegate's `8.8.8.8`. unbound started
    again at 21:01:51Z, resolved reloaded by hand put the delegate back on `127.0.0.1`, the health script exited 0 and a
    look said `ok`; no unit failed inside or on msa2. The window was 24 s, not the 80 planned: each step was done
    sooner.
  - `[M]` **What the landing broke.** `services_claude-usage-credential` went red at 20:58:47Z, `reauth_required`, with
    the refresh token present. In claudeusage's boot, `Network is Online` and the meter's start came at 20:58:16Z,
    unbound's start at 20:58:21Z, after its trust anchor's update had waited 5 s for a cable the container gets only
    once its boot is done; the meter's first refresh found no resolver — `NameResolutionError` for
    `api.anthropic.com` — where on its two boots before, with public servers to retry, it read after 12 and 16 s. The
    meter then holds no reading and says `reauth_required` until asked or for three hours: [[claude-usage-startup-misread]],
    opened. A `GET /usage` on its loopback at 21:06:04Z refreshed it; green at 21:07:56Z. The row paged Daniel for an
    expired login that was not.
  - `[R]` The fix is systemd's own rule (systemd.special(7)): a unit that needs name lookups as it starts orders itself
    after `nss-lookup.target`, which unbound starts before (nixpkgs; unbound's own unit says `Before=nss-lookup.target`
    too, and `After=network-online.target`, so ordering unbound before `network-online.target` instead would depart
    from it). Of the nine containers, two call out as they start: the meter and the `claude` door, whose startup
    selftest makes a real request and is repeated only daily (`SELFTEST_INTERVAL`, 86400 s) — the second landing
    would have paged "Claude is down" for a day. Both carry the order in the second landing; obsidianai's mesh names
    are pinned in its hosts file, and the rest proxy to addresses.
  - `[I]` msa2's own host units have the same race at a boot of msa2 (#9's resolver): a host unit that looks a name up
    as it starts, ordered only after `network-online.target`, can meet unbound still starting. Not read here; the
    sessions for nas and kopia (#11) and the box repos (#12) meet it first.
- 2026-11-30 — **the second landing, the other eight: !2030** (`2a8ca781`), merged 21:23:36Z, msa2 applied it at
  21:26:17Z. Each of claude, dndlog, exit, games, hub, obsidianai, status and vault imports the module; msa2 refuses a
  lane-1 container that runs a NetBird client and no resolver of its own; the meter and the `claude` door order
  themselves after `nss-lookup.target`; the lane-1 template, the module, ADR-0105's amendment, the estate map and
  «Relays» say so.
  - `[M]` Fired at build: the refusal, with `status`'s resolver switched off — `Failed assertions: … the lane-1
    container status runs a NetBird client but no resolver of its own …`, read back and the file restored.
  - `[M]` On msa2 before the merge request, 21:10–21:11Z: the branch's system, built there, dry-activated against the
    running one — it would stop and start the nine `container@` units and nothing else. Its checker by hand, the push
    aimed at a closed port: `red msa2-far-relay-dndlog-es-mad1 — lookup answered, in 9 of 9 lane-1 containers; 29 near
    de-fra`, the far branch on a second container's real reads. Before the merge: every Gatus row green (83), NetBird's
    management answering, the estate in sync.
  - `[M]` Read back, 21:26–21:31Z: msa2 runs the system built and dry-activated before (`xfx779aq…`; !2029, landed
    between, had not moved msa2's system); deploy-pull `switched to 2a8ca781… and healthy`, all nine containers' lines
    passing. In each of the nine, started 21:26:12–17Z: unbound active, resolved asking `127.0.0.1`, `github.com`
    answered inside, no failed unit, its client on Frankfurt — claude `de-fra1-2`, claudeusage `-2`, dndlog `-9`, where
    it held Madrid, exit `-8`, games `-7`, hub `-1`, obsidianai `-3`, status `-9`, vault `-0` — each drawn through its own
    unbound: the delegate `netbird` still on `127.0.0.1` in all nine, unbound up in the same second as the client and
    ordered before it. The meter: no failed startup refresh, `/healthz` ok; the `claude` door's startup selftest
    `pass`; the exit's tunnel watch `success`; no failed unit on msa2. The row's looks: 21:26:20Z `ok — lookup
    answered, in 9 of 9 lane-1 containers; 30 near de-fra`, 21:30:24Z the same with the canary starting; every
    service row green since the landing, none of the 83 red.
  - Closed with session #10: each of msa2's lane-1 containers looks names up through unbound of its own and draws its
    relay through it, the row reads every one, and no new lane-1 service can go without. Left open, named:
    [[claude-usage-startup-misread]], the meter reading a failed connection as an expired login; and the `[I]` above —
    msa2's own host units at a boot of msa2 — for #11 and #12 to meet first.
