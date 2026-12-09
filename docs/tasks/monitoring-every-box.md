---
title: Every box's numbers and journal reach the watch-tower
description: "nas, kopia, nixci, forgebee, wallbee and probepi answer Prometheus and send their journals as msa2 does, and nas's and kopia's HDDs stay still under the scrapes, SMART read hourly"
status: queued
area: observability
type: change
parent: monitoring-platform
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The other six boxes follow msa2: exporters Prometheus pulls once a minute, and their journals sent to
VictoriaLogs. On nas and kopia SMART is read hourly and nothing else of the stack touches their HDDs
(*"early prevention is most likely better than after the fact chasing."*).

## Log
- 2026-11-26 — opened under [[monitoring-platform]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - Today's SMART reads on nas's and kopia's HDDs, every 5 minutes through their health publishers
    (estate-lib's `disk-health-check`, without skipping a sleeping drive): hourly now, as early prevention
    (the agent's recommendation), or left until those publishers retire with Gatus.
  - `[R]` The proof of quiet HDDs: their own read and write counters (`/sys/block/sdX/stat`) stay still
    between SMART reads, after first being moved on purpose.
  - `[R]` The box repos land by hand; an estate-lib change stops at its merge, and each repo moves its pin
    (estate-lib's README). probepi has 1 GB of memory and runs from its SD card (README).
