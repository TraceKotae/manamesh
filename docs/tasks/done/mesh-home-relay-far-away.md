---
title: A peer that draws a NetBird relay in Chicago is reached across the Atlantic until it connects again
description: "A NetBird client is handed its relay when it connects and keeps it: of 194 connects msa2's canary made in one night and morning, seven were given a server in Chicago and the rest one in Frankfurt. On 2026-10-13 GitLab's pod and Jellyfin's container drew one at their nightly restart, and the sync worker and NixMain reached GitLab across the ocean and back, a fifth of a second a round trip, until GitLab was started again that afternoon; nothing on the estate shows which relay a peer has. Daniel would ideally have no server outside Europe in the way"
area: mesh
type: investigate
parent: boxes-stay-on-mesh
status: done
priority: front
size: 1
adr: "ADR-0002, ADR-0004, ADR-0068"
opened: 2026-10-13
sessions: 1
closed: 2026-11-15
---

## What

Where two peers do not reach each other directly, NetBird carries their traffic through one of its
relay servers, and for two workloads on one box that is the estate's posture (ADR-0068). A client is
handed its relay when it connects and keeps it until it connects again. Nearly always that server
stands in Frankfurt; now and then it stands in Chicago, and then some of that peer's paths cross the
Atlantic and back. On 2026-10-13 GitLab's pod and Jellyfin's container had each drawn one at their
restart in the night, and the sync worker's passes took seven to eleven seconds where they took one to
two, until GitLab was started again that afternoon and drew Frankfurt. Nothing broke, and nothing on the estate shows which relay a peer has. Daniel would ideally
have no server outside Europe in the estate's paths, for the latency.

## Done means

The estate's peers use relays in Europe only — or a written answer that names what in NetBird's service stands in the way, and what the estate does instead.

## Log
- 2026-10-13 — opened from session 22 of [[research-silverbullet]], which found it while timing its
  proof ([[silverbullet-twins-own-group]]'s closing Log). Daniel was told; its priority and place are
  his, and it has no parent because NixMain shows the same. What that session measured:
  - `[M]` The worker's records: passes of 2026-10-11 and 2026-10-12 took one to two seconds; the four
    of 2026-10-13 after its pod's restart at 09:53:06Z took 11, 10, 7 and 7 seconds
    (`/var/lib/silverbullet-sync/records/research-de.jsonl`, `started` and `ended`).
  - `[M]` 09:59Z, `netbird status -d` in the worker's sidecar: GitLab's peer `Relayed` through
    `rels://streamline-us-chi1-0.relay.netbird.io:443`; its own relay list two Frankfurt servers and
    that one. In the SilverBullet pod's sidecar, up since 03:52Z: GitLab's peer through
    `streamline-de-fra1-1`. From the worker's seat a TCP connection to GitLab took 0.214 s and TLS was
    done after 0.444 s, three times alike; from the SilverBullet pod's seat a whole `git ls-remote` of
    the twin took 0.32 s.
  - `[M]` 10:01Z, in GitLab's own sidecar (up since 03:21Z): each peer is listed with a relay of its
    own — sixteen peers, fourteen connected — and two of them with the Chicago one,
    `silverbullet-sync` and `nixmain`; every other on `streamline-de-fra1-0` to `-9`. `[I]` So the relay
    a pair uses is one peer's own, and Chicago is the one NetBird gave these two when they last
    connected: the pod at 09:53Z, NixMain at its boot that morning. **(Refuted the same day, in the
    entry below: it is GitLab's own relay, and these two are the peers that reach GitLab through it.)**
  - `[M]` One restart of the worker's pod, 10:00:36Z (`systemctl restart
    manamesh-pod-silverbullet-sync`): its path to ntfy came back on `streamline-de-fra1-0`, its path to
    GitLab on the Chicago relay again, 0.214 s as before. It was not restarted a second time.
  - `[R]` Both pods' peers were `Relayed` before this day too, and that is the estate's known state
    for two pods on one box ([[research-silverbullet]]'s Briefing, "What a fence inside a pod has to
    let out"). NetBird's status page said all systems operational at 09:38Z and at 10:00Z; its
    incident of 2026-10-12 is [[landing-restarts-peer-in-netbird-outage]].
  - `[I]` Not read: how NetBird's client picks its relay and whether its settings can name a region;
    whether the pick moves by itself; which other peers of the estate were on that relay that day.
- 2026-10-13 — Daniel, back on the mesh, of this task: *"give it priority front. Ideally I want to avoid
  non european servers for latency."* The priority is his. The title, the description, the What and the
  Done means were rewritten for his aim and for the correction below; their wording is the agent's.
  **Correction: the entry above names the wrong peer.** The relay in Chicago is the one GitLab's pod
  drew, not the sync worker's and not NixMain's — the agent's inference, refuted by the clients' own logs
  the same day. So restarting the worker's pod could change nothing. What was read, 13:08Z to 13:16Z:
  - `[M]` **A client says which relay it has.** Its log has one line for each time it connects, `chosen
    home Relay server: rels://relay.netbird.io:443, instance URL:
    rels://streamline-us-chi1-0.relay.netbird.io:443, server IP: 152.44.42.25` (client 0.80.0,
    `shared/relay/client/picker.go:71`). For a sidecar it is in `/var/log/netbird/client.log` inside the
    container, for a host's client or a NixOS container's in the journal of its `netbird*` unit. `[I]`
    The client asks the one address and is told a server: nothing in that line is its own choice.
  - `[M]` **Who has what.** msa2's 17 sidecars, its own client and its 12 containers, nas, kopia and
    NixMain: 33 clients, two of them with a server in Chicago — `gitlab-sidecar` since 03:21:15Z
    (`streamline-us-chi1-0`) and the container `jellyfin` since 03:48:21Z (`streamline-us-chi1-2`). The
    sync worker's sidecar has `streamline-de-fra1-6` since its start at 10:00:40Z, and NixMain has
    `streamline-de-fra1-6` too, since 06:27:58Z. Not read: the Pis, nixsurfer, and every phone and laptop.
  - `[M]` **How often.** msa2's canary restarts its sidecar every five minutes
    (`hosts/msa2/meshcanary-reporter.nix`) and its log outlives the container: 194 connects from
    2026-10-12T20:40:37Z to 2026-10-13T13:06:51Z, 187 of them handed one of ten servers in Frankfurt
    (`de-fra1-0` to `-9`, ten to 26 times each) and seven one of six in Chicago (`us-chi1-0` to `-5`) —
    at 23:44Z, 01:13Z, 02:31Z, 04:35Z, 07:30Z, 08:11Z and 10:31Z, spread over the whole span and not one
    bad hour. Frankfurt and Chicago are read off the servers' names, and the fifth of a second agrees.
  - `[M]` **Which paths pay.** In every pair where both clients' logs were read, the pair's relay is
    the own relay of one of the two. From GitLab's sidecar, fourteen peers connected: `nixmain` and
    `silverbullet-sync` through GitLab's server in Chicago, two direct, and the other ten through
    servers in Frankfurt — where read, the other peer's own (ntfy, SilverBullet, obsidianai, kestra).
    From NixMain, 28 peers connected and every one `Relayed`: GitLab through `us-chi1-0`, Jellyfin
    through `us-chi1-2`, the other 26 through Frankfurt. From the worker's seat a TCP connection to
    GitLab took 0.217 s and TLS was done after 0.450 s, three times alike, as in the morning. Not read:
    what decides which of the two relays a pair uses.
  - `[M]` **When a client draws again: at its start.** The three boxes booted on 2026-10-12 between
    20:37Z and 20:41Z. The nightly backup stops a service, copies it and starts it
    (`hosts/msa2/backups.nix`): `kopia-backup-gitlab` stopped GitLab's pod at 03:20:15Z and its client
    drew Chicago at 03:21:15Z; Jellyfin's container was stopped at 03:48:15Z and drew Chicago at
    03:48:21Z. Twelve of msa2's clients started again between 03:08Z and 03:52Z that night. `[I]` So a
    dozen clients draw every night at about one chance in 28 each, a server in Chicago for one of them
    is an ordinary night and not this day's accident, and GitLab's next start draws again.
  - **Not done:** neither GitLab's pod nor Jellyfin's container was restarted for it. **Not read:**
    whether a client can be held to a region, or told to draw again without a restart of its pod;
    whether NetBird's service lets an account say where its relays stand (ADR-0002: NetBird runs them);
    which relay GitLab had before that night.
- 2026-10-13 — **GitLab's pod was started again at Daniel's word, and it drew Frankfurt.** His words:
  *"cleanly restart the gitlab pod and therefore reroll the relay."* All `[M]`:
  - **Before**, 14:07Z to 14:10Z: its relay `streamline-us-chi1-0` since 03:21:15Z. From NixMain a TCP
    connection to GitLab took 0.215 s, TLS was done after 0.44 s and its sign-in page came in 0.91 s,
    three times alike. No CI job container on msa2, no git transfer inside GitLab, no unfinished
    pipeline in any project Daniel's login lists, Sidekiq `0 of 20 busy`.
  - **The restart**: `systemctl restart manamesh-pod-gitlab.service` on msa2, begun 14:14:02.5Z, right
    after `recording-ingest` and the SilverBullet look had each finished a run. The unit's stop is
    `docker-compose down --timeout 120`, the one the nightly backup uses: GitLab's container stopped in
    35 s, Postgres wrote `database system is shut down` at 14:14:04.8Z and, starting, `database system
    was shut down at 2026-10-13 14:14:04 GMT`. The unit returned at 14:14:42Z; NixMain saw 502 at
    14:15:42Z and 200 at 14:15:56Z — GitLab was away for 1 min 54 s.
  - **After**: the client's line at 14:14:42.6Z names `streamline-de-fra1-1`. From the worker's seat a
    connection takes 0.020 s and TLS is done after 0.051 s, where they took 0.217 s and 0.450 s; from
    NixMain 0.021 s, 0.049 s, and the page 0.13 s to 0.17 s. The worker's sidecar and NixMain each list
    GitLab through `streamline-de-fra1-1`.
  - **What it cost**: one failed probe of the `gitlab` row, 14:14:20Z, and two units whose tick fell
    into the gap — nixci's `nixci-self-update` at 14:14:17Z and msa2's `recording-lane-reporter` at
    14:15:17Z ([[unit-script-set-e-lint]] has both). Each was started once more, at 14:20:12Z and
    14:16:54Z, and ended well. `hosts_nixci` said `1-failed-units` once; no row reached the count that
    pages. At 14:21:19Z 76 of 76 rows were green, the look had read the twin at 14:19:19Z, and
    obsidianai's token read its vault's repository and was refused at the twin, as before.
  - **So a start does draw again**, at two minutes of GitLab; `app/gitlab/README.md` has what a
    restart by day takes. Jellyfin's container was not touched and keeps its relay in Chicago until
    it starts again. Still not read: whether a client can draw again without its pod's restart, and
    whether it can be held to Europe.
- 2026-11-15 — read again against today's estate, from nixsurfer, in the re-scope of [[boxes-stay-on-mesh]], which
  makes this task its session #1 (Daniel: *"1-4 as recommended"* — relays in Europe first).
  - `[M]` **The draw has not changed on client 0.82.0** — the sidecars' image (`modules/netbird-sidecar-image.nix`;
    the canary's `netbird version`) and, `[R]` by the flake's overlay, the flake hosts' own client — where October's
    reads were 0.80.0. msa2's canary sidecar connected 240 times
    from its start at 2026-11-14T16:43:23Z to 2026-11-15T12:02:29Z: 227 times it was handed a server in Frankfurt
    (`de-fra1-*`), 5 times one in Madrid (`es-mad1-0`, `-1`, a city October's sample did not have) and 8 times one
    in Chicago (`us-chi1-0`, `-1`, `-3`, `-5`) — at 16:58, 17:30, 19:35 and 21:07Z, then 02:56, 04:30, 05:58 and
    07:52Z, spread over the span. October: 7 in 194.
  - `[M]` **Nobody holds Chicago now** (read 12:06–12:08Z): each of msa2's 30 clients — 17 sidecars, its host agent
    and 12 lane-1 containers — named a server in Frankfurt or Madrid in its last pick. Eight lane-1 containers picked
    `es-mad1-0` within one second at msa2's boot (16:43:21–22Z), while the sidecars, a second or two later, picked
    among Frankfurt's. `[I]` At Madrid's rate, eight alike by chance is out of the question: picks made together are
    not independent, though what ties them is unread, so one bad answer can land on several clients at once.
  - `[M]` Eleven of them picked again between 03:09Z and 03:52Z last night — the sidecars of nextcloud, gitlab,
    matrix, authentik, manyfold, imagegen, craig and silverbullet, and the jellyfin, ntfy and vaultwarden
    containers; `[I]` the backup window's restarts, as on 2026-10-13. At 8 in 240 that is a service on a relay
    across the Atlantic about one night in three, until it starts again — and still nothing on the estate reads which
    relay a peer has (`git grep` for the client's `chosen home Relay server` line, or a relay's name, finds nothing).
  - `[R]` **Why the LAN rework cannot reach it.** ADR-0004 #1 (2026-10-15) lets every estate box's own agent pair
    directly over the LAN, but containers get no direct path at all (ADR-0068, Daniel 2026-08-03), and since
    2026-11-12 Gatus's pod on wallbee reaches every peer but its own host through relays (ADR-0076's amendment;
    Daniel: *"yes we keep it on the relay for now"*). Every service path and the watch-tower's probes ride relays;
    the LAN's direct pairs carry the boxes' own traffic.
  - Not read: Gatus's sidecar on wallbee — nixsurfer holds no host key for wallbee, so ssh refused it — and the
    laptops and phones. Still open from 2026-10-13: whether a client can be held to a region or told to pick again
    without a restart, and whether NetBird's service lets an account say where its relays stand.

- 2026-11-15 — **session #1 of [[boxes-stay-on-mesh]] running**, from NixMain. Daniel: *"Go ahead as described"*; the
  canary experiment below: *"yes lets try it"*; the scope is the estate's devices — *"not the user-devices (nixsurfer
  meglaptop nixmain all friends etc. are not concerned with this)"*; and *"no draft and no support we try on our own
  first"*. Read by 17:08Z:
  - `[M]` **What hands a client its relay: Route 53, by where the asking resolver seems to be.** Management hands
    every client one URL, `rels://relay.netbird.io:443` (one `try to connecting` line per connect in the canary's
    log). That name is a Route 53 zone of its own (`ns-500.awsdns-62.com` and three more): one address an answer,
    TTL 60 s, every address an UpCloud host whose reverse name gives its city, and it honours a client subnet
    (ECS). Its authoritative, asked from the house's address 80 times, answered Frankfurt every time — the ten
    addresses of `streamline-de-fra1-0` to `-9`; given a US subnet it answered New York, a Spanish one Madrid.
  - `[M]` **The resolvers that send it elsewhere** (`whoami.akamai.net`, then Route 53 given that egress as the
    subnet): Cloudflare (1.1.1.1, site fra10) sends no client subnet, so Route 53 sees Cloudflare's own address —
    of five egress ranges seen, four map to Frankfurt and `172.71.245.0/24` to Chicago, 6 times in 6. Quad9
    (9.9.9.9) sends none either, and its range maps to Madrid. Google (8.8.8.8) sends the house's /24: Frankfurt.
  - `[M]` **Who asks whom.** msa2's resolved has no server of its own and runs on systemd 260's built-in fallback
    list — Cloudflare, Google and Quad9 by turns — its current one `1.1.1.1`; its sidecars ask through it
    (NetBird's forwarder → Docker's → msa2's stub). Each lane-1 container runs a resolved of its own on the same
    list: the eight whose current server is `9.9.9.9` all picked `es-mad1-0` at msa2's boot (2026-11-14,
    16:43:21–22Z), the four on `1.1.1.1` Frankfurt at later starts — the `[I]` of 12:06Z above, read. nas asks
    `1.1.1.1` then `9.9.9.9` and kopia `1.1.1.1` then `8.8.8.8`, from DHCP; wallbee, forgebee and nixci ask
    `1.1.1.1` then `9.9.9.9`, from NetworkManager, behind NetBird's forwarder; their host agents run client 0.71.4.
    The canary drew Chicago at 16:54:14Z (`us-chi1-1`, 519 ms from try to pick, where Frankfurt's take 60–70 ms).
  - `[R]` **The override.** Clients 0.82.0 and 0.71.4 read `NB_HOME_RELAY_SERVERS` (`client/internal/peer/env.go`)
    in place of management's list, at connect (0.82.0 `connect.go:444`) and at every relay update
    (`engine.go:1205`); the picker opens up to seven at once and keeps the first to connect
    (`shared/relay/client/picker.go`). NetBird's comment on it: *"Intended for lab/debug scenarios"*.
  - `[R]` **A client draws again mid-life too:** when its home relay drops, the quick reconnect dials
    `relay.netbird.io` afresh (`shared/relay/client/guard.go:150`, `client.go:421`) and logs no new `chosen home`
    line — so a reader of which relay a client holds asks its status, not its log.
  - `[R]` **Which relay a pair uses:** both ends use the home relay of the peer whose WireGuard key sorts higher
    (`preferredRelayServer`, `client/internal/peer/worker_relay.go:130`; `isController`, `conn.go:1042`), so a path
    between two estate peers stays in Europe only if both hold a relay there.
  - **The experiment**, from this landing to the session's closing merge request: at each restart the canary races
    seven relays — `us-chi1-0`, a name that does not exist (`de-fra1-99`), `relay.netbird.io`, `es-mad1-0` and
    `de-fra1-0` to `-2` (`app/meshcanary/compose.yaml`).
- 2026-11-15 — **session #1's answer, and Daniel's call** (the exit of [[boxes-stay-on-mesh]] #1); the entry above has
  the first half. Read or fired this afternoon from NixMain.
  - `[M]` **The pick follows the resolver — fired twice.** In 17:03–17:19Z msa2's resolver answered `relay.netbird.io`
    four times (`resolvectl monitor`), and the canary's four picks connected to exactly those four addresses, in that
    order. And the eight lane-1 containers whose resolver had moved on to Quad9 all picked Madrid at msa2's boot, the
    four still on Cloudflare Frankfurt (above).
  - `[M]` **The resolvers, sampled once a minute** (NixMain, 17:02–19:26Z, 142 rounds; a region from each answer's reverse
    name): the relay zone's own server asked from the house, Google (8.8.8.8) and Quad9's 9.9.9.11 answered
    Frankfurt 142 times in 142 each; Cloudflare's 1.1.1.1 Chicago 6 times and Madrid 4, its 1.0.0.1 Chicago 6 and
    Madrid 3; plain Quad9 (9.9.9.9) Madrid 58 times in 142. The canary since msa2's boot, before the experiment: 311 picks — 292 Frankfurt, 6 Madrid, 13
    Chicago.
  - `[M]` **A client draws again without a restart** — the open question of 2026-10-13: `netbird down` and `netbird up`
    in the canary at 17:19:53Z made a new pick at 17:19:54Z (Chicago, as it fell), the container's start unchanged.
  - `[M]` **The override, fired on the canary** (!1676, 17:24:39Z to 19:22Z, 26 connects): every connect tried all
    seven at once and kept a Frankfurt server (first a listed one 14 times, `relay.netbird.io` 12 times, each time on a Frankfurt answer; it
    answered Madrid once, came in 119 ms behind and lost); Madrid connected about 120 ms after the winner and Chicago
    0.4 to 1.9 s after it, each closed; the name that does not exist failed its lookup within 40 ms and was skipped — and the
    route manager logged an error for it at every connect, so a list may hold live names only. The probe stayed green
    (25 ticks), but for the one tick the landing's pod restart cost at 17:24:38Z (`canary-restart-failed`).
  - `[R]` **What stands in the way of a relay of the estate's own.** A NetBird relay accepts only tokens signed with the
    secret its management holds (`relay/cmd/root.go:62`, `:187`; `relay/server/handshake.go:116`); NetBird Cloud signs
    with its own and offers an account no relay of its own — its docs have external relays for self-hosted and
    commercial-license setups only, and a forum request for exactly this (2026-07-21) closed unanswered — and a relay
    needs a port open to the internet. Not without self-hosting the whole control plane (ADR-0002's deferred
    alternative).
  - `[R]` NetBird's docs call its relay pool geo-distributed and say to allow `*.relay.netbird.io` "so the relay fallback
    survives rotation of the geo-distributed relay pool"; `NB_HOME_RELAY_SERVERS` is not on their list of client
    variables (updated 2026-11-13), and the source calls it a lab/debug knob.
  - **The ways laid out**, the agent's: A, every box declares resolvers that pass the house's /24 on (Google, Quad9's
    9.9.9.11) — an outside company chosen on purpose; A', a resolver on each box (unbound) — no outside company, one on
    every box; B, the override list — fired, but undocumented, a lab knob, and a hand-kept list of servers in a pool
    NetBird rotates; C, a guard that draws again — the symptom alone; D, a relay of the estate's own — blocked, above.
    The agent recommended A with a Gatus row.
  - **Daniel:** *"I dont like either design."* He asked after a resolver of the house's own, Technitium: (a) on the mesh,
    the boxes first connecting through whatever relay and switching once they reach it, or (b) on a VLAN every other
    VLAN reaches, or the "House-VLAN". The agent's answers: (a) no path found — a client picks its relay before it brings
    the mesh up (`client/internal/connect.go:475`, before `:483` and `:499`), so no pick made by connecting can reach a
    resolver on the mesh, and the one pick made with the mesh up, after a relay drop, cannot be called; the only way
    through feeds the override from it, and then it adds nothing to B. (b) works for the boxes, at a price: DNS let
    through a full and stateless switch from 25, 27, 28 and 31, both ways; the resolver's own LAN door, an exception to
    ADR-0068 #6 and #7; a second server on every box, because NetBird keeps the servers it read at its start
    ([[watchpi-standby-netbird-dns]]); msa2's lane-1 containers on that second server until docker, since they reach
    no private address; and a declared server for msa2, which takes none from DHCP. Raspberry Pi OS was named as the
    first estate box outside the repo and the press.
  - **Daniel's call:** *"b) raspi 5, technitium, raspios OR raspi 3, technitium, nixos -> tbd, depending on technitiums
    needs."* What Technitium needs is in [[house-resolver]]'s Log; the spare Pis *"were wiped and i cannot tell them
    apart physically"*. The build is sessions #4 to #6 of the goal (*"4. ok"*): [[house-resolver]],
    [[house-resolver-lan-door]], [[boxes-ask-house-resolver]] and [[mesh-relay-row]]. This task closes on its answer —
    the second half of its Done means: what in NetBird's service stands in the way, and what the estate does instead;
    the outcome, relays in Europe, is #6's.
  - The canary's list comes out with this merge request; how a client gets its relay, how to read it and how to make it
    draw again stand in `netbird/README.md`, "Relays".
