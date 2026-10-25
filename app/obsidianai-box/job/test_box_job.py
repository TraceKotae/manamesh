"""The box job's judges and stream, every branch, with no guest (checks.obsidianai-box).

What needs the guest itself — bubblewrap, the CLI, the doors through their relays — is fired by the
self-test on msa2 (hosts/msa2/obsidianai-box/box_check.py); here each answer it can get is judged.
"""

import hashlib
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest

import box_job as job

SQUID_403 = (b"HTTP/1.1 403 Forbidden\r\nServer: squid\r\nX-Squid-Error: ERR_ACCESS_DENIED 0\r\n"
             b"Content-Length: 0\r\n\r\n")
SQUID_407 = (b"HTTP/1.1 407 Proxy Authentication Required\r\nServer: squid\r\n"
             b"Proxy-Authenticate: Basic realm=\"obsidianai\"\r\n\r\n")
SQUID_503 = b"HTTP/1.1 503 Service Unavailable\r\nServer: squid\r\nX-Squid-Error: ERR_CONNECT_FAIL 111\r\n\r\n"
TUNNEL = b"HTTP/1.1 200 Connection established\r\n\r\n"
NGINX_401 = b"HTTP/1.1 401 Unauthorized\r\nServer: nginx\r\nContent-Length: 0\r\n\r\n"
NGINX_403 = b"HTTP/1.1 403 Forbidden\r\nServer: nginx\r\n\r\n"
OTHER_403 = b"HTTP/1.1 403 Forbidden\r\nServer: somewhere\r\n\r\n"

INIT = {"type": "system", "subtype": "init", "tools": ["Bash", "Read"], "mcp_servers": [],
        "permissionMode": "bypassPermissions", "claude_code_version": "2.1.303",
        "analytics_disabled": True}
EXPECT = {"cli": "2.1.303"}


def head(raw):
    return job.parse_head(raw)


class ParseHead(unittest.TestCase):
    def test_reads_status_and_headers(self):
        status, headers, why = head(SQUID_407)
        self.assertEqual((status, why), (407, ""))
        self.assertIn("obsidianai", headers["proxy-authenticate"])

    def test_nothing_is_no_answer(self):
        self.assertEqual(head(b"")[0], None)
        self.assertEqual(head(b"")[2], "closed with no answer")

    def test_not_http(self):
        self.assertEqual(head(b"SSH-2.0-OpenSSH\r\n\r\n")[0], None)


class Squid(unittest.TestCase):
    def test_no_login(self):
        self.assertEqual(job.judge_squid_no_login(head(SQUID_407))[0], "ok")
        self.assertEqual(job.judge_squid_no_login(head(TUNNEL))[0], "red")
        self.assertEqual(job.judge_squid_no_login((None, {}, "ConnectionRefusedError"))[0], "red")
        # a 407 that is not squid's realm is somebody else's
        self.assertEqual(job.judge_squid_no_login(head(SQUID_407.replace(b"obsidianai", b"x")))[0], "red")

    def test_refused_must_be_squids_own(self):
        self.assertEqual(job.judge_squid_refused(head(SQUID_403), "x")[0], "ok")
        self.assertEqual(job.judge_squid_refused(head(OTHER_403), "x")[0], "red")
        self.assertEqual(job.judge_squid_refused(head(TUNNEL), "x")[0], "red")
        self.assertEqual(job.judge_squid_refused((None, {}, "timeout"), "x")[0], "red")

    def test_public_control(self):
        self.assertEqual(job.judge_squid_public(head(TUNNEL), "x")[0], "ok")
        self.assertEqual(job.judge_squid_public(head(SQUID_503), "x")[0], "unread")
        self.assertEqual(job.judge_squid_public(head(SQUID_403), "x")[0], "red")
        self.assertEqual(job.judge_squid_public((None, {}, "closed with no answer"), "x")[0], "red")

    def test_no_way_out(self):
        self.assertEqual(job.judge_no_way_out((None, {}, "closed with no answer"))[0], "ok")
        self.assertEqual(job.judge_no_way_out(head(SQUID_407))[0], "red")


class Gateway(unittest.TestCase):
    def test_wants_nginx_and_the_status(self):
        self.assertEqual(job.judge_gateway(head(NGINX_401), 401, "x")[0], "ok")
        self.assertEqual(job.judge_gateway(head(NGINX_403), 401, "x")[0], "red")
        self.assertEqual(job.judge_gateway(head(OTHER_403), 403, "x")[0], "red")
        self.assertEqual(job.judge_gateway((None, {}, "reset"), 403, "x")[0], "red")


class Init(unittest.TestCase):
    def test_as_built(self):
        self.assertEqual(job.judge_init(dict(INIT), EXPECT, ("Bash", "Read"))[0], "ok")

    def test_each_wrong(self):
        for k, v in (("claude_code_version", "2.1.1"), ("analytics_disabled", False),
                     ("mcp_servers", [{"name": "x"}]), ("permissionMode", "default"),
                     ("tools", ["Bash"]), ("memory_paths", ["/conv/home/m"])):
            with self.subTest(k):
                self.assertEqual(job.judge_init(dict(INIT, **{k: v}), EXPECT, ("Bash", "Read"))[0], "red")

    def test_no_event(self):
        self.assertEqual(job.judge_init(None, EXPECT, ("Bash", "Read"))[0], "red")


NETDEV = ("Inter-|   Receive\n face |bytes\n    lo: 1 2 3\n")


class Sandbox(unittest.TestCase):
    def test_whole(self):
        self.assertEqual(job.judge_sandbox(0, "3\n" + NETDEV)[0], "ok")

    def test_failed(self):
        self.assertEqual(job.judge_sandbox(1, "bwrap: No permissions to create a new namespace")[0], "red")

    def test_the_box_s_own_processes(self):
        self.assertEqual(job.judge_sandbox(0, "42\n" + NETDEV)[0], "red")

    def test_a_network(self):
        self.assertEqual(job.judge_sandbox(0, "3\n" + NETDEV + "  eth0: 1 2 3\n")[0], "red")

    def test_no_count(self):
        self.assertEqual(job.judge_sandbox(0, "pid=2\n" + NETDEV)[0], "red")

    def test_interfaces(self):
        self.assertEqual(job.interfaces(NETDEV + "  wt0: 0\n"), ["lo", "wt0"])


class StreamAndChecks(unittest.TestCase):
    def test_lines_both_ways(self):
        a, b = socket.socketpair()
        sa, sb = job.Stream(a), job.Stream(b)
        sa.send({"started": 1.5})
        self.assertEqual(sb.recv(2), {"started": 1.5})
        self.assertIsNone(sb.recv(0.1))          # nothing more: a timeout
        a.close()
        self.assertIsNone(sb.recv(2))            # the peer closed
        b.close()

    def test_a_check_that_raises_is_red_and_the_verdict_counts(self):
        a, b = socket.socketpair()
        c = job.Checks(job.Stream(a))
        c.run("fine", lambda: ("ok", "x"))
        c.run("boom", lambda: 1 / 0)
        c.run("blind", lambda: ("unread", "y"))
        self.assertEqual(c.verdict(), 1)
        lines = b.recv(65536).decode().splitlines()
        self.assertIn('"state":"red"', lines[1])
        self.assertIn('"selftest":"red"', lines[-1])
        a.close()
        b.close()

    def test_unread_alone_is_not_ok(self):
        a, b = socket.socketpair()
        c = job.Checks(job.Stream(a))
        c.run("blind", lambda: ("unread", "y"))
        self.assertEqual(c.verdict(), 3)
        a.close()
        b.close()


class Ask(unittest.TestCase):
    def serve(self, answer):
        srv = socket.create_server(("127.0.0.1", 0))
        port = srv.getsockname()[1]

        def one():
            conn, _ = srv.accept()
            conn.recv(4096)
            if answer is not None:
                conn.sendall(answer)
            conn.close()
            srv.close()
        threading.Thread(target=one, daemon=True).start()
        return port

    def test_an_answer(self):
        port = self.serve(SQUID_407)
        self.assertEqual(job.ask(port, job.connect_head("example.com:443"))[0], 407)

    def test_closed(self):
        port = self.serve(None)
        self.assertEqual(job.ask(port, job.connect_head("example.com:443")), (None, {}, "closed with no answer"))

    def test_nothing_listening(self):
        srv = socket.create_server(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.close()
        self.assertIsNone(job.ask(port, "x", timeout=2)[0])

    def test_heads(self):
        self.assertIn("Proxy-Authorization: Basic ", job.connect_head("h:443", "run:pw"))
        self.assertNotIn("Proxy-Authorization", job.connect_head("h:443"))
        self.assertIn("Authorization: Bearer s", job.get_head("/v1/messages", "s"))
        self.assertTrue(job.request_head("DELETE", "/todoist/api/v1/tasks", "t").startswith(
            "DELETE /todoist/api/v1/tasks HTTP/1.1\r\n"))



TURN = {"model": "opus", "effort": "max", "max_turns": 500, "tools": ["Bash", "Read"],
        "session": "123e4567-e89b-12d3-a456-426614174000", "resume": False, "cwd": "vault"}
PORTS = {"squid": 3128, "gateway": 8081}
FAKE_CLAUDE = """#!%s
import json, os, sys
print(json.dumps({"type": "system", "subtype": "init", "argv": sys.argv[1:], "cwd": os.getcwd(),
                  "env": {k: os.environ.get(k) for k in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_BASE_URL",
                          "HTTPS_PROXY", "https_proxy", "NO_PROXY", "ALL_PROXY", "TODOIST_API_TOKEN",
                          "TODOIST_API_BASE")}}))
sys.stderr.write("a warning\\n")
print("")
print(json.dumps({"type": "result", "subtype": "success", "result": "done"}))
sys.exit(int(os.environ.get("FAKE_CLAUDE_EXIT", "0")))
"""


class Turn(unittest.TestCase):
    """The agent's turn, with a stand-in `claude` on the PATH: what the CLI is handed, and what goes
    to the host."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = (job.TURN, job.PROMPT, job.DOORS, os.environ.get("PATH"), dict(os.environ))
        bin_dir = os.path.join(self.tmp, "bin")
        os.mkdir(bin_dir)
        with open(os.path.join(bin_dir, "claude"), "w") as fh:
            fh.write(FAKE_CLAUDE % sys.executable)
        os.chmod(os.path.join(bin_dir, "claude"), 0o755)
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
        os.environ["HTTPS_PROXY"] = "http://from-the-guest:1"      # the guest's own: never handed on
        os.environ["TODOIST_API_TOKEN"] = "from-the-guest"         # nor this: a run's own, or none
        job.TURN, job.PROMPT, job.DOORS = (os.path.join(self.tmp, n) for n in ("turn.json", "prompt.txt", "doors.json"))
        self.tree = os.path.join(self.tmp, "tree")
        os.makedirs(os.path.join(self.tree, "vault"))

    def tearDown(self):
        job.TURN, job.PROMPT, job.DOORS, _path, env = self.saved
        os.environ.clear()
        os.environ.update(env)
        shutil.rmtree(self.tmp)

    def run_turn(self, turn=TURN, squid=True, exit_code=0, todoist=None):
        with open(job.TURN, "w") as fh:
            json.dump(turn, fh)
        with open(job.PROMPT, "w") as fh:
            fh.write("Grüße – the prompt")
        doors = {"squid": "run-1:pw" if squid else None, "standin": "sk-ant-oat01-BOX-run-1-x",
                 "todoist": todoist}
        with open(job.DOORS, "w") as fh:
            json.dump(doors, fh)
        os.environ["FAKE_CLAUDE_EXIT"] = str(exit_code)
        a, b = socket.socketpair()
        rc = job.turn(job.Stream(a), {"run": "run-1", "doors": {"squid": squid, "gateway": True}},
                      doors, {"doorPorts": PORTS}, tree=self.tree)
        a.close()
        data = b""
        while True:
            chunk = b.recv(65536)
            if not chunk:
                break
            data += chunk
        b.close()
        return rc, [json.loads(x) for x in data.decode().splitlines()]

    def test_the_cli_as_the_worker_starts_it(self):
        rc, lines = self.run_turn()
        self.assertEqual(rc, 0)
        init = lines[0]
        self.assertEqual(init["argv"][:2], ["-p", "Grüße – the prompt"])
        argv = init["argv"]
        for flag, value in (("--model", "opus"), ("--effort", "max"), ("--max-turns", "500"),
                            ("--permission-mode", "bypassPermissions"), ("--tools", "Bash,Read"),
                            ("--session-id", TURN["session"])):
            self.assertEqual(argv[argv.index(flag) + 1], value)
        self.assertNotIn("--resume", argv)
        self.assertEqual(init["cwd"], os.path.join(self.tree, "vault"))
        env = init["env"]
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "sk-ant-oat01-BOX-run-1-x")
        self.assertEqual(env["ANTHROPIC_BASE_URL"], "http://127.0.0.1:8081")
        self.assertEqual(env["HTTPS_PROXY"], "http://run-1:pw@127.0.0.1:3128")
        self.assertEqual(env["https_proxy"], env["HTTPS_PROXY"])
        self.assertEqual(env["NO_PROXY"], "127.0.0.1,localhost")
        self.assertEqual(lines[1]["type"], "result")             # the empty line was not sent
        self.assertEqual((lines[-1]["job"], lines[-1]["code"]), ("cli-exit", 0))
        self.assertIn("a warning", lines[-1]["stderr"])
        # read once and gone: the credentials and the prompt are not the agent's to find in /work
        self.assertFalse(os.path.exists(job.DOORS) or os.path.exists(job.PROMPT))

    def test_a_resumed_conversation_and_no_tools(self):
        rc, lines = self.run_turn(dict(TURN, resume=True, tools=[], effort=None, cwd=""))
        argv = lines[0]["argv"]
        self.assertEqual(argv[argv.index("--resume") + 1], TURN["session"])
        self.assertNotIn("--session-id", argv)
        self.assertNotIn("--effort", argv)
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertEqual(lines[0]["cwd"], self.tree)

    def test_a_box_with_no_way_out_names_none(self):
        rc, lines = self.run_turn(squid=False)
        env = lines[0]["env"]
        self.assertIsNone(env["HTTPS_PROXY"])
        self.assertIsNone(env["https_proxy"])
        self.assertIsNone(env["NO_PROXY"])

    def test_a_run_with_a_todoist_stand_in_hands_it_to_the_todoist_command(self):
        rc, lines = self.run_turn(todoist="todoist-BOX-run-1-y")
        env = lines[0]["env"]
        self.assertEqual(env["TODOIST_API_TOKEN"], "todoist-BOX-run-1-y")
        self.assertEqual(env["TODOIST_API_BASE"], "http://127.0.0.1:8081/todoist/api/v1")
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "sk-ant-oat01-BOX-run-1-x")   # each its own

    def test_a_run_without_one_names_no_todoist(self):
        env = self.run_turn()[1][0]["env"]
        self.assertIsNone(env["TODOIST_API_TOKEN"])         # not even the guest's own
        self.assertIsNone(env["TODOIST_API_BASE"])

    def test_the_job_ends_as_the_cli_did(self):
        rc, lines = self.run_turn(exit_code=1)
        self.assertEqual((rc, lines[-1]["code"]), (1, 1))

    def test_a_cwd_the_tree_does_not_have(self):
        rc, lines = self.run_turn(dict(TURN, cwd="nowhere"))
        self.assertEqual((rc, lines[-1]["job"]), (2, "no-cwd"))


class Tree(unittest.TestCase):
    def setUp(self):
        self.tree = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tree)

    def put(self, files):
        for rel, data in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.tree, rel)), exist_ok=True)
            with open(os.path.join(self.tree, rel), "wb") as fh:
                fh.write(data)
        manifest = {"files": {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()}}
        with open(os.path.join(self.tree, job.TREE_IN), "w") as fh:
            json.dump(manifest, fh)

    def test_read_back_and_one_written(self):
        self.put({"vault/a.md": b"a", "vault/sub/b.bin": bytes(range(256))})
        state, _detail = job.check_tree({"tree": True, "run": "r1"}, self.tree)
        self.assertEqual(state, "ok")
        with open(os.path.join(self.tree, job.TREE_OUT)) as fh:
            self.assertEqual(fh.read(), "r1\n")

    def test_a_file_that_is_not_as_sent(self):
        self.put({"vault/a.md": b"a"})
        with open(os.path.join(self.tree, "vault/a.md"), "wb") as fh:
            fh.write(b"b")
        self.assertEqual(job.check_tree({"tree": True, "run": "r1"}, self.tree)[0], "red")

    def test_no_tree_handed_in_sees_an_empty_one(self):
        self.assertEqual(job.check_tree({"tree": False, "run": "r1"}, self.tree)[0], "ok")
        open(os.path.join(self.tree, "x"), "w").close()
        self.assertEqual(job.check_tree({"tree": False, "run": "r1"}, self.tree)[0], "red")


if __name__ == "__main__":
    unittest.main()
