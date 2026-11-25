# 103. Prometheus, VictoriaLogs, Alertmanager and Grafana replace Gatus

- Status: Accepted — Daniel's calls of 2026-11-24 and 2026-11-25, in [[monitoring-stack-design]]'s
  session: the stack, *"grafana/loki/prometheus (+other monitoring tools in that ecosystem) fully
  replace gatus as a more mature monitoring system."*, its log store since *"Victoria logs settled
  yes"* and its metrics store *"Prometheus."*; the rest of his calls are quoted under each decision.
  A design, not yet built: it takes effect as [[monitoring-stack]]'s sessions land, and Gatus and
  ADR-0033 stay in force until then. It supersedes ADR-0033 on the day Gatus retires, and amends
  ADR-0076: the watch-tower runs this stack in Gatus's place.
- Date: 2026-11-25
- Deciders: Daniel. Where a line is the agent's proposal or reading, it says so.

## Context

Gatus watches the estate today (ADR-0033) from the watch-tower, its pod on wallbee (ADR-0076). Read
and measured for this design, 2026-11-24 and 2026-11-25:

- **Every row pages on its own.** 81 rows — 38 that Gatus probes, 43 that boxes and jobs push — and
  each pages over ntfy, 77 of them by mail too. In the week to 2026-11-24 rows went red 240 times
  outside the 03:00–07:00 quiet window, in 24 incidents; five incidents made 208 of the reds. Mailgun's
  100 mails a day ran out on 2026-08-21 and again on 2026-11-24, when it refused 92 pages.
- **No history.** Gatus keeps a row's last 100 results; the hub's collectors keep their latest reading.
- **The journals write more than the logs are worth.** On 2026-11-24 the seven boxes wrote 137 MB of log
  text, 1.2 GB as full entries; NetBird wrote half of msa2's text and three quarters of wallbee's
  ([[reduce-log-noise]]). journald's own disk writes, 2026-11-25, GB a day: wallbee 22 of 24 for the
  whole disk, probepi 5.8 of 6.0 on its SD card, nixci 31 of 103, forgebee 7.9 of 23.
- **nas's and kopia's HDDs must stay quiet.** A Prometheus of the previous estate kept them seeking
  even when idle — most likely, Daniel judges, its logs on the HDDs.
- **The watch-tower stands where ADR-0076 put it:** a pod on wallbee whose sidecar reaches every peer
  only through NetBird's relays, ADR-0068 fencing containers off the LAN (*"yes we keep it on the relay
  for now"*). wallbee has 15.4 GiB of memory and had 435 GB free on 2026-11-24. No UPS is bought or
  decided: *"Right now the power goes out -> all boxes are off fullstop including the watchtower."*

Daniel's frame: *"I think we should go more from convention, not go from "whats already on the
estate". gatus is quite a different module and way to operate."* — and, from 2026-11-24, *"Id like to
only depart from best practice where there is reason"*.

## Decision

1. **Four tools, one role each, on the watch-tower.** Prometheus keeps the numbers and runs the alert
   rules; VictoriaLogs keeps the log lines; Alertmanager decides who is told and how often; Grafana is
   the screen over both stores. They run on wallbee, the watch-tower — *"The watchtower remains on
   wallpi for now. In the future we might want to upgrade."* (wallbee: wallpi retired on 2026-11-13) —
   which is to be *"the most stable device of the estate"*, another box or hardware on the table to
   make it so.

2. **The numbers are pulled, once a minute** — *"The watchtower watches - it should spend the cpu."*,
   *"once a minute"*. Every box runs exporters that answer when asked: node_exporter with its systemd
   collector everywhere, smartctl_exporter where there are disks. On nas's and kopia's HDDs SMART is
   read hourly, not every minute — *"early prevention is most likely better than after the fact
   chasing."* Nothing of the stack is stored on those HDDs.

3. **The logs are filtered on the watch-tower, and the boxes send them.** Each box's journal stays in
   RAM and spills to disk only once the backlog it has not yet sent passes a threshold — *"journals in
   RAM, spilling to disk past a threshold"*, wallbee *"like any other box"*. systemd's `journal-upload`
   sends each journal whole, zstd-compressed, to VictoriaLogs (*"the boxes send their logs."*); it resumes
   after a break from the last entry VictoriaLogs accepted (`--save-state`, in the shipped unit).
   - **zstd only.** VictoriaLogs answers an lz4 or xz upload with HTTP 200 and stores nothing (measured
     2026-11-25), and `journal-upload` would count those lines delivered.
   - **What is relevant is a saved query, not what is stored.** VictoriaLogs keeps every line it gets;
     it saves what it holds in memory every 60 s (*"every 60s"*).

4. **Prometheus keeps its crash log in RAM** — *"No, crashlog in ram"*, against the default the agent
   recommended. Its write-ahead log and head chunks live on a RAM disk, its blocks on disk, and it
   saves its in-memory hours on a clean stop (`--enable-feature=memory-snapshot-on-shutdown`). A
   clean stop and restart lose nothing; a crash or a power cut loses up to about three hours of numbers.

5. **A year of both, capped, and no backup.** Numbers and logs are kept a year — *"both for a year"* —
   under a size cap of 200 GB (*"Lets put the cap at 200GB"*; for both stores together, the agent's
   reading). The logs are not backed up — *"speaking plainly i do not think logs should be backed up"*
   — and neither are the numbers, the agent's reading.

6. **Pages go out over ntfy and by mail, through Alertmanager, grouped** — the channels as today
   (*"We already have email notifications via mailgun. I assume we keep them?"*): mail through
   Mailgun's SMTP with the watch-tower's `alerts@mg` login, ntfy through its built-in `alertmanager`
   template. One incident sends one notification, and a channel that stops delivering pages over the
   other.
   - **What pages:** a box gone; a service failing most of its requests for minutes while its
     dependencies are fine; a backup not taken; a disk or pool failing or filling; the certificate near
     expiry; a page channel failing; the watch-tower down or blind, from the box that watches it. A
     failed unit, a restart loop or an unhealthy container pages too, by its severity — *"no it should
     page, depending on the severity."*
   - **App by app.** Which of an app's alerts pages is decided app by app as the build reaches it — *"my
     gut says app by app decisions on what should page for it."*
   - **Not a page:** what the estate cannot act on — an outside dependency down (NetBird's management or
     relays, Todoist), an intermittent 500 or 504 — shows on the wall: *"If another service has an
     intermittent 500 or 504 its not something i need to be alerted about since there is nothing for me
     to act on."* (2026-11-24).
   - **Planned work** silencing exactly what it stops, the silence expiring by itself, in place of the
     fixed 03:00–07:00 window, is the agent's proposal, not yet decided.

7. **Every page goes through Alertmanager** — the press's holds, the games reaper, lan-stranger and
   lan-gear-doors as well, which page ntfy directly today: *"yes these should also go via
   alertmanager"*. The one that cannot is nas's watchdog, which pages when the watch-tower cannot.

8. **nas watches the watch-tower**, as it does Gatus today (*"nas should be able to keep that job as
   today?"* — *"yes"*). It asks the watch-tower's Alertmanager for an alert that always fires, and when
   the alert is missing or no answer comes it pages itself, over ntfy and by mail through Mailgun with
   a login of its own.

9. **Grafana is Daniel's alone** — *"only myself - noone else."* It has its own login, reachable over
   the mesh from his devices only, so it works while msa2 and its Authentik are down.

10. **The order: build, run, then retire Gatus** — *"first is the rollout and setup, then gatus retires
    once (or almost then) when the new monitoring stack is fully working and nothing depends on gatus
    anymore"*. What depends on Gatus moves first: the hub's status row and status page, statuspage-stats,
    merge-watch's deploy rows, nas's watchdog, the press's "is the estate green?" (ADR-0102 decision 5,
    one place, Daniel 2026-11-14), the mesh canary and the container fence, which probe Gatus's own
    `/health`, and the off button, which stops Gatus's pod.

## Consequences

- **New doors.** Prometheus reaches into every box for its exporters' ports, and every box reaches into
  the watch-tower to send its journal: NetBird policies of their own (ADR-0068). The boxes' pushes to
  Gatus's `:8080` end with Gatus.
- **The relays are in every read.** While the watch-tower's pod reaches the boxes only through NetBird's
  relays, a relay outage blinds it; "most reads failing at once" has to mean "the watch-tower cannot
  see", not a page for every box.
- **Accepted losses.** A crash of wallbee loses up to 60 s of logs and up to about three hours of
  numbers; a power cut loses those and every box's unsent journal in RAM.
- **The disks.** journald's writes leave every box's disk (most of what wallbee's and probepi's take
  today). On wallbee the stack writes, by the agent's estimates, about 0.3 GB of numbers a day at once a
  minute and about 0.1 GB of logs; a year of both is about 30–45 GB. On nas and kopia only SMART touches
  the HDDs, hourly.
- **The most sensitive store on the estate.** Every box's whole journal sits on wallbee for a year,
  behind Grafana's one login and the mesh.
- **History exists.** A year of numbers and logs, where Gatus kept a row's last 100 results.
- **Mailgun's cap stops being a storm's casualty**: one notification an incident, and its failure seen.
- **ADR-0033's rules are not carried over by default.** Each estate lesson that is about the platform
  rather than about Gatus is raised as the build reaches it, for Daniel to choose.

## Alternatives considered

- **Loki for the logs** — the convention, and the name in Daniel's first sentence. Not taken: with
  the boxes sending, VictoriaLogs takes `journal-upload` itself where Loki needs `journal-remote` and
  Alloy in front of it; it keeps every line where Alloy drops what it filters out; and one day of msa2's
  journal, 883 MB as sent and 545 MB as journald files, was 24–28 MB in VictoriaLogs (measured 2026-11-25).
- **VictoriaMetrics for the numbers.** Not taken: scraping the same 27,420 series every 30 s for 3¼
  hours it wrote 173 MB saving every 60 s and 308 MB every 5 s, where Prometheus wrote 79 MB (measured
  2026-11-25); Prometheus is the convention.
- **Push, with Alloy on every box** — the agent's first recommendation. Not taken: *"The watchtower
  watches - it should spend the cpu."*
- **Filtering on the boxes.** Not taken: *"filter on the watchtower"*.
- **The watch-tower pulling the journals from `journal-gatewayd`.** Not taken: *"the boxes send their
  logs."* Nothing shipped remembers where a pull stopped.
- **A box of the watch-tower's own** — wired, on the UPS, the stack on its own mesh identity — the
  agent's recommendation. Not taken for now: *"The watchtower remains on wallpi for now."*
- **Prometheus's crash log on disk**, the default. Not taken: *"No, crashlog in ram"*.
- **VictoriaLogs saving every 5 or 20 s, and wallbee's own journal on disk.** Not taken: *"like any
  other box, every 60s."*
- **Collecting every 5 minutes.** Not taken: *"once a minute"*.
- **Zabbix, Checkmk, Icinga, Netdata, OpenObserve and SigNoz** — weighed and set aside on 2026-11-25:
  their setup is kept by their own UI, or their dashboard needs a cloud sign-in, or one younger product
  would replace four.
