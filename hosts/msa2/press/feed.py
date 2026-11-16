#!/usr/bin/env python3
"""press-feed — the press's entry on the hub's feed (ADR-0102's amendment of 2026-11-15 on
what the wall shows of a press), and the two things it is made from that every part shares:
the press's one lock, and each part's answer to "would you start now".

    press-feed --state DIR --answer PART    print PART's answer as one line of JSON
    press-feed --state DIR --write          write the entry anew from what is true now

DIR is the press's state folder, handed over by the NixOS module (hosts/msa2/press.nix): this
program names it nowhere, and it reads nothing else — no roster, no repo, no box.

THE ENTRY. <state>/feed.json, renamed into place: one object, which msa2's hoststats relays
whole as `press` on the hub's feed. The wall's menu, its band and its chip draw it and
tools/estate-sync.sh reads it, and none of them judges it — what they say is written here.
    stands   where the press stands between the parts. `prepared` is the newest prepared
             update: its run, when it was made, how many subjects it moves (`moves`: inputs
             and pins together) and how many pins a rule held where they stand (`held`) —
             each null for a run from before runs counted it. `staged`, `live`, `main` and
             `hold` are what <state>/stands.json says (WHERE THE PRESS STANDS, below)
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
    staged   null, or the update every box has staged: its run, and since when
    live     null, or when the estate last went live on an update: `at`, and `run`, the
             update that went live — null for the one time the old press's last run gave it,
             which the module seeds the file with (hosts/msa2/press.nix)
    main     `open` or `closed`: closed from part 2's merge until part 3 has ended
    hold     null, or the press held where a part stopped and needs a hand: its `box`, `at`,
             `why`, `lift` — the command that lifts it, by hand on msa2 — and `run`, the
             run that stopped, in the shape of the entry's own `run`, which the band draws
             for as long as the hold stands
A file that is not there is all four quiet. One that cannot be read is said in `unread`.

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
record, says whether a part is running.

EACH PART'S ANSWER is the check its start runs, so the wall shows before a tap what the start
says after it (ADR-0102's amendments of 2026-11-14 and 2026-11-15):
    live     whether the part would start now
    why      the reason when it would not, in the words its start refuses with
    does     what the part does
    acts_on  what a start would act on, when it would start
    last     when the part last ran and how that ended, or null (in the entry only: `--answer`
             asks the lock alone and reads no status)
Part 1 starts whenever no part is running (Daniel, 2026-11-15), so its answer is the lock.
Parts 2 and 3 are not built and say that.

HOW IT ENDS. `--answer`: exit 0 with the answer on stdout; exit 1 when the lock could not be
read, and nothing on stdout — whoever asked must not take silence for "would start".
`--write`: exit 0 once the entry is written, exit 1 when it could not be. Arguments this
program does not understand are refused, exit 2, before anything is read.
"""
import datetime
import fcntl
import json
import os
import sys
import time

SCHEMA = "press-feed/v1"
# A part's status, which this program reads and the part writes — prepare.py, for part 1: the
# name has one home, here, below all of them.
STATUS_SCHEMA = "press-status/v1"
# Where the press stands beyond what is prepared, which parts 2 and 3 will write.
STANDS_SCHEMA = "press-stands/v1"
TAG = "[press-feed]"
USAGE = "usage: press-feed --state DIR (--answer PART | --write)"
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
ACTS_ON = {1: "each repo's main, as it stands"}
# The word a part's run ends with when it has made its product (ADR-0102's amendment of
# 2026-11-14): any other ending left none. The entry says which it was — `run.ok` — so the
# wall never reads an ending's word to learn whether it was a good one.
PRODUCT = {1: "prepared", 2: "staged", 3: "live"}
# The words a start is refused with, and the wall's row shows: one home for both.
RUNNING = "part 1 is running"
NOT_BUILT = "not built yet"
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


def stands_path(state):
    """Where the press stands beyond what is prepared (WHERE THE PRESS STANDS, above)."""
    return os.path.join(state, "stands.json")


def claim(state):
    """Take the press's lock for a start: (fd, None), or (None, who holds it) when a part is
    running. The caller keeps the fd open for as long as its part runs."""
    fd = os.open(lock_path(state), os.O_RDWR | os.O_CREAT, 0o644)
    for attempt in range(CLAIM_TRIES):
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd, None
        except BlockingIOError:
            if attempt + 1 < CLAIM_TRIES:
                time.sleep(CLAIM_WAIT_S)
    holder = os.pread(fd, 200, 0).decode("utf-8", "replace").strip()
    os.close(fd)
    return None, holder


def held(state):
    """Is a part running? (whether, who holds the lock) — asked of the lock itself and without
    keeping it. A state folder in which no part has ever started holds no lock. Raises OSError
    when the lock could not be asked: that is not an answer, and no caller may take it for one."""
    try:
        fd = os.open(lock_path(state), os.O_RDONLY)
    except FileNotFoundError:
        return False, ""
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True, os.pread(fd, 200, 0).decode("utf-8", "replace").strip()
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False, ""
    finally:
        os.close(fd)


# ---------------------------------------------------------------- each part's answer

def answer(part, running):
    """One part's answer. `running` is whether a part is running — True, False, or an OSError
    when the lock could not be asked, in which case the part does not say it would start."""
    if part not in PARTS:
        raise Refusal("the press has no part %r: its parts are %s"
                      % (part, ", ".join(str(p) for p in PARTS)))
    if part != 1:
        return {"part": part, "live": False, "why": NOT_BUILT, "does": DOES[part], "acts_on": None}
    if isinstance(running, OSError):
        why = LOCK_UNREAD % clip(running, 160)
    else:
        why = RUNNING if running else None
    return {"part": 1, "live": why is None, "why": why, "does": DOES[1],
            "acts_on": ACTS_ON[1] if why is None else None}


def ask(state):
    """Whether a part is running, for `answer`: the lock's word, or the OSError it met."""
    try:
        return held(state)[0]
    except OSError as e:
        return e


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

def compose(state, mine=None, when=None):
    """The entry, from what is true now. `mine` is a run's own word about the lock it holds
    itself, which it cannot ask: "running" at its start, "ended" at its end. Every other
    writer leaves it out and the lock is asked."""
    if mine not in (None, "running", "ended"):
        raise ValueError("mine is %r, and it is None, 'running' or 'ended'" % (mine,))
    running = ask(state) if mine is None else mine == "running"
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

    parts = [answer(part, running) for part in PARTS]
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
                          "held": count_of(prepared, "held")}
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


def write(state, mine=None):
    """Write the entry anew and return it. Raises Busy when another writer held it for the
    whole wait, and OSError when the folder would not take it."""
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
        entry = compose(state, mine)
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
    if len(argv) == 3 and argv[0] == "--state" and argv[2] == "--write":
        mode, part = "write", None
    elif len(argv) == 4 and argv[0] == "--state" and argv[2] == "--answer":
        mode = "answer"
        if argv[3] not in [str(p) for p in PARTS]:
            raise Refusal("the press has no part %r: its parts are %s"
                          % (argv[3], ", ".join(str(p) for p in PARTS)))
        part = int(argv[3])
    else:
        raise Refusal("it takes --state DIR and then --answer PART or --write, not: %s"
                      % (" ".join(argv) or "(no argument)"))
    if not os.path.isabs(argv[1]):
        raise Refusal("the state folder is not an absolute path: %s" % argv[1])
    return argv[1], mode, part


def main(argv):
    try:
        state, mode, part = parse_args(argv)
    except Refusal as e:
        print("%s refused: %s — nothing read\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    if mode == "answer":
        running = ask(state)
        if isinstance(running, OSError):
            print("%s %s" % (TAG, LOCK_UNREAD % clip(running, 160)), file=sys.stderr)
            return 1
        print(json.dumps(answer(part, running)), flush=True)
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
