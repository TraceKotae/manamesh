---
title: nas watches the new stack and pages by ntfy and mail
description: "nas asks the watch-tower's Alertmanager for an alert that always fires, in place of Gatus's /health, and pages by ntfy and by mail through a Mailgun login of its own when it is missing or no answer comes"
status: queued
area: observability
type: change
parent: monitoring-platform
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The watcher of the watch-tower (ADR-0103 decision 8): nas checks that the new stack's always-firing
alert is still there, and pages itself when it is not — the one page that cannot go through
Alertmanager. Until Gatus retires, nas keeps watching Gatus as well.

## Log
- 2026-11-26 — opened under [[monitoring-platform]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - nas's own Mailgun login is a new credential, for Daniel to mint.
  - nas's mail shares the domain's 100 mails a day with every other sender ([[alert-channel-exhaustion-unseen]]).
  - `[I]` A read that skips silenced alerts would miss the always-firing one under a broad silence.
  - `[R]` Today's watchdog: `hosts/nas/pi-watchdog.nix` reads Gatus's `/health` every 5 minutes and, after 3
    misses in a row, sends one ntfy push; it sends no mail.
