---
title: Gatus retires, with everything that belongs to it
description: "Gatus's pod and config, its mesh identity and policies, its push token in every repo, its status page, its gate job and ntfy-door input, and CLAUDE.md's lines about it go; ADR-0103 supersedes ADR-0033"
status: queued
area: observability
type: change
parent: monitoring-off-gatus
adr: "ADR-0103"
opened: 2026-11-26
---

## What

Gatus goes, with everything that belongs to it: its pod and config, its mesh identity and policies, its
push token in every repo, its status page, the gate job that checks its config, `checks.ntfy-door`'s Gatus
entry, and CLAUDE.md's lines about it; ADR-0103 supersedes ADR-0033. Daniel gives the go on the deletions.

## Log
- 2026-11-26 — opened under [[monitoring-off-gatus]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - The open tasks that name Gatus or `watchpi`: absorb, drop or keep each. Count them —
    `for f in docs/tasks/*.md; do awk '/^## Log/{exit}1' "$f" | grep -qiE 'gatus|watchpi' && echo "$f"; done | grep -vc README`.
  - When nas stops watching Gatus, and the health publishers' 5-minute SMART reads, if
    [[monitoring-every-box]] left them, end with their pushes.
