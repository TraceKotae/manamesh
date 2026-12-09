---
title: How the new monitoring stack replaces Gatus
description: "The design session for the switch to Grafana, VictoriaLogs and Prometheus: which tools of their ecosystem and where they run, how each of Gatus's jobs moves to them, what pages and how, and the order of the switch — Daniel's calls, written as an ADR that supersedes ADR-0033"
area: observability
type: investigate
parent: monitoring-stack
status: done
size: 1
adr: "ADR-0033, ADR-0015, ADR-0076, ADR-0102"
opened: 2026-11-11
sessions: 1
closed: 2026-11-26
---

## What

Before anything is built, a design session with Daniel settles how Grafana, VictoriaLogs and Prometheus,
with other monitoring tools of their ecosystem, replace Gatus: which of those tools and where they run, how
each of Gatus's jobs moves to them, what pages and how, and the order of the switch. The answer is an
ADR that supersedes ADR-0033.

## Log
- 2026-11-11 — opened from the session that explored the stack ([[monitoring-stack]]'s Briefing holds
  Daniel's words). Of what it read, what still held on 2026-11-24 and costs most to find again:
  - `[R]` Traps found: the Grafana module leaves plugin update checks, plugin preinstall and Gravatar
    on, and Alloy reports usage unless started with `--disable-reporting`; nixpkgs' `exporters.shelly`
    reads the plugs through Shelly's cloud; node_exporter's hwmon collector reads the R9700 files
    ADR-0083 §5 restricts (`hosts/msa2/hoststats/hoststats.py:168-181`). `[M]` RAPL energy files are
    root-only (mode 0400, read on NixMain).
  - `[R]` Alloy's `loki.write` sends a batch after 1 s or 1 MiB and retries for about 8½ min (10 tries,
    0.5 s doubling to 5 min) before dropping it; its journal reader saves its position on read, not on
    delivery (Alloy 1.16.0 source, `internal/component/loki/`).
- 2026-11-14 — Daniel's call: the rebuilt press asks "is the estate green?" in one place (*"yes"*); it is
  in [[press-backup-and-reboot]]'s Log, where ADR-0102's decision 5 reads Gatus.
- 2026-11-15 — [[gatus-host-liveness-probes]] absorbed here in the triage of the old investigations
  (Daniel: *"proceed as recommended"*); its file in done/ holds what it measured of how fast a silent or
  sick host shows on Gatus, and the options it laid out for an active liveness check, nothing settled.
  `[M]` (2026-08-21) the email channel has a daily quota — Mailgun's, 100 that day: a storm exhausted it
  and mail pages failed silently for eight hours while ntfy carried on; [[alert-channel-exhaustion-unseen]]
  does not wait for the switch.
- 2026-11-24 — trimmed to Daniel's call of the stack ([[monitoring-stack]]'s Briefing and Log say why):
  the agent's proposals of 2026-11-11 went, none of them settled, with the reads that have gone stale and
  what was inferred; git's history holds them.
- 2026-11-25 — Daniel's calls: pull, and filtering on the watch-tower (*"lets decide for "pull" and
  "filter on the watchtower" these seem the most sensitive for a dedicated watchtower and weak hardware
  like pis in the chain."*). The watch-tower reads the boxes' numbers; the boxes do not send them. Each
  box's journal reaches the watch-tower whole and is filtered there, not on the box. Still open: how the
  journals travel, sent by `journal-upload` or pulled from `journal-gatewayd`.
- 2026-11-25 — Daniel's call on how the journals travel: *"the boxes send their logs."* The option laid out
  was systemd's `journal-upload` on each box; the pull decided above covers the numbers only. `[R]` The
  unit at the estate's systemd (260.5) runs it with `--save-state`: after a break it resumes from the last
  entry the receiver accepted.
- 2026-11-25 — Daniel's call on the log store: *"Victoria logs settled yes"*, VictoriaLogs in Loki's place
  ([[monitoring-stack]]'s Briefing).
  - `[M]` One day of msa2's journal (609,056 entries), streamed once and stored three ways on NixMain, the
    copies deleted after: 883 MB as sent; 545 MB as journald files from `journal-remote`'s defaults (msa2's
    own journal averages ~212 MB a day); 27.5 MB in VictoriaLogs 1.52.1, 24.0 MB with `CONTAINER_NAME` and
    `SYSLOG_IDENTIFIER` among its stream fields. Sent with zstd it is 51 MB, with lz4 121 MB.
  - `[M]` VictoriaLogs answers a journald upload with `Accept-Encoding: zstd` and takes a zstd body, but
    answers an lz4 or xz body with HTTP 200 and stores nothing (its log: `unsupported contentType`), so
    `journal-upload` would count those lines delivered. The agent's reading: the boxes send zstd only, and
    the build proves rows arrive from each box.
- 2026-11-25 — Daniel asks whether the boxes can keep their journals in RAM, stream them, and write to disk
  only once the unsent backlog passes a threshold, to spare their SSDs; open.
  - `[M]` journald's own disk writes (its `write_bytes` per day of its life) against the whole disk's, GB a
    day: wallbee 22 of 24, probepi 5.8 of 6.0 on its SD card (26,024 entries that day), nixci 31 of 103,
    forgebee 7.9 of 23, nas 0.9 of 5.8, kopia 1.0 of 6.0, msa2 66 of 130 — the last three from 2 hours
    after that morning's reboot.
  - `[R]` systemd 260.5: `Storage=volatile` keeps the journal in RAM only; `journalctl --relinquish-var`
    sends further writes to RAM and `--flush` moves them to disk; nothing switches between them by backlog.
  - `[M]` VictoriaLogs never writes the full-size stream: fed a 138 MB journal as a 7 MB zstd upload, it
    wrote 6 MB in all, merges included, for a 3 MB store. `-inmemoryDataFlushInterval` (default 5s) sets
    how often it saves what it holds in memory.
- 2026-11-25 — Daniel on the journals: *"I think this is the right shape."*, and asked whether that meant
  the shape the agent had just recommended: *"Yes you understand the "right shape" correct with journals in
  RAM, spilling to disk past a threshold."* Built after `journal-upload` works.
- 2026-11-25 — Daniel on the watch-tower: *"Also the watchtower is to be assumed as the most stable device of
  the estate. If needed a different box or hardware is on the table to achieve this. This was already the
  reason for the bump to proper x86 boxes (among others)"*. Then, after the agent set out where wallbee falls
  short and recommended a box of the watch-tower's own: *"The watchtower remains on wallpi for now. In the
  future we might want to upgrade."* — wallbee, wallpi having retired on 2026-11-13 (the agent's reading). And
  on power: *"UPS is not bought nor decided. Right now the power goes out -> all boxes are off fullstop
  including the watchtower."*
  - `[R]` Where wallbee falls short, as the agent set it out: it is on the house Wi-Fi
    ([[wifi-5ghz-fallback]]); its pod reaches every box only through NetBird's relays, since ADR-0068 fences
    containers off the LAN, and Daniel kept it so *"for now"* (ADR-0076's amendment); and it is also the
    wall's display, the plugs' router and the fleet-off button's box.
- 2026-11-25 — Daniel's call on the watch-tower's own journal and VictoriaLogs' save interval: *"like any
  other box, every 60s."* — wallbee's journal in RAM and sent to VictoriaLogs like every box's, and
  `-inmemoryDataFlushInterval=60s`. His reasoning: *"if we ever encounter a crashing wallbee we can still
  change the flag or boot in from a usb stick."*
  - `[M]` VictoriaLogs 1.52.1 on NixMain, 6.4 minutes at 11 lines a second: a 5 s interval wrote 949 KB, a
    20 s one 608 KB, about 210 and 140 MB a day. Fitted to those two runs: about 6 KB a save and 110 MB a
    day for the lines and re-packing, so about 120 MB a day at 60 s (an estimate). Lines are searchable 2 s
    after arriving whatever the interval; a clean stop inside a 60 s interval kept all 100 test lines, a
    SIGKILL lost all 100.
  - `[R]` journald on disk would not have kept the tail of a sudden crash either: ADR-0033's amendment of
    2026-08-10 found that it *"buffers and dies with the box"*, and the flight recorder that answered it
    retired with forgepi and buildpi.
- 2026-11-25 — Daniel's call on the metrics store: *"Prometheus."*, after a measurement the agent ran at his
  word (*"lets measure."*); VictoriaLogs stays the log store.
  - `[M]` NixMain, 3¼ hours: a real node_exporter (2,742 series a scrape, systemd units included) scraped as
    10 jobs, 27,420 series every 30 s; bytes each program wrote, on a RAM disk: Prometheus 3.12.0 79 MB
    (~590 MB a day, its first 2-hour block included), VictoriaMetrics 1.155.0 173 MB saving every 60 s
    (~1,280 MB a day) and 308 MB every 5 s (~2,280 MB a day); stores at the end 77 MB (its WAL included),
    8 MB and 11 MB. Both go on merging over the following days, which a 3-hour run cannot show.
- 2026-11-25 — Daniel on the channels: *"We already have email notifications via mailgun. I assume we keep
  them?"* — email through Mailgun's SMTP and ntfy stay, sent by Alertmanager. `[R]` ntfy's docs offer a
  built-in `alertmanager` template (`?template=alertmanager`); the estate runs ntfy v2.37.1
  (`app/ntfy/image.nix`), and whether that version has it is unread.
- 2026-11-25 — Daniel on what pages: *"yes all of those should page. I think we should go more from
  convention, not go from "whats already on the estate". gatus is quite a different module and way to
  operate."* The agent's reading: the pages stand as proposed — a box gone; a service failing most of its
  requests for minutes while its dependencies are fine; a backup not taken; a disk or pool failing or
  filling; the certificate near expiry; a page channel failing, sent over the other; the watch-tower down or
  blind, from the box that watches it. A failed unit, a restart loop or an unhealthy container goes to the
  wall by convention, not paging as ADR-0033's rule has it; outside dependencies and intermittent errors go
  to the wall; planned work silences what it stops. And the design starts from convention, not from what
  the estate does today.
- 2026-11-25 — Daniel's addendum on nas's and kopia's HDDs: *"In the past prometheus did constant reading on
  the hdds, causing them to always move and make sounds, even when "idle". can we prevent that?"*; asked, on
  the cause: *"yes very likely it was the logs on the hdd."*; and his call: SMART is read from the HDDs hourly,
  not every minute — *"yes an hourly interval seems more sensitive here. early prevention is most likely
  better than after the fact chasing."*
  - `[R]` Neither box spins its HDDs down (no spin-down setting in `hosts/nas` or `hosts/kopia`), and their
    journals, the spill included, sit on the NVMe system disk (`[M]` 2026-11-25). Both read every disk's SMART
    every 5 minutes today: their health publishers run estate-lib's `disk-health-check` ([[disk-health]]),
    which calls smartctl without skipping a sleeping drive (read 2026-11-26; an earlier search for
    `smartctl` in this repo alone had missed it). smartctl_exporter 0.14.0, at the pin, reads each drive
    every 60 s by default (`--smartctl.interval`) and skips drives in standby
    (`--smartctl.powermode-check=standby`).
  - The agent's reading of how to prove it: the HDDs' own read and write counters on nas and kopia do not
    move while Prometheus scrapes them.
- 2026-11-25 — Daniel on the rest of the open list:
  - a failed unit, a restart loop, an unhealthy container: *"no it should page, depending on the severity."*
    — the agent's reading in the entry above, that they go to the wall, was wrong.
  - the pagers that bypass Gatus today (the press's holds, nas's watchdog, the games reaper, lan-stranger,
    lan-gear-doors): *"yes these should also go via alertmanager"*. `[R]` A sixth posts to the same ntfy
    topic, in neither that list nor `checks.ntfy-door`'s: msa2's `bambu-stats` (`hosts/msa2/bambu-stats.nix`,
    found 2026-11-26).
  - how Gatus's jobs move: *"my gut says app by app decisions on what should page for it."*
  - who watches the watch-tower: *"nas should be able to keep that job as today?"* — asked, open.
  - who uses Grafana: *"only myself - noone else."*
  - backups: *"speaking plainly i do not think logs should be backed up"*.
  - how often Prometheus scrapes: *"I dont know. Leaning once per minute?"* — open.
  - the order of the switch: *"yes, i think first is the rollout and setup, then gatus retires once (or almost
    then) when the new monitoring stack is fully working and nothing depends on gatus anymore"*.
  - `[R]` nas's watchdog today (`hosts/nas/pi-watchdog.nix`) reads Gatus's `/health` every 5 minutes and,
    after 3 misses in a row, sends one ntfy push itself; it sends no mail, the Mailgun credential staying on
    the watch-tower.
- 2026-11-25 — Daniel's call on Prometheus's crash log, against the default the agent recommended: *"No,
  crashlog in ram"*. The agent's reading: its `wal` and the head's `chunks_head` on a RAM disk, the blocks on
  disk, and the in-memory hours saved on a clean stop (`--enable-feature=memory-snapshot-on-shutdown`); a
  crash or a power cut loses up to about three hours of numbers.
  - `[M]` Prometheus 3.12.0 on NixMain, scraping every 5 s for a minute, its `wal` and `chunks_head` deleted
    after the stop as a RAM disk loses them at a reboot: after a clean stop with the snapshot it restarted
    with all 12 readings; after a SIGKILL with none, and started cleanly, noting only the replaced lockfile.
    Blocks already on disk were not part of the test, and the pod's stop must leave time for the snapshot.
- 2026-11-25 — Daniel's answers to the four left open:
  - who watches the watch-tower: *"yes"* — nas asks the watch-tower's Alertmanager for an alert that always
    fires, in place of Gatus's `/health`, and pages directly when it is missing or no answer comes, over ntfy
    and by mail through Mailgun with a login of its own (the agent's reading of a yes to both halves of the
    question).
  - Grafana's door: *"yes"* — Grafana's own login, reachable over the mesh from Daniel's devices only.
  - retention: *"both for a year"* — logs and numbers kept a year; neither backed up, the agent's reading,
    since the numbers' backup was not named.
  - how often Prometheus scrapes: *"once a minute"*.
  - The agent's estimate of a year's storage: numbers 15–30 GB (27,000 series assumed, 1–2 bytes a reading,
    per Prometheus's docs); logs 13–15 GB (msa2's measured day, two thirds of the estate's log volume,
    scaled to seven boxes), less once [[reduce-log-noise]] lands; `[M]` wallbee had 435 GB free on 2026-11-24.
- 2026-11-26 — closed. Daniel's calls are written as ADR-0103, which supersedes ADR-0033 the day Gatus retires,
  and the build is three goals under [[monitoring-stack]], each blocked by the one before (*"Open multiple
  goals from the one, each blocked by the previous. I think your A-C makes a good split here."*):
  [[monitoring-platform]], [[monitoring-pages]], [[monitoring-off-gatus]]. The split came from three agents'
  independent proposals — by order, by Gatus's inventory, by risk — read back against the repo before use.
  What they raised that no call covers sits as questions in the tasks of the sessions that settle them
  (*"Record above as questions for their own sessions."*); how each of Gatus's jobs moves is decided app by
  app in [[monitoring-pages]], as Daniel asked.
