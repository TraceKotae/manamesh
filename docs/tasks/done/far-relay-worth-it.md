---
title: Is a far relay now and then worth more machinery?
description: "Now and then a NetBird client is handed a relay in Chicago or Madrid and keeps it until it reconnects, so one service is a fifth of a second slower per round trip for about a day; nothing breaks. Before the estate builds anything against it, Daniel weighs whether that is worth more than knowing when it happens and fixing it by hand"
area: mesh
type: investigate
parent: boxes-stay-on-mesh
status: done
priority: front
size: 1
adr: "ADR-0002, ADR-0068, ADR-0076"
opened: 2026-11-15
sessions: 1
closed: 2026-11-29
---

## What

Now and then a NetBird client is handed a relay server in Chicago or Madrid when it connects, and keeps it until it
connects again; one service is then a fifth of a second slower per round trip for about a day, and nothing breaks.
The estate could accept that, watch for it, fix it by hand or by machine, or build so it cannot happen. This is the
decision of how much that is worth, made with the measurements in hand.

## Done means

Daniel has chosen how the estate answers a far relay, and the goal's later sessions match his choice.

## Log
- 2026-11-15 — opened at Daniel's word, after the close of session #1 of [[boxes-stay-on-mesh]]: *"one more session -
  wether its not worth it to accept a slow relay from time to time. what we are doing right now feels like
  overengineering in hindsight."*, then *"add the table from above with 1-5 to the is it worth it session."* What
  session #1 measured ([[mesh-home-relay-far-away]]'s closing Log has the reads):
  - `[M]` **How often.** About 4% of the draws made through Cloudflare land in Chicago — 13 of the canary's 311
    connects since msa2's boot, 6 of 142 samples — and the draws that stick come when services restart, about 11 a
    night in msa2's backup window. So about every second night one service sits behind Chicago, usually until its next
    restart the night after.
  - `[M]` **How bad.** About 0.2 s more per round trip on the paths that use that relay, roughly half of that client's
    relayed paths (`[R]` a pair uses the relay of the peer whose key sorts higher). On 2026-10-13 GitLab's sign-in page
    took 0.91 s instead of about 0.15 s and the sync worker's passes 7–11 s instead of 1–2 s; nothing failed and nothing
    paged.
  - `[M]` **By hand.** `netbird down && netbird up` inside the client draws again in seconds, its container left
    running; a restart works too — GitLab's took 1 min 54 s on 2026-10-13.
  - `[M]` **Another resolver that passes no subnet only moves the odds.** Mullvad's answers over TLS alone — it
    refuses plain DNS — and asks Route 53 from addresses it places in Madrid (12 of 12 answers) and from one range it
    places in Singapore. Only a resolver that passes the house's subnet on (Google's 8.8.8.8, Quad9's 9.9.9.11) or one
    that asks from the house itself drew Frankfurt every time, 142 times in 142.
  - **The responses, cheapest first** — the agent's table:

    | | Response | What it adds |
    |---|---|---|
    | 1 | Accept it as it is | nothing |
    | 2 | Accept it knowingly: a Gatus row ([[mesh-relay-row]]) shows who sits on a far relay, and a redraw by hand fixes it | one reader, one row |
    | 3 | Automate the redraw | a small watcher; each redraw cuts that client's connections for a few seconds |
    | 4 | Subnet-passing resolvers on the boxes with containers only (msa2, forgebee, wallbee) | one setting per box; Google or Quad9 sees the lookups on purpose, where Cloudflare sees them by accident today |
    | 5 | The house resolver ([[house-resolver]], [[house-resolver-lan-door]], [[boxes-ask-house-resolver]]) | a new box, a tagged cable, an ADR-0068 amendment, DNS changes per box, a backup resolver |

  - The agent's view, not a decision: 2 — a cheap failure signal is worth having whatever else is chosen, and with it a
    far relay is a one-command fix instead of an unexplained slow day; 5 is the over-built end for the harm measured.
- 2026-11-29 — **session #7 of [[boxes-stay-on-mesh]], and Daniel's call**, from NixMain. The premise, two weeks old,
  read again first:
  - `[R]` NetBird is at 0.84.0 upstream (2026-11-27), the estate on 0.82.0. 0.84's picker still keeps the first relay
    to connect from the one URL management hands out (`shared/relay/client/picker.go`, diffed against 0.82.0), and
    `NB_HOME_RELAY_SERVERS` is still the only override (`client/internal/peer/env.go`, unchanged).
  - `[M]` No estate client held Chicago (08:20Z). Eight of msa2's 30 held Madrid — its own agent, the gitlab,
    gitlab-runner, kestra and ntfy sidecars, and the claude, games and hub containers — and so did forgebee's forge
    sidecar. GitLab's and ntfy's sidecars had started in the night's backup window (03:21Z, 03:24Z), the others at
    msa2's restart of 2026-11-28 04:11Z. `claudeusage` read nothing; nas, kopia and probepi were not read.
  - `[M]` The canary's last 28 h, one relay a life (the pick logs at info and the sidecar runs at warn, so read off the
    warning each life's close logs, which names the relay it held): 343 lives, 339 Frankfurt, 4 Madrid in one cluster
    at 18:24–18:47Z on 2026-11-28 — right after msa2's resolved walked its whole built-in list in a blip at
    18:19–18:23Z, staying on whichever answered. From the house, twelve answers each: 9.9.9.11 and 8.8.8.8 Frankfurt
    every time, 1.1.1.1 Frankfurt every time that morning, 9.9.9.9 Madrid every time.
  - `[M]` What a city costs: a TCP connect from msa2 to a relay, median of five, took about 11 ms to Frankfurt, 41 to
    Madrid and 107 to Chicago — about 22, 82 and 214 ms a round trip for two peers in the house.
  - `[R]` `[M]` **Who asks whom.** A pod on msa2 asks msa2's own resolver: Docker asks the servers in the host's own
    `resolv.conf` from the host's side, and a server set as an override from inside the container (moby
    `docker-v29.9.2`, `TransformForIntNS` and `resolver.go`; the canary's `ExtServers: [host(127.0.0.53)]`).
    forgebee, wallbee and nixci set Docker's resolvers to `1.1.1.1, 9.9.9.9` — an override, so asked from inside the
    container (the forge sidecar's `ExtServers: [1.1.1.1 9.9.9.9]`). Each lane-1 container runs a resolved of its
    own, reaches msa2 on the mesh's port alone (ADR-0068 #3), and stays in lane 1 ([[docker-lane-migration]]).
  - `[R]` systemd 260 (msa2 runs 260.5) has `dns-delegate`: one domain's lookups to chosen servers, with no interface.
    nixpkgs' unbound (1.26.2) takes its whole config from Nix and restarts 5 s after a failure; nixpkgs' Technitium
    module (15.6.2) only installs it and opens ports, its settings set through its own console or API
    ([[house-resolver]]'s Log).
  - `[R]` `[M]` **What a box's resolver can cost its SSH.** sshd asks no DNS (`UseDns = false`), but NetBird finds its
    relays and its management by name, at every relay re-dial and every start, and from NixMain every path to a box
    is relayed (msa2 lists `nixmain: Relayed`; nas, kopia, nixci, forgebee and wallbee P2P on the LAN). A box whose
    resolver answers nothing loses its relays at the next re-dial and the mesh at the next restart — what watchpi's
    and wallpi's NetBird did against a server they could not reach ([[watchpi-standby-netbird-dns]],
    [[wallpi-fallback-cable-dns]]) — and with the LAN taking the mesh's port alone, it is then reached at its console.
    The deploy loop's health check rolls back a switch that breaks sshd or the mesh client, not one that breaks
    lookups (`modules/deploy-pull/health.nix`).
  - **The responses laid out again**, the agent's: 1–3 as in the table above; 4 only NetBird's names sent to
    resolvers that pass the house's /24 on (a `dns-delegate`); 5 a resolver on each box; 6 the house resolver; and
    beside them, direct paths between msa2's containers, which ADR-0068 #2 closed.
  - **Daniel's calls, in his words:** *"Lets dig into 5 -> what could forgebee do here?"*; of the containers' direct
    paths, *"File a task for the P2P connection of containers, i want to investigate security first."*
    ([[container-p2p-same-box]], landed as !1970); *"for the resolving: having internal resolvers is the only solution
    that fits my mindset."*; then *"1. per box"*, *"3. id say all boxes"* and *"4. gatus row + behavior as today
    perhaps"*; and, once the worst case of no public fallback was laid out, *"as recommended."* — no public fallback,
    a Gatus row, a line in the deploy health check so a switch that leaves a box unable to look names up rolls back,
    NetBird's own names (`netbird.io`) alone falling back to a public resolver that passes the house's /24 on, so a
    box's own resolver can never take it off the mesh, and probepi's clock in a session of its own.
  - **The software and the order.** Daniel first: *"tbd - whats better here? I have made great experiences with
    technitium"*. The agent recommended unbound — each box's resolver has one narrow job, unbound's config lives in the
    repo like everything else, and it is light enough for nine lane-1 containers, where Technitium on every box would
    leave its settings outside the repo — and advised against holding the resolvers on [[container-p2p-same-box]],
    since its answer changes how containers on one box pair, not how anything looks names up. Daniel: *"unbound, p2p
    investigation starts right after we close, so as the next session of the goal."*
  - **What the goal does now:** [[house-resolver]], [[house-resolver-lan-door]] and [[boxes-ask-house-resolver]]
    dropped; [[own-resolver-msa2]], [[own-resolver-lane1]], [[own-resolver-nas-kopia]], [[own-resolver-box-repos]] and
    [[own-resolver-probepi]] opened, and [[mesh-relay-row]] changed to the row. The facts above that outlive this task
    are in `netbird/README.md`, «Relays».
