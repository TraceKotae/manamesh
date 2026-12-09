---
title: The boxes' health and the nightly backup page through Alertmanager
description: "A box gone, a failed unit, a restart loop, an unhealthy container, a disk failing or filling and a missed backup page through Alertmanager by severity, decided box by box — msa2, nas, kopia and the backup first, then the box repos' four"
status: queued
area: observability
type: change
parent: monitoring-pages
size: 2
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The first pages to move (ADR-0103 decision 6): each box's health and the nightly backup, as Daniel calls
them box by box, each alert fired once on purpose. The pattern the later app sessions reuse is set here.

## Log
- 2026-11-26 — opened under [[monitoring-pages]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - Running side by side: each app's Gatus alerts turned off as its new pages go live, so no incident pages
    twice and Mailgun's daily cap holds (the agent's recommendation), or the new stack silent on a test topic
    until one cutover.
  - Planned work: the press and the reboot rounds silencing exactly what they stop, the silence expiring by
    itself, in place of Gatus's fixed 03:00–07:00 mute (the agent's recommendation).
  - The results jobs push to Gatus today, under pull: a job on a box writes its result for node_exporter's
    textfile collector, an app with its own metrics is read directly, and a push gateway serves only a job
    that belongs to no box (Prometheus's own advice, read 2026-11-25; the agent's recommendation).
  - What "failing most of its requests" is measured from: probes, the apps' own metrics, or nginx's lines —
    the last needing vmalert, a fifth tool.
  - `[R]` Most reads failing at once has to read as "the watch-tower cannot see", one line on the wall, not a
    page for every box (ADR-0103's consequences).
