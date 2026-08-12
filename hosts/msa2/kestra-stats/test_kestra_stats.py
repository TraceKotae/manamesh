"""Unit tests for kestra-stats — no network, no curl.

Run:  python3 -m unittest discover -s hosts/msa2/kestra-stats -v

Pinned behaviours:
  * Kestra's mixed date shapes ('+02:00' offsets on triggers, fractional 'Z'
    on executions) all land as epoch seconds
  * disabled or schedule-less triggers never reach the wall's queue
  * kestra-down emits a FRESH file with a degraded note, not a stale file
  * the basicAuth password never appears on the curl argv
"""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import kestra_stats as ks  # noqa: E402


class TestDates(unittest.TestCase):
    def test_offset_and_zulu_and_fractional(self):
        self.assertEqual(ks.iso_to_epoch("2026-08-02T06:35:00+02:00"), 1785645300)
        self.assertEqual(ks.iso_to_epoch("2026-08-02T04:35:00Z"), 1785645300)
        self.assertEqual(ks.iso_to_epoch("2026-08-01T21:31:04.257174Z"), 1785619864)
        self.assertIsNone(ks.iso_to_epoch(None))
        self.assertIsNone(ks.iso_to_epoch("soon"))


class TestParsers(unittest.TestCase):
    def test_running_extracts_flow_and_start(self):
        payload = {"results": [{"flowId": "edgewalk-artifacts", "namespace": "manamesh",
                                "state": {"current": "RUNNING",
                                          "startDate": "2026-08-01T21:31:04.257174Z"}}]}
        got = ks.parse_running(payload)
        self.assertEqual(got, [{"flow": "edgewalk-artifacts", "namespace": "manamesh",
                                "started_at": "2026-08-01T21:31:04.257174Z"}])

    def test_next_skips_disabled_and_schedule_less(self):
        payload = {"results": [
            {"abstractTrigger": {"cron": "35 6 * * *"},
             "triggerContext": {"flowId": "calendar-agenda", "triggerId": "daily_morning",
                                "nextExecutionDate": "2026-08-02T06:35:00+02:00",
                                "disabled": False}},
            {"triggerContext": {"flowId": "off-flow", "triggerId": "t",
                                "nextExecutionDate": "2026-08-02T06:00:00+02:00",
                                "disabled": True}},
            {"triggerContext": {"flowId": "webhook-flow", "triggerId": "hook"}},
        ]}
        got = ks.parse_next(payload)
        self.assertEqual(got, [{"flow": "calendar-agenda", "trigger": "daily_morning",
                                "at": 1785645300, "cron": "35 6 * * *"}])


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

    def test_curl_failure_raises_kestra_error(self):
        def fake_run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 6, stdout="", stderr="could not resolve")
        with mock.patch.object(ks.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(ks.KestraError):
                ks.fetch("https://k", "k:443:1.2.3.4", "u", "p", "/api")

    def test_http_error_body_is_not_mistaken_for_json(self):
        """Without -f, a 500 arrives as a body: it must raise, not parse as data."""
        def fake_run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, stdout='{"m":"nope"}\n500', stderr="")
        with mock.patch.object(ks.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(ks.KestraError):
                ks.fetch("https://k", "k:443:1.2.3.4", "u", "p", "/api")

    def test_absent_kv_key_is_none_not_an_error(self):
        """A never-written key answers 404 — for the train that is the fresh case."""
        def fake_run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, stdout='{"message":"..."}\n404',
                                               stderr="")
        with mock.patch.object(ks.subprocess, "run", side_effect=fake_run):
            self.assertIsNone(ks.fetch_kv("https://k", "k:443:1.2.3.4", "u", "p", "x"))


class TestTrain(unittest.TestCase):
    """The KV shapes are the live ones, captured from the running train."""

    STATE = {"type": "STRING", "value": json.dumps({
        "last_deploy": "0420837ee133d9911fdb77a00c5f0d2e492631c9",
        "foreign": None, "stop": False,
        "inflight": {"pr": 768, "title": "chore(deps): update ytptube to v2.6.4",
                     "sha": "0d360e6d", "at": "2026-08-02T19:30:03.320213+00:00",
                     "soak": 13},
        "await_pins": [{"svc": "tts", "since": "2026-08-02T19:00:00+00:00"}],
        "landed": [{"pr": i, "title": f"t{i}", "at": "2026-08-02T12:15:03+00:00",
                    "min": 30} for i in range(6)]})}
    DRAIN = {"type": "STRING", "value": "true", "revision": 73,
             "updated": "2026-08-02T19:30:10.678755Z"}

    def test_reads_the_live_shape(self):
        got = ks.parse_train(self.STATE, self.DRAIN)
        self.assertEqual(got["inflight"], {"pr": 768, "soak_min": 13,
                                           "title": "chore(deps): update ytptube to v2.6.4",
                                           "at": 1785699003,
                                           "converged_at": None})
        self.assertTrue(got["draining"])
        self.assertEqual(got["last_tick"], 1785699010)
        self.assertEqual(got["await_pins"], [{"svc": "tts", "since": 1785697200}])
        self.assertFalse(got["stop"])

    def test_converged_at_rides_the_relay(self):
        # [[train-landing-evidence]] — the flow's confirmed-switch stamp is the wall's
        # soak anchor; a converging record (absent stamp) maps to None, never a guess.
        raw = json.loads(self.STATE["value"])
        raw["inflight"]["converged_at"] = "2026-08-02T19:38:00+00:00"
        raw["foreign"] = {"sha": "abc", "at": "2026-08-02T19:31:00+00:00"}
        got = ks.parse_train({"type": "STRING", "value": json.dumps(raw)}, self.DRAIN)
        self.assertEqual(got["inflight"]["converged_at"], 1785699480)
        self.assertEqual(got["foreign"], {"at": 1785699060, "converged_at": None})

    def test_landed_history_is_trimmed_for_a_wall(self):
        self.assertEqual([l["pr"] for l in ks.parse_train(self.STATE, self.DRAIN)["landed"]],
                         [3, 4, 5])

    def test_fresh_train_has_no_keys_at_all(self):
        self.assertIsNone(ks.parse_train(None, None))

    def test_stop_flag_survives_a_missing_drain_key(self):
        state = {"type": "STRING", "value": json.dumps({"stop": True})}
        got = ks.parse_train(state, None)
        self.assertTrue(got["stop"])
        self.assertNotIn("inflight", got)

    def test_corrupt_state_value_does_not_kill_the_card(self):
        got = ks.parse_train({"type": "STRING", "value": "{not json"}, self.DRAIN)
        self.assertFalse(got["stop"])
        self.assertTrue(got["draining"])


class TestSnapshot(unittest.TestCase):
    ENV = {"KESTRA_URL": "https://k", "KESTRA_RESOLVE": "k:443:1.2.3.4",
           "KESTRA_USER": "u", "KESTRA_PASSWORD": "p"}

    def test_kestra_down_is_fresh_and_degraded_not_stale(self):
        with mock.patch.dict(ks.os.environ, self.ENV), \
             mock.patch.object(ks, "fetch", side_effect=ks.KestraError("curl exit 7")), \
             mock.patch.object(ks, "fetch_kv", side_effect=ks.KestraError("curl exit 7")):
            snap = ks.snapshot()
        self.assertEqual(snap["running"], [])
        self.assertEqual(snap["next"], [])
        self.assertIsNone(snap["train"])
        self.assertTrue(any("curl exit 7" in d for d in snap["degraded"]))

    def test_next_sorted_soonest_first(self):
        payloads = [
            {"results": []},  # executions
            {"results": [
                {"triggerContext": {"flowId": "b", "triggerId": "t",
                                    "nextExecutionDate": "2026-08-02T08:00:00Z"}},
                {"triggerContext": {"flowId": "a", "triggerId": "t",
                                    "nextExecutionDate": "2026-08-02T06:00:00Z"}},
            ]},
        ]
        with mock.patch.dict(ks.os.environ, self.ENV), \
             mock.patch.object(ks, "fetch", side_effect=payloads), \
             mock.patch.object(ks, "fetch_kv", return_value=None):
            snap = ks.snapshot()
        self.assertEqual([n["flow"] for n in snap["next"]], ["a", "b"])

    def test_a_dead_trigger_query_still_ships_the_train(self):
        """The two reads are independent on purpose: a triggers/search hiccup must not
        blank the one card that says whether updates are flowing."""
        with mock.patch.dict(ks.os.environ, self.ENV), \
             mock.patch.object(ks, "fetch", side_effect=ks.KestraError("HTTP 502")), \
             mock.patch.object(ks, "fetch_kv",
                               side_effect=[TestTrain.STATE, TestTrain.DRAIN]):
            snap = ks.snapshot()
        self.assertEqual(snap["train"]["inflight"]["pr"], 768)
        self.assertTrue(any("HTTP 502" in d for d in snap["degraded"]))


if __name__ == "__main__":
    unittest.main()
