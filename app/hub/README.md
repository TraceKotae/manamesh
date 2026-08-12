# app/hub — hub.manamesh.org: the wall/desk dashboard (ADR-0062 context)

The estate's home screen, built for the wall-mounted touchscreen (`wallpi`) and equally
usable from any `acc_hub` browser: clock (Berlin — hosts run UTC, humans don't) + Gatus
estate rollup, the **in-flight zone** (full width under the health rollup, and the
2026-08-11 forge rebuild's centrepiece — present only while something MOVES: one
full-width STRIP of stage cells per live pipeline, running or queued — the gate's
cells are its actual serialized jobs — plus the LANDING strip (gate ✓ · estate ·
soak) and the train's engraved status line; a verified landing folds it to one
engraved line for its 10-minute lap, and an idle estate has NO strip at all), the
**activity column** (running now ·
queued CI · attention debts · the next hour; an unlisted timer self-surfaces amber
rather than hide), the **ledger card** (the delivery system at rest: applied sha +
the pull fallback, open MRs + the gate median, train state — its row carrying the
start control inline — the backups line, the disk FAULT channel), msa2 vitals,
estate storage truth (msa2 root · nas tank pool · kopia backup pool, the latter
cached across the box's sleep), and the **internet card** — the controller
inventory: clients · top talkers · hardware. The WAN trace that headed it left the
wall on 2026-08-11 (Daniel: "Remove the WAN Graph. Keep all of the rest") — the
band's four internet dials carry the line's now-numbers, and overnight history is
Gatus's job. Hand-rolled static page
in the ADR-0058 games mold — vanilla JS, no build step, no upstream, no update lane
(`site/` is the whole UI). Job curation (labels + what counts as plumbing) lives in
`site/app.js` on purpose: tweaks ride the ETag self-reload to the wall, never a host
switch. That has paid off twice — the Kestra feed and then the CI feed each landed
**collector-side only**, because the renderer had been written to their shape in
advance.

- **No app container, and one capability — not a credential (ADR-0067).** The panel stopped
  being read-only when the agenda page gained a *close this task* button. What the pod holds
  is a bearer opening exactly ONE verb on `agenda-control` (msa2 wt0:8721, the games-control
  shape); the Todoist token and the Kestra password never leave the host, so nothing the pod
  holds can be replayed against a third party. nginx injects the bearer server-side, so the
  browser never sees it either. The daemon closes the task in Todoist and then rings
  `taskmesh-sync` after a minute of quiet — writing to a **spoke**, never the taskmesh hub
  repo, because ADR-0044 says humans edit in the spokes and the hub-file editing ladder is
  deliberately unbuilt. Ordering is the safety property: the close is durable in Todoist
  *before* the bell rings, so a failed or cancelled ring costs latency, never the tap.
  A dead daemon would otherwise be an invisible failure (the staleness marker covers only
  the read feed), so Gatus probes its tokenless `/healthz` by name.
- **Every data card is still read-only.** Each is a host
  file-contract bind-mounted read-only — `/var/lib/hoststats/latest.json` (~5 s timer,
  `hosts/msa2/hoststats.nix`, schema `hoststats/v4` — two lanes: vitals every tick,
  the heavy disk/pool/backup probes on a 60 s in-script TTL stamped `heavy_at`; it also relays the other boxes'
  storage truth: `nas_pool` read off the tank NFS mount that nas writes onto, and
  `kopia_box` polled from wt0:8731 with a cached fallback, plus the two CI/train
  feeds behind the delivery card below) and
  `/var/lib/omada-stats/latest.json` (2 min timer, `hosts/msa2/omada-stats.nix`,
  `docs/runbook-omada-stats.md` — ⭐ that file carries **two clocks**: the WAN rate is
  SNMP against the gateway and keeps the 2 min beat, while the OC200 half is only
  refetched every `inventoryMaxAge` because a handshake to that little box costs ~60 ms.
  The card greys its client/talker/hardware rows on `inventory_at` and the band's
  dials on `collected_at`; one timestamp over both would have claimed the device
  rows were as fresh as the dials) and `/var/lib/agenda-stats/latest.json` (5 min timer,
  `hosts/msa2/agenda-stats.nix`, schema `agenda-stats/v1` — the agenda page's calendar +
  Todoist feed; it deliberately does NOT relay through hoststats the way kestra-stats
  does, because `/api/host` is a 5 s poll and a day's schedule has no business riding
  that cadence) — plus one nginx reverse-proxy of the Pi's Gatus
  statuses (`/api/estate`, the app/status precedent).
  Two feeds ride INSIDE hoststats rather than earning routes of their own, because
  they belong beside the running jobs at the same 5 s cadence: `kestra-stats`
  (running flows, the schedule, and the update train's KV state) and `ci-stats`
  (`hosts/msa2/ci-stats.nix`, schema `ci-stats/v3` — the forge gate and the in-house
  GitLab pipelines, two instances: per-stage detail on every LIVE pipeline, the
  delivery row's main/deploy gap + red gate rows + gate median, and since v3 its
  `mrs` block — the open-MR count and the train's hopper, lane by branch shape +
  labels, this collector being the hopper's one producer since the GitHub half
  retired). One `read_api` project token per project; none ever reaches the pod.
  The `/api/*` surface is an explicit four-route allowlist; auth is the mesh ACL
  (`acc_hub` = Daniel's seats + wallpi, posture-checked). Friends' surface stays
  games.manamesh.org — this one shows operator vitals.
- **Built for an always-on kiosk**: cards grey themselves when their source goes stale
  (each payload carries `collected_at`), an offline banner covers a dead pod/mesh hop,
  and the page self-reloads when the ETag of ANY file it is made of changes (`/`,
  `/app.js`, `/app.css`) — a merged PR reaches the wall without anyone touching it. It
  watched only index.html until 2026-08-03, which meant a script-only PR silently never
  arrived; #779 fixed the class. A throw in the page's OWN model/render code is a third
  state, never conflated with the first two: the fed cards grey with the age chip
  reading `render error` (stack in the console), because a transient exception once
  froze the zone on its last good frame while the CSS glides kept it looking alive
  (hub-wall-render-freeze, 2026-08-12) — `--scenario renderfault` fires the class on
  purpose.
- **Secrets**: `app/hub/secrets.yaml` holds two, and neither is a third-party
  credential — `hub_nb_setup_key` (the sidecar's one-off enrollment key, spent after
  first use) and `agenda_control_token` (ADR-0067's capability: one bearer opening one
  verb on `agenda-control`, injected by nginx server-side so the browser never sees it).
  Every token that could be replayed against a SaaS or the estate lives on msa2.
- Backup-exempt: fully git-reconstructible (config-only, no state).

## §demand — the collectors run only while someone is looking

Every feed behind this panel used to be collected forever: msa2 vitals every 30 s, Kestra
and CI every minute, the OC200 every two, the calendar every five — all night, whether or
not a browser existed anywhere on the mesh.

⭐⭐ **The page's existing poll IS the demand signal.** No beacon, no extra endpoint, no
daemon. Each `/api/*` location appends one byte to its own file under `/srv/demand`, the
pod's single writable mount, and the collector on msa2 reads that file's **mtime**. Data
leaves the host through a bind mount; demand arrives through one.

| piece | where |
| --- | --- |
| the byte | `config/nginx.conf` — `log_format demand ''` + a per-location `access_log` |
| the mount | `compose.yaml` — `/var/lib/hub-demand:/srv/demand` (the only RW mount) |
| the gate | `hosts/msa2/hub-demand.nix` + each collector's `ExecCondition` |
| the page half | `site/app.js` — pauses on `document.hidden`, plus a quiet window for the wall |

Notes that are easy to get wrong, all of them silent when wrong:

- **`ExecCondition`, not `ExecStartPre`.** systemd records a failed condition as a clean
  SKIP, so a gated-off collector never appears in `systemctl --failed` and never pages
  the health publisher on msa2.
- **`OnUnitInactiveSec`, not `OnUnitActiveSec`.** A condition-skipped unit never enters
  `active`, so an `OnUnitActiveSec` timer would keep computing its next elapse from the
  last *real* run — a time already in the past — and re-fire in a tight loop.
- **`PathModified`, not `PathChanged`,** on the agenda's `.path` unit. `PathChanged`
  waits for `IN_CLOSE_WRITE` and nginx never closes its log, so the unit would simply
  never fire and the agenda page would look permanently stale with nothing reporting a
  fault.
- **The wall does not go `hidden` when it blanks.** wlopm powers the output down; the page
  has no idea. Hence the quiet window (00:30–06:25 Berlin), scoped to the `?wall=1`
  marker so a phone at 02:00 still updates — and ending five minutes early, so the panel
  lights up on fresh readings rather than filling in a grey one.
- **Machines are allowed to want things.** The speedtest quiet gate runs at 06:12 UTC
  with nobody awake; it `poke`s the Omada feed and starts the collector rather than
  reading a stale snapshot and silently concluding the line was quiet.
- **Gatus probes `/`, not `/api/*`,** so monitoring creates no phantom demand. Keep it
  that way — a probe pointed at an `/api` route would defeat all of this silently.
- `hub-demand` truncates a demand log in place past 64 kB, **restoring its mtime**: the
  clock and the file are the same object, and a naive truncate reads as a fresh request.

Ops:

```sh
hub-demand status                      # per feed, how long since anyone asked
hub-demand poke omada                  # want a feed on behalf of a machine
systemctl list-timers 'hub*' 'omada*'  # the gated cadences
journalctl -u omada-stats -n 5         # "skipping: omada last wanted 900s ago (ttl 120s)"
```

## §design — the panel reads as a load dashboard

It is an object on a wall in a living room, lit ~18 h a day, so it is styled as a
domestic instrument rather than a NOC console: warm graphite backplate, engraved
legends, milled dials. **The resting state is deliberately almost colourless** — colour
is an alarm channel, not decoration, so an estate that is fine looks calm from the sofa
and anything wrong is the only coloured thing on the wall.

Four rules; every component obeys them, and breaking one is how this drifts back into
a generic dashboard:

| rule | meaning |
| --- | --- |
| **ring = a fraction of capacity** | …and **a full ring is always bad**. WAN ↓/↑ against the speedtest ceiling, **ping against a 100 ms usable ceiling**, cpu, memory, thermal (30 → 85 °C), and the three disks. Nothing that is *good* at 100 % may be a ring — which is exactly why estate health is teeth. |
| **hue = severity** | ink → `--warn` ≥ 70 % → `--alarm` ≥ 90 % → full + red ≥ 100 % (disks shift to 80/92). Never hue for identity or decoration. |
| **motion = activity** | running jobs pulse; the minute bar sweeps. Nothing else moves, and `prefers-reduced-motion` stops it. |
| **the minute bar is quiet** | it is the one moving part and the page's proof it has not frozen, but it is background reassurance rather than a reading — it was Braun yellow for about an hour and read as an eyecatcher from the sofa, so `--live` now sits in the legend register. There is deliberately **no** decorative accent hue on this page; if a card wants emphasis it takes a severity colour or none. |

**The internet set carries two latency rings, and they answer different questions.**
Throughput says how much of the line is in use; it cannot say whether using it is
pleasant, because a saturated line and a responsive one show identical Mbit/s. Latency
sits beside throughput on purpose: when the line chokes, the WAN ring fills AND these
redden, and that pairing is bufferbloat — the honest answer to "why is everything laggy
right now".

- **ping** — how far away everything feels: p50 against a **stated 100 ms** usable
  ceiling, not a learned baseline, because "how slow is too slow" is a property of what
  people do with a link (calls, games, shells) and not of this link's history. **Packet
  loss raises the severity without moving the ring**: a few percent ruins a call while
  the median still looks healthy, so the ring keeps meaning *how slow* and the colour
  means *how bad*.
- **jitter** — how STEADY it has been, which is what calls and games actually need. The
  ring is the **worst of the recent window** (the collector keeps the last 10 samples,
  none older than 30 min) rather than the latest reading, because jitter is intermittent
  by nature and one calm minute should not erase a link that was unusable a moment ago.
  The **current sample rides the same ring as a faint tick**, so a wide arc with a small
  tick reads as "it was bad recently, it is calm now". Ceiling is 50 ms: wobble breaks a
  link long before steady delay of the same size would bother anyone.

Jitter is **IPDV** (RFC 3393 — mean absolute difference between *consecutive* round
trips) rather than a standard deviation, and computed in arrival order: a link
alternating 10/60/10/60 ms is miserable, its stddev is an unremarkable 25, and sorting
the samples first would smooth every sawtooth into a ramp and make every link look calm.

⭐ They ping **every two seconds, ten times a minute, and only while the home screen is
being looked at** (Daniel: "not at near realtime (500ms)"). The stated cost: the panel
cannot tell you whether the line was bad at 3 a.m. It is a now instrument; overnight
history is Gatus's job.

**Navigation is chrome, not an instrument.** It used to be three tiles at the foot of the
workload card, which both capped the estate at three destinations and put a control
surface inside a data card. It is now a **left rail**: the panel's frame, holding fat
always-labelled touch targets (no hover, no tooltip, no flyout — the wall has neither a
mouse nor patience). Left rather than top because it grows down the axis that has room:
vertical space is the scarce one on a 1080p landscape panel, where a top bar would have
cost the band or the spine. The current page is marked the way a dial names itself — ink
plus a hairline, never a hue. Rail icons are **inline SVG, never font glyphs**: the
self-hosted Plex subsets carry latin and about a dozen symbols, so any pictographic
character silently drops to DejaVu on the wall or draws tofu.

The rail is duplicated verbatim into every page. That is the ADR-0058 mold's honest cost
(no build step, no templating) and it buys one thing back: a static rail still draws when
`app.js` fails, which an injected one would not. Keep the copies in step.

Both non-home destinations render **framed under that rail**, because the kiosk has no
back button and a cross-site link is a one-way door. `games.html` always did; `status.html`
joined it after the plain `status` navlink turned out to strand the wall on
status.manamesh.org until someone rebooted it — the status pod sent `X-Frame-Options:
SAMEORIGIN` and no `frame-ancestors`, so it simply could not be framed. It now adds a
**frame-ancestors-only** CSP (`app/status/config/nginx.conf`): Gatus is an upstream SPA
that sends no CSP of its own, so a full strict policy would risk its assets for nothing.
**`games.html` now frames a page that speaks this language too.** app/games was restyled
into the same instrument (its own `site/`, its own copy of these tokens and of the dial —
the ADR-0058 mold has no build step and no shared asset pipeline, so the two files are
siblings that have to be kept in step by hand, not one file included twice). Its rings mean
what rings mean here: a game pod's cpu and memory against **its own cgroup ceiling**, so a
closed ring is a server being throttled or nearly OOM-killed. `status.html` keeps Gatus's
own look — it is upstream software, not ours to restyle.

### the in-flight zone, the ledger, and the activity column

The estate's SECOND horizontal rollup is the **in-flight zone**: full width under
the spine, and pure MOTION. Rebuilt twice on 2026-08-11 — first as a literal
train of wagons, then, the same evening, as what it is now (Daniel, watching a
live session: *"Im happy for a full redesign or a departure from the 'train'
aesthetic … you kept too much of the older, partially crappy code"*). Three
states, and the third is absence:

| state | what shows |
| --- | --- |
| **live** | one full-width STRIP of stage cells per live pipeline — running or queued, every one of them — plus the LANDING strip and, during sessions, the train's engraved status line. |
| **landed** | one engraved line — `landed HH:MM · !N <title> · verified` — for the 10-minute lap after the soak verifies. |
| **hidden** | `display:none`. An idle, fresh estate has no strip at all. |

The rules, each one bought by a live sighting:

- **Every live pipeline is a strip.** The gate (serialized one job per stage —
  ci/forge-gate.yml, cheapest first by measured medians — so the cells ARE the
  gates: `sops-guard · needs-lint · tasks-lint · gatus-config · tofu-validate ·
  check · deploy`), Renovate sessions, MR checks, image builds. A pipeline
  QUEUED behind nixci's serial slots draws quiet in place — dim, motionless,
  `queued Nm` — because "I don't see all running pipelines" was the finding:
  nothing live is ever hidden, and waiting is a fact, not motion.
- **Cells fill against their own job's norm** (`7s of ~11s`), glide to the
  norm's endpoint, and pulse only while active; no norm means a full pulsing
  cell ("active, progress unknown"). The note answers the question in words:
  `#iid · <job> · elapsed of ~norm · k/n`. ⭐ Strips and cells are PERSISTENT,
  KEYED DOM, updated in place — the first cell renderer rebuilt per poll on
  detached nodes, the browser skipped the width transition on insert, and every
  bar spawned at its glide TARGET ("renovate at almost complete while reading
  1/6 min"). Never re-insert a node whose transition is running.
- **The LANDING is its own strip** — `gate ✓ · estate · soak · verify` — the
  delivery tail of the sha the estate is swallowing. Pull and apply are
  sub-poll events on the poke lane (modules/deploy-poke.nix), so `estate` is a
  BINARY cell: lit when this box runs the sha, pulsing in the short gap, red on
  quarantine (`journalctl deploy-apply` in the note) — and a pull genuinely
  overdue (> 2 min behind the FF: a dead poke) warns in words with the 30-min
  fallback tick, never a crawl toward an invented denominator. The soak fills:
  an inflight MR against its own `soak_min`, a hand-merge against the flow's
  flat 5 (ADR-0069), starting at the LATER of the KV stamp and the session's
  settle clock (the 15/13 sighting).
- **The VERIFY station is the honest tail** ([[hub-ci-done-strips]]): a soaked
  bar used to sit at a silent 100% for up to ~30 min while the drain flag
  waited for the tick. The fourth cell waits through the soak, then GLIDES
  from soak-complete toward the next merge-capable tick (`nextTrainRun`, dark
  hours included), note `soaked · verifying ~HH:MM`. ⭐ `last_tick` is the
  verdict on a passed tick (Daniel's sighting, 2026-08-12): a hand-merged
  landing is verified SILENTLY — the tick drops the drain flag and writes no
  `landed` event — so `last_tick ≥` the target means verified, **the drain
  flag dropping is a verdict in its own right** (round three: the flag's
  drop IS the verification event, and the glide must end the moment the
  train closes, however early), and only `last_tick` still BEFORE a passed
  target with the drain still up earns full + pulsing with the missed tick
  named. The target anchors to the FLOW's own clock (its KV stamp + its
  soak floor), never the display soak's settle-maxed eta — the wall's clock
  starts later on purpose, and projecting from it named a tick one grid
  step after the one Kestra verified at. Train stopped, or Kestra dark →
  NO cell, words instead.
  One active station at a time: a completed soak parks on the static done
  face while verify glides — two pulsing cells on one strip was the same
  sighting. ⭐ Verified is a VERDICT, not a station (round two, same day):
  the whole strip takes the done-lap face — all four cells whispered green,
  `✓ verified · HH:MM` — holds one ~3-min lap on the session's own clock
  (`mem.verifiedAt`; last_tick keeps advancing and can never age), then
  LEAVES. A lone green cell read as an oddity, and a strip with no end sat
  on the zone until the next hand-merge overwrote the foreign KV stamp.
- **A finished pipeline holds a ~3-min DONE LAP** (ci-stats v4 `recent`,
  [[hub-ci-done-strips]] — "jobs sometimes land on the dash already 100%
  done"): same strip key as the live walk, so the watched cells complete IN
  PLACE — filled with the whispered `--ok-rest` green (the first green on any
  cell, and it must not outshout live work), note flipped to `✓ passed ·
  HH:MM`; a wall that never saw the walk draws one full green cell. A failed
  pipeline draws its red lap the same way. The producer already judged the
  page: canceled never ships, a red buried by a newer pipeline on its ref
  never ships (the Renovate-rebase respawn guard), and the delivery gate ref
  never ships — the gate/red-gate strips own it.
- **Double occupancy is two strips.** The newer merge's gate strip above the
  older sha's landing strip — no wagon choreography, no monotone pass, and the
  identity question answers itself.
- **A red gate stays.** No live re-run → a red `gate` strip with the failing
  pipeline and the train's own `red_since` clock; a re-run's live cells replace
  it until they go green or join it.
- **The train's own state is ONE engraved line** above the strips: red
  `train stopped · clear the KV flag`; `train draining · N in hopper · next
  merge HH:MM` (the merge-capable tick — UTC hours 2–6 skipped, floored past an
  active soak); `train draining · verifying prior landing ~HH:MM` when the
  hopper is empty but a soaked landing awaits its tick (the drain flag is
  bookkeeping then, not pending cargo); `train draining · discovering` while
  Renovate runs with nothing eligible yet. A feeder must never animate toward
  a merge with an empty hopper — the "0 hopper moving towards merge" sighting.

The walk stays **sha-keyed** and the model PURE (`(payload, mem) → model`, one
sessionStorage record: the sha→first-seen settle clocks with their baseline
flag, plus the overdue-pull stamp). The hopper count lives in the train line
and on the ledger's train row; the cargo is NAMED on the activity column's
scheduled shelf (`mrs.queue_mrs`, eligible()'s own rank order, `train: !N` at
the next merge-capable tick, `+N more` past the cap) — a stopped train
schedules nothing, and the zone's red line says why.
The **activity column** is *what the box is doing*: kestra flows, major timers,
backups naming their services — running pipelines render on the zone's pipes
instead (one fact, one instrument), and deploy APPLY is the landing strip's
estate cell. A running job's "how far against its own recent norm" moved with
them onto the stage cells; the norm is still that job name's median recent
duration, and a job that has never yet succeeded pulses full rather than invent
an estimate. Queued CI moved to the zone too (2026-08-11, the strips redesign):
a pipeline waiting on nixci's serial slots is a quiet strip in place, so queue
depth reads where the pipelines are — the old hollow-dot shelf is gone.

⭐ **Every row on that card names a piece of work.** Container CPU rows died of
that rule on 2026-08-03 (`gitlab · 100% cpu` — "a measurement and not the workload
that caused it"), and on 2026-08-11 the **containers ranking followed** (Daniel:
"doesn't tell me much of value"). Its signals, named at deletion: load pressure —
the band's cpu/memory dials; per-service health — the Gatus spine, which pages;
the `N unhealthy` count — nowhere on this panel now, accepted. The on-demand lanes
(whisper, kokoro) are still owed probes that name the work —
`docs/tasks/hub-lane-probes.md`.

⭐⭐ The card polls every 60 s and costs almost nothing, because **every CI read is
conditional** (GitLab honours `If-None-Match` end to end; a quiet minute is a
handful of 304s, and the moment anything changes state the ETag changes with it).
v3 keeps the discipline where it bites: stage detail is one conditional read per
LIVE pipeline and none at all while idle (the retired running-jobs call was asked
1,440 times a day to be told "none"), the MR page 304s most of the day, and the
norms fetch only runs while something builds. The snapshot's `timing` block still
reports `requests`/`fetched`/`not_modified` so the claim is checkable rather than
trusted.

The **ledger card** (middle column) is the delivery system at rest — the standing
facts the zone must not keep a strip open for: `estate` (applied sha · in
step/behind · the pull fallback tick), `forge` (open MRs · the gate's measured
median), `train` (ready/draining/stopped · queue count) — whose row CARRIES the
start control (ADR-0069) as a slim inline verb: parked at a card's foot it read as
a stray button (Daniel, the day it shipped), and a control integrated into the
fact it acts on is the "permanent home" its old note promised. The press feedback
line under the row speaks only during/after a press. Then the backups line and the
disk FAULT channel from the old msa2 card. The card greys on host-feed staleness, so the zone
being hidden never hides a dead feed — and hoststats' own `degraded` notes ("ci
stats stale (collector dead?)") surface as `feeds` rows under attention, which the
old wall never rendered at all.

The **attention section** holds a row per exception, each of which erases itself
when it clears: an outstanding `pin/<svc>` debt (ADR-0061 §1), a failed image
build (canceled runs and Renovate sessions excluded — a cancel is a human or
auto-cancel changing their mind, parse_gate's own judgment), ADR-0021 reboot debt
with its own clock, and the `feeds` rows above. Capped at three plus a count,
because a panel that prints eight problems has stopped being readable at three
metres. Faults light this section, not the zone — the walk's own faults (a red
gate, a quarantine) are red strips already.

### the agenda page (`agenda.html`)

The second full page: **the day**. One source, `/api/agenda`
(`hosts/msa2/agenda-stats.nix`, 5 min) — Google Calendar plus Todoist's due/overdue
list. The calendar carries appointments *and task work*, because Reclaim.ai time-blocks
every ClickUp task onto it; ADR-0044 is why it is ClickUp and not Todoist that feeds
Reclaim (Todoist has no start-date concept). Verified rather than assumed before any of
this was written: **Reclaim writes to the PRIMARY calendar as the user** — 63 events and
468 `reclaim` matches over a 7-day window, and `calendarList` holds no separate Reclaim
calendar — so the collector safely inherits `calendar-agenda.yaml`'s `calendars/primary`.

It adds a **fifth device**: the strip, a day laid out flat. Deliberately not a ring — a
ring closes at "fully booked", which is right, but the same ring at 0 % would have to
mean something too, and an empty day is the *good* case. Task counts are numerals for
exactly the same reason: all-tasks-done is 100 %.

The strip's window is **rolling and elastic**, and that is a correction the first live
render forced. A fixed calendar day is an empty tail by evening; a fixed 12 h rolling
window turned out to be *worse* — at 20:05 it was almost entirely night, with the first
real event (08:00) sitting just past the right edge. So the span is nominally 12 h,
stretched until it reaches the next few events, capped at 26 h, and the legend states
what it actually covers because a stretched axis claiming "the next 12 hours" would be
lying about its own scale.

All time reasoning lives in `agenda.js`, never in the collector, which ships epochs and
Todoist's `due` string verbatim: only the page knows Europe/Berlin, and the kiosk's own
browser zone is UTC. Two traps encoded there — an **all-day event is a banner, never a
block** (as a block a birthday reads as eight hours of busy and an empty day looks
committed), and **overdue is a day comparison for date-only tasks**, a moment comparison
for timed ones.

The kiosk's resting page is the home screen, so any other page **returns home after 60
minutes idle**. Gated on the wall alone — a desktop tab that yanks itself home would be
obnoxious — via `?wall=1` in wallpi's kiosk URL, stashed in `sessionStorage` so it
survives navigation between hub pages. The other half of that gate lives in
`TraceKotae/wallpi` (`modules/kiosk.nix`) and landed in its #8: the **browser** opens
`https://hub.manamesh.org/?wall=1` while the readiness gate keeps probing the bare URL,
so the marker never gates whether the kiosk starts. A desktop viewer never sets it and
is never affected.

Six devices for six kinds of data, so the eye can tell them apart at distance:
**dials** (capacity), **the spine** (discrete health — one tooth per Gatus check, gapped
where the group changes, a failure grows its tooth and names itself), **plain rows**
(rankings and inventory), **the strip** (a day laid out flat — `agenda.html` above),
**the bar** (elapsed against a deadline: the minute sweep — the shape whose full state
is *good*, which is exactly why it may never be drawn as a ring), and **the pipe**
(the bar's discrete sibling: a walk through fixed engraved stations, one cell per
stage, full = complete — a count like the hopper stays a numeral because a count is
not a phase). The wagon-and-locomotive rendering of the pipe retired 2026-08-11
(Daniel's call — it now draws as plain strips of cells), and a seventh device —
**the trace**, rate over time — left with the WAN graph the same day; the laws of
both stay in git.

The wall has no mouse, so labwc parks a pointer over the clock at every session start
and nothing moves it away again. `html.nocursor` hides it until a **real** mouse moves
(`pointerType === "mouse"` — touch must not count, or the first tap restores it for
good). That covers the browser surface, which on the kiosk is the whole screen; the
compositor-side counterpart — labwc `HideCursor` at session start, for the surfaces
this page does not own — landed in `TraceKotae/wallpi` #6 and is live.

Type scale follows three reading distances: the band at 3 m, the column legends at ~1 m,
the tables when you walk up and touch it. `site/fonts/` carries five IBM Plex subsets
(~86 KB, OFL — `fonts/LICENSE.txt`) because the wall Pi has no font past DejaVu and this
panel is the product; that is the one thing here that needs `font-src 'self'` in the pod
CSP — **without it `default-src 'none'` silently drops all five back to DejaVu**
(verified in both directions). Dark only, on purpose: no light variant to keep honest.

### previewing a change (`tools/preview.py`)

This page has now shipped visibly broken to the wall twice for the same reason — the
local preview did not behave like the pod (#767 decoded the sops secrets on the way in;
#769 sent no CSP, hiding that `style-src 'self'` **drops parsed inline `style="…"`
attributes**). So the harness is committed rather than rebuilt from memory each time,
and it lifts the CSP **out of `config/nginx.conf`** instead of copying it:

```sh
for r in host omada estate agenda; do
  curl -fsS https://hub.manamesh.org/api/$r -o /tmp/fx/$r.json; done
python3 app/hub/tools/preview.py --fixtures /tmp/fx --scenario train
nix build nixpkgs#chromium   # brave's background services stall headless screenshots
result/bin/chromium --headless --disable-gpu --no-sandbox --hide-scrollbars \
  --window-size=1920,1080 --virtual-time-budget=5000 --enable-logging=stderr \
  --log-level=0 --screenshot=shot.png http://127.0.0.1:8099/
```

`--scenario list` shows the rest (`idle` — no zone at all; `train` — double
occupancy, gate cells mid-check; `ci` — an image build's stage pipe with no walk;
`landed` — mid-soak; `lap` — the folded landed line; `waiting` — cargo queued on a
hidden zone, the shelf and ledger carrying it; `handmerge`, `stress`, `dark`;
`carryover` — flips the applied sha mid-session via the `_host2` fixture, because
session-clock behaviours only exist across polls): they mutate the fixtures in
memory so states that are rare on a healthy estate — a stopped train with a
hand-merge walking past it, a fresh verified landing, a quarantined sha, every
feed dead — can be looked at on demand. **The rule is verify the way production
runs it**: real API shapes, real CSP, real secret path. Grep the chromium log for
`Refused to` — a clean run prints nothing. The row budget above was measured this way
(`magick shot.png -crop 480x1080+110+0 +repage -fuzz 4% -format %@ info:` gives the
column's real bounding box), not estimated.

Regenerate the subsets (only if the glyph set changes):

```sh
nix shell nixpkgs#python3Packages.fonttools -c pyftsubset IBMPlexSans-Light.ttf \
  --output-file=w.ttf --layout-features='kern,liga,calt,tnum,zero,frac' --notdef-outline \
  --unicodes='U+0020-007E,U+00A0-00FF,U+0131,U+2013-2014,U+2018-201D,U+2022,U+2026,U+2039-203A,U+2190-2199,U+2212,U+2219,U+25CF,U+25B8,U+25C2,U+2713'
nix shell nixpkgs#woff2 -c woff2_compress w.ttf     # -> w.woff2
```
