---
title: The press asks the new stack whether the estate is green
description: "The press's one question of the estate as a whole moves from Gatus to the new stack in the one file Daniel kept it to, its three answers kept, proven in a part-3 run"
status: queued
area: observability
type: change
parent: monitoring-off-gatus
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The press's "is the estate green?" (ADR-0102 decision 5) is asked of the new stack instead of Gatus, in
the one file Daniel kept it to (`hosts/msa2/press/estate.py`), its three answers — green, red by name,
unread — kept and proven in a part-3 run.

## Log
- 2026-11-26 — opened under [[monitoring-off-gatus]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - What green means: no alert firing at all, or none that pages; and whether a silence counts as green — a
    silence must not read as green while it hides a fault (an agent's point).
  - `[R]` `estate.py` reads every Gatus row's newest result and excuses the reboot-debt row of a box the press
    has still to reboot.
