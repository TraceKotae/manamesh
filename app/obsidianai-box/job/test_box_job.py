"""The box job's judges and stream, every branch, with no guest (checks.obsidianai-box).

What needs the guest itself — bubblewrap, the CLI, the doors through their relays — is fired by the
self-test on msa2 (hosts/msa2/obsidianai-box/box_check.py); here each answer it can get is judged.
"""

import socket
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


if __name__ == "__main__":
    unittest.main()
