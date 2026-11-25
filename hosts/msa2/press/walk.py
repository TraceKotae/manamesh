#!/usr/bin/env python3
"""press-walk — each part's stations, and the one way a walk moves (ADR-0102's amendment of
2026-11-15 on what the wall shows of a press, and ADR-0081's of that day).

A part of the press walks a row of stations, and the wall's band draws that row with no list
of its own. This file is the one home of the stations of all three parts — their order and
the words the wall says of each — and of the few functions that move a walk. A part makes
its walk here (`stations`), moves it here as it goes (`begin`, `count`, `end`, `fail`,
`skip`, `wait`, `stop`) and writes it into its own status, from where the press's entry on the hub's
feed carries it (feed.py). The hub's fixtures are made by the same functions
(app/hub/tools/preview.py), so the page is checked against walks a part can write and no
others. It reads nothing and writes nothing: no roster, no state folder, no clock.

A STATION is an act of the estate's job contract (ADR-0081) and what the band needs beside:
    id         its name in the walk, unique within a part
    name       the wall's word under the node: a box's own name, or the step's
    ph         the span it stands in — neighbours with one `ph` are one span on the band
    say        what the band's "next" line calls it
    st         wait · on · done · bad · skip
    since      the second it began, as a number, as every lane on the wall carries it
    took_s     how long it took, once it has ended
    k, n       a count, where the station counts something
    typical_s  its usual length, where one is known (`usual`)
    box        true where the station is a box
    down       true where it keeps the services off while it runs
    blind      true where it takes the hub with it, and so the wall's own feed
    wall       true where it takes the wall's own screen: the reboot of the box the wall's
               kiosk runs on, which the page on the wall cannot draw across
    watch      true where it takes the watch-tower, Gatus, and with it the spine's own read
    will       what it takes away while it runs, in words, for a station still ahead
    doing      what it is doing, while it runs
    did        what it did, beside how long it took, once it is done
    failed     why, once it is bad
A key that does not apply is left out, never written empty.

THE BOXES are handed in, in the press's order, as the roster has them (press/roster.nix):
this file spells none. A box is a dict with its `name`; `own_store` marks the box the press
itself runs on, whose reboot takes the services and the hub; `away` is what the reboot of any
other box takes away, in the wall's words; `wall` marks the box the wall's kiosk runs on and
`watch` the box Gatus runs on, whose reboots take the wall's own screen and the spine's read
(both wallbee's since 2026-11-12; [[press-boxes-after-msa2]]). A flag that is not `true` marks
nothing.

WHICH LISTS ARE REAL. Part 1's is what prepare.py walks. Part 2's is what stage.py walks:
`take` and `gates` since 2026-11-17, `merge` since 2026-11-18 and the boxes' stations
since 2026-11-21 — on a roster that lets a run go on past its gates, which msa2's own
does not yet (press/roster.nix, `through`). `take` is one station for all it does there:
reading the repos, putting the update onto today's `main` and building every box's system
once more, counted by the systems built. `gates` is one station for the four repos' merge
requests: the push, the opening and the wait for every gate, counted by the gates that
are green. `merge` is one station for the four merges and the closing of `main`, counted
by the repos merged. A `main` that moves under the gates, or before the first merge,
sends the run back to `take`, and the stations behind it wait again (`wait`). Then every
box is a station of its own, `stage-<box>`: all of them begin at the merge's end, since
each box stages by itself, and each ends when msa2 has read that it staged — or goes bad
with the few words for why, while a box the press never read to its end waits again. A
run ends at `gates`, at `merge` or with the last box, the stations after its ending
still waiting. Part 3's list is what the design sitting's stills drew (2026-11-15,
[[press-on-the-wall]]), here so that the band is built and checked against a list the
part will write, and its own to change as each station is built: a station added, dropped
or renamed here needs no change on the page. live.py walks `stop` since 2026-11-23
([[press-stops-the-services]]), `backup` since #54 ([[press-takes-its-snapshots]]), the
reboot of each box before the press's own since #55 ([[press-reboots-nas-and-kopia]]),
the press's own box's reboot and `green` since #56 ([[press-carries-on-after-msa2]]) — a run
that msa2's own reboot ends is carried on after its boot under the same name, its walk taken
up where it stood — and since #59 the reboots of the boxes after it and `open`
([[press-boxes-after-msa2]]): the whole list, as feed.py says (`LIVE_BUILT`).
"""
import statistics

WAIT, ON, DONE, BAD, SKIP = "wait", "on", "done", "bad", "skip"
STATES = (WAIT, ON, DONE, BAD, SKIP)
PARTS = (1, 2, 3)

# The span of part 3 in which the services are off: the band says when they are expected back.
SERVICES_OFF = "services off"
# A usual length is the median of at least this many earlier walks: fewer is not usual yet.
USUAL_LEAST = 3
_COUNT = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def _station(sid, name, ph, say, **more):
    act = {"id": sid, "name": name, "ph": ph, "say": say, "st": WAIT}
    act.update({key: value for key, value in more.items() if value})
    return act


def _names(boxes):
    names = [box["name"] for box in boxes]
    if len(set(names)) != len(names) or not all(isinstance(n, str) and n for n in names):
        raise ValueError("the boxes of a walk are named, each once: %r" % (names,))
    return names


def _part1(boxes):
    """Read the repos, decide what moves and write it into each repo's lock, build every
    box's system, read each box's own view."""
    return ([_station("repos", "repos", "read", "reading the repos"),
             _station("moves", "moves", "decide", "deciding what moves")]
            + [_station("build-" + name, name, "build every box", "building %s" % name, box=True)
               for name in _names(boxes)]
            + [_station("views", "views", "check", "reading what each box would fetch")])


def _part2(boxes):
    """Take the prepared update, wait for the gates, merge — then every box stages, side by
    side, each station beginning and ending by itself."""
    return ([_station("take", "take", "land", "taking the prepared update"),
             _station("gates", "gates", "land", "the gates"),
             _station("merge", "merge", "land", "the merge")]
            + [_station("stage-" + name, name, "every box stages", "%s staging" % name, box=True)
               for name in _names(boxes)])


def _part3(boxes):
    """Stop the services, take the snapshots, reboot every box in order. The services are off
    from the stop until the box they run on is back and the estate has turned green; that box
    is the press's own, so its reboot takes the hub and the wall's feed too."""
    names = _names(boxes)
    own = [i for i, box in enumerate(boxes) if box.get("own_store")]
    if len(own) != 1:
        raise ValueError("part 3's walk needs exactly one box that is the press's own "
                         "(`own_store`): the services come back with it — %d were marked" % len(own))
    later = len(boxes) - own[0] - 1
    rest = "the other %s" % _COUNT[later] if 1 < later < len(_COUNT) else "the rest"
    acts = [_station("stop", "stop", SERVICES_OFF, "stopping the services", down=True),
            _station("backup", "backup", SERVICES_OFF, "the snapshots", down=True)]
    for i, (name, box) in enumerate(zip(names, boxes)):
        takes = {"wall": box.get("wall") is True, "watch": box.get("watch") is True}
        if i < own[0]:
            acts.append(_station("reboot-" + name, name, SERVICES_OFF, "the %s reboot" % name,
                                 box=True, down=True, will=box.get("away"), **takes))
        elif i == own[0]:
            acts.append(_station("reboot-" + name, name, SERVICES_OFF, "the %s reboot" % name,
                                 box=True, down=True, blind=True, will="the hub goes blind"))
            acts.append(_station("green", "green", SERVICES_OFF, "the estate turning green",
                                 down=True, will="services back"))
        else:
            acts.append(_station("reboot-" + name, name, rest, "the %s reboot" % name,
                                 box=True, will=box.get("away"), **takes))
    acts.append(_station("open", "open", rest, "main opening", will="main opens"))
    return acts


_LISTS = {1: _part1, 2: _part2, 3: _part3}


def stations(part, boxes):
    """The walk of `part` for these boxes, every station waiting."""
    if part not in _LISTS:
        raise ValueError("the press has no part %r: its parts are %s"
                         % (part, ", ".join(str(p) for p in PARTS)))
    return _LISTS[part](list(boxes))


# ---------------------------------------------------------------- moving a walk

def _moved(acts, sid):
    """A copy of the walk and its station `sid`. A station the walk does not have is an error,
    never a move that changes nothing: the wall would go on showing where the run stood."""
    walk = [dict(act) for act in acts]
    for act in walk:
        if act["id"] == sid:
            return walk, act
    raise KeyError("the walk has no station %r: it has %s"
                   % (sid, ", ".join(act["id"] for act in walk)))


def _counted(act, k, n):
    if n is not None:
        act["n"] = n
    if k is not None:
        act["k"] = k


def _ended(act, now):
    if isinstance(act.get("since"), int):
        act["took_s"] = max(0, int(now) - act["since"])
    act.pop("doing", None)


def begin(acts, sid, now, doing=None, n=None):
    """The walk with this station begun at the second `now`: several may run side by side.
    `n` where it counts something, `doing` what the wall says it is doing."""
    walk, act = _moved(acts, sid)
    act.update(st=ON, since=int(now))
    for key in ("took_s", "did", "failed"):
        act.pop(key, None)
    _counted(act, 0 if n is not None else None, n)
    if doing:
        act["doing"] = doing
    return walk


def count(acts, sid, k, n=None, doing=None):
    """The walk with this station's count moved to `k`, of `n` when that changed too."""
    walk, act = _moved(acts, sid)
    _counted(act, k, n)
    if doing:
        act["doing"] = doing
    return walk


def end(acts, sid, now, did=None):
    """The walk with this station done, and how long it took. `did` is what it did, in a few
    words, where the time alone does not say it."""
    walk, act = _moved(acts, sid)
    act["st"] = DONE
    _ended(act, now)
    if did:
        act["did"] = did
    return walk


def fail(acts, sid, now, failed):
    """The walk with this station gone bad, and why. The stations after it are left as they
    are: a part that goes on walks them, and one that stops leaves them waiting."""
    walk, act = _moved(acts, sid)
    act.update(st=BAD, failed=str(failed))
    _ended(act, now)
    return walk


def skip(acts, sid):
    """The walk with this station passed without working."""
    walk, act = _moved(acts, sid)
    act["st"] = SKIP
    for key in ("since", "took_s", "doing", "did", "failed", "k", "n"):
        act.pop(key, None)
    return walk


def wait(acts, sid):
    """The walk with this station waiting again, as it was before the run reached it: a run
    that goes back to an earlier station leaves no later one saying it is at work, or done."""
    walk, act = _moved(acts, sid)
    act["st"] = WAIT
    for key in ("since", "took_s", "doing", "did", "failed", "k", "n"):
        act.pop(key, None)
    return walk


def stop(acts, now, failed):
    """The walk of a run that ended where it stood — stopped, crashed, or gone without a
    word: every station still running is bad, with that reason."""
    walk = [dict(act) for act in acts]
    for act in walk:
        if act["st"] == ON:
            act.update(st=BAD, failed=str(failed))
            _ended(act, now)
    return walk


def point(acts):
    """The station a run stands at: the first that is running; with none running, the first
    that went bad; with none of those, the last it has left behind. None before the first."""
    for state in (ON, BAD):
        for act in acts:
            if act["st"] == state:
                return act["id"]
    walked = [act["id"] for act in acts if act["st"] in (DONE, SKIP)]
    return walked[-1] if walked else None


def usual(acts, earlier, least=USUAL_LEAST):
    """The walk with each station's usual length: the median of what that station took in the
    `earlier` walks in which it ended well, where at least `least` of them have it. A station
    with fewer keeps no usual length — the wall then says nothing of when, which is true."""
    took = {}
    for walk in earlier:
        for act in walk or ():
            if (isinstance(act, dict) and act.get("st") == DONE
                    and isinstance(act.get("took_s"), int) and not isinstance(act["took_s"], bool)):
                took.setdefault(act.get("id"), []).append(act["took_s"])
    walk = [dict(act) for act in acts]
    for act in walk:
        samples = took.get(act["id"], [])
        if len(samples) >= least:
            act["typical_s"] = int(round(statistics.median(samples)))
        else:
            act.pop("typical_s", None)
    return walk
