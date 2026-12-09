---
title: Nothing depends on Gatus any more, and it retires
description: "What still reads or acts on Gatus — the press, merge-watch, the wall, the off button — turns to the new stack, a week side by side shows the new stack sees what Gatus sees, and Gatus goes with everything that belongs to it"
type: goal
status: blocked
area: observability
parent: monitoring-stack
blocked-by: monitoring-pages
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The last step (ADR-0103), in Daniel's order: *"then gatus retires once (or almost then) when the new
monitoring stack is fully working and nothing depends on gatus anymore"*. What still reads or acts on
Gatus turns to the new stack, a week side by side shows the new stack sees what Gatus sees, and Gatus
retires with its pod, its mesh identity, its doors and secrets.

## Done means

Gatus is off, nothing reads it or pushes to it, measured from the other side, and ADR-0103 supersedes
ADR-0033.

## Briefing

- `[R]` What depends on Gatus beyond its pages (ADR-0103 decision 10): the press's "is the estate green?"
  (`hosts/msa2/press/estate.py`), merge-watch's failed-deploy check (`tools/merge-watch.sh`, `gatus_red`), the
  hub's status row and status page, statuspage-stats, the mesh canary and the container fence (moved in
  [[monitoring-pages]]), nas's watchdog, and the off button, which stops Gatus's pod (wallbee's
  `modules/estate-off-button.nix`).

## Sessions

### 1 · The press asks the new stack — planned
tasks: [[press-green-from-stack]]
kind: attend
precondition: a press whose part 3 can run
exit: the press's "is the estate green?" answers green, red by name and unread from the new stack, each fired once, and a part-3 run waits on it

### 2 · The other readers move — planned
tasks: [[gatus-readers-move]], [[hub-status-page]]
kind: build
exit: merge-watch, the hub's status row and page, statuspage-stats and the off button read or act on the new stack, each fired once on purpose

### 3 · A week side by side — planned
tasks: [[stack-beside-gatus]]
kind: verify
exit: every red Gatus shows in a week has its twin in the new stack, or a written reason

### 4 · Gatus retires — planned
tasks: [[gatus-retired]]
kind: build
precondition: Daniel's go on the deletions
exit: Gatus is off, nothing reads it or pushes to it, measured from the other side, and its pod, mesh identity, doors and secrets are gone

## Log
- 2026-11-26 — opened from [[monitoring-stack]] at Daniel's word, blocked by [[monitoring-pages]]; its sessions are
  the agent's split.
- 2026-11-30 — [[hub-status-page]] joins session 2 from [[hub-wall-redesign]], at Daniel's word (*"as
  recommended"*): the hub's status page moves off Gatus here, and with it his wish of 2026-08-04 for a
  status page in the hub's own style.
