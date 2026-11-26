#!/usr/bin/env python3
"""The suite of press-estate (estate.py, beside this file): whether the estate is green, asked of a
stand-in Gatus served over HTTP on the loopback, as msa2's host asks the watch-tower's — every
answer it can give fired once: green, red by the rows' keys, a box's reboot debt and the press's
own row excused, and every way of having read nothing. Whether Gatus's config declares the rows
the read stands on is the flake's check `press-estate-rows` (estate_rows.py), which needs PyYAML. It runs where msa2's system is built (hosts/msa2/press.nix).
By hand: `python3 hosts/msa2/press/test_estate.py`. Part 3's suite serves its runs from the same
stand-in (`Gatus`).
"""
import http.server
import json
import os
import sys
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import estate  # noqa: E402


def row(key, *successes):
    """A row as Gatus answers it at pageSize=1: its key and its newest results, oldest first."""
    return {"key": key, "name": key.split("_", 1)[-1], "group": key.split("_", 1)[0],
            "results": [{"success": s, "status": 200 if s else 0} for s in successes]}


class Gatus:
    """A stand-in Gatus on the loopback: each ask answers the next of `answers` — rows as a list,
    an HTTP status as an int, raw bytes as bytes, or ("sleep", s, then) — the last for good."""

    def __init__(self, *answers):
        self.answers, self.asks = list(answers) or [[row("services_hub", True)]], 0
        stand_in = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 — the stdlib's name
                stand_in.asks += 1
                answer = stand_in.answers[min(stand_in.asks, len(stand_in.answers)) - 1]
                if isinstance(answer, tuple) and answer[0] == "sleep":
                    time.sleep(answer[1])
                    answer = answer[2]
                if isinstance(answer, int):
                    self.send_response(answer)
                    self.end_headers()
                    return
                body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # an asker that gave up before the answer: what a timeout is

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads, self.server.block_on_close = True, False
        self.url = "http://127.0.0.1:%d/api/v1/endpoints/statuses?page=1&pageSize=1" % (
            self.server.server_address[1])
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def answer(self, *answers):
        """From the next ask on, these answers, the last for good."""
        self.answers, self.asks = list(answers), 0

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Suite(unittest.TestCase):
    def gatus(self, *answers):
        stand_in = Gatus(*answers)
        self.addCleanup(stand_in.close)
        return stand_in

    def test_every_rows_newest_result_through_is_green(self):
        gatus = self.gatus([row("services_hub", False, True), row("hosts_msa2", True)])
        self.assertEqual(estate.green(gatus.url), (estate.GREEN, [], None))
        self.assertEqual(gatus.asks, 1)

    def test_a_row_whose_newest_result_failed_is_red_by_its_key(self):
        gatus = self.gatus([row("services_hub", True), row("hosts_forgebee", True, False),
                            row("hosts_nixci", False)])
        self.assertEqual(estate.green(gatus.url), (estate.RED, ["hosts_forgebee", "hosts_nixci"], None))

    def test_the_reboot_debt_of_a_box_still_to_reboot_is_excused_and_no_other_row(self):
        rows = [row("services_hub", True), row("reboot_nixci", False), row("reboot_msa2", False)]
        gatus = self.gatus(rows)
        self.assertEqual(estate.green(gatus.url, still_to_reboot=["nixci", "wallbee", "forgebee"]),
                         (estate.RED, ["reboot_msa2"], None))
        gatus.answer(rows[:2])
        self.assertEqual(estate.green(gatus.url, still_to_reboot=["nixci", "wallbee", "forgebee"]),
                         (estate.GREEN, [], None))
        self.assertEqual(estate.excused(["nixci", "wallbee"]),
                         ["reboot_nixci", "reboot_wallbee", "services_press-prepare"])

    def test_the_presss_own_row_is_never_waited_on_whoever_asks(self):
        # Part 1's row says where part 1 stands, never that the estate is broken (WHAT IS EXCUSED).
        gatus = self.gatus([row("services_hub", True), row("services_press-prepare", True, False)])
        self.assertEqual(estate.green(gatus.url), (estate.GREEN, [], None))
        self.assertEqual(estate.green(gatus.url, still_to_reboot=["nas"]), (estate.GREEN, [], None))
        self.assertEqual(estate.excused([]), ["services_press-prepare"])
        # ...and only it: a row of the same group beside it is waited on.
        gatus.answer([row("services_press-prepare", False), row("services_press-stage", False)])
        self.assertEqual(estate.green(gatus.url), (estate.RED, ["services_press-stage"], None))

    def test_a_push_row_before_its_first_push_is_no_row(self):
        gatus = self.gatus([row("services_hub", True), row("services_press-prepare")])
        self.assertEqual(estate.green(gatus.url), (estate.GREEN, [], None))

    def test_having_read_nothing_is_unread_and_says_why_never_green(self):
        cases = [
            ("an error", 502, "Gatus answered HTTP 502"),
            ("no JSON", b"<html>starting</html>", "Gatus answered what is no JSON"),
            ("no list", {"rows": []}, "Gatus answered what is no list of rows"),
            ("no rows", [], "Gatus answered no row that has a result"),
            ("only rows without results", [row("services_x")], "Gatus answered no row that has a result"),
            ("a row that is none", ["services_hub"], "Gatus answered a row that is none"),
            ("a row it does not judge", [{"key": "services_hub", "results": [{"status": 200}]}],
             "Gatus answered a row it does not name or judge"),
        ]
        for what, answer, words in cases:
            with self.subTest(what):
                gatus = self.gatus(answer)
                verdict, reds, why = estate.green(gatus.url)
                self.assertEqual((verdict, reds), (estate.UNREAD, []))
                self.assertTrue(why.startswith(words), why)

    def test_a_gatus_that_does_not_answer_in_time_or_at_all_is_unread(self):
        gatus = self.gatus(("sleep", 2, [row("services_hub", True)]))
        verdict, reds, why = estate.green(gatus.url, timeout=0.3)
        self.assertEqual((verdict, reds), (estate.UNREAD, []))
        self.assertIn("did not answer", why)
        url = gatus.url
        gatus.close()
        verdict, reds, why = estate.green(url, timeout=2)
        self.assertEqual((verdict, reds), (estate.UNREAD, []))
        self.assertIn("did not answer", why)


if __name__ == "__main__":
    unittest.main(verbosity=2)
