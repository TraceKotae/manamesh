# app/hub — hub.manamesh.org: the wall/desk dashboard (ADR-0062 context)

The estate's home screen, built for the wall-mounted touchscreen (`wallpi`) and equally
usable from any `acc_hub` browser.

⭐ **Two things never move; everything else is ordered under them** ([[hub-wall-layout]],
2026-08-22). The **band** (clock + nine rings: the line's down · up · lan · ping · jitter,
and msa2's cpu · memory · temp · storage) and the **spine** (one tooth per Gatus check,
gapped and named by group) are a FIXED instrument — one size, always the first two things
on the page. An earlier pass had the band contract when work appeared, which made the
panel's most-read element positionally dynamic: worse than the space it saved.

Both were tightened 2026-08-22: the nine rings now FILL the width the clock leaves them
(exact arithmetic on `--dialsize` in `app.css`, so changing a gap re-solves the row
instead of re-opening the 111px of dead air that read as a left-aligned mistake from the
sofa), the minute bar is back in the clock's corner rather than ruling the band's full
width, and the spine's verdict sits level with its teeth instead of on its group labels'
baseline. All three are cosmetic; none of them moves what the band MEANS.

Below them the page is a COLUMN read top-down, ordered by what the first look wants:

| # | section | what earns it |
| --- | --- | --- |
| 1 | **attention** | wrong, and nobody is on it. The row that earns the section is `feeds` — hoststats' own `degraded` notes: without it a dead collector empties the zone below and the board goes blind while looking calm. Storage faults land here too. |
| 2 | **in flight** | the press band (below), then one lane per running thing — pipelines as stations, everything else as a bar or a bare row. Absent when nothing runs. |
| 3 | **what stands** | the shelf: one chip per subsystem — estate · forge · **update everything** · backups · cleanup · pi builder · network. Healthy is ONE LINE; a subsystem in trouble grows in place and brings its detail with it. Directly under the zone at Daniel's ask, not at the foot: it is the resting-state twin of what is running. The update chip is also the estate's ONE CONTROL — see below. |
| 4 | **waiting on you** | in-flight where the ESTATE is not the bottleneck — Daniel is: open MRs. It held the press button and a red-press row until 2026-08-23; both moved to the shelf's update chip, because this pane HIDES when it is empty and an action that disappears is an action you cannot find. |
| 5 | **expected load** | not "upcoming timers" — upcoming COST: what will land on a box in the next hour and take something from it. |

**Zones 4 and 5 share one row** (2026-08-23): both hide themselves when empty, so flex
gives three states for nothing — gone when neither has content, one pane full-width when
only one does, 50/50 when both do. Rank survives as POSITION rather than stacking, waiting
on you at the left. The rule that falls out of it, and the reason the update control moved:
**nothing permanent may live in a pane that disappears.**

⭐ **update everything** is the shelf's one interactive chip, and the only control on the
page. Two-tap to fire (arm 5 s, then run), `tap:false` while a run is live because the
press band above is that run's narration, and it ages out loud: **yellow at 7 days, red at
14** since the last run, read from `/var/lib/manamesh-update/state.json`, which survives
deploys and reboots. Nothing pages on that ageing — days behind is the accepted state
(ADR-0073) — it is the wall saying how many. A red verdict shows here too, with the run's
own reason, and `.chip.bad` grows the tile in place the way any hurting subsystem does.
There is no colour affordance for tappability, because hue is severity on this panel: the
chip says `tap twice to run` in its note line instead.

The wall is a TOUCHSCREEN, so anything past the 1080 fold is one swipe away. **Nothing
folds, nothing sheds, nothing is counted-and-dropped.** That replaces a height budget
which measured `panel.scrollHeight > panel.clientHeight` — a comparison that can never
drop below equality once the shelf is pinned with `margin-top: auto`, so one sub-pixel
read as "over" forever and it silently shed four of five work lanes. Ordering is the
mechanism; capping was the bug.

The three framed pages share `.band`, `.panel`, `.now`, `.minute` and `.spine` with this
one, so **every home-only override in `app.css` is scoped `.home`** (index.html's body
carries it). New class names unique to the column carry no prefix.

Hand-rolled static page in the ADR-0058 games mold — vanilla JS, no build step, no update lane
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
  `kopia_box` polled from wt0:8731 with a cached fallback, plus the kestra and CI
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
  (running flows and the schedule) and `ci-stats`
  (`hosts/msa2/ci-stats.nix`, schema `ci-stats/v3` — the forge gate and the in-house
  GitLab pipelines, two instances: per-stage detail on every LIVE pipeline, the
  delivery row's main/deploy gap + red gate rows + gate median, and since v3 its
  `mrs` block — the open-MR count). One `read_api` project token per project; none ever reaches the pod.
  A third rider is `gc` (ADR-0079): estate-gc's per-host receipts — msa2's own
  state file, nas's and kopia's embedded in the hubstats blobs above — rendered
  as the ledger card's fixed cleanup rows (freed + age; held/overdue red; a host
  without a receipt reads "no run yet").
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
| the page half | `site/app.js` — pauses on `document.hidden`, and nothing else |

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
- **The wall has no idle state: it is on, or it is unplugged.** It used to have one, and
  the reason is worth keeping: wlopm powers the output down without setting
  `document.hidden`, so a blanked kiosk goes on asking, and `app.js` carried a quiet
  window (00:30–06:25 Berlin) to stop it. That window and wallpi's night blanking were
  both removed 2026-08-22 — the panel is a 24/7 live instrument and Daniel powers the box
  off when he wants it dark. An unpowered box asks for nothing, so the gate now reads the
  panel's real state instead of a clock duplicated across two repos. **If the box is left
  on overnight the estate collects all night** — a bill, not a fault, and nothing pages.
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

### how a reading MOVES — two clocks, and the line smoothing must not cross

The panel used to show *what changed*, never *that it changed*: a value was frozen for a
whole poll and then teleported. Two mechanisms fix that, and both are load-bearing.

**Two clocks.** The **data clock** is the pollers — 5 s host, 30 s omada, 60 s estate,
demand-gated (§demand), and the only thing that costs the estate anything. The **view
clock** is local, free and continuous: once a second `renderHost` re-runs against the
payload it already has, so everything derived from time (age chips, `13s of ~11s`, a
queued strip's elapsed) advances instead of sitting still and jumping. It fetches
nothing, so it creates no demand, and it is gated on the same `shouldPoll()` question —
when nobody is looking there is nothing to keep smooth. Settle clocks stay anchored at
POLL time: a tick render reads `forgeMem` and never saves it.

**Every list is keyed** (`syncList`). Create once, update in place, remove what is gone.
The strips always did this by hand because they had to — re-inserting a node kills its
running width transition. Everything else used `innerHTML`, which is the same bug in a
quieter form: a node that is REPLACED can only appear, never move, so no row could ever
transition. A key must be stable across polls and unique within its box; two rows sharing
one key silently collapse into one.

⭐ **Smoothing may not become lying.** Three rules:

| rule | why |
| --- | --- |
| **glide toward a REAL endpoint** | the ETA is a fact the payload supplies, so travelling toward it between polls is a prediction the data supports. Cap there and stop — extrapolating past the last supported value is the lie, which is why a norm-based CI cell stops at 95: past its median a job is *slower*, not nearly done. |
| **never walk backwards on noise** | progress that reverses a percent because two polls disagree is stutter, not information. Hold, and let truth catch up; only a real reset snaps. |
| **re-anchor from where the EYE last saw it** | hard-setting a bar to the payload's truth on every render is a snap-then-glide. Within `CATCHUP_MAX` (9 points) the bar stays where it is drawn and the transition is merely re-aimed, so it walks to the new value. A gap too large to be drift is a reshape — a changed denominator, a restarted job — and that one snaps honestly. This is also what makes re-rendering at 1 Hz safe at all. |

The **dial numeral travels with its own ring** over the same 0.9 s rather than arriving
first. Both endpoints are numbers the collector supplied and the middle is the needle in
transit — but severity classes still switch on the TRUE value immediately, so a threshold
crossing is never late.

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
`app.js` fails, which an injected one would not. Keep the copies in step — **FOUR files**
(`index` · `agenda` · `games` · `status`). This paragraph and `index.html`'s own comment
both said "three" until 2026-08-22, having never been updated when the agenda page was
built; a miscount here means a rail edit that silently misses a page.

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
| **live** | one full-width STRIP of stage cells per live pipeline — running or queued, every one of them — plus the LANDING strip. |
| **landed** | one engraved line — `landed HH:MM · <sha>` — for the 10-minute lap after a landing settles. |
| **hidden** | `display:none`. An idle, fresh estate has no strip at all. |

Since 2026-08-22 those strips are **lanes** in one list rather than a zone of their own:
a pipeline arrives as a lane whose track is its stations, a running timer or flow as a
lane with NO track (it has no numerator, and a bar pretending otherwise would be a lie),
and the landed lap as a quiet `done` lane. Every lane names its HOST first, because
"which box is busy" is half the question the wall is asked.

### the press band — the estate's largest workload

The update press takes the TOP of the in-flight zone while it runs, rather than sharing a
lane: it stops every service, backs everything up and reboots the machines one at a time,
and on the old panel it appeared as a short list of text lines in a corner. It has **two
tracks**, because the press is not one walk:

1. **The ladder** — 18 fixed, ordered stations (`0-preflight … 6-done`). Because they are
   fixed, *"what's next" is free*: it is the engraved cells ahead of the lit one, which
   is the whole argument for the pipe over a log — a log can only say where you have
   been. Nine of the eighteen are the OUTAGE, and those cells are drawn TALLER (the
   **profile**, above). Three states beyond done/next: **skipped** (hatched — a station
   that legitimately no-opped), **red** at its own station, and **interloper marks** —
   `deploy-poke-miss` and `ntfy-miss` are written straight into the run's `points` and
   are annotations on the walk, so they draw as a dot on the neighbouring cell rather
   than as a station of their own.
2. **The tail** — the four Pi targets from `pibuilder`'s own manifest. Their MRs merge at
   `4-siblings` and then each converges on its own clock behind an aarch64 build that
   takes ages, so **`6-done` is a lie about the estate**: the ladder finishes while the
   Pis are still chewing. Parallel, not sequential, so five small bars and never a pipe —
   a pipe would claim an order they do not have. (nixci belongs here and is absent: it
   converges on its own `:14/:15` timer and publishes no per-run state, so the row would
   have to be invented.)

**The verdict scales with the count, and can never wedge the teeth.** Naming every down
check was right for the two or three this estate usually loses and catastrophic at scale:
at 61/61 the names were 61 nowrap words in a `flex: 0 0 auto` span, so the teeth were
crushed into ~470px on top of their own labels and the text still ran off the right edge
of the screen (measured during Daniel's msa2 reboot rounds, 2026-08-23). Both halves are
fixed, and the structural one holds whatever the wording later becomes:

| down | the verdict reads |
| --- | --- |
| 0 | `61 checks · all green` |
| ≤ 4 | `3 down · nightly, forge-gate-manamesh, forge-gate-wallpi` — at three metres a red tooth is not identifiable, so few enough to name get named |
| one group | `5 down · all in deploy` — the count is already in "5 down" |
| many | `61 down · services 36 · hosts 7 · deploy 5 · +5 more` — the teeth and their reddened labels already say WHICH; what a human needs then is the shape, biggest corner first |

`.spineverdict` is shrinkable, wrapping and capped at a third of the row, so the teeth
keep two thirds no matter what any future wording does.

Two behaviours that both exist to stop the wall lying, and both are BOUNDED:

- **The red storm is explained, not hidden.** `5.2-stop-pods` stops 26 service units on
  purpose (pods plus lane-1 containers, ADR-0080's two dialects), so Gatus reddens on purpose — the run's own note calls it "a red storm
  (accepted)". While the run stands inside the down span the spine's verdict reads
  `N down · expected — the press is at <station>` and drops the alarm colour. Every red
  tooth still shows; only the summary is re-captioned, and only inside that span.
- **The blind window.** At `5.8-reboot` msa2 reboots — and the hub pod runs ON msa2, so
  the wall loses everything, not just one feed, at the biggest moment of the biggest job.
  The page latches `{station, since}` into `sessionStorage` *before* the fetches start
  failing, and only ever from an observed `5.8-reboot`. A failing poll then draws the
  ladder frozen with the elapsed running off the local clock. **Past `BLIND_BOUND_S` it
  escalates to the real dead-pod face with the number attached** — an expected absence
  that could swallow a genuine msa2 death would be strictly worse than saying nothing.
  That bound is a placeholder until a real run measures the window.

⭐ **Known debt:** the ladder is a COPY in `app.js`. It belongs to the run — the
`pibuilder` precedent, where the producer publishes its own manifest and the hub renders
it without re-judging — and the day a station is added to `update-press.py` this copy is
silently wrong. Per-station timestamps are missing for the same reason, which is why no
station can FILL and every lit one only pulses. Both are `docs/tasks/hub-press-optics.md`.

The rules, each one bought by a live sighting:

- **Every live pipeline is a strip.** The gate (serialized one job per stage —
  ci/forge-gate.yml, cheapest first by measured medians — so the cells ARE the
  gates: `sops-guard · needs-lint · tasks-lint · gatus-config · tofu-validate ·
  check · deploy`), MR checks, image builds. A pipeline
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
- **The LANDING is its own strip** — `gate ✓ · estate · soak` — the
  delivery tail of the sha the estate is swallowing. Pull and apply are
  sub-poll events on the poke lane (modules/deploy-poke.nix), so `estate` is a
  BINARY cell: lit when this box runs the sha, pulsing in the short gap, red on
  quarantine (`journalctl deploy-apply` in the note) — and a pull genuinely
  overdue (> 2 min behind the FF: a dead poke) warns in words with the 30-min
  fallback tick, never a crawl toward an invented denominator. The soak fills
  a flat 5 min (ADR-0069) from the session's settle clock — the first poll
  that saw the sha applied — then the zone folds to the landed line.
- **A finished pipeline holds a ~3-min DONE LAP** (ci-stats v4 `recent`,
  [[hub-ci-done-strips]] — "jobs sometimes land on the dash already 100%
  done"): same strip key as the live walk, so the watched cells complete IN
  PLACE — filled with the whispered `--ok-rest` green (the first green on any
  cell, and it must not outshout live work), note flipped to `✓ passed ·
  HH:MM`; a wall that never saw the walk draws one full green cell. A failed
  pipeline draws its red lap the same way. The producer already judged the
  page: canceled never ships, a red buried by a newer pipeline on its ref
  never ships (the rebase respawn guard), and the delivery gate ref
  never ships — the gate/red-gate strips own it.
- **Double occupancy is two strips.** The newer merge's gate strip above the
  older sha's landing strip — no wagon choreography, no monotone pass, and the
  identity question answers itself.
- **A red gate stays.** No live re-run → a red `gate` strip with the failing
  pipeline; a re-run's live cells replace
  it until they go green or join it.

The walk stays **sha-keyed** and the model PURE (`(payload, mem) → model`, one
sessionStorage record: the sha→first-seen settle clocks with their baseline
flag, plus the overdue-pull stamp).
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
median). Where the train row and its start button lived there is a static stub
line until the one-press update job replaces them (ADR-0073,
docs/tasks/update-one-press.md). Then the backups line and the
disk FAULT channel from the old msa2 card. The card greys on host-feed staleness, so the zone
being hidden never hides a dead feed — and hoststats' own `degraded` notes ("ci
stats stale (collector dead?)") surface as `feeds` rows under attention, which the
old wall never rendered at all.

The **attention section** holds a row per exception, each of which erases itself
when it clears: a failed image
build (canceled runs and hand-started sessions excluded — a cancel is a human or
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
stage, full = complete — a count stays a numeral because a count is
not a phase) — and its variant the **profile**, where the pipe's cells differ in HEIGHT
to carry a second fact about the walk itself: the press ladder draws its nine
service-down stations tall, so the run has a silhouette (flat, plateau, flat) and where
you stand on it answers "can I use anything right now" before a station name is legible.
Height, never hue: hue stays the alarm channel.
The wagon-and-locomotive rendering of the pipe retired 2026-08-11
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

### checking a change (`tools/check.py`)

`preview.py` serves the page and you LOOK at it. `check.py` drives the same server and
MEASURES it, because the two failures that reached the wall on 2026-08-23 were both
invisible to a screenshot of a healthy estate — geometry, not data:

```sh
python3 app/hub/tools/check.py --fixtures /tmp/fx           # every scenario
python3 app/hub/tools/check.py --fixtures /tmp/fx --scenario storm
```

It asserts what the head is FOR, at every scenario: the teeth keep two thirds of the
spine row, the verdict stays inside its plate and level with the greens, the spine stays
a strip rather than becoming a paragraph, the minute rule is clock-wide, the nine rings
share one row and fill it (dead air bounded — a changed gap that nobody re-solved shows
up here, not on the wall), the pane row's three states hold, and the update tile's
two-tap arms and fires **without dropping the tile's severity** — the regression that
made it shrink under the finger. Exit 0 or 1, with the measured numbers printed.

⭐ **Both halves of a guard need their own check.** The storm was fixed twice over — the
verdict's wording stopped listing 61 names, AND `.spineverdict` was bounded so no wording
can wedge the teeth. Removing the CSS guard alone changed nothing measurable, because the
wording keeps the text short; a suite watching only the teeth would have missed either
half regressing on its own. Hence the plate-height assertion beside the teeth one. Proven
by forcing both: wording-only → the plate becomes a 201px paragraph; wording + guard →
teeth at 0% of their row and the verdict extending 3462px past its plate, which is the
original failure, reproduced numerically.

⭐ **Two ways to read a rendered page, and they are not rivals.** `geom-check.py` and
`glide-probe.py` drive Chrome over **CDP**: arbitrary JS in a live page, CSP irrelevant,
and the only way to reach a property that needs one standing page sampled over time (the
glide). They cost a `websocket-client` dependency through a nix shell. `check.py` is the
dependency-free half: `--dump-dom` against a page the harness serves itself, with the
probe delivered as an external script beside an in-memory copy of `index.html` (the pod
sends `script-src 'self'`, so an inline one is dropped; nothing is written into `site/`).
It sweeps many scenarios and is the half aimed at CI, where every dependency is a cost on
nixci's serial slots. **`geom-check.py` asserts the page's outer frame; `check.py` asserts
the head's inner shape — run both.**

Running it in CI is queued and deliberately not done: [[hub-render-gate]] weighs a
headless chromium on nixci's serial slots against the class it would close.

### previewing a change (`tools/preview.py`)

This page has now shipped visibly broken to the wall twice for the same reason — the
local preview did not behave like the pod (#767 decoded the sops secrets on the way in;
#769 sent no CSP, hiding that `style-src 'self'` **drops parsed inline `style="…"`
attributes**). So the harness is committed rather than rebuilt from memory each time,
and it lifts the CSP **out of `config/nginx.conf`** instead of copying it:

```sh
for r in host omada estate agenda; do
  curl -fsS https://hub.manamesh.org/api/$r -o /tmp/fx/$r.json; done
python3 app/hub/tools/preview.py --fixtures /tmp/fx --scenario gate
nix build nixpkgs#chromium   # brave's background services stall headless screenshots
result/bin/chromium --headless --disable-gpu --no-sandbox --hide-scrollbars \
  --window-size=1920,1080 --virtual-time-budget=5000 --enable-logging=stderr \
  --log-level=0 --screenshot=shot.png http://127.0.0.1:8099/
```

Four scenarios exist to produce STATES THAT BREAK LAYOUT rather than states that look
interesting: `storm` (61/61 red — the shape a reboot round puts on the wall, and the one
that broke the spine on 2026-08-23; note `stress` reddens three probes and never came
near it), `stormgroup` (one group entirely down), `updatestale` / `updateoverdue` (the
update tile eight and fifteen days old, its yellow and red ageing). They are what
`check.py` below asserts against.

`--scenario list` shows the rest (`idle` — no zone at all; `gate` — gate cells
mid-check with a queued MR pipeline; `ci` — an image build's stage pipe with no
walk; `landed` — flips the applied sha mid-session via the `_host2` fixture so
the settle-clock soak appears, because session-clock behaviours only exist
across polls; `waiting` — the scheduled shelf's cadence classes; `stress`,
`dark`): they mutate the fixtures in
memory so states that are rare on a healthy estate — a red gate,
a quarantined sha, every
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
