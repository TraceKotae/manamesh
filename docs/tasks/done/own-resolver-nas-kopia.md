---
title: nas and kopia look names up through resolvers of their own
description: "nas and kopia ask the public resolvers their networks hand out; each runs unbound as msa2 does, with the same fallback for NetBird's names, the same line in the deploy health check and the same row"
area: mesh
type: change
parent: boxes-stay-on-mesh
status: done
size: 1
adr: "ADR-0068, ADR-0105, ADR-0021"
opened: 2026-11-29
sessions: 1
closed: 2026-12-01
---

## What

nas and kopia look names up through the public resolvers their networks hand them. Each gets a resolver of its own, as
msa2 does, with the same fallback for NetBird's names and the same safeguards, and the row reads them.

## Done means

nas and kopia look names up through resolvers of their own, and NetBird's clients there draw their relays through them.

## Log
- 2026-11-29 — opened at the close of session #7 of [[boxes-stay-on-mesh]] ([[far-relay-worth-it]]'s closing Log), for
  Daniel's *"3. id say all boxes"* (*"unbound"*); its placement after msa2 is the agent's.
  - `[M]` 2026-11-15: nas asks `1.1.1.1` then `9.9.9.9` and kopia `1.1.1.1` then `8.8.8.8`, from DHCP. `[R]` Neither runs
    systemd-resolved (only msa2 does), and their NetBird agents stay hardened and resolve no mesh names, leaning on
    hosts-file pins (`hosts/msa2/configuration.nix`'s comment; [[investigate-host-mesh-dns]]) — so the fallback for
    NetBird's names may need another shape than msa2's `dns-delegate`.
  - `[M]` 2026-11-29: msa2's agent pairs with both P2P on the LAN; neither was read for its relay. `[R]` kopia has no
    display output — its console needs a graphics card slotted in (ADR-0068 #8).
- 2026-12-01 — **session #11 of [[boxes-stay-on-mesh]] starts**, from NixMain. Daniel's calls on the agent's plan:
  *"1. a"* — the module turns resolved on, msa2's shape unchanged, over unbound as glibc's only server with the agent
  given a `resolv.conf` of its own; *"2. a - its important to stop containers on msa2 that rely on the nas before the
  reboot."* — the reboots right after the landing, kopia then nas; *"3. a"* — the module asserts the polkit dependency
  below rather than turning dhcpcd's hook off; *"4. a"* — the row reads facts each box writes, where msa2 already reads
  their facts; *"5. as recommended."* — the resolver first, the row in a landing of its own after the reboots; *"6. I
  prefer to drill on nas as i dont need to install a gpu first like I would have to do with kopia. Keeping msa2s
  services down while we wait is ok. To make sure nothing on msa2 depends on nas during this time you may just shutdown
  msa2 fully. Im available to manually boot it."*; then, on the drill in two parts — nas's agent restarted once with
  unbound stopped, in nas's reboot window, and the row's red after the second landing — *"a) uptime does not matter. We
  can keep the services or preferrably msa2 as a whole offline"*, *"b) msa2 powered off -> yes and I can just bring it
  back once you tell me."*, *"c) ok"*. The two parts, and msa2 up with its services stopped for the second — the row
  reads nas only through msa2 — are the agent's. What the session read and measured before building:
  - `[M]` nas and kopia, 08:19–08:35Z: glibc asks the lease's pair through openresolv — nas `1.1.1.1 9.9.9.9`, kopia
    `1.1.1.1 8.8.8.8`; no resolved, no unbound, nothing on port 53, no IPv6 default route, no python3; systemd 260.5;
    agents 0.83.2, hardened (`User=netbird-mesh`), connected, their own relays `streamline-de-fra1-8` (nas) and
    `-de-fra1-7` (kopia). Both reach two root servers on tcp/53: VLANs 25 and 27 have the internet egress msa2's 28 has
    (`control/lan/README.md`).
  - `[M]` Their agents try to apply the mesh zone — `hosts` is among its distribution groups — and fail through
    openresolv: `failed to apply DNS host manager update: … applying resolvconf configuration for wt0 interface: exit
    status 1`. Both failed lookups of NetBird's names at 06:15–06:17Z (`lookup relay.netbird.io: no such host`) in the
    same minutes; msa2's own lookup answered at 06:18:37Z, its push to Gatus failing then. The cause was not read.
  - `[M]` msa2's lease names the router, `192.168.28.1`, as DNS, and dhcpcd's push of it into resolved is refused —
    `Failed to set DNS configuration: Access denied`, twice in the boot of 2026-11-29 — `[R]` because polkit is off on
    all three hosts (evaluated), and the rule nixpkgs' dhcpcd module ships for resolved is a polkit rule (26.05). So the
    refusal is what has kept msa2's unbound alone since #9, undeclared. msa2 last booted 2026-11-29, before #9's
    landing: no flake host has booted with unbound yet, so nas's and kopia's boots meet #10's `[I]` first.
  - `[R]` Turning resolved on gives dhcpcd systemd's `resolvconf` for openresolv's, so dhcpcd's unit changes, and
    dhcpcd is one of deploy-pull's `system.switch.inhibitors`: the landing stages on nas and kopia, and `estate-sync`
    says staged — holding every landing — until they reboot. unbound with no resolved leaves dhcpcd's unit as it is
    (evaluated), the way not taken.
  - `[R]` What nas and kopia call as they start goes by IP or by a hosts-file pin — msa2's cache at
    `100.94.12.253:5000`, kopia's repository server, the forge and ntfy pinned, Gatus — and the unbound module swallows
    `unbound-anchor`'s failure (`|| echo "Root anchor updated!"`), so a boot with no WAN still starts unbound.
  - `[R]` The row is msa2's look alone, one push key; `hosts_lan-accept` already reads nas's facts off the tank and
    kopia's from its wt0:8731 server. `manamesh-stop-pods` keeps the hub and ntfy up on msa2, and neither binds
    `/tank` (evaluated).
- 2026-12-01 — **the resolver, built**: `modules/base.nix` turns `modules/own-resolver.nix` on for every host, msa2's
  own line gone; the module turns resolved on, says what a box that ran without it gets («A box that ran without
  resolved», «The lease's servers»), and refuses a box with polkit on unless dhcpcd's hook is off; kopia's comment says
  why the box still gets no mesh names; ADR-0105's amendment of 2026-12-01 records Daniel's calls; the estate map and
  «Relays» name nas and kopia.
  - `[M]` Evaluated on the branch: msa2's system unchanged (`davn2axf…`), nas's and kopia's new; of the switch
    inhibitors, dhcpcd's alone differs, on nas and kopia, and none on msa2.
  - `[M]` Fired at build: `checks.own-resolver-health-line` takes every host from its configuration now — twelve lines,
    kopia's, msa2's and nas's each failing as resolvectl's refusal, the nine containers' as systemd-run's; its guard,
    with base.nix's line set false: `a host runs no resolver of its own …`, the file restored; the polkit assertion on
    nas and on msa2 with polkit on — `Failed assertions: - modules/own-resolver.nix: polkit is on, …` — and both passing
    with `nohook resolv.conf` added.
- 2026-12-01 — **landed staged, then booted: !2048** (`51b5158d`), merged 09:18:12Z, `deploy` at 09:20:25Z; nas and
  kopia staged it (merge-watch: `STAGED`), msa2's system unchanged. The gate built the systems evaluated before.
  - `[M]` kopia, rebooted by its safe stop at 09:24:56Z: dark 65 s by tcp/22, back at 09:26:03Z on the staged generation,
    `running`, no failed unit. Its boot, by the monotonic clock: resolved +6.6 s, unbound +9.0 s, the agent right after
    it, the lease at +13.1 s — `unbound-anchor` ran before the network and the module's `|| echo` printed `Root anchor
    updated!` for its failure, so unbound began on the built-in anchor. resolved asks `127.0.0.1` alone; `enp4s0`
    carries no server and is no default route — dhcpcd's push refused twice (`Access denied`); the delegate `netbird` on
    `127.0.0.1`, with `8.8.8.8 9.9.9.11`. `github.com`, `cache.nixos.org`, `probe.resolver.home.arpa` and
    `api.netbird.io` answered with the cache bypassed, the pins answered, and the agent, connected with 7/7 relays,
    holds `streamline-de-fra1-7` — Frankfurt, drawn through unbound. Its zone was refused as the comment says:
    `failed to apply DNS host manager update: set interface DNS server 100.94.4.51:53: calling command with context,
    err: Permission denied`. No failed lookup in the boot's journal: #10's `[I]` met on kopia, and nothing there asked
    a name before unbound could answer.
  - `[M]` msa2, powered off by its safe stop at 09:26:59Z (Daniel: *"b) msa2 powered off -> yes"*), dark at 09:27:47Z;
    then nas, rebooted at 09:27:59Z: dark 46 s, back at 09:28:51Z on the staged generation with the same reads — unbound
    before the agent, the lease after both, dhcpcd refused twice, `enp3s0` with no server, the delegate on
    `127.0.0.1`, every lookup answered, the agent on `streamline-de-fra1-6`, no failed lookup in the boot's journal —
    and the tank `ONLINE`, `nfs-server` active.
  - `[M]` **The drill, part 1** (Daniel: *"c) ok"*), on nas 09:29:20–09:29:27Z, run as a transient unit whose
    `ExecStopPost` started unbound whatever happened: unbound stopped; the deployed health script `line 9 failed (exit
    1): …/resolvectl query --cache=no … probe.resolver.home.arpa`; `github.com` and `cache.nixos.org` refused
    (`Connection refused` — no public server stands in); `api.netbird.io` and `relay.netbird.io` answered through the
    delegate, now on `8.8.8.8`. The agent, restarted at 09:29:20.3Z, was connected 3.5 s later — management, signal,
    4/4 relays — on `streamline-de-fra1-0`, Frankfurt, drawn through Google. unbound started again at 09:29:24Z, resolved
    reloaded: the health script exit 0, the delegate back on `127.0.0.1`. The window was 4 s; nas's peers were back to
    5/8 (msa2 off) by 09:31Z and no unit failed.
  - `[M]` msa2, powered on by Daniel once nas was back: dark 92 s, answering at 09:32:51Z — its first boot with its own
    unbound, so #10's `[I]` for msa2's host units: resolved +3.7 s, unbound +15.9 s, the agent right after it, the
    lease at +26.1 s; resolved asks `127.0.0.1` alone and wt0 for the mesh zone, `enp3s0` no server (dhcpcd refused
    twice), the delegate on `127.0.0.1`. No public name failed in the boot's journal; the only failed lookups were mesh
    names at +26.4 s — the three ntfy subscribers' `ntfy.manamesh.org` and deploy-pull's first try at
    `forge.manamesh.org` — the class [[investigate-host-mesh-dns]] read at the boot of 2026-11-14 (+24.4 s), before the
    agent has the zone, retried as then. The safe stop's receipt: `prepared in 43.1s — clean`.
  - `[M]` What msa2's power-off left behind: forgebee's and nixci's self-updates, which fetch their repos from msa2's
    GitLab, failed by name while it was away (`FAILED: https://gitlab.manamesh.org/ does not answer (curl exit 7), and
    no press has said it is away`), so `hosts_forgebee` and `hosts_nixci` were red from 09:34Z and 09:37Z — the class
    of [[self-update-gives-up-at-estate-start]], for a power-off no press had announced; GitLab answered again by
    09:39Z, and each clears at its timer's next run.
- 2026-12-01 — **the row, built** (Daniel: *"4. a"*): `modules/mesh-relay-facts.nix` runs `mesh-relay-check facts` on
  nas and kopia every five minutes — the box's lookup with resolved's cache bypassed and its agent's relay, read by the
  look's own code and probe names — and writes them with their `collected_at`, nas's onto the tank beside its
  firewall facts, kopia's under its hubstats server's directory; msa2's look reads both with `--remote` by the roads
  `hosts_lan-accept` reads — the tank through a `cat` killed after 2 s, kopia's server with a 5-s fetch — and judges
  them with the function that judges msa2's own reads, under each box's name and with each box's own unread clocks. A
  document that cannot be read, is another box's, or is older than eleven minutes is that box's `facts` unread, red
  after nine minutes more. The checker moves to `modules/mesh-relay-check/`, beside the probe names both sides share.
  - `[M]` Fired at build: `checks.mesh-relay-check-tests`, 83 tests — the facts a box writes, whole and read back; each
    way another box's document is not read (`file-missing`, `file-hung`, `fetch-failed`, `unparseable` in seven shapes,
    `other-box`, `stale-11m`, `clock-ahead-10m`, `no-collected-at`), held then red by the box's name; another box's
    silent lookup, its agent on Madrid, its agent not drawn yet, its own unread read, findings on msa2 and nas together,
    and the clocks kept apart. The module's refusal on a box that runs docker, fired on msa2's configuration: `Failed
    assertions: - modules/mesh-relay-facts.nix: msa2 runs docker, and the facts read no pods' sidecars, …`.
  - `[M]` Evaluated: the landing trips no switch inhibitor on any of the three boxes (dhcpcd, udevd and dbus the same
    as !2048's), so it goes live everywhere — nas's and kopia's first live switch since their resolver, which runs
    their new health line for real.
- 2026-12-01 — **the row landed and read back; the session's exit met. !2049** (`30e90601`), merged 09:46:37Z; msa2
  applied it at 09:49:24Z, nas at 09:51:13Z, kopia at 09:52:07Z (merge-watch: `LANDED`).
  - `[M]` nas `switched to 30e90601… and healthy` at 09:50:33Z and kopia at 09:52:04Z: their resolver line in the deploy
    health check passed at its first live switch. Their first facts — nas at 09:52:13Z, kopia at 09:53:27Z — each
    `lookup answered`, the agents on `streamline-de-fra1-0` and `-de-fra1-7`; kopia's served on :8731 and fetched from
    msa2. msa2's look at 09:54:00Z: `ok — lookup answered, in 9 of 9 lane-1 containers; 31 near de-fra, …; kopia:
    lookup answered, 1 near, 0 not drawn yet (read 0m ago); nas: lookup answered, 1 near, 0 not drawn yet (read 1m
    ago)`; `mesh_relays` green in Gatus at 09:53:59Z.
  - `[M]` **The drill, part 2 — the row's red.** Daniel: *"a) uptime does not matter. We can keep the services or
    preferrably msa2 as a whole offline"*; msa2 has to stay up to read nas, so its services were stopped instead —
    `manamesh-stop-pods`, 30 stopped, verdict green, 09:54:12–09:54:54Z. On nas, a transient unit whose `ExecStopPost`
    started unbound: unbound stopped at 09:55:00Z and nothing restarted; nas's facts written by hand at 09:55:20Z,
    `lookup SILENT` (`"lookup": false` in the document) with the agent still connected; msa2's look by hand at
    09:55:47Z, `red nas-resolver-silent`, and Gatus held `09:55:46 False nas-resolver-silent` — read from msa2, since
    `status.manamesh.org` is msa2's own container, stopped with the rest. The agent stayed connected through the
    150-s hold (7/8 peers after it); unbound back at 09:57:51Z, resolved reloaded, the facts answering again at
    09:57:54Z. msa2's 30 units started again from the stop's receipt at 09:57:53Z; at 10:02:07Z all 30 active, no failed
    unit, the look `ok` with nas and kopia, and `mesh_relays` green from 10:00:55Z. msa2's own lane-1 containers read
    unread while stopped — held, not pushed, inside the nine minutes. Every Gatus row green again at 10:11:28Z (83):
    the last two, `services_gitlab-registry` and `services_obsidianai-doors`, had met their services still starting or
    stopped, and cleared at their next checks, 10:03:52Z and 10:11:08Z.
  - Closed with session #11: nas and kopia look names up through unbound of their own, their agents drew Frankfurt
    through it, and the row reads both — each part fired once on purpose: the health line by build and by hand, a
    fresh agent through the delegate, the row red. Left as they are, named: nas's and kopia's hosts-file pins
    ([[investigate-host-mesh-dns]], #2); dhcpcd's hook, on while polkit is off (asserted); and the facts, which read no
    pods' sidecars — the boxes in repos of their own run docker, so #12 ([[own-resolver-box-repos]]) extends them.
