"""checks.obsidianai-doors: the doors check's judging — each kind of squid answer read right, the
router's list held to its fifteen minutes, three answers and the unread clock, the log read one line
at a time under the look's own name, a token found in a file, each token's copy judged, the Todoist
rows against a gateway that answers as nginx would and against one that does not — and the arguments
msa2 renders, parsed by the check's own parser."""

import functools
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import types
import unittest
from unittest import mock

import doors_check as dc
import doors_files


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

    def test_todoist_shape_is_a_word_nginx_reads_as_written(self):
        self.assertTrue(dc.TODOIST_SHAPE.match("0123456789abcdef" * 2 + "01234567"))
        for bad in ("", "short", "0123456789abcdef" * 2 + '"x', "0123456789abcdef" * 2 + " x",
                    "0123456789abcdef" * 2 + "$host", "0123456789abcdef" * 2 + ";", "a" * 257):
            self.assertIsNone(dc.TODOIST_SHAPE.match(bad), bad)


class Copy(unittest.TestCase):
    """One token's copy, every way it can be judged (look_copy)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.secret = os.path.join(self.d, "secret")
        os.mkdir(self.secret)
        self.rendered = os.path.join(self.d, "rendered")
        self.copy = os.path.join(self.secret, "todoist-auth.conf")
        for path in (self.rendered, self.copy):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('proxy_set_header Authorization "Bearer %s";\n' % ("a" * 40))
        os.chmod(self.copy, 0o400)
        os.chmod(self.secret, 0o500)

    def tearDown(self):
        os.chmod(self.secret, 0o700)

    def judged(self, token="a" * 40):
        rows = dc.Rows()
        dc.look_copy(rows, "todoist-token", "the Todoist token", token, dc.TODOIST_SHAPE, "a word",
                     self.rendered, self.copy, os.getuid())
        return [(st, k) for st, k, _t in rows.rows]

    def test_as_rendered_in_memory(self):
        self.assertEqual(self.judged(), [("ok", None), ("ok", None)])

    def test_a_shape_nginx_would_read_otherwise(self):
        self.assertEqual(self.judged("a" * 30 + '$x"')[0], ("red", "todoist-token-shape"))

    def test_a_copy_the_pod_has_not_made_again(self):
        with open(self.rendered, "a", encoding="utf-8") as fh:
            fh.write("# rotated\n")
        self.assertEqual(self.judged()[1], ("red", "todoist-token-copy-stale"))

    def test_a_copy_too_open(self):
        os.chmod(self.secret, 0o700)
        self.assertEqual(self.judged()[1], ("red", "todoist-token-copy-mode"))

    def test_no_copy(self):
        os.chmod(self.secret, 0o700)
        os.unlink(self.copy)
        self.assertEqual(self.judged()[1], ("red", "todoist-token-copy-unread"))


class FakeGateway:
    """Answers the check's curl calls as app/obsidianai-gateway/config/nginx.conf does, from the two
    stand-in files on disk — or, given `broken`, one answer otherwise, so each red row is fired."""

    def __init__(self, standins, todoist, broken=None, lists=True):
        self.standins, self.todoist, self.broken, self.lists = standins, todoist, broken, lists

    @staticmethod
    def tokens(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return {m.group(1) for m in map(doors_files.STANDIN_LINE.match, fh.read().splitlines()) if m}
        except FileNotFoundError:
            return set()

    def answer(self, method, path, tok):
        model = tok in self.tokens(self.standins)
        todo = self.lists and tok in self.tokens(self.todoist)
        if (method, path) == self.broken:
            return "200"
        if path in ("/v1/messages", "/v1/messages/count_tokens"):
            return "401" if not model else ("403" if method != "POST" else "200")
        if path == "/todoist/api/v1/tasks":
            return "401" if not todo else ("200" if method in ("GET", "POST") else "403")
        if path.startswith("/todoist/api/v1/tasks/") and path.endswith("/close") and path.count("/") == 6:
            return "401" if not todo else ("200" if method == "POST" else "403")
        return "403"

    def __call__(self, argv, timeout, stdin=None):
        method, url = argv[argv.index("-X") + 1], argv[-1]
        path = "/" + url.split("/", 3)[3]
        tok = stdin.split("Bearer ", 1)[1].split('"')[0] if stdin and "Bearer " in stdin else None
        return 0, self.answer(method, path, tok), ""


class Todoist(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.a = types.SimpleNamespace(standins=os.path.join(d, "standins.map"),
                                       todoist_standins=os.path.join(d, "todoist.map"),
                                       reload_flag=os.path.join(d, ".reload"),
                                       gateway_uid=os.getuid())
        self.patches = [mock.patch.object(dc, "wait_for", functools.partial(dc.wait_for, wait=0.5))]
        # the files are written as this test's own user and group: the gateway's 2000 is no group here
        for name in ("set_standin", "drop_standin"):
            real = getattr(doors_files, name)
            self.patches.append(mock.patch.object(
                dc.doors_files, name,
                functools.partial(lambda real, *a, **k: real(*a[:-2], os.getuid(), os.getgid(), **k), real)))
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def look(self, **kw):
        rows = dc.Rows()
        dc.look_todoist(self.a, rows, "gw:8081",
                        run=FakeGateway(self.a.standins, self.a.todoist_standins, **kw), sleep=lambda s: None)
        return rows

    def test_as_nginx_answers_every_row_is_ok_and_nothing_is_left(self):
        rows = self.look()
        self.assertEqual([st for st, _k, _t in rows.rows], ["ok"] * 7, rows.lines())
        self.assertEqual(doors_files.standins(self.a.todoist_standins), [])

    def test_a_stand_in_the_reload_never_lists(self):
        rows = self.look(lists=False)
        self.assertIn(("red", "todoist-standin-not-listed"), [(st, k) for st, k, _t in rows.rows])

    def test_each_call_it_must_refuse(self):
        for broken, key in ((("GET", "/todoist/api/v1/projects"), "todoist-standin-other-path"),
                            (("GET", "/todoist/api/v1/tasks/0/close"), "todoist-standin-close-by-get"),
                            (("GET", "/v1/messages"), "todoist-standin-model-door"),
                            (("GET", "/todoist/api/v1/tasks"), "todoist-no-standin-200")):
            with self.subTest(key):
                self.assertIn(("red", key), [(st, k) for st, k, _t in self.look(broken=broken).rows])


class Includes(unittest.TestCase):
    def test_every_list_nginx_includes_is_made_before_the_seat_starts(self):
        """nginx refuses to start on an include it cannot open, and tmpfiles — which makes the lists —
        runs unordered with the pod at a switch that adds one (msa2, 2026-10-25): so the pod's own start
        makes each list nginx.conf includes from /standins, and a new one without its line reds here."""
        pre, conf = os.environ.get("OBSIDIANAI_GATEWAY_PRESTART"), os.environ.get("NGINX_CONF")
        if pre is None or conf is None:
            self.skipTest("run outside checks.obsidianai-doors")
        with open(conf, encoding="utf-8") as fh:
            names = re.findall(r"include /standins/([A-Za-z0-9._-]+);", fh.read())
        self.assertIn("todoist.map", names)
        for name in names:
            self.assertIn("/run/obsidianai-gateway-standins/" + name, pre, name)


class Args(unittest.TestCase):
    def test_msa2s_rendered_arguments_parse(self):
        rendered = os.environ.get("OBSIDIANAI_DOORS_CHECK_ARGS")
        if rendered is None:
            self.skipTest("run outside checks.obsidianai-doors")
        a = dc.parser().parse_args(shlex.split(rendered))
        self.assertEqual((a.squid_uid, a.gateway_uid), (1900, 2000))
        self.assertTrue(a.secret_copy.startswith("/run/obsidianai-gateway/"))
        self.assertIn("/run/obsidianai-gateway", a.door_dir)
        # the Todoist token's copy is where the seat reads it, and its stand-ins beside the others
        self.assertEqual(os.path.dirname(a.todoist_secret_copy), os.path.dirname(a.secret_copy))
        self.assertEqual(os.path.basename(a.todoist_secret_copy), "todoist-auth.conf")
        self.assertEqual(os.path.dirname(a.todoist_standins), os.path.dirname(a.standins))
        self.assertNotEqual(a.todoist_standins, a.standins)
        self.assertEqual(os.path.dirname(a.reload_flag), os.path.dirname(a.standins))


class Reload(unittest.TestCase):
    """The gateway's reload as msa2 renders it (hosts/msa2/obsidianai-doors.nix says why this shape):
    the flag alone starts it, its limit stands above real traffic, and its run takes the flag before
    it signals nginx — fired here from the unit's own text, under its `set -e`, against a docker that
    records whether the flag was still there when nginx was signalled. The gate cannot run systemd,
    so what systemd does with these lines was fired on NixMain and on msa2
    ([[obsidianai-gateway-reload-flag]]'s Log)."""

    DOCKER = """#!%s
case "$1 $2" in
  "container inspect")
    if [ -n "${STUB_UNREAD:-}" ]; then echo "Cannot connect to the Docker daemon" >&2; exit 1; fi
    echo true ;;
  "kill --signal")
    if [ -e "$STUB_FLAG" ]; then echo flag-there >> "$STUB_LOG"; else echo flag-taken >> "$STUB_LOG"; fi ;;
esac
"""

    def setUp(self):
        rendered = [os.environ.get(k) for k in ("OBSIDIANAI_DOORS_CHECK_ARGS", "OBSIDIANAI_RELOAD_PATH_UNIT",
                                                "OBSIDIANAI_RELOAD_UNIT", "OBSIDIANAI_RELOAD_SCRIPT")]
        if None in rendered:
            self.skipTest("run outside checks.obsidianai-doors")
        args, self.path_unit, self.unit, self.script = rendered
        self.flag = dc.parser().parse_args(shlex.split(args)).reload_flag

    def fire(self, take_fails=False, **env):
        """The run's text with its docker and its flag put in a folder of this test's: (exit status,
        what docker saw, whether the flag is still there)."""
        d = tempfile.mkdtemp()
        docker, flag, log = (os.path.join(d, n) for n in ("docker", ".reload", "log"))
        with open(docker, "w", encoding="utf-8") as fh:
            fh.write(self.DOCKER % shutil.which("bash"))
        os.chmod(docker, 0o755)
        if take_fails:  # a folder, with something in it: `rm -f` refuses it
            os.makedirs(os.path.join(flag, "x"))
        else:
            open(flag, "w", encoding="utf-8").close()
        text = re.sub(r"/nix/store/[^/\s]+/bin/docker\b", docker, self.script).replace(self.flag, flag)
        self.assertIn(docker, text)
        self.assertIn(flag, text)
        done = subprocess.run(["bash", "-e", "-c", text], capture_output=True, check=False, text=True,
                              env=dict(os.environ, STUB_FLAG=flag, STUB_LOG=log, **env))
        saw = []
        if os.path.exists(log):
            with open(log, encoding="utf-8") as fh:
                saw = fh.read().split()
        return done.returncode, saw, os.path.lexists(flag)

    def test_the_flag_alone_starts_it(self):
        self.assertIn("PathExists=%s\n" % self.flag, self.path_unit)
        for edge in ("PathChanged=", "PathModified="):
            self.assertNotIn(edge, self.path_unit)

    def test_its_limit_stands_above_real_traffic(self):
        # systemd's default 5 in 10 s took the reload and its watch down for good, on real traffic
        self.assertIn("StartLimitIntervalSec=60\n", self.unit)
        self.assertIn("StartLimitBurst=60\n", self.unit)

    def test_the_run_takes_the_flag_before_it_signals_nginx(self):
        self.assertEqual(self.fire(), (0, ["flag-taken"], False))

    def test_a_docker_that_cannot_say_fails_the_unit_and_the_flag_is_taken(self):
        # the flag left there would have the path start it again at once, for as long as docker is away
        self.assertEqual(self.fire(STUB_UNREAD="1"), (1, [], False))

    def test_a_run_that_cannot_take_the_flag_signals_nothing_and_fails(self):
        # the path starts it again at once: that loop is what the limit is left to end, loudly
        rc, saw, there = self.fire(take_fails=True)
        self.assertNotEqual(rc, 0)
        self.assertEqual((saw, there), ([], True))


if __name__ == "__main__":
    unittest.main()
