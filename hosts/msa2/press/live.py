#!/usr/bin/env python3
"""press-live — the press's part 3, as far as it is built (ADR-0102, and its amendments of
2026-11-22 and 2026-11-23). Part 3 takes a staged update live: msa2's services stop, the
snapshots are taken and every box reboots in the roster's order, each read back on what it
staged, and `main` opens. It is built along its walk, a session a station ([[pi-consolidation]]
#53 to #59), and this program walks as far as it is built: the stop since #53, the snapshots
since #54.

    press-live --roster FILE                a run (its unit's ExecStart)
    press-live --roster FILE --start-back   its unit's stop step (ExecStopPost): start again
                                            what the newest run's stop stopped

HOW FAR A RUN WALKS. The stations are walk.py's, its list of part 3; a run walks them from the
first up to the one feed.py says the part is built as far as (`LIVE_BUILT`), and every station
after it waits. No knob says where a run stops (Daniel, 2026-11-23, D2 of #53): a run walks all
that is built, so each build session's proof is the first run after its landing, ending at the
session's own station. A start that would walk a station this file has no code for is refused
(`STATIONS`, `walked`). Built: `stop`, `backup`.

THE START. Under the press's one lock, then part 3's check (feed.py, PART 3'S CHECK): a part
that runs, a hold, or `main` closed with nothing staged refuse it in those words, with no
record written and the unit clean. Nothing else does: a start by hand may walk with no update
staged — each box then rebooted onto what it runs (Daniel, 2026-11-22, D2 of #52) — and a start
near the hosts' quiet hours is not refused (Daniel, 2026-11-23, D6 of #53: they go for the
whole estate once the press is built). The wall starts part 3 only on a staged update and only
once the part is built whole (feed.py, PART 3'S ANSWER). A run starts only inside its own unit
(`PRESS_LIVE_UNIT`): the unit's stop step is what starts the services again, and a run started
anywhere else would leave them down.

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

THE START-BACK. A run that ends before msa2's own reboot — every run, while the part is built as
far as its snapshots — leaves the services to the unit's stop step, not to a line at the
program's end: ExecStopPost runs however the unit ends, a run that was stopped, crashed or killed
included (Daniel, 2026-11-23, D3 of #53). It starts exactly the units the receipt says the stop
set out to stop — the runbook's `systemctl start` on whatever was up — so a game pod or a Foundry
world that was down before stays down; it waits first for a stop that is still going, then for
every snapshot job that still runs or waits to — one a run left in its snapshots, or the
night's own — so that no snapshot reads a service while it starts (Daniel, 2026-11-23, D4 of
#54), up to the snapshots' bound; and it reads each unit back. What it did goes into the run's
record and sentence. It exits 1, which fails the unit and so reds hosts_msa2, when a unit did
not come back, the receipt could not be read, the run's record could not be, or a snapshot
still ran at the bound or could not be asked about — then it starts nothing, and says that a
hand starts what the stop stopped once they have ended: it never guesses. It starts nothing
for a run that never reached its stop, one whose services it started already, one still in
flight, or while the box goes down. A run whose record still says `running` — killed, with no
word of its own — is recorded `died` there, with how its unit ended.

THE RECORD. runs-3/<run>/record.json, a press-live/v1, and status-3.json in part 1's shape,
which the press's entry on the hub's feed carries to the wall (feed.py). Kept seven days, as
the other parts' runs are.

HOW A RUN ENDS (`outcome`). `not live`: it walked every station that is built and ended there —
or the backup box did not answer, or a station went bad — and the unit is clean: a part that
declines to go on is no fault of its unit, and the record and the wall say why, as for part 2's
gated runs. `stopped`, `crashed`: told to stop, or met what
it has no name for; the unit fails, and hosts_msa2 pages. `died`: it ended without a word —
written by its unit's stop step, or by the next start. `live`, the part's product, once the part
is built whole.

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
kopia-mesh. One that is missing or malformed is a refusal: exit 2, nothing touched.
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
import feed  # noqa: E402 — the press's lock, part 3's check, and the entry on the hub's feed
import prepare  # noqa: E402 — what the parts do alike: the record, a stop, the prune
import walk  # noqa: E402 — each part's stations, and the one way a walk moves

PART = 3
SCHEMA = "press-live/v1"
TAG = "[press-live]"
USAGE = "usage: press-live --roster FILE [--start-back]"
STOP = "stop"
BACKUP = "backup"
# The stations this file has code for, by their names in walk.py's list of part 3.
STATIONS = (STOP, BACKUP)
# How a run ends that walked all that is built, or met a bad station — and the part's product.
NOT_LIVE = "not live"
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
SECONDS_RE = re.compile(r"^[1-9][0-9]*$")
SPACING_RE = re.compile(r"^[0-9]+(\.[0-9]+)?$")
JOB_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# What the receipt names, and the few words the band says of it.
PROBLEMS = (("survivors", "left running"), ("failed", "failed"), ("unread", "not read"),
            ("keep_up_down", "kept up and went down"))

# What the shared functions say is said under this program's name.
prepare.TAG = TAG
clip, say, now, iso = prepare.clip, prepare.say, prepare.now, prepare.iso


class Refusal(Exception):
    """Arguments, or a hand-over by the module, this program does not understand: exit 2."""


def parse_args(argv):
    """(the roster's file, whether this is the unit's stop step)."""
    if len(argv) in (2, 3) and argv[0] == "--roster" and argv[2:] in ([], ["--start-back"]):
        return argv[1], len(argv) == 3
    raise Refusal("it takes --roster FILE, then nothing or --start-back, not: %s"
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
                "PRESS_BACKUP_ASK_S"):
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
    return {"unit": unit, "progress": progress, "keep_up": keep, "mine": mine,
            "stop_s": bounds["PRESS_STOP_BOUND_S"], "start_s": bounds["PRESS_START_BOUND_S"],
            "first": first, "rest": rest, "left": left, "job_unit": fmt,
            "stamps": env["PRESS_BACKUP_STAMPS"], "kopia": env["PRESS_KOPIA"],
            "spacing_s": float(env["PRESS_BACKUP_SPACING_S"]),
            "bound_s": bounds["PRESS_BACKUP_BOUND_S"], "ask_s": bounds["PRESS_BACKUP_ASK_S"]}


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


def walked(acts, built):
    """The stations a run walks: walk.py's list of part 3, from its first up to `built` — all
    of it where `built` is None — or ValueError, where this file has no code for one of them
    or `built` is no station of the list (the header, HOW FAR A RUN WALKS)."""
    ids = [act["id"] for act in acts]
    if built is not None and built not in ids:
        raise ValueError("feed.py says part 3 is built as far as %r, which its walk does not "
                         "have: %s" % (built, ", ".join(ids)))
    upto = ids if built is None else ids[:ids.index(built) + 1]
    missing = [sid for sid in upto if sid not in STATIONS]
    if missing:
        raise ValueError("part 3 would walk %s, and this program has no code for %s"
                         % (", ".join(upto), ", ".join(missing)))
    return upto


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
    there (CLAUDE.md: a guessed name reads as a clean run)."""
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


# ---------------------------------------------------------------- a run

def run(roster, state, lock_fd, stands, conf, upto):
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
        "stop": {"unit": conf["unit"], "began": None, "ended": None, "took_s": None,
                 "exit": None, "said": None, "receipt": None, "keep_up": None, "ok": None,
                 "reason": None},
        # The backup box's answer, asked before the stop, and the snapshots (`take_snapshots`).
        "backup": {"box": None, "began": None, "ended": None, "took_s": None,
                   "spacing_s": conf["spacing_s"], "bound_s": conf["bound_s"],
                   "left": list(conf["left"]), "jobs": None, "after": None, "ok": None,
                   "reason": None},
        # What the unit's stop step started again, once it has (`start_back`).
        "start_back": None,
        "detail": ("the update run %s prepared, staged on every box" % update["run"] if update
                   else "nothing staged — a run by hand, each box on what it runs"),
        "walk": walk.usual(walk.stations(PART, roster["boxes"]), earlier_walks(runs_dir)),
    }
    child = {"proc": None}
    code = 0

    def moved(acts):
        told(state, run_dir, rec, acts)

    try:
        prepare.write_record(run_dir, rec)
        write_status(state, prepare.process_of(os.getpid()))
        tell_feed(state, "running")
        say("run %s: started — %s; it walks %s, kept in %s"
            % (run_id, rec["detail"], ", ".join(upto), run_dir))
        snapshots = BACKUP in upto
        # The backup box first, where the snapshots are walked: with no answer nothing stops.
        silent = ask_box(rec, conf, moved) if snapshots else []
        stop_why = [] if silent else stop_services(rec, conf, moved, child)
        snap_why = (take_snapshots(rec, conf, moved, child)
                    if snapshots and not (silent or stop_why) else [])
        rec["outcome"] = NOT_LIVE
        if silent:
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
        else:
            rec["why"] = ["part 3 is built as far as its %s, and a run ends there: its unit's "
                          "stop step starts the services again" % upto[-1]]
            rec["detail"] += (" — the services stopped: %s%s; part 3 is built as far as its %s, "
                              "and its unit's stop step starts them again"
                              % (stopped_sentence(rec["stop"]["receipt"], conf["keep_up"]),
                                 "; the snapshots: %s" % snapshots_sentence(rec["backup"], conf["left"])
                                 if snapshots else "", upto[-1]))
    except prepare.Stopped as e:
        prepare.end_child(child)
        end_clients(child)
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
        return 1
    if code == 0:
        try:
            prepare.prune(state, roster["keep_days"], run_id, started,
                          runs=os.path.basename(runs_dir), refs=None, product=LIVE)
        except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
            traceback.print_exc()
            say("the old runs were not all deleted: %s" % clip("%s: %s" % (type(e).__name__, e)))
            return 1
    return code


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


def start_back(state, conf, environ=None):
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
        running, holder = feed.held(state)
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
            "snapshots_running": [], "asked": len(targets),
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
        roster_path, back = parse_args(argv)
        roster = prepare.load_roster(roster_path)
        conf = handed()
    except (Refusal, prepare.Refusal) as e:
        print("%s refused: %s — nothing touched\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    state = roster["state_dir"]
    os.makedirs(state, exist_ok=True)
    if back:
        # The stop step reads nothing it does not need: not the walk, not the roster's boxes.
        return start_back(state, conf)
    try:
        upto = walked(walk.stations(PART, roster["boxes"]), feed.LIVE_BUILT)
    except ValueError as e:
        print("%s refused: %s — nothing touched\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    if conf["mine"] and own_unit() != conf["mine"]:
        print("%s refused: a run starts only inside its own unit, %s, whose stop step starts the "
              "services again — this process runs in %s; nothing touched"
              % (TAG, conf["mine"], own_unit() or "a unit it could not read"), file=sys.stderr)
        return 2
    # The press's one lock (feed.py): the kernel's, gone with this process however it ends.
    lock_fd, holder = feed.claim(state)
    if lock_fd is None:
        say("refused: %s (%s) — this start did nothing"
            % (feed.running_words(feed.part_of(holder)), holder or "it has not said which"))
        return 0
    why, stands = feed.live_check(state)
    if why is not None:
        say("refused: %s — this start did nothing" % why)
        return 0
    try:
        return run(roster, state, lock_fd, stands, conf, upto)
    finally:
        # Last, and however the run ended: the entry says again what would start. A run that
        # was killed never gets here; its unit's stop step writes the entry in its place.
        tell_feed(state, "ended")


if __name__ == "__main__":
    # The stop's handler, its alarm and Python's hook are part 1's (prepare.py, A STOP REACHES
    # THE RUN WHEREVER IT LANDS): one way for every part to hear a stop.
    prepare.listen_for_stops()
    sys.exit(main(sys.argv[1:]))
