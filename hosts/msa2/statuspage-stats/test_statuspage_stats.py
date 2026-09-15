"""Unit tests for statuspage-stats — no network.

Run:  python3 -m unittest discover -s hosts/msa2/statuspage-stats -v

The fixtures are NetBird's own payloads, captured from status.netbird.io on 2026-09-15
during the management-service outage and trimmed: the live incident exactly as
summary.json served it, and five resolved incidents from incidents.json whose walks
are the real shapes — one that starts at `identified`, one that jumps investigating →
resolved, one that repeats `identified`.

Every pinned behaviour is a way this collector could lie to the wall, or cost more than
Daniel asked for:
  * ⭐ a request to the vendor while Gatus is green ("No need to check if everything is
    green", Daniel 2026-09-15)
  * a lane that outlives the red, because a green run left the old payload standing
  * an unreadable page drawn as an all-clear — or a single blip closing a lane and
    spawning it again a poll later
  * a lap for a resolution that happened long ago, or for an incident that was withdrawn
  * a walk that skipped a station, went back one, or repeated one, drawn wrong
  * an incident status that is not a station, silently mapped onto one
  * a component lane repeating an open incident
  * a truncated body or a corrupt state file crashing the run instead of reading as unread
"""

import copy
import http.client
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import statuspage_stats as sp  # noqa: E402

PAGE, URL, GATUS = "netbird", "https://status.netbird.io", "http://100.94.182.150:8080/api/v1"
GATUS_PATH = "/endpoints/statuses?page=1&pageSize=1"
SUMMARY_PATH, HISTORY_PATH = "/api/v2/summary.json", "/api/v2/incidents.json"

LIVE_ID = "01M2J1BVS7WZFECJCZ3HBKYPWB"
LIVE = {  # summary.json, 2026-09-15T08:17Z — verbatim but for the body text
    "id": LIVE_ID, "name": "Unavailability of Management service", "status": "investigating",
    "impact": "major", "created_at": "2026-09-15T08:01:36Z", "updated_at": "2026-09-15T08:01:36Z",
    "shortlink": None, "components": None,
    "incident_updates": [{"id": "u1", "incident_id": LIVE_ID, "status": "investigating",
                          "body": "We are currently investigating…",
                          "created_at": "2026-09-15T08:01:36Z", "updated_at": "2026-09-15T08:01:36Z",
                          "display_at": "2026-09-15T08:01:36Z"}],
}


def _updates(*walk):
    """Newest-first, the way the vendor lists them: (status, created_at) pairs."""
    return [{"status": s, "created_at": at} for s, at in walk]


GEO = {"id": "01M2GTXJX7JKEF6PCBV0SE8P3X", "name": "Geolocation DB downloads unavailable",
       "status": "resolved", "impact": "minor", "incident_updates": _updates(
           ("resolved", "2026-09-14T21:50:02Z"), ("monitoring", "2026-09-14T21:31:50Z"),
           ("identified", "2026-09-14T20:49:42Z"))}
SIGNAL = {"id": "01KZSV9FP16HS1V1HHMW9A8AFJ", "name": "Signal service outage",
          "status": "resolved", "impact": "major", "incident_updates": _updates(
              ("resolved", "2026-08-12T02:37:48Z"), ("monitoring", "2026-08-12T02:32:25Z"),
              ("identified", "2026-08-12T02:28:00Z"), ("investigating", "2026-08-12T02:02:16Z"))}
DASHBOARD = {"id": "01KZE64QKGDE9EGKTN0X4N3439", "name": "Dashboard unavailable",
             "status": "resolved", "impact": "major", "incident_updates": _updates(
                 ("resolved", "2026-08-07T13:24:58Z"), ("investigating", "2026-08-07T13:21:02Z"))}
MGMT = {"id": "01KT182B1SNX14Y7NTTVX7BJWZ", "name": "Management service instability",
        "status": "resolved", "impact": "major", "incident_updates": _updates(
            ("resolved", "2026-06-01T12:37:30Z"), ("monitoring", "2026-06-01T11:07:48Z"),
            ("identified", "2026-06-01T10:49:19Z"), ("identified", "2026-06-01T09:42:11Z"),
            ("investigating", "2026-06-01T09:26:04Z"))}


def component(name, status, cid=None):
    return {"id": cid or f"c-{name.split()[0].lower()}", "name": name, "status": status,
            "group_id": None, "group": None, "only_show_if_degraded": None}


# Every component healthy: the lap tests are about incidents, and today's partial outage
# would add a component lane to each of them the moment no incident is open.
ALL_OK = [component("Management Service", "operational", "01K6EBK812MSTFNEESV0HEYNH0")]

COMPONENTS = [component("Dashboard Service", "operational"),
              component("Relay Service", "operational"),
              component("Signal Service", "operational"),
              component("Management Service", "partial_outage", "01K6EBK812MSTFNEESV0HEYNH0")]


def summary(incidents=(), components=COMPONENTS):
    return {"page": {"id": "p", "name": "NetBird", "url": URL},
            "status": {"indicator": "major", "description": "Partial System Outage"},
            "incidents": [copy.deepcopy(i) for i in incidents],
            "components": copy.deepcopy(list(components))}


def history(*incidents):
    return {"page": {"id": "p"}, "incidents": [copy.deepcopy(i) for i in incidents]}


def gatus(*oks):
    return [{"name": f"row{i}", "group": "g", "key": f"g_row{i}",
             "results": [{"success": ok, "timestamp": "2026-09-15T08:00:00Z"}]}
            for i, ok in enumerate(oks)]


E = sp._epoch
T_LIVE = E("2026-09-15T08:01:36Z")
NOW = E("2026-09-15T08:17:21Z")


class Fetch:
    """URL suffix → document or exception; every call is recorded, and an unexpected URL
    fails the test rather than returning something plausible."""

    def __init__(self, **routes):
        self.routes = {{"gatus": GATUS_PATH, "summary": SUMMARY_PATH,
                        "history": HISTORY_PATH}[k]: v for k, v in routes.items()}
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        for suffix, v in self.routes.items():
            if url.endswith(suffix):
                if isinstance(v, Exception):
                    raise v
                return copy.deepcopy(v)
        raise AssertionError(f"unexpected fetch: {url}")

    def asked_vendor(self):
        return [c for c in self.calls if c.startswith(URL)]


def parsed(raw):
    return sp.parse_incident(raw)


class TestEpoch(unittest.TestCase):
    def test_zulu_offset_millis(self):
        self.assertEqual(E("2026-08-02T17:00:00Z"), 1785690000)
        self.assertEqual(E("2026-08-02T19:00:00+02:00"), 1785690000)
        self.assertEqual(E("2026-08-02T17:00:00.498Z"), 1785690000)

    def test_not_a_moment(self):
        self.assertIsNone(E(None))
        self.assertIsNone(E("later"))
        self.assertIsNone(E("2026-08-02T17:00:00"))   # no zone: not a moment


class TestGatusVerdict(unittest.TestCase):
    def verdict(self, doc):
        return sp.gatus_verdict(GATUS, Fetch(gatus=doc))

    def test_one_latest_failure_is_red(self):
        v = self.verdict(gatus(True, False, True))
        self.assertEqual(v, {"verdict": "red", "red": ["g_row1"]})

    def test_all_latest_success_is_green(self):
        self.assertEqual(self.verdict(gatus(True, True))["verdict"], "green")

    def test_a_result_without_success_is_red(self):
        # The press's own reading (`not results[-1].get("success")`): absent is not a pass.
        doc = gatus(True)
        doc[0]["results"][0].pop("success")
        self.assertEqual(self.verdict(doc)["verdict"], "red")

    def test_rows_without_results_do_not_vote(self):
        doc = gatus(True) + [{"key": "new_row", "results": []}]
        self.assertEqual(self.verdict(doc)["verdict"], "green")

    def test_no_result_anywhere_is_unread_not_green(self):
        doc = [{"key": "a", "results": []}, {"key": "b", "results": []}]
        self.assertEqual(self.verdict(doc)["verdict"], "unread")

    def test_unreachable_or_wrong_shape_is_unread(self):
        self.assertEqual(self.verdict(sp.SourceError("timeout")),
                         {"verdict": "unread", "why": "timeout"})
        self.assertEqual(self.verdict({"not": "a list"})["verdict"], "unread")


class TestWalks(unittest.TestCase):
    """The stations, against NetBird's real walks."""

    def test_the_live_incident_orbits_investigating_since_its_first_update(self):
        self.assertEqual(sp.incident_acts(parsed(LIVE)), [
            {"name": "investigating", "st": "on", "since": T_LIVE},
            {"name": "identified", "st": "wait"},
            {"name": "monitoring", "st": "wait"},
            {"name": "resolved", "st": "wait"}])

    def test_a_full_walk_resolves_every_station_with_its_own_time(self):
        acts = sp.incident_acts(parsed(SIGNAL))
        self.assertEqual([a["st"] for a in acts], ["done"] * 4)
        self.assertEqual([a["since"] for a in acts],
                         [E("2026-08-12T02:02:16Z"), E("2026-08-12T02:28:00Z"),
                          E("2026-08-12T02:32:25Z"), E("2026-08-12T02:37:48Z")])

    def test_skipped_stations_read_passed_with_no_invented_time(self):
        acts = sp.incident_acts(parsed(DASHBOARD))   # investigating → resolved
        self.assertEqual([a["st"] for a in acts], ["done"] * 4)
        self.assertEqual(["since" in a for a in acts], [True, False, False, True])
        geo = sp.incident_acts(parsed(GEO))          # starts at identified
        self.assertNotIn("since", geo[0])

    def test_a_repeated_status_counts_from_its_first_update(self):
        mid = copy.deepcopy(MGMT)
        mid["status"] = "identified"
        mid["incident_updates"] = mid["incident_updates"][2:]   # before monitoring
        acts = sp.incident_acts(parsed(mid))
        self.assertEqual(acts[1], {"name": "identified", "st": "on",
                                   "since": E("2026-06-01T09:42:11Z")})

    def test_a_walk_that_goes_back_counts_from_its_return(self):
        back = copy.deepcopy(SIGNAL)
        back["status"] = "identified"
        back["incident_updates"] = [{"status": "identified", "created_at": "2026-08-12T03:00:00Z"}] \
            + back["incident_updates"][1:]   # …monitoring, then identified again
        acts = sp.incident_acts(parsed(back))
        self.assertEqual(acts[1], {"name": "identified", "st": "on", "since": E("2026-08-12T03:00:00Z")})
        self.assertEqual(acts[2], {"name": "monitoring", "st": "wait"})

    def test_a_status_that_is_not_a_station_is_refused_by_name(self):
        pm = copy.deepcopy(SIGNAL)
        pm["status"] = "postmortem"
        self.assertIsNone(sp.incident_acts(parsed(pm)))
        degraded = []
        rec = sp.incident_record(PAGE, parsed(pm), degraded)
        self.assertEqual(rec["acts"], [])
        self.assertEqual(rec["note"], 'status "postmortem"')
        self.assertEqual(len(degraded), 1)
        self.assertIn('"postmortem"', degraded[0])
        self.assertIn("Signal service outage", degraded[0])

    def test_parse_refuses_what_is_not_an_incident(self):
        self.assertIsNone(sp.parse_incident({"id": "x", "name": "no status"}))
        self.assertIsNone(sp.parse_incident("incident"))
        broken = copy.deepcopy(LIVE)
        broken["incident_updates"] = [{"status": "investigating", "created_at": "soon"}, "junk"]
        self.assertEqual(sp.parse_incident(broken)["updates"], [])


class TestGate(unittest.TestCase):
    def test_green_sends_nothing_to_the_vendor(self):
        f = Fetch(gatus=gatus(True, True))
        payload, _ = sp.run([(PAGE, URL)], GATUS, {}, NOW, f)
        self.assertEqual(f.asked_vendor(), [])
        self.assertEqual(payload["pages"][PAGE], {"verdict": "skipped", "why": "gatus green"})
        self.assertEqual(payload["jobs"], [])

    def test_green_clears_the_lane_the_red_drew(self):
        f = Fetch(gatus=gatus(False), summary=summary([LIVE]))
        red, state = sp.run([(PAGE, URL)], GATUS, {}, NOW, f)
        self.assertEqual(len(red["jobs"]), 1)
        green, _ = sp.run([(PAGE, URL)], GATUS, state, NOW + 120, Fetch(gatus=gatus(True)))
        self.assertEqual(green["jobs"], [])

    def test_an_unreadable_gatus_counts_as_red(self):
        f = Fetch(gatus=sp.SourceError("timeout"), summary=summary([LIVE]))
        payload, _ = sp.run([(PAGE, URL)], GATUS, {}, NOW, f)
        self.assertEqual(payload["gatus"]["verdict"], "unread")
        self.assertEqual(len(f.asked_vendor()), 1)
        self.assertEqual(payload["pages"][PAGE]["verdict"], "read")


class TestRead(unittest.TestCase):
    def test_the_live_outage_is_one_lane_and_no_component_lane(self):
        payload, state = sp.run([(PAGE, URL)], GATUS, {}, NOW,
                                Fetch(gatus=gatus(False), summary=summary([LIVE])))
        self.assertEqual(payload["degraded"], [])
        self.assertEqual(len(payload["jobs"]), 1, "Management Service's partial_outage "
                         "must not repeat the open incident as a second lane")
        lane = payload["jobs"][0]
        self.assertEqual(lane["id"], f"netbird-incident-{LIVE_ID}")
        self.assertEqual(lane["host"], "netbird")
        self.assertEqual(lane["label"], "Unavailability of Management service")
        self.assertNotIn("note", lane)   # the wall's default note ticks the elapsed
        self.assertEqual(state["pages"][PAGE]["last"]["at"], NOW)
        json.dumps(payload), json.dumps(state)   # both are files

    def test_a_degraded_component_draws_trackless_while_nothing_is_open(self):
        comps = COMPONENTS + [component("Packages Service", "maintenance_window")]
        payload, _ = sp.run([(PAGE, URL)], GATUS, {}, NOW,
                            Fetch(gatus=gatus(False), summary=summary([], comps)))
        self.assertEqual(payload["jobs"], [
            {"id": "netbird-component-01K6EBK812MSTFNEESV0HEYNH0", "host": "netbird",
             "label": "Management Service", "acts": [], "note": "partial outage"},
            {"id": "netbird-component-c-packages", "host": "netbird",
             "label": "Packages Service", "acts": [], "note": "maintenance window"}])

    def test_an_unreadable_entry_is_named_and_the_rest_still_draws(self):
        doc = summary([LIVE])
        doc["incidents"].append({"name": "no id"})
        payload, _ = sp.run([(PAGE, URL)], GATUS, {}, NOW, Fetch(gatus=gatus(False), summary=doc))
        self.assertEqual(len(payload["jobs"]), 1)
        self.assertEqual(payload["degraded"], ["netbird: an unreadable incident entry was skipped"])


class TestHold(unittest.TestCase):
    def after_a_read(self):
        _, state = sp.run([(PAGE, URL)], GATUS, {}, NOW,
                          Fetch(gatus=gatus(False), summary=summary([LIVE])))
        return state

    def test_a_blip_inside_the_hold_keeps_the_lane(self):
        state = self.after_a_read()
        payload, state2 = sp.run([(PAGE, URL)], GATUS, state, NOW + 300,
                                 Fetch(gatus=gatus(False), summary=sp.SourceError("HTTP 503")))
        self.assertEqual([j["id"] for j in payload["jobs"]], [f"netbird-incident-{LIVE_ID}"])
        self.assertEqual(payload["pages"][PAGE]["verdict"], "held")
        self.assertEqual(payload["pages"][PAGE]["why"], "HTTP 503")
        self.assertEqual(payload["degraded"], [])
        self.assertEqual(state2["pages"][PAGE]["last"]["at"], NOW, "a held run is not a read")

    def test_past_the_hold_it_says_unread_and_draws_nothing(self):
        state = self.after_a_read()
        payload, _ = sp.run([(PAGE, URL)], GATUS, state, NOW + sp.HOLD_S + 1,
                            Fetch(gatus=gatus(False), summary=sp.SourceError("timeout")))
        self.assertEqual(payload["jobs"], [])
        self.assertEqual(payload["pages"][PAGE], {"verdict": "unread", "why": "timeout"})
        self.assertEqual(payload["degraded"], ["netbird status page unreadable (timeout)"])

    def test_a_first_run_that_cannot_read_is_unread_at_once(self):
        payload, _ = sp.run([(PAGE, URL)], GATUS, {}, NOW,
                            Fetch(gatus=gatus(False), summary=sp.SourceError("HTTP 503")))
        self.assertEqual(payload["pages"][PAGE]["verdict"], "unread")
        self.assertEqual(len(payload["degraded"]), 1)

    def test_a_document_that_is_not_the_page_is_unread_and_leaks_no_partial_notes(self):
        doc = summary([LIVE])
        doc["incidents"].append("junk")
        del doc["components"]
        payload, _ = sp.run([(PAGE, URL)], GATUS, {}, NOW, Fetch(gatus=gatus(False), summary=doc))
        self.assertEqual(payload["pages"][PAGE], {"verdict": "unread", "why": "no components list"})
        self.assertEqual(payload["degraded"], ["netbird status page unreadable (no components list)"])


class TestLap(unittest.TestCase):
    RESOLVED_AT = NOW + 200

    def resolved_live(self, at=None):
        done = copy.deepcopy(LIVE)
        done["status"] = "resolved"
        done["incident_updates"].insert(0, {"status": "resolved", "created_at": sp._iso(at or self.RESOLVED_AT)})
        return done

    def red_then(self, when, **routes):
        _, state = sp.run([(PAGE, URL)], GATUS, {}, NOW,
                          Fetch(gatus=gatus(False), summary=summary([LIVE])))
        f = Fetch(gatus=gatus(False), **routes)
        payload, state2 = sp.run([(PAGE, URL)], GATUS, state, when, f)
        return payload, state2, f

    def test_a_resolution_turns_the_lane_into_its_lap_in_place(self):
        payload, state, _ = self.red_then(NOW + 240, summary=summary([], ALL_OK),
                                          history=history(self.resolved_live(), SIGNAL))
        self.assertEqual(len(payload["jobs"]), 1)
        lap = payload["jobs"][0]
        self.assertEqual(lap["id"], f"netbird-incident-{LIVE_ID}")   # same key: no respawn
        self.assertEqual([a["st"] for a in lap["acts"]], ["done"] * 4)
        self.assertEqual(lap["note"], "resolved")
        self.assertEqual(state["pages"][PAGE]["laps"][LIVE_ID]["until"], self.RESOLVED_AT + sp.LAP_S)
        # …it stays through a green, and leaves on time.
        still, state3 = sp.run([(PAGE, URL)], GATUS, state, self.RESOLVED_AT + sp.LAP_S - 1,
                               Fetch(gatus=gatus(True)))
        self.assertEqual([j["note"] for j in still["jobs"]], ["resolved"])
        gone, _ = sp.run([(PAGE, URL)], GATUS, state3, self.RESOLVED_AT + sp.LAP_S,
                         Fetch(gatus=gatus(True)))
        self.assertEqual(gone["jobs"], [])

    def test_while_a_lap_runs_a_degraded_component_does_not_wait_for_it(self):
        comps = [component("Management Service", "degraded_performance")]
        payload, _, _ = self.red_then(NOW + 240, summary=summary([], comps),
                                      history=history(self.resolved_live()))
        self.assertEqual([j.get("note") for j in payload["jobs"]], ["resolved", "degraded performance"])

    def test_an_old_resolution_gets_no_lap(self):
        payload, _, _ = self.red_then(NOW + 240, summary=summary([], ALL_OK),
                                      history=history(self.resolved_live(at=NOW - sp.LAP_S - 60)))
        self.assertEqual(payload["jobs"], [])

    def test_history_unreadable_laps_from_the_moment_it_went(self):
        payload, state, _ = self.red_then(NOW + 240, summary=summary([], ALL_OK),
                                          history=sp.SourceError("HTTP 503"))
        self.assertEqual([j["note"] for j in payload["jobs"]], ["resolved"])
        self.assertEqual(payload["pages"][PAGE]["history"], "unreadable (HTTP 503)")
        self.assertEqual(state["pages"][PAGE]["laps"][LIVE_ID]["until"], NOW + 240 + sp.LAP_S)

    def test_withdrawn_or_unresolved_in_history_gets_no_lap(self):
        withdrawn, _, _ = self.red_then(NOW + 240, summary=summary([], ALL_OK), history=history(SIGNAL))
        self.assertEqual(withdrawn["jobs"], [])
        monitoring = copy.deepcopy(LIVE)
        monitoring["status"] = "monitoring"
        lagging, _, _ = self.red_then(NOW + 240, summary=summary([], ALL_OK), history=history(monitoring))
        self.assertEqual(lagging["jobs"], [])

    def test_a_stale_last_read_asks_no_history_and_laps_nothing(self):
        payload, _, f = self.red_then(NOW + sp.HOLD_S + 1, summary=summary([], ALL_OK))
        self.assertEqual(payload["jobs"], [])
        self.assertFalse([c for c in f.calls if c.endswith(HISTORY_PATH)])

    def test_a_reopened_incident_is_open_again_not_a_lap(self):
        _, state, _ = self.red_then(NOW + 240, summary=summary([], ALL_OK),
                                    history=history(self.resolved_live()))
        reopened = copy.deepcopy(LIVE)
        payload, state2 = sp.run([(PAGE, URL)], GATUS, state, NOW + 360,
                                 Fetch(gatus=gatus(False), summary=summary([reopened])))
        self.assertEqual([a["st"] for a in payload["jobs"][0]["acts"]][0], "on")
        self.assertEqual(state2["pages"][PAGE]["laps"], {})


class TestState(unittest.TestCase):
    def test_a_state_this_file_did_not_write_is_no_state(self):
        for garbage in (None, [], {"last": {"at": "x"}}, {"last": {"at": 1, "incidents": [{"id": 1}],
                                                                   "components": []}},
                        {"laps": {"x": {"until": "soon", "incident": {}}}}):
            self.assertEqual(sp.prior(garbage), (None, {}), garbage)
        payload, _ = sp.run([(PAGE, URL)], GATUS, {"pages": {PAGE: {"last": {"at": True}}}}, NOW,
                            Fetch(gatus=gatus(False), summary=sp.SourceError("timeout")))
        self.assertEqual(payload["pages"][PAGE]["verdict"], "unread")

    def test_state_round_trips_through_its_file(self):
        with tempfile.TemporaryDirectory() as d:
            _, state = sp.run([(PAGE, URL)], GATUS, {}, NOW,
                              Fetch(gatus=gatus(False), summary=summary([LIVE])))
            sp.write_json(state, os.path.join(d, "state.json"))
            payload, _ = sp.run([(PAGE, URL)], GATUS, sp.load_state(d), NOW + 60,
                                Fetch(gatus=gatus(False), summary=sp.SourceError("timeout")))
            self.assertEqual(payload["pages"][PAGE]["verdict"], "held")


class _Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestFetch(unittest.TestCase):
    def fails_with(self, effect):
        with mock.patch.object(sp.urllib.request, "urlopen", side_effect=effect):
            with self.assertRaises(sp.SourceError) as cm:
                sp.fetch_json(URL + SUMMARY_PATH)
        return str(cm.exception)

    def test_http_timeout_and_cut_off_bodies_are_reasons_not_crashes(self):
        self.assertEqual(self.fails_with(urllib.error.HTTPError(URL, 503, "x", {}, None)), "HTTP 503")
        self.assertEqual(self.fails_with(urllib.error.URLError(TimeoutError("timed out"))), "timeout")
        self.assertEqual(self.fails_with(TimeoutError("read")), "timeout")
        self.assertTrue(self.fails_with(http.client.IncompleteRead(b"{")))

    def test_oversize_and_unparseable(self):
        with mock.patch.object(sp.urllib.request, "urlopen",
                               return_value=_Body(b" " * (sp.MAX_BYTES + 1))):
            with self.assertRaisesRegex(sp.SourceError, "over 1 MiB"):
                sp.fetch_json(URL)
        with mock.patch.object(sp.urllib.request, "urlopen", return_value=_Body(b"<html>")):
            with self.assertRaisesRegex(sp.SourceError, "unparseable JSON"):
                sp.fetch_json(URL)
        with mock.patch.object(sp.urllib.request, "urlopen", return_value=_Body(b'{"a": 1}')):
            self.assertEqual(sp.fetch_json(URL), {"a": 1})


class TestMain(unittest.TestCase):
    def test_a_page_it_does_not_understand_is_a_refusal(self):
        for bad in ("netbird", "=https://x", "netbird=http://status.netbird.io", "net/bird=https://x"):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
                sp.main(["--page", bad, "--gatus", GATUS])

    def test_a_green_run_writes_a_fresh_empty_payload_and_says_so(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(sp, "fetch_json", Fetch(gatus=gatus(True))), \
                mock.patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(sp.main(["--page", f"{PAGE}={URL}/", "--gatus", GATUS + "/",
                                      "--output", os.path.join(d, "latest.json"), "--state-dir", d]), 0)
            with open(os.path.join(d, "latest.json")) as fh:
                payload = json.load(fh)
            self.assertTrue(os.path.exists(os.path.join(d, "state.json")))
        self.assertEqual(payload["schema"], "statuspage-stats/v1")
        self.assertEqual(payload["jobs"], [])
        self.assertEqual(out.getvalue().strip(), "gatus green · netbird skipped · 0 lanes")


if __name__ == "__main__":
    unittest.main()
