---
title: A week shows the new stack sees what Gatus sees
description: "For a week side by side, every red Gatus shows has its twin in the new stack, or a written reason — the evidence before Gatus goes"
status: queued
area: observability
type: verify
parent: monitoring-off-gatus
adr: "ADR-0103"
opened: 2026-11-26
---

## What

Before Gatus goes, a week side by side shows the new stack sees what Gatus sees: every red Gatus shows
has its twin in the new stack, or a written reason.

## Log
- 2026-11-26 — opened under [[monitoring-off-gatus]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - `[R]` Gatus can publish its own results as Prometheus metrics (`metrics: true`, off today), so a rule could
    compare the two row by row — the agent's idea of 2026-11-24.
