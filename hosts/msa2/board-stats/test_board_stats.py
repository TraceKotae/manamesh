#!/usr/bin/env python3
"""board-stats unit tests — every pinned behaviour is a way the wall could lie.

The board's own agreement with `tools/tasks.sh list` is asserted elsewhere and against
the REAL tree (checks.board-stats-agreement in flake.nix); what lives here is the
shapes that tree does not currently contain, or contains only once — an unreadable
source, a walk that is not a prefix, a malformed session heading, a goal with no
sessions at all. A branch that has never executed is unshipped code.
"""

import json
import os
import sys
import tempfile
import unittest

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
        return bs.build(self.dir.name, self.tasks, today=today)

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
        self.assertEqual(r["a"]["waits"], {"on": ["b"], "blocked": False, "via": None})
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
                         {"on": [], "blocked": True, "via": None})

    def test_a_goals_wait_reaches_its_tasks_its_epics_and_theirs(self):
        self.add("blocker")
        self.add("arc", type="goal", status="blocked", blocked_by="blocker")
        self.add("t", parent="arc")
        self.add("epic", type="goal", parent="arc")
        self.add("et", parent="epic")
        r = rows(self.t.build()[0])
        self.assertEqual(r["arc"]["waits"], {"on": ["blocker"], "blocked": True, "via": None})
        for s in ("t", "epic", "et"):
            self.assertEqual(r[s]["waits"], {"on": ["blocker"], "blocked": True, "via": "arc"}, s)

    def test_the_nearest_goal_that_waits_is_the_one_named(self):
        self.add("x")
        self.add("y")
        self.add("arc", type="goal", blocked_by="x")
        self.add("epic", type="goal", parent="arc", blocked_by="y")
        self.add("et", parent="epic")
        self.assertEqual(rows(self.t.build()[0])["et"]["waits"],
                         {"on": ["y"], "blocked": False, "via": "epic"})

    def test_a_row_with_its_own_blocker_names_its_own(self):
        self.add("x")
        self.add("y")
        self.add("arc", type="goal", blocked_by="x")
        self.add("t", parent="arc", blocked_by="y")
        self.assertEqual(rows(self.t.build()[0])["t"]["waits"],
                         {"on": ["y"], "blocked": False, "via": None})

    def test_a_task_passes_no_wait_to_its_child(self):
        """element-web-outsiders is blocked by its own child: passed down, that wait would make
        the child wait on itself. Only a goal passes its wait down."""
        self.add("parent", type="investigate", status="blocked", blocked_by="child")
        self.add("child", parent="parent")
        r = rows(self.t.build()[0])
        self.assertEqual(r["parent"]["waits"], {"on": ["child"], "blocked": True, "via": None})
        self.assertIsNone(r["child"]["waits"])

    def test_a_task_under_a_task_still_waits_on_the_goal_above_both(self):
        self.add("x")
        self.add("arc", type="goal", blocked_by="x")
        self.add("t", parent="arc")
        self.add("sub", parent="t")
        self.assertEqual(rows(self.t.build()[0])["sub"]["waits"],
                         {"on": ["x"], "blocked": False, "via": "arc"})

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
        """The chronicle's ETag must not churn — 2.4 MB re-downloaded per five minutes."""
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
