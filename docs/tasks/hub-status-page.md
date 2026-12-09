---
title: A status page in the hub's own language
description: "The hub's status page frames Gatus's own page; when it moves off Gatus with the hub's other readers, it becomes a page in the hub's own style, drawn from the new monitoring stack"
area: hub
type: change
parent: monitoring-off-gatus
status: queued
priority: next
adr: "ADR-0103"
opened: 2026-08-04
---

## What

The household dashboard shows the estate's health by framing the monitoring tool's own web page,
which looks out of place; Daniel asked on 2026-08-04 for a status page that fits the dashboard's style
instead. Gatus, the tool it frames, retires for a new monitoring stack (ADR-0103), and the hub's status
page moves off it with the hub's other readers — so the page in the hub's own style is drawn from the
new stack, never from Gatus.

## Log
- 2026-08-04 — opened from the dashboard brainstorm.
- 2026-11-30 — moved from [[hub-wall-redesign]] to [[monitoring-off-gatus]], into its session 2 beside
  [[gatus-readers-move]], at Daniel's word (*"as recommended"*). `[R]` ADR-0103 decision 10 lists the
  hub's status row and status page among what moves off Gatus first, and [[gatus-readers-move]] carries
  the open question of what the wall shows in place of one mark per Gatus row; a page drawn from Gatus
  now would go with it. `[R]` The page still frames `https://status.manamesh.org/`
  (`app/hub/site/status.html`). The old sections went; Daniel's words of 2026-08-04 stay here:
  *"Status-Page is just raw status.manamesh.org, perhaps we can build a 2nd page that fits the
  dashboard's style and link that in the hub."*
