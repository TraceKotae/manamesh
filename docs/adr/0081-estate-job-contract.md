# 81. The estate's job contract — one shape every long-running thing emits

- Status: Accepted — decided by Daniel 2026-08-28. The renderer and the contract land
  together (this ADR's own rule: the shape exists before the producers, or each producer
  invents a dialect). Producer adoption is per service and rides the queued children —
  [[kestra-progress-lane]], [[kopia-backup-progress]], [[nix-build-progress]],
  [[kokoro-wall-row]] — each of which is now a collector change with no hub change at all. [amended 2026-09-13: [[kokoro-wall-row]] was absorbed into [[gpu-work-on-the-wall]], which made the speech portal a producer — Higgs and Kokoro both — with no hub change, as this line said it would.] [amended 2026-11-14: kestra's flows joined through [[timers-kestra-finished-work]], one station a run; [[kestra-progress-lane]], a run's tasks and its usual length, was dropped at Daniel's call — too few runs reach the wall for either to show.]
- Date: 2026-08-28
- Deciders: Daniel
- Anchors: [0062](0062-wallpi-wall-display-host.md) (the wall is the consumer, and its
  design law in `app/hub/README.md` §design is what the fill rules below encode),
  [0067](0067-hub-control-plane.md) (hoststats is the relay every producer reaches the
  wall through)

## Context

The house runs a lot of long jobs: transcriptions, backups, nix builds, kestra flows,
CI pipelines, the update press. Three of them showed a progress bar on the wall and
everything else showed a pulsing dot meaning "something is happening". The difference
was never that the jobs differ — it is that three producers were taught the display's
shape one at a time, each in its own dialect, and the rest never were.

Measured 2026-08-28, before this change: `app/hub/site/app.js` carried **six** separate
implementations of "may this cell fill, and how far" — the CI stages' norm fill, the
recording session's k/n-or-deadline, obsidianai's k/n, whisper's per-track fraction, the
unclaimed whisper job's seconds-of-audio, and the landing strip's soak. Each had its own
idea of the cap. Everything outside those six went through `jobRows` and came out as
`{label, impact}`: no progress, no ETA, and **the host hardcoded to msa2** — so a job
relayed from another box was silently filed under the box that relayed it.

The cost of that shape is not the duplication. It is that a producer which learns to
report its progress cannot appear on the wall without someone editing the display.

## Decision

**Every long-running thing on the estate emits one shape**, and the wall renders it with
no code that knows what the thing is:

```
{ id, host, label,
  acts: [ {name, st, k, n, p, since, eta, typical_s, par} ],
  note }
```

| field | meaning |
|---|---|
| `id` | the identity of the **work** — see the rule below. Required. |
| `host` | the box doing it. Required — a lane that does not name its box answers half the question. |
| `label` | what a human calls it, at three metres. Ids are not for the wall. |
| `acts[]` | the walk: fixed, ordered stations. `st` is `done` · `on` · `wait` · `bad`. |
| `note` | the producer's own prose, optional. Static text only — see the note rule. |
| `par` | on an act: parallel work, claims no rail (several jobs, no order between them). |

### ⭐ `id` is the identity of the WORK, never of the record that reports it

`syncList` reconciles by key, so an id that changes mid-walk tears the lane down and
builds a second one beside it — on the wall, one pipeline closing and another spawning
with its first station already full. That is not hypothetical: obsidianai shipped its
database job id, a voice message is two chained jobs, and the wall drew the handoff as a
death and a birth ([[hub-oai-pipeline-split]], 2026-08-24; the fix made the id the
message). Any producer whose work spans more than one record — a retry, a chained job, a
pipeline that reruns — answers this question **before** it emits anything.

### The bar law, in priority order — and the order is the law

1. **Counted work fills to 100** — `k` of `n`, plus `p`, the running unit's own fraction.
2. **A bare fraction fills to 100** — one unit of counted work with nothing to count.
3. **A known DEADLINE glides** — `since` + `eta`. The payload supplies the endpoint, so
   travelling toward it between polls is a prediction the data supports.
4. **A job's own NORM stops at 95** — `typical_s`, its median duration. Past its median a
   job is *slower*, not nearly done, and 100 would lie.
5. **Honest ignorance ORBITS** — no fill at all. The act pulses; it does not pretend.

Only an `on` act may fill: a done cell is full by its state, and a waiting one is a fact
about waiting rather than a measurement of anything. `typical_s` is ci-stats' own field
name, adopted rather than renamed — the wire already carried it, so the gate joined the
contract with no collector change.

### Live durations are rendered by the wall, never shipped as text

A note is re-read every render. A producer-supplied `"4m elapsed"` is frozen at the
moment the collector wrote it, and a frozen elapsed on a moving job is the wall lying
quietly — the silence class this estate keeps measuring. So `note` carries **static
prose only** (a settle deadline, a usage gate, a track's speaker); anything that ticks is
derived at render time from `since`, `k/n` and `eta`. A producer that ships no note gets
a default built from its own acts.

### What is deliberately NOT in the contract

- **`cost`** — an earlier draft had each job report its cpu/net/disk. Cut by Daniel
  (2026-08-22): the dials already say the machine is saturated and a short list of what
  is running is the explanation; the reader joins them. That removes the whole
  cgroup-attribution question.
- **A liveness heartbeat.** A job that is not running emits nothing. Absence is the green
  signal (the wall's first law) — an empty board means no load, not a dead collector.
  [amended 2026-09-29: a FINISHED job still emits its record, with `ended`, until its
  three-minute lap has passed — see the amendment below.]

### The press is a contract producer with a specialised renderer

The update press is the estate's largest workload and it is act-shaped work that does not
speak acts: `update-press.py`'s `write_state()` records `points[point] = detail or "ok"`,
a dict of station → prose, with no per-station timestamps and no explicit skip. The wall
compensates with a hardcoded ladder, a **regex on prose** to find skipped stations
(`/^no wave\b/`), and a comment conceding that "how long has this station been running"
is underivable.

Those are exactly `acts[]`. The press therefore **owes the contract** its per-station
`since` stamps and an explicit `skip` state; what it does **not** owe is the lane
renderer — its band is a deliberately richer device (a valley profile whose height
carries the outage, phases, incident marks, a tail of independently converging boxes),
and that stays. The contract governs what producers emit; the lane is the default
renderer, and a device may specialise over the same shape.

The producer change itself lands with [[hub-press-optics]], which owns the band. This ADR
fixes the shape so that when it lands it is not a seventh dialect.

## Consequences

- **A new producer needs no hub code.** It emits contract records; the wall draws a lane
  naming its box, with a bar where it supplies a numerator and a sweep where it does not.
  The four queued producer tasks become collector-side changes.
- **Six fill implementations became one** (`actFill`), and with it one class law
  (`laneCls`) and one default note (`actNote`). Every cell the wall draws in a lane —
  CI, recordings, whisper, obsidianai, the landing soak — now goes through it.
- **One behaviour change shipped with the collapse**: `laneCls` reds a lane whose act
  failed, which obsidianai's own builder never did — a failed voice job drew as an
  ordinary lane. That is a fix, and it is named here because it is the only place the
  wall's output changes for an existing producer.
- **A record with no `host` draws `?`.** Not msa2. The producer is wrong and the wall says
  so — the alternative is the bug this replaced, where every unattributed job was filed
  under the box that relayed it, and nothing ever showed it.
- **The generic path is gated, not documented.** `check.py --scenario jobs` renders six
  producers the hub has no code for and asserts one rule of the bar law each, plus the
  host read-back. It is the standing answer to "did the contract stay generic": the day
  someone special-cases a producer, one of those assertions stops holding. Every one of
  them was forced red once against a deliberate break before it was trusted
  (2026-08-28) — a failure branch that has never executed is unshipped code.
- **`jobRows` is not deleted.** Its rows are msa2 timers and kestra flows with no
  numerator to report; they keep drawing as trackless lanes and each one leaves that loop
  as its producer joins the contract. [amended 2026-10-06: kestra's flows joined
  ([[timers-kestra-finished-work]]) — kestra-stats writes a run as a record with one
  station and keeps it on the wire when it ends, and the loop holds msa2's timers only.
  One thing the contract had not met before: these records are filtered by a number the
  page owns — a run is load once it has lasted the page's `LOAD_MIN_S` — and a contract
  record reaches the wall with no page code to judge it. Daniel's call, on the agent's
  proposal: the collector applies the bar, and the gate holds its copy of the number equal
  to the page's.]

## Amendment (2026-09-29): finished work holds three minutes, and the wall owns how long

Decider: Daniel, opening [[wall-finished-work]] (*"Id like all completed pipelines (meaning forge
pipelines, obsidianai chats, transcriptions etc. etc.) to remain on the board after completion for
3 minutes"*), on the agent's proposal of the shape. Until then two producers kept finished work on
the wall, each its own way — ci-stats' `recent`, a 3-min lap the page timed from its own first
sighting, and the NetBird status page, 10 min on its collector's clock — and every other lane
vanished the moment its work ended, as the liveness line above said it should. A vanished lane says
nothing about how its work ended, so the wall cannot add the lap by itself: the verdict has to come
from the producer.

- **A record may carry `ended`** — epoch seconds, when its work stopped. A record with `ended` is
  FINISHED, and its verdict is its acts: a `bad` act failed it, anything else passed. Its `id` stays
  the work's, so the lane that walked completes in place.
- **The wall owns the length.** It draws a finished record in its lane — its stations ticked, a
  failed one crossed and the lane red — with the verdict and the minute as its note (`✓ done ·
  14:02`, `two failed · 14:02`, a producer's own word leading: `✓ resolved · 14:02`), for
  `DONE_LAP_S`, three minutes after `ended`, then drops it. The lap is measured on the payload's
  clock — hoststats' `collected_at` against `ended` — never the wall's own: a Pi has no RTC. A
  producer keeps its finished record on the wire at least that long plus one of its own ticks, and
  never decides the length; ci-stats' 10-min `recent` window is the precedent. An `ended` that is
  not a number cannot be timed, so its lap never runs out: it draws with `?` for as long as its
  producer ships it — the `host: "?"` rule, applied to the clock.
- **What is not a lap**: a failure that needs a hand. A red gate holds until a re-run, a
  quarantined landing until it is fixed, a Pi the round left reverted or failed until it is healed.
- **The first producers are the forge's pipelines**, the gate on main among them: ci-stats ships the
  gate ref's GREEN row in `recent` (its red stays the red-gate strip's), and the landing strip lost
  its `gate` station, which the gate's own lap made a duplicate (Daniel: *"cut the first station as
  its a duplicate"*). The forge laps moved off their first-sighting clock onto their own end. The
  goal's later sessions bring obsidianai, the speech portal, whisper, the Pi round and the status
  page; recordings; and msa2's timers, backups and kestra flows.

Proof: `check.py --scenario laps` and `--scenario lapshot` — the laps and their re-timing, the
landing strip from `estate`, the header counting `running` and `done` apart, the hot-box note — each
assertion broken on purpose once and red by name; ci-stats' unit tests for the gate ref's green and
red rows, each forced red once; and the live wall ([[hub-finished-lap]]'s Log).

## Amendment (2026-10-23): a record may name the face it is drawn with

Decider: Daniel, in session #1 of [[probepi-follow-ons]] (*"3. ok"*), on the agent's proposal — after
the first print reached the wall as a one-station lane and he asked for more room (*"While its of
course our exact design for everyting else it deserves more room."*, [[printer-lane-room]]). The
decision above already lets a device specialise over the shape — the press band — but the band is
picked by a payload key of its own. A print arrives in `jobs` beside every other record, and the
wall could tell it apart only by matching a host, an id or a label: the producer special-casing the
`jobs` scenario exists to refuse.

- **A record may carry `face`** — `{name, …}`: the renderer it asks to be drawn with, and the facts
  that renderer needs which the contract has no field for. The wall draws a face it knows; a name it
  does not know is ignored, and the record draws as the lane. So a producer may ship a face before
  the wall learns it, and the lane stays the default renderer.
- **A face lays out; it decides nothing.** The bar law, the lane's class, the lap and its verdict
  are the record's, exactly as in a lane: a face only arranges them. A face's record keeps its face
  through its end, so a lane never changes shape in place.
- **The first face is `print`** ([[printer-lane-room]]): bambu-stats names it on every record that is
  a print, with the layer the printer is on (`layer`, `layers`). The print's whole name runs where
  the track starts, the bar spans the track at the act's fill — the printer's own percent — with the
  percent and the time to the act's `eta` beside it, and the line under it carries the producer's
  word, the layer and the end as a clock time. A refused access code is not a print and names no
  face. The name lives in two files, and bambu-stats' suite holds them equal.

Proof: `check.py --scenario print` — built by bambu-stats' own `run()` over one probepi report: a
running print in its room, a finished one's lap, a pause the printer raised, and a face the wall
does not know drawn as the lane; each assertion broken on purpose once and red by name.
bambu-stats' tests for the face, each forced red once; and the live wall ([[printer-lane-room]]'s
Log).

## Amendment (2026-10-31): the press publishes its walk

Decider: Daniel, in session #5 of [[press-runs-itself]] (*"1 A"*, *"3 A"*, *"4 A"*), on the agent's
proposal. This is the producer change the decision above left to [[hub-press-optics]].

`LADDER` in `hosts/msa2/update-press/update-press.py` is the one home of the stations. The run
publishes them as `update_press.acts`, hoststats relays them whole, and the page keeps no copy. An
act is the contract's, `st` and `since` and `k` of `n`, plus what the band's device needs: `id` (the
point it is), `ph`, `say`, `down`, `blind`. `st` gains `skip` here, the explicit state this ADR said
the press owed, for a station the run passes or never reached. `name` is the word under the node, as
in any lane. The record's `ended` is the second the verdict was written (the 2026-09-29 amendment's
field), and the band holds for `DONE_LAP_S` after it, green or red. A point the walk does not list
cannot hide the band: the walk stays where the run stood and the header names the point. The band's
second track, the tail of Pi targets read from `pibuilder`, is gone, because the Pi round has its
own lanes.

Proof: the press's self-test reds a station it writes and `LADDER` lacks, and folds `walk_acts`
through every state; `check.py` draws every scene through the press's own list, the blind window and
the age read past their bound among them, each assertion broken on purpose once; and the live wall
([[hub-press-optics]]'s Log).

## Amendment (2026-11-15): the press's band draws one part of three, and loses its valley

Decider: Daniel, in [[pi-consolidation]] #36 (*"yes we can keep the band. What we do not have to
keep is the "dip" that shows when something is down."*), on the agent's stills. The decision above
kept the press's band as a richer device than a lane, *a valley profile whose height carries the
outage*. The rebuilt press is three parts ([ADR-0102](0102-the-press-in-three-parts.md)), and its
band draws the walk of the part in flight: the valley goes, the stations that keep the services off
are a named span, and a station says in words what it takes away while it runs. The band stays a
device that specialises over the contract's shape, picked by a payload key of its own.

- **A station of the band is an act of this contract, to the field.** The old walk carried the
  moment a station began as text, where `actFill` reads a number, so no station of it could fill by
  its usual length (`typical_s`); the rebuilt press's stations carry `since` as every lane does.
- **A part that stopped and needs a hand has no lap**, as the amendment of 2026-09-29 has it for
  any failure that needs one: its band stays until the hold is lifted. The old band folded three
  minutes after a red.

What the band shows, what the shelf's chip and the menu say, and what each part writes is ADR-0102's
amendment of this date. Nothing is built; the build is [[press-on-the-wall]]'s.

## Amendment (2026-12-01): a done act may carry `warn`, and draws a yellow tick

Decider: Daniel, in [[hub-wall-redesign]] #2, asked how a spoken answer's rewrite for listening
should look when it fails and the answer is read as written (the agent had offered the press's
`skip` or a plain tick): *"it has happened. perhaps a yellow checkmark"*. How it is carried is the
agent's, below.

An act that is `done` may carry **`warn`**: a few words saying the stage ended, but not as it
should — the work went on without what the stage was for. The wall draws its tick in the warn
register (`--warn`, the hue the page already uses for *yellow*). It is a field on a `done` act and
not a state of `st`, so every law that reads `done` keeps reading it: `curAct` walks past it,
`laneCls` never reds a lane for it, and a lap that holds one is still a pass. A page from before
the field draws a plain tick.

- **The first producer is hoststats' `rewrite` station** ([[hub-oai-listening-stage]]): the one
  model turn that rewrites a spoken answer for listening, read from the worker's own record of it.
  When the model refused or failed, the answer was read as written — four times in October — and
  the station is ticked with `warn: "read as written"`, which the message's strip also puts in its
  note while it walks.

Proof: `check.py --scenario rewrite` draws the yellow tick live and in a green lap from what
hoststats' own producers make of obsidianai's own migrations and record writer, and holds the
disc's fill to the stylesheet's `--warn`; hoststats' suite holds the field through the render's
fill, which ticks every station before `speak`.

## Amendment (2026-12-02): the backups' row keeps its home in `jobRows`, and is measured

Decider: Daniel, in [[hub-wall-redesign]] #3 ([[kopia-backup-progress]]), on the agent's plan: the
one backup row gets one station per running backup, filling, its hold ticking the same stations
(*"3. a"*). How it is carried is the agent's, below.

The Status line above expected [[kopia-backup-progress]] to join as a collector change with no hub
change, a producer of records. The backups had become **one row** first (Daniel, 2026-10-06), drawn
by the page from every backup unit's own record — an aggregate of many units, whose three-minute
hold groups by the wall's own `DONE_LAP_S`, which a producer must not decide (the amendment of
2026-09-29). So the row stays the page's, in `jobRows`, and the numerator arrives on the units'
records instead: each running backup's `timers` row carries its job's own word (`backup`,
hoststats/v11 — the step, and for a snapshot how far, read from kopia; ADR-0011's amendment of the
day). The consequence above, that `jobRows` holds only rows with no numerator, has this one
exception, and it is drawn through the contract's own laws: `jobRows` builds the row's acts and
`actFill`, `actCells` and `lapOf` draw them.

- **Each backup is an act with `par`** — parallel work, no order between them, claiming no rail —
  in the order they began: a running one `on`, filled by the bare fraction kopia's word gives
  (`p`) or orbiting where there is none; an ended one inside the three minutes `done` or `bad`. The
  hold after the last is the same acts, all ended, through `lapOf`.
- **The note is the first running backup's word** — where its snapshot is, or its step — and
  static between collector ticks, as the note rule asks.

Proof: `check.py --scenario backupfill`, `backupstep` and `backupunread` draw the row from what
hoststats' own `backup_progress` makes of the jobs' files, and `load` and `loadrun` the hold and a
failed station beside a running one; each assertion fired red once against a deliberate break.
