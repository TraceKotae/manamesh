---
title: The mesh's and the LAN's watches page through Alertmanager
description: "NetBird's rows, the handshake canary, the container fence, lan-accept, the exit, omada-stats and the direct pagers lan-stranger and lan-gear-doors page through Alertmanager, and the canary and the fence stop probing Gatus"
status: queued
area: observability
type: change
parent: monitoring-pages
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The mesh's and the LAN's pages move (ADR-0103): NetBird's client updates, the handshake canary, the
container fence, lan-accept, the exit, omada-stats, and msa2's stranger check and doors watch, which page
ntfy directly today. An outage of NetBird itself stays on the wall (Daniel, 2026-11-24).

## Log
- 2026-11-26 — opened under [[monitoring-pages]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - The canary's and the fence's new target: both probe Gatus's own `/health` today
    (`hosts/msa2/meshcanary-probe.nix`, `hosts/msa2/container-fence-reporter.nix`).
