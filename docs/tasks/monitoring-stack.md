---
title: A new monitoring stack replaces Gatus
description: "Daniel's call: Grafana, VictoriaLogs and Prometheus, with other monitoring tools of their ecosystem, fully replace Gatus as a more mature monitoring system — its probes, the boxes' health pushes and its pages; not before the migrations under way and the press are built"
area: observability
type: goal
status: blocked
priority: later
blocked-by: release-2611-upgrade
adr: "ADR-0033, ADR-0015, ADR-0076, ADR-0103"
opened: 2026-11-11
---

## What

Gatus watches the estate today: it probes every service, takes each box's health pushes and pages
Daniel. Grafana, VictoriaLogs and Prometheus, with other monitoring tools of their ecosystem, replace
it fully, as a more mature monitoring system. It comes after the migrations under way and the press are
built, and starts with a design session.

## Done means

Gatus is off, and the probes, the boxes' health pushes and the pages run on the new stack.

## Briefing

Daniel's positions, in his words:
- the stack — *"grafana/loki/prometheus (+other monitoring tools in that ecosystem) fully replace
  gatus as a more mature monitoring system."* (2026-11-24)
- the log store — *"Victoria logs settled yes"* (2026-11-25): VictoriaLogs in Loki's place, at the end of
  a comparison in [[monitoring-stack-design]]'s session
- the call — *"We will first finish the ongoing migrations etcetc. and then remove gatus at a later
  point in time. We have too many open points that we need to build first before we tear them down
  again."*, and for this write-up, *"we have decided to turn off gatus and switch to a new monitoring
  stack at some point in the future"* (2026-11-11)
- why — *"grafana/prometheus ecosystem was rejected rather early in the estates lifecycle. It has
  grown considerably since then."* (2026-11-10); *"If we keep gatus all we gain from grafana is more
  depth - which we can get anyways by sshing reactvively into boxes if gatus alerts. Lets not to half
  measures and think about a full replacement of gatus via loki, grafana (+alerting?)"* (2026-11-11)
- logs — *"Im mostly not interested in Gigabytes of logs, im more in favour of a selective few logged
  properties."* (2026-11-11)
- the order, asked — *"how much would it cost to first get setup on the new hardware as currently
  planned, then switch to grafana/loki/prometheus as a seperate step?"* (2026-11-11)

## Sessions

### 1 · The new stack, designed — done
tasks: [[monitoring-stack-design]]
kind: plan
precondition: the migrations under way and the press are built (Daniel's call above)
exit: Daniel's calls on the stack, where it runs, how each of Gatus's jobs moves to it and the order of the switch are written as an ADR that supersedes ADR-0033, and the build is split into sessions here
after: [[press-after-the-pis]]
record: landed 2026-11-26 — ADR-0103; the build is three goals under this one, each blocked by the one before: [[monitoring-platform]], [[monitoring-pages]], [[monitoring-off-gatus]] — see the design task's Log.

## Log
- 2026-11-11 — opened as intent, priority later, on Daniel's call, from a session of 2026-11-10/11 that
  asked what Grafana would buy the estate once the Pis are gone and ended at replacing Gatus outright;
  what it established is in [[monitoring-stack-design]]'s Log.
- 2026-11-14 — blocked on Daniel's call: *"block it for now - blocked by the successfull update to nix 26.11"*.
  The blocker names [[release-2611-upgrade]], which closes once its move ([[package-tracks]] #6) has every
  box on NixOS 26.11 — the agent's reading of "the update". Session 1 stays as it is, its precondition and
  `after:` with it: 26.11 is read as a gate beside the migrations and the press, not instead of them — the
  agent's reading too. The priority stays.
- 2026-11-14 — asked, Daniel confirms both readings above: *"correct"*.
- 2026-11-24 — a sparring session, nothing built. Daniel settles the stack in the words now first in the
  Briefing, having found that *"a lot of "brainstormed/inferred" information was already written into
  the goal"*. Taking that out is the agent's reading of his *"just settle … and go from there"*: the
  Briefing's `[I]` line went (Gatus has run on wallbee since 2026-11-12, ADR-0076's amendment), and so
  did the agent's proposals of 2026-11-11 and the stale or inferred reads in [[monitoring-stack-design]]'s
  Log; git's history holds them, none of them settled. The design starts from Daniel's positions and
  reads the estate itself.
- 2026-11-25 — Daniel puts VictoriaLogs in Loki's place (Briefing); the description and What now say so.
  The design's other calls of that day are in [[monitoring-stack-design]]'s Log.
- 2026-11-26 — session 1 done, run ahead of its precondition at Daniel's wish: his calls are ADR-0103, and the
  build is three goals under this one, each blocked by the one before — *"Open multiple goals from the one,
  each blocked by the previous. I think your A-C makes a good split here."*: [[monitoring-platform]] (the stack
  beside Gatus), [[monitoring-pages]] (the pages, app by app) and [[monitoring-off-gatus]] (Gatus retires).
  This goal closes when the last of them does.
