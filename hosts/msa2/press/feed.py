#!/usr/bin/env python3
"""press-feed — the press's entry on the hub's feed (ADR-0102's amendment of 2026-11-15 on
what the wall shows of a press), and the two things it is made from that every part shares:
the press's one lock, and each part's answer to "would you start now".

    press-feed --state DIR --answer PART    print PART's answer as one line of JSON
    press-feed --state DIR --answer 2 RUN   part 2's answer for the update RUN prepared
    press-feed --state DIR --write          write the entry anew from what is true now

DIR is the press's state folder, handed over by the NixOS module (hosts/msa2/press.nix): this
program names it nowhere, and it reads nothing else — no repo, no box, and of the roster one
word: how far part 2 walks on this box, its `through`, which the module hands every program
that writes the entry or answers for a part as PRESS_THROUGH (PART 2'S ANSWER, below).

THE ENTRY. <state>/feed.json, renamed into place: one object, which msa2's hoststats relays
whole as `press` on the hub's feed. The wall's menu, its band and its chip draw it and
tools/estate-sync.sh reads it, and none of them judges it — what they say is written here.
    stands   where the press stands between the parts. `prepared` is the newest prepared
             update: its run, when it was made, how many subjects it moves (`moves`: inputs
             and pins together) and how many pins a rule held where they stand (`held`) —
             each null for a run from before runs counted it — and `by_hand`: the reason a
             hand held that whole update back with (the roster's `holds.update`; prepare.py,
             WHAT A HAND HOLDS BACK), null when no hand did. Such an update moves nothing
             because a hand said so, which the wall says in place of `nothing to move`.
             `staged`, `live`, `main` and `hold` are what <state>/stands.json says (WHERE
             THE PRESS STANDS, below)
    run      the part in flight, or the last that ended: which part, its run, its start, its
             end, how it ended and why — and its walk: `acts`, the stations the wall's band
             draws, `point`, the one it stands at, and `update`, when each of the three
             products of the update it carries was made (THE WALK, below). `ok` is whether
             it ended with its part's product — null while it runs — so that no reader has
             to know the words a part can end with. `headline` and `detail` are the part's
             own few words and its sentence on where the run stands, where it gives them
    parts    one answer per part, in the press's order (EACH PART'S ANSWER, below)
    unread   null, or why something the entry is made from could not be read. An entry that
             could not look says so: what it could not read is then empty because nothing
             was read, never because nothing is prepared, and `main` is null, not `open`
What a prepared update moves is in the entry as two counts alone (Daniel, 2026-11-16): how
many subjects move — every flake input and every pin, each counted once however many repos
name it — and how many pins are held. Which ones, from where to where, and why a pin is
held, is the run's record (prepare.py).

WHAT IT IS MADE FROM. A status per part, `stands.json`, and the press's lock — files in the
state folder, each written by the part it belongs to, so a part that is built later is one
more writer and nothing here changes:
    status.json     part 1's status (prepare.py): its newest run, the newest that ended, the
                    newest that is prepared, and the newest run's walk
    status-2.json   the same of part 2, and status-3.json of part 3, once each is built. A
                    file that is not there is a part that has never run
    stands.json     where the press stands beyond what is prepared

THE WALK. A status carries its newest run's walk under that run's own name — `walk`: `run`,
`point`, `acts`, and `headline` and `detail` where the part says them — and the entry takes
it only when the name is the run's: one run's stations, and one run's words, are never drawn
under another's. The stations and the way a walk moves are walk.py's, beside this file. A run
that ended without a word is told as `died`, the stations it left running are told as bad,
at once, and what it last said of itself is dropped: it is no longer true.

WHERE THE PRESS STANDS. <state>/stands.json, a `press-stands/v1`, holds what parts 2 and 3
write once they are built, and each key that is missing is the quiet answer:
    staged   null, or the update every box has staged: `run`, the run that prepared it —
             an update's name — `at`, since when, and `by`, the run of part 2 that staged
             it, whose record holds each box's commit and system
    live     null, or when the estate last went live on an update: `at`, `run`, the update
             that went live — null for the one time the old press's last run gave it,
             which the module seeds the file with (hosts/msa2/press.nix) — and `by`, who
             says so: the old press, or a hand's lift once every box had booted it
    main     `open` or `closed`: closed from part 2's merge until part 3 has ended
    hold     null, or the press held where a part stopped and needs a hand: its `box` — a
             box, or where else it stopped: `the merge`, `the boxes' stage`, `green` — `at`,
             `why`, `lift` — the command that lifts it, by hand on msa2 — and `run`, the
             run that stopped, in the shape of the entry's own `run`, which the band draws
             for as long as the hold stands
A file that is not there is all four quiet. One that cannot be read is said in `unread`.
Its writers hold the press's one lock, so no two write at once: part 2's merge, which
closes `main` there before it merges and leaves a hold when it stops half-way; its last
station, which names the staged update once every box has staged it, and leaves a hold
with the boxes named when one does not; part 3, which leaves a hold where a box did not
come back as it was to or the estate did not turn green, and `main` as it stands (live.py,
WHERE A RUN HOLDS); and the lift by hand, which opens `main`, takes a hold away and — with
an update staged and no hold — takes the stage away and names the update live once every
box has booted it (stage.py). A hold's lift leaves the stage, so part 3 can walk again on
the same update. Each writes through `write_stands`: the keys it
names change and the others stay — `live`, which the module seeds, among them — and a
file that could not be read is never written over.

WHO WRITES IT. A run of part 1, when it starts, at every station and when it ends; and the
reporter of part 1's row at every pass — after every ending of the run's unit, however it ended, and every thirty
minutes — so a run that was killed does not leave the first row saying "running" until the
next start. An entry the reporter could not write turns part 1's row red, by name.

EVERY WRITE IS MADE FROM WHAT IS TRUE NOW, under a lock of its own (<state>/feed.lock): part
1's status and the press's lock are read after that lock is taken, never before. Two writers
that each wrote what they had read earlier would leave the older picture on the wall — a run
that started between the reporter's read and its write would be shown as not running until
its end. A writer waits five seconds for the other, then gives up and says so.

THE PRESS'S ONE LOCK. <state>/lock is the kernel's: held by the part that runs for as long as
its process lives, gone with it however it ends, and inherited by no child. `claim` takes it
for a start. `held` asks without keeping it — a shared lock, taken and dropped at once — and
that is why a start tries for a second before it says a part is running: a question asked in
that instant must not turn a start away. A run that died holds nothing, so the lock, not a
record, says whether a part is running. WHICH part is the holder's own line in that file:
part 1 writes `run <id>, pid <n>`, as it has since before another part could hold the lock,
and a later part begins its line with `part <n>` — so a start that is turned away is told
the part that runs, never `part 1` for a part 2 (`part_of`).

A RUN THAT CARRIES ON AFTER THE PRESS'S OWN BOX REBOOTS. Part 3 reboots msa2, the box it runs
on, and its run goes down with it — the lock with it — and carries on after msa2's boot
(live.py, THE PRESS'S OWN REBOOT; Daniel, 2026-11-24, D1 of [[pi-consolidation]] #56). Right
before it sends that reboot the run writes <state>/carry-on.json, renamed into place: `run`,
`box`, the boot it was sent from (`boot_id`), `since` and `until` — the send and the time a box
is given to come back from it. For as long as that file stands and `until` has not passed, a
part runs: `held` says so, with the line `part 3, run <id>, carries on after msa2's reboot`,
so every answer and the entry show part 3 in flight — never a run that died — and `claim`
turns every start away in the words a running part gets, part 1's timer that catches up
after the boot included. Part 3's own start takes the lock past it (`carry_on`): that start
carries the run on, or writes what became of it, and the file goes. A file whose `until` has
passed is no answer: the run is then one that ended without a word, which part 3's next start
writes down. A file that is there and cannot be read is a lock that could not be asked.

EACH PART'S ANSWER is the check its start runs, so the wall shows before a tap what the start
says after it (ADR-0102's amendments of 2026-11-14 and 2026-11-15):
    live     whether the part would start now
    why      the reason when it would not, in the words its start refuses with
    does     what the part does
    acts_on  what a start would act on, when it would start
    update   the update a start would take, by the run that prepared it — part 2's alone,
             and only when it would start: the wall's start names it (PART 2'S ANSWER)
    last     when the part last ran and how that ended, or null (in the entry only: `--answer`
             reads no status of a part's runs)
Part 1 starts whenever no part is running (Daniel, 2026-11-15), so its answer is the lock.
Part 3's is its own check and two things more (PART 3'S ANSWER, below).

PART 2'S ANSWER — what the wall's second row says, and what its start is asked (Daniel,
2026-11-15 and 2026-11-21; ADR-0102's amendments of those days). It is part 2's own check
(PART 2'S CHECK, below), and one thing more: the wall offers part 2 only where this box's
roster lets a run walk the part whole, `through = "stage"` (roster.nix). Where the roster
stops a run at its gates or its merge, the row says so and takes no tap — a hand on msa2 may
still start such a run (`systemctl start manamesh-press-stage@newest`), which is what that
line is for, but the wall starts the part, and a part that stops halfway is not the part.
A row that would start names the update it would take, and the wall's start names that very
update back (`--answer 2 RUN`), so a run of part 1 between a look and a tap cannot change
what is staged: the start is of the update the row showed, or it is refused.

PART 2'S CHECK — would it start now, and on which update. Asked with the update's name: a
run's, as part 1 named it, or `newest`. It would not start while a part is running, while
the press is held, while an update is staged or `main` is closed, when no update is
prepared, when the update it would take is the one the estate last went live on, and when
the one that is named is not kept on this box or did not end prepared. The live one is
`live` in WHERE THE PRESS STANDS, and it is refused whether it is named or is the newest:
`newest` does not fall back to an older update, so the row says it until part 1 prepares
the next (Daniel, 2026-11-15: *"2 should go disabled once the press completed"*; ADR-0102).
What it would take is the record of the run that prepared the update, read here as far as
part 2 reads it. How old an update may be is no rule of its own: what msa2 keeps is what
can be taken (prepare.py, `prune` — seven days of runs, and the newest prepared one
whatever its age), so an update prepared before the live one, named by hand, is taken.

PART 3'S CHECK — would a start of part 3 run now (live.py, beside this file). It would not
while a part is running, while the press is held, or while `main` is closed with no update
staged — a run of part 2 that ended after its merge, which a hand has to look at first: the
words part 2's check says them in. That is all a start by hand is held to, so a run by hand
walks with no update staged too — every box then rebooted onto what it runs, which is how
each build session of part 3 proves its stations on the live estate (Daniel, 2026-11-22,
D2 of [[pi-consolidation]] #52). It names no update: part 3 takes the one update that is
staged, and there is never a second for a start to choose (ADR-0102's amendment of
2026-11-23). After a hold's lift `main` is open and the update still staged, so a start
walks that same update again, from its start (Daniel, 2026-11-22, D3 of #52: «B»). Not near the hosts' quiet hours either: they go for the whole estate once the
press is built (Daniel, 2026-11-23, [[quiet-hours-removed]]).

PART 3'S ANSWER — what the wall's third row says, and what its start is asked. Its check
first; then the wall starts part 3 only on an update every box has staged — `no update is
staged — part 2 stages one` otherwise — and only once the part is built whole: until then
the row says how far it is built (`LIVE_BUILT`), and takes no tap. A run that walks part of
the part is a hand's, never a tap's, as for part 2 (Daniel, 2026-11-23, D4 of #53). Where
part 3 is built as far as the reboots of the boxes before the press's own, the row names the
last of them by the roster's boxes, which the module hands over beside `through`
(PRESS_BOXES, PRESS_OWN_BOX): `part 3 is built as far as kopia's reboot` (D4 of #55). From
#56 it was built as far as `green`, the estate turning green once the press's own box is back:
`part 3 is built as far as the estate turning green` (D7 of #56). Since #59 it is built whole,
and the row starts it on a staged update: nothing is staged until a hand moves the roster's
`through` to `stage`, so the row says `no update is staged — part 2 stages one` until then.

HOW IT ENDS. `--answer`: exit 0 with the answer on stdout; exit 1 when the lock could not be
read, and nothing on stdout — whoever asked must not take silence for "would start".
`--write`: exit 0 once the entry is written, exit 1 when it could not be. Arguments this
program does not understand are refused, exit 2, before anything is read.
"""
import datetime
import fcntl
import json
import os
import re
import sys
import time

SCHEMA = "press-feed/v1"
# A part's status, which this program reads and the part writes — prepare.py, for part 1: the
# name has one home, here, below all of them.
STATUS_SCHEMA = "press-status/v1"
# Where the press stands beyond what is prepared, which parts 2 and 3 will write.
STANDS_SCHEMA = "press-stands/v1"
TAG = "[press-feed]"
USAGE = "usage: press-feed --state DIR (--answer PART | --answer 2 RUN | --write)"
UTC = datetime.timezone.utc

# A start tries for the press's lock this long before it says a part is running: `held`, below,
# keeps it for an instant, and must not turn a start away.
CLAIM_TRIES = 10
CLAIM_WAIT_S = 0.1
# A writer of the entry waits this long for another writer, then gives up.
WRITE_TRIES = 100
WRITE_WAIT_S = 0.05

PARTS = (1, 2, 3)
DOES = {
    1: "msa2 decides what moves and builds every box's system",
    2: "the prepared update is merged and every box stages it",
    3: "every box is backed up and rebooted onto it, in order",
}
ACTS_ON = {1: "each repo's main, as it stands", 2: "the update run %s prepared",
           3: "the update run %s prepared, staged on every box"}
# The word a part's run ends with when it has made its product (ADR-0102's amendment of
# 2026-11-14): any other ending left none. The entry says which it was — `run.ok` — so the
# wall never reads an ending's word to learn whether it was a good one.
PRODUCT = {1: "prepared", 2: "staged", 3: "live"}
# The words a start is refused with, and the wall's row shows: one home for both.
RUNNING_FMT = "part %d is running"
RUNNING = RUNNING_FMT % 1
# How far part 3 is built: the last station of walk.py's list of part 3 that its program walks
# — live.py walks the list up to it, and will not load without code for each — or None once
# it walks them all, when the wall may start it. A station is named by its id, or, since
# #55, BEFORE_OWN: the reboots of every box the roster has before the press's own, whose
# stations are named after those boxes, so that no file of the press spells one (press/
# roster.nix). Here and not in walk.py, since this file is handed out by itself and imports
# nothing of its folder (update-control's suite). Since #56, `green`: the press's own box
# rebooted, and the estate turning green after it. Since #59, None: the part is built whole —
# the boxes after the press's own, and `main` opening ([[press-boxes-after-msa2]]) — and the
# wall starts it on an update every box has staged (PART 3'S ANSWER).
BEFORE_OWN = "the boxes before its own"
LIVE_BUILT = None
# Where a hold of part 3's at its last station stands: `open`, where every box had booted the
# update and `main` did not open. The lift reads the boxes before it opens anything there, as
# with no hold, and marks the update live (stage.py, THE LIFT; Daniel, 2026-11-25, D3 of
# [[pi-consolidation]] #59). walk.py's id for the station.
HOLD_AT_OPEN = "open"
# A station whose id says nothing to a reader, in the row's words: walk.py's own `say` for it.
BUILT_SAY = {"green": "the estate turning green"}
# A run that carries on after the press's own box reboots (A RUN THAT CARRIES ON, in the
# header): its file in the state folder, and the line `held` says for it.
CARRY_SCHEMA = "press-carry-on/v1"
CARRY_KEYS = ("run", "box", "boot_id", "since", "until")
CARRY_LINE = "part 3, run %s, carries on after %s's reboot"
NOTHING_STAGED = "no update is staged — part 2 stages one"
LIVE_PARTIAL = "part 3 is built as far as %s, so the wall does not start it"
# The roster's boxes, in its order, and the box the press runs on: handed over by the module
# as these two variables, as `through` is (PART 3'S ANSWER in the header), so that the row
# can name the box part 3 is built as far as.
BOXES_ENV, OWN_ENV = "PRESS_BOXES", "PRESS_OWN_BOX"
# How far part 2 walks on this box: the roster's `through`, handed over by the module as this
# variable (PART 2'S ANSWER in the header). The wall starts part 2 only where it is `stage`.
THROUGH_ENV = "PRESS_THROUGH"
WHOLE = "stage"
PARTIAL = "the roster stops part 2 at its %s, so the wall does not start it"
THROUGH_UNREAD = "how far part 2 walks on this box was not handed over, so the wall does not start it"
# Part 2's own, beside them (PART 2'S CHECK in the header).
NEWEST = "newest"
RUN_RE = re.compile(r"^\d{8}T\d{6}Z$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
NO_SUCH_UPDATE = ("%s names no update: an update is named by the run that prepared it, like "
                  "20261117T064500Z, or `newest`")
HELD = "the press is held at %s — %s"
STAGED = "an update is staged already%s — part 3 takes it live"
WENT_LIVE = "the update run %s prepared went live at %s — part 1 prepares the next"
CLOSED = ("main is closed by the press and no update is staged — a run of part 2 ended after "
          "its merge, and a hand has to look before another starts")
NONE_PREPARED = "no prepared update is kept on msa2 — part 1 prepares one"
NOT_KEPT = "run %s is not kept on msa2: it never ran, or it was older than the days kept"
NOT_PREPARED = "run %s is no prepared update: its record says %s"
LOCK_UNREAD = "the press's lock was not read: %s"
DIED = "it ended without a word — killed, or msa2 went down under it"
# The same, under the station it left running: the band's one line there.
DIED_AT = "ended without a word"


class Refusal(Exception):
    """Arguments this program does not understand: exit 2, nothing read."""


class Unread(Exception):
    """Part 1's status could not be read; the message is what the entry and the row say."""


class Busy(Exception):
    """Another writer held the entry for longer than this one waits."""


def say(msg):
    print("%s %s" % (TAG, msg), flush=True)


def clip(text, n=400):
    """One line, sized for the sentence a record or a row carries."""
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def stamp(when=None):
    when = when or datetime.datetime.now(UTC)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- the press's one lock

def lock_path(state):
    return os.path.join(state, "lock")


def status_path(state, part=1):
    """A part's status: the part writes it there, and its readers read it there. Part 1's is
    `status.json`, as prepare.py has written it since before another part had one."""
    return os.path.join(state, "status.json" if part == 1 else "status-%d.json" % part)


def runs_path(state, part=1):
    """Where a part keeps its runs, a folder each: part 1's is `runs`, as prepare.py has kept
    them since before another part had any, and a later part's is `runs-<part>`."""
    return os.path.join(state, "runs" if part == 1 else "runs-%d" % part)


def stands_path(state):
    """Where the press stands beyond what is prepared (WHERE THE PRESS STANDS, above)."""
    return os.path.join(state, "stands.json")


def claim(state, carry_on=False):
    """Take the press's lock for a start: (fd, None), or (None, who holds it) when a part is
    running — a run that carries on after the press's own box rebooted among them (A RUN THAT
    CARRIES ON, in the header). Part 3's own start says `carry_on` and takes the lock past such
    a run, which it then carries on itself (live.py). The caller keeps the fd open for as long
    as its part runs."""
    fd = os.open(lock_path(state), os.O_RDWR | os.O_CREAT, 0o644)
    for attempt in range(CLAIM_TRIES):
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if attempt + 1 < CLAIM_TRIES:
                time.sleep(CLAIM_WAIT_S)
    else:
        holder = os.pread(fd, 200, 0).decode("utf-8", "replace").strip()
        os.close(fd)
        return None, holder
    if carry_on:
        return fd, None
    try:
        waiting = carrying(state)
    except Unread as e:
        waiting = "part 3 — %s" % e
    if waiting is None:
        return fd, None
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)
    return None, waiting


def held(state, carry=True):
    """Is a part running? (whether, who holds the lock) — asked of the lock itself and without
    keeping it, and of a run that carries on after the press's own box rebooted (A RUN THAT
    CARRIES ON, in the header), unless `carry` is False: the unit's stop step asks the kernel's
    lock alone. A state folder in which no part has ever started holds no lock. Raises OSError
    when the lock could not be asked: that is not an answer, and no caller may take it for one."""
    try:
        fd = os.open(lock_path(state), os.O_RDONLY)
    except FileNotFoundError:
        fd = None
    if fd is not None:
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True, os.pread(fd, 200, 0).decode("utf-8", "replace").strip()
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
    if not carry:
        return False, ""
    try:
        waiting = carrying(state)
    except Unread as e:
        raise OSError(str(e)) from None
    return (True, waiting) if waiting is not None else (False, "")


# ---------------------------------------------------------------- a run that carries on

def carry_path(state):
    return os.path.join(state, "carry-on.json")


def read_carry(state):
    """The run that carries on after the press's own box rebooted, as part 3 wrote it — a dict
    of CARRY_KEYS — or None where no such file is there. Unread where one is there and cannot
    be read, or is not one: never taken for no run."""
    try:
        with open(carry_path(state)) as f:
            carry = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise Unread("the file of a run that carries on after a reboot was not read: %s"
                     % clip(e, 160))
    if not (isinstance(carry, dict) and carry.get("schema") == CARRY_SCHEMA
            and all(isinstance(carry.get(key), str) and carry[key] for key in CARRY_KEYS)
            and RUN_RE.match(carry["run"]) and moment(carry["until"]) is not None):
        raise Unread("%s is no %s: %s" % (carry_path(state), CARRY_SCHEMA, clip(repr(carry), 160)))
    return carry


def carrying(state, when=None):
    """The holder's line of a run that carries on and whose time has not passed — None where
    none does (A RUN THAT CARRIES ON, in the header); Unread as `read_carry`."""
    carry = read_carry(state)
    if carry is None:
        return None
    now_ = when or datetime.datetime.now(UTC)
    if moment(carry["until"]) <= now_:
        return None
    return CARRY_LINE % (carry["run"], carry["box"])


def write_carry(state, **carry):
    """Write the file of a run that carries on, renamed into place (CARRY_KEYS, all of them)."""
    missing = [key for key in CARRY_KEYS if not (isinstance(carry.get(key), str) and carry[key])]
    if missing:
        raise ValueError("a run that carries on names its %s" % ", ".join(missing))
    tmp = carry_path(state) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(dict(carry, schema=CARRY_SCHEMA), f, indent=1)
        f.write("\n")
    os.replace(tmp, carry_path(state))


def drop_carry(state):
    """The run no longer waits to be carried on: its file goes. None was there, nothing to do."""
    try:
        os.remove(carry_path(state))
    except FileNotFoundError:
        pass


def moment(text):
    """An ISO second, `2026-11-24T21:00:00Z`, as an aware time — None where it is no such."""
    try:
        return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def part_of(holder):
    """Which part holds the press's lock, from the line its holder wrote there (THE PRESS'S ONE
    LOCK, above): a later part begins its line with `part <n>`; part 1's has no such word, and
    a holder that has written nothing yet is taken for part 1 too — the one part that could
    hold the lock before a later one was built."""
    named = re.match(r"part ([1-3])\b", holder or "")
    return int(named.group(1)) if named else 1


def running_words(which):
    """The words a start is turned away with while a part runs. `which` is that part's number;
    anything else that is true — a run's own word about itself — is part 1."""
    return RUNNING_FMT % (which if type(which) is int and which in PARTS else 1)


# ---------------------------------------------------------------- each part's answer

def answer(part, running, state=None, update=NEWEST, through=None):
    """One part's answer. `running` is whether a part is running — False, the number of the
    part that is, or an OSError when the lock could not be asked, in which case the part does
    not say it would start. Part 2's answer reads the press's state folder, `state`, for the
    update `update` names, and `through` is how far it walks on this box (PART 2'S ANSWER);
    part 3's reads where the press stands there (PART 3'S ANSWER)."""
    if part not in PARTS:
        raise Refusal("the press has no part %r: its parts are %s"
                      % (part, ", ".join(str(p) for p in PARTS)))
    if part == 2:
        return stage_answer(state, running, update, through)
    if part == 3:
        return live_answer(state, running)
    if isinstance(running, OSError):
        why = LOCK_UNREAD % clip(running, 160)
    else:
        why = running_words(running) if running else None
    return {"part": 1, "live": why is None, "why": why, "does": DOES[1],
            "acts_on": ACTS_ON[1] if why is None else None, "update": None}


def stage_answer(state, running, update=NEWEST, through=None):
    """Part 2's answer to the wall (PART 2'S ANSWER in the header): its own check, then whether
    this box's roster lets a run walk the part whole. A live answer names the update a start
    would take, by the run that prepared it."""
    why, rec = stage_check(state, update, running)
    if why is None and through != WHOLE:
        why = PARTIAL % through if isinstance(through, str) and through.strip() else THROUGH_UNREAD
    live = why is None
    return {"part": 2, "live": live, "why": why, "does": DOES[2],
            "acts_on": ACTS_ON[2] % rec["id"] if live else None,
            "update": rec["id"] if live else None}


# `live_answer` with no `built` handed: the part as this file says it is built (LIVE_BUILT).
_AS_BUILT = object()


def live_answer(state, running, built=_AS_BUILT):
    """Part 3's answer to the wall (PART 3'S ANSWER in the header): its own check, then an
    update every box has staged, then the part built whole — `built` is how far it is,
    LIVE_BUILT unless a caller says otherwise, None for whole. A live answer names the
    staged update in `acts_on`, by the run that prepared it."""
    if built is _AS_BUILT:
        built = LIVE_BUILT
    why, stands = live_check(state, running)
    staged = stands.get("staged") if stands is not None else None
    if why is None and staged is None:
        why = NOTHING_STAGED
    if why is None and built is not None:
        why = LIVE_PARTIAL % built_words(built)
    live = why is None
    run = staged.get("run") if live else None
    return {"part": 3, "live": live, "why": why, "does": DOES[3],
            "acts_on": ACTS_ON[3] % (run if isinstance(run, str) and run else "a run it does not name")
            if live else None,
            "update": None}


def built_words(built, environ=None):
    """How far part 3 is built, in the row's words (D4 of [[pi-consolidation]] #55): `its stop`,
    `its backup` — and for BEFORE_OWN the reboot of the last box before the press's own, by the
    name the module hands over (`kopia's reboot`), or, where it handed none that says it, `the
    reboots before its own box`: words that name no box, never a wrong one. A station whose id
    says nothing to a reader is said in walk.py's words for it (BUILT_SAY): `the estate turning
    green` (D7 of #56)."""
    if built in BUILT_SAY:
        return BUILT_SAY[built]
    if built != BEFORE_OWN:
        return "its %s" % built
    env = os.environ if environ is None else environ
    names, own = env.get(BOXES_ENV, "").split(), env.get(OWN_ENV, "").strip()
    if own in names and names.index(own) > 0:
        return "%s's reboot" % names[names.index(own) - 1]
    return "the reboots before its own box"


def through_of(environ=None):
    """How far part 2 walks on this box, as the module handed it over — None when it did not."""
    return (os.environ if environ is None else environ).get(THROUGH_ENV)


def ask(state):
    """Whether a part is running, for `answer`: False, the number of the part that holds the
    lock, or the OSError the question met."""
    try:
        running, holder = held(state)
    except OSError as e:
        return e
    return part_of(holder) if running else False


# ---------------------------------------------------------------- part 2's check

def prepared_record(state, run):
    """The record of the run that prepared an update, as far as part 2 reads it: (None, the
    record), or (why this update cannot be taken, None). Part 2 takes a commit per repo and a
    system per box out of it, so a record that does not name those is no update a later part
    can take — said here, at the start, and never found out at the merge."""
    path = os.path.join(runs_path(state), run, "record.json")
    try:
        with open(path) as f:
            rec = json.load(f)
    except FileNotFoundError:
        return NOT_KEPT % run, None
    except (OSError, ValueError) as e:
        return "run %s's record was not read: %s" % (run, clip(e, 160)), None
    if not isinstance(rec, dict) or not str(rec.get("schema")).startswith("press-prepared/"):
        return "run %s's record is not a prepared update's: %s" % (run, path), None
    if rec.get("id") != run:
        return "run %s's record names another run, %s" % (run, clip(repr(rec.get("id")), 40)), None
    if rec.get("outcome") != "prepared":
        return NOT_PREPARED % (run, clip(rec.get("outcome"), 40)), None
    repos, boxes = rec.get("repos"), rec.get("boxes")

    def commit(value):
        return isinstance(value, str) and bool(COMMIT_RE.match(value))

    if not (isinstance(repos, dict) and repos and isinstance(boxes, dict) and boxes
            and all(isinstance(repo, dict) and commit(repo.get("base")) and commit(repo.get("commit"))
                    for repo in repos.values())
            and all(isinstance(box, dict) and isinstance(box.get("repo"), str)
                    and isinstance(box.get("system"), str) and box["system"].startswith("/")
                    for box in boxes.values())):
        return ("run %s's record does not name a commit for each of its repos and a system for "
                "each of its boxes: no later part can take it" % run), None
    return None, rec


def stage_check(state, update=NEWEST, running=False):
    """Part 2's check (PART 2'S CHECK in the header): (None, the record of the update a start
    would take), or (why it would not start, None) — in the words its start refuses with.
    `update` names the update: the run that prepared it, or `newest`. `running` is whether a
    part is running, as for `answer`; a start that holds the press's lock itself says False."""
    if isinstance(running, OSError):
        return LOCK_UNREAD % clip(running, 160), None
    if running:
        return running_words(running), None
    if not (isinstance(update, str) and (update == NEWEST or RUN_RE.match(update))):
        return NO_SUCH_UPDATE % clip(repr(update), 60), None
    try:
        stands = read_stands(stands_path(state))
    except Unread as e:
        return str(e), None
    hold, staged = stands.get("hold"), stands.get("staged")
    if hold is not None:
        return held_words(hold), None
    if staged is not None:
        run = staged.get("run")
        return STAGED % (" (run %s)" % run if isinstance(run, str) and run else ""), None
    if stands.get("main", "open") != "open":
        return CLOSED, None
    if update == NEWEST:
        try:
            status = read_status(status_path(state))
        except Unread as e:
            return str(e), None
        if status.get("prepared") is None:
            return NONE_PREPARED, None
        update = status["prepared"]["id"]
    # The update the estate last went live on is not taken again, whether it is named or is
    # the newest — `newest` does not fall back to an older update — and an older one named by
    # hand is taken as before (PART 2'S CHECK in the header).
    live = stands.get("live")
    if live is not None and live.get("run") == update:
        at = live.get("at")
        return WENT_LIVE % (update, clip(at, 40) if isinstance(at, str) and at.strip()
                            else "a time it does not name"), None
    return prepared_record(state, update)


def held_words(hold):
    """What a start is refused with while a hold stands — by part 2 and by part 3 alike: where,
    why, and the command that lifts it."""
    why = HELD % (hold.get("box") or "a box it does not name",
                  clip(hold.get("why") or "it gives no reason", 200))
    if isinstance(hold.get("lift"), str) and hold["lift"].strip():
        why += "; lifted by hand on msa2: %s" % clip(hold["lift"], 120)
    return why


# ---------------------------------------------------------------- part 3's check

def live_check(state, running=False):
    """Part 3's check (PART 3'S CHECK in the header): (None, where the press stands), or (why
    a start would not run, None) — in the words its start refuses with. A start by hand is
    held to this alone; the wall is held to more (`live_answer`). `running` is `answer`'s; a
    start that holds the press's lock itself says False."""
    if isinstance(running, OSError):
        return LOCK_UNREAD % clip(running, 160), None
    if running:
        return running_words(running), None
    try:
        stands = read_stands(stands_path(state))
    except Unread as e:
        return str(e), None
    if stands.get("hold") is not None:
        return held_words(stands["hold"]), None
    if stands.get("main", "open") != "open" and stands.get("staged") is None:
        return CLOSED, None
    return None, stands


# ---------------------------------------------------------------- part 1's status

def read_status(path, what="the press's status", absent=False):
    """A status as its part wrote it, or Unread. Its shape is checked as far as its readers
    read it: a file that is not a status must never be judged as one. With `absent`, a file
    that is not there is None — a part that has never run — and that alone: any other
    failure to read it is Unread."""
    try:
        with open(path) as f:
            status = json.load(f)
    except FileNotFoundError as e:
        if absent:
            return None
        raise Unread("%s was not read: %s" % (what, clip(e, 160)))
    except (OSError, ValueError) as e:
        raise Unread("%s was not read: %s" % (what, clip(e, 160)))
    if not isinstance(status, dict) or status.get("schema") != STATUS_SCHEMA:
        raise Unread("%s is not a %s: %s" % (what, STATUS_SCHEMA, path))
    for key in ("newest", "finished", "prepared"):
        entry = status.get(key)
        if entry is None:
            continue
        if not (isinstance(entry, dict) and isinstance(entry.get("id"), str)
                and isinstance(entry.get("outcome"), str) and isinstance(entry.get("why"), list)):
            raise Unread("%s names no run under `%s` that its readers can read" % (what, key))
    if status.get("newest") is None:
        raise Unread("%s names no run: none has started on this box" % what)
    return status


def read_stands(path):
    """Where the press stands beyond what is prepared, or Unread. A file that is not there is
    {}: nothing is staged, no update of this press has gone live, main is open and nothing
    holds — what is true until a part writes otherwise."""
    try:
        with open(path) as f:
            stands = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Unread("where the press stands was not read: %s" % clip(e, 160))
    if not isinstance(stands, dict) or stands.get("schema") != STANDS_SCHEMA:
        raise Unread("where the press stands is not a %s: %s" % (STANDS_SCHEMA, path))
    if stands.get("main", "open") not in ("open", "closed"):
        raise Unread("where the press stands says main is %r, and it is open or closed"
                     % (stands.get("main"),))
    for key in ("staged", "live", "hold"):
        if stands.get(key) is not None and not isinstance(stands[key], dict):
            raise Unread("where the press stands names no `%s` that its readers can read" % key)
    return stands


STANDS_KEYS = ("staged", "live", "main", "hold")


def write_stands(state, **changes):
    """Where the press stands, with these keys changed, renamed into place: `staged`, `live`,
    `main`, `hold` — and no other, which is a ValueError and nothing written. Every key the
    caller does not name stays as it is. Raises Unread when the file that is there could not
    be read: what could not be read is never written over. The caller holds the press's one
    lock (WHERE THE PRESS STANDS, above). Returns what the file now holds."""
    unknown = sorted(set(changes) - set(STANDS_KEYS))
    if unknown:
        raise ValueError("where the press stands has no key %s: its keys are %s"
                         % (", ".join(unknown), ", ".join(STANDS_KEYS)))
    path = stands_path(state)
    stands = dict(read_stands(path), schema=STANDS_SCHEMA)
    stands.update(changes)
    if stands.get("main", "open") not in ("open", "closed"):
        raise ValueError("main is %r, and it is open or closed" % (stands.get("main"),))
    for key in ("staged", "live", "hold"):
        if stands.get(key) is not None and not isinstance(stands[key], dict):
            raise ValueError("`%s` is neither null nor an object" % key)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(stands, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)
    return stands


def walk_of(status, run_id):
    """A status's walk when it is that run's: (the station it stands at, its stations). A walk
    under another run's name, or one that is no walk, is (None, None) — a run from before runs
    walked draws no stations, and never another run's."""
    walk = status.get("walk")
    if (isinstance(walk, dict) and walk.get("run") == run_id and isinstance(walk.get("acts"), list)
            and all(isinstance(act, dict) and isinstance(act.get("id"), str)
                    and isinstance(act.get("st"), str) for act in walk["acts"])):
        point = walk.get("point")
        return (point if isinstance(point, str) else None), [dict(act) for act in walk["acts"]]
    return None, None


def words_of(walk):
    """What a part says of its run beside the stations — (its headline, its sentence), each
    None where the part gives none — from a walk `walk_of` has taken as the run's. The
    headline is the few words the wall says in place of a station's name — boxes that work
    side by side are counted there, `3 of 6 staged` — and the sentence stands under the walk."""
    return tuple(clip(walk[key], n) if isinstance(walk.get(key), str) and walk[key].strip() else None
                 for key, n in (("headline", 80), ("detail", 400)))


def count_of(entry, key):
    """A count a run's status carries — how many subjects it moves (`moves`), how many a rule
    held where they stand (`held`) — as a whole number, or None where the status has none:
    a run from before runs counted it, or one that ended before it had."""
    count = entry.get(key)
    return count if isinstance(count, int) and not isinstance(count, bool) and count >= 0 else None


def by_hand_of(entry):
    """The reason a hand held this run's whole update back with, as its status carries it
    (`by_hand`), or None: no hand held it, or the run is from before runs said so."""
    reason = entry.get("by_hand")
    return reason if isinstance(reason, str) and reason else None


def run_of(part, status):
    """The entry's `run` for a part's newest run, as its status has it. The update a run of
    part 1 carries is the one it makes, prepared when it ended so; a later part says which
    update it carries in its own status."""
    newest = status["newest"]
    point, acts = walk_of(status, newest["id"])
    # A part's words ride its walk: with no stations of this run's, none of them is told.
    headline, detail = words_of(status["walk"]) if acts is not None else (None, None)
    if part == 1:
        update = {"prepared": newest.get("ended") if newest["outcome"] == "prepared" else None,
                  "staged": None, "live": None}
    else:
        update = newest.get("update") if isinstance(newest.get("update"), dict) else None
    return {"part": part, "id": newest["id"], "started": newest.get("started"),
            "ended": newest.get("ended"), "outcome": newest["outcome"],
            "ok": None if newest["outcome"] == "running" else newest["outcome"] == PRODUCT[part],
            "why": [clip(line) for line in newest["why"]],
            "update": update, "point": point, "headline": headline, "detail": detail,
            "acts": acts}


# ---------------------------------------------------------------- the entry

def compose(state, mine=None, when=None, part=1, through=None):
    """The entry, from what is true now. `mine` is a run's own word about the lock it holds
    itself, which it cannot ask: "running" at its start, "ended" at its end — and `part` the
    part that run is of. Every other writer leaves both out and the lock is asked. `through`
    is how far part 2 walks on this box; left out, it is what the module handed over."""
    if through is None:
        through = through_of()
    if mine not in (None, "running", "ended"):
        raise ValueError("mine is %r, and it is None, 'running' or 'ended'" % (mine,))
    if part not in PARTS:
        raise ValueError("the press has no part %r" % (part,))
    running = ask(state) if mine is None else (part if mine == "running" else False)
    unread = []
    statuses = {}
    for part in PARTS:
        try:
            status = read_status(status_path(state, part),
                                 what="the press's status" if part == 1 else "part %d's status" % part,
                                 absent=part != 1)
        except Unread as e:
            status = None
            unread.append(str(e))
        statuses[part] = status or {}
    try:
        stands = read_stands(stands_path(state))
    except Unread as e:
        stands = None
        unread.append(str(e))

    # Each part's newest run. Only one part runs at a time, under the press's one lock: with
    # the lock held, the run in flight is the one that says `running` and started last, and
    # any other that still says so is gone; with the lock free, every one that says so is.
    runs = {part: run_of(part, status) for part, status in statuses.items()
            if status.get("newest") is not None}
    saying = sorted((part for part, run in runs.items() if run["outcome"] == "running"),
                    key=lambda part: (runs[part]["started"] or "", part))
    flying = saying[-1] if saying and running is not False else None
    for part in saying:
        if part != flying and not isinstance(running, OSError):
            # The status still says running and its run does not hold the lock: the run is
            # gone. Its part's next start writes `died` into its record; the wall is told now.
            runs[part].update(outcome="died", ok=False, why=[DIED], headline=None, detail=None)
            for act in runs[part]["acts"] or ():
                if act["st"] == "on":
                    act.update(st="bad", failed=DIED_AT)
                    act.pop("doing", None)

    # The part in flight, or the last that ended.
    if flying is not None:
        run = runs[flying]
    else:
        ended = sorted(runs.values(), key=lambda r: (r["ended"] or r["started"] or "", r["part"]))
        run = ended[-1] if ended else None

    parts = [answer(p, running, state, NEWEST, through) for p in PARTS]
    # When each part last ran and how that ended: its newest run once that has ended, a run
    # that died included; while it is in flight, the newest that ended before it.
    for entry in parts:
        mine_ = runs.get(entry["part"])
        last = (mine_ if mine_ is not None and mine_["outcome"] != "running"
                else statuses[entry["part"]].get("finished"))
        entry["last"] = ({"at": last.get("ended") or last.get("started"),
                          "outcome": last["outcome"]} if last is not None else None)

    prepared = statuses[1].get("prepared")
    return {
        "schema": SCHEMA,
        "written": stamp(when),
        "unread": "; ".join(unread) or None,
        "stands": {
            "prepared": ({"run": prepared["id"], "at": prepared.get("ended"),
                          "moves": count_of(prepared, "moves"),
                          "held": count_of(prepared, "held"),
                          "by_hand": by_hand_of(prepared)}
                         if prepared is not None else None),
            "staged": stands.get("staged") if stands is not None else None,
            "live": stands.get("live") if stands is not None else None,
            # Not read is not open: a reader that asks whether main is closed must not be
            # told it is open by an entry that could not look (tools/estate-sync.sh).
            "main": stands.get("main", "open") if stands is not None else None,
            "hold": stands.get("hold") if stands is not None else None,
        },
        "run": run,
        "parts": parts,
    }


def write(state, mine=None, part=1):
    """Write the entry anew and return it. `mine` and `part` are `compose`'s. Raises Busy when
    another writer held it for the whole wait, and OSError when the folder would not take it."""
    lock_fd = os.open(os.path.join(state, "feed.lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        for attempt in range(WRITE_TRIES):
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if attempt + 1 == WRITE_TRIES:
                    raise Busy("another writer held the entry for %.0f s"
                               % (WRITE_TRIES * WRITE_WAIT_S))
                time.sleep(WRITE_WAIT_S)
        entry = compose(state, mine, part=part)
        tmp = os.path.join(state, "feed.json.tmp")
        with open(tmp, "w") as f:
            json.dump(entry, f, indent=1)
            f.write("\n")
        os.replace(tmp, os.path.join(state, "feed.json"))
        return entry
    finally:
        os.close(lock_fd)


# ---------------------------------------------------------------- by hand, and for the button

def parse_args(argv):
    update = NEWEST
    if len(argv) == 3 and argv[0] == "--state" and argv[2] == "--write":
        mode, part = "write", None
    elif len(argv) in (4, 5) and argv[0] == "--state" and argv[2] == "--answer":
        mode = "answer"
        if argv[3] not in [str(p) for p in PARTS]:
            raise Refusal("the press has no part %r: its parts are %s"
                          % (argv[3], ", ".join(str(p) for p in PARTS)))
        part = int(argv[3])
        if len(argv) == 5:
            # Only part 2 is asked of an update, and only by its run's name or `newest`.
            if part != 2:
                raise Refusal("part %d is asked of no update: %s" % (part, argv[4]))
            if not (argv[4] == NEWEST or RUN_RE.match(argv[4])):
                raise Refusal(NO_SUCH_UPDATE % clip(repr(argv[4]), 60))
            update = argv[4]
    else:
        raise Refusal("it takes --state DIR and then --answer PART [RUN] or --write, not: %s"
                      % (" ".join(argv) or "(no argument)"))
    if not os.path.isabs(argv[1]):
        raise Refusal("the state folder is not an absolute path: %s" % argv[1])
    return argv[1], mode, part, update


def main(argv):
    try:
        state, mode, part, update = parse_args(argv)
    except Refusal as e:
        print("%s refused: %s — nothing read\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    if mode == "answer":
        running = ask(state)
        if isinstance(running, OSError):
            print("%s %s" % (TAG, LOCK_UNREAD % clip(running, 160)), file=sys.stderr)
            return 1
        print(json.dumps(answer(part, running, state, update, through_of())), flush=True)
        return 0
    try:
        entry = write(state)
    except (Busy, OSError) as e:
        print("%s the entry was not written: %s" % (TAG, clip(e, 200)), file=sys.stderr)
        return 1
    run = entry["run"]
    say("written: %s; part 1 %s" % (
        "run %s %s" % (run["id"], run["outcome"]) if run else "no run read",
        "would start" if entry["parts"][0]["live"] else "would not start — %s" % entry["parts"][0]["why"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
