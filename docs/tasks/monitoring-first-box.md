---
title: msa2's numbers and journal reach the watch-tower
description: "msa2 runs the exporters Prometheus pulls once a minute and sends its whole journal to VictoriaLogs with zstd — the first box, its new doors probed from every side before a second box gets them"
status: queued
area: observability
type: change
parent: monitoring-platform
size: 2
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The first box onto the new stack: msa2 answers Prometheus's pull once a minute through its exporters,
and sends its whole journal to VictoriaLogs with `journal-upload` and zstd. Its new doors are probed from
the sides the mesh policies do not name before a second box gets them.

## Log
- 2026-11-26 — opened under [[monitoring-platform]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - No question of Daniel's waits on this session; it sets the pattern [[monitoring-every-box]] repeats.
  - `[R]` node_exporter's hwmon collector reads the R9700 files ADR-0083 §5 restricts
    (`hosts/msa2/hoststats/hoststats.py`) — the trap [[monitoring-stack-design]]'s Log keeps since 2026-11-11.
  - `[M]` 2026-11-25: VictoriaLogs answers an lz4 or xz upload with HTTP 200 and stores nothing; with
    `CONTAINER_NAME` and `SYSLOG_IDENTIFIER` among its stream fields msa2's day took 24.0 MB, against 27.5 MB
    with the defaults.
  - `[R]` docker files every container line at priority 3, so a container's level has to come from the
    line itself ([[reduce-log-noise]]'s Briefing).
