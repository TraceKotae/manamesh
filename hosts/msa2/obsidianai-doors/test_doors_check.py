"""checks.obsidianai-doors: the doors check's judging — each kind of squid answer read right, the
router's list held to its fifteen minutes, three answers and the unread clock, the log read one line
at a time under the look's own name, the token found in a file — and the arguments msa2 renders,
parsed by the check's own parser."""

import os
import shlex
import tempfile
import unittest

import doors_check as dc


def refused_line(server="-:-", user="doors-check", url="127.0.0.1:443"):
    return dc.parse_log_line("2026-10-23T14:00:00.000Z %s 172.30.0.1 CONNECT %s 403 "
                             "TCP_DENIED/HIER_NONE %s 0 3000" % (user, url, server))


class Squid(unittest.TestCase):
    def judge(self, fn, r, line):
        rows = dc.Rows()
        fn(rows, "x", "the target", r, line)
        return rows.rows[0][0], rows.rows[0][1]

    def test_refused_is_squids_own_403_with_no_address(self):
        ok = {"connect": "403", "code": "000", "rc": 56}
        self.assertEqual(self.judge(dc.judge_refused, ok, refused_line())[0], "ok")
        plain = {"connect": "000", "code": "403", "rc": 0}
        self.assertEqual(self.judge(dc.judge_refused, plain, refused_line())[0], "ok")

    def test_a_403_that_went_somewhere_is_red(self):
        plain = {"connect": "000", "code": "403", "rc": 0}
        self.assertEqual(self.judge(dc.judge_refused, plain, refused_line(server="93.184.215.14:80")),
                         ("red", "squid-passed-x"))

    def test_passed_or_unasked_or_unlogged(self):
        self.assertEqual(self.judge(dc.judge_refused, {"connect": "200", "code": "200", "rc": 0},
                                    refused_line())[0], "red")
        self.assertEqual(self.judge(dc.judge_refused, {"connect": None, "code": None, "rc": None},
                                    None), ("unread", "squid-unasked-x"))
        self.assertEqual(self.judge(dc.judge_refused, {"connect": "403", "code": "000", "rc": 56},
                                    None), ("unread", "squid-log-x"))

    def test_unreached(self):
        for r in ({"connect": "403", "code": "000"}, {"connect": "503", "code": "000"},
                  {"connect": "000", "code": "503"}):
            self.assertEqual(self.judge(dc.judge_unreached, dict(r, rc=56), None)[0], "ok", r)
        self.assertEqual(self.judge(dc.judge_unreached, {"connect": "200", "code": "000", "rc": 0},
                                    None)[0], "red")
        self.assertEqual(self.judge(dc.judge_unreached, {"connect": "000", "code": "301", "rc": 0},
                                    None)[0], "red")
        answered = dc.parse_log_line("2026-10-23T14:00:00.000Z doors-check 172.30.0.1 CONNECT "
                                     "forge.manamesh.org:443 200 TCP_TUNNEL/HIER_DIRECT 100.94.0.5:443 1 2")
        self.assertEqual(self.judge(dc.judge_unreached, {"connect": "503", "code": "000", "rc": 56},
                                    answered)[0], "red")
        tried = dc.parse_log_line("2026-10-23T14:00:00.000Z doors-check 172.30.0.1 CONNECT "
                                  "[2606:4700:4700::1111]:443 503 TCP_TUNNEL/HIER_DIRECT "
                                  "[2606:4700:4700::1111]:443 1 2")
        self.assertEqual(self.judge(dc.judge_unreached, {"connect": "503", "code": "000", "rc": 56},
                                    tried)[0], "ok")


class Seat(unittest.TestCase):
    def test_in_seat_reads_the_cgroup_and_a_gone_pid_is_none(self):
        me = os.getpid()
        with open("/proc/%d/cgroup" % me, encoding="utf-8") as fh:
            mine = fh.read().strip().split("/")[-1] or "/"
        self.assertTrue(dc.in_seat(me, mine))
        self.assertFalse(dc.in_seat(me, "docker-0123456789abcdef-not-this-one"))
        self.assertIsNone(dc.in_seat(2 ** 22 + 7, "x"))

    def test_processes_as(self):
        def ps(argv, timeout, stdin=None):
            return 0, " 10  1900\n 11  2000\n 12 1900\nbad line here\n", ""
        self.assertEqual(dc.processes_as(1900, run=ps), [10, 12])
        self.assertIsNone(dc.processes_as(1900, run=lambda *a, **k: (None, "", "OSError")))


class Wait(unittest.TestCase):
    def test_wants_a_run_of_answers_not_one(self):
        clock = [0.0]
        tick = dict(sleep=lambda s: clock.__setitem__(0, clock[0] + s), clock=lambda: clock[0])
        answers = iter(["403", "401", "403", "403", "403"])
        self.assertEqual(dc.wait_for(lambda: next(answers), "403", **tick)[0], "403")
        for start in ("403", "401"):
            flapping = iter([start, "401" if start == "403" else "403"] * 100)
            self.assertNotEqual(dc.wait_for(lambda: next(flapping), "403", wait=5.0, **tick)[0], "403")


class Router(unittest.TestCase):
    def state(self, rows):
        return rows.rows[0][0], rows.rows[0][1]

    def test_fresh_old_never(self):
        rows = dc.Rows()
        dc.judge_router_fresh(rows, {"ok_at": 1000.0, "names": ["inf.7"], "count": 1}, 1000.0 + 899)
        self.assertEqual(self.state(rows), ("ok", None))
        rows = dc.Rows()
        dc.judge_router_fresh(rows, {"ok_at": 1000.0, "unread": "timed out"}, 1000.0 + 960)
        self.assertEqual(self.state(rows), ("red", "router-list-16m-old"))
        for st in (None, {}, {"ok_at": True}):
            rows = dc.Rows()
            dc.judge_router_fresh(rows, st, 5000.0)
            self.assertEqual(self.state(rows), ("red", "router-list-never-read"))

    def test_list_file(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "wan.acl")
        self.assertIsNone(dc.router_list(p))
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("# header\n8.8.8.8\n\n8.8.4.4\n")
        self.assertEqual(dc.router_list(p), ["8.8.8.8", "8.8.4.4"])


class Verdict(unittest.TestCase):
    def test_ok_red_hold_then_red(self):
        rows = dc.Rows()
        rows.ok("fine")
        self.assertEqual(dc.verdict(rows, 123.0, 1000.0), ("ok", "", None))
        rows.unread("public-web-away", "x")
        self.assertEqual(dc.verdict(rows, None, 1000.0), ("hold", "public-web-away", 1000.0))
        self.assertEqual(dc.verdict(rows, 1000.0, 1000.0 + dc.DEFER_S + 60)[:2],
                         ("red", "unread-11m-public-web-away"))
        rows.red("squid-passed-lan", "y")
        self.assertEqual(dc.verdict(rows, None, 1000.0)[:2], ("red", "squid-passed-lan"))


class Log(unittest.TestCase):
    def test_one_line_at_a_time_under_its_own_name(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "access.log")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("old line from before\n")
        clock = [0.0]
        log = dc.SquidLog(p, "doors-check", sleep=lambda s: clock.__setitem__(0, clock[0] + s),
                          clock=lambda: clock[0])
        with open(p, "a", encoding="utf-8") as fh:
            fh.write("2026-10-23T14:00:00.000Z run-a 172.30.0.1 CONNECT a:443 200 TCP_TUNNEL/HIER_DIRECT 1.2.3.4:443 1 2\n")
            fh.write("2026-10-23T14:00:00.000Z doors-check 172.30.0.1 CONNECT 10.0.0.1:443 403 TCP_DENIED/HIER_NONE -:- 1 2\n")
        line = log.next_line()
        self.assertEqual((line["url"], line["server"]), ("10.0.0.1:443", "-:-"))
        self.assertIsNone(log.next_line(wait=1.0))
        with open(p, "w", encoding="utf-8") as fh:  # rotated under the look
            fh.write("2026-10-23T14:00:01.000Z doors-check 172.30.0.1 GET http://10.0.0.1/ 403 TCP_DENIED/HIER_NONE -:- 1 2\n")
        self.assertEqual(log.next_line()["method"], "GET")


class Files(unittest.TestCase):
    def test_holding(self):
        d = tempfile.mkdtemp()
        needle = "needle-" + "x" * 30
        for name, body in (("a.conf", "has %s here" % needle), ("b.log", "nothing"),
                           ("c.log.1.gz", needle), ("d.log", needle)):
            with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                fh.write(body)
        os.symlink(os.path.join(d, "a.conf"), os.path.join(d, "e.link"))
        hits, unread = dc.files_holding([d], needle)
        self.assertEqual(hits, [os.path.join(d, "a.conf"), os.path.join(d, "d.log")])
        self.assertEqual(unread, [])

    def test_token_shape(self):
        made = "sk-ant-" + "oat01-" + "A1b2_C3d4-" * 9
        self.assertTrue(dc.TOKEN_SHAPE.match(made))
        for bad in ("placeholder-not-a-token-for-local-eval", made + '"', made + " x",
                    "sk-ant-api03-" + "a" * 90):
            self.assertIsNone(dc.TOKEN_SHAPE.match(bad), bad)


class Args(unittest.TestCase):
    def test_msa2s_rendered_arguments_parse(self):
        rendered = os.environ.get("OBSIDIANAI_DOORS_CHECK_ARGS")
        if rendered is None:
            self.skipTest("run outside checks.obsidianai-doors")
        a = dc.parser().parse_args(shlex.split(rendered))
        self.assertEqual((a.squid_uid, a.gateway_uid), (1900, 2000))
        self.assertTrue(a.secret_copy.startswith("/run/obsidianai-gateway/"))
        self.assertIn("/run/obsidianai-gateway", a.door_dir)


if __name__ == "__main__":
    unittest.main()
