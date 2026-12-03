#!/usr/bin/env python3
"""board-stats — manamesh's own task board, as JSON for the hub's board page.

The source is a LOCAL CHECKOUT: every host keeps /var/lib/manamesh/repo tracking
`deploy` (modules/deploy-pull.nix), so this collector needs no network, no
credential and no forge. What the wall shows is therefore the board the estate is
RUNNING — which lags `main` by the fast-forward gap, and saying so is the srcline's
whole job.

⭐ Why a second parser at all. tools/tasks.sh is the board's one tool and rung 2 of
the ladder said to reuse it — but this page ships every task file's BODY (398 KB of
arbitrary markdown, measured 2026-09-06), and JSON-escaping that in POSIX awk is a
trap, not reuse: tasks.sh is 789 lines the merge gate depends on (`tasks-lint` is a
needs-gate for `advance-deploy`), so a JSON emitter bolted into it risks the gate for
no gain. The estate's answer whenever a rule would need a list of exceptions is
machinery, so this file also renders the board as TEXT (`--board`) and a flake check
diffs that against `tools/tasks.sh list`. Two implementations, one machine keeping
them in step; a drift is a red gate, never a wall that quietly disagrees with the
tool. Everything below the payload section exists to serve that check — if you change
board rendering here, you are changing a copy, and the gate will tell you.

⭐⭐ "Could not look" is not "nothing there". If the checkout cannot be read this
re-emits the LAST GOOD payload with source.error set and collected_at UNTOUCHED, so
the page's own staleness marker fires instead of the board silently emptying. The
never-read case is collected_at = null, which the page renders as `unread` — a state
the wall names rather than draws as an empty queue.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime, timezone

# v2 (2026-11-25): every row says what it waits on (`waits`), and the counts say how many
# tasks can start and how many wait (`ready`, `waiting`) in place of `blocked`.
# v3 (2026-11-25): `history` — the tasks open at the end of each day and the tasks finished
# that day, for the board page's plan view.
# v4 (2026-11-25): `plan` — every planned session in order, what can start now and what waits on
# what, for the plan view; the board's arcs take each goal's place from it too.
# v5 (2026-11-26): a wait can be a date — `until` on every wait, a task's or a goal's
# `blocked-until` while the run's UTC day has not reached it; from that day on, no wait at all.
# v6 (2026-11-30): `plan.unplanned` is a row for every goal no session is planned for — what it
# waits on, whether every session it had has settled, the tasks it holds and its priority, in the
# order the page draws them — where v5 named them only ([[board-goals-without-sessions]]).
SCHEMA = "board/v6"
# board-closed/v2 (2026-12-03): the chronicle carries no `collected_at`. v1 held the read's own
# time, so no two reads wrote the same text, `write_json`'s comparison never matched, and msa2
# rewrote the whole chronicle, 9 MB, at every read ([[board-chronicle-rewritten-every-run]]).
# When the board was read is latest.json's to say; nothing read it here.
SCHEMA_CLOSED = "board-closed/v2"

# ── the file format (docs/tasks/README.md is the law) ────────────────────────────
# Parsing mirrors tools/tasks.sh's awk exactly, including its edge cases, because the
# agreement check compares rendered boards byte for byte.

WIKILINK = re.compile(r"\[\[([^]]*)\]\]")
SESSION_KEY = re.compile(r"^[a-z]+: ")


class SourceUnreadable(Exception):
    """The checkout could not be read — never an empty board (see the module note)."""


def split_front_matter(text):
    """(frontmatter lines, body) — the body being everything after the 2nd `---`.

    tasks.sh's awk requires line 1 to be exactly `---` for `fm`, and counts the first
    two `---` lines for `section`/`sessions_of`. A file without frontmatter therefore
    has no readable fields and no sections at all; matching that is deliberate.
    """
    lines = text.split("\n")
    if not lines or lines[0] != "---":
        return [], text
    for i in range(1, len(lines)):
        if lines[i] == "---":
            return lines[1:i], "\n".join(lines[i + 1:])
    return lines[1:], ""


def fm_value(fm_lines, key):
    """First value of KEY, quotes stripped — tasks.sh's fm()."""
    for line in fm_lines:
        i = line.find(":")
        if i < 0:
            continue
        if line[:i].strip(" \t") != key:
            continue
        v = line[i + 1:].strip(" \t")
        # awk: gsub(/^"|"$/,"",v) — a leading and a trailing quote, independently
        if v.startswith('"'):
            v = v[1:]
        if v.endswith('"'):
            v = v[:-1]
        return v
    return ""


def links_in(text):
    return [m.group(1) for m in WIKILINK.finditer(text)]


def parse_sessions(body):
    """The `## Sessions` blocks of a goal, in file order — tasks.sh's sessions_of().

    A heading that does not match `### N · Title — status` is collected as malformed
    rather than guessed at; that is what lint reds on, and a collector that quietly
    invented a session would put a station on the wall that no file describes.
    """
    sessions, malformed, cur = [], [], None
    insess = False
    for line in body.split("\n"):
        if line.startswith("## "):
            insess = line == "## Sessions"
            cur = None
            continue
        if not insess:
            continue
        if line.startswith("### "):
            cur = None
            f = line.split()
            if len(f) >= 5 and f[1].isdigit() and f[2] == "·" and f[-2] == "—":
                cur = {"n": f[1], "status": f[-1], "title": " ".join(f[3:-2]),
                       "keys": {}}
                sessions.append(cur)
            else:
                malformed.append(line)
            continue
        if cur is not None and SESSION_KEY.match(line):
            i = line.find(":")
            cur["keys"][line[:i]] = line[i + 1:].lstrip(" \t")
    return sessions, malformed


def load_tasks(path, live):
    """Every *.md in PATH (README.md excluded), in the byte order tasks.sh sees.

    LC_ALL=C in tasks.sh makes its `sort` bytewise; sorting the encoded names here is
    the same order. The board must generate identically on every machine or lint's
    freshness check lies — and so must this collector's agreement with it.
    """
    out = {}
    try:
        names = os.listdir(path)
    except OSError as exc:
        raise SourceUnreadable(f"{path}: {exc.strerror}") from None
    names = [n for n in names if n.endswith(".md") and n != "README.md"]
    for name in sorted(names, key=lambda n: n.encode()):
        try:
            with open(os.path.join(path, name), encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            raise SourceUnreadable(f"{name}: {exc.strerror}") from None
        fm, body = split_front_matter(text)
        t = {
            "slug": name[:-3],
            "title": fm_value(fm, "title"),
            "desc": fm_value(fm, "description"),
            "status": fm_value(fm, "status"),
            "type": fm_value(fm, "type"),
            "priority": fm_value(fm, "priority"),
            "area": fm_value(fm, "area"),
            "parent": fm_value(fm, "parent"),
            "blocked_by": [s for s in
                           (x.strip() for x in fm_value(fm, "blocked-by").split(","))
                           if s],
            "blocked_until": fm_value(fm, "blocked-until"),
            "opened": fm_value(fm, "opened"),
            "closed": fm_value(fm, "closed"),
            "size": fm_value(fm, "size"),
            "sessions_taken": fm_value(fm, "sessions"),
            "adr": fm_value(fm, "adr"),
            "_blocked_raw": fm_value(fm, "blocked-by"),
            "_body": body.lstrip("\n"),
        }
        if live and t["type"] == "goal":
            t["sessions"], t["_bad_sessions"] = parse_sessions(body)
        else:
            t["sessions"], t["_bad_sessions"] = [], []
        out[t["slug"]] = t
    return out


# ── the board, rendered as text ─────────────────────────────────────────────────
# A copy of tools/tasks.sh's board_text() and its helpers. It exists to be diffed
# against the original by checks.board-stats-agreement; nothing on the wall reads it.

ICON = {"active": "●", "blocked": "◌"}
SICON = {"done": "✓", "running": "●", "dropped": "✗"}


class Board:
    def __init__(self, live, done):
        self.live = live
        self.done = done
        self.order = list(live)  # already byte-sorted by load_tasks

    def is_goal(self, s):
        return self.live[s]["type"] == "goal"

    def is_child(self, s):
        p = self.live[s]["parent"]
        return bool(p) and p in self.live

    def sessions_live(self, g):
        return [x for x in self.live[g]["sessions"] if x["status"] != "dropped"]

    def session_next(self, g):
        for want in ("running", "planned"):
            for x in self.live[g]["sessions"]:
                if x["status"] == want:
                    return x
        return None

    def goals_in_board_order(self):
        """Goals as the board groups them: active, then planned, then bare intent.

        Epics are skipped here — a goal nested under a goal renders under its parent,
        never at the top (docs/tasks/README.md, 2026-09-06).
        """
        for grp in ("active", "planned", "intent"):
            for s in self.order:
                if not self.is_goal(s) or self.is_child(s):
                    continue
                st = self.live[s]["status"]
                if grp == "active" and st != "active":
                    continue
                if grp == "planned" and (st == "active" or not self.sessions_live(s)):
                    continue
                if grp == "intent" and (st == "active" or self.sessions_live(s)):
                    continue
                yield s

    def bucket(self, prio):
        for s in self.order:
            t = self.live[s]
            if t["type"] == "watch" or self.is_goal(s) or self.is_child(s):
                continue
            if (t["priority"] or "later") == prio:
                yield s

    def watch_rows(self):
        return [s for s in self.order if self.live[s]["type"] == "watch"]

    def task_line(self, pad, s):
        t = self.live[s]
        line = f"{pad}- {ICON.get(t['status'], '○')} [[{s}]] — {t['area']}: {t['desc']}"
        if t["_blocked_raw"]:
            line += f" *(blocked-by: {t['_blocked_raw']})*"
        # as written, come or not: the tool's board never reads the clock, and nor does this copy
        if t["blocked_until"]:
            line += f" *(blocked-until: {t['blocked_until']})*"
        return line

    def emit_children(self, s, pad, d, out):
        if d >= 32:  # never hang on a parent cycle — rejecting those is lint's job
            return
        for c in self.order:
            if self.live[c]["parent"] != s:
                continue
            if self.is_goal(c):
                self.emit_goal(c, pad, d + 1, out)
                continue
            out.append(self.task_line(pad, c))
            self.emit_children(c, pad + "    ", d + 1, out)

    def emit_goal(self, g, pad, d, out):
        if d >= 32:
            return
        out.append(self.task_line(pad, g))
        alive = self.sessions_live(g)
        nxt = self.session_next(g)
        if not alive:
            out.append(f"{pad}    sessions: none yet — intent before decomposition")
        else:
            done_ = sum(1 for x in alive if x["status"] == "done")
            line = f"{pad}    sessions: {len(alive)} · {done_} done"
            if nxt:
                word = "running" if nxt["status"] == "running" else "next"
                line += f" · {word} #{nxt['n']} {nxt['title']}"
            out.append(line)
        for x in self.live[g]["sessions"]:
            links = ", ".join(f"[[{l}]]" for l in links_in(x["keys"].get("tasks", "")))
            tail = f" → {links}" if links else ""
            out.append(f"{pad}    - {SICON.get(x['status'], '○')} #{x['n']} "
                       f"{x['title']}{tail}")
        self.emit_children(g, pad + "    ", d + 1, out)

    def text(self):
        out = []
        goals = list(self.goals_in_board_order())
        if goals:
            out.append("### Goals")
            for s in goals:
                self.emit_goal(s, "", 0, out)
            out.append("")
        for prio in ("front", "next", "later"):
            rows = list(self.bucket(prio))
            if not rows:
                continue
            out.append(f"### {prio.capitalize()}")
            for s in rows:
                out.append(self.task_line("", s))
                self.emit_children(s, "    ", 1, out)
            out.append("")
        watches = self.watch_rows()
        if watches:
            out.append("### Watches")
            for s in watches:
                out.append(self.task_line("", s))
            out.append("")
        out.append("### Done")
        out.append(f"{len(self.done)} closed records in [done/](done/).")
        return "\n".join(out) + "\n"


# ── what can start ──────────────────────────────────────────────────────────────
# Daniel, 2026-11-24 ([[board-shows-what-can-start]]'s Briefing): "ready means — work on this
# can start now". A row waits while it, or a GOAL above it, has an open `blocked-by`, a
# `blocked-until` the run's UTC day has not reached, or is `status: blocked`. A blocker that has
# closed is satisfied, not waited on — counting those would make the waiting grow as work gets
# done — and a date that has come is no wait at all: the row is drawn as one that can start, with
# nothing dimmed and nothing said of the date (Daniel, 2026-11-26: "if the date is passed it should
# become unblocked on the boards"). The text board below draws the date as written either way.
#
# ⭐ Only a goal passes its wait down. A row whose parent is a task is part of that task's
# work, and element-web-outsiders shows why it must not inherit: it is blocked by its own
# child, so a wait passed down from it would make the child wait on itself (measured
# 2026-11-25; the mockup's first count did exactly that).
#
# The page orders and dims by what this says and decides nothing itself; the text board
# below, which the agreement check holds to the tool's, never reads it.

def until_ahead(t, today):
    """T's `blocked-until` while TODAY has not reached it — work starts ON the day — else None.
    A value no calendar has is the tool's lint's to refuse at the gate; should one reach the
    checkout anyway it waits, named as written, rather than pass in silence."""
    v = t["blocked_until"]
    if not v:
        return None
    d = day_of(v)
    return v if d is None or d > today else None


def later_of(a, b):
    """The later of two dates, either of which may be None: several dates wait for the last."""
    return max(a, b) if a and b else a or b


def own_wait(live, s, today):
    """S's own wait — its open blockers in file order, a date still ahead, and whether it is
    `status: blocked` — or None."""
    t = live[s]
    on = [b for b in t["blocked_by"] if b in live]
    until = until_ahead(t, today)
    if on or until or t["status"] == "blocked":
        return {"on": on, "until": until, "blocked": t["status"] == "blocked", "via": None}
    return None


def waits(live, s, today):
    """What S waits on: its own wait, else the nearest goal above it that has one, named as
    `via` — or None when work on it can start now."""
    w = own_wait(live, s, today)
    if w:
        return w
    p, n = live[s]["parent"], 0
    while p and p in live and n < 32:  # never hang on a parent cycle — lint refuses those
        if live[p]["type"] == "goal":
            g = own_wait(live, p, today)
            if g:
                return {**g, "via": p}
        p, n = live[p]["parent"], n + 1
    return None


# ── the open tasks over time ────────────────────────────────────────────────────
# Daniel, 2026-11-24 ([[board-shows-what-can-start]]'s Briefing): "Im imagining a linechart, only
# caring about open tasks. closed tasks can be bars, yes. dropped are not important". So: the TASKS
# open at the end of each day — a goal and a watch are rows, not work, as in the band's count —
# and the tasks finished as done each day; a dropped task leaves the line and draws no bar. The
# files carry every date this needs (`opened`, and once a task moves to done/ its `closed` and
# `status`), so the series needs no git and nothing stored.
#
# A day is a file's own date, which the tool writes in UTC (`date -u +%F`). The series runs from
# the first day a task was opened to the run's own UTC day; a date after that counts on that day.
# A task opened and closed on the same day is never open at a day's end: it draws a bar and never
# moves the line.
#
# ⚠ "Could not look" is not "nothing there". `opened` is optional in the tool's form and lint
# checks only a date's shape, so a task whose dates cannot place it — no `opened`, a date no
# calendar has, a close before its open — is never dropped silently: it is named in `unplaced`,
# and one still open counts in the band, so the line's last day plus the live ones there is the
# band's count of tasks.

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def day_of(value):
    """A task file's date, or None when it is not one a calendar has."""
    if not DATE.match(value or ""):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def history(live, done, today):
    """{from, to, open, finished, unplaced}: one entry per day from the first task's `opened`
    to TODAY — the tasks open at the day's end, and the tasks finished as done that day."""
    spans, unplaced = [], []
    for is_live, rows in ((True, live), (False, done)):
        for s, t in rows.items():
            if t["type"] in ("goal", "watch"):
                continue
            opened = day_of(t["opened"])
            closed = None if is_live else day_of(t["closed"])
            if opened is None or (not is_live and (closed is None or closed < opened)):
                unplaced.append({"slug": s, "live": is_live})
                continue
            spans.append((min(opened, today), None if is_live else min(closed, today),
                          not is_live and t["status"] == "done"))
    if not spans:
        return {"from": None, "to": today.isoformat(), "open": [], "finished": [],
                "unplaced": unplaced}
    first = min(o for o, _, _ in spans)
    days = (today - first).days + 1
    delta, finished = [0] * (days + 1), [0] * days
    for opened, closed, is_done in spans:
        delta[(opened - first).days] += 1
        if closed is not None:
            delta[(closed - first).days] -= 1
            if is_done:
                finished[(closed - first).days] += 1
    open_, running = [], 0
    for d in delta[:days]:
        running += d
        open_.append(running)
    return {"from": first.isoformat(), "to": today.isoformat(), "open": open_,
            "finished": finished, "unplaced": unplaced}


# ── the plan: every planned session, in order ───────────────────────────────────
# Daniel, 2026-11-25 ([[board-shows-what-can-start]]'s Briefing): the plan should show "a 'i can
# start this now' and 'this is blocked by that' rather than being an actual time prediction or
# 'deadline' tool". So a column is ORDER, never time: a session sits one column after the session
# before it in its goal and after anything it waits on, so its column counts the steps in front of
# it. No dates, no durations.
#
# A goal's lane is its running session, then its planned ones in file order — the schedule (the
# tool's law). Each session is in one state:
#   running — it is being worked on, so nothing it waits on holds it any more;
#   waits   — waits on other work or a date: for the first, its goal's own wait as every row says
#             it (`waits`); for any, a task of its own that waits on work this goal's earlier
#             sessions neither hold nor already wait on, or is `status: blocked` or holds a date
#             still ahead and no earlier one already says so;
#   once    — the first, when its `precondition` (prose, which nothing can read) or an open soft
#             `after:` stands in front of it: it may start, or may still have to wait;
#   ready   — the first, when nothing stands in front of it: it can start now;
#   queued  — any later one: after the session before it.
# A wait on a goal places the session after that goal's last planned session; a wait on a task,
# after the last session of each goal that holds it, since its work ends there. A soft `after:`
# places the session the same way and never makes it wait. What an earlier session of the goal
# already waits on or is planned after is order, and neither waits nor draws a line again.
#
# ⭐ NOTHING THAT WAITS SITS IN THE FIRST COLUMN, which the page calls *now* (Daniel, 2026-11-26,
# [[board-blocked-until]]'s Briefing: "currently tasks blocked by a date are shown in the "now"
# column. by definition thats incorrect"). A wait the plan cannot place after other work — a date
# still ahead, work no session holds (a task in no session, a goal with none), a hand-set `status:
# blocked` — is one step in front of its session, never a column per day; every such wait counts
# so, not dates alone. The session sits one column after the first at least, and the sessions after
# it and whatever waits on it move along; no line is drawn to it, since nothing is drawn where its
# wait stands. From a date's day the date is gone, and the session sits where the rest of its waits
# put it — in the first column when nothing else stands in front.
#
# A goal's state is its first session's, and the board's arcs group by it, so the two views can
# never disagree about a goal (Daniel, session 4: one rule for both).
#
# ⭐ EVERY GOAL NO SESSION IS PLANNED FOR HAS A ROW OF ITS OWN (Daniel, 2026-11-30,
# [[board-goals-without-sessions]]'s Log: "display goals without sessions on the wall and gantt as
# well, just as "without sessions" and with their blocked status"). The plan is where he starts
# work, and on 2026-11-30 it named 20 of the 44 goals in one sentence under its key, five of them
# front. Each is a row in `unplanned`: what it waits on as its own row says it (`waits`, the goal's
# wait or one through a goal above it), whether every session it had has settled (`settled` — a
# goal with only dropped ones has none yet, as the tool's board says), the tasks it holds (a goal's
# own, never an epic's), and its priority, Daniel's word (a goal nested under a goal rides its
# parent's, as the tool's form says children do; `later` when nothing says otherwise). It draws no
# bar, since no session is planned, and holds no column. The rows come in the order the page draws
# them: what waits on nothing first, then by priority — front, next, later — then by name; the page
# draws the first part under a legend of its own between what can start and what waits, and the
# rest with what waits. The board's arcs group by the same rule (Daniel: "same group as plan").
#
# ⚠ A cycle — what lint refuses — is never ours to hang on: a session met again on its own path
# places nothing.

PLANNED = ("running", "planned")
PRIORITIES = ("front", "next", "later")


def priority_of(live, g):
    """G's priority as Daniel wrote it, its parent's when it says none — `later` by the form."""
    s, n = g, 0
    while s and s in live and n < 32:
        if live[s]["priority"] in PRIORITIES:
            return live[s]["priority"]
        s, n = live[s]["parent"], n + 1
    return "later"


def goal_of(live, s):
    """The nearest goal above S — the one whose work S is — or None."""
    p, n = live[s]["parent"], 0
    while p and p in live and n < 32:
        if live[p]["type"] == "goal":
            return p
        p, n = live[p]["parent"], n + 1
    return None


def unplanned_rows(live, lanes, today):
    """A row for each goal no session is planned for, in the order the page draws them."""
    held = {}
    for s, t in live.items():
        if t["type"] not in ("goal", "watch"):
            g = goal_of(live, s)
            held[g] = held.get(g, 0) + 1
    rows = [{"goal": g, "waits": waits(live, g, today),
             "settled": any(x["status"] == "done" for x in t["sessions"]),
             "tasks": held.get(g, 0), "priority": priority_of(live, g)}
            for g, t in live.items() if t["type"] == "goal" and g not in lanes]
    rows.sort(key=lambda u: (u["waits"] is not None, PRIORITIES.index(u["priority"]),
                             u["goal"].encode()))
    return rows


def plan(live, today):
    """{lanes, edges, unplanned}: each goal with a planned session, its sessions' columns and
    states in order; the waits between goals as edges; and a row for each goal no session is
    planned for. TODAY is the run's UTC day, which a `blocked-until` is judged against."""
    lanes = {}
    for g, t in live.items():
        if t["type"] == "goal":
            ss = [x for st in PLANNED for x in t["sessions"] if x["status"] == st]
            if ss:
                lanes[g] = ss
    holders = {}
    for g, ss in lanes.items():
        for i, x in enumerate(ss):
            for tk in links_in(x["keys"].get("tasks", "")):
                holders.setdefault(tk, []).append((g, i))

    def ends(b):
        """The sessions B's work ends with: a goal's last planned one, or a task's last holder in
        each goal that holds it — a task spanning sessions is done with its last."""
        if b in lanes:
            return [(b, len(lanes[b]) - 1)]
        last = {}
        for hg, hi in holders.get(b, []):
            last[hg] = max(hi, last.get(hg, -1))
        return list(last.items())

    def above(g):
        """G and the goals above it: a wait that comes through any of them is the lane's own."""
        out, p, n = {g}, live[g]["parent"], 0
        while p and p in live and n < 32:
            out.add(p)
            p, n = live[p]["parent"], n + 1
        return out

    memo, edges = {}, set()

    def place(g, i, path):
        if (g, i) in memo:
            return memo[(g, i)]
        if (g, i) in path:
            return None
        path = path | {(g, i)}
        x = lanes[g][i]
        # `seen`, `told` and `later`: the blockers, and the tasks whose blocked status or date, an
        # earlier session of this goal already waits on, and the work one is already planned after
        # — order, which the session before it carries, never a wait or a line of this one's again.
        r = {"col": 0, "on": [], "until": None, "blocked": False, "via": None, "after": [],
             "seen": frozenset(), "told": frozenset(), "later": frozenset()}

        def behind(b, soft, mine_is_order):
            """Put this session after the work B is; False when B is order this goal keeps."""
            ts = ends(b)
            if mine_is_order and ts and all(hg == g and hi <= i for hg, hi in ts):
                return False
            for hg, hi in ts:
                if hg == g and hi <= i:
                    continue
                q = place(hg, hi, path)
                if q is not None:
                    r["col"] = max(r["col"], q["col"] + 1)
                if hg != g:
                    edges.add((hg, hi, g, i, soft))
            return True

        if x["status"] == "running":
            memo[(g, i)] = r
            return r
        seen, told, later = frozenset(), frozenset(), frozenset()
        if i:
            q = place(g, i - 1, path)
            if q is not None:
                r["col"] = q["col"] + 1
                seen, told, later = q["seen"], q["told"], q["later"]
        w = waits(live, g, today) if i == 0 else None
        if w:
            for b in w["on"]:
                behind(b, False, False)
            r["on"] += w["on"]
            r["until"], r["blocked"], r["via"] = w["until"], w["blocked"], w["via"]
        own = above(g)
        for tk in links_in(x["keys"].get("tasks", "")):
            w = waits(live, tk, today) if tk in live and tk not in own else None
            if not w or (w["via"] is not None and w["via"] in own):
                continue
            on = [b for b in w["on"] if b not in seen and behind(b, False, True)]
            blocked = w["blocked"] and tk not in told
            until = w["until"] if tk not in told else None
            if on or blocked or until:
                r["on"] += on
                r["blocked"] = r["blocked"] or blocked
                r["until"] = later_of(r["until"], until)
                r["via"] = r["via"] or w["via"]
                told = told | ({tk} if blocked or until else set())
        for a in links_in(x["keys"].get("after", "")):
            if a in live and a not in seen | later and behind(a, True, True):
                r["after"].append(a)
        # Nothing that waits sits in the first column (the note above): a wait on work the plan
        # placed is behind it already, and one it cannot place stands in the first column itself.
        # The test is the one that names the session's state `waits` below.
        if (r["on"] or r["until"] or r["blocked"]) and r["col"] == 0:
            r["col"] = 1
        r["seen"], r["told"], r["later"] = seen | set(r["on"]), told, later | set(r["after"])
        memo[(g, i)] = r
        return r

    out = []
    for g, ss in lanes.items():
        sessions = []
        for i, x in enumerate(ss):
            r = place(g, i, frozenset())
            on = list(dict.fromkeys(r["on"]))
            if x["status"] == "running":
                state = "running"
            elif on or r["until"] or r["blocked"]:
                state = "waits"
            elif i == 0:
                state = "once" if x["keys"].get("precondition") or r["after"] else "ready"
            else:
                state = "queued"
            sessions.append({"n": int(x["n"]), "col": r["col"], "state": state,
                             "waits": ({"on": on, "until": r["until"], "blocked": r["blocked"],
                                        "via": r["via"]}
                                       if state == "waits" else None),
                             "after": list(dict.fromkeys(r["after"]))})
        out.append({"goal": g, "state": sessions[0]["state"], "sessions": sessions})

    # What waits on each goal: every goal reached from its sessions through the waits between
    # goals and each goal's own order. Soft `after:` is order, never a wait, and carries nothing.
    nxt = {}
    for hg, hi, g, i, soft in edges:
        if not soft:
            nxt.setdefault((hg, hi), set()).add((g, i))
    for lane in out:
        g = lane["goal"]
        todo = [(g, i) for i in range(len(lanes[g]))]
        reached = set(todo)
        while todo:
            k = todo.pop()
            step = set(nxt.get(k, ()))
            if k[1] + 1 < len(lanes[k[0]]):
                step.add((k[0], k[1] + 1))
            for s in step - reached:
                reached.add(s)
                todo.append(s)
        lane["unblocks"] = sorted({k[0] for k in reached} - {g}, key=str.encode)

    # The goals others wait on first, with how many, then by name; what waits at the bottom
    # (Daniel, 2026-11-25). Lanes are built in the files' byte order, and the sort is stable.
    out.sort(key=lambda lane: (lane["state"] == "waits", -len(lane["unblocks"])))
    sn = {(g, i): int(x["n"]) for g, ss in lanes.items() for i, x in enumerate(ss)}
    return {"lanes": out,
            "edges": [{"from": {"goal": hg, "n": sn[(hg, hi)]}, "to": {"goal": g, "n": sn[(g, i)]},
                       "soft": soft}
                      for hg, hi, g, i, soft in sorted(edges, key=lambda e: (
                          e[0].encode(), e[1], e[2].encode(), e[3], e[4]))],
            "unplanned": unplanned_rows(live, lanes, today)}


# ── the payload ─────────────────────────────────────────────────────────────────

NODE_FIELDS = ("slug", "title", "desc", "area", "type", "status", "priority",
               "size", "adr", "blocked_by", "parent", "opened")


def node(board, s, today, depth=0):
    """One row and its live descendants, in the board's own order.

    Children are ONE list whether they are tasks or epics (a goal nested under a
    goal), because that is how the board emits them — interleaved in slug order. A
    child carrying `sessions` is an epic and the page draws it as an arc. Splitting
    them into two arrays would let the page's order drift from the tool's, which is
    the one thing the agreement check cannot catch for us.
    """
    t = board.live[s]
    out = {k: t[k] for k in NODE_FIELDS}
    out["waits"] = waits(board.live, s, today)
    out["children"] = [] if depth >= 32 else [
        node(board, c, today, depth + 1) for c in board.order
        if board.live[c]["parent"] == s]
    if board.is_goal(s):
        alive = board.sessions_live(s)
        nxt = board.session_next(s)
        out["sessions"] = [{
            "n": int(x["n"]),
            "title": x["title"],
            "status": x["status"],
            "kind": x["keys"].get("kind", ""),
            "tasks": links_in(x["keys"].get("tasks", "")),
            "precondition": x["keys"].get("precondition", ""),
            "exit": x["keys"].get("exit", ""),
            "after": links_in(x["keys"].get("after", "")),
            "record": x["keys"].get("record", ""),
        } for x in t["sessions"]]
        out["walk"] = {
            "total": len(alive),
            "done": sum(1 for x in alive if x["status"] == "done"),
            "next": None if nxt is None else {
                "n": int(nxt["n"]), "title": nxt["title"], "status": nxt["status"],
                "kind": nxt["keys"].get("kind", ""),
                "precondition": nxt["keys"].get("precondition", ""),
            },
        }
    return out


def count_rows(nodes):
    return sum(1 + count_rows(n["children"]) for n in nodes)


def source_of(repo, branch=None):
    """ref / sha / committed_at of the checkout, or an error string.

    git is a DECLARED dependency of the wrapper (board-stats.nix) rather than one
    inherited from whatever PATH the caller had — a tool shelling out to a binary
    that merely happens to be around is how prefetch-yarn-deps bit the press.

    ⭐ THE CHECKOUT HAS NO BRANCH, AND ASKING GIT FOR ONE GETS THE STRING "HEAD".
    deploy-pull pins the tree with `checkout --force --detach <sha>` on purpose
    (modules/deploy-pull.nix), so `rev-parse --abbrev-ref HEAD` is answering
    correctly — the question was wrong. Measured on the live estate 2026-09-06,
    minutes after this page first landed: the wall's source line read `HEAD 00744ec`,
    which names nothing, on the one line whose whole job is saying WHERE the board
    came from.

    So the branch name comes from the same declaration that gives us the repo path
    (`manamesh.deployPull.branch`) — but it is VERIFIED rather than asserted: we only
    print it when this sha is what `origin/<branch>` actually points at. A checkout
    parked on some other sha reports `ref: null` and its bare short sha, which is the
    honest answer and visibly different from the normal one. Claiming "deploy" for a
    tree that is not on deploy would be exactly the silent-lie shape this page's whole
    source line exists to prevent.
    """
    def run(*args):
        return subprocess.run(("git", "-C", repo) + args, capture_output=True,
                              text=True, timeout=30, check=True).stdout.strip()
    try:
        sha, committed = run("log", "-1", "--format=%H%x00%cI").split("\0")
        named = run("rev-parse", "--abbrev-ref", "HEAD")
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return {"ref": None, "sha": None, "short": None, "committed_at": None,
                "error": f"git: {exc}"}
    ref = None if named == "HEAD" else named
    if ref is None and branch:
        try:
            if run("rev-parse", f"refs/remotes/origin/{branch}") == sha:
                ref = branch
        except (OSError, subprocess.SubprocessError):
            pass
    return {"ref": ref, "sha": sha, "short": sha[:7], "committed_at": committed,
            "error": None}


def build(repo, tasks_dir, branch=None, today=None):
    live = load_tasks(tasks_dir, True)
    done_dir = os.path.join(tasks_dir, "done")
    done = load_tasks(done_dir, False) if os.path.isdir(done_dir) else {}
    board = Board(live, done)
    stamp = datetime.now(timezone.utc).replace(microsecond=0)
    # The run's UTC day — what a `blocked-until` is judged against, and where history ends. The
    # tool stamps its dates in UTC (`date -u +%F`), so a date comes at the same moment for both.
    day = today or stamp.date()

    goals = [node(board, s, day) for s in board.goals_in_board_order()]
    buckets = {p: [node(board, s, day) for s in board.bucket(p)]
               for p in ("front", "next", "later")}
    watches = [node(board, s, day) for s in board.watch_rows()]

    n_goals = sum(1 for s in live if live[s]["type"] == "goal")
    n_watch = sum(1 for s in live if live[s]["type"] == "watch")
    tasks = [s for s in live if live[s]["type"] not in ("goal", "watch")]
    n_waiting = sum(1 for s in tasks if waits(live, s, day))
    counts = {
        "tasks": len(tasks),
        "goals": n_goals,
        "watches": n_watch,
        "front": count_rows(buckets["front"]),
        "next": count_rows(buckets["next"]),
        "later": count_rows(buckets["later"]),
        # Tasks only, as the band counts them (Daniel, the goal's Briefing): a goal and a
        # watch are rows, not work that starts. ready + waiting = tasks.
        "ready": len(tasks) - n_waiting,
        "waiting": n_waiting,
        "closed": len(done),
    }
    now = stamp.isoformat()
    payload = {
        "schema": SCHEMA,
        "collected_at": now,
        "source": source_of(repo, branch),
        "counts": counts,
        "history": history(live, done, day),
        "plan": plan(live, day),
        "goals": goals,
        "buckets": buckets,
        "watches": watches,
        "bodies": {s: live[s]["_body"] for s in board.order},
    }
    # Nothing in here moves between two reads of the same tree (SCHEMA_CLOSED).
    closed = {
        "schema": SCHEMA_CLOSED,
        "tasks": {s: {"title": done[s]["title"], "area": done[s]["area"],
                      "type": done[s]["type"], "closed": done[s]["closed"],
                      "sessions": done[s]["sessions_taken"],
                      "body": done[s]["_body"]}
                  for s in sorted(done, key=lambda n: n.encode())},
    }
    return payload, closed, board


def write_json(path, obj, only_if_changed=False):
    """Atomic tmp+rename. Returns True when the file was replaced.

    `only_if_changed` is for the chronicle, which carries nothing that moves from one read
    to the next (SCHEMA_CLOSED): a read that changed no closed task writes nothing, so msa2
    is spared rewriting the whole chronicle — 9 MB on 2026-12-03 — and the ETag nginx makes
    of its mtime and size holds. The board's own payload always differs (collected_at
    moves), so it is never skipped.
    """
    blob = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
    if only_if_changed:
        try:
            with open(path, encoding="utf-8") as fh:
                if fh.read() == blob:
                    return False
        except OSError:
            pass
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".",
                               prefix=".board-stats.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(blob)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True


def degraded(path, reason):
    """The last good payload with source.error set — never an empty board.

    collected_at is left exactly as it was, so the page's staleness marker does the
    talking; if there has never been a good payload it stays null, which the page
    renders as `unread` plus the reason rather than as a queue with nothing in it.
    (The estate's rollup lesson: what a probe could not look at is not a state it
    learned.)
    """
    try:
        with open(path, encoding="utf-8") as fh:
            prev = json.load(fh)
    except (OSError, ValueError):
        prev = None
    if not isinstance(prev, dict) or prev.get("schema") != SCHEMA:
        prev = {"schema": SCHEMA, "collected_at": None,
                "source": {"ref": None, "sha": None, "short": None,
                           "committed_at": None, "error": None},
                "counts": None, "history": None, "plan": None,
                "goals": [], "buckets": {"front": [], "next": [], "later": []},
                "watches": [], "bodies": {}}
    prev.setdefault("source", {})["error"] = reason
    prev["checked_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return prev


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default="/var/lib/manamesh/repo",
                    help="the checkout to read (default: the host's deploy clone)")
    ap.add_argument("--output", help="write latest.json here (closed.json beside it)")
    ap.add_argument("--branch", default=None,
                    help="the branch this checkout tracks (deploy-pull detaches, so "
                         "git cannot be asked); reported only if origin/<branch> "
                         "resolves to the checked-out sha")
    ap.add_argument("--board", action="store_true",
                    help="print the board as TEXT and exit — the agreement check's half")
    args = ap.parse_args(argv)

    tasks_dir = os.path.join(args.repo, "docs", "tasks")
    if args.board:
        sys.stdout.write(build(args.repo, tasks_dir, args.branch)[2].text())
        return 0
    if not args.output:
        ap.error("--output is required unless --board")

    try:
        payload, closed, _ = build(args.repo, tasks_dir, args.branch)
    except SourceUnreadable as exc:
        write_json(args.output, degraded(args.output, str(exc)))
        print(f"board-stats: source unreadable ({exc}) — last good payload kept",
              file=sys.stderr)
        return 0
    write_json(args.output, payload)
    wrote = write_json(os.path.join(os.path.dirname(args.output) or ".", "closed.json"),
                       closed, only_if_changed=True)
    c = payload["counts"]
    print(f"board-stats: {c['tasks']} tasks, {c['goals']} goals, "
          f"{c['watches']} watches, {c['closed']} closed, "
          f"source {payload['source']['short']}, "
          f"chronicle {'written' if wrote else 'unchanged'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
