"""Unit tests for kestra-stats — no network, no curl.

Run:  python3 -m unittest discover -s hosts/msa2/kestra-stats -v
      (HUB_APP_JS must point at app/hub/site/app.js — the gate sets it, flake.nix
      `hub-collector-tests`; without it TestTheWallsNumbers FAILS rather than skips)

Pinned behaviours:
  * Kestra's date shapes land as epoch seconds with their fraction, and a stamp with no
    zone is junk rather than local time
  * the bar: a run is a lane only once it has lasted the page's LOAD_MIN_S — in flight by
    its age at this read, ended by what it took — and the number is the page's own
  * how a run ended is Kestra's word: SUCCESS green, FAILED red, WARNING green and saying
    so; KILLED, CANCELLED, RETRIED and SKIPPED hold no lap
  * one row per run: a run both reads hold is the ended one
  * a child rides its parent, and a doorbell's child draws as itself
  * ended work is bounded by time, and a page the window overran says so
  * the search speaks the `filters[...]` syntax only, with its own start bound
  * kestra-down emits a FRESH file with a degraded note, not a stale file
  * the basicAuth password never appears on the curl argv
"""

import os
import re
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import kestra_stats as ks  # noqa: E402

NOW = 1791317000.0   # 2026-10-06T20:03:20Z


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat().replace("+00:00", "Z")


def execution(rid, flow, state, began, took=None, parent=None, hand=False):
    """One execution as Kestra 1.3.37's executions/search returns it — the keys read on
    msa2 on 2026-10-06. `began` is seconds before NOW; `took` is the run's length, None
    while it is in flight. A child carries its parent in `trigger.variables.executionId`;
    a hand start has no `trigger` key at all."""
    start = NOW - began
    hist = [{"state": "CREATED", "date": iso(start)}, {"state": "RUNNING", "date": iso(start + 0.2)}]
    st = {"current": state, "startDate": iso(start), "histories": hist}
    if took is not None:
        st["endDate"] = iso(start + took)
        st["duration"] = f"PT{took}S"
        hist.append({"state": state, "date": iso(start + took)})
    rec = {"id": rid, "namespace": "manamesh", "flowId": flow, "flowRevision": 3, "state": st,
           "originalId": rid, "deleted": False, "taskRunList": [],
           "labels": [{"key": "system.from", "value": "api" if hand else "trigger"},
                      {"key": "system.correlationId", "value": parent or rid}]}
    if parent:
        rec["trigger"] = {"id": "one", "type": "io.kestra.plugin.core.flow.Subflow",
                          "variables": {"executionId": parent, "flowId": "edgewalk-artifacts",
                                        "flowRevision": 9, "namespace": "manamesh",
                                        "taskId": "one", "taskRunId": "5tr"}}
    elif not hand:
        rec["trigger"] = {"id": "hourly", "type": "io.kestra.plugin.core.trigger.Schedule",
                          "variables": {"date": iso(start), "next": iso(start + 3600),
                                        "previous": iso(start - 3600)}}
    return rec


def ended(rid, flow, state, ago, took, **kw):
    """A run that ENDED `ago` seconds before NOW after `took` seconds."""
    return execution(rid, flow, state, ago + took, took, **kw)


def lanes(in_flight=(), finished=()):
    got, notes = ks.records(list(in_flight), list(finished), NOW)
    return got, notes


class TestDates(unittest.TestCase):
    def test_offset_and_zulu_keep_their_fraction(self):
        self.assertEqual(ks.iso_to_epoch("2026-08-02T06:35:00+02:00"), 1785645300)
        self.assertEqual(ks.iso_to_epoch("2026-08-02T04:35:00Z"), 1785645300)
        self.assertAlmostEqual(ks.iso_to_epoch("2026-08-01T21:31:04.257174Z"), 1785619864.257174,
                               places=5)

    def test_junk_and_a_stamp_with_no_zone_are_no_date(self):
        self.assertIsNone(ks.iso_to_epoch(None))
        self.assertIsNone(ks.iso_to_epoch("soon"))
        # Read as local time this would be two hours off on a Europe/Berlin box, silently.
        self.assertIsNone(ks.iso_to_epoch("2026-08-02T04:35:00"))


class TestParseRun(unittest.TestCase):
    def test_a_scheduled_run_gives_its_six_facts(self):
        got = ks.parse_run(execution("6NvEplTg", "taskmesh-sync", "SUCCESS", 200, 30.4))
        self.assertEqual({k: got[k] for k in ("id", "flow", "state", "parent")},
                         {"id": "6NvEplTg", "flow": "taskmesh-sync", "state": "SUCCESS",
                          "parent": None})
        self.assertAlmostEqual(got["start"], NOW - 200, places=3)
        self.assertAlmostEqual(got["end"], NOW - 169.6, places=3)

    def test_a_child_names_the_run_that_started_it(self):
        got = ks.parse_run(execution("3uck9CAB", "edgewalk-archive-one", "RUNNING", 90,
                                     parent="G519cQuQ"))
        self.assertEqual(got["parent"], "G519cQuQ")
        self.assertIsNone(got["end"])

    def test_a_hand_start_has_no_trigger_and_no_parent(self):
        raw = execution("3Q7FucCC", "taskmesh-smoke", "SUCCESS", 60, 5.3, hand=True)
        self.assertNotIn("trigger", raw)
        self.assertIsNone(ks.parse_run(raw)["parent"])

    def test_what_cannot_be_read_is_none_never_a_guess(self):
        good = execution("a", "f", "RUNNING", 10)
        for broken in ("a run", None, {},
                       {**good, "id": ""}, {**good, "id": 7}, {**good, "flowId": None},
                       {**good, "state": "RUNNING"}, {**good, "state": {"current": "RUNNING"}},
                       {**good, "state": {**good["state"], "startDate": "yesterday"}},
                       {**good, "state": {**good["state"], "current": None}}):
            self.assertIsNone(ks.parse_run(broken), broken)
        # A trigger this collector cannot read is a run with no parent, not an unread run.
        self.assertIsNone(ks.parse_run({**good, "trigger": "schedule"})["parent"])
        self.assertIsNone(ks.parse_run({**good, "trigger": {"variables": ["x"]}})["parent"])


class TestTheBar(unittest.TestCase):
    """A run counts as load once it has lasted LOAD_MIN_S — and not one second sooner."""

    def test_a_run_in_flight_is_a_lane_once_it_is_a_minute_old_at_this_read(self):
        got, notes = lanes([execution("young", "taskmesh-sync", "RUNNING", 59),
                            execution("old", "edgewalk-artifacts", "RUNNING", 60)])
        self.assertEqual(notes, [])
        self.assertEqual(got, [{"id": "kestra/old", "host": "msa2",
                                "label": "kestra · edgewalk-artifacts",
                                "acts": [{"name": "run", "st": "on", "since": int(NOW - 60)}]}])

    def test_a_run_that_ended_is_a_lap_when_it_took_a_minute(self):
        """The two real syncs either side of the bar: 59.6 s on 2026-09-30, 60.6 s on 10-02.
        Compared on the fraction — truncated to whole seconds the first reads as 60."""
        got, _ = lanes(finished=[ended("under", "taskmesh-sync", "SUCCESS", 50, 59.597004),
                                 ended("over", "taskmesh-sync", "SUCCESS", 50, 60.6)])
        self.assertEqual([j["id"] for j in got], ["kestra/over"])

    def test_every_state_in_flight_is_the_work_in_flight(self):
        states = ("CREATED", "QUEUED", "RUNNING", "PAUSED", "RESTARTED", "RETRYING", "KILLING",
                  "BREAKPOINT")
        got, _ = lanes([execution(f"r{n}", f"flow-{s.lower()}", s, 100 + n)
                        for n, s in enumerate(states)])
        self.assertEqual(len(got), len(states))
        self.assertTrue(all(j["acts"] == [{"name": "run", "st": "on", "since": j["acts"][0]["since"]}]
                            and "ended" not in j for j in got))


class TestHowItEnded(unittest.TestCase):
    """Kestra's own word, and the four endings that are no verdict."""

    def test_success_is_green_and_ships_no_prose(self):
        got, _ = lanes(finished=[ended("ok", "wall-probe", "SUCCESS", 60, 75)])
        self.assertEqual(got, [{"id": "kestra/ok", "host": "msa2", "label": "kestra · wall-probe",
                                "acts": [{"name": "run", "st": "done"}],
                                "ended": int(NOW - 60)}])

    def test_failed_is_red(self):
        got, _ = lanes(finished=[ended("bad", "exec-heartbeat", "FAILED", 45, 71.1)])
        self.assertEqual(got[0]["acts"], [{"name": "run", "st": "bad"}])
        self.assertEqual(got[0]["ended"], int(NOW - 45))
        self.assertNotIn("note", got[0])

    def test_warning_is_green_and_says_so(self):
        got, _ = lanes(finished=[ended("warn", "edgewalk-archive-one", "WARNING", 50, 729)])
        self.assertEqual(got[0]["acts"], [{"name": "run", "st": "done"}])
        self.assertEqual(got[0]["note"], "done, with warnings")

    def test_killed_cancelled_retried_and_skipped_hold_no_lap(self):
        """The four are NAMED here, never read from the collector's own list: asked of
        `ks.NO_VERDICT`, this test went on passing with KILLED moved out of it and drawn
        red (found by making that move on purpose, 2026-10-06)."""
        for state in ("KILLED", "CANCELLED", "RETRIED", "SKIPPED"):
            got, notes = lanes(finished=[ended("x", "edgewalk-artifacts", state, 40, 3068)])
            self.assertEqual((got, notes), ([], []), state)

    def test_a_run_stays_on_the_wire_five_minutes_and_not_a_second_more(self):
        got, _ = lanes(finished=[ended("in", "a", "SUCCESS", ks.FINISHED_KEEP_S - 1, 90),
                                 ended("out", "b", "SUCCESS", ks.FINISHED_KEEP_S, 90)])
        self.assertEqual([j["id"] for j in got], ["kestra/in"])

    def test_the_end_is_kestras_stamp_whenever_this_collector_looked(self):
        """Work that ended while nobody watched: the stamp is the run's own, four minutes
        back, and the wall holds what is left of its lap — nothing."""
        got, _ = lanes(finished=[ended("late", "wall-probe", "SUCCESS", 240, 75)])
        self.assertEqual(got[0]["ended"], int(NOW - 240))


class TestOneRowPerRun(unittest.TestCase):
    def test_a_run_both_reads_hold_is_the_ended_one(self):
        """It closed between the two reads. One record, and it is the lap."""
        got, _ = lanes([execution("same", "wall-probe", "RUNNING", 76)],
                       [ended("same", "wall-probe", "SUCCESS", 1, 75)])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["ended"], int(NOW - 1))
        self.assertEqual(got[0]["acts"], [{"name": "run", "st": "done"}])

    def test_a_run_killed_between_the_reads_draws_nothing(self):
        got, _ = lanes([execution("same", "edgewalk-artifacts", "KILLING", 600)],
                       [ended("same", "edgewalk-artifacts", "KILLED", 1, 599)])
        self.assertEqual(got, [])

    def test_lanes_keep_their_order_whatever_order_kestra_answers_in(self):
        """Oldest start first, so a lane keeps its place on the wall from tick to tick —
        and when it turns from running to ended."""
        a = execution("a", "first", "RUNNING", 900)
        b = ended("b", "second", "SUCCESS", 10, 400)
        c = execution("c", "third", "RUNNING", 100)
        want = ["kestra/a", "kestra/b", "kestra/c"]
        self.assertEqual([j["id"] for j in lanes([a, c], [b])[0]], want)
        self.assertEqual([j["id"] for j in lanes([c, a], [b])[0]], want)

    def test_an_entry_that_cannot_be_read_is_counted_and_said(self):
        got, notes = lanes([execution("ok", "f", "RUNNING", 100), "junk"],
                           [{"id": "x"}, execution("no-end", "g", "SUCCESS", 100)])
        self.assertEqual([j["id"] for j in got], ["kestra/ok"])
        self.assertEqual(notes, ["3 runs could not be read and drew nothing"])
        _, one = lanes(["junk"])
        self.assertEqual(one, ["1 run could not be read and drew nothing"])


class TestAChildRidesItsParent(unittest.TestCase):
    """The archive of 2026-08-11: `edgewalk-artifacts` ran 05:00:01–05:32:32 with three
    `edgewalk-archive-one` children inside it, one after another."""

    def test_while_the_parent_runs_its_children_are_its_lane(self):
        got, _ = lanes([execution("P", "edgewalk-artifacts", "RUNNING", 1300),
                        execution("c3", "edgewalk-archive-one", "RUNNING", 80, parent="P")],
                       [ended("c1", "edgewalk-archive-one", "WARNING", 565, 730, parent="P"),
                        ended("c2", "edgewalk-archive-one", "WARNING", 80, 485, parent="P")])
        self.assertEqual([j["label"] for j in got], ["kestra · edgewalk-artifacts"])

    def test_while_the_parent_holds_its_lap_so_do_they(self):
        got, _ = lanes(finished=[ended("P", "edgewalk-artifacts", "SUCCESS", 30, 1950),
                                 ended("c3", "edgewalk-archive-one", "WARNING", 31, 729,
                                       parent="P")])
        self.assertEqual([j["id"] for j in got], ["kestra/P"])

    def test_a_doorbells_child_draws_as_itself(self):
        """`edgewalk-artifacts-hook` answers GitLab in 0.4 s and its child archives for
        minutes: the parent is under the bar, so the child is the work."""
        got, _ = lanes([execution("kid", "edgewalk-artifacts", "RUNNING", 130, parent="bell")],
                       [ended("bell", "edgewalk-artifacts-hook", "SUCCESS", 129.6, 0.4)])
        self.assertEqual([j["id"] for j in got], ["kestra/kid"])

    def test_a_child_whose_parent_neither_read_holds_draws_as_itself(self):
        got, _ = lanes([execution("kid", "media-rescan", "RUNNING", 130, parent="long-gone")])
        self.assertEqual([j["id"] for j in got], ["kestra/kid"])

    def test_a_killed_parents_children_do_not_surface_when_it_leaves(self):
        """The parent holds no lap — and its child must not appear as one of its own, a
        lane nobody saw running."""
        got, _ = lanes(finished=[ended("P", "edgewalk-artifacts", "KILLED", 20, 3068),
                                 ended("c", "edgewalk-archive-one", "SUCCESS", 25, 600,
                                       parent="P")])
        self.assertEqual(got, [])

    def test_a_grandchild_rides_too(self):
        got, _ = lanes([execution("G", "top", "RUNNING", 900),
                        execution("P", "middle", "RUNNING", 800, parent="G"),
                        execution("c", "leaf", "RUNNING", 700, parent="P")])
        self.assertEqual([j["id"] for j in got], ["kestra/G"])


class TestWindowOverrun(unittest.TestCase):
    """Ended work is bounded by time; the page is only a guard, and it says when it bit."""

    def page(self, oldest_ago):
        return ([ended(f"r{n}", "media-rescan", "CANCELLED", 1 + n * 0.1, 0.1)
                 for n in range(ks.FINISHED_PAGE - 1)]
                + [ended("oldest", "media-rescan", "CANCELLED", oldest_ago, 0.1)])

    def test_a_short_page_holds_everything(self):
        self.assertFalse(ks.window_overrun(self.page(10)[1:], NOW))
        self.assertFalse(ks.window_overrun([], NOW))

    def test_a_full_page_that_reaches_past_the_window_holds_everything_inside_it(self):
        self.assertFalse(ks.window_overrun(self.page(ks.FINISHED_KEEP_S), NOW))

    def test_a_full_page_all_inside_the_window_left_something_out(self):
        self.assertTrue(ks.window_overrun(self.page(ks.FINISHED_KEEP_S - 1), NOW))

    def test_a_last_entry_it_cannot_date_is_not_read_as_outside(self):
        self.assertTrue(ks.window_overrun(self.page(10)[:-1] + ["junk"], NOW))


class TestSearchPath(unittest.TestCase):
    def test_it_speaks_the_filters_syntax_and_names_its_own_start_bound(self):
        path = ks.search_path(("SUCCESS", "FAILED"), 50, "state.endDate:desc")
        self.assertEqual(path, "/api/v1/executions/search"
                               "?filters[state][IN]=SUCCESS,FAILED"
                               "&filters[startDate][GREATER_THAN_OR_EQUAL_TO]=2020-01-01T00%3A00%3A00Z"
                               "&size=50&sort=state.endDate:desc")

    def test_no_older_parameter_rides_beside_it(self):
        """Measured 2026-10-06: `flowId=` beside a `filters[...]` was dropped in silence."""
        for states, size, sort in ((ks.IN_FLIGHT, ks.IN_FLIGHT_PAGE, "state.startDate:asc"),
                                   (ks.TERMINAL, ks.FINISHED_PAGE, "state.endDate:desc")):
            path = ks.search_path(states, size, sort)
            self.assertIsNone(re.search(r"[?&](state|flowId|namespace|timeRange|startDate|endDate)=",
                                        path), path)
            self.assertNotIn("duration", path)   # it orders the text: PT1M11S below PT2S

    def test_the_two_lists_are_kestras_fifteen_states_each_named_once(self):
        """Which state is asked for in which search is the whole of what the wall can see:
        a state in neither is a run nobody reads, and one in the wrong list is work in
        flight asked for as ended. So each list is pinned by name."""
        both = ks.IN_FLIGHT + ks.TERMINAL
        self.assertEqual(len(both), len(set(both)))
        self.assertEqual(set(ks.IN_FLIGHT), {"CREATED", "QUEUED", "RUNNING", "PAUSED",
                                             "RESTARTED", "RETRYING", "KILLING", "BREAKPOINT"})
        self.assertEqual(set(ks.VERDICT), {"SUCCESS", "WARNING", "FAILED"})
        self.assertEqual(set(ks.NO_VERDICT), {"KILLED", "CANCELLED", "RETRIED", "SKIPPED"})
        self.assertEqual(ks.TERMINAL, tuple(ks.VERDICT) + ks.NO_VERDICT)


class TestFetch(unittest.TestCase):
    def test_password_travels_on_stdin_not_argv(self):
        seen = {}

        def fake_run(cmd, input=None, capture_output=None, text=None, timeout=None):
            seen["cmd"], seen["stdin"] = cmd, input
            return subprocess.CompletedProcess(cmd, 0, stdout="{}\n200", stderr="")

        with mock.patch.object(ks.subprocess, "run", side_effect=fake_run):
            ks.fetch("https://k", "k:443:1.2.3.4", "u", 'p"w', "/api")
        self.assertNotIn('p"w', " ".join(seen["cmd"]))
        self.assertIn('user = "u:p\\"w"', seen["stdin"])
        # Without -g curl reads the search's `filters[…]` as a glob and refuses the URL.
        self.assertIn("-g", seen["cmd"])

    def test_curl_failure_raises_kestra_error(self):
        def fake_run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 6, stdout="", stderr="could not resolve")
        with mock.patch.object(ks.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(ks.KestraError):
                ks.fetch("https://k", "k:443:1.2.3.4", "u", "p", "/api")

    def test_http_error_body_is_not_mistaken_for_json(self):
        """Without -f, a 500 arrives as a body: it must raise, not parse as data — and the
        note names the endpoint, not the whole query."""
        def fake_run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, stdout='{"m":"nope"}\n422', stderr="")
        with mock.patch.object(ks.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(ks.KestraError) as ctx:
                ks.fetch("https://k", "k:443:1.2.3.4", "u", "p",
                         ks.search_path(ks.TERMINAL, 50, "state.endDate:desc"))
        self.assertEqual(str(ctx.exception), "HTTP 422 on /api/v1/executions/search")


class TestSearch(unittest.TestCase):
    ARGS = ("https://k", "k:443:1.2.3.4", "u", "p", ks.IN_FLIGHT, 20, "state.startDate:asc")

    def test_a_page_and_how_many_match(self):
        doc = {"results": [execution("a", "f", "RUNNING", 5)], "total": 31}
        with mock.patch.object(ks, "fetch", return_value=doc):
            self.assertEqual(ks.search(*self.ARGS), (doc["results"], 31))
        with mock.patch.object(ks, "fetch", return_value={"results": doc["results"]}):
            self.assertEqual(ks.search(*self.ARGS), (doc["results"], 1))

    def test_an_answer_without_a_results_list_is_not_an_empty_one(self):
        for doc in ({}, {"results": None}, {"results": {"a": 1}}, [], "ok"):
            with mock.patch.object(ks, "fetch", return_value=doc):
                with self.assertRaises(ks.KestraError):
                    ks.search(*self.ARGS)


class TestSnapshot(unittest.TestCase):
    ENV = {"KESTRA_URL": "https://k", "KESTRA_RESOLVE": "k:443:1.2.3.4",
           "KESTRA_USER": "u", "KESTRA_PASSWORD": "p"}

    def snap(self, answers):
        calls = []

        def fake_search(base, resolve, user, password, states, size, sort):
            calls.append((states, size, sort))
            got = answers[len(calls) - 1]
            if isinstance(got, Exception):
                raise got
            return got

        with mock.patch.dict(ks.os.environ, self.ENV), \
             mock.patch.object(ks, "search", side_effect=fake_search):
            return ks.snapshot(NOW), calls

    def test_it_asks_for_the_runs_in_flight_first_and_the_ended_ones_second(self):
        """The order is the one-row-per-run rule: asked the other way round, a run that
        closes between the reads is in neither."""
        snap, calls = self.snap([([], 0), ([], 0)])
        self.assertEqual(calls, [(ks.IN_FLIGHT, ks.IN_FLIGHT_PAGE, "state.startDate:asc"),
                                 (ks.TERMINAL, ks.FINISHED_PAGE, "state.endDate:desc")])
        self.assertEqual(snap, {"schema": "kestra-stats/v2", "collected_at": "2026-10-06T20:03:20Z",
                                "jobs": [], "degraded": []})

    def test_the_lanes_of_one_tick(self):
        snap, _ = self.snap([([execution("P", "edgewalk-artifacts", "RUNNING", 700),
                               execution("s", "taskmesh-sync", "RUNNING", 20)], 2),
                             ([ended("w", "wall-probe", "FAILED", 30, 75),
                               ended("g", "gmail-sort", "SUCCESS", 100, 2.4)], 89081)])
        self.assertEqual([(j["label"], j["acts"][0]["st"]) for j in snap["jobs"]],
                         [("kestra · edgewalk-artifacts", "on"), ("kestra · wall-probe", "bad")])
        self.assertEqual(snap["degraded"], [])

    def test_kestra_down_is_fresh_and_degraded_not_stale(self):
        snap, _ = self.snap([ks.KestraError("curl exit 7")])
        self.assertEqual(snap["jobs"], [])
        self.assertEqual(snap["degraded"], ["curl exit 7"])
        self.assertEqual(snap["collected_at"], "2026-10-06T20:03:20Z")

    def test_a_second_read_that_fails_draws_nothing_rather_than_half(self):
        """In flight was read and ended was not: a lane drawn from the first alone could be
        a run that has already ended."""
        snap, _ = self.snap([([execution("P", "edgewalk-artifacts", "RUNNING", 700)], 1),
                             ks.KestraError("HTTP 500 on /api/v1/executions/search")])
        self.assertEqual(snap["jobs"], [])
        self.assertEqual(snap["degraded"], ["HTTP 500 on /api/v1/executions/search"])

    def test_more_in_flight_than_a_page_holds_says_so(self):
        flying = [execution(f"r{n}", "burst", "RUNNING", 100 + n) for n in range(ks.IN_FLIGHT_PAGE)]
        snap, _ = self.snap([(flying, ks.IN_FLIGHT_PAGE + 3), ([], 0)])
        self.assertEqual(len(snap["jobs"]), ks.IN_FLIGHT_PAGE)
        self.assertEqual(snap["degraded"], ["more than 20 runs in flight — the newest are not read"])

    def test_a_burst_that_overran_the_window_says_so(self):
        burst = [ended(f"r{n}", "media-rescan", "CANCELLED", 1 + n * 0.1, 0.1)
                 for n in range(ks.FINISHED_PAGE)]
        snap, _ = self.snap([([], 0), (burst, 89081)])
        self.assertEqual(snap["degraded"],
                         ["more than 50 runs ended in 5 min — the oldest are not drawn"])


class TestTheWallsNumbers(unittest.TestCase):
    """The two numbers this collector shares with the wall, checked against the wall's own
    file — the page in the sandbox, failing rather than skipping without it (the
    $GPUQUEUE_PY rule): a copy nothing compares is a copy that drifts in silence."""

    def page(self):
        path = os.environ.get("HUB_APP_JS", "")
        self.assertTrue(path and os.path.isfile(path), "HUB_APP_JS must point at app/hub/site/app.js")
        with open(path) as fh:
            return fh.read()

    def test_the_bar_for_load_is_the_pages_own(self):
        """A contract record reaches the wall with no page code to judge it, so this
        collector applies the bar — with the page's number, or a flow and a timer would
        count as load at different lengths."""
        m = re.search(r"^const LOAD_MIN_S = (\d+);", self.page(), re.M)
        self.assertIsNotNone(m, "app.js no longer declares LOAD_MIN_S as a plain number")
        self.assertEqual(ks.LOAD_MIN_S, int(m.group(1)))

    def test_an_ended_run_stays_on_the_wire_longer_than_the_walls_lap(self):
        """ADR-0081's amendment: the wall owns the length (DONE_LAP_S), a producer keeps its
        finished record on the wire at least that long plus one of its ticks. A minute and
        a half of room: this collector runs 55 s after its last run ended, give or take
        its timer's ten (kestra-stats.nix, `OnUnitInactiveSec` and `AccuracySec`)."""
        m = re.search(r"^const DONE_LAP_S = (\d+) \* (\d+);", self.page(), re.M)
        self.assertIsNotNone(m, "app.js no longer declares DONE_LAP_S as `a * b`")
        self.assertGreaterEqual(ks.FINISHED_KEEP_S, int(m.group(1)) * int(m.group(2)) + 90)


if __name__ == "__main__":
    unittest.main()
