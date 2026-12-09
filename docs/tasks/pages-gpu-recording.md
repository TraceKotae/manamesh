---
title: The GPU lanes, recording and games page through Alertmanager
description: "imagegen, whisper, tts and msa2's GPU, Craig, LiveKit, the recording lane, the archive, games-control and the games reaper page through Alertmanager, decided app by app"
status: queued
area: observability
type: change
parent: monitoring-pages
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The GPU lanes', the recording pipeline's and the games' pages move (ADR-0103): imagegen, whisper and
tts with their lanes, msa2's GPU, Craig, LiveKit, the recording lane, the edgewalk archive, games-control,
and the games reaper, which pages ntfy directly today, as Daniel calls them, each fired once on purpose.

## Log
- 2026-11-26 — opened under [[monitoring-pages]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - No question beyond [[pages-box-health]]'s pattern waits on this session.
