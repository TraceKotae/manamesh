# app/hub — hub.manamesh.org: the wall/desk dashboard (ADR-0062 context)

The estate's home screen, built for the wall-mounted touchscreen (`wallbee`'s since 2026-11-11, `wallpi`'s before) and equally
usable from any `acc_hub` browser.

**Shape: a lane-1 nspawn NixOS container** (`container.nix` — ADR-0080,
[[service-shape-migrate-hub]], 2026-08-30; the pod's `compose.yaml`/`config/` retired with
it). nginx, the NetBird client and resolved in one netns — same peer `hub`, same mesh IP,
no image, no sidecar. The page is served straight from the store; nixpkgs' nginx is the
STABLE branch (1.30.x at the 2026-08-29 pin) where the pod's vendor `alpine` tag was
mainline (1.31.x) — a branch change, not a downgrade, and from here the version moves with
every press. `checks.hub-invariants` pins the shape.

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
| 2 | **in flight** | the press band (below), then one lane per running thing — pipelines as stations, everything else as a bar or a bare row — and each finished one, green or red, for three minutes after it ended. The header counts the two apart (`2 running · 1 done`). Absent when nothing runs or has just finished. |
| 3 | **gpu vram** | the R9700's memory as one bar, segmented by HOLDER, with a dim remainder for the used VRAM no process accounts for; the names sit under the bar. Beside the bar, the card's **temperature and load** while something holds it (Daniel, 2026-09-13), graded against the card's own critical limit — load never is; under the names, the **jobs waiting** for the card, oldest first ([[gpu-work-on-the-wall]]). Its own area directly under `in flight` and above the shelf (Daniel, 2026-09-06). **ABSENT MEANS ASLEEP** — the card sleeps ~97 % of the time and that is the wanted state, so an empty area is the green signal. `unread` is NOT absent: it draws a line, because a dead collector must not look like a quiet card. The reading can never wake the card (ADR-0083 §5, and the `gpu` block above). While imagegen holds or waits for the card, the area's one control sits under the names — **end imagegen**, two taps to end its session outright ([[imagegen-wall-release]]); `check.py --scenario imagegen` fires both taps. |
| 4 | **what stands** | the shelf: one chip per subsystem — estate · forge · **update everything** · backups · cleanup · network. Healthy is ONE LINE; a subsystem in trouble grows in place and brings its detail with it. Directly under the zone at Daniel's ask, not at the foot: it is the resting-state twin of what is running. The update chip is also the estate's ONE standing CONTROL — see below. |
| 5 | **waiting on you** | in-flight where the ESTATE is not the bottleneck — Daniel is: open MRs. It held the press button and a red-press row until 2026-08-23; both moved to the shelf's update chip, because this pane HIDES when it is empty and an action that disappears is an action you cannot find. |
| 6 | **expected load** | not "upcoming timers" — upcoming COST: what will land on a box in the next hour and take something from it. What counts is measured, not listed (below). |

**Zones 5 and 6 share one row** (2026-08-23): both hide themselves when empty, so flex
gives three states for nothing — gone when neither has content, one pane full-width when
only one does, 50/50 when both do. Rank survives as POSITION rather than stacking, waiting
on you at the left. The rule that falls out of it, and the reason the update control moved:
**nothing permanent may live in a pane that disappears.**

⭐ **Expected load shows load, not noise** ([[expected-load-shows-load]]; Daniel, 2026-10-06:
*"make the expected load show load and not noise"*). Until then a timer the page's map did
not know was announced by NAME, and a kestra flow by its schedule — so on that day the pane
held, around the clock, four reconcilers and an hourly sync whose last runs had taken under
1 s, under 1 s, 1 s, 6 s and 35 s. Now one bar decides, and it is the same bar in all three
places a row can show — announced here, drawn while it runs, held three minutes after it ends:

- **declared load always counts**: the rows the map names `major` (estate cleanup, SSD trim,
  the speed test) and the backups. They pause a service or saturate the line however long
  they take;
- **anything else counts when its own last run took a minute or longer** (`LOAD_MIN_S`).
  The length is `took_s` on the timer's row — hoststats reads it from systemd's record of
  that run, see *a timer's run ends* below. While it runs, a unit nobody declared appears
  once that run is a minute old, so an unknown unit still shows itself, by what it does
  and not by what it is called;
- **a length nobody has read is not a minute**: a unit that has not run since boot, one
  whose last start was skipped, a timer naming a unit systemd does not know, and any feed
  older than `hoststats/v7` announce nothing;
- **known plumbing stays out however long it runs**: a map entry with no label, and a name
  ending in `-stats`, `-reporter`, `-verify`, `-watch` or `-probe`. Their failures are the
  spine's to say;
- **kestra's schedule is announced nowhere, and is not on the feed** (Daniel, 2026-10-06,
  on the agent's proposal). A cadence is not a cost, and what a flow's last run took does
  not say what its next will: of 651 hourly syncs in thirty days seven took a minute or
  longer, and each of the seven was followed by a short one. A flow shows itself by running
  long, and holds its three minutes after — *a kestra flow ends*, below.

On that day's records the bar keeps exactly what the map already called major — 66 s to
11 min — and the forge's backup; the longest thing it leaves out is a collector at 31 s.
`check.py --scenario load` gates it, from hoststats' own parsers.

⭐ **update everything** is the shelf's one interactive chip, and the only control the page
always offers (the gpu area's *end imagegen* appears only while imagegen holds the card). One
tap opens the press's menu, where two taps on a row start a part of the press («the press's
menu», below); until 2026-11-15 two taps on the chip itself started the old press.

**Between the parts the chip says where the press stands** (Daniel, 2026-11-15,
[[pi-consolidation]] #36; ADR-0102's amendment of that day). Every word of it is the press's
entry on the host feed, `press`, which the press's parts write
([`hosts/msa2/press/`](../../hosts/msa2/press/README.md), «The entry on the hub's feed»,
«Where the press stands») — the page judges none of it, as with the menu:

| The entry says | The chip reads | Its note | Hue |
|---|---|---|---|
| an update is prepared | what it moves — `12 moves`, `1 move`, `nothing to move` — and how long ago the estate last went live; `prepared` alone for an update from before runs counted | `tap for the menu` | none |
| an update is prepared that a hand holds whole | `held by hand`, and how long ago the estate last went live | `tap for the menu` | none |
| what is prepared is what is live | `up to date` | `tap for the menu` | none |
| nothing is prepared | `none prepared` | `tap for the menu` | none |
| a part is in flight | `part 1 · kopia` — the part, and its headline or the station it stands at | `tap for the menu` | none |
| an update is staged | `staged`, and since when | `tap for the menu · main closed` | warn |
| the press is held | `held · kopia`, and since when | the reason, and the command that lifts the hold on msa2 — two lines | bad: the tile grows in place |
| the entry is missing, or says it could not read what it is made from | `not read` | `tap for the menu` | warn |

- **What a prepared update moves is one count, the press's own** (Daniel, 2026-11-16,
  [[pi-consolidation]] #34; ADR-0102's amendment of that day): `stands.prepared.moves`, every
  flake input and every pin together, each once however many repos carry it. The tile says it
  as a person would — `12 moves`, `1 move`, `nothing to move` — and the menu's line under its
  title adds the pins a rule held where they stand: `the update prepared today 07:45 · 12
  moves, 2 held`. Which ones, and why a pin is held, is the run's record on msa2
  ([`hosts/msa2/press/`](../../hosts/msa2/press/README.md), «What moves: the pins»). An entry
  that carries no count — an update prepared before runs counted — is said as `prepared`:
  never as a number, and never as nothing. `check.py`'s scenes `chiprest`, `chipone`,
  `chipnothing` and `chipuncounted` hold the four, and `pressmenu` the menu's line.
- **An update a hand holds is not a morning with nothing new** (Daniel, 2026-11-21,
  [[pi-consolidation]] #44; ADR-0102's amendment of that day). A line of the press's roster
  can hold the whole update back, with its reason: part 1 then prepares one that moves
  nothing while everything waits behind it, and the entry carries the hand's reason as
  `stands.prepared.by_hand`. The tile then reads `held by hand` where it would read `nothing
  to move`, and the menu's line `the update prepared today 07:45 · moves nothing, held by
  hand` — in no hue, since a hold is a decision; the tile's age turns it yellow as it does
  for any reason. The reason itself is the roster's and the run's record's
  ([`hosts/msa2/press/`](../../hosts/msa2/press/README.md), «What a hand holds back»).
  GitLab held by a hand is no word of its own here: it is one of the held pins the menu
  counts. `check.py`'s scenes `chipbyhand` and `pressmenubyhand` hold the two readings.
- **It ages out loud** (Daniel, 2026-08-23): once the estate has not gone live on an update
  for **7 days the age becomes the reading, in yellow** — `8d`, with what is prepared stepped
  down into the note — and after **14 it is red**. The red waits until the rebuilt press has
  taken an update live once, which the entry says by naming the run that went live
  (`stands.live.run`): until then no press can run, by his own rule, and a red tile would
  alarm at a decision (2026-11-15). The seven and the fourteen are the one rule here that is
  the page's own. Nothing pages on the ageing — not because being behind is wanted (the goal
  is that everything autoupdates, ADR-0075's 2026-08-29 amendment) but because it is a slow
  maintenance signal, not an incident: the wall says how many.
- **Not read is never "fine".** A feed with no entry, or an entry that says it could not
  read a status or where the press stands, reads `not read` in the warn hue; one tap still
  opens the menu, which says why.
- **It is a control in every state**, a part in flight included: the menu is where a part is
  started, and it also says what is prepared and when. There is no colour affordance for
  tappability, because hue is severity on this panel; the chip says `tap for the menu` in
  its note line instead — **first** in that line, ahead of whatever else it says. A
  neighbour that turns red grows to three tiles' width and squeezes this one from 289 px to
  219 (measured 2026-11-15), and what an ellipsis eats is a line's end.
- Until 2026-11-15 it read the old press's record, `update_press`: a run's verdict and its
  age. That press's units went that day, its record had stopped moving at 2026-11-09, and
  hoststats relays it no more (`hoststats/v10`).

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
(`site/` is the whole UI). Job curation (labels, what counts as plumbing, and the bar for
load) lives in `site/app.js` on purpose: tweaks ride the ETag self-reload to the wall, never
a host switch. That has paid off twice — the Kestra feed and then the CI feed each landed
**collector-side only**, because the renderer had been written to their shape in
advance.

- **No app process, and three capabilities — not credentials (ADR-0067).** The panel stopped
  being read-only when the agenda page gained a *close this task* button; the shelf's update
  chip added the second verb. What the container holds is a bearer opening exactly ONE verb
  on `agenda-control` (msa2 wt0:8721, the games-control shape) and a second opening ONE verb
  on `update-control` (wt0:8722): start a part of the press, which the part itself may
  refuse («the press's menu»); the Todoist token and the Kestra password never
  leave the host, so nothing this container holds can be replayed against a third party.
  nginx injects each bearer server-side — since the lane-1 move as a sops template rendered
  INSIDE the container, owned by nginx's user and `include`d by its route (the games
  mechanism, twice), so the browser never sees a token and neither does any store path.
  The agenda daemon closes the task in Todoist and then rings
  `taskmesh-sync` after a minute of quiet — writing to a **spoke**, never the taskmesh hub
  repo, because ADR-0044 says humans edit in the spokes and the hub-file editing ladder is
  deliberately unbuilt. Ordering is the safety property: the close is durable in Todoist
  *before* the bell rings, so a failed or cancelled ring costs latency, never the tap.
  A dead daemon would otherwise be an invisible failure (the staleness marker covers only
  the read feed), so Gatus probes both daemons' tokenless `/healthz` by name.
  **The third verb has no bearer at all** ([[imagegen-wall-release]], ADR-0067's amendment of
  2026-09-27): the gpu area's *end imagegen* reaches `imagegen-control`
  (`hosts/msa2/imagegen-control.nix`) through a unix socket in `/run/imagegen-control`, mounted
  read-only into this container and nowhere else — the socket is the capability, so there is no
  token, no port and no mesh policy, and nothing on the mesh can reach the daemon. It ends the
  session outright, a running render included, and imagegen's page stays up for the next Start.
  Gatus cannot probe a local socket: a dead daemon is a failed unit, which reds `hosts_msa2`, and
  a failed tap says so on the button.
  **Every write route takes a POST only from this page's own origin** ([[hub-write-origin-guard]],
  2026-09-27), compared exactly: nginx adds what each daemon trusts, so a request that reaches a
  route IS a press, a close or an end — and until then any page on any site, open in a browser on
  one of Daniel's seats, could have sent one. A browser sends `Origin` on every POST, same-origin
  included, so another site, a sibling `*.manamesh.org` page and a missing Origin are all refused.
  Exact rather than a regex because gixy, which the config's build runs, refuses one that matches
  the empty origin. `checks.hub-invariants` finds the write routes by their POST-only guard and
  reds one without the origin guard, by name.
- **`gpu` (v6, ADR-0083 §5) — the discrete card, read so that reading it cannot wake it.**
  Three states, never two: `asleep` (the card is verifiably suspended), `loaded` (with
  `holders` — who holds how much VRAM, by container name) and `unread` (the collector could
  not look, which also lands in `degraded`). An empty bar that ALSO means "the collector
  died" is indistinguishable from a quiet card, which is why `unread` exists at all.
  The collector reads `power/runtime_status` first and touches nothing else until it says
  `active`; per-process VRAM comes from `/proc/<pid>/fdinfo`, which names its GPU by PCI
  address (`drm-pdev`) and never enters the driver at all. `awake_s` is CONTINUOUS awake time,
  carried across ticks — the kernel's cumulative `runtime_active_time` cannot answer "held for
  40 minutes".
  **`temp_c`, `temp_crit_c`, `busy_pct`** (since 2026-09-13): the edge temperature, its critical
  limit and the load — read **only while `holders` is non-empty**, null otherwise and null when
  the driver refuses. ⚠ That rule is the whole safety property, and the reason is narrower than
  this paragraph used to say: on the kernel msa2 runs (v6.18.49, read in `amdgpu_pm.c` and
  measured with the card suspended) `gpu_busy_percent` and the hwmon temperatures REFUSE a
  sleeping card (EBUSY) rather than wake it, and `mem_info_*` take no runtime-PM reference at all —
  but a read that succeeds re-arms the card's 5 s autosuspend, so a poll of an awake card nobody
  holds would keep it awake for as long as the wall is watched. **`queue`**: the card queue's
  live tickets in arrival order, `[{ticket, who, at}]` — the first has the card, the rest wait;
  null when no queue was handed to the collector (`MANAMESH_GPU_QUEUE_DIR`, rendered from
  `manamesh.gpu.dgpu.queueDir`) or it could not be read, never an empty list standing in for
  "unread". Liveness is the queue's own test: a ticket its owner still holds refuses a
  non-blocking lock.
- **Every data card is still read-only.** Each is a host
  file-contract bind-mounted read-only — `/var/lib/hoststats/latest.json` (~5 s timer,
  `hosts/msa2/hoststats.nix`, schema `hoststats/v11` — two lanes since v4: vitals every tick,
  the heavy disk/pool/backup probes on a 60 s in-script TTL stamped `heavy_at`; it also relays the other boxes'
  storage truth: `nas_pool` read off the tank NFS mount that nas writes onto, and
  `kopia_box` polled from wt0:8731 with a cached fallback, and `pis` — each Pi's own
  booted-vs-current facts polled from its wt0:8733, same live-or-cached shape
  ([[pi-kernel-lag-visibility]], ADR-0078). ⭐ Unlike `kopia_box`, a Pi that does not
  answer is **never** written into `degraded`: a Pi may be switched off by design (wallpi was,
  until it retired), and a dark box is not a fault — it holds its last facts with their age, and one that has
  never spoken is simply absent. A box on the tryboot module ([[pi-tryboot-fallback]])
  adds `committed_system` (what the firmware default boots), `commit_pending` and
  `booted_via_tryboot`; boxes without it relay those as null. Plus the kestra and CI
  feeds behind the delivery card below) and
  `/var/lib/omada-stats/latest.json` (2 min timer, `hosts/msa2/omada-stats.nix`,
  `docs/runbook-omada-stats.md` — ⭐ that file carries **two clocks**: the WAN rate is
  SNMP against the gateway and keeps the 2 min beat, while the OC200 half is only
  refetched every `inventoryMaxAge` because a handshake to that little box costs ~60 ms.
  The card greys its client/talker/hardware rows on `inventory_at` and the band's
  dials on `collected_at`; one timestamp over both would have claimed the device
  rows were as fresh as the dials. The snapshot's `degraded` list renders on the
  network shelf chip — amber, first entry — since 2026-08-31, when blank WAN dials
  went 12 h with the reason unrendered in the payload) and `/var/lib/agenda-stats/latest.json` (5 min timer,
  `hosts/msa2/agenda-stats.nix`, schema `agenda-stats/v2` — the agenda page's calendar +
  Todoist feed, since v2 with each project's open tasks; it deliberately does NOT relay through hoststats the way kestra-stats
  does, because `/api/host` is a 5 s poll and a day's schedule has no business riding
  that cadence) — plus one nginx reverse-proxy of the Pi's Gatus
  statuses (`/api/estate`, the app/status precedent).
  Two feeds ride INSIDE hoststats rather than earning routes of their own, because
  they belong beside the running jobs at the same 5 s cadence: `kestra-stats`
  (Kestra's runs past a minute, as contract lanes in `jobs`) and `ci-stats`
  (`hosts/msa2/ci-stats.nix`, schema `ci-stats/v5` — the forge gate and the in-house
  GitLab pipelines, two instances: per-stage detail on every LIVE pipeline, the
  delivery row's main/deploy gap + red gate rows + gate median, since v3 its
  `mrs` block — the open-MR count — since v4 `recent`, the finished pipelines the
  laps are drawn from, and since v5 the gate's own green among them; a snapshot is
  reused on a 304 only under its own schema, so a change of judgment bumps it). One `read_api` project token per project; none ever reaches the pod.
  A third rider is `gc` (ADR-0079): estate-gc's per-host receipts — msa2's own
  state file, nas's and kopia's embedded in the hubstats blobs above — rendered
  as the ledger card's fixed cleanup rows (freed + age; held/overdue red; a host
  without a receipt reads "no run yet").
  A fourth, `statuspage-stats`, rides straight into `jobs` — a vendor's own status page
  as in-flight lanes, read only while Gatus is red (the in-flight section below). A
  fifth, `bambu-stats`, does the same with the 3D printers' prints, which probepi reads
  from the printers themselves (the in-flight section below).
  The `/api/*` surface is an explicit twelve-route allowlist — five static JSON reads
  (the board page's chronicle is a second route on the board feed), one picture read —
  a print's camera still, `/api/still/<printer>-<epoch>.jpg`, out of bambu-stats' RAM
  directory bound read-only (the in-flight section below) — two camera reads, GET only:
  the list and one camera live, `/api/cams` and `/api/cams/<name>`, through bambu-cams'
  socket bound read-only (the cams page below) — the
  Gatus proxy, and the three POST-only writes above; auth is the mesh ACL
  (`acc_hub` = Daniel's seats + the wall's box, wallbee, posture-checked). Friends' surface stays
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
- **Secrets**: none is a third-party credential, and the two live bearers are
  **encrypted twice, for good**. `app/hub/secrets-container.yaml` (recipient: the
  container's own age identity, seeded by `hub-age-seed`) holds the copies nginx renders
  inside — `agenda_control_token` and `update_control_token`, each one `include`d config
  line. The HOST-side copies stay because the daemons verify with them: both live in
  `app/hub/secrets.yaml` (read by `agenda-control.nix` and `update-control.nix`;
  `secrets-update.yaml` was folded in at an attended sops session 2026-08-30) —
  a rotation edits the container envelope AND the host one. `hub_nb_setup_key` in
  secrets.yaml is the pod era's one-off enrollment key, spent (the identity was seeded);
  every token that could be replayed against a SaaS lives only on msa2.
- Backup-exempt: fully git-reconstructible (config-only, no state).

## §demand — the collectors run only while someone is looking

Every feed behind this panel used to be collected forever: msa2 vitals every 30 s, Kestra
and CI every minute, the OC200 every two, the calendar every five — all night, whether or
not a browser existed anywhere on the mesh.

⭐⭐ **The page's existing poll IS the demand signal.** No beacon, no extra endpoint, no
daemon. Each `/api/*` location appends one byte to its own file under `/srv/demand`, the
container's single writable mount, and the collector on msa2 reads that file's **mtime**.
Data leaves the host through a bind mount; demand arrives through one.

| piece | where |
| --- | --- |
| the byte | `container.nix` — `log_format demand ""` + a per-location `access_log` |
| the mount | `container.nix` — `/var/lib/hub-demand` at `/srv/demand` (the only RW bind) |
| the ownership | `hosts/msa2/hub-demand.nix` — dir + logs owned by the inner nginx uid (60), logs pre-created |
| the gate | `hosts/msa2/hub-demand.nix` + each collector's `ExecCondition` |
| the page half | `site/wall.js`'s `hubWall.mayAsk()`, the one question every page's polls and the cams page's streams ask — not while `document.hidden`, and not while the wall's screen is switched off («the wall's screen», below) |

Notes that are easy to get wrong, all of them silent when wrong:

- **The writer is uid 60, on both sides of the bind.** The pod's vendor nginx wrote these
  logs as root; the lane-1 nginx master runs as `nginx` (static uid 60) and a bind mount
  carries raw numbers, so `hub-demand.nix` owns the dir and pre-creates every declared
  feed's log for that uid — otherwise a root-created file (a `poke` on a fresh box) makes
  nginx fail its next start on `open() … failed (13: Permission denied)`. That failure is
  at least loud; the pod-era comment predicted the silent version.

- **`ExecCondition`, not `ExecStartPre`.** systemd records a failed condition as a clean
  SKIP, so a gated-off collector never appears in `systemctl --failed` and never pages
  the health publisher on msa2. A skip is any exit from 1 to 254, so the gate skips with 1
  and answers what it cannot answer — a bad feed name, an argument it refuses, a demand log
  it cannot read, a crash — with 255, the one exit that fails the unit: the collector is
  failed, `hosts_msa2` counts it, and the wall calls its payload stale rather than resting.
  Until 2026-12-04 those errors exited 2 or Python's 1 and rested the collector for good,
  nothing failed ([[hub-demand-error-reads-as-skip]]). A misspelt feed is no error to the
  gate — its log is not there, which reads as nobody asking — so msa2's build refuses a
  gate on a feed `hub-demand.nix` does not declare.
- **`OnUnitInactiveSec`, not `OnUnitActiveSec`.** A condition-skipped unit never enters
  `active`, so an `OnUnitActiveSec` timer would keep computing its next elapse from the
  last *real* run — a time already in the past — and re-fire in a tight loop.
- **`PathModified`, not `PathChanged`,** on the agenda's and the board's `.path` units.
  `PathChanged` waits for `IN_CLOSE_WRITE` and nginx never closes its log, so the unit
  would simply never fire and the page would look permanently stale with nothing
  reporting a fault.
- **Every fetch of those two pages starts their collector, and a start the gate turns
  away still counts.** systemd's default start limit, five in ten seconds, fails the
  collector at the sixth fetch and the path unit with it, which then watches nothing
  until the next switch: the page refreshes on its timer alone, with `hosts_msa2` red
  (fired in a lab, never seen live). Both collectors carry 60 starts a minute instead (`hub-demand.nix`,
  `collectorStartLimit`) — out of reach of a page's fetches, and still red within the
  minute for a page stuck fetching in a loop — and msa2's build refuses a collector on a
  demand log's path unit without it ([[hub-demand-start-limit]]).
- **Two routes may share one feed, and the board's do.** `/api/board` and
  `/api/board/closed` both `access_log` to `board.log`: one feed, one TTL, one
  collector. The alternative — a feed of its own for the chronicle — would let the
  collector be gated off at exactly the moment the reader follows a `[[wiki-link]]`
  into it, because nobody had polled *that* route in three minutes.
- **The board's gate also asks the checkout.** The board is a reading of one tree, so its
  gate names that tree's `.git/HEAD` as its source (`hub-demand due … --source`), which
  deploy-pull rewrites only when a landing arrives: a board read before the checkout last
  moved is out of date however young it is, and the next fetch reads it again, while the
  280 s minimum still spares the re-reads when nothing has moved. Demand comes first all
  the same — a landing nobody is looking at reads nothing — and a source the gate cannot
  read runs the collector, which names an unreadable checkout itself
  ([[board-fresh-on-open]]).
- ⚠ **A NEW feed collects once at the switch that introduces it, before any browser
  asks.** tmpfiles *creates* `<feed>.log`, and creating a file is a `PathModified`, so
  the path unit fires and the gate sees demand 0 s old. Measured on the board's first
  landing (2026-09-06 14:44:00 UTC): the collector ran before the first request reached
  the route. Harmless for a local read — 132 ms CPU, 177 ms wall — and it is why the
  page had data the instant the route existed. It would not be harmless for a feed that
  calls an external API: adding one fires a call on every host at the deploy that adds
  it. Only the first switch does this; afterwards tmpfiles finds the file present and
  changes nothing.
- **A dark wall asks for nothing, and the page learns that it is dark from its own box.**
  wlopm powers an output down without setting `document.hidden`, so a blanked kiosk goes
  on asking unless something tells the page. Until 2026-08-22 that was a quiet window in
  `app.js` (00:30–06:25 Berlin), two numbers hand-copied into wallpi's night blanking;
  both went when the wall became a panel that was on or unplugged. On wallbee, which runs
  through the night and is the wall since 2026-11-11, the page asks the box for its
  screen's real state («the wall's screen», below) — never a clock. Any other browser
  left open on this page overnight still **collects all night** — a bill, not a fault.
- **Machines are allowed to want things.** The speedtest quiet gate runs at 06:12 UTC
  with nobody awake; it `poke`s the Omada feed and starts the collector rather than
  reading a stale snapshot and silently concluding the line was quiet.
- **Gatus probes `/`, not `/api/*`,** so monitoring creates no phantom demand. Keep it
  that way — a probe pointed at an `/api` route would defeat all of this silently.
- **The host feed's demand reaches probepi.** `bambu-stats`, never gated itself, tells
  probepi while `/api/host` is wanted, and the printers' cameras are opened only then (the
  in-flight section, [[printer-stills-when-watched]]). So any reader of `/api/host` — a
  `curl` from a seat, a headless browser, `merge-watch.sh` — opens them as the wall does;
  a check that the cameras rest reads msa2 and probepi, never the feed.
- **A collector the gate is resting is idle, not dead** ([[hoststats-idle-collectors-read-dead]],
  2026-11-30). hoststats drops a sibling's stale file and names it in `degraded` — the
  `feeds` rows under attention — as `… stale (collector dead?)`, and after every dark spell
  the gated collectors' files are old by design: the first look named the kestra, CI,
  recording and status-page collectors dead until each had ticked once. So the name waits
  on systemd's own record of the collector's unit (`collector_resting` in `hoststats.py`):
  its last start turned away by the gate, or none yet since boot, with its timer still
  scheduled — or a run under way — is rest, and the file goes in silence; a run that failed,
  one that ended and left the file old, a timer stopped or gone, or records systemd could
  not give, are named. netlat is under the same rule, and named when it dies, where it had
  been silent about any stale sample. What the rule cannot see is a gate that turns them
  away while the wall IS looked at: that reads as rest, and shows instead as msa2's rings
  going grey — hoststats rides the same gate on the same feed, falls back to its two-minute
  floor, and the page greys a payload older than 30 s. One sign of the rest stays, accepted
  (Daniel, 2026-12-01: *"lets accept the yellow"*): the stale file is dropped whether its
  collector rests or not, so until ci-stats has run once the shelf's forge chip reads `no MR
  data` in warn — up to about a minute at the first look ([[forge-chip-warns-after-dark]]).
- `hub-demand` truncates a demand log in place past 64 kB, **restoring its mtime**: the
  clock and the file are the same object, and a naive truncate reads as a fresh request.
- **The gate never follows a link in a log's place.** The folder is the container's nginx's
  to write in, and seven collectors run the gate as root over the whole host, so it opens
  a log with `O_NOFOLLOW` and empties, stamps or makes it through that one descriptor;
  a link, a pipe or anything else that is not a file where a log belongs reads as no
  demand, is said at warning, and is touched not at all. Until 2026-12-03 the truncate,
  `poke` and the demand age all followed a link, so a break-in to that nginx could have
  had root empty any file on msa2 past 64 kB ([[hub-demand-root-follows-links]]).
- **The gate's routine answers are not in the journal** ([[hub-demand-gate-lines]]). Each
  answer has a level: one that follows from demand and the payload's age alone — wanted,
  not wanted, young enough, the floor — is info, and the collectors' units keep notice and
  up (estate-lib's `quiet-timers.nix`), so it leaves no line; a moved source, a source the
  gate cannot read and a missing demand log stay, at notice, and something that is not a
  file in a log's place, at warning. Until 2026-12-02 it wrote every
  answer, about 26,000 lines a day, msa2's largest writer by lines. So "why is this
  collector not running" is read from systemd and the gate, not the journal (Ops, below).

Ops:

```sh
hub-demand status                      # per feed, how long since anyone asked
hub-demand poke omada                  # want a feed on behalf of a machine
systemctl list-timers 'hub*' 'omada*'  # the gated cadences
systemctl status omada-stats           # "Result: exec-condition" = the gate turned its last start away;
                                       #   its line names the gate's feed and TTL: due omada --demand-ttl 120
                                       # "ExecCondition=… status=255" = the gate could not answer; its
                                       #   ERROR line, in the unit's journal, says why
hub-demand due omada --demand-ttl 120  # the gate's answer, in words, as the unit gets it
```

### the wall's screen — dark by a button, awake at a touch

The wall's box runs through the night, so the wall is switched off at the wall: a button at
the foot of the rail, *screen off*, on every page, and any touch to wake it (ADR-0062's
amendment of 2026-11-11). The button is the wall's alone — no other viewer sees it or can
switch the wall. All of it is `site/wall.js`, which every page loads before its own script.

- **The switch is on the wall's own box.** The page asks `http://127.0.0.1:8734/v1/screen`
  — `kiosk-screen`, a small program on the loopback of the machine the browser runs on
  (`architecture/wallbee`, README «The wall»). No route of this pod is involved, and neither
  is msa2 or the mesh: a light switch that needs the estate up would be a worse one. Every
  other write on this page goes through the pod to a daemon on msa2; this is the one that
  acts on the box the page is drawn on.
- **Every page asks, because the asking is the page's heartbeat.** `kiosk-screen` keeps when
  a page last asked, and wallbee reds `hosts_wallbee` when a lit screen goes 90 s unasked —
  that is how a dead browser on the wall is heard. Until 2026-11-13 only the home page asked,
  so the wall left on the board or the agenda paged Daniel as a page that had stopped, and
  had no button there ([[wall-page-silent-off-home]]). `wall.js` carries it now — the marker,
  the asking, the button and the cover, the hour's return home — and `check.py --static`
  (the gate's `hub-rail-in-step`) reds a page that does not load it before its own script,
  and a page script whose reload list (`WATCHED`) does not name it.
- **Only the wall asks.** Every line of it in `wall.js` is gated on the `?wall=1` marker, so
  no other browser is ever sent to its own loopback. The pod's `connect-src` admits that
  port, and the off button's beside it (`container.nix`); without the word the browser refuses
  the request before it leaves.
- **The box says what the screen is, and the page only repeats it.** Every three seconds the
  page reads the screen's power: `on` offers the button; `off` draws a black cover over the
  whole page and stops the estate's polls (`hubWall.mayAsk()`) — home's, the agenda's and
  the board's, and the cams page lets its cameras go — which is what rests msa2's
  collectors; no answer, or one the box could not read, is the wall as it was before it had
  a button — lit as far as the page knows, asking, no button. The panel's own power switch is
  not the button: neither the box nor the page can see it, so a panel switched off at the wall
  leaves the page asking all night. On 2026-11-30, after Daniel switched the panel off for the
  night, `kiosk-screen` still read `power: on` and the host feed was asked every few seconds
  until the button was tapped ([[hoststats-idle-collectors-read-dead]]'s Log).
- **Waking has two hands.** The box lights its screen by itself at any input, with no help
  from the page. The cover takes that same touch, so it presses nothing under it, and asks
  for the screen in the same moment — the page is back at once instead of at its next read.
- **A page that loads while the wall is dark stays quiet.** The estate's polls wait for the
  box's first answer, so a new build reaching a dark wall — `pollVersion` goes on while it
  is dark — reloads it into the cover without one request to `/api/*`.
- **`check.py` checks that every page loads it, and does not drive it.** The page's part
  was fired branch by branch on 2026-11-11 against a windowed Chromium under labwc with no
  display, the preview server and wallbee's built `kiosk-screen`: the button, twenty dark
  seconds with no `/api/*` request, a key and a touch on the cover waking it, a reload while
  dark, the program gone and back, and a tab without the marker asking nothing
  ([[wall-on-watchtower-box]]'s Log has the rig). When it moved into `wall.js` it was fired
  again on every page, headless, with wallbee's `kiosk-screen` itself under the preview's
  origin — the cams page letting its camera go in the dark and the hour's return home on a
  shortened clock among it ([[wall-page-silent-off-home]]'s Log).

### the press's menu — one tap, then two on a row

The rebuilt press is three parts that Daniel starts one at a time, on different days if he
likes (ADR-0102). So the shelf's update chip starts nothing itself any more: **one tap on it
opens a menu**, on every hub seat, with a row per part — *prepare*, *stage*, *go live* — and
**two taps on a row start that part**: the first arms the row for five seconds and says so,
the second asks. (Daniel, 2026-11-14 and 2026-11-15, [[pi-consolidation]] #35 and #36;
ADR-0102's amendments of those days.)

- **Every word on a row is the press's own.** The menu draws `press` on `/api/host`, the entry
  the press's parts write and hoststats relays whole
  ([`hosts/msa2/press/`](../../hosts/msa2/press/README.md), «The entry on the hub's feed»):
  whether the part would start now, its reason when it would not, what a start would act
  on, when it last ran and how that ended. The page holds no rule about when a part may
  run.
- **The second tap asks the part itself.** `POST /api/press/<1|2|3>/start` goes through the
  pod's nginx, which adds the bearer, to `update-control` on msa2
  ([`hosts/msa2/update-control.nix`](../../hosts/msa2/update-control.nix)). The daemon asks
  the part for its answer — the check the part's own start runs — and starts its unit, or
  hands back the part's reason. So the reason a row shows before a tap and the answer after
  it come from one check.

  | The hub answers | The row says | Hue |
  |---|---|---|
  | 202 | `started ✓` — the part takes it from here; within one poll the row reads `part 1 is running` | none |
  | 409, with the part's reason | `not now`, and the reason: a run began between the look and the tap | none — a part's own no is the page at rest |
  | anything else, or nothing | `not started` with what the daemon said, or `unreachable` | warn — the way to the press is at fault, not the estate |

- **A row that would not start takes no tap,** and neither does a row whose start is being
  asked. The entry decides that, not the button's own `disabled`.
- **An entry the feed does not carry is not "no press running".** The menu says it was not
  read and offers nothing to tap. When part 1's status could not be read, the line under
  the title says so with the reason; part 1's answer is the press's lock and still stands.
- **Its clocks:** a row stays armed five seconds; an answer stays on its row six; a menu
  nobody touches closes itself after thirty, as the off sheet's question does. It also
  closes on its *close* button, a tap beside the card, `Esc`, and when the wall's screen
  goes dark — a touch on a dark wall lands on its cover.
- **Part 2's row starts the part on the update it shows** (Daniel, 2026-11-15 and
  2026-11-21, [[pi-consolidation]] #16; ADR-0102's amendments of those days). The row says
  the part's own answer — `the update run 20261122T001500Z prepared` when it would start,
  else the part's reason — and the second tap posts `/api/press/2/start/<that run>`: the
  update the row showed when the first tap armed it, so a run of part 1 between the look and
  the tap cannot change what is staged; the part takes that update or refuses it. It would
  start only where the press's roster lets a run walk the part whole (`through = "stage"`,
  [`hosts/msa2/press/roster.nix`](../../hosts/msa2/press/roster.nix)); msa2's says `stage`
  since the press's first run (D3 of [[pi-consolidation]] #13); where a roster says otherwise, the row says `the roster stops
  part 2 at its gates, so the wall does not start it` — save while the newest prepared
  update is the one the estate last went live on, when the part's own refusal comes first,
  `the update run … prepared went live at … — part 1 prepares the next`, until part 1
  prepares the next ([[press-refuses-live-update]]). A run by hand on msa2 is held to the
  part's own refusals and not to the roster's word
  ([`hosts/msa2/press/`](../../hosts/msa2/press/README.md), «A run of part 2»). The
  band draws a run of part 2 at once — at `take`, then at `gates`, where it can stand for an
  hour while manamesh's gate runs, at `take` again when a `main` moved under it, then at
  the merge and at every box's stage — and holds it red for its three minutes when it ends
  any way but `staged`. While it runs, row 1 says `part 2 is running`. `check.py`'s scene
  `pressmenustage` taps row 2 twice and holds the start to the update the entry named.
- **Part 3's row says the part's own answer** (Daniel, 2026-11-23, [[pi-consolidation]] #53;
  ADR-0102's amendment of that day): its check — a part running, a hold, `main` closed with
  nothing staged — then `no update is staged — part 2 stages one`. While the part was built
  along its walk it said how far it was built and took no tap; since 2026-11-25 it is built
  whole ([[press-boxes-after-msa2]]) and the row takes a tap on an update every box has staged
  ([`hosts/msa2/press/`](../../hosts/msa2/press/README.md), «A run of part 3»). When it would start, its second tap posts
  `/api/press/3/start` with no update after it: part 3 takes the one that is staged.
  For as long as its merge request in manamesh's repo is open, the forge tile says `1 MR`
  and *waiting on you* counts it, though it is the press's to merge and no decision a
  hand owes (seen on the wall, 2026-11-17); both go back when the run closes it.
- **What the menu is not:** the display of a part while it runs, and of where the press
  stands between the parts. That is the band («the press band», below) and the chip
  («update everything», above).
- **`check.py` drives it** («checking a change», below): nine scenes, each fed an entry
  that the press's own `feed.py` composed from a state folder the scenario made, so a
  fixture cannot drift from what the press writes.

### the estate's off button — two taps and thirty seconds

The whole estate is shut down from the wall: a second button at the foot of the rail, *estate
off*, above the screen's, on every page and on the wall alone (ADR-0026's amendments of
2026-11-14, [[fleet-off-button]]). The page only asks: the wall's box starts the shutdown and
forgebee runs it. All of it is `site/wall.js`.

- **Three things stand between a touch and the estate going dark.** The button opens a
  question that says what will happen. A second tap, on *shut everything down*, starts a
  count of thirty seconds. Any touch during the count cancels it. Only when the count runs
  out does the page ask the box, once.
- **Every other way out starts nothing:** *cancel*, a touch beside the question, a question
  nobody answers for thirty seconds, a reload, and the wall going dark — a dark wall's
  touches land on the cover, so a count under it could not be cancelled, and it is closed.
- **The start is the wall's own box's.** The page asks `POST http://127.0.0.1:8735/v1/off` —
  `estate-off-button`, a small program on the loopback of the machine the browser runs on,
  beside `kiosk-screen` (`architecture/wallbee`, README «The estate's off button»). It logs
  into forgebee, whose run powers every box off in the order of
  [`control/estate-off/order.json`](../../control/estate-off/README.md), and it stops Gatus
  once forgebee has accepted. msa2 goes first, so this page is among the first things gone:
  the wall shows the hub unreachable until its own box goes down with the rest.
- **The page shows the box's answer in the box's words,** set as text and never as markup:
  *The estate is shutting down*, or *Nothing was started* with the reason and the way by
  hand, `sudo systemctl start estate-off` on forgebee. A box that does not answer within two
  minutes is said as that, and not as nothing started: whether the shutdown started is then
  not known at the wall.
- **The button is offered while the program answers.** The page reads it once a minute; with
  no answer, or while the wall is dark, there is no button. A desk never builds it and
  sends its own loopback nothing.
- **Two ports, two files.** `wall.js` names the two loopback ports and the pod's
  `connect-src` admits them (`container.nix`); `check.py --static` holds the two lists to
  each other, both ways.
- **`check.py` does not drive it; `tools/off-button-rig.py` does,** by hand: the wall's own
  Chromium, headless, with touch events, against the preview server under the pod's policy and
  wallbee's `estate-off-button` itself, whose login to forgebee is a stand-in that writes a
  line each time it runs — the witness that a start went out. Run it after a change to the
  button, to wallbee's program or to the pod's `connect-src` («checking a change», below;
  [[fleet-off-button]]'s Log has its first run).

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
| **motion = activity** | running jobs pulse, a running station orbits, the minute bar sweeps. Nothing else moves CONTINUOUSLY, and `prefers-reduced-motion` stops it. This is register 1 of three — one-shot motion for *change* is the next section, and it is governed separately. |
| **the minute bar is quiet** | it is the one moving part and the page's proof it has not frozen, but it is background reassurance rather than a reading — it was Braun yellow for about an hour and read as an eyecatcher from the sofa, so `--live` now sits in the legend register. There is deliberately **no** decorative accent hue on this page; if a card wants emphasis it takes a severity colour or none. |

### how the panel CHANGES — three registers, and the ceiling

`motion = activity` above governs the FIRST of three registers and nothing else. It is
about things that are continuously happening. What the page had no vocabulary for until
2026-08-23 was *change itself*, and its absence is what made a correct panel read as a
slideshow: Daniel, watching it, *"the biggest ick I get from the wall is the popping of
sections, or from one segment of a ci bar to the next."*

| register | what moves | the rule that keeps it honest |
| --- | --- | --- |
| **1 · state** | continuous — "this is happening now". The pulse, the orbit, the minute bar. | The original law, unchanged, and the budget does not grow. ⭐ Every loop must die with its data: a loop still running after the renderer threw is the 2026-08-12 freeze, where the glides kept a dead frame looking alive. |
| **2 · transition** | one-shot — "this just changed". A reading travelling, a severity crossfading, a station resolving. | **No animation without a cause.** It fires on a data delta and never on a timer, a hover, or the 1 Hz view clock — which re-renders everything sixty times a minute, so anything keyed on the render rather than on the change becomes a loop by accident. |
| **3 · arrival** | one-shot, structural — "this came into, or went out of, existence". A section folding open, a row leaving, a list re-ranking. | Enter existed before this; exit did not (`el.remove()`) and neither did reorder. That asymmetry was most of the popping. |

**The ceiling, and it is the line between this and decoration.**

- **Motion may never DELAY information.** Severity classes switch on the true value
  immediately and only the paint travels, so a red is never late.
- **Nothing outlives the poll that feeds it.** Every transition is interruptible and
  re-aimable, the way `setLoad`'s re-anchor already is. Lavish means *dense*, not *long*.
- **If the data did not move, nothing on screen moves.**
- **A still capture at a random moment must look exactly as calm as it did before any of
  this.** A gesture may be loud; what it LEAVES BEHIND may not be. If it shows up in a
  still, it has stopped being a transition.
- ⭐ **A gesture may spend hue, but only where the event is what that hue already means.**
  The palette does not grow — green, red, yellow, greys, and no new accent inside a
  gesture any more than in a resting frame. Green on a completion is legitimate:
  completion IS the green meaning. Red on a failure, yellow on a warning appearing, the
  same. What is forbidden is hue as *decoration* — a green flash because a lane arrived,
  a coloured sweep to make a fold feel expensive. Neutral events (arrivals, reorders,
  folds, re-ranks) stay in the grey register, and that is what keeps hue an alarm channel
  rather than a mood. Daniel, 2026-08-23: *"animations over the top, not the entire
  design."*

**Sections fold rather than `display:none`.** `display` is still the mechanism — no JS
call site changed and `.panerow`'s `:has()` still reads it — because `transition-behavior:
allow-discrete` holds the box for the duration of the movement and `@starting-style` gives
it something to arrive from. `interpolate-size: allow-keywords` is what lets `height: auto`
be an endpoint at all. This is **the one animation on the page that touches LAYOUT** and
the expensive kind on a Pi 5; it is affordable only because it is rare. Nothing on the 5 s
or 1 Hz path may join it.

**Rows arrive, move and leave, and all three live in `syncList`** — the one choke point
every list on the page goes through. A row that is gone collapses its own height instead
of vanishing, so the gap closes in the same movement, and its key is freed on the way out
so a returning row is not blocked by its own corpse. Survivors move by **FLIP**: measure
before, mutate, hand each moved node its inverse transform and release it. Transform only,
so a dozen rows re-ranking stays off the layout path.

⭐ **A dropped CSS rule is invisible by construction** — it looks exactly like the thing it
was replacing. Two of them shipped inside one afternoon: a malformed comment swallowed the
FLIP rule, and `transition: transform var(--settle) var(--out)` emits two timing functions
into one shorthand, which Chromium drops SILENTLY (measured on 151: it computes to
`all / 0s`, where `var(--settle)` alone gives `transform / 0.22s`). Neither changed the
page's appearance. **After any change to motion, read `transition-property` and
`animation-name` back out of a RENDERED page** — looking at it cannot find this.

### text TRAVERSES — a word rolls, a number counts

Every string on the panel used to change by assignment: the old one in one frame, the
new one in the next. 48 sites, and it was the largest single class of jump left after
the sections learned to fold. **`setText` is now the one door.** A number still counts
to its value through `tweenReading`; a word ROLLS — out upward, in from below — on
opacity and transform only, both composited.

- ⭐ **Animate on enter, then just update.** A value's arrival is an event and earns its
  roll; a value that keeps changing is a live readout and goes quiet. Daniel, watching
  the reel: a CI countdown rolling every second was the one thing on the swept page that
  read as *too much*.
- ⭐ **The ticker classification is MEASURED, not declared, and that is the load-bearing
  part.** The first draft carried a `roll: false` flag at each site judged to be a
  ticker — and it missed one, `.wnote`, which is exactly the element Daniel objected to.
  `setText` now asks the element how recently it last changed: under `ROLL_STABLE_MS` it
  swaps silently, otherwise it rolls. A hand-maintained list of tickers is a list
  somebody has to keep correct forever; asking the element cannot be forgotten and it
  classifies call sites that do not exist yet. The threshold sits between the page's two
  clocks — above the 1 Hz view clock so every per-second value is caught, below the 5 s
  host poll so ordinary data changes still roll. **Whenever a rule needs a list of
  exceptions, check whether the thing can simply be measured instead.**
- ⭐ **WAAPI here, and the reason is the Pi, not taste.** Retriggering a CSS animation
  needs a forced reflow (`void el.offsetWidth`); doing that at every text site on every
  poll interleaves reads and writes across the whole page — exactly the layout thrash
  `syncList` batches its measurements to avoid. `element.animate()` retriggers with none.
  **CSS stays the default for motion; WAAPI earns its way in per gesture**, where CSS
  would cost a reflow or an uncancellable mid-flight state.
- ⭐ **A WAAPI animation is invisible to `animation-name`**, so `armed()` cannot see any
  of this. The probe FIRES `setText` on scratch elements and counts animations carrying
  its tag — the same deterministic "is the mechanism declared" question, asked of a
  gesture instead of a stylesheet. Any gesture moved to WAAPI must teach the gate in the
  same change or it ships unguarded.
- ⭐ **`transform` does nothing on a non-replaced INLINE box.** Three swept targets were
  inline, so their roll would have played the opacity and silently dropped the travel —
  half an animation, indistinguishable from a whole one from across the room, and
  invisible in a screenshot. The guard reads every `[data-txt]` on the page rather than a
  maintained list, so it covers whatever gets swept next.
- The comparison is against the element's recorded target, never its `textContent`:
  mid-roll the DOM still holds the OLD string, so a naive compare would restart the roll
  on every render, sixty times a minute. **An element `setText` owns is never written by
  a bare assignment as well** — the two would disagree and the next call would decide,
  wrongly, that nothing had changed.

### arriving and leaving — the spawn sequence

A thing coming into existence used to simply BE there on the next frame. It now arrives
as a sequence, and all of it lives in `syncList` — the one door every list on the page
goes through — so no call site has to know about it.

⭐ **A spawn has a MIDDLE.** Daniel, on the first cut: *"a spawn should be more than
'other containers slide to the side → something else takes their place', it should be:
'other containers slide to the side → something spawns over a couple of seconds →
something new is there now.'"* The first version started the shove and the build
together, so there was no construction to watch — the room opened and the thing was
already in it. The shove is its own beat now (`pace.shove`, written onto moved elements
as `--shove`) and the build waits for it.

| phase | what moves | why it is safe |
| --- | --- | --- |
| the neighbours move aside | FLIP, transform only, over `pace.shove` | off the layout path, which is what makes it affordable on the Pi |
| the frame is **drawn** | `clip-path` sweeps top-left → bottom-right, revealing the border and the inset hairline | the same verb as the node's `ndraw`, at the scale of a row |
| the ground fills | background blends up from transparent, under the frame | an empty end keyframe lands on the stylesheet's own value |
| the content arrives | **three** bands, staggered: rails **draw**, structure lands, strings arrive | bounded by `SPAWN_STEP_CAP`, never by the child count |

The phases overlap on purpose — each begins while the one before is still finishing,
which is what makes it read as one movement instead of four queued ones. Despawn is the
same sequence backwards (strings, structure, rails, frame) and only then does the height
fold, so the gap closes *after* the row has emptied rather than around it.

- ⭐ **Stagger from one t0, never a chain.** Every animation is created in one
  synchronous pass with its own `delay`, and `fill: "backwards"` holds each start state
  until its turn. Nothing waits on anything else finishing, so a child that never
  arrives cannot strand the rest, and the total does not grow with the list.
- ⭐ **The bands are read off the DOM, not declared.** A string is anything `setText`
  owns (`[data-txt]`); structure is everything else that draws. That is why a lane shows
  its stations before their names — Daniel's own observation about a half-loaded
  pipeline, built on purpose instead of inherited from poll lag.
- ⭐ **NOT EVERY ROW HAS A FRAME, and assuming one is dead air.** A `.chip` carries a
  background and a hairline, so a clip sweep genuinely draws it. A `.wrow` — a CI lane —
  is a bare grid with none of the three, so the same sweep paints *nothing*, and because
  the content bands waited for it the lane opened with over a second of blank. Worse
  than the pop it replaced. `spawnIn` now reads the computed style and a frameless row
  skips the phase and starts its content at once; its rail **draws** (scaleX from the
  left) instead, which is the nearest thing a lane has to a frame.
- ⭐ **A spawn is triggered by a poll, so the next poll lands a full interval later** —
  no spawn is ever interrupted by data. That, not the length of the animation, is what
  makes a 4 s tile reveal safe on a 5 s feed. (Only `renderSpineGroups` runs on the 60 s
  estate poll; everything else here is fed by the 5 s host poll.)
- **`settle` is cancelled by name** when a row spawns. It is the old arrival animation
  and this sequence replaces it; suppressing it with a `:not([data-spawn])` selector
  instead would re-trigger it the moment the attribute came off, which is the bug that
  approach looks like it is avoiding.
- **Leave durations are per list.** They were one global pair (`LEAVE_MS` +
  `--leave`) shared by all eight, so slowing a tile's exit also made a finished CI lane
  hold its space for most of a poll cycle. `leaveRow` writes the variable onto the
  element so the JS timeout that removes the node cannot drift from the CSS that
  collapses it.

### ONE GESTURE AT A TIME — the page builds area by area

Daniel, 2026-08-23: *"I want the page to load top to bottom. Only one 'spawn' or
'despawn' animation should be running at a time… sequence area after area… these same
steps, per area, top to bottom, left to right."*

⭐ **The queue's unit is an AREA, and an area is a BOX** — not a batch of rows inside
one. Getting this wrong broke the page: the areas are static containers in `index.html`
and several are always visible (`#spine`, `#shelf`), so holding their ROWS left the boxes
standing there empty while their contents trickled in one job at a time. Measured on a
reload: 8 queued jobs, 9 separate elements held invisible. Daniel: *"we have empty boxes
that should fill up with data… it has a stroke for roughly 5s where stuff is randomly
blinking."* The shelf alone produced seven jobs, because `paintShelf` runs once per
`shelfSet`. The six areas are now the unit; the BOX is what is held, so an empty frame is
never on screen, and everything inside rides the same entrance.

Every arrival and departure goes through one queue. Areas run in **document order**,
which is top-to-bottom and left-to-right at once. Inside an area everything still
overlaps and staggers exactly as before — only the seams are serial.

⭐ **This does not contradict OVERLAP-NEVER-SEQUENCE.** That rule is about ROWS: a chain
over rows is unbounded (a storm takes as long to draw as there are lanes) and one row
that never finishes stalls every row behind it. A queue over AREAS is bounded by the
PAGE — there are about nine and there will never be forty.

Four rules keep it safe, and the first is why a queue is allowable at all:

- ⭐ **The queue holds arrivals and departures, NEVER updates.** `setText`, `setArc` and
  `setLoad` do not consult it. An element already on screen updates the instant its data
  does, whatever is animating elsewhere. Daniel named this before it was built.
- ⭐ **The data model never waits — only the gesture.** A departing row is marked
  `leaving` and has its key freed at *enqueue*, so every later render indexes the list
  correctly from that instant.
- ⭐ **A queued transition is compared against where it is GOING, not where it is.** The
  DOM does not change until the job runs, so a `setArea` that compares against the class
  re-enqueues the same transition on every render for the whole wait — and they then run
  in sequence, each cancelling the last. That is what made the press band appear to spawn
  five times before finally landing: five seconds of queue wait at 1 Hz.
- ⭐ **Bounded wait.** A job that has waited past `QUEUE_WAIT_MAX` plays with no gesture
  and simply appears. A page showing everything unanimated is fine; a page that never
  shows something is not.
- ⭐ **Budgeted, not summed.** Nine areas at full pace is three quarters of a minute to
  draw the wall, so each slot is squeezed to fit what is still waiting.

⭐ **A drain starting from idle GATHERS first.** A microtask is not long enough to
collect one page's worth of areas: the polls are separate fetches resolving in whatever
order the network gives them, so the spine (`pollEstate`) and the zone (`pollHost`) land
in different ticks — and a queue that drains per tick sorts each tick separately. Measured
on a reload: the spine arrived LAST, below everything it sits above. Drains between jobs
stay on a microtask, where any extra delay is just dead air between areas.

**Drained on a microtask between jobs, never synchronously on the first.** One render tick enqueues several areas;
draining on the first would sort a queue of one and run whichever rendered first. That
gave the right order only because `renderHost` happens to call its renders in column
order — a coincidence that would break silently the day a render moved.

⭐ **Real-time serialization cannot be gated here, and the gate says so.** The queue's
slots are `setTimeout`s and `--virtual-time-budget` fast-forwards those while animations
advance on real frames, so a headless read shows overlap that is not there — measured at
33/99 samples "concurrent" with the queue provably holding (`draining` true throughout,
nothing bypassing it). It is the same class as "did it move", and the answer is the same:
ask a deterministic question instead. What IS gated is **whether a sequence can outlast
the slot it was given** — the only way a correct queue still ends up with two areas
moving at once. Watching it actually serialize needs a live page over time, which is what
`geom-check.py`'s CDP path exists for.

### what the Pi actually costs, measured

Measured on wallpi 2026-08-23, after the motion language landed, reading `/proc/<pid>`
deltas rather than `ps pcpu` (which is an average over process LIFETIME and made a quiet
`systemd` look like it was burning two thirds of a core):

| | cost |
| --- | --- |
| the kiosk at rest, whole motion language running | **59.5% of one core** — 14.9% of the 4-core box |
| a full ~56 s boot build | **44.6% of one core** — 11.1% of the box |

So the build is *cheaper* than the resting wall, and the box has three idle cores
throughout. The Pi affords this comfortably; nothing here needs a frame budget.

⭐ **How the build number was obtained, and what it over- and under-states.** The kiosk
runs with no `--remote-debugging-port` and only reloads on an ETag change, so it cannot be
asked directly — a second, transient chromium was run against the same hub on the same
hardware. Headless has no GPU compositing, so main-thread work is faithful and compositor
work is missing; transform and opacity animations are nearly all of this motion language
and they live on the compositor, so **the real kiosk build costs less than this, not
more.** An upper bound, which is the useful direction. (The first run of that probe
reported 1.4% — `--virtual-time-budget` fast-forwards and then exits, so nothing had
rendered. A number that looks like an answer and is not.)

⭐ **The cams page on the wall** — measured 2026-10-24 for [[printer-camera-live-view]] the same way: a
transient Chromium of the kiosk's own build on wallpi, both cameras playing at once, the kiosk running
beside it, its scope's `cpu.stat` and its threads' `/proc` ticks read every 10 s:

| how the transient browser drew | the H2D's 30 fps | its cost |
| --- | --- | --- |
| in software (headless's default) | **not held** — 23 fps on average over 205 s: smooth for 40 s, then pictures passed over and key frames waited for | 0.54 of a core |
| not at all (drawing switched off) | held — 30 fps decoded, no key frame waited for | 0.33 of a core; the decoder's thread about 22 % of one |
| through the Pi's GPU (`--enable-gpu --use-angle=gles-egl`: V3D 7.1, the 2D canvas accelerated) | **held** — 30 fps over 161 s, 29 of 4811 pictures passed over, no key frame waited for | 0.54 of a core |

The kiosk itself took about one core at rest that evening (more than the 59.5 % above). ⭐ **The 30 fps
rides on the GPU.** The Pi 5 has no H.264 decoder, so the picture is decoded in software, which is
cheap, and drawn through the GPU — the kiosk's Chromium runs ANGLE on Wayland with no software flag
(its GPU process's arguments). A kiosk that lost its GPU — a `--disable-gpu`, a driver the browser
blocklists — would draw the H2D the way the first row does.

**The kiosk itself, playing the H2D** on the wall's cams page (2026-10-24, 21:50–22:04Z, 817 s; the
kiosk user's cgroup and its threads read on wallpi): **0.51 of a core** — the box at 0.61 of its 4,
56–60 °C, the decoder's thread about 21 % of one core — *less* than the home page at rest that evening
(0.96 of a core), whose motion costs more than a camera's pictures. Daniel at the wall: *"very fluent,
right size, bar fits the rest of the design."*

### an AREA opens and closes — the press band

The press band is not a list row: it is a persistent element that hides and re-shows
rather than being created and destroyed, so `syncList`'s spawn and leave never touched
it. `setArea` gives it both sequences off the same `bandsOf()` the rows use, so a spawn,
a despawn and an area opening cannot drift into disagreeing about what counts as
structure. **`.hidden` is still the mechanism** — every `:has()` rule and `pressLive`
read it unchanged — it just arrives as the last beat instead of the whole event.

⭐ **A tall box folding at a small box's speed is a snap however correct the mechanism
is.** Measured before changing anything: the fold worked (6 transitions, height included,
`interpolate-size: allow-keywords` active) but the band is **374 px** collapsing over the
shared `--fold` of 0.5 s — ~750 px/s — with its opacity gone in 0.3 s, so the content
died in the first quarter and what was left was an empty box closing. Daniel: *"It is
relatively high. It snaps on close."* It now has `--fold: 1.2s`, and the content leaves
in reverse bands before the box moves at all.

⭐ **`--foldfade` exists because the opacity used to be hardcoded.** A fade that finishes
long before its fold empties the box before it moves. Anything overriding `--fold` must
override `--foldfade` too; the gate guards that pairing by name, because the failure is
invisible — nothing looks broken, the gesture is just gone.

⭐⭐ **`areaWanted` is cleared when the gesture SETTLES, never when it starts — and the
asymmetry in `areaNow` is why** ([[hub-area-despawn-reenqueue]], watched on the wall
2026-08-28: *"the window despawned — popped back into existence — despawned again"*).
`setArea`'s guard compares against where the box is GOING, falling back to where it is;
the fallback reads `.hidden`. Opening removes that class **synchronously**, so the
fallback agrees the moment the job runs. Closing adds it as the **last beat**, a fold
later. Clearing `areaWanted` at the job's start therefore handed the whole close back to
a fallback that read "still shown, want hidden" — so every render at the 1 Hz view clock
re-enqueued the close, each re-entry cancelling the previous exit animations and snapping
the content back to full opacity before folding again. It never converged, because the
data had already stopped changing and the view clock had not. **Spawn was immune by luck,
which is exactly why only the despawn was ever seen.**

⚠ **The FLICKER above is still not gated; the STALL below it now is** — and the boundary
between them is the useful part. A `pressclose` motion pass was once written, wired and
removed: with the flicker deliberately reintroduced it still reported *every assertion
held*, because `--virtual-time-budget` fast-forwards the fold's `setTimeout` and collapses
the window the re-enqueue lives in. That reasoning stands for any TRANSIENT mid-fold state,
and `preview.py --scenario pressclose` (a part in flight on poll 1, the same run ended and
past its three minutes from poll 3, via the `_host2` mechanism) remains how a human watches
for it.

⭐ **It does not generalise to a close that never finishes, and on 2026-08-30 one did.**
The fix for the flicker made `areaWanted` outlive the gesture's start, which made
`setArea`'s early return the normal path during a close — and that return sat BELOW an
unconditional `clearTimeout`. So every 1 Hz view-clock render inside the 780 ms fold window
(`LEAVE_FRAME[0]` × `PRESS_FOLD_MS`) disarmed the pending `.hidden` and bailed without
re-arming it, leaving the band open with every child pinned at `opacity: 0` by
`fill: forwards`. Measured on the wall the morning after the first press to follow that
change; the phase labels and the interloper dot kept painting because pseudo-elements are
not in the animated bands, which is the signature to recognise it by. A loud,
self-correcting flicker had been traded for a silent permanent stall.

The rule that falls out: **assert the SETTLED state, never the frames on the way there.**
An end state is exactly what a DOM dump can see, and virtual time makes it more reliable
rather than less. `check.py`'s `pressclose` motion pass now asserts `#pressband` carries
`.hidden` once the run ends, and it was proven by A/B on the same fixtures — reverted,
`class="pressband"` and the pass FAILS; fixed, `class="pressband hidden"`.

### the status node and the rail

Every station on the panel — a CI stage, a press station, a Pi converging — was a filled
rectangle until 2026-08-23. Five side by side, all green, is a lot of saturated colour for
"everything is fine", and a failure was a red bar of exactly the same weight. A **node** is
a small circle that fills as work proceeds and then **stops being a ring**: the arc closes,
a disc blooms under it, a tick or a cross strokes itself in.

| state | draws |
| --- | --- |
| `todo` | engraved. The station exists and has not started. |
| `wait` | queued — dashed, and still nothing moves. Waiting is a fact, not activity. |
| `run` | with an honest fraction the arc walks to it; with none, a quarter arc **orbits**. |
| `ok` | arc closes → disc blooms → tick. |
| `warn` | the same tick in the warn register: **done, not as it should**. An act that is `done` and carries `warn` (the job contract, below) — a spoken answer whose rewrite failed, so it was read as written. It walks on, never reds the lane, and a lap with one is still green. |
| `bad` | the same shape in the alarm register, plus **one** shock ring, then dead quiet. |
| `skip` | dashed and slashed. A THIRD state, and it is NOT done — part 1 of the press passes a box's build without working when that box's repo was not read. |

⭐ **Why a circle is allowed here at all,** on a panel whose first law is *a full ring is
always bad*: a completion node never RESTS full. Its closed ring exists for about a fifth
of a second and is a glyph after that. Nor are the two confusable as objects — a band dial
is 134 px with an engraved scale, a numeral and a caption; a node is 26–34 px with none of
those, and the nine band dials were left untouched by this change on purpose.

Two readings had to change to keep that law true against real data:

- **A norm-derived fraction under a 30 s median ORBITS instead of filling.** These fills
  are elapsed against a MEDIAN, capped at 95; on a 7-second gate stage that means the
  reading sits at 95 for most of the station's life. As a bar that was survivable (full =
  a walk complete, which is good). As a ring it says the opposite of what it means. Four
  of the forge gate's then-seven serial stages were shorter than the 5 s host poll (two
  stages since 2026-08-27, `ci/forge-gate.yml`), so their fraction
  was fiction however smoothly it was drawn. Counted work (`k/n`) and real deadlines are
  unaffected — they have honest numerators.
- **A running arc is clamped at 96 %.** Some numerators legitimately reach 100 before their
  station ends (a recording act whose quiescence deadline has passed is done and waiting to
  be collected). Drawn faithfully that is a closed grey ring on a station that has not
  resolved. Four percent of arc is the whole cost, and it buys a closed ring meaning
  exactly one thing.

⭐ **Every lane starts and ends at the same x, whatever its station count.** Equal
columns with centred nodes look right in isolation and ragged in a stack — a
three-station lane began a hundred pixels right of a seven-station one (Daniel,
2026-08-23). The ends are pinned to the track's edges and the stations divide the space
between them. The mechanism is a grow ratio, not arithmetic in JS: N cells with the two
ends growing 1 and the middles 2 is **N-1 equal spans**, so pinning an end node to its
half-width cell's outer edge puts every centre on `i·T/(N-1)`. The end LABELS line up
with their node's outer edge rather than centring on it — centred, a 90 px legend would
hang 45 px past the track, onto the lane's own note line at the left and off the panel at
the right. ⭐ A ONE-station walk is a FIRST station and nothing else — it takes every rule
above except the last-child ones, so its node lands on exactly the x every other lane's
first node lands on. Keeping the whole node inside the track instead reads as reasonable
and is the bug: it puts that centre half a node further right than every neighbour's, and
the one lane on the page that fails to line up is the lane that made the rule necessary.

⭐ **The rail is a claim about order.** Connected = an ordered walk; no rail = parallel work
with no order between the boxes, and that absence is a fact the page states. **A CI stage
holding several jobs draws that way**
(since 2026-08-27, [[hub-parallel-stage-nodes]]): one `par` node per job, no rail between
them, each filling against its own norm, and the ordered station after the block — the
gate's `deploy` — resumes the rail; the note counts that stage's jobs `k/n`. The forge gate
went parallel that day (`ci/forge-gate.yml`: eleven verdict jobs in one stage), and the
one-cell-per-stage rule alone drew its whole walk as a single node whose caption cycled
through job names — the wall had lost the walk and the failing job's name with it. It is **one SVG per link**, not one polyline behind the row:
a link spans `-50%`…`+50%` of a station whose siblings are all `flex: 1 1 0`, so it lands on
its neighbour's centre with nothing measured — no layout read, no ResizeObserver on the
page's hottest path — and each link runs on its own clock, which is what lets one station's
arrival overlap the next one's. Two traps, both measured:

- An `<svg>` is a **replaced element** and its viewBox gives it an intrinsic aspect ratio,
  so `left` + `right` leaves `width: auto`, the ratio wins, and a 34 px-tall link comes out
  1700 px wide. Set a width.
- The traversed part is revealed by **`scaleX`, not by a dash**. `stroke-dasharray` with
  `pathLength` is the obvious way and is silently wrong here: `non-scaling-stroke` moves
  dash lengths into SCREEN space while `pathLength` normalises against USER space, so the
  green covered ~55 % of every link and would have covered a different fraction at every
  lane width.

### a determinate reading is the SLOWEST thing on the wall

An arc or a bar with an honest numerator — a transcribe with real track progress, a
stage with a fraction — travels to its value over `ARC_CATCHUP_S` (3 s) and never snaps.
(Since 2026-08-26 the transcribe fraction is counted INSIDE the running track too:
whisper reports seconds of audio decoded against the file's duration, recording-stats
attributes that job to the one live session owning the filename and ships it as the
act's `p`, and the cell fills `(k + p) / n` — [[whisper-progress-marker]]. Still no
invented denominator: `p` absent is the old per-track lurch, never a guess. The same
act also spawns a second strip, `whisper · <channel>`, one station per TRACK named by
speaker — Daniel's call: the job with its checkpoints, not one bar reading 5/7. And the
rule is general — *"transcription of ANY kind in whisper → show progress"*: hoststats
reads whisper's job file once, obsidianai's voice message fills its transcribe act
from it (`k/n` in seconds), and a job nobody claims draws its own one-station
`whisper · <file>` lane. `whisper.job.claimed_by` says who owns it, so it draws once —
a session by its track list, obsidianai by its one transcribe station being on.)

Until 2026-08-23 both re-anchored only within `CATCHUP_MAX` (9 points) and hard-set
anything larger with `transition: none`. A whisper job reports in chunks far bigger than
nine, so the circle jumped on nearly every poll — Daniel: *"'Transcribes' circles jump on
update, dont animate smoothly."* There is no snap branch left. The reading departs from
wherever it is actually drawn and walks to the freshest target.

`CATCHUP_MAX` now decides one much smaller thing: whether a **backward** move is
followed. Progress that reverses a point because two polls disagree is stutter, not
information, so small reversals are held; a large one is a real reshape and is walked.

⭐ The duration is **floored** at 3 s rather than set to `eta - now`. The old duration
made a late-arriving chunk *sprint* to catch up, which is precisely backwards for a
progress reading. Arriving a little after the eta is the trade, and it is the one Daniel
asked for: *"these can get the slowest animations of the whole bunch."* Nothing is
delayed by it — the true value is already in the DOM and only the paint is behind.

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
transition. A key must be stable across polls and unique within its box. Two rows sharing one
key did not collapse quietly, as this line once said: they can never match the DOM's order, so
every row after them was moved on every render and replayed its entrance once a second
([[hub-oai-two-answers-one-turn]], 2026-10-24). `syncList` now draws the first item of a key and
drops the rest, naming each once in the console — a producer's fault never becomes the wall's
motion — and `check.py` holds, in every scenario, that no row of the zone moves between two
renders of one payload and that no list was handed a key twice (`--scenario twoanswers` hands
one on purpose).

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
self-hosted Plex subsets carry latin, maths and — in Mono — box drawing, but no
pictographs at all, so an emoji-block character silently drops to DejaVu on the wall or
draws tofu. `tools/glyphs.py` is the declaration and `--audit` names what falls back.

The rail is duplicated verbatim into every page. That is the ADR-0058 mold's honest cost
(no build step, no templating) and it buys one thing back: a static rail still draws when
`app.js` fails, which an injected one would not. The copies are
`index` · `agenda` · `board` · `games` · `status`.

⭐ **The COUNT used to live here, and it was wrong twice** — this paragraph and
`index.html`'s own comment both said "three" until 2026-08-22 (never updated when the
agenda page was built) and "four" until 2026-09-06. A number kept by hand drifts every
time it can, and a miscount means a rail edit that silently misses a page. So nothing
counts any more: `checks.hub-rail-in-step` **compares** whatever pages exist in `site/`,
modulo the one thing that legitimately differs — which page marks itself `current` — and
asserts every destination the rail names actually exists. Both branches were forced red
once (a one-character label change; a deleted page) before it shipped.

Both non-home destinations render **framed under that rail**, because the kiosk has no
back button and a cross-site link is a one-way door. `games.html` always did; `status.html`
joined it after the plain `status` navlink turned out to strand the wall on
status.manamesh.org until someone rebooted it — the status pod sent `X-Frame-Options:
SAMEORIGIN` and no `frame-ancestors`, so it simply could not be framed. It now adds a
**frame-ancestors-only** CSP (`app/status/container.nix`, the pod era's `config/nginx.conf`): Gatus is an upstream SPA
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
| **live** | one full-width lane of connected STATIONS per live pipeline — running or queued, every one of them — plus the LANDING lane. |
| **landed** | one engraved line — `landed HH:MM · <sha>` — for the 10-minute lap after a landing settles. |
| **hidden** | `display:none`. An idle, fresh estate has no strip at all. |

Since 2026-08-22 those strips are **lanes** in one list rather than a zone of their own:
a pipeline arrives as a lane whose track is its stations, a running timer as a lane
with NO track (it has no numerator, and a bar pretending otherwise would be a lie), a
kestra flow as one station that orbits, and the landed lap as a quiet `done` lane. Every lane names its HOST first, because
"which box is busy" is half the question the wall is asked.

⭐ **Finished work holds three minutes, one way** ([[hub-finished-lap]], 2026-09-29; Daniel:
*"all completed pipelines … remain on the board after completion for 3 minutes"*). A lane
whose work ended stays where it walked, under the same key, for `DONE_LAP_S` after the END:
its stations ticked, the lane receded (`.wrow.done`), the note the verdict and the minute —
`✓ passed · 14:02`, or red with the failed station named. Then it leaves. The lap is timed on
the PAYLOAD's clock (hoststats' `collected_at` against the end), never the wall's: a Pi has no
RTC, and a lap timed from the page's own first sighting — the forge laps' old clock — drew a
pipeline nine minutes gone as just finished on a wall switched on late. The producer supplies
the verdict and the end, because the wall cannot: a lane that disappeared does not say whether
its work finished, failed or its collector missed a tick. How a producer hands it over is the
contract's `ended` (below). The header counts the laps apart from running work
(`2 running · 3 done`), and so does the hot-box note: a lap claims nothing on the dials. Not a
lap: a failure that needs a hand — the red gate, a quarantine — stays until it is fixed.
`check.py --scenario laps` and `lapshot` gate the rule. The producers behind hoststats hand
their finished work over since [[hoststats-finished-work]] — obsidianai's messages, the speech
portal's renders and the status page — and a recording session, its track
strip and a whisper job that was nobody's since [[recording-finished-work]]; each is described
below, and `check.py --scenario ends` gates them from the collectors' own output. What has
ended is bounded by time, never by a count: every row that ended inside five minutes is on
the feed, and past a guard of fifty the feed says in `degraded` what it left out. msa2's
timer units and its backups hold theirs since [[timers-kestra-finished-work]], from
systemd's own record of the run (*a timer's run ends*, below; `check.py --scenario load`),
and kestra's flows from Kestra's own record of each run (*a kestra flow ends*, below;
`check.py --scenario kestra`).
One kind does not hold, and leaves the moment it ends: a publish that belongs to no recording
— a note written by hand or by a chat, whose pipeline draws as a bare `rec · <repo>` strip
on the meetings repo if a tick catches it. How it ends is [[publish-refusal-unseen]]'s to
design (Daniel, 2026-11-14, closing [[wall-finished-work]]).

⭐ **A lane's key is the WORK, not the record that reports it** ([[hub-oai-pipeline-split]],
2026-08-24). `syncList` reconciles by key, so changing one tears the lane down and builds
another in its place — on the wall, a pipeline closing and a second spawning beside it.
obsidianai's rows keyed on the db job id, and a voice message is TWO chained jobs
(`transcribe`, whose completion writes the `ask_claude` reply), so every voice message
drew as two pipelines, the second arriving with its first station already full. The
collector now ships `key` — the `(conversation, message)` pair — and three things follow
from the row being the MESSAGE rather than whichever job is open: the walk keeps the
station its first job engraved (a typed `!new` stays room → reply instead of shrinking to
a bare reply), the note's kind stops flipping `room` → `chat` mid-flight, and the gap in
which the first job is done and the reply row does not exist yet is HELD instead of drawn
as nothing. That gap is real and small — 0.10–0.18 s for a transcribe, 0.44–1.07 s when a
Matrix room has to be made first, measured on msa2 across 24 live chains — so the hold is
bounded at 60 s and taken only while the first job's own result says a reply is coming: a
rejected voice note chains nothing, and a lane promising an answer nobody will write is
the wall lying.

A room that reads its answers aloud (`!tts`, ADR-0087) adds a **third link**: the reply's
completion writes `speak_reply`, and until 2026-09-15 that job carried the *answer's* message
id, so every spoken answer drew as a one-station `speak_reply` strip beside a message strip
that had ended at `reply` ([[hub-oai-speak-stage]]). The job now carries the message that
started its chain, like every other link, and the message walks on to a **`speak`** station —
engraved from arrival when the room's `conversations.tts` is on, so a strip never grows a
station mid-walk. The same gap exists one link later (the reply is marked done, the text is
posted, only then is the speech job written), so it is held on the same terms: within the
60 s bound, and only while the reply's `response_text` says the router will write one. The
station **fills from its render**: obsidianai names each render at the portal
`speak_reply-<job id>`, and hoststats fills the station from the very rows and progress file
the card's `tts · … · higgs` lane is drawn from, so the two read the same pieces — `speak 1m ·
3/22`, pieces and never seconds — and the card's lane still draws. A render the engine has
answered reads full, `rendered · posting`, while the audio reaches the room. `speak_reply` sits
in the worker's speech lane, so it never carries the usage-gate note; hoststats' copy of the
lanes and of the render's name are both read from obsidianai's own files in the gate.
`check.py --scenario speak` gates the shapes.

Before its render, the speech job has the answer **rewritten for listening** by one Opus turn
(ADR-0087's amendment), and since 2026-12-01 that turn is a station of its own, **`rewrite`**,
between `reply` and `speak` (Daniel: *"rewrite"*, [[hub-oai-listening-stage]]). Measured on msa2
over 260 spoken answers: 12 s at the median, 25 s at the 90th percentile, 50 s at most — a third
of a Kokoro answer's walk, which until then passed inside a `speak` lit from the claim and
counting nothing. The station is the **worker's own word**, never a guess from the render's
absence: the handler writes when the rewrite began and ended, and which text the job went on to
read, to `/data/speech-rewrites.json` (`app/obsidianai/src/worker/rewrite_record.py`), and
hoststats reads it. A reading waits at `rewrite` while it is queued in the speech lane; `rewrite`
orbits from the moment the record says the turn began — a model turn has no numerator — and the
note counts its seconds, `chat · rewrite 12s`; once it has ended, `speak` waits for its render as
above. A rewrite that failed reads the answer as written (four times in October, each a rewrite
the model refused): `rewrite` is a **yellow tick** and the note says `read as written` while the
strip walks. A claimed reading with nothing on record is drawn from its claim, and past thirty
seconds `degraded` says so; a record that cannot be read is named there too. The lap says how the
rewrite went from the job's result (`read`; an answer with nothing to say passes both stations
over), and a failed reading, which has no result, from the record — ticked and red at `speak`
when the portal failed after it, which is how every failed reading on msa2 has failed. With two
of a message's jobs open, each station is its owner's — the reply's `reply`, the reading's
`rewrite` and `speak` — so the render's fill always reaches the row. `check.py --scenario
rewrite` draws every moment from obsidianai's own migrations and record writer and the portal's,
read by hoststats' own producers, and holds the yellow to the stylesheet's `--warn`. The morning
briefing's spoken script is a model turn too, and stays inside its `briefing` station (Daniel:
*"leave it"*).

A boxed room's turn can **answer twice** (ADR-0095 §7, [[hub-oai-two-answers-one-turn]]): what it
has while a command it left running holds the run open, posted at once, and the rest at the run's
end — in a room that reads aloud, each with a speech job of its own. So two of a message's jobs
can be open at once, the reply and its first reading or both readings, and the message is still
**one row**, each station showing its own job: the reply stays lit while the run is open and
`speak` lights for each reading in turn, filled from that reading's render; the note names the
station the walk is on, as for any message (Daniel, 2026-10-24: *"D1 a) as recommended"*). Until
then the feed carried such a message once per open job under its one key, and the wall moved its
rows on every render. Two more things follow from the first reading being written while the
reply is still running. The gap after the run's end is held until its second reading is written —
the speech-gap hold asks for a speech job written at or after the reply closed, since the router
writes the reply's reading after closing it — where a reading the turn already had made it a
finished lap for that tick, or no row at all. And a finished message's lap is read from its link
that **closed last**, not its furthest one: a run ended at its backstop an hour after its first
answer was read drew nothing, never red. `check.py --scenario twoanswers` draws each moment from
the collector's own output.

The **morning briefing** ends in the same station inside its one job
([[hub-briefing-speak-stage]]): its strip walks `briefing → speak`, `briefing` being the Claude
work and `speak` the reading, handed over when the render appears at the portal under the
report's date-stamped name. That name is per DATE, not per attempt, so the join reads only a
render created after the job was claimed — a re-run must not show the render an earlier attempt
left behind. The briefing is a claude-lane job, and the wall names the usage gate on a waiting
station **unless that station is `speak`**: the gate holds Claude work, never a render
(`check.py --scenario bots` pins the other side — a briefing parked on the gate still says so).
The procedure-side view is `docs/runbook-briefing.md`.

⭐ **A message ends where its chain does** ([[hoststats-finished-work]]). hoststats keeps a
message's row on the feed for five minutes after its chain closes, under the same `key`, with
`ended` — the last link's own `completed_at`, read from obsidianai's queue. The end is the
work's own stamp and not something a tick saw, so a message answered while nobody watched
still shows its lap to a wall opened inside it. A chain has ended when no job of the message
is open and none is being handed over: the reply in a room that does not read aloud, the
speech in one that does, a briefing or a digest by its one job. The verdict is the worker's,
never worked out by the collector:

- a `failed` job crosses its own station;
- a first link whose result says no reply will come — a voice note the worker could not make
  out, nothing heard, a room with no sender — is red at that station, `reply` and `speak` left
  unlit because nothing ran there (Daniel, 2026-10-01: red, on the ordinary three minutes; the
  room has already been told);
- a briefing delivered without its reading (`audio: false` in its result) is red at `speak`;
- a reply that was promised and never came inside the handoff bound, and a result that cannot
  be read, draw nothing. How those ended is unread, and neither has happened on msa2.

The page's builder reads `ended` and draws `lapOf`, the lap every finished lane shares. One
row per key: a message that still has a job open, or is held between two jobs, is drawn
walking and never also as ended — which also covers a job that closes between two of the
collector's reads.

⭐ **A recording ends where its last part does** ([[recording-finished-work]]). recording-stats
used to read only pipelines that were still running, so a session that finished and one that
failed left the wall the same way: the row was simply gone. It now keeps the row on the feed
for five minutes after the session ends, under the same session, with `ended` and the verdict
in its acts, and the page's builder draws `lapOf`. The end is never what a tick saw — the
collector looks every 55 s and a publish runs for five — it is the stamp the work left:
GitLab's on a finished pipeline, obsidianai's `completed_at` on a closed job. Three records
can close a session, and nothing else does:

- **its publish.** The pipeline its notes commit's *push* started on `main`, or — when the
  next push overtook it and GitLab cancelled it unstarted — the first pipeline after it that
  passed, which built the same notes. Passed: all five stations ticked. Failed: red at
  `publish`. For avernus and pirates this pipeline runs in the campaign's *content* repo,
  which the collector did not read before; until then their `publish` station could not
  light at all. A publish started by hand is nobody's: it runs on main's tip, whose commit
  is the last session's notes until something else is pushed, so read by its title the
  site's rebuild of 2026-10-03 was the publish of a session from 2026-09-09. It lights no
  session's station while it runs and ends none.
- **a recording job obsidianai has closed, with nothing left open.** In practice a campaign's
  analysis, which lives in the DM vault's queue and often closes after the notes were
  published: the session ends then, and `publish` is ticked from a pipeline that finished
  well before. A notes job that failed is not an end — its file stays in `pending/`, the
  strip stays `notes · failed ×N` and it is retried; a file in `failed/` stays red until
  someone moves it.
- **a transcription that failed after its retries.** Red at `transcribe`, nothing lit after
  it. A transcription that passed never ends a session: its own last job queued the notes.
  The red leaves with the lap. What stays, and pages, is Gatus's `recording-lane` row
  ([`docs/dnd-pipeline/README.md`](../../docs/dnd-pipeline/README.md), "When the recording
  lane is red").

Not a verdict, and drawn as nothing: a pipeline somebody cancelled; an end no record states;
and GitLab's `failed` pipeline with no job in it, which a push that publishes nothing leaves
behind ([[publish-zero-job-pipelines]]) — a failed row counts only once one of its jobs
failed. One row per key: a session with a job-file pending, a job open or a pipeline running
is drawn walking and never also as ended.

The **track strip** ends on its own clock. The `transcribe` act carries the pipeline's end
as its own `ended`, with every track's last state, so `whisper · <repo>` holds its lap from
the moment the transcription finished — every speaker ticked — while the session's strip
walks on to its notes. A transcription that failed crosses the speaker it stopped on (the
dnd-worker's last checkpoint commit says how far it got) and leaves the rest unlit; where
that cannot be read, no stations are drawn rather than guessed.

⚠ The lap is timed from the work's end and the collector looks every 55 s, so a strip turns
green up to a tick late and holds what is left of its three minutes — the status page's
rule. The lever for a tighter one is the collector's tick; nothing is queued for it
([[recording-stats-transcribe-tick]], dropped 2026-10-07 at Daniel's call).

⭐ **A finished whisper job draws a lane of its own only when it was nobody's**
([[recording-finished-work]]). whisper says how its last job ended and nothing about who sent
it, and a lap for "the job last seen unclaimed" was built once and taken out before it
merged: both claims used to land late, so most short voice notes and recording takes ended
unclaimed and would have drawn a second time beside the strip that owns them. Two things
changed. The claims on a RUNNING job no longer wait: a session claims every file in its
track list (not only the track recording-stats last saw it on, which lagged a tick at every
change of track), and obsidianai claims `audio.wav` the moment one transcribe station is on
(not once the audio's length is known, which is after the model has loaded). And whose the
LAST job was is asked of records that cover the job's own start to finish
(`hoststats.claim_last`), stamped on `whisper.last` as `claimed_by`:

- **obsidianai's** — `audio.wav`, and its queue holds a transcribing job from before the
  upload began until after whisper answered;
- **a session's** — a transcription on the feed, running or inside its five minutes, holds
  the file among its tracks;
- **nobody's** — only when that could have been seen: a track's job runs inside its
  session's pipeline, so a recording-stats snapshot collected after the job began, with
  every pipelines page read, shows the session if there is one. Anything less — an older
  snapshot, an unread page, a track list that could not be listed, a queue that could not
  be asked — is `unread`, and the page draws nothing.

So the lane never draws twice, and the cost is bounded: a hand-run job shorter than the
collector's tick gets its lap up to 55 s late. The page draws only on a `claimed_by` that is
there and null; a feed without the key says nothing, and is not read as "nobody's". whisper
keeps one last job, so a second hand-run job that ends inside the three minutes takes the
first one's place. Still as before: a session's very first tick, before recording-stats has
seen its pipeline, can show its first track as a `whisper · <file>` lane for up to 55 s.

⭐ **A timer's run ends where systemd says it did** ([[timers-kestra-finished-work]]). A
running timer or backup used to draw as a bare row and leave the moment it stopped, and
nothing said how it had ended. hoststats now asks systemd, each tick, for every
timer-started unit's own record of its last run — one `systemctl show` for all of them,
a tenth of a second for msa2's 54 — and each `timers` row carries what that record says:

- `running` and `since` while a run is going;
- `ended`, `ok` and `result` for five minutes after it ended — when, whether the unit exited
  clean, and systemd's own word for how (`success`, `exit-code`, `timeout`, …);
- `took_s`, how long that run took, for as long as the record lasts. It is what the bar for
  load reads (*expected load shows load*, above).
- `backup`, on a backup's row while its unit runs: what the job says about this run
  ([[kopia-backup-progress]]) — the step it is on (`ask`, `stop`, `snapshot`, `away`, `start`), and
  for a snapshot where it is (`host`, `path`, `part` of `parts`) and how far: `done`, the files and
  links kopia has gone through, of `before`, the source's snapshot before, and `p`, the one over the
  other. A read that could not look is `unread` and named in `degraded`; it is never a number. Where
  the job waits on another box's own unit (`away`), its row carries that box's word once the box has
  said one this run: nas's snapshot, read off the tank, and forgebee's snapshot, stop and start of the
  forge, read over the door forgebee serves msa2 alone (ADR-0011's addition of 2026-12-03); a box's
  own stop and start carry its `host`. A job's first run can read nas's half as `away` for up to a
  minute (msa2's NFS client remembering the file missing; documented, not fixed). How each box writes
  it, and that first run, is `docs/runbook-backups.md`, «How far a running backup is».

The page's builder (`jobRows`) holds the row three minutes with `lapOf`, the lap every
finished lane shares: `✓ done · 14:02`, or red, `failed (exit-code) · 14:02`. What that
record is, and is not:

- **It is the unit's, not the trigger's.** A run started by its timer, by hand, by a poke or
  by the press leaves the same record, so all of them draw and end the same way (measured
  2026-10-06: a backup started by hand at 10:38Z under a timer that last fired at 03:52Z).
- **Green means the unit exited 0** — the unit's own word, nothing the collector judged.
  For a unit built to exit 0 whatever happens that word says nothing; the one such builder
  on msa2 is `nixcache-build`, and it is not asked. Its runs go through `nixcache-summon`,
  which exits with the build's verdict, and that is the unit the `nixcache builder` row
  reads.
- **A name systemd does not know answers `Result=success`.** A record counts only when the
  unit is `loaded`.
- **A skipped start is not a run.** A unit whose own `ExecCondition` turned the start away
  records `exec-condition` with fresh stamps and no work — the demand-gated collectors leave
  one at every tick while nobody is looking. It ends nothing and has no length.
- **One call, so one row per key.** `running` and `ended` are two readings of one record and
  cannot both be true; two calls would be two snapshots, and a job closes between them. A
  read that fails ships `running: null` and says `timer run records unavailable` in
  `degraded` — it does not say "not running".
- **systemd forgets a unit nothing holds.** A timer keeps its unit loaded, so its record
  lasts until the next boot. A unit started only by hand or by another unit is unloaded when
  it stops and its record goes with it (`nixcache-build`'s stamps read empty the day after it
  ran). That is why the rows are the timer inventory, and why a reboot empties every lap.

**The backups stay one row** (Daniel, 2026-10-06: *"agree"*, to the agent's proposal). While
any backup runs it names the ones running. When the last of them ends it holds three minutes
from that end under the same key: green when every backup that ended inside those minutes
exited clean, red and naming the one that did not (`gitlab failed · 03:21`). A backup that
failed earlier in a long night is not in that lap; the shelf's backups chip and Gatus's
`backups_nightly` are where it stays said. `kopia_active` left the feed with this — every
kopia unit that runs is a backup timer's.

**The row says how far each backup is** (Daniel, 2026-12-02: *"3. a"*, [[kopia-backup-progress]]).
Its stations are the backups: one for every backup that runs or ended inside those three
minutes, in the order they began, each parallel work that claims no rail (ADR-0081's `par`),
and the label names them all. A running one fills by how far into its snapshot kopia is — the
files and links kopia has gone through of the source's snapshot before, the job's own word on
its row (`backup`, above) — and orbits wherever there is nothing to measure: stopping or starting
its service, waiting on another box's own snapshot, a source with no snapshot before, a read
that could not look. A job with several sources fills by the one being snapshotted, and says
which. The note is the first running backup's word: where its snapshot is (`nas · /tank/nextcloud
· 2 of 2`, `forgebee · /var/lib/gitlab · 2 of 3`), or its step (`stopping gitlab`, `starting gitlab`,
`stopping forge` on forgebee, `gitlab · waiting for kopia`, `on wallbee`, or `on forgebee` before
forgebee's first word), with ` · progress unread` where its read could not look; a job that has said
nothing of this run reads as any act does (`forge · 3s`). An ended one is ticked, or crossed where it
failed, so a backup that ends while another runs keeps its station, and the hold after the last
is the same stations, all ended. The row is live while any backup runs, a crossed station in it
included; the hold's verdict is the one above. `check.py --scenario backupfill`, `backupstep`
and `backupunread` draw each from hoststats' own reading of the jobs' words (`load` and
`loadrun` the hold and a failed station beside a running one), each fired red once on purpose.

⚠ Red is proven in the build only (`check.py --scenario load`, and hoststats' unit tests
over records in systemd's own format): on the day it landed every unit on msa2 had last
exited clean.

⭐ **A kestra flow ends where Kestra says it did** ([[timers-kestra-finished-work]]; Daniel's
calls of 2026-10-06, each on the agent's proposal). Until then every flow a tick happened to
catch drew as a bare row — the half-minute hourly sync among them — and left the moment it
stopped, with nothing said about how it ended. kestra-stats (`hosts/msa2/kestra-stats.nix`)
now writes a run as a contract lane, `kestra · <flow>` with one station, and hoststats
relays it into `jobs`. This file has no kestra code left.

- **The bar is the timers' bar, a minute.** A run in flight is a lane once it was a minute
  old when the collector looked; a run that ended is one when it took a minute. Everything
  shorter draws nowhere — on msa2 that is nearly every run. The collector applies the bar,
  because a contract record arrives with nothing here to judge it, and the gate holds its
  number equal to this page's `LOAD_MIN_S`.
- **How it ended is Kestra's own word.** `SUCCESS` is green, `✓ done · 14:02`. `FAILED` is
  red, `run failed · 14:02`. `WARNING` is green and says so, `✓ done, with warnings ·
  14:02`: it is what a failure the flow itself allows leaves behind — an expired artifact
  in the archive — and no flow's `errors:` fires on it. `KILLED` and `CANCELLED` are no
  verdict, the rule a cancelled pipeline has: somebody stopped the run, or an overlapping
  one was turned away, and its lane leaves without a lap.
- **The end is Kestra's stamp**, kept on the wire five minutes, so a run that ended while
  nobody watched still shows what is left of its lap to a wall opened inside it.
- **A child rides its parent.** A run another flow started draws only when its parent is
  not on the wall: the archive's children are `edgewalk-artifacts`' lane, while a run a
  webhook flow started draws as itself, because the doorbell ended in half a second. A
  parent that swallows a child's failure by design is green; the child's own `errors:` has
  told Matrix.
- **One row per run.** The lane's key is the execution, so a run restarted in place walks
  on under it. The collector asks for the runs in flight first and the ended ones second,
  and a run both answers hold is the ended one.

⚠ The collector looks every 55 s, so a lane first shows between one and two minutes into a
run, a run of one to two minutes is usually seen only as its lap, and a lap turns up to a
tick late and holds what is left of its three minutes — the recordings' rule, and the same
lever.

**Firing it on purpose.** Nothing on the estate runs past a minute on demand, and every
scheduled flow's failure pages. `wall-probe` (`app/kestra-flows/wall-probe.yaml`) waits as
long as it is told and then passes or fails as it is told; it has no schedule and no
`errors:` block, so a red run reaches nobody — the one red lap on this wall that can be
staged for nothing. Start it with **Execute** in Kestra's UI, or with a `POST` to
`/api/v1/executions/manamesh/wall-probe` carrying the form fields `seconds` and `verdict`,
the credentials handed to curl on stdin the way kestra-stats does it. About 150 s shows
the lane while it runs; 75 s is usually seen only as its lap.

Seen on the live wall the day it landed, 2026-10-06, with two runs of 150 s: a green one
and a red one, each a lane from its second minute and a lap from Kestra's own end stamp,
gone at the first payload three minutes past it. The red one started no message and
reddened no Gatus row. Proven in the build and on Kestra's real record, and not yet seen
on the wall: a run that ends with warnings, a child riding its parent, a doorbell's child
and a run somebody kills ([[wall-holds-first-live]]).

`check.py --scenario kestra` gates the shapes from kestra-stats' own `snapshot()`, relayed
by hoststats' own relay; the rules above are the collector's unit tests. What Kestra's
search does that is easy to get wrong — it answers for eight days unless told otherwise,
bounds every time filter by a run's START, and sorts durations with their whole minutes
dropped — is written at the top of `kestra_stats.py`.

#### the job contract — what a producer emits (ADR-0081)

Since 2026-08-28 a lane is not something the display is taught, one producer at a time.
Every long-running thing on the estate emits **one shape**, and this file renders it with
no code that knows what it is:

```
{ id, host, label, acts: [{name, st, k, n, p, since, eta, typical_s, par, warn}], note, ended, face }
```

`warn` (since 2026-12-01, ADR-0081's amendment) is a few words on an act that is `done` but not
as it should be: the work went on without what the stage was for. The node draws its tick in the
warn register — Daniel's *"perhaps a yellow checkmark"* — and every law here reads the act as
`done`: `curAct` walks past it, `laneCls` never reds for it, and a lap with one is a pass. The first
is a spoken answer's `rewrite`, below.

`ended` (since 2026-09-29, ADR-0081's amendment) marks a FINISHED record: epoch seconds, when
the work stopped, the verdict riding the acts — a `bad` act failed it, anything else passed.
The producer keeps it on the wire at least three minutes past `ended` plus one of its ticks,
with the same `id`; `contractLanes` draws the lap and drops it once the lap is over. An `ended`
that is not a number cannot be timed, so it draws with `?` for as long as it is shipped.

`face` (since 2026-10-23, ADR-0081's amendment) names the renderer a record asks to be drawn
with — `{name, …}`, with the facts that renderer needs and the contract has no field for. A
face this file knows lays the record out; a name it does not know is ignored and the record
draws as the lane, so nothing here matches on a host, an id or a label. A face decides
nothing: the bar law, `laneCls` and the lap are the record's, as in a lane. The one face is
`print` — the 3D printers' room, below.

Before that change `app.js` carried **six** implementations of "may this cell fill, and
how far" — CI's norms, the recording session's k/n-or-deadline, obsidianai's k/n,
whisper's per-track fraction, the unclaimed whisper job's seconds-of-audio, and the
landing soak — each with its own idea of the cap. Everything else came out of `jobRows`
as `{label, impact}`: no progress, no ETA, and the host **hardcoded to msa2**, so a job
relayed from another box was silently filed under the box that relayed it.

Three functions are now the only implementations there are, and the decision record for
the shape is [ADR-0081](../../docs/adr/0081-estate-job-contract.md):

| function | the one law it owns |
| --- | --- |
| `actFill` | the bar law: counted work fills to 100 · a bare fraction fills to 100 · a known **deadline** glides to its endpoint · a job's own **norm** stops at 95 · honest ignorance **orbits**. Priority order, and the order is the law. Only an `on` act may fill. |
| `laneCls` | the lane's register: a failed act reds it; a lane that waits is `queued` before anything has walked and `parked` after — the rail that reached a station and stopped is a different fact from the empty box. |
| `actNote` | the note a producer gets for free when it ships none: the current act, its counted position, how long it has been there, and — when the act carries a known end (`eta`) still ahead — how long it has left, counted down live (`print · 87m left`, [[probepi-wall]]). |

⭐ **Live durations are rendered HERE, never shipped as text.** A note is re-read every
render; a producer-supplied `"4m elapsed"` is frozen at the moment the collector wrote it,
and a frozen elapsed on a moving job is the wall lying quietly. `note` carries static
prose only (a settle deadline, a usage gate, a track's speaker) — anything that ticks is
derived at render time from `since`, `k/n` and `eta`.

⭐ **A record with no `host` draws `?`** rather than borrowing the relaying box's name.
The producer is wrong and the wall says so.

`jobRows` survives for msa2's timers, which have no numerator to report and draw as
trackless lanes; each one leaves that loop as its producer joins the contract, as kestra's
flows did on 2026-10-06 (*a kestra flow ends*, above). The backups' row is the one that stays
with a numerator (ADR-0081's amendment of 2026-12-02): it is the page's aggregate of many
units, one row by Daniel's call, and it draws the stations its units' own words measure
(*the row says how far each backup is*, above).
The timer rows hold their lap there meanwhile, built by the page from the row's own `ended`.
The press is a contract producer whose renderer stays specialised — its band is one part's
walk under three teeth, not a lane — and each part publishes its stations, with the second
each began as a number and an explicit skip (ADR-0081's amendments of 2026-10-31 and
2026-11-15; «the press band», below).

**The generic path is gated, not merely documented**: `check.py --scenario jobs` renders
six producers this file has no code for and asserts one rule of the bar law each, plus
the host read-back. The day someone special-cases a producer, one of those stops holding.

⭐ **The Pi round was the contract's first real producer, and it cost this file nothing**
([[pi-lane-progress-visibility]], 2026-08-28): round 2's one stage per box, mapped onto a
six-station spine, drew a lane per Pi on its own box — the first lanes naming a box other than
msa2, which proved `host` real rather than decorative. It left with round 2
([[pi-consolidation]] #11), its mapping, its scenario and its unit tests with it.

⭐ **The speech portal is the second real producer, and it cost this file nothing either**
([[gpu-work-on-the-wall]], 2026-09-13). hoststats' `tts_jobs` reads the portal's queue DB and the
card engine's progress file and emits one lane per open job — `tts · <target> · <engine>`, stations
fixed per engine from arrival to answer so no lane reshapes: Higgs `queue → card → render`, the render
counted in pieces (`k/n`, it fills); Kokoro `queue → render`, where a vendor server answering one POST
has no numerator at all, so it orbits and the note carries elapsed time. The join between the row and
the render is by construction — one serial portal lane, one `processing` row — and the job's text is
never selected. `check.py --scenario ttslanes` gates the shapes. A row the portal has closed stays
five minutes under the same id with `ended`, its `completed_at`: every station of its engine's walk
ticked, or `render` crossed when it failed — the row says whose fault a failure was, not where in
the walk it stopped ([[hoststats-finished-work]]).

⭐ **A vendor's status page is the third producer, and it cost this file nothing too**
([[netbird-status-on-wall]], 2026-09-15). That morning NetBird's management service went down:
Gatus reddened and the wall showed the red with nothing about why, while status.netbird.io
already said so. `statuspage-stats` (`hosts/msa2/statuspage-stats.nix`) reads a Statuspage-compatible
page and emits contract records hoststats relays into `jobs`. An open incident is a lane whose host
is the vendor — `netbird · Unavailability of Management service` — walking `investigating ·
identified · monitoring · resolved`: the station it is in orbits and the default note ticks from its
update; a station the vendor skipped reads passed. A resolved incident is finished work: its record
carries `ended`, the vendor's own resolution, and the wall holds it three minutes as `✓ resolved ·
14:02` with every station lit — the collector only keeps the record on the wire, ten minutes
([[hoststats-finished-work]]; until then it drew ten minutes on the collector's own clock).
⚠ The lap is timed from the vendor's resolution and the collector looks every two minutes, so
the lane holds what is LEFT of its three minutes when the resolution is read — as little as
one — and nothing at all when a held read delayed it past them. A
non-operational component draws trackless with its status as
the note, and only while no incident is open on that page — NetBird's incidents name no components,
so the two cannot be joined. No hue by impact: an incident is work someone is on (Daniel).

⚠ **It looks only while Gatus is red** (Daniel, 2026-09-15: *"Gatus is red -> start checking every
2 min. No need to check if everything is green."*). Each 2-min tick while the wall is watched reads
watchpi's statuses first and sends nothing to the vendor while every row is green — so an incident
the estate does not feel never reaches the wall, by design. An unreadable Gatus counts as red: msa2
reaches it over the mesh, which a control-plane outage can take away. A page it cannot read holds its
last reading up to 10 min, then says so in `degraded` (attention's feeds row) rather than drawing an
all-clear. `check.py --scenario netbird` gates the shapes, built by the collector's own record
builders; the gate, the hold and the lap are its unit tests.

⚠ **NetBird's summary carries no `incidents` key while nothing is open** (read 2026-10-01: its keys
were `components`, `page`, `status`). The collector reads that as none open — the page is told by
its `components` list — and anything else in the list's place stays a refusal. Until
[[hoststats-finished-work]] it read the missing key as a document that was not the page: every
Gatus red with NetBird healthy put `status page unreadable (no incidents list)` in attention's feeds
row, and the last open incident resolving, which is exactly the summary that drops the key, could
never become its lap. The fixture that pins it is that day's document.

⭐ **The 3D printers are the fourth producer — the first with a face of its own**
([[probepi-wall]], 2026-10-22; the face, [[printer-lane-room]], 2026-10-23; followed,
[[printer-progress-pace]], 2026-10-23). probepi looks at each Bambu printer over its own MQTT every
15 min while it is idle, and a look that finds a print follows it — stays on the line and takes the
printer's own reports until the print ends (Daniel) — and serves what it saw on its facts port;
`bambu-stats` (`hosts/msa2/bambu-stats.nix`) fetches that every 30 s and emits contract records
hoststats relays into `jobs`. So a print appears up to 15 min after it starts, and from then on its
bar, its layer and its end trail the printer by at most about 40 s, its end as well. A print is a record
whose host is the printer, with one act, `print`: its fill is the printer's own percent (Daniel,
2026-10-22), and its `eta` is the end the printer expects (*"a countdown on the wall is 100% ok for
this. The "end time" of a print doesnt change by much."*). Drawn as a lane that was one station —
a 34px ring at the left of an empty track, the name cut at the who column — and Daniel wanted the
print to have more room (*"While its of course our exact design for everyting else it deserves
more room."*), so every print record names the `print` face (`printFace`), with the layer it is
on. The host keeps the who column; the job's whole name runs where every lane's track starts;
under it the track is one full-width bar at the printer's percent, pulsing while it prints, with
the percent and the time left beside it as the gpu meter's figures (`24 %  1h 32m left`, hours
and minutes); and under the bar the line `layer 13 of 52 · ends 12:22` — the end as the wall's
clock time, its day named when it is not today's. Preparing and paused lead that line with their
word, and so does the step the printer is on while it heats, levels, checks or changes filament —
in Bambu Studio's own words (`STEPS`), `heatbed surface foreign object detection · ends 14:57` —
which stands where `layer 0 of 210` would before the first layer. A finished print is finished work: `ended` is the moment probepi saw the state change, and
the wall holds it three minutes as `✓ done · 22:49`, its bar full and receded; a stopped or
cancelled one laps the same way, crossed — `stopped · 11:23`. An ended print carries no layer:
the printer's is no longer the print's, and the H2D zeroes it at a stop (layer 8 of 102 four
minutes before, 0 at the look that saw it stopped — 2026-10-23). A failed print — and a pause the
printer raised with an error — stays red for as long as the printer says so, its bar full red like
every failed bar: a failure that needs a hand is no lap. The pause is a print still under way, so
it keeps its layer under the bar and its percent as the figure. A printer
whose access code is refused, whose certificate is not its own, or that has no code draws red
`access code refused` (and the like) under its own name, and the first two also say so once on
ntfy (`manamesh-alerts`) — the collector is never demand-gated for that reason. An idle, off or
unreachable printer draws nothing. probepi unreadable holds the last reading up to 10 min — every
landing reboots it — then says so in `degraded`.

⭐ **A print draws its camera's still** ([[printer-camera-on-wall]], ADR-0093's amendments #4 and
#5). While probepi follows a print — the A1's or the H2D's — it takes a still when the look finds the
print, every five minutes (Daniel:
*"3. 5min"*) and when the print ends, grayscale and half its size, so the picture spends no colour on
a wall that keeps colour for alarms (Daniel: *"4. grayscale is good"*). `bambu-stats` fetches it into
`/run/bambu-stills` — RAM, bound read-only into this container — and names it on the print's face:
`still: {cam, src, at, why}`. The page asks this origin for it (`/api/still/<printer>-<epoch>.jpg`, a name
never reused, so the browser keeps it an hour) and draws it at the row's right, 320 px wide (Daniel,
*"4. ok"*): the frame's right edge is where every lane's track ends, the name, the bar and the line
under it end where the frame begins, and the row grows to the picture's height. Under the picture
the camera's line: how old it is, counted here (`camera · 4m ago`), and why a newer one is missing
when probepi or the fetch says so; `camera · no still yet` in an empty frame before the first. A new
picture waits unseen until it has loaded and then fades in over the last — the change is the cause
(`stillin`, armed in the motion pass); one that will not load is said, the picture before it
standing. A finished print keeps its last still through its lap, receded like its bar; a failed
one keeps it, framed red, for as long as it stands; and a still leaves the wall — and msa2's RAM —
with its lane. A printer whose camera is not read draws no frame at all, its bar the whole track.
**The still is the way to its camera live** ([[printer-camera-live-view]]; Daniel: *"If I click a cams
still image on home that cam can already be active"*): a link over the whole frame, picture and
caption, opens the cams page (below) with that printer's camera on — `/cams.html?cam=<cam>`, `cam`
being the camera's name as probepi's cameras go by, which bambu-stats puts on the still — whether the
print runs, laps or stands red, and from an empty frame too.
`check.py --scenario print` draws a running print's still, a lap's, a red one with a miss beside an
older picture, and a camera with none yet, from bambu-stats' own Stills over `tools/still.jpg` — a
picture drawn by hand, never a camera's — and holds each one's link to its own camera.

⭐ **The cameras are opened only while this page is open somewhere** ([[printer-stills-when-watched]],
ADR-0093's amendment #6). Each H2D still freezes a seat watching that camera, so stills are taken only
for a wall someone looks at (Daniel: *"Ideally id only poll if the wall is actually live"*). The
signal is this page's own — the host feed's demand (§demand), any browser's: while `/api/host` was
asked for within its 45 s, `bambu-stats` sends probepi one empty `POST /bambu/demand` per run, and
probepi opens a camera only while it was told within 90 s. So from about two minutes after the last
home page closes no camera is touched, while the print's own progress is read as before; a still that
fell due meanwhile is skipped and its line reads `camera · 47m ago · paused — nobody was looking`, and
when a page opens again the overdue still is on it within about a minute. A page open for two minutes
that probepi's report has not seen is a `degraded` note, `probepi has not seen the wall looked at —
no new camera stills`: no new still will come.

⭐ **A job waiting for the card reads as waiting, everywhere it is drawn.** One job has the card at a
time and a wait behind a long render is accepted (ADR-0083 §4 as amended), so a waiting whisper job
must not draw as `transcribing`: its station waits and the note says `waiting for the card 2m · 1
ahead` — from the wait's own start, `waiting_since`, never the job file's age, which the queue's
heartbeat keeps young. That holds on the unclaimed `whisper · <file>` lane, on a recording session's
transcribe act and its track strip (recording-stats carries the wait in `cur`), on an obsidianai
voice note (hoststats claims the waiting job, so it never draws twice), and on a spoken answer's
`speak` station, whose render waits where the card's lane shows it waiting. The card area lists the
same waiters under the holder.

### the press band — the estate's largest workload

The press takes the TOP of the in-flight zone while a part of it runs, rather than sharing
a lane: it stops every service, backs everything up and reboots the machines one at a time.

**It draws one part's walk** (Daniel, 2026-11-15, [[pi-consolidation]] #36 — ADR-0102's
amendment of that day on what the wall shows of a press; built in #37). The rebuilt press
is three parts, started on different days, and the band shows the one that runs:

- **The head:** `press · part 2 of 3 · stage`, then where the run is — the station's name,
  or the part's own headline where it gives one (`3 of 6 staged`) — how long it has run and
  how long at this station, and at the right the update it carries.
- **Three teeth,** in the spine's idiom: the update's three products — prepared, staged,
  live — each with the time it was made, the one being made lit, and one a run failed to
  make red and taller.
- **The walk:** the part's own stations on one rail, the boxes among them by name, in the
  spans the part names (`build every box`, `services off`). Nine or ten stations where the
  old press had 22, so a node is 46 px and a name reads from the sofa. Under each station
  is one line: what it did and how long it took once it is done; its count, or what it is
  doing, while it runs; why, once it is bad; and what it will take away while it is still
  ahead — `the hub goes blind` at msa2's reboot, `this wall, gatus` at wallbee's. A line
  holds 25 characters at the wall's 1920 px and a longer one is cut — measured with
  `check.py`'s own `cut` on 2026-11-25, which reds a cut line in every band scene — so a
  station's words are written to fit. A station
  that counts fills by its count, one with a usual length by that, and every other lit one
  orbits. Boxes that work side by side each fill by themselves.
- **`now` and `next`:** the part's own sentence where it gives one — without one, what each
  running station is called, or the reasons a run gave for not making its product — and
  the three stations ahead.

**There is no valley.** Until 2026-11-15 the rail dropped a level for the stations where
the services are off, and two for the one that takes the wall. Daniel, at the design
sitting: *"What we do not have to keep is the 'dip' that shows when something is down.
Everything is down once during part three and i already know that."* Those stations are
one named span now, and while a run stands in it the span says when the services are
expected back, as a time on the wall's clock: `services off · back ~23:36`. It is what is
left of the running station by its usual length, and the usual length of every station
ahead that keeps them off; one of them without a usual length, and nothing is said. A
station that has outrun its usual length has nothing left, so the time then moves with the
clock.

**The stations are the part's, and so is every word.** `hosts/msa2/press/walk.py` is the
one home of each part's stations, their order and what the wall says of each. A part moves
its walk there and writes it into its status, and the press's entry on the host feed
(`press`, composed by `feed.py` beside it) carries it as `run.acts`. The page keeps no list
of stations, of boxes, or of the words a part can end with: whether a run ended well is
the entry's own word, `run.ok`. `preview.py` makes every fixture through the same two
files. A copy of the old press's list lived in the page until 2026-10-31, and at a station
the copy lacked the whole band disappeared ([[press-band-hidden-at-landing-bar]]).

**Which run it draws, and for how long** is the one judgement here that is the page's own
(`pressPick` in `app.js`), in this order:

| The entry says | The band |
| --- | --- |
| a hold, carrying the run that stopped | that run's walk, red at its station: `held at <box>`, since when, and under `by hand` the command that lifts it. It **stays** until the hold is lifted — no three minutes, and no run of part 1 takes its place |
| part 2 or 3 in flight | its walk, at once |
| part 1 in flight | its walk once the run has lasted a minute, the page's bar for what counts as load (`LOAD_MIN_S`). Part 1 is started by a hand and often ends within the minute; until the minute, the chip alone says it runs |
| a run that ended, inside its three minutes | parts 2 and 3: always. Part 1: when it ran a minute, or when it did not end prepared — red, however short the run was |
| a run that ended and names no moment for it: one that died | nothing — there are no three minutes to time. Part 1's row and the menu say what became of it |
| a run with no stations of its own | nothing. A walk rides its status under its run's name, and the entry takes no other run's ([[hub-press-band-phantom]]) |

The three minutes are every finished lane's (`DONE_LAP_S`), on the payload's clock. A part
that stopped and left the estate in between — half staged, or held at a box — needs a
hand, and ADR-0081 gives such a failure no lap: the walk that stopped is the picture of the
hold. The old band folded three minutes after a red and left it to the chip.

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

Six behaviours that exist to stop the wall lying. Each rests on what a STATION says of
itself — `down`, `blind`, `wall`, `watch` — and no longer on its place in one ladder:

- **The red storm is explained, not hidden.** Part 3 stops every service on purpose, so
  Gatus reddens on purpose. While a station that says it keeps the services off is running,
  the spine's verdict reads `N down · expected — the press: <the station's own words>` and
  drops the alarm colour. Every red tooth still shows; only the summary is re-captioned,
  and only at such a station — which is how a snapshot before the span and the minutes of
  turning green after it come to be covered: each is a station that says so
  ([[press-own-waits-read-as-faults]]).
- **The attention pane is told too.** At such a station hoststats' `degraded` notes are the
  press's own doing — 13 rows on 2026-08-30, each cut at 34 characters — so they draw as
  one calm row, counted by source. At any other station they are faults, row by row.
- **The blind window.** A station that takes the hub's own box takes the whole wall's feed
  with it, at the biggest moment of the biggest job. The page latches the moment into
  `sessionStorage` *before* the fetches start failing, and only from a station it has SEEN
  running that says it does. A failing poll then draws the walk dimmed under a calm line —
  `the msa2 reboot — the wall is blind until it is back · 2m` — with the elapsed running
  off the local clock. **Past `BLIND_BOUND_S` it turns to alarm with the number attached**:
  an expected absence that could swallow a genuine death of msa2 would be strictly worse
  than saying nothing. The bound is 10 min, 1.7 × the worst window measured on the old
  press from the hub going dark to its first fresh payload (5m46s on 2026-08-30; 2m27s on
  2026-10-31).
- **The band reads its own age.** At any other station, no word for 30 s says so on the
  band (`no word from msa2 for …`), and past the same bound it alarms with the station it
  stopped at. msa2 serves its last payload for about a minute and a half after it returns,
  and both reads keep speaking until a fresh one arrives.
- **The wall's own screen going dark.** The reboot of the box the wall's kiosk runs on —
  wallbee's, a station that says `wall` — takes the page with it, so no latch can speak
  across it and nothing is timed. Part 3 waits a beat before it sends that reboot, and on
  the wall alone the band spends it on a calm line over the dimmed walk: `the wallbee reboot
  — this wall goes dark and comes back by itself in about a minute`. The wall's last frame
  says what is about to happen; the kiosk that comes back loads afresh and draws the walk as
  it stands. Only a page that was up before the station began draws the line, so a kiosk back
  before the press has read wallbee back — it asks every 15 s — keeps the station's own line.
  A workstation's screen stays lit, so it keeps the station's own line too (Daniel,
  2026-11-25, D2 of [[pi-consolidation]] #59; [[press-boxes-after-msa2]]).
- **The watch-tower away on purpose.** The same reboot takes Gatus's pod, and the spine's
  read fails for about a minute. While a station that says `watch` runs, in a run whose word
  is fresh, the spine goes stale under the caption `unreachable · expected — the press: the
  wallbee reboot`, without the alarm colour. It is time-boxed by the blind window's bound
  from the station's own start — past it, `unreachable · wallbee has not come back in 11m`,
  in the alarm hue — and asked of the host feed's entry, every 5 s and every second between,
  never of the estate's 60 s poll, so it turns when the bound passes. A station that ended,
  one with no start to time, or a word gone stale leaves the plain alarm.

**What ends the re-caption is the run's end, as the entry tells it.** A part that died is
told as ended once the entry is written again, and today only part 1 and its reporter write
it — after every ending of part 1's unit, and every thirty minutes. So a part that keeps
the services off has to write the entry at every ending of its own unit, as part 1 does;
that is [[press-backup-and-reboot]]'s to build with its stations.

`check.py` fires every row of the table and all six behaviours, in the scenes named
`band…` («checking a change», below).

**Seen on the real wall once,** on 2026-11-15: a run of part 1 made to end not prepared.
The chip read `part 1 · views` while it ran; the band was opening fourteen seconds after
the run's end, stood red for three minutes from that end, and folded
(`hosts/msa2/press/README.md`, «Proven on msa2 (2026-11-15): a run that did not end
prepared, on the wall»). Every other row is proven in the check alone until its part is
built, and [[wall-holds-first-live]] lists each with what would show it.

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
- **The LANDING is its own strip** — `estate · soak` — the
  delivery tail of the sha the estate is swallowing. It opened with a
  `gate ✓` station until 2026-09-29, when the gate on main got a lap of
  its own and the two said the same thing side by side (Daniel: *"cut the
  first station as its a duplicate"*). Pull and apply are
  sub-poll events on the poke lane (modules/deploy-poke.nix), so `estate` is a
  BINARY cell: lit when this box runs the sha, pulsing in the short gap, red on
  quarantine (`journalctl deploy-apply` in the note) — and a pull genuinely
  overdue (> 2 min behind the FF: a dead poke) warns in words with the 30-min
  fallback tick, never a crawl toward an invented denominator. The soak fills
  a flat 5 min (ADR-0069) from the session's settle clock — the first poll
  that saw the sha applied — then the zone folds to the landed line.
- **A finished pipeline holds a 3-min DONE LAP** (ci-stats v4 `recent`,
  [[hub-ci-done-strips]] — "jobs sometimes land on the dash already 100%
  done"): same strip key as the live walk, so the watched cells complete IN
  PLACE — filled with the whispered `--ok-rest` green (the first green on any
  cell, and it must not outshout live work), note flipped to `✓ passed ·
  HH:MM`; a wall that never saw the walk draws one full green cell. A failed
  pipeline draws its red lap the same way. Since [[hub-finished-lap]] the lap
  runs three minutes from the pipeline's own end (`at`), the rule every
  finished lane shares, not from the page's first sighting. The producer
  already judged the page: canceled never ships, a red buried by a newer
  pipeline on its ref never ships (the rebase respawn guard), and on the
  delivery gate ref only a green ships — **the gate's own lap**, under the
  walk's `gate · <sha>` name; its red stays the red-gate strip's.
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
them onto the stations; the norm is still that job name's median recent
duration, and a job with no usable norm ORBITS rather than invent an estimate. Queued CI moved to the zone too (2026-08-11, the strips redesign):
a pipeline waiting on nixci's serial slots is a quiet strip in place, so queue
depth reads where the pipelines are — the old hollow-dot shelf is gone. ⭐ That
thinning (`.wrow.queued`: 16 px stations, names hidden) is for a lane with NOTHING
walked. A strip that waits AFTER a walk — a recording parked on `notes`, a voice
message between transcribe and reply — is `.wrow.parked`: words dim, shape and labels
stay (2026-08-26, measured on the first live recording; `check.py`'s `recording`
scenario asserts it).

⭐ **A wait act glides to the tick that collects it, never to the moment it became
ready** ([[recording-ingest-eta-honest]], 2026-08-27). Nothing acts at a recording's
quiet point — a timer does, minutes later — so the ingest cell used to reach full and
sit there ("almost full for a solid 5 min"). The collector now ships two moments:
`settle_at` (the quiet point) and `eta` (the ingest timer's next fire at or after it,
read from `systemctl list-timers`); the cell glides to `eta` and the note prints both
(`ingest · settles 20:53 · picked up 20:57`). A fire scheduled BEFORE the quiet point
cannot collect, so the gate is shipped until systemd schedules the next one and the
cell re-anchors once — a backward move on purpose, the honest shape for a deadline
that was not knowable earlier. Same rule for `notes`: while the enqueue poke path is
not live the honest pickup is the next grid hour (`notes · landed 21:02 · scanned
22:00`); live, the pickup is seconds away and no deadline is printed. Since
[[recording-pipeline-pokes]] both waits last seconds on the normal path — these
readings are the FALLBACK path's honesty (a hand-dropped folder, a poke down), which
is exactly when a wall reading matters most. **A job that ran and closed without
taking its file out of `pending/` is named** ([[recording-stats-job-errors]],
2026-09-06): the collector reads obsidianai's closed jobs per pending job-file (`last`
on the notes act) and the strip prints `notes · failed ×3 · <error>` or `notes ·
completed as a no-op`; the degraded note says the same instead of suspecting the
scanner. Four sessions sat on "still not enqueued — scan failing?" for an hour while
the errors were thirty seconds old in the jobs table.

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
(`hosts/msa2/agenda-stats.nix`, 5 min) — Google Calendar, Todoist's due/overdue list
and every Todoist project's open tasks (*the task card's lists*, below).
The calendar carries appointments *and task work*, because Reclaim.ai time-blocks
every ClickUp task onto it; ADR-0044 is why it is ClickUp and not Todoist that feeds
Reclaim (Todoist has no start-date concept). Verified rather than assumed before any of
this was written: **Reclaim writes to the PRIMARY calendar as the user** — 63 events and
468 `reclaim` matches over a 7-day window, and `calendarList` holds no separate Reclaim
calendar — so the collector safely inherits `calendar-agenda.yaml`'s `calendars/primary`.

**Opening the page fetches the day.** Its first fetch is the demand signal (§demand), and
msa2's collector runs on it in under two seconds — but that fetch is answered with the
snapshot from before the run, so the page looks again 2, 4 and 8 s later and stops at the
first other one (the wall waking and a tab coming back do the same). A snapshot younger
than the gate's 280 s wakes no run: a page opened again within five minutes shows the last
look's day, its age in the corner, by Daniel's call (*"speed isnt an issue here"*,
2026-11-23). Until then a tapped agenda showed the day a minute late
([[agenda-fresh-on-open]]).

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

**The task card's lists.** The card shows what is due today or overdue, and a row of
buttons beside the tallies swaps that list for one Todoist project's open tasks — the
only place on the page a task that is not due yet can be read. A ✓ closes a task from
any list, and the three tallies always count the whole due list, whichever list is
shown.

- **Which buttons.** `due`, then every Todoist project that has an open task, in
  Todoist's own order, each with its count. An archived project never appears and an
  empty one has no button (Daniel, 2026-10-06: *"all of them, except archived ones. Is
  more about the tasks, not the project."* — *"Hide them unless there is entries in
  them."*). With no project to switch to there are no buttons at all.
- **`due` is the resting list.** The choice lives in the page's memory only, so a
  reload, a deploy and the wall's return home all come back to `due`; so does a project
  that empties while it is shown.
- **A project is shown whole**, in the order its tasks come due and undated ones last —
  the page scrolls, and the rows past the fold are exactly the ones the due list could
  never show. Rows read `overdue`, `today` or a time, `tomorrow`, then the day
  (`23 Oct`, with the year once it is another one), and `no date`.
- **What a list leaves out is a count.** The due list draws twelve rows and ends in
  `+N more`; until 2026-10-06 it dropped the rest without a word. The feed carries at
  most 100 tasks per project beside the true count, so a longer project ends in
  `+N more in Todoist`.
- **A closed row is let go after two newer snapshots.** The row is struck at the tap
  and held struck until the page has fetched two snapshots newer than the close: the
  first may have been written just before the tap. After that the feed decides again.
  It matters in a project's list, where a recurring task never leaves — it comes back
  with its next date, and a row struck for good would hide that. Counted in snapshots,
  not seconds, because the wall's clock is a Pi's.
- **The feed's two Todoist reads fail apart.** The due list is still its own filtered
  call; the projects and their tasks are two listed reads. If those fail, `projects` is
  `null` — unread, never an empty list — the due list ships, there are no buttons, and
  the card's age reads `todoist-projects down`. A file written by the older collector
  has no `projects` at all and reads the same way, without the fault.

`check.py --scenario agenda` fires all of it in a browser — the taps, a close Todoist
takes and one it refuses, the feed moving on poll by poll, the looks after the opening
fetch both ways (a run that lands between two looks, a feed that never moves) — and needs
no captured fixture, because it builds its feed from today's date.

The kiosk's resting page is the home screen, so any other page **returns home after 60
minutes idle** — the agenda, the board, the cams, and since 2026-11-13 games and status
too (`site/wall.js`; inside a framed page a touch is the frame's, so there the hour counts
from the last touch on the hub's own chrome). Gated on the wall alone — a desktop tab that
yanks itself home would be obnoxious — via `?wall=1` in the wall's kiosk URL (wallbee's;
wallpi's until it retired), stashed in `sessionStorage` so it survives navigation between
hub pages. The other half of that gate lives in
`architecture/wallbee` (`modules/kiosk.nix`; `TraceKotae/wallpi` #8 before it): the **browser** opens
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
stage — or, for a stage of several parallel jobs, one unlinked node per job — full =
complete; a count stays a numeral because a count is not a phase). The pipe had a variant
until 2026-11-15, the **profile**, where the cells differed in HEIGHT to carry a second fact
about the walk itself: the old press's band dropped for the stations where the services
were off, so the run had a silhouette, and where you stood on it answered "can I use
anything right now" before a station name was legible. It went with that band's valley
(Daniel: *"Everything is down once during part three and i already know that"*): the press
band names the span and says when the services are back («the press band», above). Height,
never hue, was its rule: hue stays the alarm channel.
The wagon-and-locomotive rendering of the pipe retired 2026-08-11
(Daniel's call — it now draws as plain strips of cells), and a seventh device —
**the trace**, rate over time — left with the WAN graph the same day; the laws of
both stay in git.

The wall has no mouse, so labwc parks a pointer over the clock at every session start
and nothing moves it away again. `html.nocursor` (`site/wall.js`, every page) hides it until a **real** mouse moves
(`pointerType === "mouse"` — touch must not count, or the first tap restores it for
good). That covers the browser surface, which on the kiosk is the whole screen; the
compositor-side counterpart, for the surfaces this page does not own, is a blank cursor theme on
wallbee (`architecture/wallbee` `modules/kiosk/scripts.nix`, `blankCursors`); wallpi had labwc's
`HideCursor` (`TraceKotae/wallpi` #6).

Type scale follows three reading distances: the band at 3 m, the column legends at ~1 m,
the tables when you walk up and touch it. `site/fonts/` carries five IBM Plex subsets
(~88 KB, OFL — `fonts/LICENSE.txt`) because the wall Pi has no font past DejaVu and this
panel is the product; that is the one thing here that needs `font-src 'self'` in the pod
CSP — **without it `default-src 'none'` silently drops all five back to DejaVu**
(verified in both directions). Dark only, on purpose: no light variant to keep honest.

⭐ **The glyph set is declared in `tools/glyphs.py`, and nowhere else.** It used to be a
`pyftsubset` command pasted into this file, which is a second source of truth that
nothing checks — and it had drifted: it named `U+25CF` (●), `U+25B8` (▸) and `U+25C2`
(◂), none of which was in any shipped file and none of which *could* be, because **IBM
Plex draws none of the three in any face**. Documentation that is authoritative,
unrunnable and wrong at once. So the declaration is code now,
`checks.hub-font-subsets` compares it to the actual bytes, and the comparison is
against *declared ∩ what the source face draws* — pyftsubset silently drops the rest,
so "the file equals the declaration" is never true and would be the wrong question.

* `python3 tools/glyphs.py --verify <ibm-plex>/share/fonts` — the gate's question.
* `python3 tools/glyphs.py --audit docs/tasks` — what a corpus uses that the panel
  cannot draw. Deliberately **not** a gate: `docs/tasks/` changes every session and a
  new character in a task file must never be able to red the estate's merge gate.
* `python3 tools/glyphs.py --subset-command` — the commands, generated from the
  declaration rather than remembered.

The reader's arrival is what made this matter: 416 occurrences of 28 characters in the
live task files were in none of the subsets. Box-drawing and block elements now ship in
**Mono only** (that is where they are used — `<pre>` diagrams — and at a proportional
advance they would not line up anyway), the maths signs ship everywhere, and 16
occurrences of 7 characters still fall back, named by `--audit` rather than hidden. The
six pictographic marks (⭐ ⚠ ✅ ⬜ ❓ 📌) can never be subsetted in — IBM Plex has no
emoji — so `board.js` substitutes each with inline SVG, which is this panel's standing
rule for pictographs anyway.

### the board page (`board.html`)

The **third** full page: the estate's own task queue, on the wall. One collector,
`/api/board` (`hosts/msa2/board-stats.nix`, 5 min, and at the first fetch after a landing),
and the source is a **local
checkout** — `/var/lib/manamesh/repo`, the deploy tree every host already converges
from (`modules/deploy-pull.nix`). No network, no credential, no forge dependency; the
page therefore shows the board the estate is **running**, which lags `main` by the
fast-forward gap, and the source line says so rather than implying it is current.

**Opening the page reads the board.** A tap on the board button is a page load, and its
first fetch is the demand signal (§demand): msa2's collector reads the queue on it in about
a quarter of a second — but that fetch is answered with the board from before the run, so
the page looks again 2, 4 and 8 s later and stops at the first other one (the wall waking
and a tab coming back do the same). A fetch the gate turns away wakes no run: a board read
less than 280 s ago, with nothing landed since, is shown as it is, its age in the corner,
and the first fetch after a landing reads it again (§demand). Until 2026-11-24 a tapped
board showed the last look's board for a minute — once a session closed the night before,
still running ([[board-fresh-on-open]]). `check.py --scenario board` fires the looks both
ways: a run that lands between two looks, and a board that never moves.

**Read-only, and there is no verb anywhere on it.** The hub's two write routes close a
task in Todoist and press the update; this board lives in git and changes by merge
request. A tap opens a task, never edits one.

**What can start comes first** (Daniel, [[board-shows-what-can-start]]: *"ready means - work on
this can start now"*). A row waits while it, or a goal above it, has an open `blocked-by`, a
`blocked-until` that the collector's UTC day has not reached, or is `status: blocked`; a blocker that
has closed is satisfied, and a date that has come is no wait at all — from its day the row is drawn
as one that can start, nothing dimmed and nothing said of the date (Daniel, 2026-11-26: *"if the date
is passed it should become unblocked on the boards"*, [[board-blocked-until]]). The collector judges
the date at every run, landing or not, so the wall shows a date that has come within one of its reads
(§demand). The day is UTC's, the day the tool stamps its dates in, so in Berlin's first hour after
midnight — two in summer — a date that is already today there still waits on the wall (read live across
2026-12-04's midnight, [[blocked-until-first-date]]). Only a goal passes its wait down — a
task's parent that is a task is the work it is part of, and `element-web-outsiders`, blocked by its
own child, would otherwise make that child wait on itself. The collector works this out and puts it
on every row of the payload (`waits`: what it waits on, and the goal it waits through), and the page
orders and dims by that alone:

* in every list — a bucket, an arc's tasks, a task's children — what can start comes first and
  what waits after it, each part in the tool's order; nesting is untouched;
* a waiting row sinks and dims — its name in `--dim`, the rest at half weight — and says beside it
  what it waits on: `waits on house-resolver`, `waits until Wed 2 Dec` — the year too when it is not
  the year the board was read in, and no reason beside it — or `waits on pi-consolidation · through
  press-refinements` for a task whose goal waits;
* the arcs come in four groups, each under a legend: can start now; once its precondition holds,
  since a session's `precondition:` is prose that nothing can read and may hold already; no session
  planned, a goal with no sessions yet or with every session settled that waits on nothing — no
  session of it can start, and its sessions are designed when it is picked up; and waits on other
  work or a date, dimmed, each naming what it waits on. An arc's group is its next session's place
  in the plan (below), and a goal no session is planned for takes its row's — one rule in both
  views. Until 2026-11-30 such a goal had its own wait alone, so one that waited on nothing sat
  under can start now: 18 of the 23 arcs there, beside the plan's 5 ([[board-goals-without-sessions]]).
  `next up` names the first arc that can start now;
* the band counts the **tasks** that can start and the tasks that wait — a goal and a watch are
  rows, not work that starts. The `blocked` count, which counted goals and missed every task
  that waits through its goal, is gone, and so are `front` and `next`, which the buckets' own
  legends count (Daniel).

The README's board keeps the tool's order (`tools/tasks.sh list`), so the page's order is its own,
and the agreement check, which holds the collector's text board to the tool's, never reads `waits`.
A feed from before the field — read in the minutes between a landing and the collector's first run
on the new code — says nothing about what waits, which is not "nothing waits": the page then draws
the board it drew before and the band's two counts read `–`. `check.py --scenario board` holds the
drawn page against the payload in every pass — every waiting row dimmed and named, with the day it
waits for in the page's words, and no other, the order inside every list, the three groups, the band,
`next up` — on a scene of the check's own (`boardwaits`, a goal and a task that wait for a date among
it) whatever the queue holds that day, and on the old feed (`boardv1`). A feed from before `until`
(`board/v4`) names no date, and the page asks for none: the scene's own older rows carry none.

**The plan view: how the queue moves** (Daniel, [[board-shows-what-can-start]]: *"Im imagining a
linechart, only caring about open tasks. closed tasks can be bars"*). A `board | plan` switch under
the band — no new page, no rail item — opens the plan view, whose chart draws the tasks open at the
end of each day as a line and the tasks finished beneath it, on a strip of their own, because a
stock and a flow never share a scale. The bars are per day up to 60 days and per Monday week
beyond; a bin holds only the days inside the window, and a week the window or today cuts short is
drawn lighter, its readout naming its days. Its window is 30, 60, 90 or 180 days, 90 first. Before
the queue opened (3 Aug 2026) the chart draws a recessed well that says so, never a line at zero.
A finger or the pointer on the chart reads out the day, its open count and what was finished.

* **The collector works the series out; the page draws it.** `history` on the feed (`board/v3`):
  the tasks open at the end of each day and the tasks finished as done that day, from the files'
  own dates — `opened`, and `closed` and `status` once a task is in `done/` — so it needs no git
  and nothing stored. Tasks only, as the band counts them; a dropped task leaves the line and draws
  no bar. A day is the file's own date, which the tool writes in UTC. A task opened and closed the
  same day (`tools/tasks.sh stats` counts them) draws a bar and never moves the line.
* **A task the line cannot place is named, never dropped.** `opened` is optional in the tool's form
  and lint checks only a date's shape, so a task with no date, a date no calendar has, or a close
  before its open is listed in `unplaced` and under the chart. An open one still counts in the band,
  so the line ends at the band's count less those.
* **The band's first count is `open`**: the tasks open now, a trend line over the chart's window
  and the change across it. No hue — a rising count is a fact about the queue, not a fault.
* **The view and its window live in the URL** (`?view=plan&days=60`), replaced rather than pushed,
  so the reload a merge sets off leaves you where you were; the reader opens over either view and
  goes back to the one the URL names.
* A feed from before the field has no history, which is not a queue with no past: the chart says
  `unread` and the band's trend reads `–`.

`check.py --scenario board` holds the plan view against the payload in every pass: the switch and
the URL, the line, the bars and the sum at every window, the band's trend, the well, the unplaced
note, the readout, no hue and nothing off the panel — on a series of the check's own
(`boardhistory`, opened on the plan from the URL as a reload does), whatever the queue's own history
holds that day, and on the old feed (`boardv2`).

**The plan: what can start now, and what waits on what** (Daniel, [[board-shows-what-can-start]]: *"it
should show more a "i can start this now" and "this is blocked by that" rather than being an actual
time prediction or "deadline" tool"*). Under the chart the plan view draws every planned session, one
row per goal that has one and one column per step. A column is **order, never time**: a session sits
one column after the session before it in its goal and after anything it waits on, so its column
counts the steps in front of it — no dates, no durations, no window. The first column is **now**, and
nothing that waits is drawn there (below).

* **The collector places every session; the page draws it.** `plan` on the feed (`board/v4`, and
  since `board/v5` every wait says the day it waits for, `until`): each
  goal's running session, then its planned ones in file order — the schedule — each with its column,
  its state and what it waits on; the waits between goals as edges; and a row for each goal no
  session is planned for (`unplanned`, since `board/v6`; below). The page decides no column, no
  state and no order, and joins each session to its goal's row only for its title.
* **Every goal no session is planned for has a row, and no bar** (Daniel, 2026-11-30,
  [[board-goals-without-sessions]]: *"display goals without sessions on the wall and gantt as
  well, just as "without sessions" and with their blocked status"* — the plan is where he starts
  work). Each row says what it waits on, whether it has no sessions yet or every session it had has
  settled, the open tasks it holds — a goal's own, never an epic's — and its priority, his word,
  where a lane says how many wait on it. Those that wait on nothing sit under a legend of their own,
  *no session planned*, between what can start and what waits, front first, then next, then later,
  then by name; one that waits goes last with what waits, saying what. No session is planned, so
  none is drawn and no wait between goals can reach it: a finger on a goal dims it with the rest.
  Until then the plan named those goals in one sentence under its key — 20 of the 44 on
  2026-11-30, 5 of them front, since the goalless tasks were grouped into goals two days before.
  A `board/v5` feed names them only, and the page names them beneath the plan as it did then.
* **Five looks, told by shape and never by hue:** can start now (solid, `--ink-2`), running (solid,
  `--ink`), once its precondition holds (outlined) — prose nothing can read, or an open soft
  `after:`, so it may still have to wait — after the session before it (dark), and waits on other
  work or a date (dashed, `--dim`).
* **What makes a session wait:** for the first, its goal's own wait as its row says it; for any, a
  task of its own that waits on work its goal's earlier sessions neither hold nor already wait on, or
  is `status: blocked` or holds a date still ahead that no earlier session already waits for. A wait
  on a goal places the session after that goal's last planned session; on a task, after the last
  session of each goal that holds it. A soft `after:` sets the column and never makes a session wait;
  a running session is in the first column whatever its goal waits on.
* **Nothing that waits is in now** (Daniel, 2026-11-26: *"currently tasks blocked by a date are shown
  in the "now" column. by definition thats incorrect"*, [[board-blocked-until]]). A wait the plan
  cannot place after other work — a date still ahead, work no session holds (a task in no session, a
  goal with none), a hand-set `status: blocked` — is one step in front of its session, never a column
  per day: the session sits one column after now and names what it waits on, and the sessions after
  it, and whatever waits on it, move along. No line is drawn to it: nothing is drawn where its wait
  stands. From a date's day the date is gone and the session sits where the rest of its waits put it,
  drawn as if it had never waited — in now when nothing else stands in front. Until that evening a
  date moved no column, so a goal whose next session waited only for a date sat in now.
* **One rule in both views** (Daniel, session 4 of the goal). A goal's place is its next session's:
  it waits when it, a goal above it, or a task of that session waits on open work, and the board's
  arcs group by the plan's word for it. Until then `quiet-hours-removed`, whose own row waits on
  nothing while its first session's task waits on `pi-consolidation`'s work, sat among the arcs that
  can start once a precondition holds while the plan drew it waiting.
* **The rows' order:** the goals others wait on first, with how many (`2 wait on it`), then by name;
  what waits last, under its legend, dimmed. Every wait between goals is a faint line; a finger or the
  pointer on a goal brightens its own and its soft `after:` (dotted), dims every goal it shares none
  with, and the readout says what the session is, why it sits where it does and what it holds. A tap
  on a goal's name opens its file in the reader. On a phone the names keep a narrow column and the
  plan scrolls sideways beside them.
* A feed from before the field has no plan, which is not "nothing is planned": the plan says
  `unread`, and the arcs group by the rule the page used before it. A landing that changes the
  collector shows it for up to 280 s: the checkout moves before msa2 switches, so the old code reads
  the new tree, and the gate holds that read until it is 280 s old (§demand) — 294 s on the plan's own
  landing, 2026-11-25.

`check.py --scenario board` holds the drawn plan against the payload in every pass — the rows in the
payload's order with their counts, legends and links, every goal no session is planned for in its
group with its priority and its line, every session in its column and state, nothing
that waits in now, each name on its own row of bars, the lines, a finger on a goal, the sum, the key,
no hue, nothing off the panel — on goals of the check's own (`boardplan`, and its goals with no
session planned: one with no sessions yet, one whose every session has settled, one that waits),
whatever the queue holds that day, and on the old feeds: `boardv3`, with no plan, and `boardv5`,
whose goals with no session planned are named beneath. `boardwaits` brings two such goals to the
arcs, one under their own legend and one with what waits.

It adds **no device**. A goal's sessions are an ordered walk, so they draw as the
**pipe** — the same `.cistage` + `.node` + `.rlink` object the press ladder and the CI
lanes use, reused verbatim. A priority bucket is *not* a walk (what can start first inside the
bucket, then what waits, with no order between rows), so it draws as plain rows with **no rail at
all**. One idiom, two meanings, and the difference between "a sequence" and "a list" is legible
without a legend. What it does add is a **reader**: a document, which this panel has
never had, and the one place on the wall where prose is the point.

Five things the page will not do, each of them a law it would otherwise break:

* **A queued row draws no mark.** 78 of 79 live tasks are queued (measured
  2026-09-06), so a glyph on every row is 98 % noise carrying no information. Only
  active, blocked and dropped draw a node — the resting page stays as colourless as the
  home screen. `check.py`'s board pass asserts the ratio.
* **The walk is not a prefix.** `taskboard-schedule` is #1 done, #2 planned, #3 done —
  session 3 was taken out of order once its precondition was met five times over. Each
  link is coloured from its **own two endpoints** (the station behind it settled, this
  one reached), never filled from the left, so a hole in the middle stays a visible
  hole. Forced red once with a prefix fill: it drew a green link into a session nobody
  had started.
* **What waits dims; it never takes a hue.** `waits on …` is `--dim`, never `--warn`: hue is
  severity, and a waiting task is a fact about the schedule, not a fault. `check.py` reads the
  computed colours back, since a dropped rule keeps the class and loses the look.
* **A goal with no sessions draws no track.** *Intent before decomposition* is a
  legitimate state and the absence is the fact; an empty rail would read as stations
  that failed to load. In the plan it draws no bar for the same reason: its row says
  *no sessions yet* under its legend.
* **Two clocks, kept apart.** The legend's `age` is the **collector** — has anything
  read the queue recently? The source line is the **board's own commit** — how old is
  the work state? A board unchanged for three days is fine; a collector silent for
  three days is broken. Conflating them into one number would make both unreadable.

⚠ **The checkout is on NO BRANCH, and asking git for one gets the string `HEAD`.**
`deploy-pull` pins the tree with `checkout --force --detach <sha>` on purpose, so
`git rev-parse --abbrev-ref HEAD` is answering correctly — the question was wrong. The
page shipped with it and the wall's source line read `HEAD 00744ec` for its first
eleven minutes, on the one line whose whole job is naming where the board came from.
The branch name now comes from the same declaration that gives the collector its repo
path (`manamesh.deployPull.branch`) and is **verified** before it is printed: only if
`origin/<branch>` resolves to the checked-out sha. A tree parked anywhere else reports
`ref: null` and renders `detached <sha>` — visibly different, and honest. Claiming
"deploy" for a tree that is not on deploy would be precisely the silent lie this line
exists to prevent.

⚠ **"Could not look" is not "nothing there."** If the checkout cannot be read, the
collector re-emits its **last good payload** with `source.error` set and `collected_at`
untouched, so the page's own staleness marker fires. A first run that has never
succeeded writes `collected_at: null` and `counts: null`, which the page renders as
`unread` **plus the reason** — never as an empty queue, which would say "there is no
work" and be a different, false claim. The `boardunread` scenario exists so that state
can be looked at on a healthy estate.

**The reader is an AREA, not a row that grows.** The longest live file is 428 lines and
the bodies total 398 KB; no expanding row holds that without pushing the board off the
panel. So the board area closes and the reader opens — the press band's own gesture.
The open task lives in the **URL hash**, because this page reloads itself whenever its
own files change (any merge lands one) and a JS-only state would close the reader
mid-sentence on somebody else's merge. Prose takes a **measure** (~940 px; 1828 px of
14 px text is ~230 characters a line, which nobody reads) and the space beside it takes
a section index built from the file's own `##`/`###` headings — free, because the
renderer has already parsed them. Every fetch repaints the open task, since its body may
have changed, and **leaves the reader where it was**; only opening another task starts at
the top. Until 2026-11-24 every repaint went to the top, so a long file jumped back to its
first line at each minute's poll; the board pass holds both, through a fetch and onto
another task.

`[[wiki-links]]` are the reader's whole navigation: on 2026-12-03 the live task files held
2,739 of them across 660 distinct targets, of which **416 are closed**. So a dead link
would be the common case, not the rare one — the chronicle rides a second route,
`/api/board/closed` (9.1 MB, 814 closed tasks that day), fetched **lazily on the first
follow and never again**. It logs demand to the **same** `board.log` the board's poll
does: one feed, one TTL, one collector, so following a link can never find the collector
gated off by a board nobody polled recently. The collector writes that file only when a
closed task has changed, and its line in the journal ends `chronicle written` or
`chronicle unchanged`; so its ETag, which nginx makes of mtime and size, holds between
closes. The page fetches it once anyway — what the rule spares is msa2's disk: until
2026-12-03 the file carried the time of each read, never matched the copy already there,
and every read wrote all of it again ([[board-chronicle-rewritten-every-run]]).

**Two parsers, and a machine that keeps them in step.** `tools/tasks.sh` is the board's
one tool, and the ladder said to reuse it — but this page ships every task file's body,
398 KB of arbitrary markdown, and JSON-escaping that in POSIX awk is a trap, not reuse,
inside 789 lines of bash+awk that `tasks-lint` gates `advance-deploy` on. So the
collector is Python and reads the files itself, and `checks.board-stats-agreement`
diffs its rendered board against `tools/tasks.sh list` **byte for byte** on the same
tree. A drift reds the gate rather than showing up as a wall that quietly disagrees
with the tool about what work exists. It was forced red once, with a `later` default
that stopped matching: five rows vanished from the page and the check named all five.
The tool lives in estate-lib since 2026-10-30 (ADR-0096) and the collector here, so a change to
what the board draws lands there first, and this repo takes it in a merge request of its own
ahead of the next press: the pin, the board regenerated and the collector's copy together. A
press that gets there first goes red on it, at `tasks-lint` and at this check.

### the cams page (`cams.html`)

The printers' cameras live, on the rail as `cams` ([[printer-camera-hub-stream]], ADR-0093's
amendment #8; [[printer-camera-live-view]]): a top bar with a button for every camera probepi hands
msa2 turns each one on and off, and the cameras that are on stand one under another, each on a canvas
with a caption — whose camera, why it shows no picture, its rate.

- **Only on demand** (Daniel: *"only on demand (e.g when clicking the screenshot"*): a camera streams
  only while its button is on and the page is shown. Each browser remembers which were left on, and a
  browser that remembers none starts with every camera off — the wall's forgets at every boot, its
  profile being RAM (architecture/wallbee `modules/kiosk/scripts.nix`, `$XDG_RUNTIME_DIR`). A print's still on the home page opens
  the page with its camera on, `?cam=<name>` (several may be named), leaving the others as remembered;
  the page then drops the link from its address, so a reload shows what the bar says.
- **The moving picture on top** (Daniel, after session #9's page: *"reverse the sorting with the h2 on
  top (because its better quality)"*, and *"1. agree"* to the rule): video above pictures, otherwise
  by name — so a camera that joins later falls into place, and no list of cameras is kept anywhere.
  probepi lists them by name alone, which is why the A1 stood first.
- **As large as it fits** (Daniel: *"3. yep as big as it fits."*): each camera as wide as the column
  unless the picture and its caption would then be taller than the screen, and then as tall as that,
  centred — the H2D's 1680×1080 draws about 1420×910 on the wall. The bar stays at the top while the
  cameras scroll under it. `--camsfixed` (app.css) is what stands above and below the first picture.
- **On the wall, an hour without a touch goes home**, as the agenda and the board do — here because a
  camera left on would stream all evening: the H2D decoded on the wall's Pi (what that costs is in
  §what the Pi actually costs), its print's still waiting, a seat watching it nudged at every
  hand-over.

⭐ **The browser decodes; nothing on the estate does** (Daniel, 2026-10-24: *"we can go with A"*).
probepi hands msa2 each camera as the printer sends it (ADR-0093's amendment #7), and
`bambu-cams` on msa2 (`hosts/msa2/bambu-cams.nix`) holds the one connection to each camera for every
viewer, handing each page the same records: the H2D's H.264 access units with their RTP clock, the
A1's JPEGs, and a line of words whenever no picture comes — the camera opening, what probepi answered,
when it is asked again. `cams.js` decodes the H.264 with WebCodecs and draws each picture on the
canvas, the JPEGs as they come; so the page needs no `media-src`, only the `connect-src 'self'` it
always had. The hub's nginx reaches `bambu-cams` the way it reaches imagegen-control — a socket in
`/run/bambu-cams` bound read-only into this container — and the stream route hands each record on
unbuffered.

⭐ **Half a second behind the camera, and never more.** A picture is drawn `DELAY_MS` after the
freshest arrival its own clock implies — the buffer Daniel watched in session #6, which rides out the
gaps of up to 400 ms measured from msa2 — and the base is re-learnt every ten seconds, so a camera
clock that runs slow cannot drift the pictures late. A picture that comes too late is passed over
rather than waited for: a stall freezes the picture, and then it is live again. A page that joins gets
the key frame `bambu-cams` keeps and every unit since, in one burst, and shows only the newest of them
— a picture at once rather than at the next key frame.

What it holds to, and where:

- **One connection per camera, however many watch.** probepi gives one session per camera, so the
  sharing is msa2's: a second page joins the open connection. `bambu-cams` hangs up on probepi ten
  seconds after the last viewer leaves, so a reload keeps the camera — every open and close of the
  H2D's nudges a seat watching it — and a camera nobody watches is not open.
- **A hidden page lets go**, the hub's rule (§demand): `cams.js` closes its streams on
  `document.hidden` and asks again when shown.
- **A viewer that falls behind skips to the next key frame** in `bambu-cams`, and never slows the
  camera or the other viewers — probepi takes msa2 for gone after ten seconds without a read. A
  machine whose decoder falls behind does the same in the page.
- **No picture is said, never blank**: the caption carries `bambu-cams`' line — `h2d: probepi
  answered 503 Service Unavailable: h2d: the reader kept the camera for 25 s — asked again in 2 s` —
  or the page's own (`connecting`, the hub's refusal). No Gatus row and no ntfy (ADR-0093's amendment
  #2); a fault of `bambu-cams` fails its unit, which `hosts_msa2` counts.
- **While a camera plays here, its print's still waits**: probepi's reader skips a still that falls
  due while the live one runs, and the print's caption on the home page reads `camera · 3m ago ·
  paused — watched live` until the next one.

Each figure carries its counts as data attributes, refreshed every second — `drawn`, `decoded`,
`late` (passed over), `skipped` (waited out for a key frame), `pictures` (JPEGs) — which a headless
browser reads to say how the page played: `cams.html?cam=h2d&cam=a1` turns cameras on for it.
`check.py --scenario cams` drives the page over three cameras standing in for bambu-cams' list
(`preview.py`'s `cams`, a picture drawn by hand): the bar's order, every camera off when nothing is
remembered and none asked for, a button turning its camera on and off, the browser keeping it across a
second load that comes in the way a still does, and each camera fitting the screen whole. Ops, from
msa2 and from a seat:

```sh
journalctl -u bambu-cams -b                      # every session of a camera and why it ended, every viewer
curl -s https://hub.manamesh.org/api/cams          # the cameras, from a seat in acc_hub
curl -s https://hub.manamesh.org/api/cams/h2d | head -c 9 | od -c   # the first record's head: S, then H
```

### checking a change (`tools/check.py`)

`preview.py` serves the page and you LOOK at it. `check.py` drives the same server and
MEASURES it, because the two failures that reached the wall on 2026-08-23 were both
invisible to a screenshot of a healthy estate — geometry, not data:

```sh
python3 app/hub/tools/check.py --fixtures /tmp/fx           # every scenario
python3 app/hub/tools/check.py --fixtures /tmp/fx --scenario storm
```

From an agent session on NixMain, run it with `env -u LD_LIBRARY_PATH`: the `claude` wrapper puts an
alsa-lib built on a newer glibc first on that path, and a chromium of NixMain's own nixpkgs dies loading
it before it draws anything (`GLIBC_2.43 not found`, measured 2026-12-03).

Two passes run only on `--scenario all`, because both ask about the whole page rather
than one tile, and both dump the DOM instead of reading the probe:

- **`pressclose`** — the one pass with motion LEFT ON. Everything else forces reduced
  motion, which sends `setArea` down a direct `classList.toggle` with no gesture and no
  timer; this asserts the band is actually `.hidden` once a run ends (see the fold
  section above for the stall that earned it). Assert the SETTLED state, never the
  frames.
- **`no-nan`** — no scenario may render the string `NaN` anywhere. A class assertion, not
  a tile's: `NaN` on the glass means a number went through a path that could not tell
  *absent* from *wrong*. `agoStr` guarded `s == null`, which is false for NaN, so seconds
  handed to a function wanting an ISO string printed `NaNd ago` on the cleanup chip for
  as long as it existed. `ageSeconds` now returns `null` for unparseable as well as
  absent — the same answer, *no answer*, which every caller already handles.

It asserts what the head is FOR, at every scenario: the teeth keep two thirds of the
spine row, the verdict stays inside its plate and level with the greens, the spine stays
a strip rather than becoming a paragraph, the minute rule is clock-wide, the nine rings
share one row and fill it (dead air bounded — a changed gap that nobody re-solved shows
up here, not on the wall), the pane row's three states hold, and the update tile keeps
its affordance in its note. Exit 0 or 1, with the measured numbers printed.

It drives **the press's menu** for real, nine scenes (`pressmenu…`), each fed an entry the
press's own `feed.py` composed: one tap on the tile opens it and leaves the tile exactly as
it was — its severity included, the old two-tap's regression, kept; a row that would not
start arms nothing, its button forced open included; the first tap on a row that would
start arms that row alone, and the second asks the hub for exactly that part. The harness
answers as the scene says — a start, the part's own no, a daemon's fault, its own plain
501 — and logs what it was asked, so "nothing was asked" is read off the harness and not
off the page. Two more passes read the menu's clocks: an armed row left alone lets go
after five seconds with nothing asked, and an untouched menu closes after thirty. Fourteen
ways the menu could go wrong were each made once in `app.js`, and each failed a pass.

It reads **the chip** in thirteen scenes (`chip…`, `update…`), one per thing the tile can
say, each fed an entry the press's own `feed.py` composed from a state folder the scenario
made — a status, a walk moved by the press's own `walk.py`, and `stands.json` in the shape
that file reads: its hue and no other, its reading, its note and its age chip against the
entry; that neither line is cut; that `tap for the menu` is whole even in `chipsqueezed`,
where a red neighbour has taken the room; that a red tile grows and any other keeps a
resting tile's width; and that it takes a tap in every state. Twenty ways the chip could
go wrong were each made once in `app.js` or `app.css`, and each failed a scene — but for one,
a clause no entry the press can write would ever switch off, which was taken out instead.

It reads **the band** in the scenes named `band…`, each fed an entry composed the same way:
a status per part with a walk the press's own `walk.py` made and moved, `stands.json`, and
for a hold the run it carries. Every scene that opens the band holds the walk against the
entry — every station by name and in order, each in the state its part wrote, on ONE level,
46 px wide, the station's own line under it and none cut, the lines on one level too; the
spans; the three teeth. Then each scene holds one thing:

| Scenes | What they hold |
| --- | --- |
| `bandpart1`, `bandshort` | part 1 after its first minute, filling by its usual length, and before it — shut, the chip saying it runs |
| `banddone1`, `banddone1short` | the three minutes of a part 1 that ended prepared after a long run, and none after one of seconds |
| `bandfailed`, `bandfailedover`, `bandcrashed`, `banddied` | a part 1 that did not end prepared: red inside its three minutes however short it was, gone past them; one that crashed with no station gone bad, red on the press's own word; one that died, which draws nothing |
| `bandpart2`, `bandhalf` | part 2's boxes side by side under the part's headline, each filling by itself; and half staged — a hold, which stays |
| `bandpart3`, `bandnoback`, `bandlate`, `bandcount`, `bandup` | the span where the services are off: the time they are expected back, the reds explained on the spine and in the attention pane; nothing said with one usual length missing; the time moving once a station has outrun its own; a station that counts; and past the span, where the same reds are faults again |
| `bandblind`, `bandoverdue`, `bandquiet`, `bandquietover` | the blind window and the band's own age read, each calm and then past its bound — one poll, then a hub that answers 502, the second pair on eleven minutes of virtual time |
| `bandwall`, `bandwalldesk`, `bandwallback`, `bandwallrefused`, `bandwallreturned` | wallbee's reboot about to be sent, its station begun after the page loaded: on the wall the calm line over the dimmed walk, on a workstation the station's own line and no calm line; and on the wall once wallbee is back, its reboot refused, or the station begun before the page loaded — a kiosk back before the press read wallbee back — no calm line. The wall scenes load with the kiosk's `?wall=1` (`WALL_SCENES`) |
| `bandwatch`, `bandwatchover`, `bandwatchturns`, `bandwatchnone`, `bandwatchquiet` | Gatus answering once and then 502 while the host feed goes on: the caption the press's while wallbee's station runs; the alarm with the number past the bound, and turning to it on the host feed's beat when the bound passes after the estate's last read; the plain alarm at a station that does not take Gatus, and when msa2's word is stale |
| `bandheld`, `bandheldrun` | a hold at a box, forty-two minutes old and still there, with the command that lifts it; and the same under a part 1 seven minutes into its run |
| `banddone3`, `banddone3over` | part 3 ended live, all three teeth made, and gone past its three minutes |
| `bandother` | a walk under another run's name: the entry takes none of it, and nothing opens |

All of them run in the far zone (below), since the band shows three kinds of time: when a
product was made, since when a hold stands, and when the services are expected back.
Fifty-six ways the band could go wrong were each made once — in `app.js`, in `app.css`
or in the press's `feed.py` — and each failed a scene.

⭐ **A check picks its subject from the capture, or brings its own — never names one.** Two
checks named theirs and went stale on a page that was right. `stormgroup` reddened the
`deploy` group and asked for `all in deploy`; the board's reader pass opened
`hub-press-optics` for its eight fenced blocks. The Pis' retirement left `deploy` with four
rows, which the verdict names one by one, as it should; and that task's file was rewritten
without its blocks, and then closed. Both then failed on untouched `main`, and nothing said so
until a session ran the whole pass by hand on 2026-11-15, because this tool runs in no gate
([[hub-check-two-reds]], [[hub-render-gate]]). Now `stormgroup` takes down the smallest group
with MORE rows than the verdict names and `stormnamed` the largest with that many or fewer, so
the two pin the page's number from both sides. A capture that holds no such subject FAILS the
check, by name: a scene that could not be set is not a scene that passed. Where the question is
about the page rather than the estate, the check brings its own subject: the reader's
assertions ask whether a fenced block draws in the panel's mono face, a mark as SVG, a link as a
control, and they open a specimen of the check's own, which `boardreader` adds to the captured
board (`READER_SPECIMEN`, `tools/preview.py`). They took the live task with the most fenced
blocks until 2026-11-25, when one live file in 238 had any ([[check-board-mono-subject]]). The
board's passes also run alone, `--scenario board`.

⭐ **The menu's passes run in a browser set to another zone** (`MENU_TZ`, Kiritimati,
fourteen hours ahead of UTC), and hold every time the menu shows to the wall's clock. The
page shows its times in `TZ` because the wall's own box runs in UTC; a time that asks the
browser instead reads right on a workstation in Berlin — where this tool is run — and wrong
on the wall. The menu's first cut did exactly that, and it was read on the wall, not here
(2026-11-15). A new time on the page wants the same treatment: its pass in a zone that is
not the wall's.

It also asserts the **status node and its rail**: every link runs centre to centre (the
check that catches a link box the viewBox silently sized to 1700 px), a link's ends sit
on the node centres it claims to join, a running arc never closes and an unstarted one
draws nothing, and a resolved station RESTS as its glyph with no animation needed to reveal
it. The band's scenes pin a part's run at one station, so the walk itself is assertable.
`reel` could not do that job: it walks a part on a wall clock, so a gate keyed on it would
pass on some runs and fail on others.

The OFF branch of the same area is asserted too — `bandshort`, `banddone1short`, `banddied`,
`bandother` and the scenes past their three minutes each hold that the band is shut and no
walk is drawn. That is an existence question, not an effect, which is why a DOM dump can
answer it without flaking. The class is [[hub-press-band-phantom]]: on 2026-08-24 a
finished run of the old press, plus a unit that no-ops on every activation, opened the
whole band for one poll — the dump then reported `bandHidden=False`, 18 stations drawn and
the update tile reading `running`, which was Daniel's sighting reproduced numerically.

⭐ **One pass drops `--force-prefers-reduced-motion`, and it asks a different KIND of
question.** Everything above measures a SETTLED page and must, because
`--virtual-time-budget` does not drive the animation clock: the dump lands at a random
point in every transition and the same assertion passes or fails on machine load. So the
motion pass does not ask "did it move" — it asks **"is the rule there at all"**, reading
`animation-name` and `transition-property` back out of the rendered page. That is exact,
it is not flaky, and it is precisely the check that would have caught the two rules that
vanished silently on 2026-08-23 (a malformed comment that swallowed the FLIP rule; a
doubled timing function in one shorthand, which Chromium drops outright). Its mirror runs
in every ordinary pass: under forced reduced motion every one of those animations must
read `none`, so the quiet branch is measured too.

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

**`off-button-rig.py` drives the estate's off button**, the third tool over CDP and the one
that touches. The page and the wall's program are the real ones: `preview.py` serves the site
under the pod's policy, and wallbee's `estate-off-button` runs as it does on the wall, told
that the preview is the hub. What stands in is what must not happen on a desk — the
program's login to forgebee and its stop of Gatus are scripts that write a line each time
they run — and `kiosk-screen`, so the wall can go dark. It fires every way out of the
question and of the count and reads, half a minute later, that no start went out; then the
count run out, one plain `POST`; a start forgebee refuses; a box that does not answer; and
markup in the box's words, shown as text. Its waits are the page's real ones, so a run takes
about seven minutes. It gives Chromium an environment of its own, for the reason below. The
line to run it is in its docstring; it needs wallbee's repo beside this one.

⚠ **A browser that never started looks like a page that threw**, so the check now says
which: `the browser exited 1 before it drew anything — its last words: …`. Met 2026-10-06 on
a workstation shell that exported `LD_LIBRARY_PATH`: the pinned chromium died on a glibc it
did not ship with, on every scenario, unmodified main included. `env -u LD_LIBRARY_PATH
python3 app/hub/tools/check.py …` is the run that works there.

### a picture of the real wall

What the page draws on the wall's own panel is read off wallbee's kiosk session, whose
compositor offers screen copy. It is a read: nothing on the box changes and nothing on the
screen is touched.

```sh
ssh daniel@wallbee 'U=$(id -u kiosk); sudo -u kiosk env XDG_RUNTIME_DIR=/run/user/$U \
  WAYLAND_DISPLAY=wayland-0 HOME=/tmp/kiosk-shot-home \
  nix --extra-experimental-features "nix-command flakes" run nixpkgs#grim -- /tmp/wall.png'
scp daniel@wallbee:/tmp/wall.png . && ssh daniel@wallbee 'sudo rm -rf /tmp/wall.png /tmp/kiosk-shot-home'
```

`grim` comes from the nixpkgs wallbee's own system is built from, which its registry pins,
and is fetched into its store the first time: the first picture, on 2026-11-17, was there
about ten seconds after the command, the fetch among them. It is the whole screen, 1920 ×
1080. **A screen that is off gives no picture, and `grim` never says so**: it waits for a frame
the compositor does not send while the output's power is off — on 2026-12-03 it waited thirteen
minutes before it was stopped. Read the screen's power first, on wallbee, `curl -s
http://127.0.0.1:8734/v1/screen` (`"power": "on"`), and bound the call (`timeout 40`). `wlrctl` and `wtype` from the same
nixpkgs give that session a pointer and keys, and a tap made so is a touch at the wall
([[wall-page-silent-off-home]]'s Log) — an action there, where a picture is not. The kiosk
itself is wallbee's (`architecture/wallbee`, README «The wall»).

### previewing a change (`tools/preview.py`)

This page has now shipped visibly broken to the wall twice for the same reason — the
local preview did not behave like the pod (#767 decoded the sops secrets on the way in;
#769 sent no CSP, hiding that `style-src 'self'` **drops parsed inline `style="…"`
attributes**). So the harness is committed rather than rebuilt from memory each time,
and it lifts the CSP **out of `container.nix`** instead of copying it:

```sh
for r in host omada estate agenda; do
  curl -fsS https://hub.manamesh.org/api/$r -o /tmp/fx/$r.json; done
python3 app/hub/tools/preview.py --fixtures /tmp/fx --scenario gate
nix build nixpkgs#chromium   # brave's background services stall headless screenshots
result/bin/chromium --headless --disable-gpu --no-sandbox --hide-scrollbars \
  --window-size=1920,1080 --virtual-time-budget=5000 --enable-logging=stderr \
  --log-level=0 --screenshot=shot.png http://127.0.0.1:8099/
```

A port another server already holds is refused, named with the process that holds it —
the bind fails, and a browser sent there reads that server's page: on 2026-08-23 another
session's fixtures, read as this one's ([[preview-port-collision]]). `--port 0` takes a free
port, and the line `serving … on http://127.0.0.1:<port>/` names it once it is held.

Four scenarios exist to produce STATES THAT BREAK LAYOUT rather than states that look
interesting: `storm` (61/61 red — the shape a reboot round puts on the wall, and the one
that broke the spine on 2026-08-23; note `stress` reddens three probes and never came
near it), `stormgroup` and `stormnamed` (one group entirely down: one of more rows than the
verdict names one by one, and one small enough to be named), `updatestale` / `updateoverdue` (the
estate eight and fifteen days from its last update, the update tile's yellow and red
ageing; `updateseed` is the fifteen days before the rebuilt press has gone live once, which
stay yellow). They are what
`check.py` below asserts against.

⭐ **`reel` is the only scenario that MOVES, and it was the precondition for the whole
motion language.** Every other scenario is a still life, and a still life animates
exactly once, on load — so no transition and no judgement about one was possible at all.
It walks a lap of the estate at five seconds a beat, off the WALL CLOCK (routes poll at
5/30/60 s, so per-route counters would desync), and every route it serves re-stamps its
own `collected_at` — payload-driven staleness greys the whole panel within ~15 s, and
everything after that is a screenshot of the stale state rather than of the motion.

⭐ **A moving fixture must emit plausible PROGRESSION, not just plausible states**, and
this is the trap that cost the most. The reel's first cut gave each gate stage one beat
with a jittered elapsed; the renderer derives fill from elapsed/median, so a stage
appeared at a random fraction and was done before the next sample (95 %, 21 %, 57 %).
That is not slow test data — it is test data that *cannot* be smooth, and chasing it in
the renderer means tuning the page to hide a lying fixture. A still life makes motion
unjudgeable; a jittering one makes it **misjudgeable**, which is worse, because it looks
like evidence. Fixed to the real shape (~16 s per stage, three beats): 19.3 % → 91.1 %
→ 95 % → done.

`bandpart3` is `reel`'s opposite and exists for the check: it PINS a part 3 at kopia's
reboot, so the walk is a fixture rather than a beat — the span where the services are off,
a running station and the stations ahead on one screen, the same every time.

⭐ **`jobs` is the contract's own gate** (ADR-0081) and it is built the way the band's
scenes are —
one fixture, one rule per record, the same every time. Six producers this page has no
code for, one per rule of the bar law: a kopia snapshot at 3 of 4 (counted work), a nix
build 2 h into a 30-minute median (the 95 cap, deliberately overrun), a soak halfway to
its deadline, a kestra flow with no numerator at all (it must orbit), a record with no
acts (a lane, no track) and a record with **no host** (it must draw `?`, never msa2).
Reduced motion is what makes it exact rather than flaky: `setArc` writes `100 - fill`
straight to the style and takes no transition branch, so the arc offsets are read back
as numbers. Every assertion in it was forced red once against a deliberate break before
it was trusted.

⭐ **`print` is the first face's gate** ([[printer-lane-room]]). bambu-stats' own `run()` reads one
probepi report — the H2D printing, the A1 just finished, a third printer paused by an error, a fourth
preparing on a step of its own — and the page draws what it emits, beside a record that names a face
this file does not know. It asserts the room as the eye reads it: the whole name uncut where the
track starts, the bar and its figures spanning the track every lane has, the bar at the printer's
percent, the figures and the line under the bar, the lap and the standing red, the step where layer
0 would stand ([[printer-progress-pace]]) — and that the unknown face is the ordinary lane. Each of
its assertions went red once against a deliberate break, in the page, the stylesheet or the
collector.

⭐ **`load` is `ends`' sibling for msa2's timers**, and it is built the same way: no row in it
is written by hand. `preview.scenario_load` hands hoststats' own parsers the two outputs
systemd gives the collector — the timer list and each unit's record, in systemd's format —
and the page draws what they emit. Seventeen units on one screen: declared load that ended
clean, failed and is still running; the cache builder after a failed build; units nobody
declared, on both sides of the minute, running and ended; plumbing that ran long; a skipped
start; a unit systemd does not know; and three backups, one of them failed, one outside its
three minutes. It asserts both panes — which rows expected load announces and which lanes
the zone draws — and both as *nothing else*: a plumbing row that leaks draws under whatever
label its map entry has, none, and a check that looked for it by name passed over it (found
by breaking the rule on purpose). `loadrun` is the one case a still life needs twice: a
backup still running beside one that just failed must be one live row, not a lap. Twenty-nine
deliberate breaks were run against the pair and the collector's tests, one at a time, and
each went red at the check named for it.

⭐ **`ends` is built by the collectors themselves** ([[hoststats-finished-work]]). It asks how
every producer behind hoststats ends — a message answered and read aloud, a reply that failed,
a voice note that got no answer, a briefing without its reading, a render done and one
failed — and none of its records is written by
hand: `preview.py` builds obsidianai's and the speech portal's queues from their own
migrations and runs hoststats' own producers over them, so each assertion reads producer and
page together. A producer that changes what it ships, or a page that reads it differently,
fails here by name; a hand-copied fixture would have kept passing. It also holds work that
ended 200 s ago and is still on the wire, which must draw nothing — the fixture refuses to
build if the collector has stopped carrying it. Every assertion in it went
red at least once against a deliberate break before it was trusted — breaks in the page and
breaks in the collectors, each seen through this scenario. It needs the repo beside it: the
two migration directories, `hosts/msa2/hoststats` and `hosts/msa2/recording-stats`.

Recordings end in the same scenario ([[recording-finished-work]]), and their half is built the
same way one level further out: the harness answers GitLab's API in the shapes measured on
gitlab.manamesh.org — the pipelines list, a pipeline's jobs, a commit's title, a session
folder's tree — recording-stats' own `snapshot()` reads and judges it beside the same queue,
and hoststats' own relay forwards the result. Five sessions end five ways, one per repo
because a strip is labelled by its repo: transcribed and walking on while its track strip
holds its lap, published from a content repo, failed on its second track, published red,
and published 200 s ago. whisper's last job
there is the track that failed, which hoststats' own `claim_last` gives to the session — so
no `whisper · <file>` lane may draw for it. Its three siblings ask the other answers of the
same function with nothing else in flight: **`whisperlast`** (nobody's — the lane holds its
lap), **`whisperlastunread`** (the collector could not tell — nothing) and
**`whisperlastbare`** (a feed with no `claimed_by` key at all — nothing).

⚠ **Do not verify any of these with a screenshot.** Measured 2026-08-28: under
`--virtual-time-budget` the in-flight zone had drawn no lanes at all at 45 s of virtual
time — on the *existing* `jobs` scenario as much as on `piround` — while `check.py` read
every lane out of the DOM and passed. Virtual time fast-forwards the gesture queue's
`setTimeout`s while animations advance on real frames, so a still of this page is evidence
of nothing below the spine. Look at it in a real browser, or measure it with `check.py`.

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

Regenerate the subsets when the glyph set changes, and when the hosts' nixpkgs brings another
Plex — `checks.hub-font-subsets` reds then, as NixOS 26.11's snapshot of 2026-11-18 did, drawing
U+2219 in Sans Condensed SemiBold where 1.1.0 had none ([[release-2611-triangle]]). The commands
come from the declaration, so this block can no longer drift out of step with what ships:

```sh
nix build --inputs-from . nixpkgs#ibm-plex   # the source faces, from the flake's own nixpkgs — the check's
python3 app/hub/tools/glyphs.py --subset-command
# run them in a shell with pyftsubset (fonttools + brotli for --flavor=woff2), then:
python3 app/hub/tools/glyphs.py --verify <ibm-plex>/share/fonts
```
