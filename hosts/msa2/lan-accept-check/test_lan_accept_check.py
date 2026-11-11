"""Every answer of lan-accept-check, fired against stand-ins for the boxes (ADR-0068 #9).

Each road read well and read badly; a door, read now and remembered; an unread box held, then
red by name past the bound; the box dark by design never red for it; the push each verdict
makes and the one it does not. The walk itself is modules/base/lan_accept.py's own suite;
here it only has to be the walk the gate runs (imported, never copied).
"""

import contextlib
import http.client
import io
import json
import os
import shlex
import tempfile
import unittest

import lan_accept_check as c

NOW = 1_760_000_000.0  # 2025-10-09T08:53:20Z


def iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


CLEAN_V4 = [
    "-P INPUT ACCEPT", "-P FORWARD DROP", "-N nixos-fw", "-N nixos-fw-accept", "-N nixos-fw-log-refuse",
    "-N nixos-fw-refuse", "-A INPUT -i wt0 -j ACCEPT", "-A INPUT -j nixos-fw",
    "-A nixos-fw -i lo -j nixos-fw-accept",
    "-A nixos-fw -m conntrack --ctstate RELATED,ESTABLISHED -j nixos-fw-accept",
    "-A nixos-fw -i wt0 -p tcp -m tcp --dport 22 -j nixos-fw-accept",
    "-A nixos-fw -p udp -m udp --dport 51820 -j nixos-fw-accept",
    "-A nixos-fw -j nixos-fw-log-refuse", "-A nixos-fw-accept -j ACCEPT",
    "-A nixos-fw-log-refuse -j nixos-fw-refuse", "-A nixos-fw-refuse -j DROP",
]
CLEAN_V6 = CLEAN_V4[:-4] + ["-A nixos-fw -p ipv6-icmp -j nixos-fw-accept"] + CLEAN_V4[-4:]
DOOR = "-A nixos-fw -p tcp -m tcp --dport 65000 -j nixos-fw-accept"
OPEN_V4 = CLEAN_V4[:7] + [DOOR] + CLEAN_V4[7:]
DOOR_TEXT = "v4: nixos-fw accepts from the LAN: -p tcp --dport 65000 -j nixos-fw-accept"


def doc(v4=CLEAN_V4, v6=CLEAN_V6, at=NOW - 60, host="box"):
    return {"schema": "lan-filter/v1", "collected_at": iso(at), "host": host,
            "filter_v4": v4, "filter_v6": v6}


class Estate:
    """Stand-ins for every road: msa2's iptables, nas's file, two URLs, hoststats' cache. Each
    box serves a clean table stamped a minute before the look, unless its spec says otherwise:
    v4/v6 (the table), at (its stamp), raw (the whole body), gone (nothing to read)."""

    PIS = ("wallpi", "watchpi", "forgepi", "buildpi")
    URLS = {"http://kopia/filter.json": "kopia", "http://nixci/filter.json": "nixci"}

    def __init__(self, tmp):
        self.now = NOW
        self.local, self.local_rc = ["\n".join(CLEAN_V4), "\n".join(CLEAN_V6)], 0
        self.spec = {box: {} for box in ("nas", "kopia", "nixci") + self.PIS}
        self.cache_path = os.path.join(tmp, "pihealth-cache.json")
        self.no_cache = False
        self.fetch_error = None

    def body(self, box):
        s = self.spec[box]
        if "raw" in s:
            return s["raw"]
        return json.dumps(doc(v4=s.get("v4", CLEAN_V4), v6=s.get("v6", CLEAN_V6),
                              at=s.get("at", self.now - 60), host=box))

    def write_cache(self):
        if os.path.exists(self.cache_path):
            os.remove(self.cache_path)
        if self.no_cache:
            return
        with open(self.cache_path, "w") as fh:
            json.dump({pi: {"fetched_at": iso(self.now - 30), "data": json.loads(self.body(pi))}
                       for pi in self.PIS if not self.spec[pi].get("gone")}, fh)

    def boxes(self):
        return [("msa2", "local"), ("nas", "file:/tank/.hubstats/nas-filter.json"),
                ("kopia", "url:http://kopia/filter.json"), ("nixci", "url:http://nixci/filter.json")] + [
            (pi, "pihealth:" + self.cache_path) for pi in self.PIS]

    def run(self, argv, timeout):
        if argv[0] in ("iptables", "ip6tables"):
            return self.local_rc, self.local[0 if argv[0] == "iptables" else 1]
        if argv[0] == "cat" and argv[1] == "/tank/.hubstats/nas-filter.json":
            s = self.spec["nas"]
            if "file" in s:
                return s["file"]
            return (1, "") if s.get("gone") else (0, self.body("nas"))
        raise AssertionError(argv)

    def fetch(self, url):
        box = self.URLS[url]
        if self.spec[box].get("gone"):
            raise self.spec[box].get("error") or OSError("connection refused")
        if self.fetch_error:
            raise self.fetch_error
        return self.body(box)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.e = Estate(self._tmp.name)
        self.state = {}

    def tearDown(self):
        self._tmp.cleanup()

    def look(self, now=NOW, dark=("wallpi",)):
        self.e.now = now
        self.e.write_cache()
        return c.look(self.e.boxes(), set(dark), 51820, "wt0", self.state, now,
                      run=self.e.run, fetch=self.e.fetch)


class TheRoads(Base):
    """Each road, read well and read badly."""

    def test_every_box_read_clean_is_green(self):
        kind, text, line = self.look()
        self.assertEqual((kind, text), ("ok", ""), line)
        self.assertIn("msa2 ok", line)
        self.assertIn("buildpi ok", line)

    def read(self, box):
        self.e.write_cache()
        return c.read(dict(self.e.boxes())[box], box, NOW, run=self.e.run, fetch=self.e.fetch)

    def unread(self, box):
        with self.assertRaises(c.Unread) as cm:
            self.read(box)
        return cm.exception.why

    def test_local_reads_both_families_here(self):
        self.assertEqual(self.read("msa2"), (CLEAN_V4, CLEAN_V6, NOW))

    def test_local_iptables_that_cannot_answer_is_unread(self):
        self.e.local_rc = 4
        self.assertEqual(self.unread("msa2"), "iptables-unread")
        self.e.local_rc = None
        self.assertEqual(self.unread("msa2"), "iptables-unread")

    def test_each_remote_road_reads_its_box(self):
        for box in ("nas", "kopia", "nixci", "watchpi"):
            self.assertEqual(self.read(box), (CLEAN_V4, CLEAN_V6, NOW - 60), box)

    def test_a_file_on_a_frozen_mount_is_unread_not_waited_for(self):
        self.e.spec["nas"]["file"] = (None, "")
        self.assertEqual(self.unread("nas"), "file-hung")

    def test_a_missing_file_is_unread(self):
        self.e.spec["nas"]["gone"] = True
        self.assertEqual(self.unread("nas"), "file-missing")

    def test_a_garbled_file_is_unread(self):
        self.e.spec["nas"]["raw"] = '{"filter_v4": ['
        self.assertEqual(self.unread("nas"), "unparseable")

    def test_a_fetch_that_fails_any_way_is_unread(self):
        self.e.spec["nixci"]["gone"] = True
        self.assertEqual(self.unread("nixci"), "fetch-failed")
        self.e.spec["nixci"]["error"] = http.client.IncompleteRead(b"{")  # not an OSError
        self.assertEqual(self.unread("nixci"), "fetch-failed")

    def test_a_table_the_box_could_not_read_is_unread_never_empty(self):
        self.e.spec["kopia"]["v4"] = None
        self.assertEqual(self.unread("kopia"), "table-unread")

    def test_an_undated_table_is_unread(self):
        self.e.spec["kopia"]["raw"] = json.dumps({"filter_v4": CLEAN_V4, "filter_v6": CLEAN_V6})
        self.assertEqual(self.unread("kopia"), "no-collected-at")

    def test_a_pi_hoststats_never_fetched_is_unread(self):
        self.e.spec["buildpi"]["gone"] = True
        self.assertEqual(self.unread("buildpi"), "never-fetched")

    def test_no_hoststats_cache_is_unread(self):
        self.e.no_cache = True
        self.assertEqual(self.unread("watchpi"), "cache-unreadable")


class TheVerdicts(Base):
    """What each box's answer makes of the row."""

    def test_a_door_is_red_at_once_and_named(self):
        self.e.spec["nixci"]["v4"] = OPEN_V4
        kind, text, line = self.look()
        self.assertEqual((kind, text), ("red", "nixci " + DOOR_TEXT))
        self.assertIn("nixci door", line)

    def test_doors_on_several_boxes_are_all_named(self):  # the drill: five boxes at once
        self.e.local[0] = "\n".join(OPEN_V4)
        for box in ("nas", "kopia", "nixci", "buildpi"):
            self.e.spec[box]["v4"] = OPEN_V4
        kind, text, _ = self.look()
        self.assertEqual(kind, "red")
        self.assertEqual(text, "; ".join("%s %s" % (box, DOOR_TEXT)
                                         for box in ("msa2", "nas", "kopia", "nixci", "buildpi")))

    def test_a_port_a_container_publishes_is_red_and_named(self):  # ADR-0068 #10
        self.e.spec["forgepi"]["v4"] = CLEAN_V4 + [
            "-N DOCKER", "-A FORWARD -o docker0 -j DOCKER",
            "-A DOCKER -d 172.16.0.2/32 ! -i docker0 -o docker0 -p tcp -m tcp --dport 80 -j ACCEPT"]
        kind, text, line = self.look()
        self.assertEqual((kind, text), ("red", "forgepi v4: DOCKER forwards from the LAN: "
                                        "-d 172.16.0.2/32 ! -i docker0 -o docker0 -p tcp --dport 80 -j ACCEPT"))
        self.assertIn("forgepi door", line)

    def test_a_box_that_hands_on_what_no_rule_claims_is_red_and_named(self):  # ADR-0068 #11
        self.e.spec["buildpi"]["v4"] = [x.replace("-P FORWARD DROP", "-P FORWARD ACCEPT") for x in CLEAN_V4]
        kind, text, line = self.look()
        self.assertEqual((kind, text), ("red", "buildpi v4: a packet from the LAN can reach the end of "
                                        "FORWARD and take its ACCEPT policy — the box hands on what no "
                                        "rule allows"))
        self.assertIn("buildpi door", line)

    def test_a_door_stays_red_until_a_table_shows_it_gone(self):
        self.e.spec["kopia"]["v4"] = OPEN_V4
        self.look()
        self.e.spec["kopia"]["gone"] = True  # kopia goes dark after the door was seen
        kind, text, _ = self.look(now=NOW + 1200)
        self.assertEqual((kind, text), ("red", "kopia (read 21m ago) " + DOOR_TEXT))
        self.e.spec["kopia"] = {}
        self.assertEqual(self.look(now=NOW + 1500)[0:2], ("ok", ""))

    def test_an_unread_box_is_held_then_red_by_name(self):
        self.e.spec["nixci"]["gone"] = True
        kind, text, line = self.look()
        self.assertEqual((kind, text), ("hold", ""))
        self.assertIn("nixci held fetch-failed", line)
        self.assertEqual(self.look(now=NOW + c.DEFER_S)[0], "hold")
        kind, text, _ = self.look(now=NOW + c.DEFER_S + 1)
        self.assertEqual((kind, text), ("red", "unread-9m-nixci-fetch-failed"))

    def test_a_box_seen_before_counts_its_blindness_from_its_last_table(self):
        self.look()  # nixci read, its table a minute old
        self.e.spec["nixci"]["gone"] = True
        self.assertEqual(self.look(now=NOW + 300)[0], "ok")  # the last table is still fresh
        self.assertEqual(self.look(now=NOW + 900)[0], "hold")  # 16 min old: stale, held
        kind, text, _ = self.look(now=NOW + 900 + c.DEFER_S + 1)
        self.assertEqual((kind, text), ("red", "unread-25m-nixci-fetch-failed"))

    def test_a_table_that_stopped_moving_is_stale(self):
        self.e.spec["nas"]["at"] = NOW - c.STALE_S - 60
        _, _, line = self.look()
        self.assertIn("nas held stale-12m", line)
        kind, text, _ = self.look(now=NOW + c.DEFER_S + 1)
        self.assertEqual((kind, text), ("red", "unread-21m-nas-stale-21m"))

    def test_a_clock_far_ahead_is_not_a_fresh_table(self):
        self.e.spec["kopia"]["at"] = NOW + 3600
        _, _, line = self.look()
        self.assertIn("kopia held clock-ahead-60m", line)

    def test_the_wall_dark_by_design_is_never_red_for_it(self):
        self.e.spec["wallpi"]["gone"] = True
        kind, text, line = self.look()
        self.assertEqual((kind, text), ("ok", ""))
        self.assertIn("wallpi dark (never read)", line)
        self.assertEqual(self.look(now=NOW + 86400)[0:2], ("ok", ""))

    def test_the_wall_read_and_then_dark_is_never_red_for_it(self):
        self.look()
        self.e.spec["wallpi"]["at"] = NOW - 60  # the cache keeps its last table all night
        kind, text, line = self.look(now=NOW + 8 * 3600)
        self.assertEqual((kind, text), ("ok", ""))
        self.assertIn("wallpi dark (read 481m ago)", line)

    def test_the_same_box_not_dark_by_design_is_red(self):
        self.e.spec["wallpi"]["gone"] = True
        self.look(dark=())
        kind, text, _ = self.look(now=NOW + c.DEFER_S + 1, dark=())
        self.assertEqual((kind, text), ("red", "unread-9m-wallpi-never-fetched"))

    def test_a_door_on_the_wall_stays_red_while_it_is_dark(self):
        self.e.spec["wallpi"].update(v4=OPEN_V4, at=NOW - 60)
        self.assertEqual(self.look()[0], "red")
        kind, text, _ = self.look(now=NOW + 8 * 3600)
        self.assertEqual((kind, text), ("red", "wallpi (read 481m ago) " + DOOR_TEXT))

    def test_a_door_outranks_a_held_box(self):
        self.e.spec["nixci"]["gone"] = True
        self.e.spec["nas"]["v4"] = OPEN_V4
        kind, text, line = self.look()
        self.assertEqual((kind, text), ("red", "nas " + DOOR_TEXT))
        self.assertIn("nixci held", line)

    def test_a_table_the_walk_cannot_take_is_red(self):
        self.e.spec["kopia"].update(v4=[], v6=[])
        kind, text, _ = self.look()
        self.assertEqual(kind, "red")
        self.assertIn("kopia v4: INPUT never jumps to nixos-fw — unread", text)

    def test_a_road_that_crashes_is_that_box_unread(self):
        self.e.fetch_error = RuntimeError("a bug in a road")
        _, _, line = self.look()
        self.assertEqual(self.state["kopia"]["why"], "fetch-failed")
        self.assertIn("kopia held fetch-failed", line)

    def test_a_long_red_is_cut_for_the_row_and_whole_in_the_journal(self):
        many = CLEAN_V4[:7] + ["-A nixos-fw -p tcp -m tcp --dport %d -j nixos-fw-accept" % p
                               for p in range(1000, 1040)] + CLEAN_V4[7:]
        self.e.local[0] = "\n".join(many)
        kind, text, line = self.look()
        self.assertEqual(kind, "red")
        self.assertLessEqual(len(text), c.MAX_ERROR)
        self.assertTrue(text.endswith("…(+more, journal)"))
        self.assertIn("--dport 1039", line)


class ThePush(Base):
    """What reaches the row: green, red with its text, or nothing while held."""

    def once(self, now=NOW):
        self.posts = []
        self.e.now = now
        self.e.write_cache()
        state_path = os.path.join(self._tmp.name, "state.json")
        return c.once(self.e.boxes(), {"wallpi"}, 51820, "wt0", state_path,
                      "http://gatus/x", "tok", now=now, run=self.e.run, fetch=self.e.fetch,
                      post=lambda url, tok, ok, err: self.posts.append((ok, err)))

    def test_green_pushes_success(self):
        self.once()
        self.assertEqual(self.posts, [(True, "")])

    def test_red_pushes_its_text(self):
        self.e.spec["nixci"]["v4"] = OPEN_V4
        self.once()
        self.assertEqual(self.posts, [(False, "nixci " + DOOR_TEXT)])

    def test_held_pushes_nothing_and_the_clock_survives_the_restart(self):
        self.e.spec["nixci"]["gone"] = True
        self.once()
        self.assertEqual(self.posts, [])
        self.once(now=NOW + c.DEFER_S + 1)  # a new process: the unread clock came from disk
        self.assertEqual(self.posts, [(False, "unread-9m-nixci-fetch-failed")])

    def test_a_garbled_state_file_starts_over_rather_than_crash(self):
        with open(os.path.join(self._tmp.name, "state.json"), "w") as fh:
            fh.write("{not json")
        self.once()
        self.assertEqual(self.posts, [(True, "")])


class TheArguments(unittest.TestCase):
    """The reporter as the module renders it (LAN_ACCEPT_ARGS, from the flake check)."""

    def test_the_module_reads_every_estate_box_and_only_the_wall_is_dark(self):
        argv = shlex.split(os.environ["LAN_ACCEPT_ARGS"])
        boxes, dark, i = {}, [], 0
        while i < len(argv):
            if argv[i] == "--box":
                box, road = c.parse_box(argv[i + 1])
                self.assertNotIn(box, boxes, "a box read twice")
                boxes[box] = road.partition(":")[0]
            elif argv[i] == "--dark":
                dark.append(argv[i + 1])
            i += 2 if argv[i].startswith("--") else 1
        self.assertEqual(boxes, {"msa2": "local", "nas": "file", "kopia": "url", "nixci": "url",
                                 "forgebee": "url", "wallbee": "url",
                                 "wallpi": "pihealth", "watchpi": "pihealth",
                                 "forgepi": "pihealth", "buildpi": "pihealth",
                                 "probepi": "pihealth"})
        self.assertEqual(dark, ["wallpi"])

    def test_a_box_that_is_not_read_cannot_be_dark(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            c.main(["--box", "msa2=local", "--dark", "wallpi", "--mesh-port", "51820",
                    "--mesh-iface", "wt0", "--state", "/x", "--push-url", "u", "--token-file", "/x"])

    def test_a_road_it_does_not_know_is_refused(self):
        for bad in ("msa2", "msa2=ssh:root@x", "nas=file:", "=local"):
            with self.assertRaises(Exception, msg=bad):
                c.parse_box(bad)


if __name__ == "__main__":
    unittest.main()
