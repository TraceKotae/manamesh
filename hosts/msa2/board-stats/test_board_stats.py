#!/usr/bin/env python3
"""board-stats unit tests — every pinned behaviour is a way the wall could lie.

The board's own agreement with `tools/tasks.sh list` is asserted elsewhere and against
the REAL tree (checks.board-stats-agreement in flake.nix); what lives here is the
shapes that tree does not currently contain, or contains only once — an unreadable
source, a walk that is not a prefix, a malformed session heading, a goal with no
sessions at all. A branch that has never executed is unshipped code.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board_stats as bs  # noqa: E402


def task(**fm):
    body = fm.pop("_body", "## What\nbody text.\n")
    keys = "\n".join(f"{k.replace('_', '-')}: {v}" for k, v in fm.items())
    return f"---\n{keys}\n---\n\n{body}"


class Tree:
    """A throwaway docs/tasks/ — files are written exactly as a human would."""

    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.tasks = os.path.join(self.dir.name, "docs", "tasks")
        os.makedirs(os.path.join(self.tasks, "done"))

    def add(self, slug, text, done=False):
        path = os.path.join(self.tasks, "done" if done else "", f"{slug}.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(self, today=None):
        out = bs.build(self.dir.name, self.tasks, today=today)
        # Nothing that waits sits in the plan's first column, which the page calls now (Daniel,
        # 2026-11-26, [[board-blocked-until]]) — held over every tree any test here builds, not
        # only over the trees built to ask it.
        bad = [(lane["goal"], s["n"]) for lane in out[0]["plan"]["lanes"]
               for s in lane["sessions"] if s["state"] == "waits" and s["col"] == 0]
        if bad:
            raise AssertionError(f"a session that waits sits in the first column: {bad}")
        return out

    def close(self):
        self.dir.cleanup()


class BoardShape(unittest.TestCase):
    def setUp(self):
        self.t = Tree()
        self.addCleanup(self.t.close)

    def test_walk_is_not_a_prefix(self):
        """done · planned · done must survive as itself.

        taskboard-schedule is exactly this today: session 3 was taken out of order
        once its precondition was met five times over. A page that filled the rail
        from the left would draw two done and one open, which is a different arc.
        """
        self.t.add("g", task(title="G", description="d", area="a", type="goal",
                             status="queued",
                             _body="## Sessions\n"
                                   "### 1 · first — done\ntasks: [[x]]\nkind: build\n"
                                   "### 2 · second — planned\ntasks: [[x]]\nkind: build\n"
                                   "### 3 · third — done\ntasks: [[x]]\nkind: verify\n"))
        self.t.add("x", task(title="X", description="d", area="a", type="change",
                             status="queued", parent="g"))
        p, _, _ = self.t.build()
        g = p["goals"][0]
        self.assertEqual([s["status"] for s in g["sessions"]],
                         ["done", "planned", "done"])
        self.assertEqual(g["walk"], {"total": 3, "done": 2,
                                     "next": {"n": 2, "title": "second",
                                              "status": "planned", "kind": "build",
                                              "precondition": ""}})

    def test_running_session_beats_an_earlier_planned_one(self):
        self.t.add("g", task(title="G", description="d", area="a", type="goal",
                             status="active",
                             _body="## Sessions\n"
                                   "### 1 · a — planned\ntasks: [[x]]\nkind: build\n"
                                   "### 2 · b — running\ntasks: [[x]]\nkind: build\n"))
        self.t.add("x", task(title="X", description="d", area="a", type="change",
                             status="active", parent="g"))
        p, _, _ = self.t.build()
        self.assertEqual(p["goals"][0]["walk"]["next"]["n"], 2)
        self.assertEqual(p["goals"][0]["walk"]["next"]["status"], "running")

    def test_a_dropped_session_is_drawn_but_not_counted(self):
        """`skip` is a third state and is NOT done — it must not inflate `done`."""
        self.t.add("g", task(title="G", description="d", area="a", type="goal",
                             status="queued",
                             _body="## Sessions\n"
                                   "### 1 · a — done\ntasks: [[x]]\nkind: build\n"
                                   "### 2 · b — dropped\ntasks: [[x]]\nkind: build\n"))
        self.t.add("x", task(title="X", description="d", area="a", type="change",
                             status="queued", parent="g"))
        p, _, _ = self.t.build()
        g = p["goals"][0]
        self.assertEqual(g["walk"], {"total": 1, "done": 1, "next": None})
        self.assertEqual(len(g["sessions"]), 2, "a dropped station still renders")

    def test_a_goal_with_no_sessions_is_intent(self):
        """Intent before decomposition — the absence is the fact, not a missing read."""
        self.t.add("g", task(title="G", description="d", area="a", type="goal",
                             status="queued", _body="## What\njust the idea.\n"))
        p, _, board = self.t.build()
        self.assertEqual(p["goals"][0]["walk"], {"total": 0, "done": 0, "next": None})
        self.assertIn("sessions: none yet — intent before decomposition", board.text())

    def test_a_malformed_session_heading_invents_no_station(self):
        self.t.add("g", task(title="G", description="d", area="a", type="goal",
                             status="queued",
                             _body="## Sessions\n"
                                   "### 1 · fine — done\nkind: build\n"
                                   "### two - broken heading\nkind: build\n"))
        p, _, _ = self.t.build()
        self.assertEqual([s["n"] for s in p["goals"][0]["sessions"]], [1])

    def test_an_epic_renders_under_its_parent_and_never_at_the_top(self):
        self.t.add("arc", task(title="Arc", description="d", area="a", type="goal",
                               status="queued",
                               _body="## Sessions\n### 1 · a — planned\nkind: plan\n"))
        self.t.add("epic", task(title="Epic", description="d", area="a", type="goal",
                                status="queued", parent="arc",
                                _body="## Sessions\n### 1 · e — planned\nkind: plan\n"))
        p, _, _ = self.t.build()
        self.assertEqual([g["slug"] for g in p["goals"]], ["arc"])
        child = p["goals"][0]["children"][0]
        self.assertEqual(child["slug"], "epic")
        self.assertIn("walk", child, "an epic keeps a goal's whole shape")

    def test_waiting_counts_only_live_blockers(self):
        """A blocked-by naming a CLOSED task is satisfied, not waited on."""
        self.t.add("a", task(title="A", description="d", area="a", type="change",
                             status="queued", blocked_by="gone"))
        self.t.add("b", task(title="B", description="d", area="a", type="change",
                             status="queued", blocked_by="a"))
        self.t.add("gone", task(title="Gone", description="d", area="a",
                                type="change", status="done"), done=True)
        p, _, _ = self.t.build()
        self.assertEqual((p["counts"]["ready"], p["counts"]["waiting"]), (1, 1))

    def test_bodies_are_live_only_and_lose_their_frontmatter(self):
        self.t.add("a", task(title="A", description="d", area="a", type="change",
                             status="queued", _body="## What\nthe body.\n"))
        self.t.add("old", task(title="Old", description="d", area="a", type="change",
                               status="done", _body="## What\nclosed body.\n"),
                   done=True)
        p, closed, _ = self.t.build()
        self.assertEqual(p["bodies"]["a"], "## What\nthe body.\n")
        self.assertNotIn("title: A", p["bodies"]["a"])
        self.assertNotIn("old", p["bodies"], "the chronicle rides its own route")
        self.assertEqual(closed["tasks"]["old"]["body"], "## What\nclosed body.\n")


def rows(p):
    """Every node of the payload by slug, however deep it nests."""
    out, todo = {}, list(p["goals"]) + [n for b in p["buckets"].values() for n in b] + p["watches"]
    while todo:
        n = todo.pop()
        out[n["slug"]] = n
        todo.extend(n["children"])
    return out


class WhatCanStart(unittest.TestCase):
    """Each row says what it waits on — the board page orders and dims by nothing else
    ([[board-ready-first]]). Daniel's rule: a row waits while it or a GOAL above it has an
    open blocked-by or is status: blocked."""

    def setUp(self):
        self.t = Tree()
        self.addCleanup(self.t.close)

    def add(self, slug, **fm):
        fm.setdefault("title", slug.upper())
        fm.setdefault("description", "d")
        fm.setdefault("area", "a")
        fm.setdefault("type", "change")
        fm.setdefault("status", "queued")
        self.t.add(slug, task(**fm))

    def test_an_open_blocker_is_named_and_a_closed_one_is_not(self):
        self.add("a", blocked_by="gone, b")
        self.add("b")
        self.t.add("gone", task(title="Gone", description="d", area="a", type="change",
                                status="done"), done=True)
        r = rows(self.t.build()[0])
        self.assertEqual(r["a"]["waits"], {"on": ["b"], "until": None, "blocked": False, "via": None})
        self.assertIsNone(r["b"]["waits"])

    def test_every_blocker_closed_means_it_can_start(self):
        self.add("a", blocked_by="gone")
        self.t.add("gone", task(title="Gone", description="d", area="a", type="change",
                                status="done"), done=True)
        self.assertIsNone(rows(self.t.build()[0])["a"]["waits"])

    def test_status_blocked_waits_with_nothing_to_name(self):
        """Blocked on something outside the queue — the file says what; the row says that it waits."""
        self.add("a", status="blocked")
        self.assertEqual(rows(self.t.build()[0])["a"]["waits"],
                         {"on": [], "until": None, "blocked": True, "via": None})

    def test_a_goals_wait_reaches_its_tasks_its_epics_and_theirs(self):
        self.add("blocker")
        self.add("arc", type="goal", status="blocked", blocked_by="blocker")
        self.add("t", parent="arc")
        self.add("epic", type="goal", parent="arc")
        self.add("et", parent="epic")
        r = rows(self.t.build()[0])
        self.assertEqual(r["arc"]["waits"], {"on": ["blocker"], "until": None, "blocked": True, "via": None})
        for s in ("t", "epic", "et"):
            self.assertEqual(r[s]["waits"], {"on": ["blocker"], "until": None, "blocked": True, "via": "arc"}, s)

    def test_the_nearest_goal_that_waits_is_the_one_named(self):
        self.add("x")
        self.add("y")
        self.add("arc", type="goal", blocked_by="x")
        self.add("epic", type="goal", parent="arc", blocked_by="y")
        self.add("et", parent="epic")
        self.assertEqual(rows(self.t.build()[0])["et"]["waits"],
                         {"on": ["y"], "until": None, "blocked": False, "via": "epic"})

    def test_a_row_with_its_own_blocker_names_its_own(self):
        self.add("x")
        self.add("y")
        self.add("arc", type="goal", blocked_by="x")
        self.add("t", parent="arc", blocked_by="y")
        self.assertEqual(rows(self.t.build()[0])["t"]["waits"],
                         {"on": ["y"], "until": None, "blocked": False, "via": None})

    def test_a_task_passes_no_wait_to_its_child(self):
        """element-web-outsiders is blocked by its own child: passed down, that wait would make
        the child wait on itself. Only a goal passes its wait down."""
        self.add("parent", type="investigate", status="blocked", blocked_by="child")
        self.add("child", parent="parent")
        r = rows(self.t.build()[0])
        self.assertEqual(r["parent"]["waits"], {"on": ["child"], "until": None, "blocked": True, "via": None})
        self.assertIsNone(r["child"]["waits"])

    def test_a_task_under_a_task_still_waits_on_the_goal_above_both(self):
        self.add("x")
        self.add("arc", type="goal", blocked_by="x")
        self.add("t", parent="arc")
        self.add("sub", parent="t")
        self.assertEqual(rows(self.t.build()[0])["sub"]["waits"],
                         {"on": ["x"], "until": None, "blocked": False, "via": "arc"})

    def test_ready_and_waiting_count_tasks_alone(self):
        """Goals and watches are rows, not work that starts: neither count holds them, whatever
        they wait on, and the two counts are the tasks between them."""
        self.add("x")
        self.add("arc", type="goal", blocked_by="x")
        self.add("t", parent="arc")
        self.add("w", type="watch", blocked_by="x")
        self.add("free")
        c = self.t.build()[0]["counts"]
        self.assertEqual((c["tasks"], c["ready"], c["waiting"]), (3, 2, 1))
        self.assertNotIn("blocked", c)


class ThePlan(unittest.TestCase):
    """Every planned session in order, what can start now and what waits on what
    ([[board-plan-view]]). Daniel: "i can start this now" and "this is blocked by that", never a
    time prediction — so a column counts the steps in front of a session, and nothing else: the
    sessions, and a wait the plan cannot place after other work, which is one step (Daniel,
    2026-11-26: nothing that waits sits in the first column, now)."""

    def setUp(self):
        self.t = Tree()
        self.addCleanup(self.t.close)

    def add(self, slug, **fm):
        fm.setdefault("title", slug.upper())
        fm.setdefault("description", "d")
        fm.setdefault("area", "a")
        fm.setdefault("type", "change")
        fm.setdefault("status", "queued")
        self.t.add(slug, task(**fm))

    def goal(self, slug, *sessions, **fm):
        """A goal whose sessions are (n, status, {key: value}), in file order."""
        body = "## Sessions\n" + "".join(
            f"### {n} · s{n} — {st}\n" + "".join(f"{k}: {v}\n" for k, v in keys.items())
            for n, st, keys in sessions)
        self.add(slug, type="goal", _body=body, **fm)

    def plan(self):
        return self.t.build()[0]["plan"]

    @staticmethod
    def lane(p, g):
        return next(lane for lane in p["lanes"] if lane["goal"] == g)

    def at(self, p, g):
        """Each session of G as (n, column, state)."""
        return [(s["n"], s["col"], s["state"]) for s in self.lane(p, g)["sessions"]]

    def test_a_goals_sessions_sit_one_column_after_another(self):
        self.add("x", parent="g")
        self.goal("g", (1, "done", {"tasks": "[[x]]"}), (2, "planned", {"tasks": "[[x]]"}),
                  (3, "planned", {"tasks": "[[x]]"}), (4, "dropped", {"tasks": "[[x]]"}))
        p = self.plan()
        self.assertEqual(self.at(p, "g"), [(2, 0, "ready"), (3, 1, "queued")])
        self.assertEqual(self.lane(p, "g")["state"], "ready")

    def test_a_precondition_holds_back_only_the_first_session(self):
        self.goal("g", (1, "planned", {"tasks": "[[x]]", "precondition": "a delivery"}),
                  (2, "planned", {"tasks": "[[x]]", "precondition": "another"}))
        self.add("x", parent="g")
        self.assertEqual(self.at(self.plan(), "g"), [(1, 0, "once"), (2, 1, "queued")])

    def test_a_running_session_is_first_and_in_the_first_column_whatever_waits(self):
        """At most one runs per goal (lint); whatever its goal waits on, it is being worked on."""
        self.add("blocker")
        self.add("x", parent="g")
        self.goal("g", (1, "planned", {"tasks": "[[x]]"}), (2, "running", {"tasks": "[[x]]"}),
                  status="active", blocked_by="blocker")
        p = self.plan()
        self.assertEqual(self.at(p, "g"), [(2, 0, "running"), (1, 1, "queued")])
        self.assertIsNone(self.lane(p, "g")["sessions"][0]["waits"])

    def test_a_goals_wait_holds_its_first_session_after_the_goal_it_waits_on(self):
        self.add("a1", parent="a")
        self.goal("a", (1, "planned", {"tasks": "[[a1]]"}), (2, "planned", {"tasks": "[[a1]]"}))
        self.add("b1", parent="b")
        self.goal("b", (1, "planned", {"tasks": "[[b1]]"}), (2, "planned", {"tasks": "[[b1]]"}),
                  status="blocked", blocked_by="a")
        p = self.plan()
        self.assertEqual(self.at(p, "b"), [(1, 2, "waits"), (2, 3, "queued")])
        self.assertEqual(self.lane(p, "b")["sessions"][0]["waits"],
                         {"on": ["a"], "until": None, "blocked": True, "via": None})
        self.assertEqual(p["edges"], [{"from": {"goal": "a", "n": 2}, "to": {"goal": "b", "n": 1},
                                       "soft": False}])

    def test_a_wait_through_a_goal_above_names_it(self):
        self.add("x")
        self.add("arc", type="goal", blocked_by="x")
        self.add("e1", parent="epic")
        self.goal("epic", (1, "planned", {"tasks": "[[e1]]"}), parent="arc")
        p = self.plan()
        self.assertEqual(self.at(p, "epic"), [(1, 1, "waits")])
        self.assertEqual(self.lane(p, "epic")["sessions"][0]["waits"],
                         {"on": ["x"], "until": None, "blocked": False, "via": "arc"})

    def test_a_blocker_an_earlier_session_of_the_goal_holds_is_order_not_a_wait(self):
        """boxes-stay-on-mesh #5's task waits on #4's: the goal's own order, drawn as nothing more."""
        self.add("t1", parent="g")
        self.add("t2", parent="g", blocked_by="t1")
        self.goal("g", (1, "planned", {"tasks": "[[t1]]"}), (2, "planned", {"tasks": "[[t2]]"}))
        p = self.plan()
        self.assertEqual(self.at(p, "g"), [(1, 0, "ready"), (2, 1, "queued")])
        self.assertEqual(p["edges"], [])

    def test_a_task_that_waits_on_another_goals_work_holds_its_session_and_its_goal(self):
        """quiet-hours-removed: the goal has no blocker of its own, but its first session's task
        waits on a task pi-consolidation's session holds — so the session, and the goal with it,
        waits. The board's arcs read the goal's state from here (Daniel, session 4: one rule)."""
        self.add("p1", parent="p")
        self.add("p2", parent="p")
        self.goal("p", (1, "planned", {"tasks": "[[p1]]"}), (2, "planned", {"tasks": "[[p2]]"}),
                  (3, "planned", {"tasks": "[[p1]]"}))
        self.add("q1", parent="q", blocked_by="p2")
        self.goal("q", (1, "planned", {"tasks": "[[q1]]", "precondition": "prose"}))
        p = self.plan()
        self.assertEqual(self.at(p, "q"), [(1, 2, "waits")])
        self.assertEqual(self.lane(p, "q")["state"], "waits")
        self.assertEqual(self.lane(p, "q")["sessions"][0]["waits"],
                         {"on": ["p2"], "until": None, "blocked": False, "via": None})
        self.assertIsNone(rows(self.t.build()[0])["q"]["waits"], "the goal's own row waits on nothing")

    def test_a_task_spanning_sessions_is_done_with_its_last(self):
        self.add("p1", parent="p")
        self.goal("p", (1, "planned", {"tasks": "[[p1]] (part 1 of 2)"}),
                  (2, "planned", {"tasks": "[[p1]] (part 2 of 2)"}))
        self.add("q1", parent="q", blocked_by="p1")
        self.goal("q", (1, "planned", {"tasks": "[[q1]]"}))
        p = self.plan()
        self.assertEqual(self.at(p, "q"), [(1, 2, "waits")])
        self.assertEqual([e["from"] for e in p["edges"]], [{"goal": "p", "n": 2}])

    def test_a_wait_on_work_no_session_holds_stands_one_step_in_front(self):
        """A task in no session, and a goal with no session, cannot be placed after other work —
        but the session still waits on them, says so, and sits one step after the first column,
        so the sessions after it move along. No line: nothing is drawn where the wait stands."""
        self.add("loose")
        self.add("intent", type="goal")
        self.add("q1", parent="q", blocked_by="loose")
        self.goal("q", (1, "planned", {"tasks": "[[q1]]"}), (2, "planned", {"tasks": "[[q1]]"}))
        self.add("r1", parent="r")
        self.goal("r", (1, "planned", {"tasks": "[[r1]]"}), blocked_by="intent")
        p = self.plan()
        self.assertEqual(self.at(p, "q"), [(1, 1, "waits"), (2, 2, "queued")])
        self.assertEqual(self.lane(p, "q")["sessions"][0]["waits"]["on"], ["loose"])
        self.assertEqual(self.at(p, "r"), [(1, 1, "waits")])
        self.assertEqual(p["edges"], [])
        self.assertEqual([u["goal"] for u in p["unplanned"]], ["intent"])

    def test_a_closed_blocker_is_satisfied(self):
        self.t.add("gone", task(title="Gone", description="d", area="a", type="change",
                                status="done"), done=True)
        self.add("q1", parent="q", blocked_by="gone")
        self.goal("q", (1, "planned", {"tasks": "[[q1]]", "after": "[[gone]]"}), blocked_by="gone")
        self.assertEqual(self.at(self.plan(), "q"), [(1, 0, "ready")])

    def test_a_task_blocked_with_nothing_to_name_holds_its_session_anywhere_in_the_lane(self):
        self.add("t1", parent="g")
        self.add("t2", parent="g", status="blocked")
        self.goal("g", (1, "planned", {"tasks": "[[t1]]"}), (2, "planned", {"tasks": "[[t2]]"}))
        p = self.plan()
        self.assertEqual(self.at(p, "g"), [(1, 0, "ready"), (2, 1, "waits")])
        self.assertEqual(self.lane(p, "g")["sessions"][1]["waits"],
                         {"on": [], "until": None, "blocked": True, "via": None})

    def test_a_block_by_hand_names_nothing_and_stands_one_step_in_front(self):
        """A first session whose task, or whose goal, is `status: blocked` with no blocker named
        has nothing the plan could place it after — and still never sits in the first column."""
        self.add("t1", parent="g", status="blocked")
        self.add("t2", parent="g")
        self.goal("g", (1, "planned", {"tasks": "[[t1]]"}), (2, "planned", {"tasks": "[[t2]]"}))
        self.add("h1", parent="h")
        self.goal("h", (1, "planned", {"tasks": "[[h1]]"}), status="blocked")
        p = self.plan()
        self.assertEqual(self.at(p, "g"), [(1, 1, "waits"), (2, 2, "queued")])
        self.assertEqual(self.at(p, "h"), [(1, 1, "waits")])
        for g in ("g", "h"):
            self.assertEqual(self.lane(p, g)["sessions"][0]["waits"],
                             {"on": [], "until": None, "blocked": True, "via": None}, g)
        self.assertEqual(p["edges"], [])

    def test_a_soft_after_sets_the_column_and_never_makes_a_session_wait(self):
        self.add("p1", parent="p")
        self.goal("p", (1, "planned", {"tasks": "[[p1]]"}), (2, "planned", {"tasks": "[[p1]]"}))
        self.add("q1", parent="q")
        self.add("q2", parent="q")
        self.goal("q", (1, "planned", {"tasks": "[[q1]]", "after": "[[p]]"}),
                  (2, "planned", {"tasks": "[[q2]]", "after": "[[p1]]"}))
        p = self.plan()
        self.assertEqual(self.at(p, "q"), [(1, 2, "once"), (2, 3, "queued")])
        self.assertEqual([s["after"] for s in self.lane(p, "q")["sessions"]], [["p"], ["p1"]])
        self.assertEqual({e["soft"] for e in p["edges"]}, {True})
        self.assertEqual(self.lane(p, "p")["unblocks"], [], "a soft after makes nothing wait on it")

    def test_what_an_earlier_session_carries_is_order_and_draws_once(self):
        """release-2611-upgrade's #2 to #6 each say `after: [[press-after-the-pis]]`, and a task
        spanning two sessions waits on one blocker: the first that carries it draws its line and
        waits; the rest come after the session before them."""
        self.add("p1", parent="p")
        self.goal("p", (1, "planned", {"tasks": "[[p1]]"}))
        self.add("x")
        self.add("q1", parent="q", blocked_by="x")
        self.add("q2", parent="q")
        self.goal("q", (1, "planned", {"tasks": "[[q1]] (part 1 of 2)"}),
                  (2, "planned", {"tasks": "[[q1]] (part 2 of 2)"}),
                  (3, "planned", {"tasks": "[[q2]]", "after": "[[p1]]"}),
                  (4, "planned", {"tasks": "[[q2]]", "after": "[[p1]]"}))
        p = self.plan()
        self.assertEqual(self.at(p, "q"), [(1, 1, "waits"), (2, 2, "queued"), (3, 3, "queued"),
                                           (4, 4, "queued")])
        self.assertEqual([s["after"] for s in self.lane(p, "q")["sessions"]], [[], [], ["p1"], []])
        self.assertEqual(p["edges"], [{"from": {"goal": "p", "n": 1}, "to": {"goal": "q", "n": 3},
                                       "soft": True}])

    def test_the_goals_others_wait_on_come_first_then_by_name_and_what_waits_last(self):
        self.add("a1", parent="zz-a")
        self.goal("zz-a", (1, "planned", {"tasks": "[[a1]]"}))          # two wait on it, through b
        self.add("b1", parent="mm-b")
        self.goal("mm-b", (1, "planned", {"tasks": "[[b1]]"}), blocked_by="zz-a")
        self.add("c1", parent="aa-c", blocked_by="b1")
        self.goal("aa-c", (1, "planned", {"tasks": "[[c1]]"}))
        self.add("d1", parent="kk-d")
        self.goal("kk-d", (1, "planned", {"tasks": "[[d1]]", "precondition": "prose"}))
        self.add("e1", parent="bb-e")
        self.goal("bb-e", (1, "planned", {"tasks": "[[e1]]"}))
        p = self.plan()
        self.assertEqual([(lane["goal"], lane["unblocks"]) for lane in p["lanes"]],
                         [("zz-a", ["aa-c", "mm-b"]), ("bb-e", []), ("kk-d", []),
                          ("mm-b", ["aa-c"]), ("aa-c", [])])
        self.assertEqual([lane["state"] for lane in p["lanes"]],
                         ["ready", "ready", "once", "waits", "waits"])

    def test_a_goal_whose_sessions_have_all_settled_has_a_row_with_those_never_planned(self):
        """Daniel, 2026-11-30: a goal whose every session has settled is among the goals with no
        session planned, marked so; one whose sessions were all dropped has none yet, as the tool's
        board says."""
        self.add("x", parent="g")
        self.goal("g", (1, "done", {"tasks": "[[x]]", "record": "done"}),
                  (2, "dropped", {"tasks": "[[x]]", "record": "dropped"}))
        self.add("bare", type="goal")
        self.goal("gone", (1, "dropped", {"tasks": "[[x]]", "record": "dropped"}))
        p = self.plan()
        self.assertEqual(p["lanes"], [])
        self.assertEqual(p["unplanned"], [
            {"goal": "bare", "waits": None, "settled": False, "tasks": 0, "priority": "later"},
            {"goal": "g", "waits": None, "settled": True, "tasks": 1, "priority": "later"},
            {"goal": "gone", "waits": None, "settled": False, "tasks": 0, "priority": "later"}])

    def test_a_goal_with_no_session_planned_says_what_it_holds_and_waits_on_in_the_pages_order(self):
        """What waits on nothing first, then by Daniel's priority word — a goal nested under a goal
        riding its parent's — then by name ([[board-goals-without-sessions]]). The tasks it holds
        are its own work: a task under a task under it counts, an epic's task and a watch do not."""
        self.add("dep")                                                  # open work, in no goal
        self.add("zz-front", type="goal", priority="front")
        self.add("t1", parent="zz-front")
        self.add("t2", parent="t1")                                      # its work too
        self.add("w1", parent="zz-front", type="watch")                  # a watch is no task
        self.add("mm-next", type="goal", priority="next", blocked_by="dep")
        self.add("aa-later", type="goal", priority="later")
        self.add("epic", type="goal", parent="zz-front")                 # rides front
        self.add("e1", parent="epic")                                    # the epic's, not its parent's
        self.add("kk-held", type="goal", status="blocked")
        self.add("sub", type="goal", parent="kk-held")                   # waits through it
        p = self.plan()
        rows = {u["goal"]: u for u in p["unplanned"]}
        self.assertEqual([u["goal"] for u in p["unplanned"]],
                         ["epic", "zz-front", "aa-later", "mm-next", "kk-held", "sub"])
        self.assertEqual({g: u["tasks"] for g, u in rows.items()},
                         {"epic": 1, "zz-front": 2, "aa-later": 0, "mm-next": 0, "kk-held": 0,
                          "sub": 0})
        self.assertEqual(rows["epic"]["priority"], "front")
        self.assertEqual(rows["mm-next"]["waits"],
                         {"on": ["dep"], "until": None, "blocked": False, "via": None})
        self.assertEqual(rows["sub"]["waits"],
                         {"on": [], "until": None, "blocked": True, "via": "kk-held"})
        self.assertEqual({g for g, u in rows.items() if u["waits"] is None},
                         {"epic", "zz-front", "aa-later"})

    def test_a_cycle_places_nothing_and_never_hangs(self):
        """Lint's to refuse; the collector must still finish and draw every session."""
        self.add("a1", parent="a", blocked_by="b1")
        self.goal("a", (1, "planned", {"tasks": "[[a1]]"}))
        self.add("b1", parent="b", blocked_by="a1")
        self.goal("b", (1, "planned", {"tasks": "[[b1]]", "after": "[[a]]"}))
        p = self.plan()
        self.assertEqual(sorted(lane["goal"] for lane in p["lanes"]), ["a", "b"])
        self.assertEqual({lane["state"] for lane in p["lanes"]}, {"waits"})
        # Both wait, so neither is in the first column, and the one placed through the other sits
        # one after it — never a column more: the cycle is met once and places nothing.
        self.assertEqual(sorted(s["col"] for lane in p["lanes"] for s in lane["sessions"]), [1, 2])


class WaitsForADate(unittest.TestCase):
    """A task or a goal can wait for a date (Daniel, 2026-11-26): `blocked-until: D` holds it
    until the UTC day D, and work starts on D itself. In the plan a date is one step in front of its
    session, never a column per day — nothing that waits sits in the first column, now (Daniel, the
    same evening) — and from its day the row is drawn as one that can start, nothing dimmed and
    nothing said of it. The text board draws the date as written either way: it never reads the
    clock."""

    BEFORE, ON, AFTER = bs.date(2026, 11, 26), bs.date(2026, 11, 27), bs.date(2026, 11, 28)

    def setUp(self):
        self.t = Tree()
        self.addCleanup(self.t.close)

    def add(self, slug, **fm):
        fm.setdefault("title", slug.upper())
        fm.setdefault("description", "d")
        fm.setdefault("area", "a")
        fm.setdefault("type", "change")
        fm.setdefault("status", "queued")
        self.t.add(slug, task(**fm))

    def goal(self, slug, *sessions, **fm):
        """A goal whose sessions are (n, status, {key: value}), in file order."""
        body = "## Sessions\n" + "".join(
            f"### {n} · s{n} — {st}\n" + "".join(f"{k}: {v}\n" for k, v in keys.items())
            for n, st, keys in sessions)
        self.add(slug, type="goal", _body=body, **fm)

    def on(self, day):
        return self.t.build(today=day)[0]

    @staticmethod
    def at(payload, g):
        """Each session of G as (n, column, state, waits)."""
        lane = next(lane for lane in payload["plan"]["lanes"] if lane["goal"] == g)
        return [(s["n"], s["col"], s["state"], s["waits"]) for s in lane["sessions"]]

    def test_a_date_waits_until_its_day_and_not_on_it(self):
        self.add("a", blocked_until="2026-11-27")
        before = self.on(self.BEFORE)
        self.assertEqual(rows(before)["a"]["waits"],
                         {"on": [], "until": "2026-11-27", "blocked": False, "via": None})
        self.assertEqual((before["counts"]["ready"], before["counts"]["waiting"]), (0, 1))
        for day in (self.ON, self.AFTER):
            p = self.on(day)
            self.assertIsNone(rows(p)["a"]["waits"], day)
            self.assertEqual((p["counts"]["ready"], p["counts"]["waiting"]), (1, 0), day)

    def test_a_goals_date_holds_every_task_under_it(self):
        self.add("arc", type="goal", blocked_until="2026-11-27")
        self.add("x", parent="arc")
        self.assertEqual(rows(self.on(self.BEFORE))["x"]["waits"],
                         {"on": [], "until": "2026-11-27", "blocked": False, "via": "arc"})
        self.assertIsNone(rows(self.on(self.ON))["x"]["waits"])

    def test_a_blocker_and_a_date_both_wait_and_each_ends_alone(self):
        self.add("a", blocked_by="b", blocked_until="2026-11-27")
        self.add("b")
        self.assertEqual(rows(self.on(self.BEFORE))["a"]["waits"],
                         {"on": ["b"], "until": "2026-11-27", "blocked": False, "via": None})
        self.assertEqual(rows(self.on(self.ON))["a"]["waits"],
                         {"on": ["b"], "until": None, "blocked": False, "via": None})

    def test_a_value_no_calendar_has_waits_named_as_written(self):
        """The tool's lint refuses it at the gate; one that reached the checkout anyway would
        otherwise pass in silence, and a row that can start is the claim that must be true."""
        self.add("a", blocked_until="2026-02-30")
        self.assertEqual(rows(self.on(self.AFTER))["a"]["waits"]["until"], "2026-02-30")

    def test_the_text_board_draws_the_date_as_written_come_or_not(self):
        self.add("a", blocked_by="b", blocked_until="2026-11-27")
        self.add("b")
        want = "[[a]] — a: d *(blocked-by: b)* *(blocked-until: 2026-11-27)*"
        for day in (self.BEFORE, self.AFTER):
            self.assertIn(want, self.t.build(today=day)[2].text(), day)

    def test_a_date_on_a_later_session_takes_the_column_its_order_gives(self):
        """The session before it already stands in front of it: the date adds no second step."""
        self.add("a", parent="g")
        self.add("b", parent="g", blocked_until="2026-11-27")
        self.goal("g", (1, "planned", {"tasks": "[[a]]"}), (2, "planned", {"tasks": "[[b]]"}))
        self.assertEqual(self.at(self.on(self.BEFORE), "g"), [
            (1, 0, "ready", None),
            (2, 1, "waits", {"on": [], "until": "2026-11-27", "blocked": False, "via": None})])
        self.assertEqual(self.at(self.on(self.ON), "g"),
                         [(1, 0, "ready", None), (2, 1, "queued", None)])

    def test_a_date_on_a_first_session_stands_one_step_after_now_until_its_day(self):
        """docker-lane-migration #7 and board-blocked-until #3 on 2026-11-26: a first session that
        waits for a date alone sat in the first column. It sits one after it, the session after it
        one further — and from the day, back in the first column, as one that can start."""
        self.add("a", parent="g", blocked_until="2026-11-27")
        self.add("b", parent="g")
        self.goal("g", (1, "planned", {"tasks": "[[a]]"}), (2, "planned", {"tasks": "[[b]]"}))
        self.assertEqual(self.at(self.on(self.BEFORE), "g"), [
            (1, 1, "waits", {"on": [], "until": "2026-11-27", "blocked": False, "via": None}),
            (2, 2, "queued", None)])
        for day in (self.ON, self.AFTER):
            self.assertEqual(self.at(self.on(day), "g"),
                             [(1, 0, "ready", None), (2, 1, "queued", None)], day)

    def test_a_far_date_is_one_step_never_a_column_per_day(self):
        """Daniel's "1. a": the plan counts steps, not days — a date six days out, and one months
        out, each stand one column in front of their session, as a date tomorrow does."""
        self.add("a", parent="g", blocked_until="2026-12-02")
        self.goal("g", (1, "planned", {"tasks": "[[a]]"}))
        self.add("b", parent="h", blocked_until="2027-03-01")
        self.goal("h", (1, "planned", {"tasks": "[[b]]"}))
        before = self.on(self.BEFORE)
        self.assertEqual([s[:3] for s in self.at(before, "g")], [(1, 1, "waits")])
        self.assertEqual([s[:3] for s in self.at(before, "h")], [(1, 1, "waits")])

    def test_a_goals_date_holds_its_first_session_and_then_is_gone(self):
        self.add("x", parent="g")
        self.goal("g", (1, "planned", {"tasks": "[[x]]", "precondition": "Daniel's go"}),
                  blocked_until="2026-11-27")
        before = self.on(self.BEFORE)
        lane = next(lane for lane in before["plan"]["lanes"] if lane["goal"] == "g")
        self.assertEqual(lane["state"], "waits")
        self.assertEqual(self.at(before, "g"), [
            (1, 1, "waits", {"on": [], "until": "2026-11-27", "blocked": False, "via": None})])
        # from its day the date is gone, and what is left is the precondition, prose
        self.assertEqual(self.at(self.on(self.ON), "g"), [(1, 0, "once", None)])

    def test_what_waits_on_a_dated_session_moves_with_it_and_back(self):
        self.add("d1", parent="d", blocked_until="2026-11-27")
        self.goal("d", (1, "planned", {"tasks": "[[d1]]"}))
        self.add("h1", parent="h", blocked_by="d1")
        self.goal("h", (1, "planned", {"tasks": "[[h1]]"}))
        before = self.on(self.BEFORE)
        self.assertEqual([s[:3] for s in self.at(before, "d")], [(1, 1, "waits")])
        self.assertEqual([s[:3] for s in self.at(before, "h")], [(1, 2, "waits")])
        self.assertEqual(before["plan"]["edges"], [
            {"from": {"goal": "d", "n": 1}, "to": {"goal": "h", "n": 1}, "soft": False}])
        on = self.on(self.ON)
        self.assertEqual([s[:3] for s in self.at(on, "d")], [(1, 0, "ready")])
        self.assertEqual([s[:3] for s in self.at(on, "h")], [(1, 1, "waits")])

    def test_a_task_across_sessions_says_its_date_once(self):
        self.add("t", parent="g", blocked_until="2026-11-27")
        self.goal("g", (1, "planned", {"tasks": "[[t]] (part 1 of 2)"}),
                  (2, "planned", {"tasks": "[[t]] (part 2 of 2)"}))
        self.assertEqual([s[2] for s in self.at(self.on(self.BEFORE), "g")], ["waits", "queued"])

    def test_several_dates_wait_for_the_last(self):
        self.add("a", parent="g", blocked_until="2026-11-27")
        self.add("b", parent="g", blocked_until="2026-12-02")
        self.goal("g", (1, "planned", {"tasks": "[[a]], [[b]]"}))
        self.assertEqual(self.at(self.on(self.BEFORE), "g")[0][3]["until"], "2026-12-02")
        self.assertEqual(self.at(self.on(self.ON), "g")[0][3]["until"], "2026-12-02")


class OpenTasksOverTime(unittest.TestCase):
    """The plan view's chart ([[board-open-tasks-chart]]): the tasks open at the end of each day,
    and the tasks finished as done that day — Daniel's line and bars, read from the files' own
    dates. A dropped task leaves the line and draws no bar."""

    TODAY = bs.date(2026, 11, 25)

    def setUp(self):
        self.t = Tree()
        self.addCleanup(self.t.close)

    def add(self, slug, done=False, **fm):
        fm.setdefault("title", slug.upper())
        fm.setdefault("description", "d")
        fm.setdefault("area", "a")
        fm.setdefault("type", "change")
        fm.setdefault("status", "done" if done else "queued")
        self.t.add(slug, task(**fm), done=done)

    def history(self):
        p = self.t.build(today=self.TODAY)[0]
        return p["history"], p["counts"]

    def test_a_task_is_open_from_its_opened_day_until_the_day_it_closed(self):
        self.add("a", done=True, opened="2026-11-21", closed="2026-11-23")
        h, _ = self.history()
        self.assertEqual((h["from"], h["to"]), ("2026-11-21", "2026-11-25"))
        self.assertEqual(h["open"], [1, 1, 0, 0, 0])
        self.assertEqual(h["finished"], [0, 0, 1, 0, 0])

    def test_a_live_task_is_open_to_the_runs_own_day(self):
        self.add("a", opened="2026-11-23")
        self.add("b", opened="2026-11-24")
        h, c = self.history()
        self.assertEqual(h["open"], [1, 2, 2])
        self.assertEqual(h["open"][-1], c["tasks"], "the line ends at the band's count")

    def test_a_task_closed_the_day_it_opened_draws_a_bar_and_never_the_line(self):
        """Half of all done tasks close the day they open (measured 2026-11-24); none is open at
        a day's end."""
        self.add("first", opened="2026-11-22")
        self.add("same", done=True, opened="2026-11-24", closed="2026-11-24")
        h, _ = self.history()
        self.assertEqual(h["open"], [1, 1, 1, 1])
        self.assertEqual(h["finished"], [0, 0, 1, 0])

    def test_a_dropped_task_leaves_the_line_and_draws_no_bar(self):
        self.add("gone", done=True, status="dropped", opened="2026-11-22", closed="2026-11-24")
        h, _ = self.history()
        self.assertEqual(h["open"], [1, 1, 0, 0])
        self.assertEqual(h["finished"], [0, 0, 0, 0])

    def test_goals_and_watches_are_neither_open_nor_finished(self):
        """Rows, not work — as in the band's count. A goal opened before every task does not
        start the series either."""
        self.add("arc", type="goal", opened="2026-11-01")
        self.add("w", type="watch", opened="2026-11-02")
        self.add("old-arc", done=True, type="goal", opened="2026-11-03", closed="2026-11-24")
        self.add("t", opened="2026-11-24")
        h, c = self.history()
        self.assertEqual(h["from"], "2026-11-24")
        self.assertEqual((h["open"], h["finished"]), ([1, 1], [0, 0]))
        self.assertEqual(h["open"][-1], c["tasks"])

    def test_a_date_after_the_runs_day_counts_on_it(self):
        """The tool writes UTC dates; a file dated ahead of the run is open, and finished, on the
        run's own day — never on a day the series does not have."""
        self.add("a", opened="2026-11-24")
        self.add("ahead", opened="2026-11-26")
        self.add("closed-ahead", done=True, opened="2026-11-24", closed="2026-11-26")
        h, c = self.history()
        self.assertEqual(h["to"], "2026-11-25")
        self.assertEqual(h["open"], [2, 2])
        self.assertEqual(h["finished"], [0, 1])
        self.assertEqual(h["open"][-1], c["tasks"])

    def test_a_task_the_dates_cannot_place_is_named_and_never_dropped(self):
        """`opened` is optional in the tool's form, and lint checks only a date's shape. A task the
        line cannot place is named, and the live ones still count in the band."""
        self.add("dated", opened="2026-11-24")
        self.add("undated")
        self.add("no-such-day", opened="2026-02-30")
        self.add("closed-undated", done=True, closed="2026-11-24")
        self.add("closed-before-opened", done=True, opened="2026-11-24", closed="2026-11-20")
        self.add("closed-no-close", done=True, opened="2026-11-24")
        h, c = self.history()
        self.assertEqual(h["unplaced"], [
            {"slug": "no-such-day", "live": True}, {"slug": "undated", "live": True},
            {"slug": "closed-before-opened", "live": False},
            {"slug": "closed-no-close", "live": False}, {"slug": "closed-undated", "live": False}])
        self.assertEqual(h["open"], [1, 1])
        self.assertEqual(h["open"][-1] + sum(u["live"] for u in h["unplaced"]), c["tasks"])

    def test_no_dated_task_is_an_empty_series_never_a_line_at_zero(self):
        self.add("undated")
        h, _ = self.history()
        self.assertEqual((h["from"], h["to"], h["open"], h["finished"]),
                         (None, "2026-11-25", [], []))
        self.assertEqual(h["unplaced"], [{"slug": "undated", "live": True}])


class UnreadableSource(unittest.TestCase):
    """"Could not look" is not "nothing there" — the estate's rollup lesson."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.out = os.path.join(self.dir.name, "latest.json")

    def read(self):
        with open(self.out, encoding="utf-8") as fh:
            return json.load(fh)

    def test_never_read_is_null_not_empty(self):
        rc = bs.main(["--repo", os.path.join(self.dir.name, "nope"),
                      "--output", self.out])
        self.assertEqual(rc, 0, "a bad source must not fail the unit")
        p = self.read()
        self.assertIsNone(p["collected_at"], "null says the board was NEVER read")
        self.assertIsNone(p["counts"], "zeros would read as a board with nothing on it")
        self.assertIsNone(p["history"], "an empty series would read as a queue with no past")
        self.assertIsNone(p["plan"], "an empty plan would read as nothing planned")
        self.assertIn("No such file", p["source"]["error"])

    def test_a_later_failure_keeps_the_last_good_payload(self):
        t = Tree()
        self.addCleanup(t.close)
        t.add("a", task(title="A", description="d", area="a", type="change",
                        status="queued"))
        good, _, _ = t.build()
        bs.write_json(self.out, good)

        bs.main(["--repo", os.path.join(self.dir.name, "nope"), "--output", self.out])
        p = self.read()
        self.assertEqual(p["collected_at"], good["collected_at"],
                         "collected_at must NOT move — the staleness marker is the alarm")
        self.assertEqual(p["counts"]["tasks"], 1, "the last good board is still there")
        self.assertIn("No such file", p["source"]["error"])
        self.assertIn("checked_at", p, "and the failed look is dated")

    def test_a_missing_git_degrades_the_source_line_only(self):
        """No git ⇒ no sha, and a board that still renders."""
        t = Tree()
        self.addCleanup(t.close)
        t.add("a", task(title="A", description="d", area="a", type="change",
                        status="queued"))
        p, _, _ = t.build()  # a temp dir is not a checkout
        self.assertIsNone(p["source"]["sha"])
        self.assertTrue(p["source"]["error"].startswith("git: "))
        self.assertEqual(p["counts"]["tasks"], 1)


class DetachedCheckout(unittest.TestCase):
    """The branch name, on the checkout deploy-pull actually maintains.

    ⚠ This class exists because the first landing SHIPPED THE BUG. deploy-pull pins the
    tree with `checkout --force --detach` (modules/deploy-pull.nix), so the tree is on
    no branch and `git rev-parse --abbrev-ref HEAD` answers the literal string "HEAD" —
    correctly. Nothing here asked, so the wall's source line read `HEAD 00744ec` for its
    first eleven minutes on the estate, on the one line whose whole job is naming where
    the board came from. Measured 2026-09-06 against the live hub, not reasoned about.
    """

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.repo = self.dir.name
        self.git("init", "-q", "-b", "deploy")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        with open(os.path.join(self.repo, "f"), "w") as fh:
            fh.write("x")
        self.git("add", "f")
        self.git("commit", "-qm", "one")
        self.sha = self.git("rev-parse", "HEAD")

    def git(self, *args):
        import subprocess
        return subprocess.run(("git", "-C", self.repo) + args, capture_output=True,
                              text=True, check=True).stdout.strip()

    def test_a_named_branch_is_reported_as_itself(self):
        s = bs.source_of(self.repo, "deploy")
        self.assertEqual(s["ref"], "deploy")
        self.assertEqual(s["sha"], self.sha)
        self.assertIsNone(s["error"])

    def test_a_detached_head_takes_the_declared_branch_when_it_matches(self):
        # Exactly what deploy-pull leaves behind.
        self.git("update-ref", "refs/remotes/origin/deploy", self.sha)
        self.git("checkout", "-q", "--force", "--detach", self.sha)
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), "HEAD")
        s = bs.source_of(self.repo, "deploy")
        self.assertEqual(s["ref"], "deploy", "the declared branch, verified against origin/")
        self.assertEqual(s["short"], self.sha[:7])

    def test_a_detached_head_on_some_other_sha_claims_no_branch(self):
        """The claim is VERIFIED, never asserted — otherwise it is a silent lie."""
        with open(os.path.join(self.repo, "f"), "w") as fh:
            fh.write("y")
        self.git("commit", "-qam", "two")
        other = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/deploy", self.sha)  # origin is BEHIND
        self.git("checkout", "-q", "--force", "--detach", other)
        s = bs.source_of(self.repo, "deploy")
        self.assertIsNone(s["ref"], "a tree that is not on deploy must not say 'deploy'")
        self.assertEqual(s["short"], other[:7], "…but the sha is still reported")

    def test_no_branch_given_is_not_the_string_HEAD(self):
        self.git("update-ref", "refs/remotes/origin/deploy", self.sha)
        self.git("checkout", "-q", "--force", "--detach", self.sha)
        s = bs.source_of(self.repo, None)
        self.assertIsNone(s["ref"], "'HEAD' is git's answer, not a branch name")


class Writing(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def test_identical_content_is_not_rewritten(self):
        """The write's half of the chronicle's rule; TheChronicle runs it through main."""
        p = os.path.join(self.dir.name, "closed.json")
        self.assertTrue(bs.write_json(p, {"a": 1}, only_if_changed=True))
        before = os.stat(p).st_mtime_ns
        self.assertFalse(bs.write_json(p, {"a": 1}, only_if_changed=True))
        self.assertEqual(os.stat(p).st_mtime_ns, before)
        self.assertTrue(bs.write_json(p, {"a": 2}, only_if_changed=True))

    def test_no_partial_file_survives_a_failed_write(self):
        p = os.path.join(self.dir.name, "latest.json")
        bs.write_json(p, {"ok": True})
        with self.assertRaises(TypeError):
            bs.write_json(p, {"bad": object()})
        with open(p, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"ok": True})
        leftovers = [n for n in os.listdir(self.dir.name)
                     if n.startswith(".board-stats.")]
        self.assertEqual(leftovers, [])


class TheChronicle(unittest.TestCase):
    """closed.json is written when a closed task changes, and only then.

    Until 2026-12-03 it carried the read's own time, so every read rewrote all of it — 9 MB
    on msa2 — while `write_json` was asked to skip identical text: Writing held for constant
    objects and never for what `main` wrote ([[board-chronicle-rewritten-every-run]]). So
    these run `main` itself, at two clocks five minutes apart, as the timer does.
    """

    def setUp(self):
        self.t = Tree()
        self.addCleanup(self.t.close)
        self.t.add("a", task(title="A", description="d", area="a", type="change",
                             status="done", closed="2026-12-01"), done=True)
        self.out = os.path.join(self.t.dir.name, "out", "latest.json")
        os.makedirs(os.path.dirname(self.out))
        self.closed = os.path.join(os.path.dirname(self.out), "closed.json")

    def run_at(self, minute):
        """One run of the collector with the clock at 07:<minute> UTC: (closed.json's inode
        and mtime, the line the run printed). A rewrite always lands on a new inode — the
        write is a temporary file renamed over the old one, which is still in use — so an
        equal inode is no coarse clock's doing."""
        when = datetime(2026, 12, 3, 7, minute, tzinfo=timezone.utc)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return when

        said = io.StringIO()
        with mock.patch.object(bs, "datetime", Clock), contextlib.redirect_stdout(said):
            self.assertEqual(bs.main(["--repo", self.t.dir.name, "--output", self.out]), 0)
        st = os.stat(self.closed)
        return (st.st_ino, st.st_mtime_ns), said.getvalue()

    def test_a_read_that_changed_no_closed_task_leaves_it_alone(self):
        first, said_first = self.run_at(0)
        second, said = self.run_at(5)
        self.assertEqual(second, first, "the same closed tasks, read five minutes later")
        self.assertTrue(said_first.rstrip().endswith("chronicle written"), said_first)
        self.assertTrue(said.rstrip().endswith("chronicle unchanged"), said)
        with open(self.out, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["collected_at"], "2026-12-03T07:05:00+00:00",
                             "the board itself is written at every read, its time moved")

    def test_a_closed_task_that_changed_is_written(self):
        first, _ = self.run_at(0)
        self.t.add("b", task(title="B", description="d", area="a", type="bug",
                             status="done", closed="2026-12-03"), done=True)
        second, said = self.run_at(5)
        self.assertNotEqual(second[0], first[0], "a newly closed task is written")
        self.assertTrue(said.rstrip().endswith("chronicle written"), said)
        with open(self.closed, encoding="utf-8") as fh:
            self.assertEqual(sorted(json.load(fh)["tasks"]), ["a", "b"])


class Parsing(unittest.TestCase):
    def test_frontmatter_matches_the_tools_awk(self):
        fm, body = bs.split_front_matter('---\ntitle: "Quoted"\narea: hub\n---\n\nbody\n')
        self.assertEqual(bs.fm_value(fm, "title"), "Quoted")
        self.assertEqual(bs.fm_value(fm, "area"), "hub")
        self.assertEqual(bs.fm_value(fm, "missing"), "")
        self.assertEqual(body, "\nbody\n")

    def test_a_file_without_frontmatter_reads_as_nothing(self):
        fm, body = bs.split_front_matter("# not a task\n")
        self.assertEqual(fm, [])
        self.assertEqual(bs.fm_value(fm, "title"), "")
        self.assertEqual(body, "# not a task\n")

    def test_links_in(self):
        self.assertEqual(bs.links_in("[[a]] (part 1 of 2), [[b-c]]"), ["a", "b-c"])
        self.assertEqual(bs.links_in("none here"), [])

    def test_session_keys_stop_at_the_next_heading(self):
        sessions, bad = bs.parse_sessions(
            "## Sessions\n"
            "### 1 · a — done\nkind: build\nrecord: landed\n"
            "## Log\n- kind: not a session key\n")
        self.assertEqual(bad, [])
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["keys"],
                         {"kind": "build", "record": "landed"})


if __name__ == "__main__":
    unittest.main()
