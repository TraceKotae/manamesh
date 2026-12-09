---
title: The hub, Kestra, Nextcloud and media page through Alertmanager
description: "The hub and its collectors, Kestra and its flows, Nextcloud and its walks, the media rescan, Jellyfin, ytqueue and Manyfold page through Alertmanager, decided app by app"
status: queued
area: observability
type: change
parent: monitoring-pages
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The hub's, Kestra's, Nextcloud's and the media lanes' pages move (ADR-0103): the hub and its agenda
collectors, Kestra with taskmesh and its flows' heartbeats, Nextcloud and its walks, the media rescan,
Jellyfin, ytqueue and Manyfold, as Daniel calls them, each alert fired once on purpose.

## Log
- 2026-11-26 — opened under [[monitoring-pages]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - `bambu-stats` (msa2, the printers on the wall) posts to the page topic itself, in neither Daniel's list of
    direct pagers nor `checks.ntfy-door`: through Alertmanager like the others (the agent's recommendation).
  - `[R]` Kestra's management port, where its metrics are served, stays on loopback (`app/kestra/compose.yaml`).
