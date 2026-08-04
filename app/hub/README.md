# app/hub — hub.manamesh.org: the wall/desk dashboard (ADR-0062 context)

The estate's home screen, built for the wall-mounted touchscreen (`wallpi`) and equally
usable from any `acc_hub` browser: clock (Berlin — hosts run UTC, humans don't) + Gatus
estate rollup, the **train strip** (a full-width drawer under the health rollup — closed, one
engraved ledger line: idle · queue depth · applied sha · next pull; open, the walk
DRAWN as a train spanning the wall: hopper count, five wagons as the stages
(merge → gate → pull → apply → soak) with their loads as the progress bars and a
locomotive under steam while anything moves — soak and hopper hold it open, a
landing holds it for its 30-minute lap), the **activity column** (queued CI ·
running now · attention debts · the next hour; since 2026-08-02 both CI systems
count as work too, and an unlisted timer self-surfaces amber rather than hide),
msa2 vitals, estate storage truth
(msa2 root · nas tank pool · kopia backup pool, the latter cached across the box's
sleep), and the Omada network card. Hand-rolled static page in the ADR-0058 games
mold — vanilla JS, no build step, no upstream, no update lane (`site/` is the whole
UI). Job curation (labels + what counts as plumbing) lives in `site/app.js` on
purpose: tweaks ride the ETag self-reload to the wall, never a host switch. That has
paid off twice — the Kestra feed and then the CI feed each landed **collector-side
only**, because the renderer had been written to their shape in advance.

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
  file-contract bind-mounted read-only — `/var/lib/hoststats/latest.json` (30 s timer,
  `hosts/msa2/hoststats.nix`, schema `hoststats/v3`; it also relays the other boxes'
  storage truth: `nas_pool` read off the tank NFS mount that nas writes onto, and
  `kopia_box` polled from wt0:8731 with a cached fallback, plus the two CI/train
  feeds behind the delivery card below) and
  `/var/lib/omada-stats/latest.json` (2 min timer, `hosts/msa2/omada-stats.nix`,
  `docs/runbook-omada-stats.md` — ⭐ that file carries **two clocks**: the WAN rate is
  SNMP against the gateway and keeps the 2 min beat, while the OC200 half is only
  refetched every `inventoryMaxAge` because a handshake to that little box costs ~60 ms.
  The card greys its client/talker/hardware rows on `inventory_at` and its dials on
  `collected_at`; one timestamp over both would have claimed the device rows were as
  fresh as the dials) and `/var/lib/agenda-stats/latest.json` (5 min timer,
  `hosts/msa2/agenda-stats.nix`, schema `agenda-stats/v1` — the agenda page's calendar +
  Todoist feed; it deliberately does NOT relay through hoststats the way kestra-stats
  does, because `/api/host` is a 10 s poll and a day's schedule has no business riding
  that cadence) — plus one nginx reverse-proxy of the Pi's Gatus
  statuses (`/api/estate`, the app/status precedent).
  Two feeds ride INSIDE hoststats rather than earning routes of their own, because
  they belong beside the running jobs at the same 10 s cadence: `kestra-stats`
  (running flows, the schedule, and the update train's KV state) and `ci-stats`
  (GitHub Actions + in-house GitLab pipelines, `hosts/msa2/ci-stats.nix`). The GitHub
  half deliberately gets **no new secret** — it reuses the train's PAT, whose scopes
  already include Actions RO, so there is one token to rotate rather than two; the
  GitLab half has its own `read_api` project token. Neither ever reaches the pod.
  The `/api/*` surface is an explicit four-route allowlist; auth is the mesh ACL
  (`acc_hub` = Daniel's seats + wallpi, posture-checked). Friends' surface stays
  games.manamesh.org — this one shows operator vitals.
- **Built for an always-on kiosk**: cards grey themselves when their source goes stale
  (each payload carries `collected_at`), an offline banner covers a dead pod/mesh hop,
  and the page self-reloads when the ETag of ANY file it is made of changes (`/`,
  `/app.js`, `/app.css`) — a merged PR reaches the wall without anyone touching it. It
  watched only index.html until 2026-08-03, which meant a script-only PR silently never
  arrived; #779 fixed the class.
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

### the train strip, and the activity column

Since [[hub-work-drawer]] (2026-08-04, the same day [[hub-pipe-card]] unified the
old workload/delivery pair) the work card is not a column but the estate's SECOND
horizontal rollup, full width under the spine: the spine says whether the estate is
well, the strip says what is moving. It is a **drawer**. Closed — the walk quiet, no
soak running, the train neither stopped nor draining, the hopper empty — it is
its own engraved legend plus one mono ledger line
(`idle · 0 queued · <sha> · pull HH:MM`), which deliberately keeps two contracts a
fully hidden card would break: staleness needs somewhere visible to grey, and the
resting facts have no other honest home. ⭐ The fold predicate does NOT trust KV
presence alone: the train drops `foreign`/`inflight` the moment its chase verifies,
long before the soak is over, and the drawer folding mid-soak read as "nothing going
on" from the sofa — fundamentally wrong (Daniel, 2026-08-04, the day it shipped). So
the renderer keeps a settle clock of its own: every change of the applied sha is
stamped in sessionStorage (survives the self-reload; ⭐ the first-seen sha is stamped
as a BASELINE that never becomes a clock — without that flag, poll two read poll
one's stamp as a change and every reboot invented a fresh soak, found by the
`waiting` preview scenario on 2026-08-04), the pipe renders
that soak filling against the honest denominator — the landed record's own class,
or the 13-minute default for a hand-merge — and the warm lap follows to 30 minutes. Open, the strip holds
ONLY the train since [[hub-train-strip]] — the day's third reshape, each from
watching the previous one on the wall — and it DRAWS the walk: "something is
landing — visibly". The wagons are HTML so they stretch the full strip and their
labels keep the legend register; the progress bars ride INSIDE them as their load;
bogie wheels sit on the chassis line, couplers link them, and the locomotive at the
head is inline SVG (the rail-icon rule — the Plex subsets carry no box-drawing, so
literal ASCII would tofu on the wall) that goes under steam, one step up the ink
ladder, while anything moves. Wagons obey the segment laws exactly: load is the
progress register, hue is severity only, the active wagon's load pulses. ⭐ **Every
load is a real fraction against an honest denominator** (Daniel 2026-08-04, after
watching the first day: "'Nice' visuals should not compromise function" — the
train-literal reshape had left active wagons at 100%): soak fills against the
class on the record (an inflight's `soak_min`; a hand-merge at the flow's own
foreign class, t1 = 13); gate against the measured flake-check median (ci-stats
`gate_typical_s`, soft 10 min until three greens exist); pull against the hosts'
own 5-min timer; apply against a soft ~4 min capped at 90 — that wagon never
claims done, only deploy-apply exiting does. And while cargo waits on an idle
estate the FEEDER refills: a `wait`-state merge wagon fills toward the next
merge-capable tick, quieter than an active load and pulseless, because a
countdown is not motion. The tick itself comes from `nextTrainRun()` — the
train's cadence mirrored DISPLAY-ONLY from update-train.yaml (anchors :05/:35,
the 5-min grid while `draining`, no merges hours 03–06 UTC; the ci-stats BOTS
mirror precedent), and the fact line says it in words: `next train HH:MM`,
shown exactly while mergeable PRs wait and the train isn't stopped. ⭐ The loads
GLIDE between polls: a bar that only moves when the data does reads as "not
moving but polling" (Daniel, the same review) — so every render re-anchors the
load to now's truth and, where the model names an endpoint, hands it to a CSS
width transition that arrives at the cap exactly when the clock does (the
minute bar's set → reflow → transition trick). Inline transitions bypass the
motion media query, so `prefers-reduced-motion` is honoured in JS. The
row-shaped lists moved to the **activity column**; a fresh landing holds the drawer
open for its 30-minute lap, and both cards ride `/api/host` and grey together.

The **activity column** is the first grid column again (three columns, 27/38/35):
running now · queued CI · attention · the next hour, top to bottom (what IS moving
leads; Daniel 2026-08-04) on one measured budget — running capped at six, attention at three plus a count, and under pressure
the schedule yields first, then the queue, everything counted (`+N more`). An open
strip still buys from the grid (`work-open`): one containers row and the trace's
minimum height, measured at 1080p so nothing ever clips silently off the wall's
bottom edge.

The **activity column** is *what the estate is doing*. Since 2026-08-02 that includes
CI, because both systems that gate a change reaching the estate were invisible here:
GitHub Actions runs (`hosts/msa2/ci-stats.nix`, relayed through hoststats) and the
in-house GitLab pipelines that rebuild custom images. **Queued CI is its own shelf,
and ALL of it renders** (Daniel 2026-08-04; it used to ride the running list disguised
by a small tag): nixci is one serial runner, so queue depth is the honest bottleneck
signal — each queued row carries its wait in minutes and a hollow, motionless dot, the
pulse's empty sibling, because motion means running and waiting is not activity.
GitLab reports the JOB name where it has one, because `build-whisper` says which
service is rebuilding and a pipeline number does not. A running GitLab job also carries **how far through it is against its own
recent norm** — `build-whisper · 4m of ~11m` — because "something is building" and
"should I wait for it" are different questions. The norm is that job name's median
recent duration; a job that has never yet succeeded shows the elapsed time alone
rather than an invented estimate. The one CI run that does NOT earn a row is the
main-branch flake-check: that run IS the pipe's gate station, and one fact draws one
instrument.

⭐ **Every row on that card names a piece of work.** Until 2026-08-03 container CPU
also earned rows — any container over ≥50% of a core — which is how `gitlab · 100% cpu`
came to sit on the wall as a workload. Two things were wrong with it. It was the wrong
*kind* of fact (Daniel: "100% is a measurement and not the workload that caused it"):
a percentage names load, never the job that produced it, and the reader is left to
guess. And it was duplication by construction — ≥50% is the *exact* threshold the
containers card uses to colour a row hot — so the row repeated what that card already
said one column over, while spending the shared column budget the queue draws from.
Load pressure is the containers card's question; this card answers *what is running*.
The on-demand lanes that rule stood in for (whisper, kokoro) are owed probes that name
the work — deferred by decision, tracked in `docs/tasks/hub-lane-probes.md`.

⭐⭐ That card polls every 60 s and costs almost nothing, because **every CI read is
conditional**. Measured against the live APIs on 2026-08-02: a GitHub request with
`If-None-Match` that returns **304 does not decrement `x-ratelimit-remaining`**
(4754 → 4754 across three endpoints), and GitLab honours the same header. A quiet
minute is six 304s; the moment a run changes state the payload changes, so the ETag
changes and the card sees it immediately. The alternative — polling less often — would
have traded away the only thing this card is for. GitLab's running-jobs call is also
**skipped entirely while no pipeline is live**, since there cannot be running jobs
without one; it was being asked 1,440 times a day to be told "none". The snapshot's
`timing` block reports `requests`/`fetched`/`not_modified` so the claim is checkable
rather than trusted.

The **pipe** is *where a change is*. Five stations engraved in the markup the
way a dial's scale is — `merge · gate · pull · apply · soak` — and the payload only
lights them: done, active (pulsing, one step up the ink ladder — a register, never a
hue), or red. The walk is the same for every change, so who merged is an ATTRIBUTE
on the change line, never a different rendering: the old "your merge — chasing it"
state is now `<sha> · hand-merged` at whatever station the walk has reached. Two
properties the old three-row card could not express:

| property | what it looks like |
| --- | --- |
| a stopped train hides nothing | `merge` goes red (`train stopped · clear the KV flag`) while a hand-merge keeps walking the stations to its right — both facts at once. The stop flag does not fail the flow (its Gatus heartbeat keeps pushing green), so this panel remains the first place a stopped train is visible. |
| double occupancy is honest | an inflight PR soaking while the next commit waits at the gate = two stations lit — and the carts BETWEEN them empty, because pull/apply belong to the newest merge now and it has not reached them (they used to stay full from the old walk; Daniel 2026-08-04). The note prefers the inflight PR's soak clock; among red stations the FURTHEST-ALONG speaks — a quarantine is more concrete damage than a stopped feeder, and the red labels name the rest. |

Station truth rides `/api/host` end to end: `gate` is `unverified` plus main-branch
runs (ANY red main run reddens it); `pull`/`apply` are deploy-pull's own state files
plus the next pull tick off `manamesh-deploy-pull.timer` (that timer still renders
nowhere in the queue — every five minutes forever is the definition of plumbing —
but "when does my merge reach the hosts" is answered here); a quarantined sha IS the
apply station gone red, its old exception row deleted — one fact, one instrument.
`soak` is the train's clock (ADR-0049/0066): an inflight PR fills the segment
against the class stated on its inflight record; a hand-merge fills against the
flow's OWN foreign class (update-train.yaml soaks foreign landings at t1 = 13 min,
so that denominator is the train's, not invented) — starting from the LATER of
the KV stamp and the settle clock, because `foreign.at` is the previous landing's
until the next tick rewrites it and a new arrival must not read 15/13 (Daniel
2026-08-04). The walk is computed from CI + deploy state
alone, so the pipe sees a hand-merge even before the train's next tick names it.
For ~30 min after a landing the pipe stays full and names it — `landed HH:MM ·
#798 …`, read from `train.landed`, payload that previously rendered nowhere — then
rests to the engraved scale. A full pipe is a landing *verified*: bar family, the
one shape whose full state is good, and exactly why this device may never be a ring.
⭐ Above every per-cart rule sits ONE systemic pass (Daniel 2026-08-04: "all
earlier carts must be finished, all higher carts must be empty"): left of the
lead active cart everything is done, right of it everything rests — `bad`
always stays, and an `on` soak may ride behind the lead (the double-occupancy
second walker). So the warm full bar yields the moment the feeder boards the
next run, instead of reading "complete" around a part-filled merge. And the landing
REPLAYS at readable speed off the settle clock — pull moved bytes and apply
finished in seconds, both read as teleports — a ladder: pull completes in view
for 10 s, apply carries ~30 s while a quarantine would still surface and win,
then soak takes the strip. A poll that watched the real deploy_apply unit
skips the pull beat, so the walk never steps backward.

The **hopper** at the pipe's entry is the train's queue depth — a numeral, never a
sixth segment (the agenda tallies' law: a count is not a phase, and 0 waiting is the
good case). It reads `prs.queue` — the label half of update-train.yaml's
`eligible()`: `pin/*`, t0, plain t1, `update/t2` an absolute veto; shipped by
[[hub-ci-queue-field]] (2026-08-04), with `prs.bot` still the renderer's fallback
for an old payload. Two stated edges:
t1-manual counts as NOT mergeable (its gate is live games-state, not a label), and
a red-checked PR still counts — the hopper answers "what is the train fed", never
"what merges this tick". It keeps counting while the train is stopped, which is
precisely when the number matters. Since [[hub-train-clock]] the cargo is also
NAMED: ci-stats ships `queue_prs` (n/title/lane in `eligible()`'s own rank order,
capped at three), and the activity column's scheduled shelf lists them — the first
row at the next merge-capable tick's real time, the rest as `then`, because one
run takes one PR and their times are the train's to decide, never this card's to
invent. While a landing soaks, that time is floored past the soak's end: a tick
during a soak is a tick the train skips, and the tick that verifies the landing
is the first that can merge the next PR (same-tick chase → merge). A stopped train schedules nothing — the rows vanish and the red feeder
says why — and past the cap a `train: +N more` row keeps the count honest.

The **attention section** holds a row per exception, each of which erases itself
when it clears: an outstanding `pin/<svc>` debt (ADR-0061 §1 — the repo says one
image while the pod runs another, and nothing else on this panel says so), a failed
image build, and ADR-0021 reboot debt with its own clock. Capped at three plus a
count, because a panel that prints eight problems has stopped being readable at
three metres. Faults light this section, not the strip — the walk's own faults
(a red gate, a quarantine) are red wagons already.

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

Seven devices for seven kinds of data, so the eye can tell them apart at distance:
**dials** (capacity), **the spine** (discrete health — one tooth per Gatus check, gapped
where the group changes, a failure grows its tooth and names itself), **the trace** (rate
over time, each direction normalised to its own ceiling, drawn per-segment so a period of
saturation stays legible in the history), **plain rows** (rankings and inventory), **the
strip** (a day laid out flat — `agenda.html` above), **the bar** (elapsed against a
deadline: the minute sweep — the shape whose full state is *good*, which is exactly why
it may never be drawn as a ring), and **the pipe** (the bar's discrete sibling: a
change's walk through fixed engraved stations, full = verified, its hopper count a
numeral because a count is not a phase — drawn, since the train strip, as the
literal train it always was: wagons for stages, loads for progress, a locomotive
under steam).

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

`--scenario list` shows the rest (`idle`, `stress`, `dark`, `handmerge`, `landed`,
`waiting`, `carryover` — that last one flips the applied sha mid-session via the
`_host2` fixture, because session-clock behaviours only exist across polls): they
mutate the fixtures in memory so states that are rare on a healthy estate — a stopped
train with a hand-merge walking past it, a fresh verified landing, a quarantined sha,
every feed dead — can be looked at on demand. **The rule is verify the way production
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
