---
title: Every box keeps its journal in RAM, and on disk only past a backlog
description: "Each box's journald writes to RAM, and to disk only once the backlog journal-upload has not sent passes a threshold — journald has the switches, nothing that flips them by backlog"
status: queued
area: observability
type: change
parent: monitoring-platform
size: 2
adr: "ADR-0103"
opened: 2026-11-26
---

## What

The boxes' disks are spared the journal: each box's journald writes to RAM, and to disk only once the
backlog `journal-upload` has not yet sent passes a threshold (Daniel: *"journals in RAM, spilling to disk
past a threshold"*). journald has the switches, but nothing flips them by backlog, so this is new code.

## Log
- 2026-11-26 — opened under [[monitoring-platform]] from [[monitoring-stack-design]] (ADR-0103). Open for this session, recorded here at Daniel's word (*"Record above as questions for their own sessions."*, 2026-11-26):
  - The reboot receipts: `manamesh-safe-stop` writes its verdict to the journal as the last line anyone can
    read after a poweroff (`modules/safe-stop/safe_stop.py`), the reboot runbook reads it back with
    `journalctl -b -1` (`docs/runbook-reboot-round.md`), and `tests/safe-stop.nix` asserts it. Write the RAM
    journal to disk at every clean shutdown, so `-b -1` keeps working after a planned reboot or poweroff while
    a crash loses it, as Daniel accepted (the agent's recommendation).
  - The threshold itself.
  - The estate's ordered shutdown ends with forgebee (`control/estate-off/order.json`), after the watch-tower
    is dark: its last lines have nowhere to be sent.
  - `[R]` systemd 260.5: `Storage=volatile` keeps the journal in RAM only; `journalctl --relinquish-var` sends
    further writes to RAM and `--flush` moves them to disk. `[M]` journald's own disk writes per box,
    2026-11-25, are in [[monitoring-stack-design]]'s Log.
