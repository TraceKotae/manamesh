#!/usr/bin/env python3
"""press-report — the reporter of part 1's Gatus row (ADR-0102): it reads where part 1 stands
and pushes one verdict — and at every pass it writes the press's entry on the hub's feed anew.

    press-report --config FILE

FILE is rendered by the NixOS module (hosts/msa2/press.nix): the press's state folder, where
part 1 writes its status, the schedule part 1's timer runs on, the grace, Gatus's address for
the row and the token it takes a push with.

A REPORTER, NOT A PROBE (hosts/msa2/nixcache-reporter.nix's mold): it reads one file, asks
systemd one question about a calendar and costs nothing. It is a unit of its own, so that it
can speak while a run is in flight, and it runs after every run and every thirty minutes.

THE ENTRY ON THE HUB'S FEED (feed.py, beside this file) is written by a run when it starts
and when it ends. A run that was killed writes no ending, and its entry would go on saying
"part 1 is running" until the next start. This program runs after every ending of the run's
unit, however it ended, so it writes the entry again from what is true then; and since it is
the one writer that always comes round, an entry it could not write is a fault of the row.

WHAT IT SAYS. The row is green when the newest run that has ended is `prepared` and no run is
overdue. It is red, and the error says which, when
  * the newest run did not end prepared — not prepared, crashed, stopped, died, or a record
    that could not be read — with that run's own `why`;
  * a run ended without a word: the status still says `running` and the process it names is
    gone (prepare.py, `alive`);
  * a run is overdue: the schedule's first time after the newest run has passed by more than
    the grace, and no run has started since;
  * the status or the schedule could not be read. A reporter that could not look says so; it
    never says fine;
  * the press's entry on the hub's feed could not be written: the wall's menu would go on
    showing an older picture, and nothing else would say so.
While a run is in flight the row keeps what the newest ended run left, and is not overdue.
Before any run has ended it pushes nothing.

WHY THE LATENESS IS NOT A NUMBER (Daniel, 2026-11-15: the cadence is not fixed, and is easily
changed). The timer runs on one line, the press's roster's schedule, in systemd's calendar
words. This program is handed the same line and asks systemd itself for that schedule's first
time after the newest run — `systemd-analyze calendar --base-time=… --iterations=1`. A
schedule that is changed from daily to weekly therefore moves the timer and this row
together, and nothing else is edited. "After the newest run" is after its END: a run that was
in flight when the schedule's time came was that time's run.

THE SCHEDULE IS IN UTC, and a schedule that does not end in ` UTC` is refused — here, and at
the build by the module. Without a zone systemd reads a calendar in the box's own, and msa2's
is Europe/Berlin: its timer would then run an hour apart from what this program, which asks
in UTC, takes it for. With another zone's name the answer depends on whether the asking
process finds that zone's file, and one that does not reads the time as UTC and ends well
(read 2026-11-15 in a shell with no TZDIR: 07:45 Europe/Berlin answered as 07:45 UTC). The
estate's hours — the hosts' quiet hours, the backups, Gatus's mute — are UTC, so the line that
is placed among them is too.

HOW IT ENDS. Exit 0 whatever it found and whether or not Gatus took the push: a failed
reporter would be counted among msa2's failed units, an alarm about the alarm, and a push
that does not arrive is what the row's own heartbeat is for. A config this program does not
understand is refused, exit 2, before anything is read.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import traceback
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed  # noqa: E402 — the press's entry on the hub's feed, and the status's one reader
import prepare  # noqa: E402 — part 1's own program: `alive`, and the sentence's clip

SCHEMA = "press-report/v2"
TAG = "[press-report]"
USAGE = "usage: press-report --config FILE"
CONFIG_KEYS = {"schema", "state_dir", "schedule", "grace_s", "push_url", "token_file"}
UTC = datetime.timezone.utc
STAMP = "%Y-%m-%dT%H:%M:%SZ"
# What systemd-analyze prints for a calendar, asked in UTC: one "Next elapse" line.
NEXT_ELAPSE = re.compile(r"^\s*Next elapse: \w{3} (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC\s*$", re.M)
# What the row's error may carry: sized for the sentence on the wall and in the page. Of that,
# what a run's own reason keeps at the least when another fault stands beside it.
ERROR_MAX = 300
WORDS_MIN = 80
PUSH_TIMEOUT_S = 10


class Refusal(Exception):
    """A config this program does not understand: exit 2, nothing read."""


class Unread(Exception):
    """Something this reporter had to read and could not; the message is what the row says."""


def say(msg):
    print("%s %s" % (TAG, msg), flush=True)


def moment(text):
    """A record's time, or Unread: a status whose times cannot be read is not a status."""
    try:
        return datetime.datetime.strptime(text, STAMP).replace(tzinfo=UTC)
    except (TypeError, ValueError):
        raise Unread("the status names a time this reporter cannot read: %r" % (text,))


def stamp(when):
    return when.strftime(STAMP)


# ---------------------------------------------------------------- what it is handed

def load_config(argv):
    if len(argv) != 2 or argv[0] != "--config":
        raise Refusal("it takes --config FILE and nothing else, not: %s"
                      % (" ".join(argv) or "(no argument)"))
    try:
        with open(argv[1]) as f:
            config = json.load(f)
    except (OSError, ValueError) as e:
        raise Refusal("the config %s was not read: %s" % (argv[1], e))
    if not isinstance(config, dict) or config.get("schema") != SCHEMA:
        raise Refusal("the config %s is not a %s" % (argv[1], SCHEMA))
    if set(config) != CONFIG_KEYS:
        raise Refusal("the config's keys are not the ones this program reads: %s"
                      % ", ".join(sorted(set(config) ^ CONFIG_KEYS)))
    for key in ("state_dir", "token_file"):
        if not (isinstance(config[key], str) and os.path.isabs(config[key])):
            raise Refusal("%s is not an absolute path" % key)
    if not (isinstance(config["schedule"], str) and config["schedule"].strip()):
        raise Refusal("schedule names no calendar")
    if not config["schedule"].endswith(" UTC"):
        # See THE SCHEDULE IS IN UTC, above: any other reading is the box's, not the schedule's.
        raise Refusal("schedule does not end in UTC: %r" % config["schedule"])
    grace = config["grace_s"]
    if not isinstance(grace, int) or isinstance(grace, bool) or grace < 0:
        raise Refusal("grace_s is not a whole number of seconds")
    if not (isinstance(config["push_url"], str)
            and re.match(r"^https?://[A-Za-z0-9._:/_-]+$", config["push_url"])):
        raise Refusal("push_url is no address this program can push to")
    return config


def read_status(state):
    """The status as part 1 wrote it, or Unread — through the one reader the feed's entry
    reads it with (feed.py), so the row and the wall cannot come to read it differently."""
    try:
        return feed.read_status(feed.status_path(state))
    except feed.Unread as e:
        raise Unread(str(e))


# ---------------------------------------------------------------- the schedule

def next_due(schedule, after):
    """The schedule's first time after `after`, as systemd itself reads the schedule — the
    program the timer runs on. Asked in UTC, so its answer is one line this program reads."""
    cmd = ["systemd-analyze", "calendar", "--iterations=1",
           "--base-time=%s" % after.strftime("%Y-%m-%d %H:%M:%S UTC"), schedule]
    env = dict(os.environ, TZ="UTC", LC_ALL="C")
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           errors="replace", env=env, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unread("the schedule was not read — systemd-analyze did not run: %s"
                     % prepare.clip(e, 120))
    found = NEXT_ELAPSE.search(p.stdout)
    if p.returncode != 0 or not found:
        said = prepare.clip(p.stderr.strip() or p.stdout.strip() or "nothing", 160)
        raise Unread("the schedule %r was not read — systemd-analyze exited %d and said: %s"
                     % (schedule, p.returncode, said))
    return datetime.datetime.strptime(found.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)


# ---------------------------------------------------------------- the verdict

def words(entry):
    """A run that did not end prepared, in one sentence: its name, how it ended and why."""
    why = "; ".join(str(line) for line in entry["why"]) or "it says no more"
    return "run %s %s: %s" % (entry["id"], entry["outcome"], why)


def sentence(faults):
    """The row's error from its faults, each (text, whether its words are someone else's).
    Every fault is named, whatever its neighbour's length: a run's own reason and systemd's
    own words are cut to the room the others leave — never below WORDS_MIN — where one clip
    over the whole line let a long reason push a second fault out of it (read on the live row,
    2026-11-15: a run not prepared AND overdue said only the first)."""
    joint = " — and "
    theirs = sum(1 for _text, elastic in faults if elastic)
    fixed = sum(len(text) for text, elastic in faults if not elastic) + len(joint) * (len(faults) - 1)
    room = max(WORDS_MIN, (ERROR_MAX - fixed) // theirs) if theirs else 0
    return prepare.clip(joint.join(prepare.clip(text, room) if elastic else text
                                   for text, elastic in faults), ERROR_MAX)


def judge(status, when, schedule, grace_s, is_alive=prepare.alive, due_of=next_due, also=()):
    """(success, error) for the row, or None when there is nothing to say yet. `is_alive` and
    `due_of` are the two questions it asks of the box; the suite hands it stand-ins. `also`
    is what this pass met beside the status — an entry it could not write — said with the
    rest and never in its place."""
    newest = status["newest"]
    flying = newest["outcome"] == "running" and is_alive(status.get("process"))
    faults = []
    if newest["outcome"] == "running" and not flying:
        faults.append(("run %s ended without a word — killed, or msa2 went down under it; its "
                       "record still says running" % newest["id"], False))
        judged = None
    elif flying:
        judged = status.get("finished")
        if judged is None:
            return (False, sentence(list(also))) if also else None
    else:
        judged = newest
    if judged is not None and judged["outcome"] != "prepared":
        faults.append((words(judged), True))
    if not flying:
        # A run that was in flight when the schedule's time came was that time's run: the
        # next one is due after its END. A run with no end — one that died, a record that
        # could not be read — counts from its start.
        after = moment(newest.get("ended") or newest.get("started"))
        try:
            due = due_of(schedule, after)
        except Unread as e:
            # Said beside what the run left, never in its place: a schedule this reporter
            # cannot read does not make a run that failed any less failed.
            faults.append((str(e), True))
        else:
            if (when - due).total_seconds() > grace_s:
                faults.append(("no run started at its time — one was due %s by the schedule %r, "
                               "and the newest, %s, is of %s"
                               % (stamp(due), schedule, newest["id"], stamp(after)), False))
    faults.extend(also)
    return (not faults, sentence(faults) if faults else "")


# ---------------------------------------------------------------- the push

def push(config, success, error):
    """One POST to the row. Returns what went wrong, or None."""
    try:
        with open(config["token_file"]) as f:
            token = f.read().strip()
    except OSError as e:
        return "the push token was not read: %s" % prepare.clip(e, 160)
    if not token:
        return "the push token's file is empty"
    query = urllib.parse.urlencode({"success": "true" if success else "false", "error": error})
    request = urllib.request.Request("%s?%s" % (config["push_url"], query), data=b"", method="POST",
                                     headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(request, timeout=PUSH_TIMEOUT_S) as answer:
            if answer.status != 200:
                return "Gatus answered %d" % answer.status
    except urllib.error.HTTPError as e:
        return "Gatus answered %d" % e.code
    except (urllib.error.URLError, OSError, ValueError) as e:
        return "Gatus was not reached: %s" % prepare.clip(e, 160)
    return None


def write_entry(state):
    """The press's entry on the hub's feed, written anew from what is true now. Returns the
    faults it left for the row: none, or the one sentence that says it was not written."""
    try:
        feed.write(state)
    except Exception as e:  # noqa: BLE001 — whatever it was, the row says the wall is behind
        return [("the press's entry on the hub's feed was not written, so the wall's menu shows "
                 "an older picture — %s: %s" % (type(e).__name__, e), True)]
    return []


def report(config, when=None):
    when = when or datetime.datetime.now(UTC).replace(microsecond=0)
    # First, so that what it leaves is in this pass's verdict.
    also = write_entry(config["state_dir"])
    try:
        verdict = judge(read_status(config["state_dir"]), when, config["schedule"],
                        config["grace_s"], also=also)
    except Unread as e:
        verdict = (False, sentence([(str(e), True)] + also))
    except Exception as e:  # noqa: BLE001 — a reporter that broke says so on its own row
        traceback.print_exc()
        verdict = (False, sentence([("the reporter met something it has no name for — %s: %s"
                                     % (type(e).__name__, e), True)] + also))
    if verdict is None:
        say("nothing pushed: the first run is in flight and none has ended yet")
        return
    success, error = verdict
    failed = push(config, success, error)
    say("%s%s — %s" % ("green" if success else "RED", ": " + error if error else "",
                       "not pushed: " + failed if failed else "pushed"))


def main(argv):
    try:
        config = load_config(argv)
    except Refusal as e:
        print("%s refused: %s — nothing read\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    report(config)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
