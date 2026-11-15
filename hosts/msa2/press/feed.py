#!/usr/bin/env python3
"""press-feed — the press's entry on the hub's feed (ADR-0102's amendment of 2026-11-15 on
what the wall shows of a press), and the two things it is made from that every part shares:
the press's one lock, and each part's answer to "would you start now".

    press-feed --state DIR --answer PART    print PART's answer as one line of JSON
    press-feed --state DIR --write          write the entry anew from what is true now

DIR is the press's state folder, handed over by the NixOS module (hosts/msa2/press.nix): this
program names it nowhere, and it reads nothing else — no roster, no repo, no box.

THE ENTRY. <state>/feed.json, renamed into place: one object, which msa2's hoststats relays
whole as `press` on the hub's feed. The wall's menu draws it and tools/estate-sync.sh reads
it, and neither judges it — what a row says is written here.
    stands   where the press stands between the parts. `prepared` is the newest prepared
             update: its run, and when it was made. `staged`, `live` and `hold` are null and
             `main` is `open` until the parts that write them are built: nothing can be
             staged, no box can hold the press and main cannot be closed by a press that
             has no part 2
    run      the part in flight, or the last that ended: which part, its run, its start, its
             end, how it ended and why. Its walk — the stations the wall's band draws — is
             not in the entry yet ([[press-on-the-wall]])
    parts    one answer per part, in the press's order (EACH PART'S ANSWER, below)
    unread   null, or why part 1's status could not be read. An entry that could not look
             says so: its `stands` and `run` are then empty because nothing was read, never
             because nothing is prepared
What a prepared update moves is not in the entry: part 1 builds each repo's `main` as it
stands and moves nothing until it decides what does ([[press-one-revision-per-input]]).

WHO WRITES IT. A run of part 1, when it starts and when it ends; and the reporter of part 1's
row at every pass — after every ending of the run's unit, however it ended, and every thirty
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
# Part 1's status, which this program reads and prepare.py writes: the name has one home, here,
# below both of them.
STATUS_SCHEMA = "press-status/v1"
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
    1: "msa2 reads every repo's main and builds every box's system",
    2: "the prepared update is merged and every box stages it",
    3: "every box is backed up and rebooted onto it, in order",
}
ACTS_ON = {1: "each repo's main, as it stands"}
# The words a start is refused with, and the wall's row shows: one home for both.
RUNNING = "part 1 is running"
NOT_BUILT = "not built yet"
LOCK_UNREAD = "the press's lock was not read: %s"
DIED = "it ended without a word — killed, or msa2 went down under it"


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


def status_path(state):
    """Part 1's status: prepare.py writes it there, and its readers read it there."""
    return os.path.join(state, "status.json")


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

def read_status(path):
    """The status as part 1 wrote it, or Unread. Its shape is checked as far as its readers
    read it: a file that is not a status must never be judged as one."""
    try:
        with open(path) as f:
            status = json.load(f)
    except (OSError, ValueError) as e:
        raise Unread("the press's status was not read: %s" % clip(e, 160))
    if not isinstance(status, dict) or status.get("schema") != STATUS_SCHEMA:
        raise Unread("the press's status is not a %s: %s" % (STATUS_SCHEMA, path))
    for key in ("newest", "finished", "prepared"):
        entry = status.get(key)
        if entry is None:
            continue
        if not (isinstance(entry, dict) and isinstance(entry.get("id"), str)
                and isinstance(entry.get("outcome"), str) and isinstance(entry.get("why"), list)):
            raise Unread("the press's status names no run under `%s` that its readers can read" % key)
    if status.get("newest") is None:
        raise Unread("the press's status names no run: none has started on this box")
    return status


# ---------------------------------------------------------------- the entry

def compose(state, mine=None, when=None):
    """The entry, from what is true now. `mine` is a run's own word about the lock it holds
    itself, which it cannot ask: "running" at its start, "ended" at its end. Every other
    writer leaves it out and the lock is asked."""
    if mine not in (None, "running", "ended"):
        raise ValueError("mine is %r, and it is None, 'running' or 'ended'" % (mine,))
    running = ask(state) if mine is None else mine == "running"
    try:
        status, unread = read_status(status_path(state)), None
    except Unread as e:
        status, unread = {}, str(e)

    run = None
    newest = status.get("newest")
    if newest is not None:
        run = {"part": 1, "id": newest["id"], "started": newest.get("started"),
               "ended": newest.get("ended"), "outcome": newest["outcome"],
               "why": [clip(line) for line in newest["why"]]}
        if run["outcome"] == "running" and running is False:
            # The record still says running and nothing holds the lock: the run is gone. The
            # next start writes `died` into its record; the wall is told now.
            run.update(outcome="died", why=[DIED])

    parts = [answer(part, running) for part in PARTS]
    # When part 1 last ran and how that ended: the run above once it has ended, a run that
    # died included; while one is in flight, the newest that ended before it.
    ended = run if run is not None and run["outcome"] != "running" else status.get("finished")
    for entry in parts:
        entry["last"] = None
    if ended is not None:
        parts[0]["last"] = {"at": ended.get("ended") or ended.get("started"),
                            "outcome": ended["outcome"]}

    prepared = status.get("prepared")
    return {
        "schema": SCHEMA,
        "written": stamp(when),
        "unread": unread,
        "stands": {
            "prepared": ({"run": prepared["id"], "at": prepared.get("ended")}
                         if prepared is not None else None),
            "staged": None,
            "live": None,
            "main": "open",
            "hold": None,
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
