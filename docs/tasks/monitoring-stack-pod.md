---
title: The new stack's pod runs on wallbee beside Gatus
description: "Prometheus, its crash log in RAM, VictoriaLogs and Alertmanager run as a pod on wallbee beside Gatus, under a mesh identity of their own, each keeping a year under the size cap"
status: queued
area: observability
type: change
parent: monitoring-platform
size: 2
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The new stack's home: a pod on wallbee, the watch-tower, running Prometheus, VictoriaLogs and
Alertmanager beside Gatus (ADR-0103). Prometheus keeps its crash log in RAM and saves its in-memory hours
on a clean stop; VictoriaLogs saves every 60 seconds; both keep a year under a size cap.

## Log
- 2026-11-26 — opened under [[monitoring-platform]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - The stack's mesh identity: one identity cannot run in two places, so it needs a peer of its own while
    Gatus runs. Afterwards keep that peer, Gatus's `watchpi` retiring with Gatus (the agent's
    recommendation), or take `watchpi` over — the address every pusher dials today.
  - Where the alert rules and scrape targets live: this repo's `control/`, as Gatus's config does — landed
    through merge-watch, reloaded without a restart, tested in the gate (the agent's recommendation) — or
    wallbee's repo, where each change is a hand landing that restarts the pod.
  - The 200 GB cap (*"Lets put the cap at 200GB"*): shared by both stores, 100 GB each (the agent's reading),
    or 200 GB each; and whether the numbers are backed up (the agent's reading: no).
  - `[R]` Gatus's config is read out of `deploy` and rendered into a folder the pod mounts — a folder, not the
    file, so a replacement is seen (ADR-0076); it has a gate job (`ci/forge-gate.yml`, `gatus-config`) and a place
    in merge-watch's paths (`tools/merge-watch.sh`). The new config needs the same three.
  - `[M]` 2026-11-25: with `memory-snapshot-on-shutdown`, a clean stop kept every reading after the crash log
    was deleted and a kill kept none ([[monitoring-stack-design]]'s Log); the pod's stop must leave time for the
    snapshot.
