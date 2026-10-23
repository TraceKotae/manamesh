"""checks.obsidianai-doors: obsidianai-squid-router against a stand-in router and a stand-in docker —
a first list, an unchanged one, a changed one, a read that fails with and without a list, a docker
that cannot be asked, a squid that cannot be told, the pod started once for want of a list — and no
address in any line it prints."""

import json
import os
import tempfile
import types
import unittest

import router_list as rl
from lan_gear_doors import Unread

ADDRS = [("192.0.2.9", "br-lan"), ("198.51.100.20", "inf.7"), ("8.8.4.4", "pe-wan1_poe"),
         ("8.8.8.8", "inf.7b")]  # the first two are not global and are left out
ENV = {"OMADA_SNMP_HOST": "192.168.0.1", "OMADA_SNMP_USER": "u", "OMADA_SNMP_AUTH_PASS": "p"}


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class FakeRun:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, argv, timeout=60):
        self.calls.append(argv)
        for prefix, answer in self.answers:
            if argv[:len(prefix)] == prefix:
                return answer
        return 0, ""


class Update(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.args = types.SimpleNamespace(list=os.path.join(d, "wan.acl"), state=os.path.join(d, "s.json"),
                                          gid=os.getgid(), owner=os.getuid(), container="obsidianai-squid",
                                          pod_unit="manamesh-pod-obsidianai-squid.service", tries=3, gap=0)

    def update(self, run, addresses=lambda *a: ADDRS, now=1000.0):
        rc, line = rl.update(self.args, ENV, now=now, run=run, addresses=addresses, sleep=lambda s: None)
        for addr, _ in ADDRS:
            self.assertNotIn(addr, line)
        return rc, line

    def test_first_list_written_squid_told_and_the_failed_pod_started(self):
        run = FakeRun([(["docker", "container", "inspect"], (0, "true")),
                       (["systemctl", "is-failed"], (0, ""))])
        rc, line = self.update(run)
        self.assertEqual(rc, 0)
        body = [l for l in read(self.args.list).splitlines() if not l.startswith("#")]
        self.assertEqual(body, ["8.8.4.4", "8.8.8.8"])
        self.assertIn(["docker", "kill", "--signal", "HUP", "obsidianai-squid"], run.calls)
        self.assertIn(["systemctl", "start", "--no-block", "manamesh-pod-obsidianai-squid.service"], run.calls)
        self.assertIn("2 address(es) on inf.7b, pe-wan1_poe — written; squid told", line)
        st = json.loads(read(self.args.state))
        self.assertEqual((st["ok_at"], st["count"], st["unread"]), (1000.0, 2, None))
        self.assertNotIn("8.8.8.8", json.dumps(st))

    def test_unchanged_is_left_alone_and_squid_not_told(self):
        self.update(FakeRun([(["docker", "container", "inspect"], (0, "true"))]))
        run = FakeRun([])
        rc, line = self.update(run, now=1300.0)
        self.assertEqual((rc, run.calls), (0, []))
        self.assertTrue(line.endswith("— unchanged"))

    def test_changed_list_tells_squid_and_never_restarts_a_pod_that_had_a_list(self):
        self.update(FakeRun([(["docker", "container", "inspect"], (0, "true"))]))
        run = FakeRun([(["docker", "container", "inspect"], (0, "true")),
                       (["systemctl", "is-failed"], (0, ""))])
        rc, line = self.update(run, addresses=lambda *a: [("8.8.4.4", "pe-wan1_poe")], now=1300.0)
        self.assertEqual(rc, 0)
        self.assertIn(["docker", "kill", "--signal", "HUP", "obsidianai-squid"], run.calls)
        self.assertFalse(any(c[:2] == ["systemctl", "start"] for c in run.calls))

    def test_unread_keeps_the_list_and_says_how_old(self):
        self.update(FakeRun([(["docker", "container", "inspect"], (0, "false"))]))
        before = read(self.args.list)

        def fails(*a):
            raise Unread("the router's SNMP timed out")
        run = FakeRun([])
        rc, line = self.update(run, addresses=fails, now=1000.0 + 600)
        self.assertEqual(rc, 0)
        self.assertEqual(read(self.args.list), before)
        self.assertIn("unread — the router's SNMP timed out; the list of 10 min ago stays", line)
        st = json.loads(read(self.args.state))
        self.assertEqual((st["ok_at"], st["tried_at"]), (1000.0, 1600.0))
        self.assertEqual(run.calls, [])

    def test_unread_with_no_list_says_squid_does_not_start(self):
        def fails(*a):
            raise Unread("no global address in the router's table")
        rc, line = self.update(FakeRun([]), addresses=fails)
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(self.args.list))
        self.assertIn("there is no list, and squid does not start without one", line)

    def test_tries_again_before_unread(self):
        seen = []

        def flaky(*a):
            seen.append(1)
            if len(seen) < 3:
                raise Unread("timed out")
            return ADDRS
        rc, _ = self.update(FakeRun([(["docker", "container", "inspect"], (0, "true"))]), addresses=flaky)
        self.assertEqual((rc, len(seen)), (0, 3))

    def test_docker_that_cannot_be_asked_or_squid_that_cannot_be_told_is_a_failure(self):
        rc, line = self.update(FakeRun([(["docker", "container", "inspect"], (None, "OSError"))]))
        self.assertEqual(rc, 1)
        self.assertIn("unread — docker could not say whether squid runs", line)
        os.unlink(self.args.list)
        rc, line = self.update(FakeRun([(["docker", "container", "inspect"], (0, "true")),
                                        (["docker", "kill"], (1, "no"))]))
        self.assertEqual(rc, 1)
        self.assertIn("squid could NOT be told", line)

    def test_absent_squid_reads_the_list_when_it_starts(self):
        rc, line = self.update(FakeRun([(["docker", "container", "inspect"], (1, "Error: No such container: obsidianai-squid"))]))
        self.assertEqual(rc, 0)
        self.assertIn("squid is absent and reads the list when it starts", line)

    def test_missing_credentials_are_unread(self):
        with self.assertRaises(Unread):
            rl.read_router({}, 1, 0)


if __name__ == "__main__":
    unittest.main()
