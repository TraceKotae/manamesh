---
title: The new monitoring stack runs beside Gatus
description: "Prometheus, VictoriaLogs, Alertmanager and Grafana run on the watch-tower beside Gatus, every box's numbers and journal reach them, and a page can reach Daniel over ntfy and by mail — while Gatus still pages for everything"
type: goal
status: blocked
area: observability
parent: monitoring-stack
blocked-by: release-2611-upgrade
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The first of the three steps by which the new stack replaces Gatus (ADR-0103). The stack runs on the
watch-tower beside Gatus: Prometheus pulls every box's numbers once a minute, every box keeps its
journal in RAM and sends it whole to VictoriaLogs, Alertmanager can reach Daniel over ntfy and by
mail, nas watches the watch-tower, and Grafana shows both stores to Daniel alone. Nothing pages from
the new stack yet; Gatus still does.

## Done means

Every box's numbers and journal arrive on the watch-tower, a test page reaches Daniel both ways, and
nas pages when the stack stops — while Gatus still pages for everything.

## Briefing

- Daniel's calls, each quoted with its date, are ADR-0103's; [[monitoring-stack-design]]'s Log keeps
  their story and the measurements behind them.
- The split, Daniel 2026-11-26: *"Open multiple goals from the one, each blocked by the previous. I think
  your A-C makes a good split here."* This goal is A; [[monitoring-pages]] (B) and [[monitoring-off-gatus]]
  (C) follow, each blocked by the one before.
- Each session's open questions sit in its task's Log, at Daniel's word: *"Record above as questions for
  their own sessions."*
- `[R]` The precondition Daniel set for the whole stack stands: after the migrations under way and the
  press, and after NixOS 26.11 ([[monitoring-stack]]'s Log, 2026-11-11 and 2026-11-14).

## Sessions

### 1 · The stack on wallbee, beside Gatus — planned
tasks: [[monitoring-stack-pod]]
kind: build
precondition: the migrations under way and the press are built, and every box runs NixOS 26.11
exit: Prometheus, VictoriaLogs and Alertmanager run on wallbee beside Gatus under a mesh identity of their own, and Prometheus keeps its readings through a restart and a reboot

### 2 · msa2 first — planned
tasks: [[monitoring-first-box]]
kind: build
exit: msa2's numbers reach Prometheus and its journal reaches VictoriaLogs, and its new doors answer the watch-tower alone

### 3 · Every other box — planned
tasks: [[monitoring-every-box]]
kind: build
exit: all seven boxes' numbers and journals arrive, and nas's and kopia's HDDs stay still under the scrapes

### 4 · Journals in RAM — planned
tasks: [[journals-in-ram]]
kind: build
exit: no box writes its journal to disk while its sending keeps up, and the spill past the threshold and its drain have each fired once

### 5 · The page channels — planned
tasks: [[alert-channels]]
kind: build
exit: a test incident reaches Daniel once by ntfy and once by mail through Alertmanager, and a channel made to fail pages over the other

### 6 · nas watches the watch-tower — planned
tasks: [[nas-watches-watchtower]]
kind: build
exit: nas pages Daniel by ntfy and by mail when the stack is stopped on purpose, and stays quiet through a clean restart

### 7 · Grafana — planned
tasks: [[grafana-for-daniel]]
kind: build
exit: Daniel reads both stores in Grafana from his devices behind its own login, and every other peer times out

## Log
- 2026-11-26 — opened from [[monitoring-stack]] at Daniel's word (Briefing), with ADR-0103. The sessions are the
  agent's split, drawn from three agents' independent proposals (by order, by Gatus's inventory, by risk),
  which Daniel took: *"I think your A-C makes a good split here."*
