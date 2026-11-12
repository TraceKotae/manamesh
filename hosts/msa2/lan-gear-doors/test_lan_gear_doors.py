"""lan-gear-doors, every branch against fakes — and the probe's keys against the judge's contract,
the probe run for real with a stand-in `ip` and `ping` (checks.lan-gear-doors-tests in flake.nix).

Env from the gate: LAN_GEAR_DOORS_JSON (control/lan/doors.nix rendered), LAN_GEAR_DOORS_ARGS (the
judge's arguments as msa2 renders them), GEAR_DOORS_PROBE (modules/gear-doors/probe.sh). A suite run
without them skips those three tests, never passes them."""

import contextlib
import io
import json
import os
import shlex
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

import lan_gear_doors as g

NOW = 1_800_000_000.0
AT = g.datetime.fromtimestamp(NOW - 600, g.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

DOORS = {
    "lookouts": {"25": "nas", "26": "watchpi", "27": "kopia", "28": "msa2", "31": "probepi", "36": "buildpi"},
    "switchLegs": ["25", "26", "27", "28"],
    "answers": {
        "*": {"switch ping": "its ping", "router udp/161": "the snmp gap",
              "router-ll tcp/80": "v6 gap", "router-ll tcp/443": "v6 gap"},
        "28": {"mgmt-1 udp/161": "omada-stats snmp", "mgmt-2 tcp/443": "omada-stats api"},
        "wan": {},
    },
}
ROADS = {box: f"local:/{box}" for box in DOORS["lookouts"].values()}


def results(net, **over):
    """A look as the gear is today: everything closed but the record's answers, the controls up."""
    r = {}
    for key in g.expected_keys(DOORS, net):
        r[key] = "filtered" if "tcp/" in key else ("filtered" if "udp/" in key else "none")
    r.update({"router ping": "answer", "router-ll ping": "answer", "router udp/161": "answer",
              "router-ll tcp/80": "open", "router-ll tcp/443": "open"})
    if net in DOORS["switchLegs"]:
        r["switch ping"] = "answer"
    if net == "28":
        r.update({"mgmt-1 udp/161": "answer", "mgmt-2 tcp/443": "open"})
    r.update({k.replace("_", " ").replace("~", "/"): v for k, v in over.items()})
    return r


def look(net, at=AT, **over):
    return {"schema": "gear-doors/v1", "collected_at": at, "host": DOORS["lookouts"][net],
            "net": net, "error": None, "results": results(net, **over)}


class Fakes:
    def __init__(self, looks=None, wan=None, fail_send=False):
        self.looks = looks if looks is not None else {n: look(n) for n in DOORS["lookouts"]}
        self.wan_results = wan
        self.sent = []
        self.fail_send = fail_send

    def read(self, road, box):
        net = next(n for n, b in DOORS["lookouts"].items() if b == box)
        doc = self.looks.get(net)
        if isinstance(doc, g.Unread):
            raise doc
        return doc

    def send(self, title, body, priority, tags):
        if self.fail_send:
            return "URLError: down"
        self.sent.append((title, body, priority, tags))
        return None

    def wan(self):
        if isinstance(self.wan_results, g.Unread):
            raise self.wan_results
        return self.wan_results

    def check(self, state, now=NOW, wan=False, unread_after=3):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            g.check(DOORS, ROADS, state, now, self.send, wan=self.wan if wan else None,
                    read=self.read, unread_after=unread_after)
        return out.getvalue()


WAN_CLEAN = {"wan ping": "answer", "wan tcp/22": "filtered", "wan tcp/80": "filtered", "wan tcp/443": "filtered"}


class TestTheRecord(unittest.TestCase):
    def write(self, doors):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump(doors, fh)
        self.addCleanup(os.unlink, path)
        return path

    def test_the_estates_record_loads(self):
        path = os.environ.get("LAN_GEAR_DOORS_JSON")
        if not path:
            self.skipTest("LAN_GEAR_DOORS_JSON unset (the gate sets it)")
        doors = g.load_doors(path)
        # The device-SSH door is the end state #7 brings: closed, so it is paged while it answers.
        self.assertFalse(g.declared(doors, "28", "router-ll tcp/22"))
        self.assertTrue(g.declared(doors, "28", "mgmt-2 tcp/443"))
        self.assertFalse(g.declared(doors, "25", "mgmt-2 tcp/443"))

    def test_the_record_refuses_what_it_cannot_mean(self):
        bad = [
            {**DOORS, "lookouts": {}},
            {**DOORS, "switchLegs": ["29"]},
            {**DOORS, "answers": {**DOORS["answers"], "29": {}}},
            {**DOORS, "answers": {"*": {"router tcp/8080": "no such door"}}},
            {**DOORS, "answers": {"*": {"router ping": "a control is no door"}}},
            {**DOORS, "answers": {"*": {"router tcp/22": " "}}},
            {**DOORS, "answers": {"*": {"wan tcp/22": "the wrong scope"}}},
            {**DOORS, "answers": {"wan": {"router tcp/22": "the wrong scope"}}},
        ]
        for doors in bad:
            with self.subTest(doors=doors):
                with self.assertRaises(ValueError):
                    g.load_doors(self.write(doors))


class TestChecks(unittest.TestCase):
    def test_as_recorded_says_nothing(self):
        f = Fakes()
        out = f.check({}, wan=False)
        self.assertEqual(f.sent, [])
        self.assertIn("read 6 of 6 looks; every door as control/lan/doors.nix says", out)

    def test_an_open_door_is_paged_once_and_its_close_said(self):
        f = Fakes({n: look(n, **{"router-ll_tcp~22": "open"}) for n in DOORS["lookouts"]})
        state = {}
        f.check(state)
        self.assertEqual(len(f.sent), 1)
        title, body, prio, _ = f.sent[0]
        self.assertEqual((title, prio), ("Network gear: a door answers", 4))
        self.assertIn("the router's IPv6 link-local, SSH (tcp/22) answers from 25 (nas), 26 (watchpi), "
                      "27 (kopia), 28 (msa2), 31 (probepi), 36 (buildpi)", body)
        f.check(state)
        self.assertEqual(len(f.sent), 1, "said once, never again while it stands")
        f.looks = {n: look(n) for n in DOORS["lookouts"]}
        f.check(state)
        self.assertEqual(len(f.sent), 2)
        title, body, prio, _ = f.sent[1]
        self.assertEqual((title, prio), ("Network gear: as recorded again", 2))
        self.assertIn("SSH (tcp/22) is closed again from 25 (nas)", body)
        self.assertEqual(state["doors"], {})

    def test_a_refused_tcp_door_counts_as_reached(self):
        f = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "31": look("31", **{"router_tcp~443": "refused"})})
        f.check({})
        self.assertIn("the router's own address (.1), HTTPS (tcp/443) answers from 31 (probepi)", f.sent[0][1])

    def test_a_recorded_answer_that_stops_is_a_note(self):
        f = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "36": look("36", **{"router_udp~161": "filtered"})})
        state = {}
        f.check(state)
        title, body, prio, _ = f.sent[0]
        self.assertEqual(prio, 3)
        self.assertIn("SNMP (udp/161) no longer answers from 36 (buildpi) — doors.nix says it does: the snmp gap", body)
        f.looks["36"] = look("36")
        f.check(state)
        self.assertIn("SNMP (udp/161) answers again from 36 (buildpi)", f.sent[1][1])

    def test_a_message_ntfy_did_not_take_is_said_next_check(self):
        f = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "25": look("25", **{"mgmt-3_tcp~443": "open"})},
                  fail_send=True)
        state = {}
        out = f.check(state)
        self.assertIn("page 1 NOT sent", out)
        self.assertFalse(state["doors"]["25|mgmt-3 tcp/443"]["said"])
        f.fail_send = False
        f.check(state)
        self.assertEqual(len(f.sent), 1)
        self.assertIn("the switch at 192.168.0.3, HTTPS (tcp/443) answers from 25 (nas)", f.sent[0][1])

    def test_a_lookout_unread_three_checks_is_noted_once_and_its_return_said(self):
        f = Fakes()
        state = {}

        def hourly(i, watchpi_unread):
            now = NOW + i * 3600
            fresh = g.datetime.fromtimestamp(now - 60, g.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            f.looks = {n: look(n, at=fresh) for n in DOORS["lookouts"]}
            if watchpi_unread:
                f.looks["26"] = g.Unread("never fetched")
            f.check(state, now=now)
        for i in range(3):
            hourly(i, True)
        self.assertEqual(len(f.sent), 1)
        title, body, prio, _ = f.sent[0]
        self.assertEqual((title, prio), ("Doors watch cannot look from watchpi", 3))
        self.assertIn("watchpi (26): never fetched, 3 checks since", body)
        hourly(3, True)
        self.assertEqual(len(f.sent), 1, "noted once")
        hourly(4, False)
        self.assertEqual(len(f.sent), 2)
        self.assertEqual(f.sent[1][0], "Doors watch looks from watchpi again")
        self.assertEqual(state["unread"], {})

    def test_a_note_after_one_check_counts_in_the_singular(self):
        # The runbook's drill notes after one check (--unread-after 1); 2026-10-23 it said "1 checks".
        f = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "25": g.Unread("no look on the tank")})
        state = {}
        f.check(state, unread_after=1)
        self.assertIn("nas (25): no look on the tank, 1 check since", f.sent[0][1])
        f.looks["25"] = look("25")
        f.check(state, unread_after=1)
        self.assertIn("(1 check)", f.sent[1][1])

    def test_an_unread_that_ends_before_its_note_says_nothing(self):
        f = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "27": g.Unread("fetch failed")})
        state = {}
        f.check(state)
        f.looks["27"] = look("27")
        f.check(state)
        self.assertEqual(f.sent, [])
        self.assertEqual(state["unread"], {})

    def test_a_box_that_did_not_reach_the_router_reads_nothing_of_that_family(self):
        # Its link is gone: every door looks closed — and must not count as closed.
        f = Fakes({**{n: look(n) for n in DOORS["lookouts"]},
                   "31": look("31", **{"router_ping": "none", "router-ll_tcp~22": "open"})})
        state = {}
        out = f.check(state)
        self.assertIn("unread: probepi (31) — router ping none", out)
        # The v6 family still read: the open SSH there is paged.
        self.assertIn("SSH (tcp/22) answers from 31 (probepi)", f.sent[0][1])
        self.assertNotIn("31|mgmt-1 tcp/22", state["doors"])

    def test_a_stale_look_a_wrong_network_and_an_error_are_unread(self):
        cases = {
            "stale": (look("25", at="2020-01-01T00:00:00Z"), "stale"),
            "ahead": (look("25", at=g.datetime.fromtimestamp(NOW + 3600, g.timezone.utc)
                           .strftime("%Y-%m-%dT%H:%M:%SZ")), "ahead"),
            "network": ({**look("25"), "net": "36"}, "looked from 36"),
            "nowhere": ({**look("25"), "net": None, "error": "no address"}, "looked from no network (no address)"),
            "schema": ({**look("25"), "schema": "x"}, "not a gear-doors/v1 look"),
        }
        for name, (doc, why) in cases.items():
            with self.subTest(name):
                f = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "25": doc})
                out = f.check({})
                self.assertIn(f"unread: nas (25) — ", out)
                self.assertIn(why, out)
                self.assertEqual(f.sent, [])

    def test_a_door_the_look_lacks_or_could_not_probe_is_unread_not_closed(self):
        r = look("27")
        del r["results"]["mgmt-4 tcp/80"]
        r["results"]["mgmt-4 tcp/22"] = "error:Bad_file_descriptor"
        f = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "27": r})
        out = f.check({})
        self.assertIn("unread: kopia (27) — 2 doors unread", out)

    def test_a_look_of_the_wrong_shape_is_unread_never_a_crash(self):
        r = look("31")
        r["results"]["router tcp/22"] = ["open"]
        r["results"]["router tcp/80"] = {"v": 1}
        r["results"]["router-ll ping"] = None
        f = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "31": r})
        out = f.check({})
        self.assertIn("unread: probepi (31) — router-ll ping None; 2 doors unread", out)
        f2 = Fakes({**{n: look(n) for n in DOORS["lookouts"]}, "31": {**look("31"), "results": ["x"]}})
        self.assertIn("unread: probepi (31) — no results", f2.check({}))

    def test_each_wan_side_address_is_looked_at_by_its_interface(self):
        f = Fakes(wan={"pe-wan1_poe": {**WAN_CLEAN, "wan tcp/443": "open"}, "inf.7": WAN_CLEAN})
        state = {}
        out = f.check(state, wan=True)
        self.assertIn("read 8 of 8 looks", out)
        self.assertEqual(len(f.sent), 1)
        self.assertIn("the router's WAN-side address on pe-wan1_poe, HTTPS (tcp/443) answers from msa2", f.sent[0][1])
        self.assertNotIn("inf.7", f.sent[0][1])
        # the SNMP walk fails next: the WAN is unread as a whole, and its standing finding stands
        f.wan_results = g.Unread("the router's SNMP timed out")
        out = f.check(state, wan=True)
        self.assertIn("unread: WAN (wan) — the router's SNMP timed out", out)
        self.assertNotIn("forgotten", out)
        self.assertTrue(state["doors"]["wan:pe-wan1_poe|wan tcp/443"]["said"])
        f.wan_results = {"pe-wan1_poe": WAN_CLEAN, "inf.7": WAN_CLEAN}
        f.check(state, wan=True)
        self.assertIn("the router's WAN-side address on pe-wan1_poe, HTTPS (tcp/443) is closed again from msa2", f.sent[1][1])

    def test_a_wan_side_address_that_does_not_answer_ping_is_unread(self):
        f = Fakes(wan={"pe-wan1_poe": WAN_CLEAN, "inf.7": {**WAN_CLEAN, "wan ping": "none", "wan tcp/22": "open"}})
        out = f.check({}, wan=True)
        self.assertIn("unread: WAN inf.7 (wan:inf.7) — wan ping none", out)
        self.assertEqual(f.sent, [], "a look that did not reach the address says nothing of its doors")

    def test_a_watch_the_record_dropped_is_forgotten(self):
        state = {"doors": {"29|router tcp/22": {"deviation": "open", "said": True, "since": "x"}}}
        out = Fakes().check(state)
        self.assertIn("forgotten: 29|router tcp/22", out)
        self.assertEqual(state["doors"], {})

    def test_a_door_the_record_learns_to_name_stops_its_page(self):
        f = Fakes({n: look(n, **{"router-ll_tcp~22": "open"}) for n in DOORS["lookouts"]})
        state = {}
        f.check(state)
        named = json.loads(json.dumps(DOORS))
        named["answers"]["*"]["router-ll tcp/22"] = "device SSH on, at Daniel's word"
        with contextlib.redirect_stdout(io.StringIO()):
            g.check(named, ROADS, state, NOW, f.send, read=f.read)
        self.assertIn("SSH (tcp/22) answers, and doors.nix names it now from 25 (nas)", f.sent[1][1])
        self.assertEqual(state["doors"], {})


class TestRoads(unittest.TestCase):
    def test_each_road_fails_as_unread(self):
        with self.assertRaises(g.Unread):
            g.read_look("local:/nonexistent/x.json", "msa2")
        with self.assertRaisesRegex(g.Unread, "hung"):
            g.read_look("file:/tank/x", "nas", run=lambda argv, t: (None, ""))
        with self.assertRaisesRegex(g.Unread, "no look on the tank"):
            g.read_look("file:/tank/x", "nas", run=lambda argv, t: (1, ""))
        with self.assertRaisesRegex(g.Unread, "unparseable"):
            g.read_look("file:/tank/x", "nas", run=lambda argv, t: (0, "{"))

        def boom(url):
            raise OSError("refused")
        with self.assertRaisesRegex(g.Unread, "fetch failed"):
            g.read_look("url:http://x/y", "kopia", fetch=boom)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"watchpi": {"data": {"schema": "pihealth/v1"}}, "probepi": "x"}, fh)
        self.addCleanup(os.unlink, fh.name)
        with self.assertRaisesRegex(g.Unread, "carry no look"):
            g.read_look(f"pihealth:{fh.name}", "watchpi")
        with self.assertRaisesRegex(g.Unread, "never fetched"):
            g.read_look(f"pihealth:{fh.name}", "probepi")
        with self.assertRaisesRegex(g.Unread, "never fetched"):
            g.read_look(f"pihealth:{fh.name}", "buildpi")

    def test_the_pis_look_rides_their_facts(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"buildpi": {"data": {"schema": "pihealth/v1", "gear_doors": look("36")}}}, fh)
        self.addCleanup(os.unlink, fh.name)
        self.assertEqual(g.read_look(f"pihealth:{fh.name}", "buildpi")["net"], "36")


class TestWanAddress(unittest.TestCase):
    def test_every_global_address_by_its_interface_or_unread(self):
        rows = [("192.168.0.1", "inf.1"), ("100.64.3.4", "cgnat"), ("203.0.113.9", "doc"),
                ("8.8.4.4", "pe-wan1_poe"), ("1.1.1.1", "inf.7"), ("999.1.1.1", "junk")]
        self.assertEqual(g.wan_addresses(rows), {"pe-wan1_poe": "8.8.4.4", "inf.7": "1.1.1.1"})
        with self.assertRaisesRegex(g.Unread, "no global address"):
            g.wan_addresses([("192.168.0.1", "inf.1"), ("100.64.0.1", "x"), ("999.1.1.1", "y")])

    def test_a_timed_out_walk_never_carries_the_passphrase(self):
        def timeout(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, 30)
        with mock.patch.object(g.shutil, "which", return_value="/bin/snmpwalk"), \
                mock.patch.object(g.subprocess, "run", side_effect=timeout):
            try:
                g.snmp_walk("192.168.0.1", "wallpi", "s3cr#t-pass", ".1.3.6.1.2.1.4.20.1.2")
            except g.Unread as exc:
                self.assertNotIn("s3cr#t-pass", str(exc))
                self.assertIsNone(exc.__cause__)
                self.assertTrue(exc.__suppress_context__)
            else:
                self.fail("no Unread")

    def test_the_walks_are_read_for_addresses_and_their_interfaces(self):
        # The shape firmware 1.2.1 answers with (2026-10-23, read on msa2 with -On).
        walks = {
            ".1.3.6.1.2.1.4.20.1.2": ".1.3.6.1.2.1.4.20.1.2.192.168.0.1 = INTEGER: 13\n"
                                     ".1.3.6.1.2.1.4.20.1.2.8.8.4.4 = INTEGER: 35\n"
                                     ".1.3.6.1.2.1.4.20.1.2.1.1.1.1 = INTEGER: 33\n"
                                     ".1.3.6.1.2.1.4.20.1.2.9.9.9.9 = INTEGER: 77\n",
            ".1.3.6.1.2.1.2.2.1.2": ".1.3.6.1.2.1.2.2.1.2.13 = STRING: default/inf.1\n"
                                    '.1.3.6.1.2.1.2.2.1.2.33 = STRING: "default/inf.7"\n'
                                    ".1.3.6.1.2.1.2.2.1.2.35 = STRING: default/pe-wan1_poe\n",
        }
        rows = g.snmp_addresses("h", "u", "p", walk=lambda h, u, p, oid: walks[oid])
        self.assertEqual(sorted(rows), [("1.1.1.1", "inf.7"), ("192.168.0.1", "inf.1"),
                                        ("8.8.4.4", "pe-wan1_poe"), ("9.9.9.9", "if77")])

    def test_the_wan_look_wants_the_snmp_credentials(self):
        with self.assertRaisesRegex(g.Unread, "OMADA_SNMP_AUTH_PASS"):
            g.look_at_wan({"OMADA_SNMP_HOST": "h", "OMADA_SNMP_USER": "u"})
        asked = []
        r = g.look_at_wan({"OMADA_SNMP_HOST": "h", "OMADA_SNMP_USER": "u", "OMADA_SNMP_AUTH_PASS": "p"},
                          addresses=lambda h, u, p: [("192.168.0.1", "inf.1"), ("8.8.4.4", "pe-wan1_poe"),
                                                     ("1.1.1.1", "inf.7")],
                          tcp=lambda a, p: asked.append(a) or f"t{p}", ping=lambda a: "answer")
        one = {"wan ping": "answer", "wan tcp/22": "t22", "wan tcp/80": "t80", "wan tcp/443": "t443"}
        self.assertEqual(r, {"pe-wan1_poe": one, "inf.7": one})
        self.assertEqual(set(asked), {"8.8.4.4", "1.1.1.1"})
        self.assertNotIn("8.8.4.4", json.dumps(r))  # the look carries verdicts, never the address


class TestStateAndArgs(unittest.TestCase):
    def test_a_state_it_cannot_read_is_its_own_fault(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            fh.write('{"schema": "something else"}')
        self.addCleanup(os.unlink, fh.name)
        with self.assertRaises(ValueError):
            g.load_state(fh.name)
        self.assertEqual(g.load_state(fh.name + ".absent"), {})

    def test_a_lookout_without_a_road_is_refused(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(DOORS, fh)
        self.addCleanup(os.unlink, fh.name)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            g.main(["--doors", fh.name, "--box", "nas=local:/x", "--no-wan", "--state", "/x", "--ntfy", "http://x"])

    def test_msa2_renders_a_road_for_every_lookout(self):
        args = os.environ.get("LAN_GEAR_DOORS_ARGS")
        path = os.environ.get("LAN_GEAR_DOORS_JSON")
        if not (args and path):
            self.skipTest("LAN_GEAR_DOORS_ARGS/LAN_GEAR_DOORS_JSON unset (the gate sets them)")
        argv = shlex.split(args)
        roads = dict(g.parse_box(argv[i + 1]) for i, a in enumerate(argv) if a == "--box")
        doors = g.load_doors(path)
        self.assertEqual(set(roads), set(doors["lookouts"].values()))
        kinds = {box: road.partition(":")[0] for box, road in roads.items()}
        self.assertEqual(kinds["msa2"], "local")
        self.assertEqual(kinds["nas"], "file")
        self.assertEqual(kinds["kopia"], "url")
        self.assertEqual(kinds["wallbee"], "url")
        self.assertTrue(roads["wallbee"].endswith(":8733/gear-doors.json"), roads["wallbee"])
        self.assertEqual(kinds["probepi"], "pihealth")
        self.assertIn("--env-file", argv)
        self.assertNotIn("--no-wan", argv)


class TestTheProbe(unittest.TestCase):
    """modules/gear-doors/probe.sh run for real: no network here, a stand-in `ip` names a route and
    an address, a stand-in `ping` answers nothing. Its keys must be the judge's, exactly."""

    def run_probe(self, ip_route, ip_addr, leg):
        probe = os.environ.get("GEAR_DOORS_PROBE")
        if not probe:
            self.skipTest("GEAR_DOORS_PROBE unset (the gate sets it)")
        d = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ["rm", "-rf", d])
        bin_ = os.path.join(d, "bin")
        os.mkdir(bin_)
        bash = shutil.which("bash")  # the build sandbox has no /usr/bin/env
        stubs = {
            "ip": f"#!{bash}\ncase \"$*\" in\n"
                  f"  *'route show default'*) printf '%s\\n' {shlex.quote(ip_route)} ;;\n"
                  f"  *'addr show'*) printf '%s\\n' {shlex.quote(ip_addr)} ;;\nesac\n",
            "ping": f"#!{bash}\nexit 1\n",
        }
        for name, body in stubs.items():
            path = os.path.join(bin_, name)
            with open(path, "w") as fh:
                fh.write(body)
            os.chmod(path, stat.S_IRWXU)
        out = os.path.join(d, "look.json")
        env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"}
        done = subprocess.run(["bash", probe, out, leg], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(out) as fh:
            return json.load(fh)

    def test_its_keys_are_the_judges(self):
        route = "default via 192.168.36.1 dev wld0 proto dhcp metric 600"
        addr = "3: wld0    inet 192.168.36.2/24 brd 192.168.36.255 scope global dynamic wld0"
        for leg, keys in (("0", g.BASE_KEYS), ("1", g.BASE_KEYS + g.SWITCH_KEYS)):
            with self.subTest(leg=leg):
                doc = self.run_probe(route, addr, leg)
                self.assertEqual(doc["schema"], g.LOOK_SCHEMA)
                self.assertEqual((doc["net"], doc["iface"], doc["addr"]), ("36", "wld0", "192.168.36.2/24"))
                self.assertIsNone(doc["error"])
                self.assertEqual(set(doc["results"]), set(keys))
                self.assertIsNotNone(g.stamp(doc["collected_at"]))
                # Every value in the judge's vocabulary, or an error it reads as unread.
                odd = {k: v for k, v in doc["results"].items()
                       if v not in g.REACHED | g.CLOSED and not v.startswith("error:")}
                self.assertEqual(odd, {})
                self.assertEqual(doc["results"]["router ping"], "none")  # the stand-in ping

    def test_without_a_route_it_says_so(self):
        doc = self.run_probe("", "", "1")
        self.assertIsNone(doc["net"])
        self.assertEqual(doc["results"], {})
        self.assertIn("no address on a 192.168.x network", doc["error"])
        with self.assertRaisesRegex(g.Unread, "looked from no network"):
            g.check_look(doc, "36", g.stamp(doc["collected_at"]))


if __name__ == "__main__":
    unittest.main()
