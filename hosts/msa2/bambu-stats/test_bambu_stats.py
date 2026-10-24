"""Unit tests for bambu-stats — no network.

Run:  python3 -m unittest discover -s hosts/msa2/bambu-stats -v

The input is probepi's bambu-report/v1 file (probepi modules/bambu-report.nix). Every pinned
behaviour is a way this collector could lie to the wall, or page Daniel wrongly:
  * a print drawn with a bar that is not the printer's own percent, or an end that ticks
  * a lap for an end nobody saw happen, or one that leaves before the wall's three minutes
  * a failure that needs a hand dropping off the wall by itself — or a cancel staying red
  * a lane whose id changes mid-job, so the wall tears it down and spawns another
  * a print drawn without its face, one that loses it at its end, or a layer that does not add up
  * a printer's step said in words that are not Bambu's, or `layer 0` beside the step that explains it
  * a refused code said on ntfy every half minute, again after a reader restart, or never
  * a report that could not be read drawn as an empty, healthy wall
  * a printer state this file does not know mapped onto one it does
  * a still that is not the print's — another printer's, a path probepi never named, a file that
    is no JPEG — or one that outlives its print on the wall, or a missing one drawn as current
  * probepi told the wall is looked at when nobody looks, or never told while somebody does, or a
    wall looked at that probepi has not seen left unsaid while its stills stop
"""

import copy
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bambu_stats as bs  # noqa: E402

SOURCE = "http://100.94.130.54:8733/bambu/latest.json"
NOW = 1_792_700_000          # 2026-10-22T20:13:20Z, 22:13 in Berlin
START = "1792696400"         # an hour earlier

RUNNING = {"label": "A1", "verdict": "read", "why": None, "verdict_since": NOW - 4000,
           "last_report_at": NOW - 2, "state_since": NOW - 3500, "remaining_at": NOW - 40,
           "unread_messages": 0,
           "print": {"gcode_state": "RUNNING", "mc_percent": 42, "mc_remaining_time": 37,
                     "layer_num": 120, "total_layer_num": 300, "subtask_name": "Benchy",
                     "gcode_file": "benchy.gcode.3mf", "gcode_start_time": START, "task_id": "0",
                     "subtask_id": "0", "job_id": "", "print_error": 0, "print_type": "local",
                     "hms": []}}
IDLE = {"label": "H2D", "verdict": "offline", "why": "timeout", "verdict_since": NOW - 900,
        "last_report_at": None, "state_since": None, "remaining_at": None, "unread_messages": 0,
        "print": {}}


def doc(at=NOW, **printers):
    return {"schema": "bambu-report/v1", "at": at, "started_at": NOW - 5000,
            "printers": printers or {"a1": RUNNING, "h2d": IDLE}}


def rec(base=RUNNING, **changes):
    r = copy.deepcopy(base)
    for k, v in changes.items():
        if k in ("verdict", "why", "verdict_since", "last_report_at", "state_since", "remaining_at", "label"):
            r[k] = v
        else:
            r["print"][k] = v
    return r


class Fetch:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return copy.deepcopy(a)


class Send:
    def __init__(self, *results):
        self.results = list(results) or [None]
        self.sent = []

    def __call__(self, title, body):
        self.sent.append((title, body))
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


def lanes(printers, now=NOW):
    degraded = []
    out = []
    for name, r in printers.items():
        out += bs.printer_lanes(name, r, now, degraded)
    return out, degraded


class TestARunningPrint(unittest.TestCase):
    def test_the_bar_is_the_printers_percent_and_the_wall_counts_down_to_its_end(self):
        (lane,), degraded = lanes({"a1": RUNNING})
        self.assertEqual(degraded, [])
        self.assertEqual(lane["id"], f"bambu-a1-{START}")
        self.assertEqual((lane["host"], lane["label"]), ("A1", "Benchy"))
        # The end the printer expects, as a moment: remaining_at + 37 min. No note, so the
        # wall's default one counts down to it ("print · 37m left"); no since, no elapsed.
        self.assertEqual(lane["acts"], [{"name": "print", "st": "on", "p": 0.42,
                                         "eta": NOW - 40 + 37 * 60}])
        self.assertNotIn("note", lane)
        self.assertNotIn("ended", lane)

    def test_the_end_holds_still_between_two_looks(self):
        a, _ = lanes({"a1": RUNNING}, NOW)
        b, _ = lanes({"a1": RUNNING}, NOW + 290)
        self.assertEqual(a[0]["acts"][0]["eta"], b[0]["acts"][0]["eta"])

    def test_preparing_and_paused_say_so(self):
        (prep,), _ = lanes({"a1": rec(gcode_state="PREPARE", mc_percent=0)})
        self.assertEqual((prep["acts"][0]["st"], prep["note"]), ("on", "preparing"))
        (pause,), _ = lanes({"a1": rec(gcode_state="PAUSE")})
        self.assertEqual((pause["acts"][0]["st"], pause["note"]), ("on", "paused"))

    def test_a_pause_the_printer_raised_is_red_until_resumed(self):
        (lane,), _ = lanes({"a1": rec(gcode_state="PAUSE", print_error=0x07008011)})
        self.assertEqual(lane["acts"][0]["st"], "bad")
        self.assertEqual(lane["note"], "paused · error 0700-8011")
        self.assertNotIn("ended", lane)
        (resumed,), _ = lanes({"a1": rec(print_error=0)})
        self.assertEqual(resumed["id"], lane["id"])     # the same lane, back to running

    def test_a_percent_that_is_not_one_draws_no_bar(self):
        for bad in (None, "42", 101, -1, True):
            (lane,), _ = lanes({"a1": rec(mc_percent=bad)})
            self.assertNotIn("p", lane["acts"][0])

    def test_no_estimate_no_end(self):
        for r in (rec(mc_remaining_time=0), rec(mc_remaining_time=None), rec(remaining_at=None)):
            (lane,), _ = lanes({"a1": r})
            self.assertNotIn("eta", lane["acts"][0])
            self.assertNotIn("note", lane)

    def test_a_paused_print_says_so_and_counts_nothing_down(self):
        (lane,), _ = lanes({"a1": rec(gcode_state="PAUSE")})
        self.assertNotIn("eta", lane["acts"][0])


class TestTheStep(unittest.TestCase):
    """The step a print under way is on (`stg_cur`), in Bambu's words — what the H2D walked
    before its plate of 10:21Z on 2026-10-23: 29, 13, 74, 72, 4, 8, 14."""

    def test_a_print_that_prepares_says_its_step_where_layer_0_would_stand(self):
        (lane,), _ = lanes({"a1": rec(mc_percent=0, layer_num=0, total_layer_num=210, stg_cur=74)})
        self.assertEqual(lane["note"], "heatbed surface foreign object detection")
        self.assertEqual(lane["face"], {"name": "print"})
        self.assertEqual(lane["acts"][0]["eta"], NOW - 40 + 37 * 60, "the end still counts down")

    def test_a_step_mid_print_keeps_the_layer(self):
        (lane,), _ = lanes({"a1": rec(stg_cur=4)})
        self.assertEqual(lane["note"], "changing filament")
        self.assertEqual(lane["face"], {"name": "print", "layer": 120, "layers": 300})

    def test_printing_no_step_or_one_bambu_does_not_name_says_nothing(self):
        for step in (0, -1, 255, 78, None, "74", True, 7.0):
            (lane,), _ = lanes({"a1": rec(layer_num=0, stg_cur=step)})
            self.assertNotIn("note", lane, step)
            self.assertEqual(lane["face"], {"name": "print", "layer": 0, "layers": 300}, step)

    def test_preparing_says_its_step_and_a_pause_its_own_word(self):
        (prep,), _ = lanes({"a1": rec(gcode_state="PREPARE", mc_percent=0, stg_cur=2)})
        self.assertEqual(prep["note"], "heatbed preheating")
        (pause,), _ = lanes({"a1": rec(gcode_state="PAUSE", stg_cur=16, layer_num=0)})
        self.assertEqual(pause["note"], "paused")
        self.assertEqual(pause["face"], {"name": "print", "layer": 0, "layers": 300},
                         "a pause keeps its layer, as before the step")

    def test_an_ended_print_says_no_step(self):
        (lap,), _ = lanes({"a1": rec(gcode_state="FINISH", state_since=NOW - 10, stg_cur=69)})
        self.assertNotIn("note", lap)

    def test_the_words_are_bambu_studios(self):
        """Transcribed from get_stage_string (BambuStudio src/slic3r/GUI/DeviceManager.cpp, read
        2026-10-23) — 1 to 77, 0 being printing — in the wall's lower case."""
        self.assertEqual(sorted(bs.STEPS), list(range(1, 78)))
        for n, words in ((1, "auto bed leveling"), (2, "heatbed preheating"), (13, "homing toolhead"),
                         (29, "cooling chamber"), (72, "hotend type detection"),
                         (74, "heatbed surface foreign object detection"), (77, "preparing AMS")):
            self.assertEqual(bs.STEPS[n], words)


class TestTheId(unittest.TestCase):
    def test_the_start_time_is_the_work(self):
        self.assertEqual(bs.job_key(RUNNING["print"]), START)

    def test_without_one_an_id_then_the_name(self):
        p = dict(RUNNING["print"], gcode_start_time="0")
        self.assertEqual(bs.job_key(p), "Benchy")
        self.assertEqual(bs.job_key(dict(p, subtask_id="12345")), "subtask_id-12345")
        self.assertEqual(bs.job_key(dict(p, subtask_name="my plate/1")), "my-plate-1")
        self.assertEqual(bs.job_key({}), "print")

    def test_running_and_its_lap_share_the_id(self):
        (live,), _ = lanes({"a1": RUNNING})
        (lap,), _ = lanes({"a1": rec(gcode_state="FINISH", state_since=NOW - 10)})
        self.assertEqual(live["id"], lap["id"])


class TestTheEnd(unittest.TestCase):
    def test_a_finished_print_is_a_lap_from_when_probepi_saw_it_end(self):
        (lap,), _ = lanes({"a1": rec(gcode_state="FINISH", mc_percent=100, state_since=NOW - 10)})
        self.assertEqual(lap["acts"], [{"name": "print", "st": "done"}])
        self.assertEqual(lap["ended"], NOW - 10)
        self.assertNotIn("note", lap)

    def test_the_lap_leaves_the_wire_after_keep(self):
        r = rec(gcode_state="FINISH", state_since=NOW - bs.KEEP_S)
        self.assertEqual(lanes({"a1": r})[0], [])

    def test_an_end_nobody_saw_is_no_lap(self):
        self.assertEqual(lanes({"a1": rec(gcode_state="FINISH", state_since=None)})[0], [])

    def test_a_cancel_is_a_lap_crossed(self):
        (lap,), _ = lanes({"a1": rec(gcode_state="FAILED", print_error=bs.CANCELLED, state_since=NOW - 5)})
        self.assertEqual(lap["acts"], [{"name": "print", "st": "bad"}])
        self.assertEqual((lap["note"], lap["ended"]), ("cancelled", NOW - 5))

    def test_a_stop_with_no_error_is_no_failure(self):
        """The A1 after a test cancelled from a seat: FAILED, print_error 0 (2026-10-22). Seen to
        happen, a crossed lap; found so at the first look, nothing — never a standing red."""
        (lap,), _ = lanes({"a1": rec(gcode_state="FAILED", print_error=0, state_since=NOW - 5)})
        self.assertEqual((lap["acts"], lap["note"], lap["ended"]),
                         ([{"name": "print", "st": "bad"}], "stopped", NOW - 5))
        self.assertEqual(lanes({"a1": rec(gcode_state="FAILED", print_error=0, state_since=None)})[0], [])

    def test_a_failure_stays_red_while_the_printer_says_so(self):
        r = rec(gcode_state="FAILED", print_error=0x0C008016, state_since=NOW - 7200,
                last_report_at=NOW - 7000)   # a quiet printer on a live connection: still current
        (lane,), _ = lanes({"a1": r})
        self.assertEqual(lane["acts"], [{"name": "print", "st": "bad"}])
        self.assertEqual(lane["note"], "failed · error 0C00-8016")
        self.assertNotIn("ended", lane)

    def test_idle_draws_nothing(self):
        self.assertEqual(lanes({"a1": rec(gcode_state="IDLE")})[0], [])


class TestTheFace(unittest.TestCase):
    """The wall's print face ([[printer-lane-room]]): every lane that is a print names it, and it
    carries the layer — the one fact the contract has no field for."""

    def test_a_print_names_the_face_with_the_layer_it_is_on(self):
        (lane,), _ = lanes({"a1": RUNNING})
        self.assertEqual(lane["face"], {"name": "print", "layer": 120, "layers": 300})

    def test_layer_zero_is_said_as_the_printer_says_it(self):
        """The H2D at 6 % while it still heats: layer 0 of 102 (2026-10-23)."""
        (lane,), _ = lanes({"a1": rec(layer_num=0, total_layer_num=102)})
        self.assertEqual(lane["face"], {"name": "print", "layer": 0, "layers": 102})

    def test_a_layer_that_does_not_add_up_is_left_out(self):
        for layer, layers in ((None, 300), (120, None), ("120", 300), (301, 300), (-1, 300),
                              (0, 0), (True, 300), (120, 300.0)):
            (lane,), _ = lanes({"a1": rec(layer_num=layer, total_layer_num=layers)})
            self.assertEqual(lane["face"], {"name": "print"}, (layer, layers))

    def test_every_end_of_a_print_keeps_its_face(self):
        """A lane that loses its face at its end would change shape in place on the wall."""
        for r in (rec(gcode_state="FINISH", state_since=NOW - 10),
                  rec(gcode_state="FAILED", print_error=bs.CANCELLED, state_since=NOW - 5),
                  rec(gcode_state="FAILED", print_error=0x0C008016),
                  rec(gcode_state="PAUSE", print_error=0x07008011),
                  rec(gcode_state="PREPARE", mc_percent=0)):
            (lane,), _ = lanes({"a1": r})
            self.assertEqual(lane["face"]["name"], "print", r["print"]["gcode_state"])

    def test_a_print_that_ended_carries_no_layer(self):
        """The H2D zeroes its layer at a stop — 8 of 102 at 09:19Z, 0 of 102 at the look that saw
        it stopped (2026-10-23) — so an ended print's layer would be the printer's, not the
        print's. A pause is a print under way and keeps it."""
        for r in (rec(gcode_state="FINISH", state_since=NOW - 10),
                  rec(gcode_state="FAILED", print_error=0, layer_num=0, total_layer_num=102,
                      state_since=NOW - 5),
                  rec(gcode_state="FAILED", print_error=bs.CANCELLED, state_since=NOW - 5),
                  rec(gcode_state="FAILED", print_error=0x0C008016)):
            (lane,), _ = lanes({"a1": r})
            self.assertEqual(lane["face"], {"name": "print"}, r["print"]["gcode_state"])
        (pause,), _ = lanes({"a1": rec(gcode_state="PAUSE", print_error=0x07008011)})
        self.assertEqual(pause["face"], {"name": "print", "layer": 120, "layers": 300})

    def test_what_is_not_a_print_names_no_face(self):
        (reader,), _ = lanes({"a1": rec(verdict="refused", verdict_since=NOW - 100)})
        self.assertNotIn("face", reader)
        (unknown,), _ = lanes({"a1": rec(gcode_state="CALIBRATING")})
        self.assertNotIn("face", unknown)


class TestWhatCounts(unittest.TestCase):
    def test_a_gone_connection_holds_the_last_report_a_while(self):
        r = rec(verdict="offline", last_report_at=NOW - 60)
        self.assertEqual(len(lanes({"a1": r})[0]), 1)
        r = rec(verdict="offline", last_report_at=NOW - bs.HOLD_S - 1)
        self.assertEqual(lanes({"a1": r})[0], [])

    def test_a_state_it_does_not_know_is_named_not_guessed(self):
        (lane,), degraded = lanes({"a1": rec(gcode_state="CALIBRATING")})
        self.assertEqual((lane["acts"], lane["note"]), ([], 'state "CALIBRATING"'))
        self.assertEqual(degraded, ['A1: printer state "CALIBRATING" is not one bambu-stats knows'])

    def test_a_reader_that_cannot_read_is_red(self):
        for verdict, label in (("refused", "access code refused"),
                               ("untrusted", "certificate not the printer's"),
                               ("nocode", "no access code")):
            (lane,), _ = lanes({"a1": rec(verdict=verdict, verdict_since=NOW - 100)})
            self.assertEqual(lane, {"id": "bambu-a1-reader", "host": "A1", "label": label,
                                    "acts": [{"name": "read", "st": "bad", "since": NOW - 100}]})

    def test_a_printer_that_took_the_code_and_said_nothing_is_said(self):
        r = rec(verdict="silent", verdict_since=NOW - 601, last_report_at=NOW - bs.HOLD_S - 1)
        out, degraded = lanes({"a1": r})
        self.assertEqual(out, [])
        self.assertEqual(degraded, ["A1: took the code and sent no state (looks since 20:03Z)"])


class TestTheRead(unittest.TestCase):
    def test_a_fresh_read(self):
        payload, state, _ = bs.run(SOURCE, {}, NOW, Fetch(doc()), Send())
        self.assertEqual(payload["read"], {"verdict": "read"})
        self.assertEqual(payload["printers"], {"a1": "read", "h2d": "offline"})
        self.assertEqual([j["host"] for j in payload["jobs"]], ["A1"])
        self.assertEqual(payload["collected_at"], "2026-10-22T20:13:20Z")
        self.assertEqual(state["last"]["at"], NOW)

    def test_a_failed_read_is_held_then_unread(self):
        _, state, _ = bs.run(SOURCE, {}, NOW, Fetch(doc()), Send())
        held, state2, _ = bs.run(SOURCE, state, NOW + 120, Fetch(bs.SourceError("timeout")), Send())
        self.assertEqual(held["read"]["verdict"], "held")
        self.assertEqual(len(held["jobs"]), 1)
        self.assertEqual(held["degraded"], [])
        gone, _, _ = bs.run(SOURCE, state2, NOW + bs.HOLD_S + 1, Fetch(bs.SourceError("timeout")), Send())
        self.assertEqual(gone["read"], {"verdict": "unread", "why": "timeout"})
        self.assertEqual(gone["jobs"], [])
        self.assertEqual(gone["degraded"], ["probepi's printer report unread (timeout)"])

    def test_a_stale_or_foreign_file_is_not_a_read(self):
        for bad, why in ((doc(at=NOW - bs.STALE_S - 1), "report 181 s old"),
                         (doc(at=NOW + bs.STALE_S + 1), "report 181 s ahead of msa2"),
                         ({"schema": "pihealth/v1"}, "not a bambu-report/v1 file"), ([], "not a bambu-report/v1 file")):
            payload, _, _ = bs.run(SOURCE, {}, NOW, Fetch(bad), Send())
            self.assertEqual(payload["read"], {"verdict": "unread", "why": why})

    def test_a_held_read_sends_nothing(self):
        _, state, _ = bs.run(SOURCE, {}, NOW, Fetch(doc()), Send())
        send = Send()
        bs.run(SOURCE, state, NOW + 30, Fetch(bs.SourceError("timeout")), send)
        self.assertEqual(send.sent, [])

    def test_a_corrupt_state_is_a_first_run(self):
        payload, _, _ = bs.run(SOURCE, {"last": {"at": "x", "doc": 1}}, NOW,
                               Fetch(bs.SourceError("HTTP 404")), Send())
        self.assertEqual(payload["read"]["verdict"], "unread")


class TestTheAlert(unittest.TestCase):
    REFUSED = rec(verdict="refused", why="CONNACK refused: Not authorized", verdict_since=NOW - 30)

    def runs(self, *docs, send=None):
        send = send or Send()
        state, now = {}, NOW
        for d in docs:
            _, state, _ = bs.run(SOURCE, state, now, Fetch(d), send)
            now += 30
        return send, state

    def test_a_refusal_is_said_once(self):
        send, _ = self.runs(doc(a1=self.REFUSED), doc(a1=self.REFUSED), doc(a1=self.REFUSED))
        self.assertEqual(len(send.sent), 1)
        title, body = send.sent[0]
        self.assertEqual(title, "A1: access code refused")
        self.assertIn("since 20:12Z (CONNACK refused: Not authorized)", body)
        self.assertIn("secrets/printers.yaml", body)

    def test_a_reader_restart_is_the_same_refusal(self):
        restarted = rec(verdict="connecting", verdict_since=NOW)
        again = rec(self.REFUSED, verdict_since=NOW + 40)
        send, _ = self.runs(doc(a1=self.REFUSED), doc(a1=restarted), doc(a1=again))
        self.assertEqual(len(send.sent), 1)

    def test_read_again_closes_it_and_the_next_refusal_is_said(self):
        send, state = self.runs(doc(a1=self.REFUSED), doc(a1=RUNNING), doc(a1=self.REFUSED))
        self.assertEqual(len(send.sent), 2)
        self.assertTrue(state["alerts"]["a1"]["sent"])

    def test_a_send_that_failed_is_tried_again(self):
        send = Send("URLError: down", None)
        send, state = self.runs(doc(a1=self.REFUSED), doc(a1=self.REFUSED), doc(a1=self.REFUSED), send=send)
        self.assertEqual(len(send.sent), 2)
        self.assertTrue(state["alerts"]["a1"]["sent"])

    def test_a_foreign_certificate_is_its_own_message(self):
        untrusted = rec(verdict="untrusted", why="Hostname mismatch", verdict_since=NOW)
        send, _ = self.runs(doc(a1=self.REFUSED), doc(a1=untrusted))
        self.assertEqual([t for t, _ in send.sent],
                         ["A1: access code refused", "A1: certificate not the printer's"])

    def test_nothing_else_is_said(self):
        nocode = rec(verdict="nocode", why="no access code")
        send, _ = self.runs(doc(), doc(a1=nocode), doc(a1=rec(gcode_state="FAILED", print_error=5)))
        self.assertEqual(send.sent, [])


JPEG = b"\xff\xd8" + b"a grayscale still" * 8 + b"\xff\xd9"


def photographed(base=RUNNING, at=NOW - 60, miss=None, missed=None, camera=True, **changes):
    """A printer's record from probepi with its camera's facts: the still taken `at` (none when
    None), and a still missed at `missed`, for the reason `miss`."""
    r = rec(base, **changes)
    r["camera"] = camera
    r["still"] = {"at": at, "file": f"a1-{at}.jpg", "w": 768, "h": 540, "bytes": len(JPEG)} if at else None
    r["still_try"] = {"at": missed, "why": miss} if miss else None
    return r


class FetchStill:
    def __init__(self, *answers):
        self.answers = list(answers) or [JPEG]
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return a


class TestTheStill(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.fetch = FetchStill()
        self.stills = bs.Stills(self.dir, "http://100.94.130.54:8733/bambu/", self.fetch)

    def run_with(self, now=NOW, **printers):
        payload, _, _ = bs.run(SOURCE, {}, now, Fetch(doc(now, **printers)), Send(), stills=self.stills)
        self.stills.drawn.clear()   # a run's Stills is the run's: main() makes one per run
        return payload

    def still(self, payload):
        face = payload["jobs"][0].get("face", {}) if payload["jobs"] else {}
        return face.get("still")

    def on_disk(self):
        return sorted(os.listdir(self.dir))

    def test_a_print_draws_the_still_its_record_names(self):
        payload = self.run_with(a1=photographed())
        self.assertEqual(self.still(payload), {"cam": "a1", "src": f"a1-{NOW - 60}.jpg", "at": NOW - 60})
        self.assertEqual(self.fetch.calls, [f"http://100.94.130.54:8733/bambu/a1-{NOW - 60}.jpg"])
        path = os.path.join(self.dir, f"a1-{NOW - 60}.jpg")
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), JPEG)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o644, "the hub's nginx reads it as anyone")
        self.assertEqual(payload["degraded"], [])

    def test_a_still_on_hand_is_not_fetched_again(self):
        self.run_with(a1=photographed())
        self.run_with(a1=photographed())
        self.assertEqual(len(self.fetch.calls), 1)

    def test_a_new_still_replaces_the_old_on_the_wall_and_on_disk(self):
        self.run_with(a1=photographed(at=NOW - 360))
        payload = self.run_with(a1=photographed(at=NOW - 60))
        self.assertEqual(self.still(payload), {"cam": "a1", "src": f"a1-{NOW - 60}.jpg", "at": NOW - 60})
        self.assertEqual(self.on_disk(), [f"a1-{NOW - 60}.jpg"])

    def test_a_still_that_could_not_be_fetched_leaves_the_last_and_says_why(self):
        self.run_with(a1=photographed(at=NOW - 360))
        self.fetch.answers = [bs.SourceError("HTTP 404")]
        payload = self.run_with(a1=photographed(at=NOW - 60))
        self.assertEqual(self.still(payload), {"cam": "a1", "src": f"a1-{NOW - 360}.jpg", "at": NOW - 360,
                                               "why": "still not fetched (HTTP 404)"})
        self.assertEqual(self.on_disk(), [f"a1-{NOW - 360}.jpg"])

    def test_probepi_s_word_for_a_missing_still_is_the_why(self):
        newer = self.run_with(a1=photographed(at=NOW - 360, miss="no frame within 20 s", missed=NOW - 60))
        self.assertEqual(self.still(newer)["why"], "no frame within 20 s")
        older = self.run_with(a1=photographed(at=NOW - 60, miss="no frame within 20 s", missed=NOW - 360))
        self.assertNotIn("why", self.still(older), "a miss before the still it has is no news")

    def test_no_still_yet_names_its_camera_and_says_why_or_nothing(self):
        self.assertEqual(self.still(self.run_with(a1=photographed(at=None))), {"cam": "a1"})
        payload = self.run_with(a1=photographed(at=None, miss="offline: timeout", missed=NOW - 5))
        self.assertEqual(self.still(payload), {"cam": "a1", "why": "offline: timeout"})
        self.assertEqual(self.fetch.calls, [])

    def test_the_still_names_the_camera_the_wall_opens_live(self):
        # The printer's name is the camera's: probepi names its cameras after its printers, and the
        # wall's still opens /cams.html?cam=<this> ([[printer-camera-live-view]]).
        self.assertEqual(self.still(self.run_with(h2d=photographed(at=None))), {"cam": "h2d"})

    def test_a_printer_without_a_camera_draws_no_still(self):
        for r in (photographed(camera=False), rec()):
            payload = self.run_with(a1=r)
            self.assertNotIn("still", payload["jobs"][0]["face"])
        self.assertEqual(self.fetch.calls, [])

    def test_the_lap_and_a_failure_keep_their_still(self):
        lap = photographed(gcode_state="FINISH", mc_percent=100, state_since=NOW - 60)
        failed = photographed(gcode_state="FAILED", print_error=0x0C008001, state_since=NOW - 3600)
        for r in (lap, failed):
            payload = self.run_with(a1=r)
            self.assertEqual(self.still(payload), {"cam": "a1", "src": f"a1-{NOW - 60}.jpg", "at": NOW - 60})

    def test_a_still_leaves_the_wall_with_its_lane(self):
        self.run_with(a1=photographed())
        self.assertEqual(self.on_disk(), [f"a1-{NOW - 60}.jpg"])
        payload = self.run_with(a1=photographed(gcode_state="IDLE"))
        self.assertEqual(payload["jobs"], [])
        self.assertEqual(self.on_disk(), [])

    def test_a_lap_over_takes_its_still_with_it(self):
        self.run_with(a1=photographed(gcode_state="FINISH", mc_percent=100, state_since=NOW - 60))
        payload = self.run_with(now=NOW + bs.KEEP_S,
                                a1=photographed(gcode_state="FINISH", mc_percent=100, state_since=NOW - 60))
        self.assertEqual(payload["jobs"], [])
        self.assertEqual(self.on_disk(), [])

    def test_a_still_probepi_did_not_name_so_is_never_fetched(self):
        for bad in ({"at": NOW - 60, "file": "../latest.json"},
                    {"at": NOW - 60, "file": f"h2d-{NOW - 60}.jpg"},     # another printer's
                    {"at": NOW - 61, "file": f"a1-{NOW - 60}.jpg"},       # a time that is not its name's
                    {"at": NOW - 60, "file": f"a1-{NOW - 60}.png"},
                    "a1.jpg"):
            r = photographed()
            r["still"] = bad
            payload = self.run_with(a1=r)
            self.assertEqual(self.still(payload), {"cam": "a1"}, bad)
            self.assertTrue(any("a still this collector does not take" in d for d in payload["degraded"]), bad)
        self.assertEqual(self.fetch.calls, [])
        self.assertEqual(self.on_disk(), [])

    def test_a_stranger_in_the_directory_is_cleared(self):
        for f in ("a1-123456789.jpg.tmp", "notes.txt", f"h2d-{NOW}.jpg"):
            open(os.path.join(self.dir, f), "w").close()
        self.run_with(a1=photographed())
        self.assertEqual(self.on_disk(), [f"a1-{NOW - 60}.jpg"])

    def test_an_unreadable_stills_directory_keeps_the_lanes(self):
        self.stills = bs.Stills(os.path.join(self.dir, "not-there"), "http://x/bambu", self.fetch)
        payload = self.run_with(a1=photographed())
        self.assertEqual(len(payload["jobs"]), 1)
        self.assertNotIn("src", self.still(payload))
        self.assertTrue(any("stills directory unreadable" in d for d in payload["degraded"]), payload["degraded"])

    def test_a_reader_lane_draws_no_still(self):
        payload = self.run_with(a1=photographed(verdict="refused", why="CONNACK refused"))
        self.assertNotIn("face", payload["jobs"][0])
        self.assertEqual(self.fetch.calls, [])

    def test_without_a_stills_directory_nothing_is_fetched(self):
        payload, _, _ = bs.run(SOURCE, {}, NOW, Fetch(doc(a1=photographed())), Send())
        self.assertNotIn("still", payload["jobs"][0]["face"])


class TestFetchingAStill(unittest.TestCase):
    """fetch_still against urllib, stood in for: a whole JPEG and nothing else is kept."""

    def answer(self, body):
        resp = mock.MagicMock()
        resp.__enter__.return_value.read = lambda n: body[:n]
        return mock.patch.object(bs.urllib.request, "urlopen", return_value=resp)

    def test_a_jpeg_is_taken(self):
        with self.answer(JPEG):
            self.assertEqual(bs.fetch_still("http://x/a1-1.jpg"), JPEG)

    def test_what_is_not_a_whole_jpeg_is_refused(self):
        for body in (b"<html>404</html>", JPEG[:-2], b""):
            with self.answer(body), self.assertRaises(bs.SourceError) as e:
                bs.fetch_still("http://x/a1-1.jpg")
            self.assertEqual(str(e.exception), "not a JPEG")

    def test_a_still_too_large_is_refused(self):
        with self.answer(b"\xff\xd8" + bytes(bs.STILL_MAX) + b"\xff\xd9"), self.assertRaises(bs.SourceError) as e:
            bs.fetch_still("http://x/a1-1.jpg")
        self.assertEqual(str(e.exception), "over 2 MiB")


class TestAgainstItsNeighbours(unittest.TestCase):
    def read_env(self, var, what):
        path = os.environ.get(var, "")
        self.assertTrue(path and os.path.isfile(path), f"{var} must point at {what}")
        with open(path) as fh:
            return fh.read()

    def test_a_finished_record_outlasts_the_walls_lap(self):
        """ADR-0081's amendment: the wall owns the length (app.js DONE_LAP_S); this collector keeps
        the record at least that long plus one of its own ticks, read off its timer
        (bambu-stats.nix)."""
        m = re.search(r"^const DONE_LAP_S = (\d+) \* (\d+);", self.read_env("HUB_APP_JS", "app/hub/site/app.js"), re.M)
        self.assertIsNotNone(m, "app.js no longer declares DONE_LAP_S as `a * b`")
        tick = re.search(r'OnUnitInactiveSec = "(\d+)s";', self.read_env("BAMBU_STATS_NIX", "hosts/msa2/bambu-stats.nix"))
        self.assertIsNotNone(tick, "bambu-stats.nix no longer declares its tick as OnUnitInactiveSec in seconds")
        self.assertGreaterEqual(bs.KEEP_S, int(m.group(1)) * int(m.group(2)) + int(tick.group(1)))

    def test_the_wall_counts_down_to_an_eta(self):
        """The countdown is the wall's: actNote turns a running act's `eta` into "N left". A
        page that stopped doing so would leave the printers' lanes with no time at all."""
        js = self.read_env("HUB_APP_JS", "app/hub/site/app.js")
        body = js[js.index("function actNote("):]
        body = body[:body.index("\n}\n")]
        self.assertIn("cur.eta", body)
        self.assertIn(" left`", body)

    def test_the_wall_draws_the_face_this_names(self):
        """The face is a name in two files. A wall that does not know it draws an ordinary
        lane — silently, by design — so a rename on one side alone is caught here."""
        m = re.search(r'^const PRINT_FACE = "([a-z]+)";', self.read_env("HUB_APP_JS", "app/hub/site/app.js"), re.M)
        self.assertIsNotNone(m, "app.js no longer declares PRINT_FACE")
        self.assertEqual(m.group(1), bs.FACE)

    def test_a_still_s_name_is_the_hub_s_and_the_wall_s(self):
        """A still's name is a pattern in three files — this collector, the hub's route
        (app/hub/container.nix) and the wall (app.js STILL_NAME) — and a name one of them refuses
        draws a broken picture, or none, with nothing red."""
        mine = re.sub(r"[()]", "", bs.STILL_NAME.pattern)
        nix = re.search(r"\(\?<still>(.+?)\)\$", self.read_env("HUB_CONTAINER_NIX", "app/hub/container.nix"))
        js = re.search(r"^const STILL_NAME = /\^(.+?)\$/;", self.read_env("HUB_APP_JS", "app/hub/site/app.js"), re.M)
        self.assertTrue(nix and js, "a pattern moved shape")
        self.assertEqual(nix.group(1).replace("\\\\", "\\"), mine, "the hub's route")
        self.assertEqual(js.group(1), mine, "the wall's")

    def test_the_source_is_the_address_hoststats_pins_for_probepi(self):
        """probepi's mesh address is pinned twice — hoststats' facts read and this source — and a
        re-enrolment that moves one must move the other."""
        hs = re.search(r'"probepi": "http://([0-9.]+):8733/latest\.json"',
                       self.read_env("HOSTSTATS_PY", "hosts/msa2/hoststats/hoststats.py"))
        mod = re.search(r'source = "http://([0-9.]+):8733/bambu/latest\.json";',
                        self.read_env("BAMBU_STATS_NIX", "hosts/msa2/bambu-stats.nix"))
        self.assertTrue(hs and mod, "a pin moved shape")
        self.assertEqual(hs.group(1), mod.group(1))

    def test_probepi_is_told_on_the_home_page_s_own_feed(self):
        """The print rows ride /api/host, so the home page's word is the host feed's — its file and its
        TTL hub-demand's, resolved at eval. Another feed's file would tell probepi while the agenda is
        looked at; a TTL spelled here would drift from the one the hub's collectors keep."""
        self.assertRegex(self.read_env("BAMBU_STATS_NIX", "hosts/msa2/bambu-stats.nix"),
                         r"--demand \$\{demand\.directory\}/host\.log --demand-ttl \$\{toString demand\.ttl\.host\}\";")


class Tell:
    def __init__(self, err=None):
        self.err, self.calls = err, 0

    def __call__(self):
        self.calls += 1
        return self.err


ASKED = (True, "home page asked 3 s ago")


class TestTheDemand(unittest.TestCase):
    """The wall's word to probepi ([[printer-stills-when-watched]]): said while the hub's home page
    is open and never otherwise, and a wall looked at that probepi has not seen said on the wall."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.file = os.path.join(self.dir, "host.log")

    def asked(self, ago):
        with open(self.file, "a"):
            pass
        os.utime(self.file, (NOW - ago, NOW - ago))

    def test_a_page_that_asked_within_the_ttl_is_looked_at(self):
        self.asked(3)
        self.assertEqual(bs.looked_at(self.file, 45, NOW), ASKED)

    def test_a_page_that_asked_before_it_or_never_is_not(self):
        self.assertEqual(bs.looked_at(self.file, 45, NOW), (False, "the home page never asked"))
        self.asked(46)
        self.assertEqual(bs.looked_at(self.file, 45, NOW), (False, "home page last asked 46 s ago"))

    def test_a_file_that_could_not_be_read_is_no_answer(self):
        self.asked(3)   # a parent that is a file: ENOTDIR, whoever runs the suite
        self.assertEqual(bs.looked_at(os.path.join(self.file, "x"), 45, NOW), (None, "unread (Not a directory)"))

    def test_probepi_is_told_while_the_page_is_open_and_never_otherwise(self):
        tell = Tell()
        payload, state, words = bs.run(SOURCE, {}, NOW, Fetch(doc()), Send(), demand=ASKED, tell=tell)
        self.assertEqual(tell.calls, 1)
        self.assertEqual(words, ["wall looked at (home page asked 3 s ago) · probepi told"])
        self.assertEqual(state["looked_since"], NOW)
        self.assertEqual(payload["degraded"], [])
        _, state, _ = bs.run(SOURCE, state, NOW + 30, Fetch(doc(NOW + 30)), Send(), demand=ASKED, tell=tell)
        self.assertEqual((tell.calls, state["looked_since"]), (2, NOW), "the page open since its first ask")
        for demand, said in (((False, "home page last asked 46 s ago"), "wall not looked at (home page last asked 46 s ago)"),
                             ((None, "unread (Permission denied)"), "wall's demand unread (Permission denied)")):
            _, state2, words = bs.run(SOURCE, state, NOW + 60, Fetch(doc(NOW + 60)), Send(), demand=demand, tell=tell)
            self.assertEqual(tell.calls, 2, demand)
            self.assertEqual(words, [said])
            self.assertIsNone(state2["looked_since"])

    def test_a_tell_that_did_not_go_out_is_said(self):
        _, _, words = bs.run(SOURCE, {}, NOW, Fetch(doc()), Send(), demand=ASKED, tell=Tell("HTTP 501"))
        self.assertEqual(words, ["wall looked at (home page asked 3 s ago) · probepi NOT told (HTTP 501)"])

    def test_a_demand_that_could_not_be_read_is_said_on_the_wall(self):
        payload, _, _ = bs.run(SOURCE, {}, NOW, Fetch(doc()), Send(), demand=(None, "unread (Permission denied)"),
                               tell=Tell())
        self.assertEqual(payload["degraded"],
                         ["the hub's demand unread (Permission denied): probepi not told the wall is looked at"])

    def test_without_a_demand_nothing_is_told_or_said(self):
        tell = Tell()
        payload, state, words = bs.run(SOURCE, {}, NOW, Fetch(doc()), Send(), tell=tell)
        self.assertEqual((tell.calls, words, payload["degraded"], state["looked_since"]), (0, [], [], None))

    def test_a_wall_looked_at_that_probepi_has_not_seen_is_said(self):
        def report(seen, started=NOW - 5000):
            return dict(doc(), demand_at=seen, started_at=started)

        def degraded(report, since=NOW - bs.SEEN_S, read=None):
            fetch = Fetch(report) if read is None else Fetch(read)
            state = {"looked_since": since}
            if read is not None:
                _, state, _ = bs.run(SOURCE, {}, NOW - 60, Fetch(dict(report, at=NOW - 60)), Send())
                state["looked_since"] = since
            payload, _, _ = bs.run(SOURCE, state, NOW, fetch, Send(), demand=ASKED, tell=Tell("HTTP 501"))
            return payload["degraded"]

        self.assertEqual(degraded(report(None)), ["probepi has not seen the wall looked at — no new camera stills"])
        self.assertEqual(degraded(report(NOW - bs.SEEN_S - 1)),
                         ["probepi has not seen the wall looked at since 20:11Z — no new camera stills"])
        self.assertEqual(degraded(report(NOW - 30)), [], "seen half a minute ago")
        self.assertEqual(degraded(report(None), since=NOW - bs.SEEN_S + 1), [], "open for less than SEEN_S")
        self.assertEqual(degraded(report(None, started=NOW - bs.SEEN_S)), [], "a reader just started")
        self.assertEqual(degraded(report(None), read=bs.SourceError("timeout")), [],
                         "a held read is the read's to say")


class TestTellingProbepi(unittest.TestCase):
    """tell_probepi against urllib, stood in for: one empty POST, and why when it did not go out."""

    def test_an_empty_post_to_the_door(self):
        resp = mock.MagicMock()
        with mock.patch.object(bs.urllib.request, "urlopen", return_value=resp) as urlopen:
            self.assertIsNone(bs.tell_probepi("http://100.94.130.54:8733/bambu/demand"))
        req = urlopen.call_args.args[0]
        self.assertEqual((req.get_method(), req.full_url, req.data),
                         ("POST", "http://100.94.130.54:8733/bambu/demand", b""))

    def test_a_refusal_or_no_answer_is_why(self):
        for exc, why in ((bs.urllib.error.HTTPError("u", 501, "Unsupported method", {}, None), "HTTP 501"),
                         (bs.urllib.error.URLError(TimeoutError()), "timeout"),
                         (bs.urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")),
                          "[Errno 111] Connection refused")):
            with mock.patch.object(bs.urllib.request, "urlopen", side_effect=exc):
                self.assertEqual(bs.tell_probepi("http://x/bambu/demand"), why)


class TestJournal(unittest.TestCase):
    def test_one_line_names_the_exit_and_each_printer(self):
        payload, _, words = bs.run(SOURCE, {}, NOW, Fetch(doc()), Send())
        self.assertEqual(bs.journal_line(payload, words), "probepi read · a1 read · h2d offline · 1 lane")


if __name__ == "__main__":
    unittest.main()
