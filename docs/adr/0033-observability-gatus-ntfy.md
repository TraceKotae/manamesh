# 33. Observability & alerting: Gatus on the Pi + ntfy + Mailgun

> **Condensed for this public copy**: the decision, its reasons and its amendments as they stood
> when the copy was cut, on 2026-12-06. Its [full record](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/0033-observability-gatus-ntfy.md)
> adds the build's lessons, every drill and the calls as they were made.

- Status: Accepted, superseding ADR-0015; amended seventeen times, from 2026-07-22 to 2026-12-04.
  ADR-0103, a design not yet built at the cut, replaces it once Gatus retires.
- Date: 2026-06-14
- Deciders: Daniel

## Context

ADR-0015 set the intent — a minimal operational safety net, above all "did the backup run, and is a
host or disk healthy?", on a self-hosted push server and email; explicitly not a metrics and log
stack, which the previous estate had and tore down as over-built — and left the design to a later
ADR. This is that ADR. Until now the estate had no automated alerting at all: NetBird's dashboard
shows connectivity, never service, host or backup health.

Daniel's instinct was Uptime Kuma, his prior tool, but Kuma is configured by clicking into a SQLite
database — wrong for an estate where nothing is configured by dashboard. The requirement is Kuma's
three jobs — black-box probing, a status page and alerting — as code.

## Decision

- **Gatus is the engine.** One declarative YAML in git defines every check, the status page and the
  alert routing, with failure and success thresholds that give flap control and deduplication for
  free. It is an uptime and health checker with a status page — the minimal net wanted, not
  Prometheus, Grafana and Loki.
- **It runs on an outside observer** — a Raspberry Pi first, the watch-tower since (ADR-0076), a pod on
  wallbee from 2026-11-12. The observer must outlive msa2 and nas: one on msa2 would be blind exactly
  when it is needed, and could not send "msa2 is down". It reaches the estate read-only over the mesh
  and cannot log into what it watches — the right split of roles (ADR-0013), not a limitation.
- **Two probe directions.** *Pull*, black-box: Gatus fetches each service at
  `https://<svc>.manamesh.org` over the mesh, checking its status and that the wildcard certificate has
  more than ten days left. *Push*, white-box: each host computes what only it can see — pools, disks,
  failed units, mounts — and posts the verdict to a Gatus external endpoint; a missing push, the
  endpoint's heartbeat, is the dead-man's switch for a host that is down. Gatus also asks NetBird's API whether msa2, nas and kopia are connected — those three by decision,
  since other peers are off at times by design.
- **Two channels.** Email through Mailgun, sent by the observer, off the estate — the one channel that
  still works when msa2 is down; and ntfy, self-hosted on msa2, for push to the phone.
- **The status page** is `status.manamesh.org`, a reverse proxy on msa2 in front of Gatus, with
  browser-trusted TLS, its own access group and split DNS like every service. It is unreachable while
  msa2 is down — precisely when the email is doing its job.
- **Access.** The prober reaches each service's port 443 through `srv_acc_monitor`, posture-free since
  it is a machine; the hosts push to the observer as the `hosts` group.
- **The backup seam.** A `backups_nightly` endpoint with a heartbeat of about 26 hours: msa2's backup
  reporter posts the night's verdict after the window, and a skipped night alerts.

## Consequences

- The estate's first automated alerting: a service down, a host down, a certificate expiring, a disk
  or pool unwell, a backup skipped — to email and push, with flap control, all declarative.
- Who watches the observer: nas, since the amendment of 2026-07-22. Both failing at once is accepted.
- Monitoring must keep pace: onboarding a service registers it in Gatus's configuration and in
  `srv_acc_monitor`'s destinations.
- The observer's reach grows to every service — scoped to health probes on port 443, never
  credentials.

## Alternatives considered

- **Uptime Kuma** — rejected: configured by clicking, no configuration in git. Gatus does the same
  three jobs declaratively.
- **Prometheus, Grafana and Loki** — out of scope for a minimal net; revisited only if needs genuinely
  grew.
- **Push only, no dashboard** (systemd's `OnFailure` and a mailer) — the most minimal, but it reinvents
  the thresholds, gives no page at a glance, and a host that is down still needs a poller.
- **Gatus on msa2** — rejected outright: the observer would die with what it watches.
- **Healthchecks.io, self-hosted** — strong for the backup signal alone, but a second tool for what
  Gatus's heartbeats already cover.

## Amendments

- **2026-07-22 — nas watches the observer.** nas probes Gatus's `/health` every five minutes over its
  existing grant and pages the phone through ntfy after three misses, with a recovery push: the two
  watch each other, sharing no component.
- **2026-07-25 — the observer watches its own units.** Its host pushes its failed units and root disk
  to its own Gatus, after a reconcile wedge looped red for about 42 hours unalerted: the dead-man on nas
  covers a dark Gatus, not a sick host.
- **2026-08-10 — the forge's box gets the inside view.** Outside-in probes answer "is GitLab
  answering?", never "is the host healthy?", and a failed self-update left the box not converging
  under green probes. It pushes its own health like msa2 and nas, and a flight recorder writes a line a
  minute to disk before taking the next, since journald's buffer dies with a box that hangs hard.
- **2026-08-16 — kopia gets the inside view; it was the last box without one.** A deploy loop that
  cannot reach the forge exits before its verdict push, so its row held its last green until the
  seven-hour dead-man, where a publisher that counts failed units shows the wedge within minutes. Its heartbeat is right only
  while kopia runs around the clock: a watcher that powered the box off would read as a wedge.
- **2026-08-28 — msa2's sweep of its lane-1 containers had never once looked.** Two successive bugs
  each turned "the tool failed" into "there are no containers". The machine list is now fixed at
  evaluation from the declared containers, so it cannot fail to parse; only running containers are
  looked into, and one that cannot be asked is its own verdict, `<machine>-inner-unreadable`.
- **2026-08-30 — the status page becomes a lane-1 container**, with the same peer, door and
  pass-through. No Gatus row for the page, by decision: it could not fire while Gatus is down, and would only repeat
  `hosts_msa2` while msa2 is down. The doorman broken with Gatus well reds `hosts_msa2` through the
  lane-1 inner-unit sweep (`status-inner-N-failed`).
- **2026-09-27 — docker's own verdict on each container reds `hosts_msa2`.** A process hung inside a
  running container stayed up and unseen, since a restart policy acts only on exit. msa2's publisher
  asks docker every tick: `<container>-unhealthy`, `<container>-restarting` — because a crash loop is
  never `unhealthy`, each start resetting the mark — or `docker-unread`. The contract: a container's health check now pages, so it must fail only when its service is broken,
  and like every red row it holds the press.
- **2026-10-12 — ntfy's front door takes a page on three addresses and a poke on every other.** The pager and the pokes share one ntfy without a login — the mesh is the gate, so every peer that
  reaches it reads every topic for twelve hours — and the door tells them apart by address: the phone's two topics and Gatus's JSON root take a page, every other address
  128 bytes. A new publisher of pages needs its address in the door's list before it publishes, or its pages are
  refused unseen; `checks.ntfy-door` holds the four that exist — the press, Gatus, the games reaper and
  nas's watchdog — to the list. What the door does not stop is a peer that means to publish: ntfy's JSON
  at the root may name any topic.
- **2026-10-27 — a unit systemd keeps restarting reds its host's row by name.** A unit between a crash
  and its automatic restart is never `failed`, so crash loops went by under green rows — msa2's dhcpcd
  295 times in two days. The publishers read systemd's own record of each automatic restart and name a
  unit restarted three or more times within 30 minutes (`<unit>-restarted-<n>x-in-30min`), or say
  `restarts-unread`; Daniel's rule, with no exceptions. A deliberate restart writes no record, so a
  press's stops do not count. The contract matches docker's: a unit restarts only when it is broken.
  Rejected: the unit's restart counter (found zeroed with restarts behind it), systemd's start limit
  as the detector (it turns a self-healing loop into an outage), and coredumps (blind to plain exits).
- **2026-10-28 — the boxes in repos of their own say what they could not read.** Their publishers had
  pushed an unreadable disk or failed-unit count as zero — a green row from a publisher that could not
  look. They now say `root-disk-unread` or `failed-units-unread`, and name restart loops through the
  same check, imported from estate-lib (ADR-0096).
- **2026-11-01 — a journal check reads the speaker's own lines, and asks for one.** Every container's
  log reaches the same journal, so a commit message quoted in GitLab's log once paged `hosts_msa2`. The
  checks name the identifier (`-t dockerd`, `-t systemd`), `docker-journal-unread` reds when docker is up and silent for an hour (PID 1's tag has no such signal), and each check asks
  for one line, since under `pipefail` a search that
  stopped at its first match read as no match.
- **2026-11-15 — a disk's own health record reds its host's row.** No box read its disks' health, so
  msa2's NVMe, which holds every database, could wear out under a green row. estate-lib's
  `disk-health-check` reads each disk a box declares with smartctl and names the drive's own critical
  warnings, media errors past a declared count and wear at a declared limit; a disk it could not read, or a kind it does not judge yet, is red, never a pass. The set is Daniel's
  call. The counters only grow, so a page that stays is answered by a new disk or a raised limit.
- **2026-11-15 — nas's and kopia's disks, and whether their pools' data is intact.** The check judges
  SATA hard disks too — the drive's own verdict, attributes at their threshold, bad-sector counts past
  a declared count — and `modules/pool-health-check.nix` names a pool's read, write or checksum errors,
  damaged files, a last scrub older than 65 days, or a pool it could not read; its error counters clear
  with `zpool clear` after looking, or with a boot.
- **2026-11-21 — nixci's, forgebee's and wallbee's SSDs.** The check judges SATA SSDs — the verdict,
  attributes, sector counts where the drive keeps them, and its own wear gauge at 80 %. A counter an SSD
  does not keep is not judged. That covers every disk on the estate with a health record; probepi's SD
  card keeps none smartctl can read.
- **2026-11-23 — ntfy runs its official image in a pod again** (ADR-0080's amendments), so a release
  upgrade no longer touches the pager. The same peer, grants, data and settings; the door rule of
  2026-10-12 lives in its `nginx.conf` now, and docker's health check on ntfy's own `/v1/health` replaces
  the container's inner-unit sweep.
- **2026-12-04 — wallbee's and forgebee's rows name a container docker had to force.** forgebee's
  journal held docker's force line at every nightly snapshot of the forge from 2026-11-17 to 2026-12-03,
  under green rows. Both publishers read it (`container-force-killed`, or `force-kills-unread`) from the later of 25
  hours ago and five minutes before the running system was switched in, so a landing's own stop is seen, and a fault the nightly snapshot fires stays red between two nights —
  holding the row, and with it the press. Their blind check is not msa2's hour of silence, since dockerd
  is quiet there for most of a day, but a boot that holds no line of docker's. Both boxes' sidecars run
  under docker's init with `TINI_KILL_PROCESS_GROUP`, as msa2's do, and estate-lib's pod mold refuses a
  seat without the two.
- **2026-12-04 — msa2's row reads the force line through the same check, over the same window.** Its
  read had opened at the switch itself, so a kill in a landing's own stop went unseen.
