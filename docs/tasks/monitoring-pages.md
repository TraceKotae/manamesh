---
title: The pages move from Gatus to the new stack, app by app
description: "Each box's and app's pages move from Gatus to Alertmanager in turn — what pages, and at which severity, decided app by app as each is reached, each new alert fired once on purpose"
type: goal
status: blocked
area: observability
parent: monitoring-stack
blocked-by: monitoring-platform
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The second step (ADR-0103): with the new stack running, the pages move to it group by group — the
boxes and the backup, the update loop, the mesh, then the services. Each session starts with Daniel's
call on what pages for its apps and at which severity (*"my gut says app by app decisions on what should
page for it."*), and ends with each new alert fired once on purpose.

## Done means

Every page Gatus sends today comes from Alertmanager instead, decided app by app, each alert fired
once on purpose.

## Briefing

- What pages, Daniel's calls of 2026-11-25 (ADR-0103 decision 6): a box gone; a service failing most of
  its requests for minutes while its dependencies are fine; a backup not taken; a disk or pool failing
  or filling; the certificate near expiry; a page channel failing; the watch-tower down or blind. A failed
  unit, a restart loop or an unhealthy container pages by its severity. An outside dependency down and an
  intermittent 500 or 504 show on the wall and page nobody.
- Every page goes through Alertmanager — the pagers that bypass Gatus today as well (*"yes these should also
  go via alertmanager"*), save nas's watchdog, which pages when the watch-tower cannot.
- `[R]` How to count what moves: Gatus's rows, pulled and pushed —
  `awk '/^endpoints:/{p="pull"}/^external-endpoints:/{p="push"}/^  - name:/{n[p]++}END{print n["pull"],n["push"]}' control/watchpi/gatus/config.yaml`;
  the files that push to it — `git grep -l -E 'endpoints/[^ ]*/external' -- hosts modules app ':!*test*'` here,
  and `git grep -l -E '/external|--gatus-push' -- modules` in each box repo.
- `[I]` The sessions' groups are an agent's, by area, 2026-11-26.

## Sessions

### 1 · The boxes' health and the backup, part 1 — planned
tasks: [[pages-box-health]] (part 1 of 2)
kind: build
exit: msa2's, nas's and kopia's health and the nightly backup page through Alertmanager as Daniel called them, each alert fired once on purpose

### 2 · The boxes' health, part 2 — planned
tasks: [[pages-box-health]] (part 2 of 2)
kind: build
exit: nixci's, forgebee's, wallbee's and probepi's health page through Alertmanager as Daniel called them, each alert fired once on purpose

### 3 · The update loop — planned
tasks: [[pages-update-loop]]
kind: build
exit: deploys, reboot debt, garbage collection, the press's preparation and holds and the cache builder page through Alertmanager as Daniel called them, each fired once on purpose

### 4 · Mesh and LAN — planned
tasks: [[pages-mesh-lan]]
kind: build
exit: the mesh's and the LAN's watches page through Alertmanager as Daniel called them, each fired once on purpose, and none of them probes Gatus any more

### 5 · Forges, identity and chat — planned
tasks: [[pages-forges-identity]]
kind: build
exit: the forges, Authentik, Matrix and its bridge, and Vaultwarden page through Alertmanager as Daniel called them, each alert fired once on purpose

### 6 · Hub, Kestra, Nextcloud and media — planned
tasks: [[pages-hub-media]]
kind: build
exit: the hub, Kestra and its flows, Nextcloud and the media lanes page through Alertmanager as Daniel called them, each alert fired once on purpose

### 7 · Notes, sites and the assistant — planned
tasks: [[pages-notes-assistant]]
kind: build
exit: SilverBullet, the vault, the sites and the assistant page through Alertmanager as Daniel called them, each alert fired once on purpose

### 8 · GPU lanes, recording and games — planned
tasks: [[pages-gpu-recording]]
kind: build
exit: the GPU lanes, the recording pipeline and the games page through Alertmanager as Daniel called them, each alert fired once on purpose

## Log
- 2026-11-26 — opened from [[monitoring-stack]] at Daniel's word, blocked by [[monitoring-platform]]; its sessions are
  the agent's, by the inventory an agent took of Gatus's rows on 2026-11-26 (the counting commands are in the
  Briefing).
