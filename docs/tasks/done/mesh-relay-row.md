---
title: A Gatus row says when a box's own resolver stops answering, or a relay is drawn far from the house
description: "Each box is to look names up through a resolver of its own, so NetBird's relays are drawn near the house; nothing would show a resolver that stops answering, or a client handed a relay far away anyway — a Gatus row turns red for either, naming the box, and ships with msa2's resolver as its failure signal"
area: mesh
type: change
parent: boxes-stay-on-mesh
status: done
priority: front
size: 1
adr: "ADR-0004, ADR-0068, ADR-0076, ADR-0105"
opened: 2026-11-15
sessions: 1
closed: 2026-11-30
---

## What

Each box is to look names up through a resolver of its own, and that resolver decides where NetBird hands the
box's clients their relay servers. Nothing shows when a box's resolver stops answering, or when a client is handed a
relay far from the house anyway. A Gatus row turns red for either, naming the box. It ships with msa2's resolver as
that change's failure signal, and each later box joins it as it gets its own.

## Done means

A box whose own lookup stops answering, or a NetBird client there on a relay outside Frankfurt, turns a Gatus row red
by box and client — msa2 first, and each box's later session adds its reads.

## Log
- 2026-11-15 — opened from session #1 of [[boxes-stay-on-mesh]] ([[mesh-home-relay-far-away]]'s closing Log).
  Priority front carried from [[mesh-home-relay-far-away]].
  - `[R]` Where to read it: `netbird status -d` — in a sidecar `docker exec <sidecar> netbird`, in a lane-1 container
    `netbird-<container>`, on a host `netbird-mesh` — lists the client's own relay first under `Relays:` and each peer's
    `Relay server address` (`shared/relay/client/manager.go:242`, client 0.82.0). The log's `chosen home Relay server`
    line names the server from 0.80.0 on, but a client also picks again when its relay connection drops and logs no pick
    then (`shared/relay/client/guard.go`), so the status is the reader, not the log. A server's name gives its city
    (`streamline-de-fra1-3` is Frankfurt). The estate's clients: 0.82.0 on msa2, nas and kopia and in the sidecars'
    image, 0.76.1 in forgebee's sidecar, 0.71.4 as the host agents of wallbee, forgebee, nixci and probepi.
- 2026-11-29 — **changed** at the close of session #7 of [[boxes-stay-on-mesh]] ([[far-relay-worth-it]]'s closing Log):
  no house resolver but a resolver on every box (Daniel: *"1. per box"*, *"unbound"*), and for a resolver that is
  down, *"4. gatus row + behavior as today perhaps"*, then *"as recommended."* — this row, with no public fallback but
  for NetBird's own names. So it watches each box's own resolver as well as the relays drawn through it, and ships
  with [[own-resolver-msa2]]. How it reads either is the session's; the agent's thoughts, none tried:
  - `[M]` msa2's canary draws a relay every five minutes through msa2's resolver path — at warn the pick itself is not
    logged, but each life's close logs a warning naming the relay it held (343 lives in 28 h on 2026-11-29) — so it
    samples the draw where most clients live; the per-client reader above reads every client, at a reader per box.
  - `[I]` Behind a box's own resolver, Route 53 sees the house itself, which it answered with Frankfurt 80 times in 80
    (2026-11-15) — so a draw anywhere else, Madrid as much as Chicago, would be the resolver path failing.
- 2026-11-30 — session #9 starts (Daniel's calls in [[own-resolver-msa2]]'s Log); for this row, *"only frankfurt."* —
  a relay in any other city is red. Built first, so msa2's resolver lands under a row that already reads green:
  `hosts/msa2/mesh-relay-reporter.nix` and its checker `./mesh-relay-check` push `mesh_relays` every ~5 min — msa2's
  lookup asked for `cache.nixos.org` and `github.com` with resolved's cache bypassed, and every client outside lane 1
  read with `netbird status --json`; the tokens and their bounds are in the row's block of the Gatus config. The
  agent's choices, none of them Daniel's: one row that each box's reads join, a client with no relay drawn yet left
  unjudged, the probe names, a 20-minute heartbeat and a threshold of 1/1.
  - `[M]` The checker run by hand on msa2 before the merge request, its push aimed at a closed port (about 18:35Z):
    `ok — lookup answered; 21 near de-fra, 0 not drawn yet`, in 2.3 s; with `--near es-mad` the same live reads gave
    `red msa2-far-relay-authentik-de-fra1,…` for all 21 — the far branch on what the clients really print. Every
    branch at build: `checks.mesh-relay-check-tests` (32) and `checks.mesh-relay-reporter-tests` (4).
- 2026-11-30 — landed as !2018 (merged 18:44:49Z, msa2 applied 18:47:52Z); the row read green in Gatus at 19:02:54Z,
  once wallbee had fetched the config — msa2's first look, at 18:51:50Z, was `ok` and its push answered 404 until then.
  - `[M]` A finding in the first quarter hour: at 18:57:08Z and 18:57:48Z the look held on `meshcanary`, unread. The
    canary's verdicts came at 18:57:13Z and 18:57:53Z: its reporter's timer is set as this one's is, and both fired
    twice there, so the look met the canary restarted and still logging in, and would again and again — three such
    looks in a row would page for nothing. So a pod's client that does not answer within three minutes of its
    container's start (`State.StartedAt`, read once after the statuses) is now *starting*, not judged and on no clock;
    one still silent after that is unread as before. Run by hand on msa2 at 19:05:51Z: `ok — lookup answered; 21 near
    de-fra, 0 not drawn yet, 0 starting`; every branch at build, 41 tests.
- 2026-11-30 — !2020 landed (merged 19:10:41Z, msa2 applied 19:13:20Z); every look since green, 21 near. The red fired
  on the live estate by the resolver drill ([[own-resolver-msa2]]'s Log): `msa2-resolver-silent` in Gatus at 19:30:04Z,
  green again at 19:31:01Z; the far branch on live reads by hand, above, and every branch at build. Closed with session
  #9: the boxes that follow add their reads in their own sessions ([[boxes-stay-on-mesh]] #10–#13, each exit "and the
  row reads it").
