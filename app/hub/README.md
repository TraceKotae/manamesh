# app/hub — hub.manamesh.org: the wall/desk dashboard (ADR-0062 context)

The estate's home screen, built for the wall-mounted touchscreen (`wallpi`) and equally
usable from any `acc_hub` browser: clock (Berlin — hosts run UTC, humans don't) + Gatus
estate rollup, the **workload card** (running now on top — pulsing, EMPTY when idle —
fed by the load-relevant queue below it; everything that renders can slow msa2, and an
unlisted timer self-surfaces amber rather than hide), msa2 vitals, estate storage truth
(msa2 root · nas tank pool · kopia backup pool, the latter cached across the box's
sleep), and the Omada network card. Hand-rolled static page in the ADR-0058 games
mold — vanilla JS, no build step, no upstream, no update lane (`site/` is the whole
UI). Job curation (labels + what counts as plumbing) lives in `site/app.js` on
purpose: tweaks ride the ETag
self-reload to the wall, never a host switch; the renderer already understands the
future `kestra_jobs` and `nixci` feeds, so those land collector-side only.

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
  `hosts/msa2/hoststats.nix`, schema `hoststats/v2`; it also relays the other boxes'
  storage truth: `nas_pool` read off the tank NFS mount that nas writes onto, and
  `kopia_box` polled from wt0:8731 with a cached fallback) and
  `/var/lib/omada-stats/latest.json` (2 min timer, `hosts/msa2/omada-stats.nix`,
  `docs/runbook-omada-stats.md`) and `/var/lib/agenda-stats/latest.json` (5 min timer,
  `hosts/msa2/agenda-stats.nix`, schema `agenda-stats/v1` — the agenda page's calendar +
  Todoist feed; it deliberately does NOT relay through hoststats the way kestra-stats
  does, because `/api/host` is a 10 s poll and a day's schedule has no business riding
  that cadence) — plus one nginx reverse-proxy of the Pi's Gatus
  statuses (`/api/estate`, the app/status precedent).
  The `/api/*` surface is an explicit four-route allowlist; auth is the mesh ACL
  (`acc_hub` = Daniel's seats + wallpi, posture-checked). Friends' surface stays
  games.manamesh.org — this one shows operator vitals.
- **Built for an always-on kiosk**: cards grey themselves when their source goes stale
  (each payload carries `collected_at`), an offline banner covers a dead pod/mesh hop,
  and the page self-reloads when index.html's ETag changes — a merged PR reaches the
  wall without anyone touching it.
- **Secrets**: `app/hub/secrets.yaml` — `hub_nb_setup_key` only (the sidecar's one-off
  enrollment key; spent after first use).
- Backup-exempt: fully git-reconstructible (config-only, no state).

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
| **ring = a fraction of capacity** | …and **a full ring is always bad**. WAN ↓/↑ against the speedtest ceiling, cpu, memory, thermal (30 → 85 °C), and the three disks. Nothing that is *good* at 100 % may be a ring — which is exactly why estate health is teeth. |
| **hue = severity** | ink → `--warn` ≥ 70 % → `--alarm` ≥ 90 % → full + red ≥ 100 % (disks shift to 80/92). Never hue for identity or decoration. |
| **motion = activity** | running jobs pulse; the minute bar sweeps. Nothing else moves, and `prefers-reduced-motion` stops it. |
| **the minute bar is quiet** | it is the one moving part and the page's proof it has not frozen, but it is background reassurance rather than a reading — it was Braun yellow for about an hour and read as an eyecatcher from the sofa, so `--live` now sits in the legend register. There is deliberately **no** decorative accent hue on this page; if a card wants emphasis it takes a severity colour or none. |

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
survives navigation between hub pages. ⚠️ **That gate needs a one-line change in the
`TraceKotae/wallpi` repo** (kiosk URL → `https://hub.manamesh.org/?wall=1`); until it
lands the pages behave normally and simply never auto-return.

Five devices for five kinds of data, so the eye can tell them apart at distance: **dials**
(capacity), **the spine** (discrete health — one tooth per Gatus check, gapped where the
group changes, a failure grows its tooth and names itself), **the trace** (rate over time,
each direction normalised to its own ceiling, drawn per-segment so a period of saturation
stays legible in the history), **plain rows** (rankings and inventory), and **the strip** (a day laid out flat — `agenda.html` above).

The wall has no mouse, so labwc parks a pointer over the clock at every session start
and nothing moves it away again. `html.nocursor` hides it until a **real** mouse moves
(`pointerType === "mouse"` — touch must not count, or the first tap restores it for
good). That covers the browser surface, which on the kiosk is the whole screen; the
compositor-side counterpart is labwc `HideCursor` at startup on wallpi, still open.

Type scale follows three reading distances: the band at 3 m, the column legends at ~1 m,
the tables when you walk up and touch it. `site/fonts/` carries five IBM Plex subsets
(~86 KB, OFL — `fonts/LICENSE.txt`) because the wall Pi has no font past DejaVu and this
panel is the product; that is the one thing here that needs `font-src 'self'` in the pod
CSP — **without it `default-src 'none'` silently drops all five back to DejaVu**
(verified in both directions). Dark only, on purpose: no light variant to keep honest.

Regenerate the subsets (only if the glyph set changes):

```sh
nix shell nixpkgs#python3Packages.fonttools -c pyftsubset IBMPlexSans-Light.ttf \
  --output-file=w.ttf --layout-features='kern,liga,calt,tnum,zero,frac' --notdef-outline \
  --unicodes='U+0020-007E,U+00A0-00FF,U+0131,U+2013-2014,U+2018-201D,U+2022,U+2026,U+2039-203A,U+2190-2199,U+2212,U+2219,U+25CF,U+25B8,U+25C2,U+2713'
nix shell nixpkgs#woff2 -c woff2_compress w.ttf     # -> w.woff2
```
