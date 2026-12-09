---
title: Alertmanager reaches Daniel over ntfy and by mail
description: "Alertmanager sends grouped pages over ntfy and by mail through Mailgun's SMTP with the watch-tower's alerts@mg login, and a channel that stops delivering pages over the other"
status: queued
area: observability
type: change
parent: monitoring-platform
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The new stack's page channels, proven before any page moves (ADR-0103 decision 6): ntfy and mail
through Mailgun, one notification an incident, and a channel that has stopped delivering paging over
the other.

## Log
- 2026-11-26 — opened under [[monitoring-platform]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - No question of Daniel's waits on this session.
  - `[R]` ntfy's docs offer a built-in `alertmanager` template; the estate runs ntfy v2.37.1
    (`app/ntfy/image.nix`), and whether that version has it is unread. A publisher of pages on a new address
    needs its door in ntfy's nginx first (`app/ntfy/config/nginx.conf`, held by `checks.ntfy-door`).
  - `[R]` Mailgun allows the domain 100 mails a day ([[alert-channel-exhaustion-unseen]]).
