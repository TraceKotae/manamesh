---
title: Grafana shows both stores to Daniel alone
description: "Grafana with its own login, reachable over the mesh from Daniel's devices only, reads Prometheus and VictoriaLogs, its calls to outside servers switched off"
status: queued
area: observability
type: change
parent: monitoring-platform
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The screen over both stores, for Daniel alone (*"only myself - noone else."*), with a login of its own,
so it works while msa2 and its Authentik are down (ADR-0103 decision 9).

## Log
- 2026-11-26 — opened under [[monitoring-platform]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - TLS: a certificate of wallbee's own, with a Cloudflare token on wallbee as forgebee has (the convention,
    the agent's recommendation), or plain HTTP inside the mesh's encryption. Going through msa2's nginx would
    break "works while msa2 is down".
  - Which of Daniel's devices: the admin stations too, where agents verify their work — today against Gatus
    (CLAUDE.md) — reaching Grafana or the stores' own APIs.
  - `[R]` NixOS's Grafana module leaves plugin update checks, plugin preinstall and Gravatar on
    ([[monitoring-stack-design]]'s Log, 2026-11-11); the VictoriaLogs plugin is packaged in nixpkgs
    (`grafanaPlugins.victoriametrics-logs-datasource`).
