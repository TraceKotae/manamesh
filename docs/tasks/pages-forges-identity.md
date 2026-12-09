---
title: The forges, identity and chat page through Alertmanager
description: "The forge, its gate, GitLab and its registry, Authentik and its sign-in, Matrix, the WhatsApp bridge and Vaultwarden page through Alertmanager, decided app by app"
status: queued
area: observability
type: change
parent: monitoring-pages
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The forges', identity's and chat's pages move (ADR-0103): the forge and its gate, GitLab and its
registry, Authentik and its sign-in walk, Matrix and its WhatsApp bridge, and Vaultwarden, as Daniel
calls them, each alert fired once on purpose.

## Log
- 2026-11-26 — opened under [[monitoring-pages]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - `[I]` Other apps' pages may hang on Authentik: an Authentik outage holding back the alerts it explains.
