---
title: Merge-watch, the wall and the off button turn to the new stack
description: "merge-watch's failed-deploy check, the hub's status row and status page, statuspage-stats and the off button read or act on the new stack instead of Gatus"
status: queued
area: observability
type: change
parent: monitoring-off-gatus
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The last readers of Gatus move to the new stack (ADR-0103 decision 10): merge-watch's failed-deploy
check, the hub's status row and its status page, statuspage-stats, and the off button, which stops
Gatus's pod today.

## Log
- 2026-11-26 — opened under [[monitoring-off-gatus]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - What the wall shows in place of one mark per Gatus row, and whether status.manamesh.org stays.
  - What the wall and the agents' checks may read, Grafana being Daniel's alone.
  - `[R]` merge-watch reads `deploy_<box>` rows (`tools/merge-watch.sh`, `gatus_red`); the off button stops
    `manamesh-pod-gatus.service` (wallbee's `modules/estate-off-button.nix`).
- 2026-11-30 — an input for the first question above: Daniel's wish of 2026-08-04 for a status page in
  the hub's own style, [[hub-status-page]], is in this session now (#2 of [[monitoring-off-gatus]]).
