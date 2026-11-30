"""The self-test's look and the profile list, every branch, against canned answers (checks.obsidianai-box)."""

import argparse
import base64
import hashlib
import io
import json
import os
import shutil
import socket
import tarfile
import tempfile
import threading
import unittest

import box_check
import doors_check
import render_profiles


def answer(shape, end="itself", job="success exited 0", checks=(("user", "ok"),), verdict="ok", started=2.7):
    lines = [{"event": "booting", "run": "r", "doors": ["gateway"]}]
    if started is not None:
        lines.append({"event": "started", "seconds": started})
    for name, state in checks:
        lines.append({"out": json.dumps({"check": name, "state": state, "detail": "d"})})
    if verdict is not None:
        lines.append({"out": json.dumps({"selftest": verdict, "red": [], "unread": []})})
    lines.append({"end": end, "job": job, "seconds": 9.5})
    return lines


class Box(unittest.TestCase):
    def judged(self, lines, error=None):
        rows = doors_check.Rows()
        box_check.judge_box(rows, "chat", lines, error)
        return rows

    def states(self, rows):
        return [(s, k) for s, k, _ in rows.rows if s != "ok"]

    def test_as_it_should_be(self):
        self.assertEqual(self.states(self.judged(answer("chat"))), [])

    def test_a_red_check_is_red_by_its_name(self):
        rows = self.judged(answer("chat", checks=(("sandbox", "red"),), verdict="red"))
        self.assertIn(("red", "chat-sandbox"), self.states(rows))

    def test_an_unread_check_is_unread(self):
        rows = self.judged(answer("chat", checks=(("squid-public", "unread"),), verdict="unread"))
        self.assertEqual(self.states(rows), [("unread", "chat-squid-public")])

    def test_each_end_but_itself_is_red(self):
        for end in ("no-start", "failed", "outside", "refused"):
            with self.subTest(end):
                self.assertIn(("red", "box-chat-%s" % end), self.states(self.judged(answer("chat", end=end))))

    def test_a_job_that_failed(self):
        self.assertIn(("red", "box-chat-itself"),
                      self.states(self.judged(answer("chat", job="failed exited 1"))))

    def test_no_verdict_and_no_checks(self):
        self.assertIn(("red", "box-chat-no-verdict"), self.states(self.judged(answer("chat", verdict=None))))
        self.assertIn(("red", "box-chat-no-checks"), self.states(self.judged(answer("chat", checks=()))))

    def test_no_end_line(self):
        self.assertIn(("red", "box-chat-unended"), self.states(self.judged(answer("chat")[:-1])))

    def test_a_garbled_box_line(self):
        lines = answer("chat")
        lines.insert(2, {"out": "not json"})
        self.assertIn(("red", "box-chat-garbled"), self.states(self.judged(lines)))

    def test_the_socket_not_there_is_red(self):
        rows = self.judged([], "FileNotFoundError: [Errno 2] No such file or directory")
        self.assertEqual(self.states(rows), [("red", "socket-down")])

    def test_no_answer_is_unread(self):
        self.assertEqual(self.states(self.judged([], None)), [("unread", "no-answer-chat")])
        self.assertEqual(self.states(self.judged([], "TimeoutError: timed out")), [("unread", "no-answer-chat")])


class Ask(unittest.TestCase):
    """The look's own read of the socket (`ask`), against a stand-in launcher that answers before it has
    read the body, as the real one refuses a request at its line, its lock or its first look at the tree
    (launcher.py `serve`), and goes: the body left unread, the kernel answers the asker with a reset after
    the line ([[obsidianai-box-refusal-unread]]). A body the socket's buffers take is sent whole and the
    reset meets the read; a bigger one meets it in the send."""

    WHY = "a self-test's storage is its own, and this conversation's exists"
    REFUSED = {"end": "refused", "why": WHY}
    BODIES = (50_000, 5_000_000)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "box.sock")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def asked(self, said, body):
        """`ask` against a launcher that reads the request's line, says `said` and goes — or, `said`
        None, lets the connection go unread and says nothing, as systemd does at a full socket."""
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(self.path)
        srv.listen(1)

        def serve():
            conn, _ = srv.accept()
            with conn:
                got = b""
                while said is not None and b"\n" not in got:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    got += chunk
                if said is not None:
                    conn.sendall(json.dumps(said).encode() + b"\n")
        th = threading.Thread(target=serve, daemon=True)
        th.start()
        try:
            return box_check.ask(self.path, {"kind": "selftest"}, b"T" * body, wait=10)
        finally:
            th.join(10)
            srv.close()
            os.unlink(self.path)

    def judged(self, lines, error):
        rows = doors_check.Rows()
        box_check.judge_box(rows, "chat", lines, error)
        return [(s, k, t) for s, k, t in rows.rows if s != "ok"]

    def test_a_refusal_before_the_body_is_red_in_its_own_words(self):
        for body in self.BODIES:
            with self.subTest(body=body):
                lines, error = self.asked(self.REFUSED, body)
                self.assertEqual((lines, error), ([self.REFUSED], None))
                bad = self.judged(lines, error)
                self.assertEqual([(s, k) for s, k, _ in bad], [("red", "box-chat-refused")])
                self.assertIn(self.WHY, bad[0][2])

    def test_an_answer_cut_before_its_end_line_is_no_answer(self):
        # the end line alone makes an answer whole: one cut short of it is read as it was before
        for body in self.BODIES:
            with self.subTest(body=body):
                lines, error = self.asked({"event": "booting"}, body)
                self.assertEqual(lines, [])
                self.assertEqual([(s, k) for s, k, _ in self.judged(lines, error)], [("unread", "no-answer-chat")])

    def test_a_connection_let_go_unread_is_no_answer(self):
        lines, error = self.asked(None, 300_000)
        self.assertEqual(lines, [])
        self.assertEqual([(s, k) for s, k, _ in self.judged(lines, error)], [("unread", "no-answer-chat")])


class Logs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.squid = os.path.join(self.tmp, "squid.log")
        self.gw = os.path.join(self.tmp, "gw.log")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, path, lines):
        with open(path, "a") as fh:
            fh.write("".join(x + "\n" for x in lines))

    def test_squid_names_the_run(self):
        self.write(self.squid, ["2026-10-23T20:00:00.000Z old 172.30.0.1 CONNECT 10.0.0.1:443 403 TCP_DENIED/NONE -:- 1 2"])
        mark = box_check.count_lines(self.squid)
        self.write(self.squid, ["2026-10-23T20:00:01.000Z r1 172.30.0.1 CONNECT 10.0.0.1:443 403 TCP_DENIED/NONE -:- 1 2"])
        rows = doors_check.Rows()
        box_check.judge_squid_log(rows, "r1", self.squid, mark, wait=0)
        self.assertEqual(rows.rows[0][0], "ok")

    def test_squid_without_the_run_is_red(self):
        self.write(self.squid, ["2026-10-23T20:00:01.000Z r1 172.30.0.1 CONNECT 10.0.0.1:443 403 TCP_DENIED/NONE -:- 1 2"])
        rows = doors_check.Rows()
        box_check.judge_squid_log(rows, "r2", self.squid, 0, wait=0)
        self.assertEqual(rows.rows[0][:2], ("red", "squid-log-no-run"))

    def test_a_squid_line_that_went_somewhere_is_not_a_refusal(self):
        self.write(self.squid, ["2026-10-23T20:00:01.000Z r1 172.30.0.1 CONNECT 10.0.0.1:443 200 TCP_TUNNEL/HIER_DIRECT 10.0.0.1:443 1 2"])
        rows = doors_check.Rows()
        box_check.judge_squid_log(rows, "r1", self.squid, 0, wait=0)
        self.assertEqual(rows.rows[0][0], "red")

    def gw_line(self, box, upstream="-"):
        return ("2026-10-23T20:00:01+00:00 box=%s method=GET path=/v1/messages status=403 upstream=%s "
                "in=1 out=2 seconds=0.000" % (box, upstream))

    def test_gateway_nothing_sent_on(self):
        self.write(self.gw, [self.gw_line("r1"), self.gw_line("r1"), self.gw_line(""), self.gw_line("r2"), self.gw_line("r2")])
        rows = doors_check.Rows()
        box_check.judge_gateway_log(rows, {"chat": "r1", "headless": "r2"}, self.gw, 0)
        self.assertEqual([s for s, _k, _t in rows.rows], ["ok", "ok"])

    def test_gateway_sent_on_is_red(self):
        self.write(self.gw, [self.gw_line("r1"), self.gw_line("r1", "200")])
        rows = doors_check.Rows()
        box_check.judge_gateway_log(rows, {"chat": "r1"}, self.gw, 0)
        self.assertEqual(rows.rows[0][:2], ("red", "gateway-sent-chat"))

    def test_gateway_missing_lines_is_red(self):
        self.write(self.gw, [self.gw_line("r1")])
        rows = doors_check.Rows()
        box_check.judge_gateway_log(rows, {"chat": "r1"}, self.gw, 0)
        self.assertEqual(rows.rows[0][:2], ("red", "gateway-log-chat"))

    def test_an_unreadable_log_is_unread(self):
        rows = doors_check.Rows()
        box_check.judge_gateway_log(rows, {"chat": "r1"}, os.path.join(self.tmp, "nope"), 0)
        self.assertEqual(rows.rows[0][0], "unread")


class After(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        t = self.tmp
        for d in ("runs", "trees", "parked", "conversations", "instances"):
            os.mkdir(os.path.join(t, d))
        self.a = argparse.Namespace(runs=os.path.join(t, "runs"), trees=os.path.join(t, "trees"),
                                    parked=os.path.join(t, "parked"), conversations=os.path.join(t, "conversations"),
                                    instances=os.path.join(t, "instances"), logins=os.path.join(t, "logins"),
                                    standins=os.path.join(t, "standins"),
                                    todoist_standins=os.path.join(t, "todoist"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def judged(self, pgrep=(1, "", "")):
        rows = doors_check.Rows()
        box_check.judge_after(rows, self.a, {"chat": "r1"}, wait=0, run_cmd=lambda argv, t: pgrep)
        return rows

    def test_clean(self):
        self.assertEqual(self.judged().rows[0][0], "ok")

    def test_each_leftover(self):
        os.mkdir(os.path.join(self.a.runs, "r1"))
        os.mkdir(os.path.join(self.a.trees, "r1"))
        os.mkdir(os.path.join(self.a.parked, "r1"))
        os.mkdir(os.path.join(self.a.conversations, "r1"))
        with open(os.path.join(self.a.instances, "1-2-3.json"), "w") as fh:
            json.dump({"run": "r1"}, fh)
        with open(self.a.logins, "w") as fh:
            fh.write("r1:$apr1$x$y\n")
        with open(self.a.standins, "w") as fh:
            fh.write('"Bearer abc" r1;\n')
        with open(self.a.todoist_standins, "w") as fh:
            fh.write('"Bearer def" r1;\n')
        rows = self.judged(pgrep=(0, "123\n456\n", ""))
        text = rows.rows[0][2]
        for what in ("its folder", "its tree", "a parked tree", "its storage", "an instance", "squid's login",
                     "the gateway's stand-in", "the gateway's Todoist stand-in", "2 process(es)"):
            self.assertIn(what, text)

    def test_processes_that_could_not_be_looked_for_are_unread(self):
        rows = self.judged(pgrep=(None, "", "FileNotFoundError"))
        self.assertEqual([(s, k) for s, k, _t in rows.rows], [("unread", "left-chat-processes")])


class Verdict(unittest.TestCase):
    def rows(self, *states):
        r = doors_check.Rows()
        for s in states:
            getattr(r, s)(*(("k-" + s, "t") if s != "ok" else ("t",)))
        return r

    def test_three_answers(self):
        self.assertEqual(box_check.verdict(self.rows("ok"), None, 100)[0], "ok")
        self.assertEqual(box_check.verdict(self.rows("ok", "red"), None, 100)[0], "red")
        kind, _t, since = box_check.verdict(self.rows("unread"), None, 100)
        self.assertEqual((kind, since), ("hold", 100))
        self.assertEqual(box_check.verdict(self.rows("unread"), 100, 100 + box_check.DEFER_S + 1)[0], "red")
        self.assertEqual(box_check.verdict(self.rows("ok"), 100, 200)[2], None)


class Look(unittest.TestCase):
    def test_a_whole_look_pushes_once(self):
        tmp = tempfile.mkdtemp()
        try:
            for d in ("runs", "trees", "parked", "conversations", "instances"):
                os.mkdir(os.path.join(tmp, d))
            squid, gw = os.path.join(tmp, "squid.log"), os.path.join(tmp, "gw.log")
            open(squid, "w").close()
            open(gw, "w").close()
            listed = os.path.join(tmp, "profiles.json")
            with open(listed, "w") as fh:
                json.dump({"daily": {"way_out": True, "mounts": ["vault/_infra"]},
                           "briefing": {"way_out": False, "mounts": []}}, fh)
            a = argparse.Namespace(socket="x", profiles=listed, chat_profile="daily", headless_profile="briefing", squid_log=squid,
                                   gateway_log=gw, logins=os.path.join(tmp, "l"), standins=os.path.join(tmp, "s"),
                                   todoist_standins=os.path.join(tmp, "td"),
                                   runs=os.path.join(tmp, "runs"), trees=os.path.join(tmp, "trees"),
                                   parked=os.path.join(tmp, "parked"), conversations=os.path.join(tmp, "conversations"),
                                   instances=os.path.join(tmp, "instances"), state=os.path.join(tmp, "state.json"),
                                   push_url="http://gatus.invalid/x", push_token_file="t")
            asked, pushed = [], []

            def fake_ask(_sock, req, body=b""):
                asked.append(req)
                with open(gw, "a") as fh:
                    for _ in range(2):
                        fh.write("t box=%s method=GET path=/v1/messages status=403 upstream=- in=1 out=1 seconds=0\n" % req["run"])
                if req["profile"] == "daily":
                    with open(squid, "a") as fh:
                        fh.write("t %s 1.2.3.4 CONNECT 10.0.0.1:443 403 TCP_DENIED/NONE -:- 1 2\n" % req["run"])
                if req["profile"] == "daily":
                    # the tree, then the mounts' copy: every member under the daily room's mount
                    self.assertEqual(len(body), req["tree_bytes"] + req["mounts_bytes"])
                    with tarfile.open(fileobj=io.BytesIO(body[req["tree_bytes"]:])) as tar:
                        names = tar.getnames()
                    self.assertIn("vault/_infra/" + box_check.MOUNT_IN, names)
                    self.assertTrue(all(n.startswith("vault/_infra/") for n in names), names)
                    return back(answer("x"), body[:req["tree_bytes"]], req["run"]), None
                self.assertEqual(body, b"")
                self.assertNotIn("tree_bytes", req)
                self.assertNotIn("mounts_bytes", req)
                return answer("x"), None
            out = box_check.look(a, "tok", now=1000, ask_fn=fake_ask, post=lambda *args: pushed.append(args),
                                 run_cmd=lambda argv, t, stdin=None: (1, "", ""))
            self.assertEqual([r["profile"] for r in asked], ["daily", "briefing"])
            self.assertTrue(all(r["kind"] == "selftest" and r["run"] == r["conversation"] for r in asked))
            self.assertEqual(len(pushed), 1)
            self.assertTrue(pushed[0][2], out)
            self.assertEqual(out[-1], "obsidianai-box: ok")
        finally:
            shutil.rmtree(tmp)


def back(lines, body, run, out=None, skipped=()):
    """A chat box's answer with the tree it was sent handed back, as the launcher hands it: the
    files sent, the self-test's own out-file, then the end."""
    with tarfile.open(fileobj=io.BytesIO(body)) as tar:
        files = {m.name: tar.extractfile(m).read() for m in tar if m.isreg()}
    files[box_check.TREE_OUT] = (run + "\n").encode() if out is None else out
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path in sorted(files):
            info = tarfile.TarInfo(path)
            info.size = len(files[path])
            tar.addfile(info, io.BytesIO(files[path]))
    data = buf.getvalue()
    pieces = [{"tree": base64.b64encode(data[i:i + 4096]).decode()} for i in range(0, len(data), 4096)]
    end = dict(lines[-1], tree="handed-back")
    return lines[:-1] + pieces + [{"tree_end": {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                                                "members": len(files), "skipped": list(skipped)}}, end]


class Tree(unittest.TestCase):
    def setUp(self):
        self.body, files = box_check.selftest_tree("r1")
        self.sent = {p: b for p, b in files.items() if p != box_check.TREE_IN}

    def judged(self, lines):
        rows = doors_check.Rows()
        box_check.judge_tree(rows, lines, self.sent, "r1")
        return [(s, k) for s, k, _ in rows.rows]

    def test_as_it_should_be(self):
        self.assertEqual(self.judged(back(answer("chat"), self.body, "r1")), [("ok", None)])

    def test_the_mounts_copy_sent_holds_a_manifest_in_each(self):
        with tarfile.open(fileobj=io.BytesIO(box_check.selftest_mounts("r1", ["vault/_infra", "vault/_b"]))) as tar:
            files = {m.name: tar.extractfile(m).read() for m in tar}
        for mount in ("vault/_infra", "vault/_b"):
            manifest = json.loads(files[mount + "/" + box_check.MOUNT_IN])["files"]
            self.assertIn("Übersicht – ä.md", manifest)
            self.assertEqual({p: hashlib.sha256(files[mount + "/" + p]).hexdigest() for p in manifest}, manifest)

    def test_the_tree_sent_names_bytes_beyond_ascii_and_a_manifest(self):
        with tarfile.open(fileobj=io.BytesIO(self.body)) as tar:
            names = tar.getnames()
        self.assertIn("vault/Übersicht – ä.md", names)
        self.assertIn(box_check.TREE_IN, names)

    def test_not_back(self):
        self.assertEqual(self.judged(answer("chat")), [("red", "tree-not-back")])

    def test_a_file_changed_on_the_way(self):
        lines = back(answer("chat"), self.body, "r1")
        self.sent["CLAUDE.md"] = b"something else"
        self.assertEqual(self.judged(lines), [("red", "tree-files")])

    def test_the_out_file_missing(self):
        self.assertEqual(self.judged(back(answer("chat"), self.body, "r1", out=b"")), [("red", "tree-written")])

    def test_skipped(self):
        lines = back(answer("chat"), self.body, "r1", skipped=[{"path": "x", "why": "Permission denied"}])
        self.assertEqual(self.judged(lines), [("red", "tree-skipped")])

    def test_a_digest_that_does_not_match(self):
        lines = back(answer("chat"), self.body, "r1")
        lines[-2]["tree_end"]["sha256"] = "0" * 64
        self.assertEqual(self.judged(lines), [("red", "tree-digest")])

    def test_an_error_at_the_end(self):
        lines = answer("chat")
        lines.insert(-1, {"tree_end": {"error": "too-large"}})
        lines[-1]["tree"] = "handed-back"
        self.assertEqual(self.judged(lines), [("red", "tree-end")])


class Profiles(unittest.TestCase):
    def test_chat_rooms_get_the_way_out_and_each_its_tools(self):
        got = render_profiles.render([{"id": "daily", "tools": ["Bash", "Read"], "todoist": True},
                                      {"id": "briefing", "matrix_presence": False, "tools": ["Read"]},
                                      {"id": "dnd", "matrix_presence": True}])
        self.assertEqual(got, {"daily": {"way_out": True, "tools": ["Bash", "Read"], "todoist": True, "mounts": []},
                               "briefing": {"way_out": False, "tools": ["Read"], "todoist": False, "mounts": []},
                               "dnd": {"way_out": True, "tools": [], "todoist": False, "mounts": []}})

    def test_a_chat_room_s_mounts_are_where_its_clone_links_them(self):
        """content_subdir, then mount_into — the path VaultProfile.mount_link gives the clone's link; a
        headless lane's mounts are its job's to hand in as data, never its box's."""
        got = render_profiles.render([
            {"id": "infra", "content_subdir": "vault", "read_only_mounts": [{"mount_into": "_config"}]},
            {"id": "root", "read_only_mounts": [{"mount_into": "_player/"}, {"mount_into": "books/_b"}]},
            {"id": "avernus", "matrix_presence": False, "read_only_mounts": [{"mount_into": "_recordings"}]}])
        self.assertEqual(got["infra"]["mounts"], ["vault/_config"])
        self.assertEqual(got["root"]["mounts"], ["_player", "books/_b"])
        self.assertEqual(got["avernus"]["mounts"], [])

    def test_what_it_cannot_read_whole_fails(self):
        for bad in (None, [], [{"name": "x"}], [{"id": "a"}, {"id": "a"}],
                    [{"id": "a", "matrix_presence": "no"}], [{"id": "a", "tools": "Bash"}],
                    [{"id": "a", "tools": [""]}], [{"id": "a", "todoist": "yes"}],
                    [{"id": "a", "read_only_mounts": "x"}], [{"id": "a", "read_only_mounts": [{}]}],
                    [{"id": "a", "read_only_mounts": [{"mount_into": "/etc"}]}],
                    [{"id": "a", "read_only_mounts": [{"mount_into": "../x"}]}],
                    [{"id": "a", "read_only_mounts": [{"mount_into": "a b"}]}],
                    [{"id": "a", "read_only_mounts": [{"mount_into": "_c"}, {"mount_into": "_c"}]}],
                    [{"id": "a", "read_only_mounts": [{"mount_into": "_c"}, {"mount_into": "_c/d"}]}],
                    [{"id": "a", "content_subdir": 5, "read_only_mounts": []}]):
            with self.subTest(bad):
                self.assertRaises(ValueError, render_profiles.render, bad)

    def test_the_real_file(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("no yaml here — the gate has it")
        here = os.path.dirname(os.path.abspath(__file__))
        path = os.environ.get("VAULT_PROFILES") or os.path.join(here, "../../../app/obsidianai/config/vault-profiles.yaml")
        with open(path) as fh:
            got = render_profiles.render(yaml.safe_load(fh))
        self.assertTrue(got["daily"]["way_out"])
        self.assertFalse(got["briefing"]["way_out"])
        self.assertEqual(sorted(k for k, v in got.items() if v["way_out"]),
                         ["daily", "dnd", "infra", "research_de"])
        self.assertIn("WebFetch", got["research_de"]["tools"])
        self.assertNotIn("Bash", got["briefing"]["tools"])
        # Todoist through the gateway: the daily room's box alone ([[obsidianai-gateway-todoist]])
        self.assertEqual(sorted(k for k, v in got.items() if v["todoist"]), ["daily"])
        # the chat rooms' read-only mounts, each where the prompt names it; no headless lane's
        self.assertEqual({k: v["mounts"] for k, v in got.items() if v["mounts"]},
                         {"daily": ["vault/_infra"], "infra": ["vault/_config"], "dnd": ["vault/_player"]})


def mount_of(path, entries):
    """The ReadWritePaths entry whose bind mount holds `path`: the deepest that is it or above it."""
    path = os.path.normpath(path)
    above = [os.path.normpath(e) for e in entries
             if os.path.normpath(e) == path or path.startswith(os.path.normpath(e).rstrip("/") + "/")]
    return max(above, key=len) if above else None


class MountOf(unittest.TestCase):
    def test_the_deepest_entry_holds_it(self):
        split = ["/run/obsidianai-box", "/var/lib/obsidianai-box/trees", "/var/lib/obsidianai-box/parked"]
        self.assertNotEqual(mount_of("/var/lib/obsidianai-box/trees", split),
                            mount_of("/var/lib/obsidianai-box/parked", split))      # the unit as first declared
        one = ["/run/obsidianai-box", "/var/lib/obsidianai-box"]
        self.assertEqual(mount_of("/var/lib/obsidianai-box/trees", one), "/var/lib/obsidianai-box")
        self.assertEqual(mount_of("/var/lib/obsidianai-box/parked", one), "/var/lib/obsidianai-box")
        self.assertIsNone(mount_of("/var/lib/obsidianai-boxes/trees", one))         # a prefix is not a parent
        self.assertEqual(mount_of("/var/lib/x", ["/var/lib/x/"]), "/var/lib/x")


class Msa2(unittest.TestCase):
    """msa2's own rendering, read by the code that reads it there (the gate sets these)."""

    def setUp(self):
        self.cfg_path = os.environ.get("OBSIDIANAI_BOX_CONFIG")
        self.args = os.environ.get("OBSIDIANAI_BOX_CHECK_ARGS")
        if not (self.cfg_path and self.args):
            self.skipTest("msa2's rendering is the gate's to hand in")

    def test_the_launcher_config(self):
        with open(self.cfg_path) as fh:
            cfg = json.load(fh)
        for key in ("guest", "box_uid", "cpus", "memory", "stream_port", "door_ports", "doors", "profiles",
                    "runs", "instances", "locks", "conversations", "trees", "parked", "squid_log", "kinds",
                    "prompt_max", "tree_max", "start_limit", "listed_limit", "tools"):
            self.assertIn(key, cfg)
        self.assertEqual(sorted(cfg["kinds"]), ["end", "selftest", "turn"])
        self.assertEqual(cfg["kinds"]["turn"]["ceiling"], 4 * 3600)     # ADR-0095 §7
        self.assertEqual(cfg["kinds"]["turn"]["backstop"], 3600)        # §7: an hour after its first answer
        self.assertNotIn("backstop", cfg["kinds"]["selftest"])
        for f in ("kernel", "initrd", "store.erofs", "cmdline"):
            self.assertTrue(os.path.exists(os.path.join(cfg["guest"], f)), f)
        for tool, path in cfg["tools"].items():
            self.assertTrue(os.access(path, os.X_OK), tool)
        self.assertEqual(set(cfg["doors"]), {"squid", "gateway"})
        self.assertNotIn(cfg["box_uid"], (cfg["doors"]["squid"]["uid"], cfg["doors"]["gateway"]["uid"]))

    def test_a_tree_parks_within_one_mount(self):
        """The launcher parks a tree with one rename, trees/<run> → parked/<conversation>/<run>, and every
        ReadWritePaths entry of its unit is a bind mount of its own: across two, rename(2) is EXDEV — the
        unit as first declared, measured on msa2 on 2026-10-24. Both folders lie under one entry, and the
        same one."""
        rw = os.environ.get("OBSIDIANAI_BOX_RW_PATHS")
        if rw is None:
            self.fail("the gate hands in the launcher unit's ReadWritePaths (OBSIDIANAI_BOX_RW_PATHS)")
        with open(self.cfg_path) as fh:
            cfg = json.load(fh)
        self.assertEqual(mount_of(cfg["trees"], rw.split()), mount_of(cfg["parked"], rw.split()))
        self.assertIsNotNone(mount_of(cfg["trees"], rw.split()), "trees/ is not writable at all")

    def test_the_launcher_writes_the_flag_the_gateway_s_reload_watches(self):
        """The launcher's unit is read-only but for its ReadWritePaths, so a flag elsewhere would fail
        every run; and a flag the path unit does not watch would reload nothing."""
        rw, unit = os.environ.get("OBSIDIANAI_BOX_RW_PATHS"), os.environ.get("OBSIDIANAI_RELOAD_PATH_UNIT")
        if rw is None or unit is None:
            self.fail("the gate hands in the launcher unit's ReadWritePaths and the reload's path unit")
        with open(self.cfg_path) as fh:
            flag = json.load(fh)["doors"]["gateway"]["reload_flag"]
        self.assertIsNotNone(mount_of(flag, rw.split()), "the launcher's unit cannot write the flag")
        self.assertIn("PathExists=%s\n" % flag, unit)

    def test_the_check_s_arguments_name_profiles_of_both_shapes(self):
        import shlex
        a = box_check.parser().parse_args(shlex.split(self.args))
        with open(self.cfg_path) as fh:
            cfg = json.load(fh)
        with open(cfg["profiles"]) as fh:
            profiles = json.load(fh)
        self.assertTrue(profiles[a.chat_profile]["way_out"])
        self.assertFalse(profiles[a.headless_profile]["way_out"])
        self.assertEqual(a.runs, cfg["runs"])
        self.assertEqual(a.trees, cfg["trees"])
        self.assertEqual(a.parked, cfg["parked"])
        self.assertEqual(a.squid_log, cfg["squid_log"])
        self.assertEqual(a.instances, cfg["instances"])
        self.assertEqual(a.conversations, cfg["conversations"])
        self.assertEqual(a.logins, cfg["doors"]["squid"]["logins"])
        self.assertEqual(a.standins, cfg["doors"]["gateway"]["standins"])
        self.assertEqual(a.todoist_standins, cfg["doors"]["gateway"]["todoist_standins"])
        # the chat self-test's box is the one a Todoist stand-in is written for, the headless one's never
        self.assertTrue(profiles[a.chat_profile]["todoist"])
        self.assertFalse(profiles[a.headless_profile]["todoist"])
        # and the one handed a copy of read-only mounts, from the very list the launcher reads
        self.assertEqual(a.profiles, cfg["profiles"])
        self.assertTrue(profiles[a.chat_profile]["mounts"])
        self.assertEqual(profiles[a.headless_profile]["mounts"], [])


if __name__ == "__main__":
    unittest.main()
