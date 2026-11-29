#!/usr/bin/env python3
"""press-live — the press's part 3 (ADR-0102, and its amendments of 2026-11-22 to 2026-11-25).
Part 3 takes a staged update live: msa2's services stop, the snapshots are taken and every box
reboots in the roster's order, each read back on what it staged, and `main` opens. It was built
along its walk, a session a station ([[pi-consolidation]] #53 to #59): the stop since #53, the
snapshots since #54, since #55 the reboots of the boxes the roster has before the press's own —
nas and kopia, each through its safe stop — since #56 the press's own box, msa2, through its
safe stop, the run carried on after msa2's boot, and the estate turning green; since #57 every
box is asked before anything stops (EVERY BOX FIRST), and a box that does not come back as it
was to, or an estate that does not turn green, holds the press (WHERE A RUN HOLDS); since #59
the boxes after the press's own — nixci, wallbee, forgebee (THE BOXES AFTER THE PRESS'S OWN,
THE WALL'S OWN BOX) — and `main` opening (MAIN OPENS): the part whole; and since #62 a run that
finds the estate red waits for it, then ends with nothing touched (THE ESTATE FIRST).

    press-live --roster FILE                a run (its unit's ExecStart) — or the carry-on of
                                            a run that waits for it (THE CARRY-ON)
    press-live --roster FILE --start-back   its unit's stop step (ExecStopPost): start again
                                            what the newest run's stop stopped
    press-live --roster FILE --after-boot   the boot's trigger: start the unit again where a
                                            run waits to be carried on after msa2's reboot

HOW FAR A RUN WALKS. The stations are walk.py's, its list of part 3; a run walks them from the
first up to the one feed.py says the part is built as far as (`LIVE_BUILT`), every station after
it waiting — since #59 None: all of them. No knob says where a run stops (Daniel, 2026-11-23, D2
of #53). A start that would walk a station this file has no code for is refused (`walked`).
Built: `stop`, `backup`, `reboot-<box>` for every box — the boxes before the press's own and
after it through their lane, the press's own by the run itself — `green` and `open`. A box the
run would reboot through its lane that the roster hands no `reboot` command for is refused
there too.

THE START. Under the press's one lock, then part 3's check (feed.py, PART 3'S CHECK): a part
that runs, a hold, or `main` closed with nothing staged refuse it in those words, with no
record written and the unit clean. Nothing else does: a start by hand may walk with no update
staged — each box then rebooted onto what it runs (Daniel, 2026-11-22, D2 of #52) — and a start
near the hosts' quiet hours is not refused (Daniel, 2026-11-23, D6 of #53: they go for the
whole estate once the press is built). The wall starts part 3 only on a staged update and only
once the part is built whole (feed.py, PART 3'S ANSWER). A run starts only inside its own unit
(`PRESS_LIVE_UNIT`): the unit's stop step is what starts the services again, and a run started
anywhere else would leave them down. A start that finds a run waiting to be carried on after
msa2's reboot (feed.py, A RUN THAT CARRIES ON) takes the lock past it, carries that run on or
writes what became of it, and starts no other (THE CARRY-ON).

THE ESTATE FIRST (Daniel, 2026-11-26, D1–D7 of [[pi-consolidation]] #62 — [[press-refuses-on-red]];
his *"yes a red should refuse in your scenarios."* of 2026-11-23). Before any box is asked and
before anything stops — once the staged update's systems are read, which reads no box — a run
asks whether the estate is green, of estate.py, the one place that knows how: every Gatus row
but those excused, which are the reboot debt of every box this run reboots, all of them still to,
and the press's own row (estate.py, WHAT IS EXCUSED; D5: «ok»). A NetBird outage and a full disk
on msa2 are red rows there (estate.py, WHAT IT STANDS ON; D3: Gatus alone). It asks every
PRESS_GREEN_POLL_S seconds, as the station `green` does, for up to PRESS_ESTATE_FIRST_S — 30
minutes, the old press's for the same wait (D4) — saying under the stop's station the rows that
are red, or that Gatus was not read, and going on the moment the estate is green. Still red, or
still unread, at the bound, the run ends `not live` with nothing touched, by name — `the estate:
still red 30 min after the run began to ask: <rows> — nothing was stopped` — and holds nothing,
pages nothing and leaves its unit clean, as a box or a backup box that is not ready does: nothing
is broken that the run did. The carry-on after msa2's boot does not ask it (THE CARRY-ON): its
own station `green` does. Part 2 asks nothing of the kind (D2: «part 3 only»), and the wall's
third row reads only the press's own state (D6): a tap on a red estate starts a run that waits on
the band.

EVERY BOX FIRST (Daniel, 2026-11-25, D3 of [[pi-consolidation]] #57: «as recommended»). Once the
estate is green, before the backup box is asked and before anything stops, a run asks every box
it will reboot — those after
the press's own too — what that box's own station asks right before its send (boxes.py, `ready`),
each up to BEFORE_TRIES times a poll apart: its boot id, the system it boots next — held to the
staged update where one is, from the run of part 2 that staged it, read here and kept in the
record for the boxes the carry-on reboots (`want`) — and its pool. One that cannot be read, does not stand on the staged update, or whose pool is not
ONLINE ends the run `not live` with nothing stopped, by name, as a backup box that does not
answer does: the run would otherwise find it at that box's own station, after the stop and the
snapshots — an outage for nothing. It holds nothing, for nothing is broken. A box that no longer
stands on the staged update is what a landing after a lift leaves — the lift opens `main`, and a
merge then stages on top of the update (WHERE A RUN HOLDS) — and the words say what takes the
stale stage out: the lift with `--anyway`. Each station still asks its box again right before
its send: a box can change in the minutes the stop and the snapshots take.

THE BACKUP BOX. A run that walks the snapshots first asks the backup box whether it answers —
the jobs' own pre-flight question, `kopia-mesh repository status`, as patient as theirs
(PRESS_BACKUP_ASK_S, asked again every ten seconds) — and ends with nothing stopped when it does
not (Daniel, 2026-11-23, D1 of #54): a nightly job asks with its service still up, and part 3
takes its snapshots with the services down already, so a box that cannot take them would cost
an outage for nothing. The stop's station says it while it asks.

THE STOP (`stop`). msa2's services stop through the estate's one stop (modules/stop-pods.nix),
which keeps the hub and the pager up: started with `systemctl start --wait`, counted on the
band from its progress file, and judged from its own receipt — that file, taken only when the
stop began after the station did. The station is done when every unit the stop set out to stop
stopped, none was left running, failed or unread, and each unit it keeps up is active by the
stop's word and by this program's own read; it says how many stopped. Anything else is said by
name and the station is bad, and so is a stop that has not ended within its bound
(`PRESS_STOP_BOUND_S`): the stop goes on in systemd, and what it did is not known. A unit docker
had to force is named and is no fault here: hosts_msa2 reds `container-force-killed` for it.

THE SNAPSHOTS (`backup`). The estate's nightly backup jobs, started as they are
(hosts/msa2/backups.nix, from the one table, modules/backup-jobs.nix): each snapshots its
service's sources and starts again only the units that were running when it began, so after the
stop it takes them cold and starts nothing. A job whose service the stop keeps up — ntfy's —
stops and starts its own, and goes first and alone, so the pager is back for the rest
(PRESS_BACKUP_FIRST; the old press's 5.3). The others start one every PRESS_BACKUP_SPACING_S
seconds (Daniel, 2026-08-22 for the old press's 5.4, and D2 of #54), and the station waits for
every one, up to PRESS_BACKUP_BOUND_S from its start. A job that lives on a box the part
reboots by its own unit — the forge's, on forgebee — is not taken here, and the record names it
(PRESS_BACKUP_LEFT; ADR-0102, decisions 5 and 6). A job is taken when its start — `systemctl
start --wait`, which returns when the job has ended, the night's own included where it was
running already — returns 0, and its stamp, which the job writes only when every source of it
went through, is newer than that start. Then the station reads from the other side: every unit
of the stop's list is still down — one that a job or a hand brought back would run through the
reboots — and each unit the stop keeps up is active. Anything else is said by name and the
station is bad, and the run ends there, before any reboot: a failed backup is a red light for
the press (Daniel, 2026-11-23, D3 of #54). A job still running at the bound goes on in systemd.

THE REBOOTS (`reboot-<box>`). Each box the roster has before the press's own, in its order —
nas, then kopia: msa2 holds nas's storage as a hard mount, so nas goes only once its services
are off, and the walk puts every reboot after the stop and the snapshots. A box is asked
through its lane first (boxes.py, PART 3'S REBOOT, `ready`): its boot id, the system it boots
next and its pool, asked up to BEFORE_TRIES times a poll apart. It is held to the system it is
to boot — with an update staged, the one msa2 built for it and part 2 read as staged, from
that run's record (read before anything stops: a record that names no system ends the run
there); with nothing staged, a run by hand, its own next boot (Daniel, 2026-11-22, D2 of #52).
A box that cannot be read, would boot another system, or whose pool is not ONLINE is not
rebooted. Then it is sent `reboot` through its lane, which starts its own way down without
waiting — on nas and kopia the estate's one stop, `manamesh-safe-reboot.service` (Daniel,
2026-11-24: [[reboot-trigger-safe-stop]] closes with #55) — and asked every PRESS_REBOOT_POLL_S
seconds, up to PRESS_REBOOT_BOUND_S from the send (D2 of #55: «20m is ok»), until it answers
from a new boot (`back`): on the system it was to boot, with its pool ONLINE where it was
before. Daniel's rule at #52 holds it to those three and nothing more. The record says it was
sent the reboot before the send, so that the stop step of a run killed under it waits for the
box. The station is done with `back in <n> s`; else bad by name — `reboot refused`, `never
went down`, `not back in 20 min`, `booted another system`, `pool DEGRADED` (D4 of #55) — and
the run ends there, the boxes after it waiting: `not live` where no reboot went out — the box
not rebooted, or its send refused — and `held` once one did (WHERE A RUN HOLDS). A box whose
lane names a reboot unit of its own is waited for while that unit works (A BOX'S OWN WAY
DOWN).

A BOX'S OWN WAY DOWN (Daniel, 2026-11-26, D1 and D2 of [[pi-consolidation]] #64: «A», «as
recommended»; boxes.py, `unit`). A box's lane may name a unit its `reboot` starts — nas's and
kopia's safe stop, nixci's drain, forgebee's forge snapshot — and says what that unit is doing:
at work, failed or ended, its run's id and the newest line it wrote (estate-lib's
reboot-lane.nix). Before the send, a box whose lane says nothing of it, whose unit is at work
already or would not run, or that is going down already, is not rebooted (`ready`). After the
send, while the box answers from its boot of before: while its unit is at work the station
says `its own reboot at work` and waits, up to PRESS_REBOOT_UNIT_BOUND_S from the send — three
hours, nixci's tick and drain, 175 minutes, with room — and the box's 20 minutes to answer from
a new boot then count from the last ask that found it at work; a run newer than the send that
failed, the box not going down, ends the station at once — `its own reboot failed`, the unit's
own line in the reason, and so in the record and the hold's page; once the box is going down,
or its run ended clean, the station says `going down`. A unit still at work at its bound is
`its own reboot past 3 h`. A safe stop whose own stop fails still reaches its verb, so a box
going down is never a failure, whatever its unit says. A box that reboots plainly — wallbee —
says `none`, and is read by its boot alone, as before.

THE PRESS'S OWN REBOOT (`reboot-<own>`, msa2's: walk.py marks it `blind`, for it takes the hub
and the wall's feed with it). The box the run itself runs on is asked and held as any box
(`ready`) — through its lane, which on msa2 is the lane's status script, started with no login
— and then goes down through its safe stop, which the run starts itself, without waiting
(PRESS_OWN_REBOOT_UNIT, `manamesh-safe-reboot.service`, named once by the module and held there
by checks.safe-stop-invariants): the services are off already, so its stop has nothing left
but the hub and the pager, the flush and the verb. Right before the send the run writes the
file of a run that carries on (feed.py, A RUN THAT CARRIES ON) — the boot it sends from, and
the time any box is given to come back, PRESS_REBOOT_BOUND_S — and its record says `parked`:
from then on the run is one that waits to be carried on. It stays alive, asking systemd every
POLL_S, until the box is going down, and the shutdown's stop then ends it: it writes its record
as it stands — still `running`, the station on `safe stop and reboot` — and ends clean. A send
systemd refuses is `reboot refused`; a box that is not going down PRESS_OWN_DOWN_S after the
send — the safe stop's own bound and a minute — `never went down`; either way the file goes,
and the stop step starts the services again as after any run that ends before msa2's reboot:
the refused send ends the run `not live`, the box that never went down `held` (WHERE A RUN
HOLDS).

THE CARRY-ON (Daniel, 2026-11-24, D1 of [[pi-consolidation]] #56: «as recommended»). Once msa2
is back the boot's trigger — a timer on OnActiveSec, never OnBootSec, which a switch long after
the boot would fire inside the switch (modules/deploy-poke.nix) — runs `--after-boot`: where a
run waits to be carried on and the box answers from another boot than the one it was sent
from, it starts this part's own unit again, and does nothing anywhere else. Any start of part 3
that finds such a run carries it on in its own unit — the same run, record, lock and stop step
— and starts no other: it reads msa2 back as any box (`back`: a new boot id, the system it was
to boot, its pool ONLINE where it was before) and walks on to `green` — THE ESTATE FIRST is
a run's own start's, never a carry-on's. A box that answers
past its time is `not back in 20 min`, and the run is not carried on; one on another system
is `booted another system`, named; either holds the press (WHERE A RUN HOLDS). A start in the
boot the run was sent from does nothing:
the run's own stop step decides (THE START-BACK) — unless the time to carry on has passed,
when the box never went down and the run is written so. msa2's boot started its services:
part 3 starts none after it, the units its stop stopped included (Daniel, 2026-11-24, D5 of
#56: «A boot always starts the same services, regardless of what was on.»).

THE BOXES AFTER THE PRESS'S OWN (`reboot-<box>` after `green`; Daniel's order, 2026-11-20 and
2026-11-21: nixci, then wallbee, then forgebee — [[press-boxes-after-msa2]]). Once the estate is
green the run carried on after msa2's boot reboots each box the roster has after the press's
own, in its order, exactly as the boxes before it (THE REBOOTS): asked, held to the system the
record keeps for it, sent `reboot` through its lane, read back from a new boot on that system,
up to PRESS_REBOOT_BOUND_S from the send. What each does on its way down is its own — nixci's
lane starts its press reboot, which lets a CI job finish first; wallbee's is a plain reboot;
forgebee's starts its own unit, which stops the forge and takes its snapshot — and the station
reads what that unit is doing (A BOX'S OWN WAY DOWN; it said `reboot sent` and gave every box 20
minutes from the send until #64, Daniel's D1 of #59). A record that holds
a box to no system of a staged update is not guessed at: the box is not rebooted. Nothing is
started after any of them: msa2's boot started its services. A bad ending once the reboot went
out holds the press at that box, as before msa2 (WHERE A RUN HOLDS); before the send, the run
ends `not live`.

THE WALL'S OWN BOX (Daniel, 2026-11-25, D2 of #59: «as recommended»). The box the roster marks
`wall` — wallbee, the wall's kiosk — would take the page on the wall with it the instant its
reboot is sent, so its station first says `goes dark in a moment` and waits
PRESS_WALL_BEAT_S: the page on the wall, which sees the station running and marked `wall`, draws
its calm line before the reboot takes it (app/hub/README.md). The beat is in its record
(`beat_s`).

MAIN OPENS (`open`; Daniel, 2026-11-25, D3 and D4 of #59: «as recommended»). The last station
opens `main` by the lift's own work (stage.py, `open_doors`), under the lock this run holds: one
way to open it, the hand's and the press's. With an update staged it reads every box first, and
once each has booted what it staged it marks the update live — `live` in the press's entry, by
`part 3, run <id>` — and opens `main` on every repo's GitLab; it waits for a GitLab that does
not answer as the lift does (the roster's `merge.away_s`), so the forge's GitLab, which serves
again some minutes after forgebee is back, is waited for. With nothing staged — a run by hand —
`main` stood open, and nothing is marked live. Either way the run ends `live`, the part's
product (D4); a run with nothing staged leaves the entry's `live` as it was. A box that has not
booted the update, a GitLab still silent at the end of the wait, rules the press did not make or
an entry that could not be written hold the press at `open` (D3): every box was back as it was
to, so the hand's lift reads the boxes as with no hold, marks the update live and opens `main`.

THE ESTATE TURNING GREEN (`green`). Whether the estate is green is asked of estate.py, the one
place that knows how (Daniel, 2026-11-14: one function every caller goes through), every
PRESS_GREEN_POLL_S seconds up to PRESS_GREEN_BOUND_S from the station's start — 50 minutes
(D3 of #56): msa2's GitLab is away from the stop until msa2's boot, so forgebee's half-hourly
update fails inside that absence and keeps its row red until its next tick, 27 minutes on
2026-11-23. The reboot debt of every box the roster has after the press's own is excused (D2
of #56; estate.py, WHAT IS EXCUSED). With an update staged that moves a recipe naming a landing
bar, the station waits for each bar too (THE LANDING BARS). The boxes after it are rebooted once
it is done (THE BOXES AFTER THE PRESS'S OWN). The station is done with `green in <n> s` — `,
<n> landing bars met` where it had some; while it waits it says the rows that are red, that
Gatus was not read, or the bar it waits for; at the bound it is bad by name — `still red at 50
min — <rows>`, `Gatus unread`, `landing bar not met at 50 min — <row>` — and so is a bar's own
red, at once, `landing bar red — <row>`; the run ends there `held`, at `green` (D4 of #56;
WHERE A RUN HOLDS).

THE LANDING BARS (Daniel, 2026-11-29, D1–D3 of [[pi-consolidation]] #65 —
[[press-landing-bar-unread]]; ADR-0065's amendments of 2026-09-03, 2026-09-28 and 2026-11-29). A
recipe may name a landing bar (update-guide.md, the vendor recipes): a Gatus row that must go
through again after the landing that moved it — Authentik's flow walk, SilverBullet's look at its
spaces. Part 1's record names every moved recipe's bar (rules.py, `resolve_recipes`; pins.py), and
a run with an update staged reads them from the record of the run of part 1 that prepared it, once
the staged update's systems are read and before anything stops, into its own record (`bars`), so
that the run carried on after msa2's boot has them. A record that cannot be read or names no pins,
a bar that is no Gatus row's key, and the bar of a recipe in a repo with a box rebooted after the
press's own — read at msa2's boot, it would pass on that box's version of before — end the run
`not live` with nothing touched, by name, as a staged update whose systems cannot be read does.
At `green` (D1: the station's own wait, bound and hold, no station of its own) each bar's row
must have a result stamped after msa2 booted into the update — /proc/stat's `btime`, read in the
boot the run is carried on in, else the moment the carry-on began, which can hold a good update
but never pass one on the version before — and that result went through (estate.py, THE LANDING
BARS, from the same one read as the rows). A row that went through once is met for good and
waited on as any row after that. A bar's own red ends the station at once, held, in the row's
own words; Gatus's own red for a row whose pusher was silent is waited past (D2); a bar with no
green at the station's bound holds it there by name. The record keeps what each bar was answered
(`green.bars`) and the moment its results counted from (`green.since`). A run with nothing staged,
or one whose update moves no recipe with a bar, waits for the rows alone.

WHERE A RUN HOLDS (Daniel, 2026-11-25, D1 and D2 of [[pi-consolidation]] #57: «as recommended»;
ADR-0102, decision 7). A box that does not come back as it was to once its reboot went out and
was not refused — `not back in 20 min`, `booted another system`, `pool <state>`, `pool not there`,
`unread on the box`, `never went down`, the press's own box read back after its boot and the boxes
after it among them — an estate that does not turn green after msa2, and `main` that does not open
(MAIN OPENS) hold the press — a landing bar that is not met among the estate not turning green
(THE LANDING BARS). The run ends `held` and its
unit fails, so hosts_msa2 reds — the page that still goes when ntfy is what is down, as for part
2's holds — and `hold`, where the press stands (feed.py, WHERE THE PRESS STANDS), names the box,
or `green`; since when; why, in the station's own sentence; the command that lifts it; and the run
as it ended, which the wall's band draws for as long as the hold stands. It is written after the
run's last status, as part 2's is, and the reporter pages it once, by name (report.py, A HOLD'S
PAGE): part 3's unit is a part's unit. `main` is left as it stands — closed where an update is
staged, open after a run by hand, which never closed it — where part 2's hold writes it closed.
The why of a box before the press's own that is not back says that msa2's services stay dark
until it is back, and that a hand starts them (THE START-BACK). Nothing before a box's send holds
— the estate red at the start, a box not read, not staged or not ready, a send refused — nor the
backup box, the stop or the
snapshots (Daniel, 2026-11-23, D3 of #54: the row offers part 3 again once mended), nor a run
stopped, crashed or killed, which fails its unit as before. The lift takes a hold away as it takes
part 2's (stage.py, THE LIFT): it opens `main`, reads no box and leaves the stage, so part 3 then
walks again from its start on the same update, a second whole outage (Daniel, 2026-11-22, D3 of
#52: «B»); the hand's command clears part 3's failed unit with it (hosts/msa2/press.nix). The
press builds no fall-back of its own: 26.11's boot counting brings it, and the press only reacts
to one (Daniel, 2026-11-22). A press's own box that never comes back writes no hold: nothing of
the press runs then.

THE START-BACK. A run that ends before msa2's own reboot — every run, while the part is built as
far as its snapshots — leaves the services to the unit's stop step, not to a line at the
program's end: ExecStopPost runs however the unit ends, a run that was stopped, crashed or killed
included (Daniel, 2026-11-23, D3 of #53). It starts exactly the units the receipt says the stop
set out to stop — the runbook's `systemctl start` on whatever was up — so a game pod or a Foundry
world that was down before stays down; it waits first for a stop that is still going, then for
every snapshot job that still runs or waits to — one a run left in its snapshots, or the
night's own — so that no snapshot reads a service while it starts (Daniel, 2026-11-23, D4 of
#54), up to the snapshots' bound; then for every box the run sent a reboot that was not
refused, until it answers from a new boot with its pool there where it had one (boxes.py,
`up`) — up to the reboots' bound from that box's send, or one asking where that has passed;
a box that still answers from its boot of before then never went down, and is up. msa2's
services stay dark while one is not back (Daniel, 2026-11-24, D1 of #55: «Services on msa2
stay dark if nas is down.»): they would start against storage that is not there. With no
record to read, what the run asked of the boxes is not known, and every box the roster has
before the press's own must answer. Then it reads each unit back. What it did goes into the
run's record and sentence. It exits 1, which fails the unit and so reds hosts_msa2, when a unit
did not come back, the receipt could not be read, the run's record could not be, a snapshot
still ran at the bound or could not be asked about, or a box it sent a reboot is not back —
then it starts nothing, and says that a hand starts what the stop stopped once they have
ended, or the box is back: it never guesses. It starts nothing
for a run that never reached its stop, one whose services it started already, one still in
flight, or while the box goes down. A run whose record still says `running` — killed, with no
word of its own — is recorded `died` there, with how its unit ended. A run that waits to be
carried on after msa2's reboot (`parked`) is left so: while the box goes down, and where it
answers from another boot already, nothing is started; in the boot the run sent its reboot
from, the stop step waits up to PRESS_OWN_DOWN_S from that send for the box to go down, and a
box that never does is written so — the file goes — and the services are started again as
above. The box the press runs on is not one it waits for. After a run that msa2 rebooted under
(`carried`) it starts nothing: msa2's boot started its services (D5 of #56).

THE RECORD. runs-3/<run>/record.json, a press-live/v1, and status-3.json in part 1's shape,
which the press's entry on the hub's feed carries to the wall (feed.py). Kept seven days, as
the other parts' runs are.

HOW A RUN ENDS (`outcome`). `live`: it walked every station and `main` is open — the part's
product, a staged update marked live, or with nothing staged nothing marked (MAIN OPENS). `not
live`: it walked every station that is built and ended there, while the part was not built
whole — or the estate was not green at its start, a box or the backup box was not ready, or a
station went bad before a box's reboot went out — and the unit is clean: a part that declines to
go on is no fault of its unit, and the record and the wall say why, as for part 2's gated runs.
`held`: a box did not come back as it was to once its reboot went out, the estate did not turn
green, or `main` did not open (WHERE A RUN HOLDS); the unit fails,
hosts_msa2 pages, and the reporter pages the hold by name. `stopped`, `crashed`: told to stop, or
met what it has no name for; the unit fails, and hosts_msa2 pages. `died`: it ended without a word —
written by its unit's stop step, or by the next start. A run that msa2's reboot ended keeps
`running` until it is carried on, and its
record says so (`parked`); the carry-on writes `carried` and ends it as any run ends.

WHAT IT IS HANDED, by the module (hosts/msa2/press.nix), from the stop's own declarations:
PRESS_STOP_UNIT; PRESS_STOP_PROGRESS, its progress file; PRESS_KEEP_UP, the units it keeps up,
as eval resolved them; PRESS_STOP_BOUND_S, how long a run waits for it — its unit's
TimeoutStartSec and a margin; PRESS_START_BOUND_S, how long the start-back waits for the units
to start — the longest TimeoutStartSec among them and a margin; PRESS_LIVE_UNIT, this part's own
unit, empty only where a drill runs it by hand. And from the backup jobs' table:
PRESS_BACKUP_FIRST and PRESS_BACKUP_REST, the jobs the station takes — the first each alone, the
rest one every PRESS_BACKUP_SPACING_S seconds; PRESS_BACKUP_LEFT, the jobs it leaves to their
own box's turn; PRESS_BACKUP_UNIT, a job's unit with `%s` for its name; PRESS_BACKUP_STAMPS, the
folder each job writes its stamp into, named by the job; PRESS_BACKUP_BOUND_S, how long the
jobs may take; PRESS_BACKUP_ASK_S, how long the backup box is asked; PRESS_KOPIA, the jobs' own
kopia-mesh. And for the reboots: PRESS_REBOOT_BOUND_S, how long a box may take to come back
from its send, and PRESS_REBOOT_POLL_S, how often it is asked meanwhile — the old press's 20
minutes and 15 s (its WAVE_MAX_S and WAVE_POLL_S), the first set as a default a drill's
runtime drop-in may shorten, which lives until msa2's own reboot; PRESS_REBOOT_UNIT_BOUND_S, how long
a box's own reboot unit may work, from the send (A BOX'S OWN WAY DOWN); the roster hands each box its
`lane` and its `reboot`, and `stage.ask_s`, how long one ask may take, `stage.tries`, part 2's
failed try. For the press's own box: PRESS_OWN_REBOOT_UNIT, its safe stop's unit, and
PRESS_OWN_DOWN_S, how long after the send it may take to go down — that unit's own start bound
and a minute. For `green`: PRESS_GATUS, the address of every row's newest result, which
estate.py reads; PRESS_GREEN_BOUND_S and PRESS_GREEN_POLL_S, how long the station waits and how
often it asks — and PRESS_ESTATE_FIRST_S, how long a start waits for green (THE ESTATE FIRST),
which the module sets as a default a drill's runtime drop-in may shorten. For the wall's own box:
PRESS_WALL_BEAT_S, the beat its station waits before the send. One that is missing or malformed
is a refusal: exit 2, nothing touched.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boxes  # noqa: E402 — what the press asks a box, what it sends one, and what it takes from it
import estate  # noqa: E402 — whether the estate is green: the one place that knows how
import feed  # noqa: E402 — the press's lock, part 3's check, and the entry on the hub's feed
import prepare  # noqa: E402 — what the parts do alike: the record, a stop, the prune
import stage  # noqa: E402 — the lift's own way of opening main, which `open` takes (MAIN OPENS)
import walk  # noqa: E402 — each part's stations, and the one way a walk moves

PART = 3
SCHEMA = "press-live/v1"
TAG = "[press-live]"
USAGE = "usage: press-live --roster FILE [--start-back | --after-boot]"
STOP = "stop"
BACKUP = "backup"
GREEN = "green"
OPEN = "open"
# A box's station in walk.py's list of part 3: `reboot-<box>`.
REBOOT = "reboot-"
# The stations this file has code for by their names, beside the reboots of the boxes up to
# the press's own (`has_code`).
STATIONS = (STOP, BACKUP, GREEN, OPEN)
# How often a box is asked before its reboot, a poll apart, before it is given up: a blip of
# the mesh — a box that is up answers its lane's lingering user in a second — two minutes on
# msa2's 15 s.
BEFORE_TRIES = 8
# What a box's answer is kept of, before its reboot and after it, in the record: before it, the
# run of its own reboot unit too, which tells a run newer than the send (A BOX'S OWN WAY DOWN).
BEFORE_KEYS = ("boot_id", "booted", "profile", "pool", "reboot_unit", "reboot_unit_run")
# What a box's station says while it waits its beat before the send — the box the wall's kiosk
# runs on (THE WALL'S OWN BOX), where the page on the wall says the rest in its calm line — and
# once its reboot is sent; then, while its own reboot unit is at work, and once it is on its way
# down (A BOX'S OWN WAY DOWN; Daniel, 2026-11-26, D2 of [[pi-consolidation]] #64: part 3's own
# short words on the wall, the unit's own line in the record and in a hold's page). A line under
# a station holds 25 characters on the wall's panel (app/hub/README.md).
WALL_BEAT = "goes dark in a moment"
SENT = "safe stop and reboot"
SENT_AFTER = "reboot sent"
UNIT_WORKS = "its own reboot at work"
UNIT_DOWN = "going down"
# How a station begins that ends with the box's own reboot unit still at work at its bound: the box
# may yet go down, so msa2's services stay dark as for a box not back (WHERE A RUN HOLDS).
UNIT_PAST = "its own reboot past"
AFTER_KEYS = ("boot_id", "booted", "pool")
# How a run ends that walked all that is built, or met a bad station — and the part's product.
NOT_LIVE = "not live"
# How a run ends that a box did not come back from as it was to, or where the estate did not turn
# green — part 2's word for the same (WHERE A RUN HOLDS).
HELD = "held"
LIVE = feed.PRODUCT[PART]
# The stop's published receipt (modules/stop-pods/stop_pods.py, `Progress`).
RECEIPT_SCHEMA = "stop-pods/v1"
RECEIPT_KEYS = ("started", "updated", "total", "stopped", "absent", "already_down", "done",
                "verdict", "units", "survivors", "failed", "forced", "unread", "keep_up_down",
                "wall_s")
# How often a run reads the stop's progress, and the start-back the stop's state: a drill's
# seam, as the stop's own STOP_SAMPLE_S is.
POLL_S = float(os.environ.get("PRESS_LIVE_POLL_S", "1"))
# How often the backup box is asked again while it does not answer — the jobs' own pre-flight
# asks every ten seconds (hosts/msa2/backups.nix) — and how long one asking may take: a drill's
# seam, as POLL_S is.
ASK_EVERY_S = float(os.environ.get("PRESS_LIVE_ASK_EVERY_S", "10"))
ASK_TRY_S = 60
# A unit between two states: a job still running, starting or being stopped.
BUSY = ("activating", "deactivating", "reloading")
UNIT_RE = re.compile(r"^[A-Za-z0-9@._:\\-]+\.service$")
# Where estate.py asks whether the estate is green: an address over HTTP, as the module spells it.
GATUS_RE = re.compile(r"^https?://[A-Za-z0-9._~:/?&=%\[\]-]+$")
SECONDS_RE = re.compile(r"^[1-9][0-9]*$")
SPACING_RE = re.compile(r"^[0-9]+(\.[0-9]+)?$")
JOB_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# A landing bar's row as Gatus keys it, `<group>_<name>` (THE LANDING BARS).
BAR_RE = re.compile(r"^[a-z0-9][a-z0-9-]*_[a-z0-9][a-z0-9._-]*$")
# What the receipt names, and the few words the band says of it.
PROBLEMS = (("survivors", "left running"), ("failed", "failed"), ("unread", "not read"),
            ("keep_up_down", "kept up and went down"))

# What the shared functions say is said under this program's name.
prepare.TAG = TAG
clip, say, now, iso = prepare.clip, prepare.say, prepare.now, prepare.iso


class Refusal(Exception):
    """Arguments, or a hand-over by the module, this program does not understand: exit 2."""


def parse_args(argv):
    """(the roster's file, what is asked: None for a run, `--start-back` for the unit's stop step,
    `--after-boot` for the boot's trigger)."""
    if (len(argv) in (2, 3) and argv[0] == "--roster"
            and argv[2:] in ([], ["--start-back"], ["--after-boot"])):
        return argv[1], (argv[2] if len(argv) == 3 else None)
    raise Refusal("it takes --roster FILE, then nothing, --start-back or --after-boot, not: %s"
                  % (" ".join(argv) or "(no argument)"))


def handed(environ=None):
    """What the module hands this program (the header, WHAT IT IS HANDED), or Refusal."""
    env = os.environ if environ is None else environ
    unit, progress = env.get("PRESS_STOP_UNIT", ""), env.get("PRESS_STOP_PROGRESS", "")
    keep, mine = env.get("PRESS_KEEP_UP", "").split(), env.get("PRESS_LIVE_UNIT")
    if not UNIT_RE.match(unit):
        raise Refusal("PRESS_STOP_UNIT names no unit: %r" % unit)
    if not prepare.STATE_RE.match(progress):
        raise Refusal("PRESS_STOP_PROGRESS is not an absolute path of plain characters: %r" % progress)
    if not keep or not all(UNIT_RE.match(u) for u in keep):
        # An empty list is a broken hand-over, not "nothing to keep" (the old press's rule).
        raise Refusal("PRESS_KEEP_UP names no units the stop keeps up: %r"
                      % env.get("PRESS_KEEP_UP", ""))
    bounds = {}
    for key in ("PRESS_STOP_BOUND_S", "PRESS_START_BOUND_S", "PRESS_BACKUP_BOUND_S",
                "PRESS_BACKUP_ASK_S", "PRESS_REBOOT_BOUND_S", "PRESS_REBOOT_UNIT_BOUND_S",
                "PRESS_OWN_DOWN_S", "PRESS_GREEN_BOUND_S", "PRESS_ESTATE_FIRST_S"):
        if not SECONDS_RE.match(env.get(key, "")):
            raise Refusal("%s is not a whole number of seconds: %r" % (key, env.get(key, "")))
        bounds[key] = int(env[key])
    if mine is None or (mine and not UNIT_RE.match(mine)):
        raise Refusal("PRESS_LIVE_UNIT names no unit: %r" % mine)
    first, rest, left = (env.get("PRESS_BACKUP_" + key, "").split() for key in ("FIRST", "REST", "LEFT"))
    named = first + rest + left
    if not rest or not all(JOB_RE.match(job) for job in named) or len(set(named)) != len(named):
        # No jobs to take is a broken hand-over, not "nothing to back up": the table is never empty.
        raise Refusal("PRESS_BACKUP_FIRST, _REST and _LEFT do not name the jobs, each once and plainly, "
                      "with some to take after the first: %r, %r, %r" % (first, rest, left))
    fmt = env.get("PRESS_BACKUP_UNIT", "")
    try:
        units_ok = fmt.count("%s") == 1 and all(UNIT_RE.match(fmt % job) for job in first + rest)
    except (TypeError, ValueError):
        units_ok = False
    if not units_ok:
        raise Refusal("PRESS_BACKUP_UNIT is no unit name with one %%s for the job: %r" % fmt)
    for key in ("PRESS_BACKUP_STAMPS", "PRESS_KOPIA"):
        if not prepare.STATE_RE.match(env.get(key, "")):
            raise Refusal("%s is not an absolute path of plain characters: %r" % (key, env.get(key, "")))
    if not SPACING_RE.match(env.get("PRESS_BACKUP_SPACING_S", "")):
        raise Refusal("PRESS_BACKUP_SPACING_S is not a number of seconds: %r"
                      % env.get("PRESS_BACKUP_SPACING_S", ""))
    polls = {}
    for key in ("PRESS_REBOOT_POLL_S", "PRESS_GREEN_POLL_S", "PRESS_WALL_BEAT_S"):
        poll = env.get(key, "")
        if not SPACING_RE.match(poll) or float(poll) <= 0:
            raise Refusal("%s is not a number of seconds above 0: %r" % (key, poll))
        polls[key] = float(poll)
    own_unit = env.get("PRESS_OWN_REBOOT_UNIT", "")
    if not UNIT_RE.match(own_unit):
        raise Refusal("PRESS_OWN_REBOOT_UNIT names no unit: %r" % own_unit)
    if not GATUS_RE.match(env.get("PRESS_GATUS", "")):
        raise Refusal("PRESS_GATUS is no address over HTTP: %r" % env.get("PRESS_GATUS", ""))
    return {"unit": unit, "progress": progress, "keep_up": keep, "mine": mine,
            "stop_s": bounds["PRESS_STOP_BOUND_S"], "start_s": bounds["PRESS_START_BOUND_S"],
            "first": first, "rest": rest, "left": left, "job_unit": fmt,
            "stamps": env["PRESS_BACKUP_STAMPS"], "kopia": env["PRESS_KOPIA"],
            "spacing_s": float(env["PRESS_BACKUP_SPACING_S"]),
            "bound_s": bounds["PRESS_BACKUP_BOUND_S"], "ask_s": bounds["PRESS_BACKUP_ASK_S"],
            "reboot_s": bounds["PRESS_REBOOT_BOUND_S"], "reboot_poll_s": polls["PRESS_REBOOT_POLL_S"],
            "unit_s": bounds["PRESS_REBOOT_UNIT_BOUND_S"],
            "own_unit": own_unit, "own_down_s": bounds["PRESS_OWN_DOWN_S"],
            "gatus": env["PRESS_GATUS"], "green_s": bounds["PRESS_GREEN_BOUND_S"],
            "green_poll_s": polls["PRESS_GREEN_POLL_S"], "wall_beat_s": polls["PRESS_WALL_BEAT_S"],
            "estate_s": bounds["PRESS_ESTATE_FIRST_S"]}


def own_unit():
    """The unit this process runs in, from its cgroup (`0::/system.slice/<unit>`), or None."""
    try:
        with open("/proc/self/cgroup") as f:
            for line in f:
                if line.startswith("0::"):
                    return line.strip().rsplit("/", 1)[-1] or None
    except OSError:
        return None
    return None


def own_index(acts):
    """Where the reboot of the press's own box stands in a walk of part 3 — the one station
    that takes the hub with it (walk.py, `blind`) — or None in a walk without one."""
    own = [i for i, act in enumerate(acts) if act.get("blind")]
    return own[0] if own else None


def has_code(acts, i):
    """Whether this file has code for the station at `i` of a walk of part 3: the stop, the
    snapshots, the reboot of every box — those before the press's own, its own, and those after
    it — the estate turning green and `main` opening. Since #59 that is every station."""
    act = acts[i]
    if act["id"] in STATIONS:
        return True
    return act["id"].startswith(REBOOT) and bool(act.get("box")) and own_index(acts) is not None


def walked(acts, built):
    """The stations a run walks: walk.py's list of part 3, from its first up to `built` — all
    of it where `built` is None, every station before the press's own box's reboot where it is
    feed.py's BEFORE_OWN — or ValueError, where this file has no code for one of them or
    `built` is no station of the list (the header, HOW FAR A RUN WALKS)."""
    ids = [act["id"] for act in acts]
    if built == feed.BEFORE_OWN:
        own = own_index(acts)
        if own is None:
            raise ValueError("feed.py says part 3 is built as far as the boxes before its own, "
                             "and its walk has no box of its own: %s" % ", ".join(ids))
        upto = ids[:own]
    elif built is not None and built not in ids:
        raise ValueError("feed.py says part 3 is built as far as %r, which its walk does not "
                         "have: %s" % (built, ", ".join(ids)))
    else:
        upto = ids if built is None else ids[:ids.index(built) + 1]
    missing = [sid for i, sid in enumerate(upto) if not has_code(acts, i)]
    if missing:
        raise ValueError("part 3 would walk %s, and this program has no code for %s"
                         % (", ".join(upto), ", ".join(missing)))
    return upto


def to_reboot(roster, upto):
    """The roster's boxes a run walking `upto` reboots through their lane, in its order — every
    one but the press's own, whose reboot is the run's own (`own_box`) — or ValueError where the
    roster hands one of them no `reboot` command to send it."""
    lanes = {box["name"]: box for box in roster["boxes"]}
    out = []
    for sid in upto:
        if not sid.startswith(REBOOT):
            continue
        box = lanes.get(sid[len(REBOOT):])
        if box is not None and box.get("own_store"):
            continue
        if box is None or not box.get("reboot"):
            raise ValueError("part 3 would reboot %s, and the roster hands no `reboot` command to "
                             "send it" % sid[len(REBOOT):])
        out.append(box)
    return out


def own_box(roster, upto):
    """The press's own box, where a run walking `upto` reboots it — else None."""
    for box in roster["boxes"]:
        if box.get("own_store") and REBOOT + box["name"] in upto:
            return box
    return None


def after_own(roster):
    """The names of the roster's boxes after the press's own, in its order: those part 3 has
    still to reboot when it asks whether the estate is green."""
    names = [box["name"] for box in roster["boxes"]]
    own = [i for i, box in enumerate(roster["boxes"]) if box.get("own_store")]
    return names[own[0] + 1:] if own else []


def before_own(roster):
    """The roster's boxes before the press's own, in its order."""
    names = [box["name"] for box in roster["boxes"]]
    own = [i for i, box in enumerate(roster["boxes"]) if box.get("own_store")]
    return list(roster["boxes"][:own[0]]) if own and names else []


def split_at_own(roster, rebooting):
    """The boxes a run reboots through their lane (`to_reboot`), split at the press's own: (those
    before it, which the run reboots before its own; those after it, which the run carried on
    after the press's own box's boot reboots once the estate is green)."""
    names = [box["name"] for box in roster["boxes"]]
    own = [i for i, box in enumerate(roster["boxes"]) if box.get("own_store")]
    at = own[0] if own else len(names)
    return ([box for box in rebooting if names.index(box["name"]) < at],
            [box for box in rebooting if names.index(box["name"]) > at])


def as_far_as(sid):
    """A station a run ends at, in a sentence: `its backup`, `kopia's reboot`, `the estate
    turning green` — feed.py's words for the wall's row (BUILT_SAY)."""
    if sid in feed.BUILT_SAY:
        return feed.BUILT_SAY[sid]
    return "%s's reboot" % sid[len(REBOOT):] if sid.startswith(REBOOT) else "its %s" % sid


def span(seconds):
    """A bound in a few words: whole hours as hours — a box's own reboot unit's three — whole
    minutes as minutes, the rest in seconds."""
    if seconds >= 3600 and seconds % 3600 == 0:
        return "%d h" % (seconds // 3600)
    return ("%d min" % (seconds // 60) if seconds >= 60 and seconds % 60 == 0
            else "%d s" % seconds)


def staged_systems(state, update, to_boot):
    """{box: (commit, system)} — what the run of part 2 that staged `update` holds each of the
    roster's boxes `to_boot` to, from its record, as part 2's lift reads it (stage.py,
    `expected`) — or prepare.Unread, where the record cannot be read or names no commit and
    system for one."""
    by = update.get("by") if isinstance(update, dict) else None
    if not (isinstance(by, str) and feed.RUN_RE.match(by)):
        raise prepare.Unread("the staged update names no run of part 2 that staged it: %r" % (by,))
    path = os.path.join(feed.runs_path(state, 2), by, "record.json")
    try:
        with open(path) as f:
            rec = json.load(f)
        repos, boxes_ = rec["repos"], rec["boxes"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise prepare.Unread("the record of run %s of part 2, which staged the update, was not "
                             "read: %s" % (by, clip(e, 160)))
    found = {}
    for box in to_boot:
        name = box["name"]
        entry = boxes_.get(name) if isinstance(boxes_, dict) else None
        commit = ((repos.get(box["repo"]) or {}).get("commit")
                  if isinstance(repos, dict) and isinstance(repos.get(box["repo"]), dict) else None)
        system = entry.get("system") if isinstance(entry, dict) else None
        if not (isinstance(commit, str) and commit and isinstance(system, str) and system):
            raise prepare.Unread("the record of run %s of part 2 names no commit and system for %s"
                                 % (by, name))
        found[name] = (commit, system)
    return found


def bar_repos(roster):
    """The repos whose recipes' landing bars part 3 can read once msa2 is back from its reboot
    (THE LANDING BARS): those with a box rebooted by then — the press's own or one before it —
    and none after it."""
    boxes = roster["boxes"]
    own = [i for i, box in enumerate(boxes) if box.get("own_store")]
    if not own:
        return set()
    return ({box["repo"] for box in boxes[:own[0] + 1]}
            - {box["repo"] for box in boxes[own[0] + 1:]})


def landing_bars(state, update, roster):
    """THE LANDING BARS (the header): [{row, recipe, repo}] — the landing bar of every recipe the
    staged `update` moves, from the record of the run of part 1 that prepared it — or
    prepare.Unread where that record cannot be read or names no pins, or a bar is no Gatus row's
    key or cannot be read at msa2's boot."""
    run = update.get("run") if isinstance(update, dict) else None
    if not (isinstance(run, str) and feed.RUN_RE.match(run)):
        raise prepare.Unread("its landing bars were not read: the staged update names no run of "
                             "part 1 that prepared it: %r" % (run,))
    why, prepared = feed.prepared_record(state, run)
    if why is not None:
        raise prepare.Unread("its landing bars were not read: %s" % why)
    pins = prepared.get("pins")
    subjects = pins.get("subjects") if isinstance(pins, dict) else None
    if not isinstance(subjects, list):
        raise prepare.Unread("its landing bars were not read: run %s's record names no pins" % run)
    readable, found = bar_repos(roster), []
    for subject in subjects:
        if not (isinstance(subject, dict) and subject.get("outcome") == "moved"
                and isinstance(subject.get("detail"), dict) and "bar" in subject["detail"]):
            continue
        row, repo = subject["detail"]["bar"], subject.get("repo")
        recipe = "%s %s → %s" % (subject.get("name") or subject.get("key") or "a recipe",
                                 subject.get("from"), subject.get("to"))
        if not (isinstance(row, str) and BAR_RE.match(row)):
            raise prepare.Unread("%s names a landing bar that is no Gatus row's key: %s"
                                 % (recipe, clip(repr(row), 60)))
        if repo not in readable:
            raise prepare.Unread("%s names the landing bar %s, and part 3 reads a landing bar once "
                                 "msa2 is back, before a box of %s reboots — it would pass on that "
                                 "box's version of before" % (recipe, row, repo))
        found.append({"row": row, "recipe": recipe, "repo": repo})
    return found


def boot_began(stat_text=None):
    """When this boot began — /proc/stat's `btime`, epoch seconds — or None where it cannot be
    read. Pure given `stat_text`."""
    if stat_text is None:
        try:
            with open("/proc/stat") as f:
                stat_text = f.read()
        except OSError:
            return None
    m = re.search(r"^btime\s+(\d+)\s*$", stat_text, re.M)
    return float(m.group(1)) if m else None


def landing_since(rec):
    """(epoch seconds, from what) — the moment a landing bar's results count from (THE LANDING
    BARS): msa2's boot into the update, or where that cannot be read the moment the run was
    carried on, which is later."""
    began = boot_began()
    if began is not None:
        return began, "msa2's boot"
    carried_ = feed.moment((rec.get("carried") or {}).get("at"))
    return (carried_.timestamp() if carried_ is not None else time.time()), "the carry-on"


def short(unit):
    """A unit as the band names it: the service, without its dialect."""
    name = unit[:-len(".service")] if unit.endswith(".service") else unit
    for prefix in ("manamesh-pod-", "container@"):
        if name.startswith(prefix):
            return name[len(prefix):]
    return name


# ---------------------------------------------------------------- the status, and the wall

def write_status(state, process=None):
    """Where part 3 stands, in one file and in part 1's shape (feed.py reads all three alike),
    renamed into place: the run that started last, the newest that has ended and the newest
    that went live, each with the update it carries, and the newest run's walk and sentence
    under its own name. `process` is the caller's own name while its run is in flight. A
    record that cannot be read is `unread` by name and counts as the newest and as ended."""
    runs_dir = feed.runs_path(state, PART)
    newest = finished = went_live = acts = detail = None
    for run_id in sorted(os.listdir(runs_dir)):
        path = os.path.join(runs_dir, run_id, "record.json")
        if not prepare.ID_RE.match(run_id) or not os.path.exists(path):
            continue  # not a run of this program's, or a start that never wrote a record
        try:
            started = prepare.started_of(run_id)
        except ValueError:
            continue  # shaped like a run's name and no moment in time: not a run either
        entry = {"id": run_id, "started": started, "ended": None, "outcome": "unread",
                 "why": [], "update": None}
        acts = detail = None
        try:
            with open(path) as f:
                rec = json.load(f)
            outcome, why = rec.get("outcome"), rec.get("why") or []
            if not isinstance(outcome, str) or not isinstance(why, list):
                raise ValueError("it names no outcome this program wrote")
            update = rec.get("update") if isinstance(rec.get("update"), dict) else {}
            # When each of the three products of the update this run carries was made — none
            # for a run by hand with nothing staged.
            entry.update(outcome=outcome, why=[clip(line) for line in why], ended=rec.get("ended"),
                         update={"prepared": update.get("prepared"), "staged": update.get("staged"),
                                 "live": rec.get("ended") if outcome == LIVE else None})
            acts = prepare.walk_of(rec)
            detail = rec.get("detail") if isinstance(rec.get("detail"), str) else None
        except (OSError, ValueError, AttributeError) as e:
            entry["why"] = ["its record was not read: %s" % clip(e, 200)]
        newest = entry
        if entry["outcome"] != "running":
            finished = entry
        if entry["outcome"] == LIVE:
            went_live = entry
    in_flight = newest is not None and newest["outcome"] == "running"
    status = {"schema": feed.STATUS_SCHEMA, "written": iso(now()), "newest": newest,
              "finished": finished, "prepared": None, "staged": None, "live": went_live,
              "process": process if in_flight else None,
              "walk": ({"run": newest["id"], "point": walk.point(acts), "acts": acts,
                        "detail": detail}
                       if newest is not None and acts is not None else None)}
    tmp = feed.status_path(state, PART) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(status, f, indent=1)
        f.write("\n")
    os.replace(tmp, feed.status_path(state, PART))


# What a write of the status last said it could not do: said once, and again when the reason
# is another (prepare.py's rule for a run's writes for the wall).
_SAID = {"status": None}


def told(state, run_dir, rec, acts):
    """The run's walk has moved: write the record, then the status and the press's entry on the
    hub's feed. The record is what a run stands on; a status or an entry that could not be
    written is said, and the run goes on."""
    rec["walk"] = acts
    prepare.write_record(run_dir, rec)
    try:
        write_status(state, prepare.process_of(os.getpid()))
        _SAID["status"] = None
    except Exception as e:  # noqa: BLE001 — the wall's picture is not what a run stands on
        words = clip("%s: %s" % (type(e).__name__, e))
        if _SAID["status"] != words:
            say("part 3's status was not written at a station, and the wall is not told where "
                "the run stands: %s" % words)
        _SAID["status"] = words
    tell_feed(state, "running", station=True)


def tell_feed(state, mine, station=False):
    """The press's entry on the hub's feed, written anew as of this part (prepare.py,
    `tell_feed`, says what a failure to write it costs: nothing of the run)."""
    prepare.tell_feed(state, mine, station=station, part=PART)


def earlier_walks(runs_dir):
    """The walks of the kept runs of this part: what a station's usual length is taken from."""
    walks = []
    for run_id in sorted(os.listdir(runs_dir)):
        try:
            with open(os.path.join(runs_dir, run_id, "record.json")) as f:
                acts = prepare.walk_of(json.load(f))
        except (OSError, ValueError):
            continue
        if acts is not None:
            walks.append(acts)
    return walks


# ---------------------------------------------------------------- systemd, and the receipt

def systemctl(*args, timeout=30):
    """(exit, what it said) — None for the exit where it could not be run or did not return."""
    try:
        p = subprocess.run(["systemctl", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, clip(e, 200)
    return p.returncode, (p.stdout + p.stderr).strip()


def show(units, props):
    """{unit: {property: value}} as systemd says now, for each unit asked, or None when it could
    not be asked — an answer that does not name each unit asked is no answer."""
    try:
        p = subprocess.run(["systemctl", "show", "-p", "Id", *[arg for prop in props for arg in ("-p", prop)],
                            "--", *units], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    seen, block = {}, {}
    for line in p.stdout.splitlines() + [""]:
        if not line.strip():
            if block.get("Id"):
                seen[block["Id"]] = block
            block = {}
            continue
        key, _, value = line.partition("=")
        block[key] = value
    return seen if set(seen) == set(units) else None


def unit_states(units):
    """{unit: [its ActiveState, its LoadState]} as systemd says now, or None when it could not
    be asked. A unit systemd does not know says `not-found`, and is never taken for one that is
    there (a guessed name reads as a clean run)."""
    if not units:
        return {}
    seen = show(units, ("ActiveState", "LoadState"))
    if seen is None:
        return None
    return {u: [seen[u].get("ActiveState"), seen[u].get("LoadState")] for u in units}


def busy_units(units):
    """The units among these that run or wait to — between two states, or with a job queued —
    by systemd's word now: [] when none does, None where it could not be asked. A start that is
    queued and not yet begun says `inactive` with its `Job` set (systemd 260.5 prints `Job=`
    when there is none), and is never taken for a job that has ended."""
    if not units:
        return []
    seen = show(units, ("ActiveState", "Job"))
    if seen is None:
        return None
    return [u for u in units if seen[u].get("ActiveState") in BUSY or seen[u].get("Job", "").strip()]


def active(states, unit):
    return states is not None and states.get(unit, [None, None]) == ["active", "loaded"]


def read_receipt(path):
    """The stop's progress file as it stands, or None where it is not there or is no JSON."""
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def fresh(receipt, not_before):
    """(the receipt, None) when it is the stop's own, a stop-pods/v1, begun at or after
    `not_before` — this run's, ended or in flight — else (None, why). The stop writes no file
    when it refuses, so one from earlier in the boot would otherwise be read as this run's
    verdict (the old press's `fresh_receipt`)."""
    if not isinstance(receipt, dict):
        return None, "no receipt could be read"
    if receipt.get("schema") != RECEIPT_SCHEMA:
        return None, "the receipt is a %r, not a %s" % (receipt.get("schema"), RECEIPT_SCHEMA)
    started = receipt.get("started")
    if not isinstance(started, str) or started < not_before:
        return None, ("the receipt is an earlier stop's: it began %s, the station %s"
                      % (started, not_before))
    return receipt, None


def receipt_problems(receipt):
    """What an ended receipt says went wrong, each with its units — [(the record's words, the
    band's few words)] — none when it went well (the old press's `stop_summary`)."""
    problems = []
    for key, words in PROBLEMS:
        names = [str(u) for u in receipt.get(key) or []]
        if names:
            problems.append(("%s: %s" % (words, ", ".join(names)),
                             "%d %s: %s" % (len(names), words, ", ".join(short(u) for u in names))))
    if receipt.get("verdict") != "green" and not problems:
        problems.append(("the stop's verdict is %r and it names nothing — its journal says why"
                         % (receipt.get("verdict"),), "verdict %s" % receipt.get("verdict")))
    return problems


def stopped_words(receipt):
    """The band's few words for a stop that went well."""
    if not receipt.get("total"):
        return "nothing to stop"
    forced = receipt.get("forced") or []
    return "%d stopped%s" % (receipt.get("stopped") or 0,
                             ", %d force-killed" % len(forced) if forced else "")


def stopped_sentence(receipt, keep_up):
    forced = receipt.get("forced") or []
    return "%d of %d stopped in %s s, %d already down, %s up%s" % (
        receipt.get("stopped") or 0, receipt.get("total") or 0, receipt.get("wall_s"),
        len(receipt.get("already_down") or []), " and ".join(short(u) for u in keep_up),
        "; docker force-killed %s" % ", ".join(str((f or {}).get("container")) for f in forced)
        if forced else "")


# ---------------------------------------------------------------- the station

def stop_services(rec, conf, moved, child):
    """The station `stop` (the header, THE STOP): the problems, each in the record's words —
    none when the station is done."""
    began = iso(now())
    rec["stop"]["began"] = began
    moved(walk.begin(rec["walk"], STOP, time.time(), doing="asking the estate's one stop"))
    t0 = time.monotonic()
    said = tempfile.TemporaryFile(mode="w+")
    try:
        # systemctl's words go to a file, never a pipe nobody drains (the stop's own rule).
        child["proc"] = subprocess.Popen(["systemctl", "start", "--wait", conf["unit"]],
                                         stdout=said, stderr=subprocess.STDOUT, text=True)
        shown = None
        while child["proc"].poll() is None and time.monotonic() - t0 < conf["stop_s"]:
            receipt, _ = fresh(read_receipt(conf["progress"]), began)
            if receipt is not None and not receipt.get("done"):
                counted = (receipt.get("stopped") or 0, receipt.get("total") or 0)
                if counted != shown:
                    moved(walk.count(rec["walk"], STOP, counted[0], counted[1],
                                     doing="%d of %d stopped" % counted))
                    shown = counted
            time.sleep(POLL_S)
        gave_up = child["proc"].poll() is None
        if gave_up:
            # The client goes; the stop goes on in systemd (its unit bounds itself).
            prepare.end_child(child)
        code = child["proc"].returncode
        child["proc"] = None
        said.seek(0)
        words = clip(said.read(), 300)
    finally:
        said.close()
    receipt, why = fresh(read_receipt(conf["progress"]), began)
    stop = rec["stop"]
    stop.update(ended=iso(now()), took_s=int(round(time.monotonic() - t0)), exit=code,
                said=words or None)
    if receipt is not None:
        stop["receipt"] = {key: receipt.get(key) for key in RECEIPT_KEYS}
    problems = []
    if gave_up:
        problems.append(("the stop had not ended %d s after it began — it goes on in systemd, "
                         "and what it did is not known" % conf["stop_s"],
                         "no end in %d s" % conf["stop_s"]))
    elif receipt is None or receipt.get("done") is not True:
        problems.append(("its receipt was not read: %s%s"
                         % (why or "the stop ended with its receipt still in flight",
                            "; systemctl said: %s" % words if words else ""), "receipt unread"))
    else:
        problems += receipt_problems(receipt)
    keep = unit_states(conf["keep_up"])
    stop["keep_up"] = {u: keep[u][0] for u in conf["keep_up"]} if keep is not None else None
    if keep is None:
        problems.append(("whether the units the stop keeps up are active was not read",
                         "keep-up unread"))
    else:
        down = [u for u in conf["keep_up"] if not active(keep, u)]
        if down:
            problems.append(("kept up and not active by this run's own read: %s" % ", ".join(down),
                             "%d kept up, down: %s" % (len(down), ", ".join(short(u) for u in down))))
    stop["ok"] = not problems
    stop["reason"] = "; ".join(words_ for words_, _ in problems) or None
    # The station ends on the receipt's own count, which the band read last only if it was
    # quick enough to see it.
    acts = rec["walk"]
    if receipt is not None:
        acts = walk.count(acts, STOP, receipt.get("stopped") or 0, receipt.get("total") or 0)
    if problems:
        moved(walk.fail(acts, STOP, time.time(), problems[0][1]))
    else:
        moved(walk.end(acts, STOP, time.time(), did=stopped_words(receipt)))
    return [words_ for words_, _ in problems]


# ---------------------------------------------------------------- every box first

def ask_boxes(rec, conf, moved, to_boot, want):
    """EVERY BOX FIRST (the header), before anything stops: each box the run will reboot asked
    what its own station asks right before its send (boxes.py, `ready`). Returns (the problems,
    in the record's words; the boxes that do not stand on the staged update) — none when every
    box is ready. `want` is {box: (commit, system)}, what part 2 staged, empty with nothing
    staged."""
    moved(walk.begin(rec["walk"], STOP, time.time(), doing="asking the boxes"))
    rec["ready"] = {}
    problems, off, briefs = [], [], []
    for box in to_boot:
        name = box["name"]
        said, unread = ask_tries(box, conf)
        if said is None:
            how, brief, words = boxes.UNREAD, "unread", "it was not read, asked %d times: %s" % (
                BEFORE_TRIES, unread)
        else:
            how, brief, words, _ = boxes.ready(said, want.get(name), conf["tries"])
        rec["ready"][name] = {"ok": how == boxes.READY, "brief": brief, "words": words,
                              "said": kept(said, BEFORE_KEYS)}
        if how == boxes.READY:
            continue
        briefs.append("%s: %s" % (name, brief))
        if words.startswith(boxes.OFF_UPDATE + ": "):
            off.append(name)
            problems.append("%s does not stand on the staged update — %s"
                            % (name, words[len(boxes.OFF_UPDATE) + 2:]))
        else:
            problems.append("%s: %s" % (name, words))
    if problems:
        moved(walk.fail(rec["walk"], STOP, time.time(), clip(", ".join(briefs), 80)))
    return problems, off


# ---------------------------------------------------------------- the backup box, and the snapshots

def job_unit(conf, job):
    """A job's unit, by the module's one spelling of it (PRESS_BACKUP_UNIT)."""
    return conf["job_unit"] % job


def ask_kopia(conf):
    """The jobs' own pre-flight question of the backup box, `kopia-mesh repository status`: (its
    exit — None where it could not be run or did not return in ASK_TRY_S — and its last words)."""
    try:
        p = subprocess.run([conf["kopia"], "repository", "status"], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=ASK_TRY_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, clip(e, 200)
    lines = [line.strip() for line in (p.stdout + p.stderr).splitlines() if line.strip()]
    return p.returncode, clip(lines[-1], 200) if lines else ""


def ask_box(rec, conf, moved):
    """THE BACKUP BOX (the header), before the stop: the problems, in the record's words — none
    when the box answered."""
    t0 = time.monotonic()
    box = {"asked": iso(now()), "answered": False, "tries": 0, "took_s": None, "said": None}
    rec["backup"]["box"] = box
    moved(walk.begin(rec["walk"], STOP, time.time(), doing="asking the backup box"))
    while True:
        box["tries"] += 1
        code, said = ask_kopia(conf)
        box["said"] = said or None
        if code == 0:
            box["answered"] = True
            break
        if time.monotonic() - t0 >= conf["ask_s"]:
            break
        if box["tries"] == 1:
            moved(walk.count(rec["walk"], STOP, None,
                             doing="the backup box does not answer — asking again"))
        time.sleep(ASK_EVERY_S)
    box["took_s"] = int(round(time.monotonic() - t0))
    if box["answered"]:
        return []
    moved(walk.fail(rec["walk"], STOP, time.time(), "backup box silent"))
    return ["did not answer in %d s, asked %d times%s"
            % (box["took_s"], box["tries"], ": %s" % box["said"] if box["said"] else "")]


def stamped(conf, job):
    """(when the job last wrote its stamp, as an epoch, or None where it has none; why it could
    not be read, or None) — a stamp that is not there is told from one that could not be read."""
    try:
        return os.stat(os.path.join(conf["stamps"], job)).st_mtime, None
    except FileNotFoundError:
        return None, None
    except OSError as e:
        return None, clip(e, 200)


def end_clients(child):
    """The job clients a run started and still waits on: ended, each — the jobs themselves go
    on in systemd, as a stop does when its client goes."""
    for proc, _ in (child.get("jobs") or {}).values():
        prepare.end_child({"proc": proc})


def take_snapshots(rec, conf, moved, child):
    """The station `backup` (the header, THE SNAPSHOTS): the problems, each in the record's
    words — none when the station is done."""
    snap = rec["backup"]
    first, rest = conf["first"], conf["rest"]
    jobs = first + rest
    snap["began"] = iso(now())
    snap["jobs"] = {job: {"unit": job_unit(conf, job), "started": None, "ended": None,
                          "took_s": None, "exit": None, "said": None, "stamp": None, "ok": None,
                          "reason": None} for job in jobs}
    moved(walk.begin(rec["walk"], BACKUP, time.time(), n=len(jobs), doing="starting the jobs"))
    t0 = time.monotonic()
    deadline = t0 + conf["bound_s"]
    clients = child.setdefault("jobs", {})
    began_t, ended_t = {}, {}
    shown = [None]

    def start(job):
        said = tempfile.TemporaryFile(mode="w+")
        began_t[job] = time.time()
        snap["jobs"][job]["started"] = iso(now())
        # `--wait` returns when the job has ended — the night's own, where it was running
        # already — and its exit says how; its words go to a file, never a pipe nobody drains.
        clients[job] = (subprocess.Popen(["systemctl", "start", "--wait", "--", job_unit(conf, job)],
                                         stdin=subprocess.DEVNULL, stdout=said,
                                         stderr=subprocess.STDOUT, text=True), said)

    def ended(job):
        if job in clients and clients[job][0].poll() is not None:
            ended_t.setdefault(job, time.time())
            return True
        return False

    def tell(doing=None):
        done = sum(1 for job in jobs if ended(job))
        words = doing or "%d of %d taken" % (done, len(jobs))
        if (done, words) != shown[0]:
            moved(walk.count(rec["walk"], BACKUP, done, doing=words))
            shown[0] = (done, words)

    def wait(done, until, doing=None):
        while not done():
            left = until - time.monotonic()
            if left <= 0:
                break
            tell(doing)
            time.sleep(min(POLL_S, left))
        tell(doing)

    # First, each alone: a job whose service the stop keeps up stops and starts it itself.
    for job in first:
        if time.monotonic() >= deadline:
            break
        start(job)
        wait(lambda: ended(job), deadline, "%s's own window" % job)
    # Then the rest, one every PRESS_BACKUP_SPACING_S seconds, side by side.
    for i, job in enumerate(rest):
        if time.monotonic() >= deadline:
            break
        start(job)
        if i < len(rest) - 1:
            wait(lambda: False, min(time.monotonic() + conf["spacing_s"], deadline))
    wait(lambda: all(ended(job) for job in clients), deadline)
    took = int(round(time.monotonic() - t0))

    failed, running, unstarted, unstamped = [], [], [], []
    for job in jobs:
        one = snap["jobs"][job]
        if job not in clients:
            unstarted.append(job)
            one.update(ok=False, reason="not started: the snapshots' time had run out")
            continue
        proc, said = clients[job]
        still = not ended(job)
        if still:
            prepare.end_child({"proc": proc})  # the client goes; the job goes on in systemd
        said.seek(0)
        words = clip(said.read(), 300) or None
        said.close()
        one["said"] = words
        if still:
            running.append(job)
            one.update(ok=False, reason="still running %d s after the snapshots began — it goes on "
                                        "in systemd" % took)
            continue
        stamp, unread = stamped(conf, job)
        one.update(ended=iso(datetime.datetime.fromtimestamp(ended_t[job], datetime.timezone.utc)),
                   took_s=int(round(ended_t[job] - began_t[job])), exit=proc.returncode,
                   stamp=iso(datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc))
                   if stamp is not None else None)
        if proc.returncode != 0:
            failed.append(job)
            one.update(ok=False, reason="its start returned %d%s — journalctl -u %s"
                       % (proc.returncode, ": %s" % words if words else "", one["unit"]))
        elif stamp is None or stamp < began_t[job]:
            unstamped.append(job)
            one.update(ok=False, reason="it ended well and its stamp is not newer than its start: %s"
                       % ("it could not be read: %s" % unread if unread
                          else "the last is from %s" % one["stamp"] if stamp is not None
                          else "it has none"))
        else:
            one["ok"] = True

    problems = []
    if failed:
        problems.append(("failed: %s" % ", ".join(job_unit(conf, j) for j in failed),
                         "%d failed: %s" % (len(failed), ", ".join(failed))))
    if running:
        problems.append(("still running %d s after the station began, its bound — they go on in "
                         "systemd: %s" % (took, ", ".join(job_unit(conf, j) for j in running)),
                         "no end in %d s: %s" % (conf["bound_s"], ", ".join(running))))
    if unstarted:
        problems.append(("not started, the bound having passed: %s" % ", ".join(unstarted),
                         "%d not started" % len(unstarted)))
    if unstamped:
        problems.append(("ended well and wrote no stamp after its start: %s" % ", ".join(unstamped),
                         "%d unstamped: %s" % (len(unstamped), ", ".join(unstamped))))
    # From the other side: every unit of the stop's list still down, each unit it keeps up up.
    receipt = rec["stop"].get("receipt") or {}
    held = ([str(u) for u in (receipt.get("units") or {})]
            + [str(u) for u in (receipt.get("already_down") or [])])
    states = unit_states(held + list(conf["keep_up"]))
    if states is None:
        snap["after"] = None
        problems.append(("whether the services stayed off, and the units the stop keeps up stayed "
                         "up, was not read", "services unread"))
    else:
        came_back = [u for u in held if states[u][0] not in ("inactive", "failed")]
        down = [u for u in conf["keep_up"] if not active(states, u)]
        snap["after"] = {"came_back": came_back, "keep_up": {u: states[u][0] for u in conf["keep_up"]}}
        if came_back:
            problems.append(("up again after the stop, and would run through the reboots: %s"
                             % ", ".join(came_back),
                             "%d came back: %s" % (len(came_back), ", ".join(short(u) for u in came_back))))
        if down:
            problems.append(("kept up and not active after the snapshots: %s" % ", ".join(down),
                             "%d kept up, down: %s" % (len(down), ", ".join(short(u) for u in down))))
    snap.update(ended=iso(now()), took_s=took, ok=not problems,
                reason="; ".join(words_ for words_, _ in problems) or None)
    taken = sum(1 for job in jobs if snap["jobs"][job]["ok"])
    acts = walk.count(rec["walk"], BACKUP, taken, len(jobs))
    if problems:
        moved(walk.fail(acts, BACKUP, time.time(), problems[0][1]))
    else:
        moved(walk.end(acts, BACKUP, time.time(), did="%d taken" % taken))
    return [words_ for words_, _ in problems]


def snapshots_sentence(snap, left):
    jobs = snap.get("jobs") or {}
    return "%d of %d taken in %s s%s" % (
        sum(1 for one in jobs.values() if one.get("ok")), len(jobs), snap.get("took_s"),
        ", %s left to its own box's turn" % ", ".join(left) if left else "")


def wait_for_snapshots(conf):
    """Wait, up to the snapshots' bound, while any job the station takes runs or waits to (the
    header, THE START-BACK): (the seconds waited, the units still running — [] when none), or
    (the seconds waited, None) where systemd could not say."""
    units = [job_unit(conf, job) for job in conf["first"] + conf["rest"]]
    t0 = time.monotonic()
    while True:
        running = busy_units(units)
        waited = int(round(time.monotonic() - t0))
        if not running or time.monotonic() - t0 >= conf["bound_s"]:
            return waited, running
        time.sleep(POLL_S)


def carried(state, staged):
    """The update a run carries, for its record: None with nothing staged — a run by hand on
    what each box runs — else its name, when it was staged and by which run of part 2, and when
    part 1 prepared it, where that run's record says."""
    if not isinstance(staged, dict):
        return None
    run, prepared = staged.get("run"), None
    if isinstance(run, str) and feed.RUN_RE.match(run):
        try:
            with open(os.path.join(feed.runs_path(state), run, "record.json")) as f:
                prepared = json.load(f).get("ended")
        except (OSError, ValueError, AttributeError):
            prepared = None
    return {"run": run, "staged": staged.get("at"), "by": staged.get("by"),
            "prepared": prepared if isinstance(prepared, str) else None}


# ---------------------------------------------------------------- the reboots

def kept(said, keys):
    return {key: said.get(key) for key in keys} if isinstance(said, dict) else None


def reboot_box(rec, conf, moved, box, update, sent=SENT):
    """A box's station, `reboot-<box>` (the header, THE REBOOTS, and THE BOXES AFTER THE PRESS'S
    OWN): the problems, each in the record's words — none when the box is back on the system it
    was to boot. `update` is (commit, system), what part 2 staged on it, or None with nothing
    staged; `sent` is what the station says once the reboot is sent. The box the wall's kiosk
    runs on waits its beat first (THE WALL'S OWN BOX)."""
    name = box["name"]
    sid = REBOOT + name
    one = {"asked": None, "exit": None, "said": None, "taken": None, "before": None, "want": None,
           "beat_s": None, "away": None, "unit": None, "back": None, "took_s": None, "after": None,
           "ok": None, "reason": None}
    rec["reboots"][name] = one
    moved(walk.begin(rec["walk"], sid, time.time(), doing="asking it before its reboot"))

    def bad(brief, reason):
        one.update(ok=False, reason=reason)
        moved(walk.fail(rec["walk"], sid, time.time(), brief))
        return ["%s: %s" % (name, reason)]

    # Before: its boot id, its next boot and its pool.
    said, unread = None, None
    for attempt in range(BEFORE_TRIES):
        try:
            said = boxes.ask(box, conf["lane_ask_s"])
            break
        except boxes.Unread as e:
            unread = str(e)
            if attempt + 1 < BEFORE_TRIES:
                time.sleep(conf["reboot_poll_s"])
    if said is None:
        return bad("unread — not rebooted", "it was not read before its reboot, asked %d times: "
                   "%s — it was not rebooted" % (BEFORE_TRIES, unread))
    one["before"] = kept(said, BEFORE_KEYS)
    how, brief, words, want = boxes.ready(said, update, conf["tries"])
    if how != boxes.READY:
        return bad(brief, "%s — it was not rebooted" % words)
    one["want"] = want

    # The wall's own box: the station says that the wall goes dark, and waits for the page on
    # the wall to draw it before the send takes the page away (THE WALL'S OWN BOX).
    if box.get("wall"):
        one["beat_s"] = conf["wall_beat_s"]
        moved(walk.count(rec["walk"], sid, None, doing=WALL_BEAT))
        time.sleep(conf["wall_beat_s"])

    # The reboot. The record says it was sent before it is — so that the stop step of a run
    # killed here waits for the box (the header, THE START-BACK) — and then how the send ended.
    one["asked"] = iso(now())
    moved(walk.count(rec["walk"], sid, None, doing=sent))
    t0 = time.monotonic()
    code, said_words = boxes.send(box, conf["lane_ask_s"])
    one.update(exit=code, said=said_words or None, taken=boxes.taken(code))
    if one["taken"] is False:
        return bad("reboot refused", "its lane refused the reboot, exit %d%s"
                   % (code, ": %s" % said_words if said_words else ""))
    moved(rec["walk"])

    # The wait (A BOX'S OWN WAY DOWN): asked a poll apart until it answers from a new boot. While
    # its own reboot unit is at work the station waits for it, up to the unit's bound from the send;
    # a run of it newer than the send that failed, the box not going down, ends the station at once;
    # otherwise the box has the reboots' bound to answer from a new boot, from the send or from the
    # last ask that found its unit at work.
    last = ("away", "it was not asked yet")
    worked, at_work, doing = None, False, sent
    while True:
        at_work = False
        try:
            heard = boxes.ask(box, conf["lane_ask_s"])
        except boxes.Unread as e:
            heard, last = None, ("away", str(e))
            if one["away"] is None:
                one["away"] = iso(now())
                doing = "away — waiting for its boot"
                moved(walk.count(rec["walk"], sid, None, doing=doing))
        if heard is not None:
            how, brief, words = boxes.back(heard, one["before"], want)
            last = (brief if how == boxes.WAITING else how, words)
            if how == boxes.BACK:
                one.update(back=iso(now()), took_s=int(round(time.monotonic() - t0)),
                           after=kept(heard, AFTER_KEYS), ok=True)
                moved(walk.end(rec["walk"], sid, time.time(), did="back in %d s" % one["took_s"]))
                say("%s: back in %d s — %s" % (name, one["took_s"], words))
                return []
            if how == boxes.FAILED:
                one["after"] = kept(heard, AFTER_KEYS)
                return bad(brief, words)
            if how == boxes.WAITING and brief == "not down yet":
                # On its boot of before: what its own way down is doing.
                kind, ubrief, uwords = boxes.unit(heard, one["before"])
                one["unit"] = dict(kept(heard, boxes.UNIT_KEYS), seen=kind,
                                   worked_s=one["unit"]["worked_s"] if one["unit"] else None)
                one["unit"]["reboot_unit_said"] = boxes.one_line(heard.get("reboot_unit_said") or "")
                if kind == boxes.FAILED:
                    return bad(ubrief, "%s — it never went down" % uwords)
                if kind == boxes.WORKING:
                    at_work, worked = True, time.monotonic()
                    one["unit"]["worked_s"] = int(round(worked - t0))
                if kind != boxes.NONE:
                    last = ("not down yet", uwords)
                now_doing = (UNIT_WORKS if kind == boxes.WORKING else UNIT_DOWN
                             if kind in (boxes.GOING_DOWN, boxes.ENDED) else doing)
                if now_doing != doing:
                    doing = now_doing
                    moved(walk.count(rec["walk"], sid, None, doing=doing))
            elif how != boxes.WAITING or brief != "not down yet":
                # From a new boot, and not there yet: what it said is kept as it comes.
                one["after"] = kept(heard, AFTER_KEYS)
        deadline = (t0 + conf["unit_s"] if at_work
                    else max(t0, worked if worked is not None else t0) + conf["reboot_s"])
        if time.monotonic() >= deadline:
            break
        time.sleep(max(0.0, min(conf["reboot_poll_s"], deadline - time.monotonic())))
    bound, kind, words = span(conf["reboot_s"]), last[0], last[1]
    if at_work:
        return bad("%s %s" % (UNIT_PAST, span(conf["unit_s"])), "%s %s after its reboot was sent "
                   "— it never went down" % (words, span(conf["unit_s"])))
    since = ("its own reboot unit was last at work" if worked is not None
             else "its reboot was sent")
    if kind == "away":
        return bad("not back in %s" % bound, "it did not answer from a new boot within %s of its "
                   "reboot: %s" % (bound, words) if worked is None else
                   "it did not answer from a new boot within %s after %s: %s" % (bound, since, words))
    if kind == "not down yet":
        return bad("never went down", "it still answered from its boot of before %s after %s%s" % (
            bound, since, "" if words == "it answers from its boot of before" else " — %s" % words))
    if kind == "pool not there yet":
        return bad("pool not there", "%s, %s after %s" % (words, bound, since))
    return bad("unread on the box", "%s, %s after %s" % (words, bound, since))


def unpark(state, rec):
    """The run no longer waits to be carried on: its file goes, and its record says so."""
    feed.drop_carry(state)
    rec["parked"] = None


def reboot_own(rec, conf, moved, state, box, update):
    """The press's own box's station, `reboot-<own>`, up to its way down (the header, THE PRESS'S
    OWN REBOOT). It returns only where the box does not go down — its problems, each in the
    record's words; on the box's way down the shutdown's stop ends the run where it waits, as
    one that waits to be carried on (`run`). `update` is (commit, system), what part 2 staged
    on it, or None with nothing staged."""
    name = box["name"]
    sid = REBOOT + name
    one = {"asked": None, "exit": None, "said": None, "taken": None, "before": None, "want": None,
           "away": None, "back": None, "took_s": None, "after": None, "ok": None, "reason": None,
           "own": True}
    rec["reboots"][name] = one
    moved(walk.begin(rec["walk"], sid, time.time(), doing="asking it before its reboot"))

    def bad(brief, reason):
        unpark(state, rec)
        one.update(ok=False, reason=reason)
        moved(walk.fail(rec["walk"], sid, time.time(), brief))
        return ["%s: %s" % (name, reason)]

    # Before: as any box, through its lane — the lane's status script on this box.
    said, unread = None, None
    for attempt in range(BEFORE_TRIES):
        try:
            said = boxes.ask(box, conf["lane_ask_s"])
            break
        except boxes.Unread as e:
            unread = str(e)
            if attempt + 1 < BEFORE_TRIES:
                time.sleep(conf["reboot_poll_s"])
    if said is None:
        return bad("unread — not rebooted", "it was not read before its reboot, asked %d times: "
                   "%s — it was not rebooted" % (BEFORE_TRIES, unread))
    one["before"] = kept(said, BEFORE_KEYS)
    how, brief, words, want = boxes.ready(said, update, conf["tries"])
    if how != boxes.READY:
        return bad(brief, "%s — it was not rebooted" % words)
    one["want"] = want

    # The hand-over, before the send: the file that keeps the run in flight across the box's
    # reboot (feed.py, A RUN THAT CARRIES ON), and the record that says it waits for it.
    sent = now()
    carry = {"run": rec["id"], "box": name, "boot_id": said["boot_id"], "since": iso(sent),
             "until": iso(sent + datetime.timedelta(seconds=conf["reboot_s"]))}
    one["asked"] = carry["since"]
    rec["parked"] = dict(carry)
    feed.write_carry(state, **carry)
    moved(walk.count(rec["walk"], sid, None, doing="safe stop and reboot"))
    code, said_words = systemctl("start", "--no-block", "--", conf["own_unit"])
    one.update(exit=code, said=said_words or None, taken=code == 0)
    if code != 0:
        return bad("reboot refused", "its safe stop was not started — systemctl start %s %s%s"
                   % (conf["own_unit"], "exit %d" % code if code is not None else "did not return",
                      ": %s" % said_words if said_words else ""))
    moved(rec["walk"])

    # Its way down: the shutdown's stop ends the run here. Until the box goes down, its safe
    # stop's own bound and a minute (PRESS_OWN_DOWN_S).
    deadline = time.monotonic() + conf["own_down_s"]
    while True:
        word = system_state()
        if word == "stopping":
            if one["away"] is None:
                one["away"] = iso(now())
                moved(rec["walk"])
                say("%s: going down by part 3's own reboot — the run carries on after its boot"
                    % name)
        elif time.monotonic() >= deadline:
            return bad("never went down", "it was not going down %s after its safe stop was "
                       "started — systemd says %s; the reboot did not happen"
                       % (span(conf["own_down_s"]), word or "nothing"))
        time.sleep(POLL_S)


def own_back(rec, conf, moved, box, heard, carry):
    """The press's own box read back after its reboot, in the run that carries on (the header,
    THE CARRY-ON): its problems, each in the record's words — none when it is back on the system
    it was to boot. `heard` is its first answer from this boot."""
    name = box["name"]
    sid = REBOOT + name
    one = rec["reboots"].setdefault(name, {"own": True})
    sent, until = feed.moment(carry["since"]), feed.moment(carry["until"])
    moved(walk.count(rec["walk"], sid, None, doing="asking it after its reboot"))

    def bad(brief, reason):
        one.update(ok=False, reason=reason)
        moved(walk.fail(rec["walk"], sid, time.time(), brief))
        return ["%s: %s" % (name, reason)]

    # The bound in words is the run's own, from its file: the time it was given at its send.
    bound = span(max(1, int((until - sent).total_seconds())))
    while True:
        took = int((now() - sent).total_seconds())
        if heard is not None:
            one["after"] = kept(heard, AFTER_KEYS)
        if now() > until:
            return bad("not back in %s" % bound, "it was not read back from a new boot within %s of "
                       "its reboot — %d s after it, the run is not carried on" % (bound, took))
        if heard is not None:
            how, brief, words = boxes.back(heard, one.get("before") or {}, one.get("want"))
            if how == boxes.BACK:
                one.update(back=iso(now()), took_s=took, ok=True)
                moved(walk.end(rec["walk"], sid, time.time(), did="back in %d s" % took))
                say("%s: back in %d s — %s" % (name, took, words))
                return []
            if how == boxes.FAILED:
                return bad(brief, words)
        time.sleep(conf["reboot_poll_s"])
        try:
            heard = boxes.ask(box, conf["lane_ask_s"])
        except boxes.Unread:
            heard = None


def reds_words(reds):
    """The red rows in the band's few words: `2 rows red — hosts_forgebee, hosts_nixci`."""
    shown = ", ".join(reds[:3]) + (", …" if len(reds) > 3 else "")
    return "%d row%s red — %s" % (len(reds), "" if len(reds) == 1 else "s", shown)


def asking(still, bound_s):
    """What the record keeps of one wait for the estate to be green — a start's (THE ESTATE
    FIRST) or the station `green`'s — before its first ask."""
    return {"began": iso(now()), "ended": None, "took_s": None, "asks": 0, "verdict": None,
            "reds": [], "why": None, "excused": estate.excused(still), "bound_s": bound_s,
            "ok": None, "reason": None}


def bars_words(rows):
    """The landing bars waited for, in the band's few words: `landing bar not yet — <row>`."""
    shown = ", ".join(rows[:2]) + (", …" if len(rows) > 2 else "")
    return "landing bar%s not yet — %s" % ("" if len(rows) == 1 else "s", shown)


def until_green(conf, still, bound_s, kept, band, bars=None):
    """Ask estate.py every PRESS_GREEN_POLL_S seconds, up to `bound_s` from now, whether the
    estate is green — with the reboot debt of the boxes `still` to reboot excused — each answer
    kept in `kept`, the record's, and the band's few words handed to `band` whenever they
    change: (whether it turned green, the seconds it took). With `bars` — {row: the moment its
    results count from}, the landing bars of the update the run carries (THE LANDING BARS) —
    green waits for each bar too, from the same read, what each was answered kept in
    `kept["bars"]` and a bar met kept met; a bar's own red ends the wait at once, not green,
    `kept["failed"]` naming its row."""
    t0 = time.monotonic()
    shown = None
    while True:
        waiting = {row: since for row, since in (bars or {}).items()
                   if kept["bars"][row]["answer"] != estate.MET}
        if bars:
            verdict, reds, why, judged = estate.landing(conf["gatus"], still, waiting)
        else:
            (verdict, reds, why), judged = estate.green(conf["gatus"], still), {}
        took = int(round(time.monotonic() - t0))
        kept.update(asks=kept["asks"] + 1, verdict=verdict, reds=reds, why=why)
        for row, (answer, words, at) in judged.items():
            kept["bars"][row].update(answer=answer, words=words, at=at,
                                     met=iso(now()) if answer == estate.MET else None)
        failed = sorted(row for row, (answer, _, _) in judged.items() if answer == estate.FAILED)
        if failed:
            kept["failed"] = failed[0]
            return False, took
        not_yet = sorted(row for row, (answer, _, _) in judged.items() if answer != estate.MET)
        if verdict == estate.GREEN and not not_yet:
            return True, took
        doing = (reds_words(reds) if verdict == estate.RED
                 else "Gatus unread — %s" % clip(why, 80) if verdict == estate.UNREAD
                 else bars_words(not_yet))
        if doing != shown:
            band(doing)
            shown = doing
        left = bound_s - (time.monotonic() - t0)
        if left <= 0:
            return False, took
        time.sleep(min(conf["green_poll_s"], left))


def bar_of(kept, row):
    """A landing bar in a sentence: `the landing bar of <recipe>, <row>`."""
    return "the landing bar of %s, %s" % (" and ".join(kept["bars"][row]["recipes"]), row)


def not_green(kept, bound_s, since):
    """A wait that ended with the estate not green, in words: (the record's reason, the
    band's), `since` saying from when it is counted — a landing bar's own red, which ends it at
    once (THE LANDING BARS); else, at its bound, the rows still red or Gatus unread, and every
    landing bar not met."""
    bars = kept.get("bars") or {}
    if kept.get("failed"):
        row = kept["failed"]
        return ("%s, went red after msa2 booted into the update — the new version fails the work: "
                "%s" % (bar_of(kept, row), bars[row]["words"]), "landing bar red — %s" % row)
    bound = span(bound_s)
    reasons, failed = [], None
    if kept["verdict"] == estate.RED:
        reasons.append("still red %s after %s: %s" % (bound, since, ", ".join(kept["reds"])))
        failed = "still red at %s — %s" % (bound, reds_words(kept["reds"]).split(" — ", 1)[1])
    elif kept["verdict"] == estate.UNREAD:
        reasons.append("Gatus was not read %s after %s: %s" % (bound, since, kept["why"]))
        failed = "Gatus unread"
    not_met = sorted(row for row, one in bars.items() if one["answer"] != estate.MET)
    for row in not_met:
        reasons.append("%s, has no green since msa2 booted into the update, %s after %s — %s"
                       % (bar_of(kept, row), bound, since, bars[row]["words"] or "never asked"))
    return "; ".join(reasons), failed or "landing bar not met at %s — %s" % (bound, ", ".join(not_met))


def estate_first(rec, conf, moved, still):
    """THE ESTATE FIRST (the header), before any box is asked and before anything stops: its
    problems, in the record's words — none once the estate is green. `still` names every box
    the run reboots, whose reboot debt is excused."""
    e = asking(still, conf["estate_s"])
    rec["estate"] = e
    moved(walk.begin(rec["walk"], STOP, time.time(), doing="asking whether the estate is green"))
    ok, took = until_green(conf, still, conf["estate_s"], e,
                           lambda doing: moved(walk.count(rec["walk"], STOP, None, doing=doing)))
    e.update(ended=iso(now()), took_s=took, ok=ok)
    if ok:
        if e["asks"] > 1:
            say("the estate is green, %d s after the run began to ask" % took)
        return []
    e["reason"], failed = not_green(e, conf["estate_s"], "the run began to ask")
    moved(walk.fail(rec["walk"], STOP, time.time(), failed))
    return [e["reason"]]


def wait_green(rec, conf, moved, still):
    """The station `green` (the header, THE ESTATE TURNING GREEN): its problems, in the record's
    words — none once the estate is green. `still` names the boxes part 3 has still to reboot,
    whose reboot debt is excused."""
    g = asking(still, conf["green_s"])
    # The landing bars of the update the run carries, each with the recipes that name it, and
    # the moment their results count from (THE LANDING BARS).
    recipes = {}
    for one in rec.get("bars") or []:
        recipes.setdefault(one["row"], []).append(one["recipe"])
    bars = None
    if recipes:
        since, counted = landing_since(rec)
        g.update(since=estate.when(since), since_from=counted, failed=None,
                 bars={row: {"recipes": names, "answer": None, "words": None, "at": None,
                             "met": None} for row, names in sorted(recipes.items())})
        bars = {row: since for row in recipes}
        say("the landing bars of the update: %s — results count from %s, %s"
            % (", ".join(sorted(recipes)), counted, g["since"]))
    rec["green"] = g
    moved(walk.begin(rec["walk"], GREEN, time.time(), doing="asking whether the estate is green"))
    ok, took = until_green(conf, still, conf["green_s"], g,
                           lambda doing: moved(walk.count(rec["walk"], GREEN, None, doing=doing)),
                           bars)
    g.update(ended=iso(now()), took_s=took, ok=ok)
    if ok:
        met = (", %d landing bar%s met" % (len(recipes), "" if len(recipes) == 1 else "s")
               if recipes else "")
        moved(walk.end(rec["walk"], GREEN, time.time(), did="green in %d s%s" % (took, met)))
        say("the estate is green, %d s after msa2 was back%s" % (took, met))
        return []
    g["reason"], failed = not_green(g, conf["green_s"], "it began")
    moved(walk.fail(rec["walk"], GREEN, time.time(), failed))
    return [g["reason"]]


def open_main(rec, roster, state, moved):
    """The station `open` (the header, MAIN OPENS): the lift's own way of opening `main`
    (stage.py, `open_doors`), under the lock this run holds — its problems, in the record's
    words, none once `main` is open everywhere and the entry says so. With an update staged it
    reads every box first and marks the update live once each has booted it; with nothing
    staged it finds `main` open, as a run by hand left it, and marks nothing."""
    o = {"began": iso(now()), "ended": None, "took_s": None, "staged": rec.get("update") is not None,
         "boxes": None, "repos": None, "left": None, "live": None, "ok": None, "reason": None}
    rec["open"] = o
    moved(walk.begin(rec["walk"], OPEN, time.time(), doing="main opening"))
    t0 = time.monotonic()
    done = stage.open_doors(roster, state, by="part 3, run %s" % rec["id"],
                            tell=lambda line: say("main: %s" % line))
    o.update(ended=iso(now()), took_s=int(round(time.monotonic() - t0)), boxes=done["boxes"],
             repos=done["repos"] or None, left=done["left"] or None, live=done["live"])
    if done["ok"] and (done["live"] is not None or not o["staged"]):
        o["ok"] = True
        did = "main open — live" if done["live"] is not None else "main stood open — nothing staged"
        moved(walk.end(rec["walk"], OPEN, time.time(), did=did))
        return []
    if done["ok"]:
        # Opened, with an update staged that was not marked live: only a lift told `--anyway`
        # does that, and this station never tells it so.
        o["reason"] = "main was opened and the update was not marked live"
    elif done["left"]:
        o["reason"] = done["why"]
    else:
        o["reason"] = done["why"] or "main was not opened, and the lift's work did not say why"
    not_booted = [row[0] for row in done["boxes"] or () if row[1] != boxes.BOOTED]
    if done["left"]:
        name = next(iter(done["left"]))  # the first in the press's order of repos
        brief = "main not opened: %s — %s" % (name, clip(done["left"][name], 60))
    elif not_booted:
        brief = "main not opened: %s not booted" % ", ".join(not_booted)
    else:
        brief = "main not opened: %s" % clip(o["reason"], 60)
    o["ok"] = False
    moved(walk.fail(rec["walk"], OPEN, time.time(), brief))
    return ["main was not opened: %s" % o["reason"]]


def after_sentence(rec, later):
    """What the reboots of the boxes after the press's own did, for the run's sentence: `nixci
    back in 37 s, wallbee back in 44 s` — each box its station reached."""
    parts = []
    for box in later:
        one = (rec.get("reboots") or {}).get(box["name"])
        if not isinstance(one, dict):
            continue
        parts.append("%s back in %d s" % (box["name"], one.get("took_s") or 0) if one.get("ok")
                     else "%s: %s" % (box["name"], one.get("reason") or "not back"))
    return ", ".join(parts)


def reboots_sentence(rec):
    """What the reboots did, for the run's sentence: `nas back in 52 s, kopia back in 70 s`. The
    press's own box, while it is on its way down and back, is the run's own to say."""
    parts = []
    for name, one in (rec.get("reboots") or {}).items():
        if one.get("own") and one.get("ok") is None:
            continue
        if one.get("ok"):
            parts.append("%s back in %d s" % (name, one.get("took_s") or 0))
        else:
            parts.append("%s: %s" % (name, one.get("reason") or "not back"))
    return ", ".join(parts)


# ---------------------------------------------------------------- where a run holds

def hold_of(rec, before):
    """WHERE A RUN HOLDS (the header): (where, why) of the ending a run's record says — or None
    where it holds nothing. The estate not turning green holds at `green`; a box holds once its
    reboot went out and was not refused, read from its own entry: sent (`asked`), and not
    `taken: false`. `before` names the boxes before the press's own, whose services stay dark
    while one is not back (THE START-BACK)."""
    green = rec.get("green")
    if isinstance(green, dict) and green.get("ok") is False:
        return GREEN, green.get("reason") or "the estate did not turn green"
    opened = rec.get("open")
    if isinstance(opened, dict) and opened.get("ok") is False:
        # Every box was back as it was to: the lift opens `main` there and marks a staged
        # update live (D3 of #59; stage.py, THE LIFT).
        return feed.HOLD_AT_OPEN, opened.get("reason") or "main did not open"
    acts = {act.get("id"): act for act in rec.get("walk") or []}
    for name, one in (rec.get("reboots") or {}).items():
        if not (isinstance(one, dict) and one.get("ok") is False and one.get("asked") is not None
                and one.get("taken") is not False):
            continue
        why = one.get("reason") or "it did not come back as it was to"
        brief = (acts.get(REBOOT + name) or {}).get("failed") or ""
        if name in before and (brief.startswith(("not back", UNIT_PAST)) or brief == "pool not there"):
            why += " — msa2's services stay dark until it is back, and a hand starts them"
        return name, why
    return None


def write_hold(roster, state, rec, where, why):
    """The hold a run leaves where the press stands (feed.py, WHERE THE PRESS STANDS): where —
    the box, or `green` — since when, why, the command that lifts it, and the run itself in the
    entry's own shape, which the wall's band draws for as long as the hold stands. `main` is left
    as it stands (Daniel, D2 of #57): part 2's hold writes it closed, and a run of part 3 by hand
    never closed it. Written after the run's last status, so the run it carries is the run as it
    ended."""
    status = feed.read_status(feed.status_path(state, PART), what="part 3's status")
    feed.write_stands(state, hold={
        "box": where, "at": rec["ended"], "why": clip(why, 300),
        "lift": roster["merge"]["lift"], "run": feed.run_of(PART, status)})


def hold_it(roster, state, rec, held):
    """Leave the hold a run owes (`write_hold`), as far as the entry lets it be written: one that
    could not be is said, and the run's record and its failed unit say the rest. 0 when it was
    written, 1 when not."""
    where, why = held
    try:
        write_hold(roster, state, rec, where, why)
    except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands, and says the same
        say("the hold was not written into the press's entry (%s) — the run's record and its "
            "failed unit say it: held at %s — %s" % (clip("%s: %s" % (type(e).__name__, e), 200),
                                                    where, clip(why, 200)))
        return 1
    say("the press is held at %s — %s; lifted by hand on msa2: %s"
        % (where, clip(why, 300), roster["merge"]["lift"]))
    return 0


# ---------------------------------------------------------------- a run

def run(roster, state, lock_fd, stands, conf, upto, rebooting, own, ending, later=()):
    runs_dir = feed.runs_path(state, PART)
    os.makedirs(runs_dir, exist_ok=True)
    # A run is named by the second it started in, as the other parts' are.
    while True:
        started = now()
        run_id = started.strftime(prepare.ID_FMT)
        run_dir = os.path.join(runs_dir, run_id)
        if not os.path.lexists(run_dir):
            break
        time.sleep(0.1)
    os.ftruncate(lock_fd, 0)
    os.pwrite(lock_fd, ("part %d, run %s, pid %d\n" % (PART, run_id, os.getpid())).encode(), 0)
    prepare.sweep_dead(runs_dir)
    os.makedirs(run_dir)
    update = carried(state, stands.get("staged"))
    rec = {
        "schema": SCHEMA, "id": run_id, "started": iso(started), "ended": None,
        "outcome": "running", "why": [],
        # The last station this run walks: as far as the part is built.
        "built": upto[-1],
        "update": update,
        # Whether the estate was green, asked before any box is (`estate_first`).
        "estate": None,
        # Each box the run will reboot, asked before anything stops (`ask_boxes`).
        "ready": None,
        # With an update staged, what each box the run reboots is held to — [commit, system],
        # from the run of part 2 that staged it, read before anything stops — for the boxes
        # after the press's own too, which the run carried on after its boot reboots; null with
        # nothing staged.
        "want": None,
        # With an update staged, the landing bar of every recipe it moves — [{row, recipe, repo}],
        # from the run of part 1 that prepared it, read before anything stops, for the station
        # `green` after msa2's boot (THE LANDING BARS); null with nothing staged.
        "bars": None,
        "stop": {"unit": conf["unit"], "began": None, "ended": None, "took_s": None,
                 "exit": None, "said": None, "receipt": None, "keep_up": None, "ok": None,
                 "reason": None},
        # The backup box's answer, asked before the stop, and the snapshots (`take_snapshots`).
        "backup": {"box": None, "began": None, "ended": None, "took_s": None,
                   "spacing_s": conf["spacing_s"], "bound_s": conf["bound_s"],
                   "left": list(conf["left"]), "jobs": None, "after": None, "ok": None,
                   "reason": None},
        # Each box the run reboots, by name, once its station has begun (`reboot_box`,
        # `reboot_own`).
        "reboots": {},
        # While the run waits to be carried on after the press's own box rebooted: what
        # carry-on.json says (feed.py) — and once it was, `carried` (THE CARRY-ON).
        "parked": None,
        "carried": None,
        # The estate turning green, once its station has begun (`wait_green`).
        "green": None,
        # `main` opening, once its station has begun (`open_main`).
        "open": None,
        # What the unit's stop step started again, once it has (`start_back`).
        "start_back": None,
        "detail": ("the update run %s prepared, staged on every box" % update["run"] if update
                   else "nothing staged — a run by hand, each box on what it runs"),
        "walk": walk.usual(walk.stations(PART, roster["boxes"]), earlier_walks(runs_dir)),
    }
    child = {"proc": None}
    # The hold a run that ends `held` owes (WHERE A RUN HOLDS): where, and why.
    code, held = 0, None

    def moved(acts):
        told(state, run_dir, rec, acts)

    try:
        prepare.write_record(run_dir, rec)
        write_status(state, prepare.process_of(os.getpid()))
        tell_feed(state, "running")
        say("run %s: started — %s; it walks %s, kept in %s"
            % (run_id, rec["detail"], ", ".join(upto), run_dir))
        snapshots = BACKUP in upto
        # With an update staged, the system each box is to boot comes from the run of part 2
        # that staged it — read before anything stops: one it does not name ends the run here.
        unknown, want = [], {}
        held_to = rebooting + ([own] if own is not None else []) + list(later)
        if held_to and update is not None:
            try:
                want = staged_systems(state, update, held_to)
                rec["want"] = {name: list(pair) for name, pair in want.items()}
            except prepare.Unread as e:
                unknown = [str(e)]
        # ...and the landing bars of the recipes it moves, from the run of part 1 that prepared
        # it: one that cannot be read, or not at msa2's boot, ends the run here (THE LANDING BARS).
        if update is not None and not unknown:
            try:
                rec["bars"] = landing_bars(state, update, roster)
            except prepare.Unread as e:
                unknown = [str(e)]
        # The estate first, before any box is asked: a run that finds it red waits for it, and
        # ends here with nothing touched if it is still red at the bound (THE ESTATE FIRST).
        red = ([] if unknown
               else estate_first(rec, conf, moved, [box["name"] for box in held_to]))
        # Every box the run will reboot, before anything stops: one that is not ready for its
        # reboot ends the run here (EVERY BOX FIRST).
        unready, off = (ask_boxes(rec, conf, moved, held_to, want)
                        if held_to and not (unknown or red) else ([], []))
        # The backup box first, where the snapshots are walked: with no answer nothing stops.
        silent = ask_box(rec, conf, moved) if snapshots and not (unknown or red or unready) else []
        stop_why = ([] if (unknown or red or unready or silent)
                    else stop_services(rec, conf, moved, child))
        snap_why = (take_snapshots(rec, conf, moved, child)
                    if snapshots and not (unknown or red or unready or silent or stop_why) else [])
        boot_why = []
        if not (unknown or red or unready or silent or stop_why or snap_why):
            for box in rebooting:
                boot_why = reboot_box(rec, conf, moved, box, want.get(box["name"]))
                if boot_why:
                    break
            if not boot_why and own is not None:
                # Returns only where the box does not go down; on its way down the shutdown's
                # stop ends the run there (below, a run that waits to be carried on).
                boot_why = reboot_own(rec, conf, moved, state, own, want.get(own["name"]))
        rec["outcome"] = NOT_LIVE
        if unknown:
            rec["why"] = ["the staged update: %s — nothing was stopped" % line for line in unknown]
            rec["detail"] += (" — the staged update: %s; nothing was stopped, and nothing is "
                              "started again" % " · ".join(unknown))
        elif red:
            rec["why"] = ["the estate: %s — nothing was stopped" % line for line in red]
            rec["detail"] += (" — the estate: %s; nothing was stopped, and nothing is started "
                              "again" % " · ".join(red))
        elif unready:
            # D4 of #57, Daniel's words: a box off the staged update names what takes the stale
            # stage out — a landing after a lift leaves one so.
            on_top = ("an update that landed after a lift sits on top of it: %s --anyway takes "
                      "the stage out, and part 2 stages the next" % roster["merge"]["lift"])
            rec["why"] = (["the boxes: %s; nothing was stopped" % line for line in unready]
                          + ([on_top] if off else []))
            rec["detail"] += (" — the boxes: %s; nothing was stopped, and nothing is started again"
                              % " · ".join(unready))
            if off:
                rec["detail"] += ". " + on_top[:1].upper() + on_top[1:]
        elif silent:
            rec["why"] = ["the backup box: %s — nothing was stopped" % line for line in silent]
            rec["detail"] += (" — the backup box %s; nothing was stopped, and nothing is started "
                              "again" % " · ".join(silent))
        elif stop_why:
            rec["why"] = ["the services' stop: %s" % line for line in stop_why]
            rec["detail"] += (" — the services' stop went wrong: %s; its unit's stop step starts "
                              "again what it stopped" % " · ".join(stop_why))
        elif snap_why:
            rec["why"] = ["the snapshots: %s" % line for line in snap_why]
            rec["detail"] += (" — the services stopped: %s; the snapshots went wrong: %s; its "
                              "unit's stop step starts the services again once no snapshot runs"
                              % (stopped_sentence(rec["stop"]["receipt"], conf["keep_up"]),
                                 " · ".join(snap_why)))
        elif boot_why:
            rec["why"] = ["the reboots: %s" % line for line in boot_why]
            rec["detail"] += (" — the services stopped: %s; the snapshots: %s; the reboots: %s; "
                              "its unit's stop step starts the services again once every box it "
                              "sent a reboot is back"
                              % (stopped_sentence(rec["stop"]["receipt"], conf["keep_up"]),
                                 snapshots_sentence(rec["backup"], conf["left"]),
                                 reboots_sentence(rec)))
            # Once a reboot went out, a box that did not come back as it was to holds the press
            # (WHERE A RUN HOLDS).
            held = hold_of(rec, {box["name"] for box in rebooting})
            if held is not None:
                rec["outcome"], code = HELD, 1
                rec["detail"] += "; held at %s — a hand lifts it on msa2: %s" % (
                    held[0], roster["merge"]["lift"])
        else:
            rec["why"] = ["part 3 is built as far as %s, and a run ends there: its unit's stop "
                          "step starts the services again" % as_far_as(upto[-1])]
            rec["detail"] += (" — the services stopped: %s%s%s; part 3 is built as far as %s, "
                              "and its unit's stop step starts them again"
                              % (stopped_sentence(rec["stop"]["receipt"], conf["keep_up"]),
                                 "; the snapshots: %s" % snapshots_sentence(rec["backup"], conf["left"])
                                 if snapshots else "",
                                 "; the reboots: %s" % reboots_sentence(rec) if rebooting else "",
                                 as_far_as(upto[-1])))
    except prepare.Stopped as e:
        prepare.end_child(child)
        end_clients(child)
        if rec.get("parked"):
            # The press's own box goes down by the run's own send, and its shutdown's stop ends
            # the run where it waits: the run stays `running`, to be carried on after the boot
            # (the header, THE PRESS'S OWN REBOOT) — its record as it stands, and a clean end.
            rec["detail"] += (" — the services stopped: %s; the snapshots: %s; the reboots: %s%s"
                              "%s goes down by part 3's own reboot, and the run carries on after "
                              "its boot" % (stopped_sentence(rec["stop"]["receipt"], conf["keep_up"]),
                                            snapshots_sentence(rec["backup"], conf["left"]),
                                            reboots_sentence(rec), "; " if reboots_sentence(rec) else "",
                                            rec["parked"]["box"]))
            prepare.write_record(run_dir, rec)
            say("run %s: %s goes down by part 3's own reboot (%s) — its boot starts the services, "
                "and the run carries on after it" % (run_id, rec["parked"]["box"], e))
            try:
                write_status(state)
            except (Exception, prepare.Stopped) as e2:  # noqa: BLE001 — the record stands
                say("part 3's status was not written: %s" % clip("%s: %s" % (type(e2).__name__, e2)))
            ending["mine"] = None
            return 0
        rec["outcome"], rec["why"], code = "stopped", ["stopped by %s" % e], 1
        rec["walk"] = walk.stop(rec["walk"], time.time(), "stopped")
        rec["detail"] += " — stopped by %s; its unit's stop step starts again what the stop stopped" % e
    except Exception as e:  # noqa: BLE001 — whatever it was, the record says the run ended on it
        prepare.end_child(child)
        end_clients(child)
        traceback.print_exc()
        rec["outcome"], rec["why"], code = "crashed", [clip("%s: %s" % (type(e).__name__, e))], 1
        rec["walk"] = walk.stop(rec["walk"], time.time(), "crashed")
        rec["detail"] += (" — crashed: %s; its unit's stop step starts again what the stop "
                          "stopped" % rec["why"][0])
    if rec["outcome"] != HELD:
        held = None
    rec["ended"] = iso(now())
    prepare.write_record(run_dir, rec)
    say("run %s: %s — %s" % (run_id, rec["outcome"], "; ".join(rec["why"])))
    # A stop that comes while these are written comes after the record: it is said here like
    # any fault (prepare.py's rule).
    try:
        write_status(state)
    except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
        traceback.print_exc()
        say("part 3's status was not written, and still names this run as running: %s"
            % clip("%s: %s" % (type(e).__name__, e)))
        if held is not None:
            say("the hold was not written into the press's entry, for part 3's status was not — "
                "the run's record and its failed unit say it: held at %s — %s"
                % (held[0], clip(held[1], 200)))
        return 1
    if held is not None:
        # After the run's last status, so the hold carries the run as it ended.
        hold_it(roster, state, rec, held)
        return code
    if code == 0:
        try:
            prepare.prune(state, roster["keep_days"], run_id, started,
                          runs=os.path.basename(runs_dir), refs=None, product=LIVE)
        except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
            traceback.print_exc()
            say("the old runs were not all deleted: %s" % clip("%s: %s" % (type(e).__name__, e)))
            return 1
    return code


# ---------------------------------------------------------------- the carry-on

def ask_tries(box, conf):
    """A box's answer through its lane, asked up to BEFORE_TRIES times a poll apart: (what it
    said, None), or (None, why it was not read)."""
    unread = None
    for attempt in range(BEFORE_TRIES):
        try:
            return boxes.ask(box, conf["lane_ask_s"]), None
        except boxes.Unread as e:
            unread = str(e)
            if attempt + 1 < BEFORE_TRIES:
                time.sleep(conf["reboot_poll_s"])
    return None, unread


def carry_on(roster, state, lock_fd, conf, carry, upto, ending, later=(), opens=False):
    """A start that finds a run waiting to be carried on (the header, THE CARRY-ON): it carries
    that run on, or writes what became of it — and starts no other. `later` are the boxes after
    the press's own that the walk reboots, and `opens` whether it walks `main` opening."""
    run_id = carry["run"]
    run_dir = os.path.join(feed.runs_path(state, PART), run_id)
    box = next((b for b in roster["boxes"] if b["name"] == carry["box"]), None)
    try:
        with open(os.path.join(run_dir, "record.json")) as f:
            rec = json.load(f)
        if not (isinstance(rec, dict) and rec.get("schema") == SCHEMA and rec.get("outcome") == "running"
                and isinstance(rec.get("parked"), dict) and isinstance(rec.get("reboots"), dict)):
            raise ValueError("it is no %s run that waits to be carried on" % SCHEMA)
        if box is None:
            raise ValueError("the roster has no box %s" % carry["box"])
    except (OSError, ValueError) as e:
        feed.drop_carry(state)
        say("start: run %s waited to be carried on, and %s — it is not carried on, and its file "
            "goes; a hand reads %s" % (run_id, clip(e, 200), run_dir))
        return 1
    heard, unread = ask_tries(box, conf)
    if heard is None:
        say("start: run %s waits to be carried on after %s's reboot, and %s was not read: %s — "
            "nothing was done; a start carries it on once it answers" % (run_id, box["name"],
                                                                         box["name"], unread))
        ending["mine"] = None
        return 1
    if heard.get("boot_id") == carry["boot_id"]:
        if feed.moment(carry["until"]) > now():
            say("start: run %s waits for %s's reboot, which has not come in this boot — its own "
                "unit's stop step decides; this start did nothing" % (run_id, box["name"]))
            ending["mine"] = None
            return 0
        # Its time has passed in the boot it was sent from: the box never went down.
        unpark(state, rec)
        one = rec["reboots"].get(box["name"]) or {}
        one.update(ok=False, reason="it was still on the boot its reboot was sent from when the "
                                    "time to come back had passed — found by a later start")
        rec.update(outcome="died", ended=rec.get("ended") or iso(now()),
                   why=["%s never went down after part 3's own reboot was sent, and the run ended "
                        "without a word — found by a later start" % box["name"]])
        rec["walk"] = walk.stop(rec["walk"], time.time(), "never went down")
        prepare.write_record(run_dir, rec)
        write_status(state)
        say("start: run %s: %s never went down after its reboot was sent — the run is written so, "
            "and this start did nothing else" % (run_id, box["name"]))
        return 0

    # Carried on: the lock is this start's, and the run waits for nothing any more.
    os.ftruncate(lock_fd, 0)
    os.pwrite(lock_fd, ("part %d, run %s, pid %d, carried on after %s's reboot\n"
                        % (PART, run_id, os.getpid(), box["name"])).encode(), 0)
    unpark(state, rec)
    rec["carried"] = {"at": iso(now()), "boot_id": heard.get("boot_id"), "since": carry["since"],
                      "until": carry["until"]}
    # The hold a run that ends `held` owes (WHERE A RUN HOLDS): where, and why.
    code, held = 0, None

    def moved(acts):
        told(state, run_dir, rec, acts)

    try:
        moved(rec["walk"])
        say("run %s: carried on after %s's reboot, from boot %s" % (run_id, box["name"],
                                                                    heard.get("boot_id")))
        back_why = own_back(rec, conf, moved, box, heard, carry)
        green_why = (wait_green(rec, conf, moved, after_own(roster))
                     if not back_why and GREEN in upto else [])
        # The boxes after the press's own, in the roster's order, each held to what the run read
        # before anything stopped (THE BOXES AFTER THE PRESS'S OWN) — then `main` (MAIN OPENS).
        later_why, want = [], rec.get("want") or {}
        for one in later if not (back_why or green_why) else ():
            if rec.get("update") is not None and one["name"] not in want:
                rec["reboots"][one["name"]] = {"asked": None, "ok": False,
                                               "reason": "the run's record holds it to no system of "
                                                         "the staged update — it was not rebooted"}
                moved(walk.fail(rec["walk"], REBOOT + one["name"], time.time(), "not staged"))
                later_why = ["%s: %s" % (one["name"], rec["reboots"][one["name"]]["reason"])]
                break
            pair = want.get(one["name"])
            later_why = reboot_box(rec, conf, moved, one, tuple(pair) if pair else None,
                                   sent=SENT_AFTER)
            if later_why:
                break
        open_why = (open_main(rec, roster, state, moved)
                    if opens and not (back_why or green_why or later_why) else [])
        rec["outcome"] = NOT_LIVE
        booted = "%s's boot started its services" % box["name"]
        back_s = rec["reboots"][box["name"]].get("took_s")
        green_s = ("; the estate green in %s s%s" % (
            rec["green"]["took_s"], ", its landing bars met: %s" % ", ".join(rec["green"]["bars"])
            if rec["green"].get("bars") else "") if rec.get("green") else "")
        after = after_sentence(rec, later)
        after_s = "; the boxes after it: %s" % after if after else ""
        if back_why:
            rec["why"] = ["the reboots: %s" % line for line in back_why]
            rec["detail"] += " · carried on after its boot: %s; %s" % (" · ".join(back_why), booted)
        elif green_why:
            rec["why"] = ["the estate turning green: %s" % line for line in green_why]
            rec["detail"] += (" · carried on after its boot: %s back in %s s; the estate %s; %s"
                              % (box["name"], back_s, " · ".join(green_why), booted))
        elif later_why:
            rec["why"] = ["the reboots: %s" % line for line in later_why]
            rec["detail"] += (" · carried on after its boot: %s back in %s s%s%s; %s"
                              % (box["name"], back_s, green_s, after_s, booted))
        elif open_why:
            rec["why"] = ["main's opening: %s" % line for line in open_why]
            rec["detail"] += (" · carried on after its boot: %s back in %s s%s%s; %s; %s"
                              % (box["name"], back_s, green_s, after_s, " · ".join(open_why), booted))
        elif opens:
            # The part made its product (Daniel, 2026-11-25, D4 of #59: a run with nothing staged
            # ends `live` too, its record saying it carried nothing, and the entry's `live` left
            # as it was — `open_doors` writes it only for an update every box booted).
            rec["outcome"], rec["why"] = LIVE, []
            live = (rec.get("open") or {}).get("live")
            rec["detail"] += (" · carried on after its boot: %s back in %s s%s%s; %s"
                              % (box["name"], back_s, green_s, after_s,
                                 "main open — the update of run %s is live" % live.get("run")
                                 if isinstance(live, dict)
                                 else "main stood open — nothing was staged, and nothing is "
                                      "marked live"))
        else:
            rec["why"] = ["part 3 is built as far as %s, and a run ends there: %s"
                          % (as_far_as(upto[-1]), booted)]
            rec["detail"] += (" · carried on after its boot: %s back in %s s%s%s; part 3 is built as "
                              "far as %s, and %s" % (box["name"], back_s, green_s, after_s,
                                                      as_far_as(upto[-1]), booted))
        # The press's own box not back as it was to, an estate that did not turn green, a box
        # after it that did not come back once its reboot went out, or `main` that did not
        # open, holds the press (WHERE A RUN HOLDS).
        held = hold_of(rec, ()) if (back_why or green_why or later_why or open_why) else None
        if held is not None:
            rec["outcome"], code = HELD, 1
            rec["detail"] += "; held at %s — a hand lifts it on msa2: %s" % (
                held[0], roster["merge"]["lift"])
    except prepare.Stopped as e:
        rec["outcome"], rec["why"], code = "stopped", ["stopped by %s" % e], 1
        rec["walk"] = walk.stop(rec["walk"], time.time(), "stopped")
        rec["detail"] += " · carried on after its boot, then stopped by %s" % e
    except Exception as e:  # noqa: BLE001 — whatever it was, the record says the run ended on it
        traceback.print_exc()
        rec["outcome"], rec["why"], code = "crashed", [clip("%s: %s" % (type(e).__name__, e))], 1
        rec["walk"] = walk.stop(rec["walk"], time.time(), "crashed")
        rec["detail"] += " · carried on after its boot, then crashed: %s" % rec["why"][0]
    if rec["outcome"] != HELD:
        held = None
    rec["ended"] = iso(now())
    prepare.write_record(run_dir, rec)
    say("run %s: %s — %s" % (run_id, rec["outcome"], "; ".join(rec["why"])))
    try:
        write_status(state)
    except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
        traceback.print_exc()
        say("part 3's status was not written, and still names this run as running: %s"
            % clip("%s: %s" % (type(e).__name__, e)))
        if held is not None:
            say("the hold was not written into the press's entry, for part 3's status was not — "
                "the run's record and its failed unit say it: held at %s — %s"
                % (held[0], clip(held[1], 200)))
        return 1
    if held is not None:
        # After the run's last status, so the hold carries the run as it ended.
        hold_it(roster, state, rec, held)
        return code
    if code == 0:
        try:
            prepare.prune(state, roster["keep_days"], run_id, datetime.datetime.strptime(
                run_id, prepare.ID_FMT).replace(tzinfo=datetime.timezone.utc),
                runs=os.path.basename(feed.runs_path(state, PART)), refs=None, product=LIVE)
        except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
            traceback.print_exc()
            say("the old runs were not all deleted: %s" % clip("%s: %s" % (type(e).__name__, e)))
            return 1
    return code


def after_boot(state, conf, roster):
    """The boot's trigger (the header, THE CARRY-ON): 0 when it started part 3's unit for a run
    that waits to be carried on, or when there was nothing to start; 1 when it could not tell or
    could not start it — a failed unit, which reds hosts_msa2."""
    try:
        carry = feed.read_carry(state)
    except feed.Unread as e:
        say("after-boot: %s — nothing started; a hand reads %s" % (e, feed.carry_path(state)))
        return 1
    if carry is None:
        say("after-boot: no run of part 3 waits to be carried on — nothing to start")
        return 0
    box = next((b for b in roster["boxes"] if b["name"] == carry["box"]), None)
    if box is None:
        say("after-boot: run %s waits to be carried on after %s's reboot, which the roster does not "
            "name — nothing started; a hand reads %s" % (carry["run"], carry["box"], feed.carry_path(state)))
        return 1
    heard, unread = ask_tries(box, conf)
    if heard is None:
        say("after-boot: run %s waits to be carried on, and %s was not read: %s — nothing started; "
            "a hand starts %s" % (carry["run"], box["name"], unread, conf["mine"] or "part 3"))
        return 1
    if heard.get("boot_id") == carry["boot_id"]:
        say("after-boot: run %s waits for %s's reboot, which has not come in this boot — nothing to "
            "start" % (carry["run"], box["name"]))
        return 0
    if not conf["mine"]:
        say("after-boot: run %s waits to be carried on, and no unit is named to carry it — a "
            "drill's: a hand starts it" % carry["run"])
        return 0
    code, said = systemctl("start", "--no-block", "--", conf["mine"])
    if code != 0:
        say("after-boot: run %s waits to be carried on, and %s was not started (%s) — a hand "
            "starts it" % (carry["run"], conf["mine"], said or "exit %s" % code))
        return 1
    say("after-boot: %s is back from part 3's own reboot of run %s — %s started, which carries "
        "the run on" % (box["name"], carry["run"], conf["mine"]))
    return 0


# ---------------------------------------------------------------- the start-back

def ended_how(environ):
    """How the unit's main process ended, in words, from what systemd hands its stop step —
    None outside one (`systemd.exec`, $SERVICE_RESULT, $EXIT_CODE, $EXIT_STATUS)."""
    result, code, status = (environ.get(k) for k in ("SERVICE_RESULT", "EXIT_CODE", "EXIT_STATUS"))
    if not (result or code):
        return None
    words = {"exited": "exited %s" % status, "killed": "killed by SIG%s" % status,
             "dumped": "dumped core on SIG%s" % status}.get(code, "ended (%s %s)" % (code, status))
    return words if result in (None, "", "success") else "%s — %s" % (words, result)


def system_state():
    """`systemctl is-system-running`'s one word, or None where it did not say."""
    code, said = systemctl("is-system-running")
    word = said.splitlines()[0].strip() if said else ""
    return word or None


def wait_for_stop(conf):
    """Wait, up to the stop's bound, while the stop is still going (a run stopped or killed
    under it): the seconds waited, or None where its state could not be read to its end."""
    t0 = time.monotonic()
    while True:
        code, said = systemctl("show", "-p", "ActiveState", "--value", "--", conf["unit"])
        if code != 0:
            return None
        if said.strip() not in BUSY:
            return int(round(time.monotonic() - t0))
        if time.monotonic() - t0 >= conf["stop_s"]:
            return None
        time.sleep(POLL_S)


def stop_ran_since(unit, began):
    """Whether the stop has started since `began` (an ISO second) — True, False, or None where
    systemd did not say. Its plain oneshot keeps the start of its last run."""
    code, said = systemctl("show", "--timestamp=unix", "-p", "ExecMainStartTimestamp",
                           "--value", "--", unit)
    if code != 0:
        return None
    said = said.strip()
    if not said:
        return False  # it has not run in this boot
    if not re.match(r"^@[0-9]+$", said):
        return None
    when = datetime.datetime.strptime(began, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=datetime.timezone.utc).timestamp()
    return int(said[1:]) >= int(when)


def asked_boxes(rec, roster):
    """The boxes a run sent a reboot that was not refused, each with what it said before it and
    when it was sent: [(box, before, sent)]. With no record to read, what the run asked of the
    boxes is not known: every box the roster has before the press's own, held to an answer at
    all (the header, THE START-BACK). A box the roster no longer has is asked as one that does
    not answer."""
    if rec is None:
        return [(box, None, None) for box in before_own(roster)]
    lanes = {box["name"]: box for box in roster["boxes"]}
    out = []
    for name, one in (rec.get("reboots") or {}).items():
        if not isinstance(one, dict) or not one.get("asked") or one.get("taken") is False:
            continue
        if one.get("own"):
            continue  # the press's own box: its services are the ones started here
        box = lanes.get(name) or {"name": name, "lane": ["/nonexistent/no-lane-in-the-roster"]}
        before = one.get("before") if isinstance(one.get("before"), dict) else None
        out.append((box, before or {}, one.get("asked")))
    return out


def wait_for_boxes(asked, conf):
    """Wait while a box the run sent a reboot is not up (the header, THE START-BACK): up to the
    reboots' bound from when each was sent its reboot, or one asking where that has passed.
    (the seconds waited, {box: why it is not up} — {} when every one is). A box that still
    answers from its boot of before at the end never went down, and is up — unless its own
    reboot unit is still at work, when it may yet go down (A BOX'S OWN WAY DOWN); one whose own
    reboot failed is up at once (boxes.py, `up`)."""
    t0, wall0 = time.monotonic(), time.time()
    until = {}
    for box, _before, sent in asked:
        try:
            at = datetime.datetime.strptime(sent, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=datetime.timezone.utc).timestamp()
        except (TypeError, ValueError):
            at = wall0
        until[box["name"]] = t0 + max(0.0, at + conf["reboot_s"] - wall0)
    waiting = {box["name"]: (box, before) for box, before, _sent in asked}
    last = {}
    while True:
        for name, (box, before) in list(waiting.items()):
            try:
                heard = boxes.ask(box, conf["lane_ask_s"])
            except boxes.Unread as e:
                last[name] = ("away", "it does not answer: %s" % e)
                continue
            ok, words = boxes.up(heard, before)
            if ok:
                waiting.pop(name)
                last.pop(name, None)
                continue
            old = bool(before) and heard.get("boot_id") == before.get("boot_id")
            kind, _, unit_words = boxes.unit(heard, before) if old else (None, None, None)
            if kind == boxes.WORKING:
                last[name] = ("working", unit_words)
            else:
                last[name] = ("old" if old else "not up", words)
        if not waiting or all(time.monotonic() >= until[name] for name in waiting):
            break
        time.sleep(conf["reboot_poll_s"])
    away = {name: words for name, (kind, words) in last.items() if name in waiting and kind != "old"}
    return int(round(time.monotonic() - t0)), away


def start_back(state, conf, roster, environ=None):
    """The unit's stop step (the header, THE START-BACK): 0 when every unit the newest run's
    stop set out to stop is active again, or there was nothing to start; 1 otherwise."""
    env = os.environ if environ is None else environ
    how = ended_how(env)
    runs_dir = feed.runs_path(state, PART)
    try:
        ids = sorted(name for name in os.listdir(runs_dir) if prepare.ID_RE.match(name))
    except FileNotFoundError:
        ids = []
    if not ids:
        say("start-back: part 3 has not run on this box — nothing to start")
        return 0
    run_id = ids[-1]
    run_dir = os.path.join(runs_dir, run_id)
    try:
        with open(os.path.join(run_dir, "record.json")) as f:
            rec = json.load(f)
        if not isinstance(rec, dict) or rec.get("schema") != SCHEMA or not isinstance(rec.get("stop"), dict):
            raise ValueError("it is no %s" % SCHEMA)
        unread = None
    except (OSError, ValueError) as e:
        rec, unread = None, clip(e, 200)
    try:
        # The kernel's lock alone: a run that waits to be carried on is this step's own to read.
        running, holder = feed.held(state, carry=False)
    except OSError as e:
        running, holder = True, "a lock that could not be asked: %s" % clip(e, 120)
    if running and feed.part_of(holder) == PART:
        say("start-back: a run of part 3 is in flight (%s) — its own unit's stop step starts the "
            "services again when it ends; nothing started" % holder)
        return 0
    if rec is not None and rec.get("start_back") is not None:
        say("start-back: run %s's services were started again already — nothing to start" % run_id)
        return 0

    def died():
        """A record still `running` with the run gone: say so in it, with how its unit ended."""
        if rec is not None and rec.get("outcome") == "running":
            rec["outcome"] = "died"
            rec["why"] = ["it ended without a word — %s; found by its unit's stop step"
                          % (how or "how is not known")]
            rec["ended"] = rec.get("ended") or iso(now())
            if prepare.walk_of(rec) is not None:
                rec["walk"] = walk.stop(rec["walk"], time.time(), "ended without a word")
            rec["detail"] = "%s — it ended without a word: %s" % (rec.get("detail") or "",
                                                                   how or "how is not known")

    def keep(back, code):
        """Write what the stop step did into the run's record, then the status and the entry."""
        if rec is None:
            return code
        rec["start_back"] = back
        died()
        prepare.write_record(run_dir, rec)
        try:
            write_status(state)
        except Exception as e:  # noqa: BLE001 — the record stands, and says the same
            say("start-back: part 3's status was not written: %s" % clip("%s: %s" % (type(e).__name__, e)))
            code = 1
        tell_feed(state, None)
        return code

    if rec is not None and isinstance(rec.get("parked"), dict):
        # The run sent the press's own box its reboot and waits to be carried on after its boot
        # (the header, THE START-BACK).
        parked = rec["parked"]
        name = parked.get("box") or "the press's own box"
        if system_state() == "stopping":
            say("start-back: run %s rebooted %s, which is going down — its boot starts the services, "
                "and the run carries on after it; nothing is started" % (run_id, name))
            return 0
        box = next((b for b in roster["boxes"] if b["name"] == parked.get("box")), None)
        try:
            heard = boxes.ask(box, conf["lane_ask_s"]) if box is not None else None
        except boxes.Unread:
            heard = None
        if heard is not None and heard.get("boot_id") != parked.get("boot_id"):
            say("start-back: run %s: %s rebooted under it, and its boot started the services — "
                "nothing is started; the run is carried on after the boot" % (run_id, name))
            return 0
        # The boot it was sent from: wait for its way down, up to its time from the send.
        sent = feed.moment(parked.get("since")) or now()
        while time.time() < sent.timestamp() + conf["own_down_s"]:
            if system_state() == "stopping":
                say("start-back: run %s rebooted %s, which is going down — its boot starts the "
                    "services, and the run carries on after it; nothing is started" % (run_id, name))
                return 0
            time.sleep(POLL_S)
        unpark(state, rec)
        one = (rec.get("reboots") or {}).get(parked.get("box"))
        if isinstance(one, dict) and one.get("ok") is None:
            one.update(ok=False, reason="it was not going down %s after its safe stop was started — "
                                        "found by the unit's stop step" % span(conf["own_down_s"]))
        prepare.write_record(run_dir, rec)
        say("start-back: run %s: %s never went down after its safe stop was started — the run waits "
            "for nothing, and the services are started again" % (run_id, name))
    elif rec is not None and isinstance(rec.get("carried"), dict):
        say("start-back: run %s: %s rebooted under it, and its boot started its services — nothing "
            "is started (Daniel, 2026-11-24, D5 of [[pi-consolidation]] #56)"
            % (run_id, next((name for name, one in (rec.get("reboots") or {}).items()
                             if isinstance(one, dict) and one.get("own")), "the press's own box")))
        return keep({"at": iso(now()), "asked": 0, "back": 0, "not_back": [], "how": how,
                     "reason": "the press's own box rebooted, and its boot started the services"}, 0)
    began = rec["stop"].get("began") if rec is not None else prepare.started_of(run_id)
    if began is None:
        say("start-back: run %s never reached its stop — nothing to start" % run_id)
        return keep({"at": iso(now()), "asked": 0, "back": 0, "not_back": [], "how": how,
                     "reason": "the run never reached its stop"}, 0)
    if system_state() == "stopping":
        say("start-back: the box is going down — nothing is started, and its boot starts every "
            "service anyway")
        return keep({"at": iso(now()), "asked": 0, "back": 0, "not_back": [], "how": how,
                     "reason": "the box was going down"}, 0)
    t0 = time.monotonic()
    waited = wait_for_stop(conf)
    # The run's own read of its own stop, where it made one; else the file, as fresh as the
    # run's stop — read after the stop has ended, for a run that ended under it.
    receipt = rec["stop"].get("receipt") if rec is not None else None
    if not (isinstance(receipt, dict) and receipt.get("done") is True):
        receipt, why = fresh(read_receipt(conf["progress"]), began)
    else:
        why = None
    if receipt is None:
        ran = stop_ran_since(conf["unit"], began)
        if ran is False:
            say("start-back: run %s's stop did not run — nothing was stopped, nothing to start" % run_id)
            return keep({"at": iso(now()), "asked": 0, "back": 0, "not_back": [], "how": how,
                         "reason": "the stop did not run"}, 1 if unread else 0)
        say("start-back: run %s's stop ran and its receipt was not read (%s) — nothing is started; "
            "a hand starts what it stopped (journalctl -u %s)" % (run_id, why, conf["unit"]))
        return keep({"at": iso(now()), "asked": None, "back": None, "not_back": None, "how": how,
                     "reason": "the receipt was not read: %s" % why}, 1)
    targets = [str(u) for u in (receipt.get("units") or {})]
    # No snapshot may read a service while it starts (D4 of #54): the jobs the station takes —
    # one a run left in its snapshots, or the night's own — end first, up to their bound.
    snaps_waited, running = wait_for_snapshots(conf) if targets else (0, [])
    if running is None or running:
        snag = ("whether a snapshot job still runs could not be read" if running is None
               else "%d snapshot job%s still running %d s on, the snapshots' bound: %s"
               % (len(running), "" if len(running) == 1 else "s", snaps_waited, ", ".join(running)))
        say("start-back: run %s — %s — nothing is started, so that no snapshot reads a service as it "
            "starts; a hand starts what the stop stopped once they have ended (journalctl -u %s)"
            % (run_id, snag, conf["unit"]))
        if rec is not None:
            rec["detail"] = (rec.get("detail") or "") + " · not started again: %s" % snag
        return keep({"at": iso(now()), "asked": None, "back": None, "not_back": None, "how": how,
                     "waited_s": waited, "snapshots_waited_s": snaps_waited,
                     "snapshots_running": running, "reason": snag}, 1)
    # No service starts against a box the run sent a reboot that is not back (D1 of #55).
    sent = asked_boxes(rec, roster) if targets else []
    boxes_waited, away = wait_for_boxes(sent, conf) if sent else (0, {})
    if away:
        snag = "%s not back %d s on — msa2's services stay dark while %s" % (
            ", ".join(sorted(away)), boxes_waited,
            "; ".join("%s: %s" % (name, clip(words, 160)) for name, words in sorted(away.items())))
        say("start-back: run %s — %s; nothing is started, and a hand starts what the stop stopped "
            "once %s back (journalctl -u %s)"
            % (run_id, snag, "it is" if len(away) == 1 else "they are", conf["unit"]))
        if rec is not None:
            rec["detail"] = (rec.get("detail") or "") + " · not started again: %s not back" % (
                ", ".join(sorted(away)))
        return keep({"at": iso(now()), "asked": None, "back": None, "not_back": None, "how": how,
                     "waited_s": waited, "snapshots_waited_s": snaps_waited,
                     "snapshots_running": [], "boxes_waited_s": boxes_waited,
                     "boxes_away": sorted(away), "reason": snag}, 1)
    said = None
    if targets:
        code, said = systemctl("start", "--", *targets, timeout=conf["start_s"])
        if code is None:
            said = "systemctl start had not returned in %d s — the starts go on in systemd: %s" % (
                conf["start_s"], said)
    states = unit_states(targets)
    back = [u for u in targets if active(states, u)]
    not_back = [u for u in targets if u not in back]
    took = int(round(time.monotonic() - t0))
    done = {"at": iso(now()), "took_s": took, "waited_s": waited, "snapshots_waited_s": snaps_waited,
            "snapshots_running": [], "boxes_waited_s": boxes_waited, "boxes_away": [],
            "asked": len(targets),
            "back": len(back), "not_back": not_back if states is not None else None,
            "said": clip(said, 300) if said else None, "how": how,
            "reason": None if states is not None else "the units' states were not read"}
    if rec is not None:
        rec["detail"] = (rec.get("detail") or "") + (
            " · started again: %d of %d back in %d s" % (len(back), len(targets), took)
            if states is not None and not not_back
            else " · started again, not all back: %s" % (", ".join(not_back) if states is not None
                                                          else "their states were not read"))
    say("start-back: run %s — %d of %d units the stop set out to stop are active again%s, in %d s"
        % (run_id, len(back), len(targets),
           "" if states is not None and not not_back
           else " — not back: %s" % (", ".join(not_back) if states is not None else "unread"), took))
    if unread:
        say("start-back: run %s's record was not read (%s) — what was started is said here alone"
            % (run_id, unread))
    ok = states is not None and not not_back and unread is None
    return keep(done, 0 if ok else 1)


def main(argv):
    try:
        roster_path, mode = parse_args(argv)
        roster = prepare.load_roster(roster_path)
        conf = handed()
    except (Refusal, prepare.Refusal) as e:
        print("%s refused: %s — nothing touched\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    state = roster["state_dir"]
    os.makedirs(state, exist_ok=True)
    # One ask of a box through its lane, and part 2's failed try: the roster's, as part 2 has them.
    conf.update(lane_ask_s=roster["stage"]["ask_s"], tries=roster["stage"]["tries"])
    if mode == "--start-back":
        # The stop step reads nothing it does not need: not the walk — the roster's boxes only,
        # for the lanes of those the run sent a reboot.
        return start_back(state, conf, roster)
    if mode == "--after-boot":
        return after_boot(state, conf, roster)
    try:
        upto = walked(walk.stations(PART, roster["boxes"]), feed.LIVE_BUILT)
        rebooting, later = split_at_own(roster, to_reboot(roster, upto))
        own = own_box(roster, upto)
        opens = OPEN in upto
    except ValueError as e:
        print("%s refused: %s — nothing touched\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    if conf["mine"] and own_unit() != conf["mine"]:
        print("%s refused: a run starts only inside its own unit, %s, whose stop step starts the "
              "services again — this process runs in %s; nothing touched"
              % (TAG, conf["mine"], own_unit() or "a unit it could not read"), file=sys.stderr)
        return 2
    # The press's one lock (feed.py): the kernel's, gone with this process however it ends —
    # taken past a run that waits to be carried on, which this start then carries on itself.
    lock_fd, holder = feed.claim(state, carry_on=True)
    if lock_fd is None:
        say("refused: %s (%s) — this start did nothing"
            % (feed.running_words(feed.part_of(holder)), holder or "it has not said which"))
        return 0
    try:
        carry = feed.read_carry(state)
    except feed.Unread as e:
        say("refused: %s — this start did nothing; a hand reads %s" % (e, feed.carry_path(state)))
        return 1
    # How the entry is written as the start ends: `ended` — the lock this start holds goes with
    # it — or asked anew (None), where a run is left waiting to be carried on.
    ending = {"mine": "ended"}
    if carry is not None:
        try:
            return carry_on(roster, state, lock_fd, conf, carry, upto, ending, later, opens)
        finally:
            tell_feed(state, ending["mine"])
    why, stands = feed.live_check(state)
    if why is not None:
        say("refused: %s — this start did nothing" % why)
        return 0
    try:
        return run(roster, state, lock_fd, stands, conf, upto, rebooting, own, ending, later)
    finally:
        # Last, and however the run ended: the entry says again what would start. A run that
        # was killed never gets here; its unit's stop step writes the entry in its place.
        tell_feed(state, ending["mine"])


if __name__ == "__main__":
    # The stop's handler, its alarm and Python's hook are part 1's (prepare.py, A STOP REACHES
    # THE RUN WHEREVER IT LANDS): one way for every part to hear a stop.
    prepare.listen_for_stops()
    sys.exit(main(sys.argv[1:]))
