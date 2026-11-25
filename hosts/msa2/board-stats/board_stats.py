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
SCHEMA = "board/v3"
SCHEMA_CLOSED = "board-closed/v1"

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
# can start now". A row waits while it, or a GOAL above it, has an open `blocked-by` or is
# `status: blocked`. A blocker that has closed is satisfied, not waited on — counting those
# would make the waiting grow as work gets done.
#
# ⭐ Only a goal passes its wait down. A row whose parent is a task is part of that task's
# work, and element-web-outsiders shows why it must not inherit: it is blocked by its own
# child, so a wait passed down from it would make the child wait on itself (measured
# 2026-11-25; the mockup's first count did exactly that).
#
# The page orders and dims by what this says and decides nothing itself; the text board
# below, which the agreement check holds to the tool's, never reads it.

def own_wait(live, s):
    """S's own wait — its open blockers in file order, and whether it is `status: blocked` —
    or None."""
    t = live[s]
    on = [b for b in t["blocked_by"] if b in live]
    if on or t["status"] == "blocked":
        return {"on": on, "blocked": t["status"] == "blocked", "via": None}
    return None


def waits(live, s):
    """What S waits on: its own wait, else the nearest goal above it that has one, named as
    `via` — or None when work on it can start now."""
    w = own_wait(live, s)
    if w:
        return w
    p, n = live[s]["parent"], 0
    while p and p in live and n < 32:  # never hang on a parent cycle — lint refuses those
        if live[p]["type"] == "goal":
            g = own_wait(live, p)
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


# ── the payload ─────────────────────────────────────────────────────────────────

NODE_FIELDS = ("slug", "title", "desc", "area", "type", "status", "priority",
               "size", "adr", "blocked_by", "parent", "opened")


def node(board, s, depth=0):
    """One row and its live descendants, in the board's own order.

    Children are ONE list whether they are tasks or epics (a goal nested under a
    goal), because that is how the board emits them — interleaved in slug order. A
    child carrying `sessions` is an epic and the page draws it as an arc. Splitting
    them into two arrays would let the page's order drift from the tool's, which is
    the one thing the agreement check cannot catch for us.
    """
    t = board.live[s]
    out = {k: t[k] for k in NODE_FIELDS}
    out["waits"] = waits(board.live, s)
    out["children"] = [] if depth >= 32 else [
        node(board, c, depth + 1) for c in board.order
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

    goals = [node(board, s) for s in board.goals_in_board_order()]
    buckets = {p: [node(board, s) for s in board.bucket(p)]
               for p in ("front", "next", "later")}
    watches = [node(board, s) for s in board.watch_rows()]

    n_goals = sum(1 for s in live if live[s]["type"] == "goal")
    n_watch = sum(1 for s in live if live[s]["type"] == "watch")
    tasks = [s for s in live if live[s]["type"] not in ("goal", "watch")]
    n_waiting = sum(1 for s in tasks if waits(live, s))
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
    stamp = datetime.now(timezone.utc).replace(microsecond=0)
    now = stamp.isoformat()
    payload = {
        "schema": SCHEMA,
        "collected_at": now,
        "source": source_of(repo, branch),
        "counts": counts,
        "history": history(live, done, today or stamp.date()),
        "goals": goals,
        "buckets": buckets,
        "watches": watches,
        "bodies": {s: live[s]["_body"] for s in board.order},
    }
    closed = {
        "schema": SCHEMA_CLOSED,
        "collected_at": now,
        "tasks": {s: {"title": done[s]["title"], "area": done[s]["area"],
                      "type": done[s]["type"], "closed": done[s]["closed"],
                      "sessions": done[s]["sessions_taken"],
                      "body": done[s]["_body"]}
                  for s in sorted(done, key=lambda n: n.encode())},
    }
    return payload, closed, board


def write_json(path, obj, only_if_changed=False):
    """Atomic tmp+rename. Returns True when the file was replaced.

    `only_if_changed` is for the chronicle: nginx derives its ETag from mtime+size, so
    rewriting 2.4 MB of identical closed records every five minutes would make every
    open reader re-download it. The board's own payload always differs (collected_at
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
                "counts": None, "history": None,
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
    write_json(os.path.join(os.path.dirname(args.output) or ".", "closed.json"),
               closed, only_if_changed=True)
    c = payload["counts"]
    print(f"board-stats: {c['tasks']} tasks, {c['goals']} goals, "
          f"{c['watches']} watches, {c['closed']} closed, "
          f"source {payload['source']['short']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
