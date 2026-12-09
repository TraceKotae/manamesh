---
title: The boxes join the mesh reliably, by the nearest path
description: "A NetBird client can be handed a relay in Chicago and keep it, the records misstate which hosts and pods resolve mesh names, and a power cut while NetBird writes its state can keep a box off the mesh for good"
type: goal
status: queued
area: mesh
priority: next
opened: 2026-10-26
---

## What

Every box and service reaches the others over the NetBird mesh, and three things about how they
get onto it are left to chance or misdescribed: a client can be handed a relay server across the
Atlantic and keep it, the records misstate which hosts and containers can look up mesh names, and
a box that loses power while NetBird writes its state can stay off the mesh at every boot after.
This arc makes every box join reliably, by the nearest path, and describes it truly.

## Briefing
- `[M]` **The resolver a box asks decides the relay its NetBird clients draw.** NetBird hands every client one URL,
  `rels://relay.netbird.io:443`, which Route 53 answers by where the asking resolver seems to be; asked from the house's
  own address it answers Frankfurt. Cloudflare and plain Quad9 hide the house and sometimes draw Chicago or Madrid;
  Google and Quad9's 9.9.9.11 pass the house's /24 on and draw Frankfurt. How it works and how to read it:
  `netbird/README.md`, "Relays"; the measurements: [[mesh-home-relay-far-away]]'s Log.
- `[R]` **That resolver has to answer without the mesh:** a client picks its relay before it brings the mesh up
  (`client/internal/connect.go:475` before `:499`, client 0.82.0), and picks again when its relay connection drops.
- `[R]` **NetBird reads a box's DNS servers once, at its start**, for its own relay, STUN and TURN lookups, and a server
  it cannot reach leaves the relays unreachable until it restarts ([[watchpi-standby-netbird-dns]],
  [[wallpi-fallback-cable-dns]]). `[M]` systemd-resolved stays on whichever server answered: msa2's lane-1 containers
  on Quad9 for a day.
- `[R]` **The LAN:** estate networks reach each other on the mesh's port alone, through a switch that keeps no state and
  has no rule room left (ADR-0004 #1, #3); every box's LAN side takes the mesh's port alone (ADR-0068 #6, #7, #9);
  containers reach no private address, and msa2 drops every container's call to its host but the mesh's port (ADR-0068).
- `[R]` **Containers reach a resolver only through their host.** Docker asks the servers in the host's own
  `resolv.conf` from the host's side and an override from inside the container (moby `docker-v29.9.2`): the pods on
  msa2, wallbee and forgebee and nixci's gate jobs ask their box's resolver (`host(127.0.0.53)`), and no box sets
  Docker's own servers, which estate-lib's `own-resolver.nix` refuses since #15; each of msa2's lane-1 containers runs a
  resolved of its own and reaches msa2 on the mesh's port alone (ADR-0068 #3).
- `[R]` `[M]` **A box's own resolver can take it off the mesh.** NetBird finds its relays and its management by name, at
  every relay re-dial and every start; from NixMain every path to a box is relayed (2026-11-29), and the LAN takes the
  mesh's port alone — so a box that cannot resolve NetBird's names is reached at its console. Hence NetBird's names
  alone keep a public fallback. `[M]` What a relay costs two peers in the house: about 22 ms a round trip through
  Frankfurt, 82 through Madrid and 214 through Chicago (2026-11-29).
- Daniel's direction, 2026-11-29 ([[far-relay-worth-it]]'s closing Log): internal resolvers — *"the only solution that
  fits my mindset"* — unbound on every box (*"1. per box"*, *"3. id say all boxes"*, *"unbound"*), with no public
  fallback but for NetBird's own names, a Gatus row and a line in the deploy health check (*"as recommended."*). It
  replaces 2026-11-15's resolver of the house's own on the LAN, dropped with its tasks; the decision record ships with
  the first box's resolver, #9.
- `[M]` **Turning resolved on can stage a landing.** On nas and kopia it gave dhcpcd systemd's `resolvconf` for
  openresolv's, so dhcpcd's unit changed — one of deploy-pull's switch inhibitors — and each box took the landing at a
  reboot ([[own-resolver-nas-kopia]]). Evaluate a box's switch inhibitors before its resolver lands.
- `[R]` `[M]` **resolved keeps the lease's servers out only while polkit is off:** dhcpcd hands them to resolved, which
  refuses (`Access denied`) without polkit; estate-lib's `own-resolver.nix` refuses a box with polkit on unless dhcpcd's
  hook is off (`nohook resolv.conf`). A box that runs polkit — a desktop, a kiosk — needs the hook off.
- `[R]` **NetworkManager is not refused:** NixOS's resolved module asks it to hand resolved each connection's servers
  (`networking.networkmanager.dns = "systemd-resolved"`, 26.05), it does so beside any `dns=` mode while `[main]
  systemd-resolved` is true (NetworkManager.conf(5), 1.56.0), and resolved takes them from it as root. The module sets
  `dns=none` and `systemd-resolved=false` on a box that runs it — forgebee, wallbee and nixci do — and refuses one that
  forces either back.
- `[R]` **The resolver, the facts and the look live in estate-lib** since #12 (ADR-0096): `own-resolver.nix`,
  `mesh-relay-facts.nix`, `mesh-relay-check/`. estate-lib holds no address — its gate's `no-addresses` refuses any
  dotted quad outside its README — so each repo hands in the loopback, its block, the public pair and the mesh's zone;
  manamesh's are `modules/own-resolver.nix` and `modules/base.nix`. The row reads a box msa2 cannot ask through facts the
  box writes: its lookup, its agent's relay and, on a box that runs docker, each running pod's sidecar's — on the boxes
  in repos of their own into `/run/lan-facts`, which their facts server serves on wt0:8733, open to msa2 alone.
- `[R]` **A box in a repo of its own switches live, with no health check and no rollback** (estate-lib's
  `self-update.nix`), and stages only on the press's marker. Its agent was the box's resolver and picks how it programs
  DNS at its start, and on a box with pods dropping Docker's pin restarts every pod — so it takes its resolver staged,
  at a reboot its lane sends, and only the row shows its resolver failing (ADR-0105's amendment of 2026-12-01).
- `[R]` `[M]` **The time servers' names skip the signature check, and no other name does** (ADR-0105's amendment of
  2026-12-04): unbound holds every signature's dates against the box's clock, with a day's grace, and a box finds its
  time servers by name — so estate-lib's `own-resolver.nix` hands unbound the names timesyncd asks for as
  `domain-insecure`, where timesyncd runs (no container). probepi, which has no clock chip, woke five days behind after a
  power cut and was on the mesh 49 s after the power returned, NTP setting its clock through unbound at +63 s
  (2026-12-04). msa2, nas, kopia and probepi carry it; nixci, wallbee and forgebee at their pins' next move.
- `[M]` **A refusal moves NetBird's names to the public fallback too, not only silence:** with unbound up and refusing
  (probepi's clock five days behind), resolved sent NetBird's names to `8.8.8.8` and stayed there until its next reload
  (2026-12-04) — the road `systemd 260.5`'s source gives a SERVFAIL with no EDE code, which unbound sends none of.
- `[R]` **A container on Docker's default bridge cannot ask its host's resolver:** Docker drops a loopback server there
  and falls back to Google's pair (moby 29.9.3, `TransformForLegacyNw`) — so each of nixci's gate jobs runs on a network
  of its own since #15 (`FF_NETWORK_PER_BUILD` in the runner's `[runners.feature_flags]`), and the row cannot see a
  container that rides it ([[nixci-gate-jobs-own-resolver]]).

## Sessions
### 1 · Relays in Europe, or what stands in the way — done
tasks: [[mesh-home-relay-far-away]]
kind: plan
exit: a written answer in the task's Log — what hands a client its relay, and each way to keep the estate's peers on servers in Europe with what it costs, each claim fired once — for Daniel's call
record: answered 2026-11-15 — the resolver a box asks decides the relay, and Daniel chose a resolver of the house's own; see [[mesh-home-relay-far-away]]'s Log (closed).
### 7 · Is a far relay now and then worth more machinery? — done
tasks: [[far-relay-worth-it]]
kind: plan
exit: Daniel's call among the responses in the task's Log, and sessions #4 to #6 kept, changed or dropped to match
record: answered 2026-11-29 — unbound on every box, internal but for NetBird's own names; see [[far-relay-worth-it]]'s closing Log.
### 4 · A resolver of the house's own — dropped
tasks: [[house-resolver]]
kind: attend
precondition: Daniel puts the Pi he chooses on the house's network
exit: a Pi on the house's LAN runs Technitium, looking names up from the root servers itself for the estate's networks alone, and Route 53 hands it Frankfurt
record: dropped 2026-11-29 at #7's close — a resolver on every box instead (Daniel); see [[far-relay-worth-it]]'s closing Log.
### 5 · The LAN lets every box ask it — dropped
tasks: [[house-resolver-lan-door]]
kind: attend
precondition: Daniel at the controller's settings
exit: every estate box's network reaches the house's resolver for DNS and for nothing new, read back from each box
record: dropped 2026-11-29 with #4 — no resolver on the LAN, so no door to one.
### 6 · Every box asks it, and a row says which relay each client holds — dropped
tasks: [[boxes-ask-house-resolver]], [[mesh-relay-row]]
kind: build
exit: every estate box and service asks the house's resolver, every estate client of NetBird holds a relay in Europe, and a Gatus row reds one that does not
record: dropped 2026-11-29 with #4 — each box asks a resolver of its own, #9 to #13; the row is [[mesh-relay-row]], in #9.
### 8 · Is it safe for msa2's containers to reach each other directly? — done
tasks: [[container-p2p-same-box]]
kind: plan
exit: Daniel's call, with the security read in hand, on whether workloads on one box may reach each other on the mesh's port
record: answered 2026-11-29 — relayed stays (Daniel); see [[container-p2p-same-box]]'s closing Log.
### 9 · msa2 looks names up through a resolver of its own — done
tasks: [[own-resolver-msa2]], [[mesh-relay-row]]
kind: build
exit: msa2 and its pods look names up through msa2's own resolver, and a resolver that stops answering turns a Gatus row red, is rolled back at a switch and cannot take the box off the mesh — each fired once on purpose
record: landed 2026-11-30 — !2018 (the row), !2020 (a client still logging in is starting) and !2022 (the resolver, ADR-0105), read back on msa2 and drilled with unbound stopped; see [[own-resolver-msa2]]'s and [[mesh-relay-row]]'s closing Logs.
### 10 · msa2's lane-1 containers do too — done
tasks: [[own-resolver-lane1]]
kind: build
exit: each of msa2's lane-1 containers looks names up through a resolver of its own, and the row reads it
record: landed 2026-11-30 — !2027 (claudeusage) and !2030 (the other eight, the refusal and the startup order), read back on msa2 and drilled on claudeusage; see [[own-resolver-lane1]]'s closing Log.
### 11 · nas and kopia do too — done
tasks: [[own-resolver-nas-kopia]]
kind: build
exit: nas and kopia look names up through resolvers of their own, and the row reads them
record: landed 2026-12-01 — !2048 (the resolver, staged, then kopia and nas rebooted onto it, msa2 powered off for nas's) and !2049 (the row reads both), drilled on nas; see [[own-resolver-nas-kopia]]'s closing Log.
### 12 · The resolver in estate-lib, and nixci does too — done
tasks: [[own-resolver-box-repos]] (part 1 of 2)
kind: build
exit: the resolver, the facts and the look run from estate-lib, and nixci looks names up through a resolver of its own, which the row reads
record: landed 2026-12-01 — estate-lib !40, manamesh !2061 (the move) and !2062 (the row reads nixci), nixci !105 staged and booted at its lane's word, read back and drilled on nixci; see [[own-resolver-box-repos]]'s Log.
### 14 · wallbee and forgebee do too, and their pods — done
tasks: [[own-resolver-box-repos]] (part 2 of 2)
kind: build
exit: wallbee and forgebee and their pods look names up through resolvers of their own, and the row reads them
record: landed 2026-12-01 — wallbee !54 and forgebee !46 staged and booted at their lane's word, manamesh !2066 (the row reads both), read back on each box and inside each pod, and drilled on forgebee; see [[own-resolver-box-repos]]'s Log (closed).
### 15 · nixci's gate jobs do too — done
tasks: [[nixci-gate-jobs-own-resolver]]
kind: build
exit: nixci's gate jobs look names up through nixci's resolver, every gate on nixci is green on their new networks, and a box that runs the resolver cannot set Docker's own servers
record: landed 2026-12-04 — estate-lib !47 (the refusal), nixci !109 (a network of its own for every job) and !110 (Docker's pin and the runner's host pins gone), wallbee !60 and forgebee !54 (the refusal's pin), read inside the jobs, every gate on nixci green on the final setup; see [[nixci-gate-jobs-own-resolver]]'s closing Log.
### 13 · probepi keeps its time, then does too — done
tasks: [[own-resolver-probepi]]
kind: build
exit: probepi rejoins the mesh by itself after a power cut and looks names up through a resolver of its own, and the row reads it
record: landed 2026-12-04 — estate-lib !49 (the time servers' names skip the signature check), probepi !46 (its resolver, taken at its own trial boot) and manamesh !2115 (the row reads it; msa2, nas and kopia take the rule); the row's red and a power cut with its clock five days behind fired on probepi; see [[own-resolver-probepi]]'s closing Log.
### 2 · The records say who resolves mesh names — planned
tasks: [[investigate-host-mesh-dns]]
kind: build
exit: every record and comment that says who resolves mesh names says what the estate does, each pinned address says why it is there, and why msa2's resolver has no upstream of its own is answered
### 3 · A power cut cannot keep a box off the mesh — planned
tasks: [[netbird-empty-profile-state]]
kind: build
exit: a NetBird whose profile state was left empty starts and rejoins the mesh by itself on every box, fired once on purpose

## Log
- 2026-10-26 — opened as intent, with no sessions, at Daniel's call in the board-overview session
  (*"Intent goals now"*; [[press-runs-itself]]'s Log has the session). Its tasks, re-parented
  here: [[mesh-home-relay-far-away]], [[investigate-host-mesh-dns]], [[host-dhcp-robust]],
  [[reaper-not-on-mesh]]. The grouping and the wording are the agent's; sessions are designed
  when a session picks the goal up.
- 2026-11-15 — re-shaped by the triage of the old investigations (Daniel: *"proceed as recommended"*):
  [[host-dhcp-robust]] closed — the restart class is machinery now — and [[investigate-host-mesh-dns]] rescoped to
  correcting the records; [[reaper-not-on-mesh]] had closed on 2026-11-08 (dropped). The What and the description
  now say what is left.
- 2026-11-15 — the goal's sessions, from a re-scope session on nixsurfer that the triage's entry above landed in the
  middle of; Daniel took the agent's four proposals (*"1-4 as recommended"*). **Relays in Europe come first** (#1),
  because nothing else on the estate will move them: the LAN rework let the boxes' own agents pair directly
  (ADR-0004 #1), while containers and the watch-tower stay on relays by decision (ADR-0068; ADR-0076's amendment of
  2026-11-12) — the reads are in [[mesh-home-relay-far-away]]'s Log. [[netbird-empty-profile-state]] joins as #3,
  its premise to be read again on today's clients first. The order of #2 and #3 is the agent's. The triage had
  already done two of the four: [[host-dhcp-robust]] closed — with the router-agnostic invariant handed to
  [[lan-rework-finish]], to be read back with Daniel and written there, where this session had proposed writing it
  before the close; left as the triage set it, and Daniel told — and the DNS task kept here as the records'
  correction, so the other home offered for it, a check in each [[docker-lane-migration]] session, went with the
  name-leak fix the triage set aside.
- 2026-11-15 — **session #1 done**, from NixMain (Daniel: *"Go ahead as described"*); the answer is in
  [[mesh-home-relay-far-away]]'s closing Log: the resolver a box asks decides the relay its clients draw. Of the ways
  laid out, Daniel: *"I dont like either design"*, then a resolver of the house's own, Technitium on a Pi on the LAN —
  *"b) raspi 5, technitium, raspios OR raspi 3, technitium, nixos -> tbd, depending on technitiums needs."* Sessions #4
  to #6 are the agent's proposal, which Daniel took (*"4. ok"*), placed ahead of #2 and #3; their titles, exits and
  tasks — [[house-resolver]], [[house-resolver-lan-door]], [[boxes-ask-house-resolver]], [[mesh-relay-row]] — are the
  agent's wording. #2 corrects the records of who resolves mesh names, so it comes after #6, which gives msa2's
  resolver a server of its own; the "why" of #2's exit still stands. The canary's experiment came out in this close.
- 2026-11-15 — **#7 added ahead of #4**, at Daniel's word after #1's close: *"one more session - wether its not worth it
  to accept a slow relay from time to time. what we are doing right now feels like overengineering in hindsight."*, and
  *"add the table from above with 1-5 to the is it worth it session."* The measurements, a check of Mullvad's resolver
  and the table are in [[far-relay-worth-it]]'s Log. [[house-resolver]] now waits on it, so #4 to #6 stand until
  Daniel's call — the ordering is the agent's. The placement session the agent had offered, a tagged cable on switch
  port 6, was not added; Daniel's positions on it are in [[house-resolver-lan-door]]'s Log.
- 2026-11-23 — [[landing-restarts-peer-in-netbird-outage]] joins from [[press-runs-itself]], superseded that day by [[press-refinements]], on no session yet: a
  landing that restarts a peer while NetBird's management is down leaves it off the mesh — the agent's placement, taken with Daniel's *"Your points are good."*
- 2026-11-29 — [[container-p2p-same-box]] joins on no session yet, from session #7's discussion: msa2's containers
  reaching each other directly on the mesh's port, which ADR-0068 #2 closed — Daniel: *"File a task for the P2P
  connection of containers, i want to investigate security first."* The placement under this goal is the agent's.
- 2026-11-29 — **session #7 done**, from NixMain; the reads and Daniel's calls are in [[far-relay-worth-it]]'s closing
  Log. Daniel: *"having internal resolvers is the only solution that fits my mindset"*, *"1. per box"*, *"3. id say all
  boxes"*, *"unbound"*, for a resolver that is down *"as recommended."*, and *"p2p investigation starts right after we
  close, so as the next session of the goal."* — so [[container-p2p-same-box]] is #8. #4 to #6 are dropped with
  [[house-resolver]], [[house-resolver-lan-door]] and [[boxes-ask-house-resolver]]. #9 to #13 and their tasks —
  [[own-resolver-msa2]], [[own-resolver-lane1]], [[own-resolver-nas-kopia]], [[own-resolver-box-repos]] and
  [[own-resolver-probepi]] — with [[mesh-relay-row]]'s new What, their split, order and blockers, are the agent's
  proposal; #2 and #3 keep their place after them.
- 2026-11-29 — **session #8 done**, from NixMain; the read and Daniel's call are in [[container-p2p-same-box]]'s Log.
  Narrowed by Daniel to reach, the read found a door on the mesh's port safe with every workload on its own network —
  no service its policy does not grant becomes reachable, and a client's port answers no stranger — and unsafe as one
  network shared by every sidecar. Asked what it would buy, the numbers showed the busy pairs already direct and the
  20 relayed ones quiet. Daniel: *"1. relayed"*. The goal's order is unchanged: #9 is next. What outlives the read is
  in `netbird/README.md`, «What answers on a client's port».
- 2026-11-30 — **session #9 starts**, from NixMain. Daniel's calls on the agent's plan are in [[own-resolver-msa2]]'s
  Log: *"1 as recommended then."* (unbound as a NixOS service on the host), *"a"*, *"ok"*, *"as recommended"*,
  *"only frankfurt."*, then *"go"*.
- 2026-11-30 — **session #9 done**, from NixMain: msa2 and its pods look names up through unbound of msa2's own, and
  NetBird's names alone fall back to Google and Quad9's 9.9.9.11 (ADR-0105); `mesh_relays` reds a silent lookup or a
  relay outside Frankfurt. Each part of the exit fired once on purpose — the row red, the health line red by hand and
  green at the landing, a fresh peer on the mesh with unbound stopped — read in [[own-resolver-msa2]]'s closing Log.
  #10, msa2's lane-1 containers, is next.
- 2026-11-30 — **session #10 starts**, from NixMain. Daniel's calls on the agent's plan are in [[own-resolver-lane1]]'s
  Log: *"1. go"*, *"2. ok"*, *"3. ok"*, *"4. go whenever"*, then *"go"*.
- 2026-11-30 — **session #10 done**, from NixMain: each of msa2's nine lane-1 containers looks names up through unbound
  of its own, from msa2's module, and drew its relay through it — all nine on Frankfurt, dndlog and claudeusage off
  Madrid; msa2's health check asks each and `mesh_relays` reads each; msa2 refuses a lane-1 container without one. The
  first landing broke claude-usage's meter for nine minutes — its startup lookup met its container's unbound still
  starting — and the two units that call out as they start now wait for `nss-lookup.target`; the meter's misreading
  is [[claude-usage-startup-misread]]. The reads are in [[own-resolver-lane1]]'s closing Log. #11, nas and kopia, is
  next.
- 2026-12-01 — **session #11 starts**, from NixMain. Daniel's calls on the agent's plan are in
  [[own-resolver-nas-kopia]]'s Log: *"1. a"*, *"2. a"*, *"3. a"*, *"4. a"*, *"5. as recommended."*, the drill on nas
  (*"6."*), then *"a)"*, *"b) msa2 powered off -> yes"*, *"c) ok"*.
- 2026-12-01 — **session #11 done**, from NixMain: nas and kopia look names up through unbound of their own, with the
  resolved the module brings (ADR-0105's amendment of 2026-12-01); their agents drew Frankfurt through it, and
  `mesh_relays` reads both from facts each writes where msa2 reads its facts. The resolver's landing staged both boxes
  and owed each a reboot: kopia, then nas with msa2 powered off first — msa2's own boot after it was its first with its
  own unbound, and no public lookup failed at it. The drill on nas fired the health line, a fresh agent back on the mesh
  through the delegate in 3.5 s, and the row red. #12, the boxes in repos of their own, is next.
- 2026-12-01 — **session #12 starts**, from NixMain. Daniel's calls on the agent's plan are in
  [[own-resolver-box-repos]]'s Log: *"1. a as recommended"*, *"2. as recommended."*, *"3. a as recommended"*,
  *"4. a as recommended"*, then *"go"*. #12 is now the move into estate-lib and nixci; wallbee and forgebee are #14 and
  nixci's gate jobs #15, with [[nixci-gate-jobs-own-resolver]] — the split is Daniel's call, their order the agent's.
- 2026-12-01 — **session #12 done**, from NixMain: estate-lib holds the resolver, the facts and the look, each repo
  handing in its addresses — the agent's plan had the public pair in estate-lib, which its rule refuses — and NetworkManager
  hands resolved nothing, since NixOS's own resolved module asks it to; msa2, nas and kopia run them from there with only
  the checker moved in their systems. nixci took its resolver staged and at its lane's reboot, 34 s dark; it answers every
  name through unbound, its agent holds Frankfurt, and the row reads it — fired red once with unbound stopped, a fresh
  agent back through the delegate in about 3 s. #14, wallbee and forgebee, is next.
- 2026-12-01 — **session #14 starts**, from NixMain. Daniel's calls on the agent's plan are in
  [[own-resolver-box-repos]]'s Log: *"1. a"*, *"2. a"*, *"3. b + a"*, then *"go"*. The third adds to #15: estate-lib's
  resolver module refuses Docker's own servers at build on a box that runs it, once nixci drops the last pin
  ([[nixci-gate-jobs-own-resolver]]); #15's exit says so.
- 2026-12-01 — **session #14 done**, from NixMain: wallbee and forgebee look names up through unbound of their own, and
  their pods ask it through the host — Docker's pin gone, each sidecar asking `host(127.0.0.53)`, and the probe name, which
  only the box's unbound holds, answering inside Gatus and the forge. Each took it staged and at its lane's word: wallbee dark
  38 s; forgebee through its own unit, the forge snapshotted first and its page away 4 min 35 s, which paged nothing.
  `mesh_relays` reads both; its red fired once on forgebee with unbound stopped, the forge's pod failing public names while
  NetBird's answered, and sent its pages. [[own-resolver-box-repos]] closes; [[own-resolver-probepi]], which it blocked,
  can start. #15, nixci's gate jobs with the refusal of Docker's own servers, is next.
- 2026-12-04 — **session #15 starts**, from NixMain. Daniel's calls on the agent's plan are in
  [[nixci-gate-jobs-own-resolver]]'s Log: *"1. a"*, *"2. a"*, then *"go"*.
- 2026-12-04 — **session #15 done**, from NixMain: each of nixci's gate jobs runs on a docker network of its own and looks
  names up through nixci's resolver — the probe name, which only nixci's unbound holds, answering inside a job, and the
  forge's and msa2's GitLab's names with no pin — and estate-lib's `own-resolver.nix` refuses Docker's own servers on a box
  that runs it, carried by manamesh, nixci, wallbee and forgebee. Every gate on nixci ran green on the new networks: the
  forge gate through a CI variable before the move, every gate on the final setup after it. Two live landings on nixci and
  no reboot. The reads are in [[nixci-gate-jobs-own-resolver]]'s closing Log. #13, probepi, is next.
- 2026-12-04 — **session #13 starts**, from NixMain. Daniel's calls on the agent's plan are in
  [[own-resolver-probepi]]'s Log: *"1. yes, allow a narrow skip signatures skip"*, *"2. a"*, *"3. a"*,
  *"4. a yes im in reach of probepi"*, then *"understood. go"*.
- 2026-12-04 — **session #13 done**, from NixMain: estate-lib's resolver looks the names a box's timesyncd asks for up
  without the signature check — on every box that runs timesyncd, since an RTC only hides the loop — and probepi runs it,
  its facts beside its pihealth facts, which the row reads. probepi took it at its own trial boot, 4.5 min after the merge;
  the row's red fired with its unbound stopped, 19 s; and a power cut with its saved time five days back brought it onto
  the mesh in 49 s, NetBird's names through Google while unbound refused them, NTP through unbound at +63 s. The first
  re-plug never powered the box — a cable that had moved, 15 min dark. The reads are in [[own-resolver-probepi]]'s closing
  Log. #2, the records, is next.

