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


class TestSnapshot(unittest.TestCase):
    ENV = {"KESTRA_URL": "https://k", "KESTRA_RESOLVE": "k:443:1.2.3.4",
           "KESTRA_USER": "u", "KESTRA_PASSWORD": "p"}

    def test_kestra_down_is_fresh_and_degraded_not_stale(self):
        with mock.patch.dict(ks.os.environ, self.ENV), \
             mock.patch.object(ks, "fetch", side_effect=ks.KestraError("curl exit 7")):
            snap = ks.snapshot()
        self.assertEqual(snap["running"], [])
        self.assertEqual(snap["next"], [])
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
             mock.patch.object(ks, "fetch", side_effect=payloads):
            snap = ks.snapshot()
        self.assertEqual([n["flow"] for n in snap["next"]], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
