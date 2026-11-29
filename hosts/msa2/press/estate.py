#!/usr/bin/env python3
"""press-estate — whether the estate is green: the press's one question of the estate as a
whole (ADR-0102, decision 5: «the estate green on Gatus»). Daniel, 2026-11-14: the press asks it
in one function every caller goes through, so that the day Gatus is replaced — [[monitoring-stack]]
— this file alone changes. Part 3 asks it twice: at a start, before any box is asked and before
anything stops (live.py, THE ESTATE FIRST; [[press-refuses-on-red]]), and once msa2 is back from
its own reboot (live.py, THE ESTATE TURNING GREEN). It is no program of its own, and nothing else
in the press knows that Gatus exists.

WHAT IT READS. Every row's newest result on the watch-tower's Gatus, one result a row —
`/api/v1/endpoints/statuses?page=1&pageSize=1`: Gatus pages a row's results, never its rows —
at the address the module hands over (hosts/msa2/press.nix, `gatusStatuses`). From msa2's host
that read answered 81 rows in 18.7 kB and 0.16 s (2026-11-24); it is the old press's read
(its `red_keys`), whose «a row with no result yet is no row» stands: a push row
exists only after its first push.

THREE ANSWERS (`green`), never two — a probe that could not look reports unread, never fine:
    green    every row's newest result went through, but those excused
    red      the rows whose newest result failed, by their keys, sorted
    unread   Gatus did not answer within ASK_S, answered with an error, answered what is no
             list of rows, or a list with no row that has a result — the asker has read
             nothing, and is told why
WHAT IS EXCUSED, for every caller alike. The reboot-debt row of a box the asker has still to
reboot — `reboot_<box>`, which that box's own deploy loop pushes red once a staged reboot is a day
old, and which only that box's reboot clears (control/watchpi/gatus/config.yaml, the group
`reboot`). Part 3 waits for green after msa2 and before nixci, wallbee and forgebee reboot, so an
update staged over a day with a kernel in it would otherwise end every run there (Daniel,
2026-11-24, D2 of [[pi-consolidation]] #56: «A as recommended»); at its start every box it
reboots is still to (D5 of #62, below). A row that is not there is no matter. Its key is Gatus's
`<group>_<name>`, and a box's name is the roster's — lower case, digits and dashes (prepare.py,
NAME_RE), which Gatus keeps as they are. And the press's own row, `services_press-prepare`
(PRESS_ROWS): it says where part 1 stands — its own words, «NOTHING is broken on the estate» —
and part 3 takes the update part 2 staged, never part 1's newest (Daniel, 2026-11-26, D5 of
[[pi-consolidation]] #62: «ok»). Every other row is waited on.

WHAT IT STANDS ON (Daniel, 2026-11-26, D3 of #62: «as recommended» — Gatus alone, where the old
press also asked NetBird and msa2's disk itself). A NetBird outage and a full disk on msa2 are rows
here like any other: NetBird's management reds `mesh_netbird-msa2`, `-nas` and `-kopia`, which ask
its API — on the host every client logs in to — every five minutes; a signal that cannot broker a
new connection reds `mesh_handshake-canary`, which the old press's read never saw (ADR-0072); and
msa2's root disk at 90 % or more reds `hosts_msa2` (hosts/msa2/health-publisher.nix). An outage
younger than one of those reads may still be green, and a disk at 85 to 89 %, where the old press
refused, is. A refusal that stands on rows goes blind where a row goes, so the flake's check
`press-estate-rows` fails the gate when Gatus's config no longer declares one of STANDS_ON.

THE LANDING BARS (`landing`, `bar`; Daniel, 2026-11-29, D1–D3 of [[pi-consolidation]] #65 —
[[press-landing-bar-unread]]; ADR-0065's amendments of 2026-09-03, 2026-09-28 and 2026-11-29). A
recipe may name a landing bar, `landingBar = "<row's key>"` (update-guide.md, the vendor recipes):
a row that must go through again after the landing that moved it, so that the new version proves
its work and not only that it is up. Part 3's station `green` asks for the bars of the update it
carries beside the estate, from the same one read (live.py, THE LANDING BARS), each with the
moment results count from — msa2's boot into the update, since nothing of the new version can
push before it booted. Each bar has three answers, never two:
    met        the row's newest result was stamped after that moment and went through
    failed     it was stamped after that moment and failed — the row's own red, in its own words:
               the new version fails the work, and the wait ends at once (ADR-0065, 2026-09-28)
    not yet    anything else, said why: no such row or no result on Gatus, its newest from before
               that moment, a time that is none Gatus writes, Gatus not read — and Gatus's own
               red. Gatus writes a red of its own into a push row that has gone quiet for longer
               than its heartbeat, stamped when it looks (HEARTBEAT_RED; read in its source,
               watchdog/external_endpoint.go, and in the binary of 5.36.0 on wallbee, 2026-11-29):
               that says the row's pusher was silent — as SilverBullet's look is while part 3 has
               its pod stopped, its heartbeat 16 minutes — and is no verdict on the new version, so
               it is waited past (D2). A Gatus that words it otherwise one day would make such a
               red count as the row's own: a hold by name, never a pass.
Gatus answers one newest result a row, so a bar is judged on that one: a push between two asks
that the next push replaces is not seen, and a row that went through once is met for good — the
caller keeps it so (live.py), and the row is waited on with every other row after that.
"""
import datetime
import json
import re
import urllib.error
import urllib.request

GREEN, RED, UNREAD = "green", "red", "unread"
# How long one read may take: the old press's own, for the same read.
ASK_S = 20
# Gatus's group for a box's reboot debt, and how it keys a row of it (`<group>_<name>`).
DEBT_GROUP = "reboot"
# The press's own rows, never waited on (WHAT IS EXCUSED): part 1's.
PRESS_ROWS = ("services_press-prepare",)
# The rows a NetBird outage and a full disk on msa2 are red on (WHAT IT STANDS ON), by key, with
# what each carries — the flake's check `press-estate-rows` holds Gatus's config to declaring them.
STANDS_ON = {
    "mesh_netbird-msa2": "NetBird's management, asked of msa2's peer",
    "mesh_netbird-nas": "NetBird's management, asked of nas's peer",
    "mesh_netbird-kopia": "NetBird's management, asked of kopia's peer",
    "mesh_handshake-canary": "NetBird's signal: a new connection brokered",
    "hosts_msa2": "msa2's root disk, red at 90 %",
}
# A landing bar's three answers (THE LANDING BARS).
MET, NOT_YET, FAILED = "met", "not yet", "failed"
# The red Gatus writes itself into a push row that missed its heartbeat, followed by the
# interval: `heartbeat: no update received within 16m0s` (THE LANDING BARS).
HEARTBEAT_RED = "heartbeat: no update received within"
# A result's time as Gatus writes it: RFC 3339, its fraction to the nanosecond.
STAMP_RE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)$")


def clip(text, n=200):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def excused(still_to_reboot):
    """The rows not waited on for these boxes, by key: each box's reboot debt, and the press's
    own rows."""
    return sorted(["%s_%s" % (DEBT_GROUP, name) for name in still_to_reboot] + list(PRESS_ROWS))


def judge(rows, still_to_reboot=()):
    """(verdict, red rows, why) from what Gatus answered — `green`'s judgment, apart from the
    read so that a caller with rows of its own is judged alike."""
    if not isinstance(rows, list):
        return UNREAD, [], "Gatus answered what is no list of rows: %s" % clip(repr(rows), 120)
    excuse = set(excused(still_to_reboot))
    seen, reds = 0, []
    for row in rows:
        if not isinstance(row, dict):
            return UNREAD, [], "Gatus answered a row that is none: %s" % clip(repr(row), 120)
        results = row.get("results") or []
        if not isinstance(results, list):
            return UNREAD, [], "Gatus answered a row whose results are none: %s" % clip(repr(row), 120)
        if not results:
            continue  # a push row before its first push: no row yet
        key = row.get("key") or row.get("name")
        newest = results[-1]  # oldest first
        if not (isinstance(key, str) and key and isinstance(newest, dict)
                and isinstance(newest.get("success"), bool)):
            return UNREAD, [], "Gatus answered a row it does not name or judge: %s" % clip(repr(row), 120)
        seen += 1
        if not newest["success"] and key not in excuse:
            reds.append(key)
    if not seen:
        return UNREAD, [], "Gatus answered no row that has a result"
    if reds:
        return RED, sorted(reds), None
    return GREEN, [], None


def stamp(text):
    """A result's time as Gatus writes it, in epoch seconds — or None where it is none. Read to
    the microsecond, which is finer than anything it is compared with."""
    m = STAMP_RE.match(text) if isinstance(text, str) else None
    if not m:
        return None
    zone = "+00:00" if m.group(3) == "Z" else m.group(3)
    try:
        return datetime.datetime.fromisoformat(m.group(1) + (m.group(2) or "")[:7] + zone).timestamp()
    except ValueError:
        return None


def when(seconds):
    """Epoch seconds as the press writes a moment."""
    return datetime.datetime.fromtimestamp(int(seconds), datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def bar(rows, key, since):
    """(answer, words, at) — one landing bar, the row `key`, judged from Gatus's rows with results
    counting from `since`, epoch seconds: the header's THE LANDING BARS, `at` the newest result's
    time where it has one."""
    newest = None
    for row in rows if isinstance(rows, list) else ():
        if isinstance(row, dict) and (row.get("key") or row.get("name")) == key:
            results = row.get("results")
            newest = results[-1] if isinstance(results, list) and results else None
            break
    if not isinstance(newest, dict):
        return NOT_YET, "no result on Gatus", None
    seconds = stamp(newest.get("timestamp"))
    if seconds is None:
        return NOT_YET, ("its newest result's time is none Gatus writes: %s"
                         % clip(repr(newest.get("timestamp")), 60)), None
    at = when(seconds)
    if seconds <= since:
        return NOT_YET, "its newest result is from %s, before msa2's boot" % at, at
    success, errors = newest.get("success"), newest.get("errors") or []
    if success is True:
        return MET, "green at %s" % at, at
    if success is not False or not isinstance(errors, list):
        return NOT_YET, "Gatus answered a result it does not judge: %s" % clip(repr(newest), 120), at
    if errors and all(isinstance(e, str) and e.startswith(HEARTBEAT_RED) for e in errors):
        return NOT_YET, ("Gatus's own red at %s, %s — the row's pusher was silent, no verdict on "
                         "the new version" % (at, clip(errors[0], 60))), at
    return FAILED, "red at %s: %s" % (at, clip("; ".join(str(e) for e in errors)
                                               or "the row gave no reason", 200)), at


def ask(url, timeout=ASK_S, opener=None):
    """(rows, why) — what Gatus answered at `url`, or None and why nothing was read."""
    opener = opener or urllib.request.urlopen
    try:
        with opener(urllib.request.Request(url, headers={"Accept": "application/json"}),
                    timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        return None, "Gatus answered HTTP %d" % e.code
    except (OSError, ValueError) as e:  # URLError, a timeout, a refused or dropped connection
        return None, "Gatus did not answer: %s" % clip(getattr(e, "reason", None) or e, 160)
    try:
        return json.loads(body.decode("utf-8")), None
    except (UnicodeDecodeError, ValueError) as e:
        return None, "Gatus answered what is no JSON: %s" % clip(e, 120)


def green(url, still_to_reboot=(), timeout=ASK_S, opener=None):
    """Is the estate green? (verdict, red rows, why) — the header's THREE ANSWERS, asked of the
    rows at `url`, with the reboot debt of `still_to_reboot` excused (WHAT IS EXCUSED)."""
    rows, why = ask(url, timeout, opener)
    if rows is None:
        return UNREAD, [], why
    return judge(rows, still_to_reboot)


def landing(url, still_to_reboot=(), bars=None, timeout=ASK_S, opener=None):
    """`green`'s answer with each landing bar's beside it, from one read: (verdict, red rows, why,
    {row: (answer, words, at)}) — `bars` maps each bar's row to the moment its results count from
    (THE LANDING BARS). Where nothing was read, every bar is not yet, and says so."""
    bars = bars or {}
    rows, why = ask(url, timeout, opener)
    verdict, reds, why = (UNREAD, [], why) if rows is None else judge(rows, still_to_reboot)
    if verdict == UNREAD:
        return verdict, reds, why, {key: (NOT_YET, "Gatus unread", None) for key in bars}
    return verdict, reds, why, {key: bar(rows, key, since) for key, since in bars.items()}
