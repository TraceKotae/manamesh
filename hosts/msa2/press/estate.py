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
(update-press.py, `red_keys`), whose «a row with no result yet is no row» stands: a push row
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
"""
import json
import urllib.error
import urllib.request

GREEN, RED, UNREAD = "green", "red", "unread"
# How long one read may take: the old press's own, for the same read (update-press.py).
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


def green(url, still_to_reboot=(), timeout=ASK_S, opener=None):
    """Is the estate green? (verdict, red rows, why) — the header's THREE ANSWERS, asked of the
    rows at `url`, with the reboot debt of `still_to_reboot` excused (WHAT IS EXCUSED)."""
    opener = opener or urllib.request.urlopen
    try:
        with opener(urllib.request.Request(url, headers={"Accept": "application/json"}),
                    timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        return UNREAD, [], "Gatus answered HTTP %d" % e.code
    except (OSError, ValueError) as e:  # URLError, a timeout, a refused or dropped connection
        return UNREAD, [], "Gatus did not answer: %s" % clip(getattr(e, "reason", None) or e, 160)
    try:
        rows = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        return UNREAD, [], "Gatus answered what is no JSON: %s" % clip(e, 120)
    return judge(rows, still_to_reboot)
