"""Every answer of container-fence-check, fired against a stand-in for msa2.

Nothing here can be summoned on the estate without opening the fence it watches: a container
that reaches the mesh as msa2, a chain that lost its hook, a docker that cannot run the
knock, a Pi that answers nobody. So each is played here by a fake command runner, and the
look is read back through the same `look()` the reporter calls — the verdict, the state file
it leaves, and what it pushed.
"""

import json
import os
import tempfile
import unittest

import container_fence_check as cfc

IMAGE = "netbird:0.79.0-9d8480d87b7f"
URL = "http://100.94.182.150:8080/health"
PUSH = "http://100.94.182.150:8080/api/v1/endpoints/mesh_container-fence/external"
HOOKS = [
    ("iptables", "DOCKER-USER", "MANAMESH-LAN"),
    ("iptables", "DOCKER-USER", "MANAMESH-VETH"),
    ("iptables", "INPUT", "MANAMESH-HOST"),
    ("ip6tables", "INPUT", "MANAMESH-HOST"),
]


class Msa2:
    """A stand-in for the box: what each command answers, and a record of what was run."""

    def __init__(self, hook_rc=0, knock_out="knock-rc=1\n", knock_rc=1, control_rc=0, hooks=None):
        self.hook_rc = hook_rc
        self.hooks = hooks or {}            # (family, chain) -> rc, where it differs
        self.knock_out, self.knock_rc, self.control_rc = knock_out, knock_rc, control_rc
        self.ran = []

    def run(self, argv, timeout):
        self.ran.append(argv)
        if argv[0] in ("iptables", "ip6tables"):
            return self.hooks.get((argv[0], argv[-1]), self.hook_rc), ""
        if argv[:3] == ["docker", "rm", "-f"]:
            return 1, ""                     # nothing to remove, the usual case
        if argv[:2] == ["docker", "run"]:
            return self.knock_rc, self.knock_out
        if argv[0] == "curl":
            return self.control_rc, ""
        raise AssertionError("unexpected command: %r" % (argv,))


class Looks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "state.json")
        self.fwd = os.path.join(self.tmp.name, "forwarding")
        self.forwarding("0")
        self.pushed = []

    def forwarding(self, text):
        with open(self.fwd, "w", encoding="ascii") as fh:
            fh.write(text + "\n")

    def look(self, box, now=1000.0, hooks=HOOKS):
        def post(url, token, ok, error):
            self.pushed.append((url, token, ok, error))
            return True
        return cfc.look(hooks, IMAGE, URL, self.state, PUSH, "tok", now=now, run=box.run,
                        post=post, forwarding_path=self.fwd)

    def unread_since(self):
        with open(self.state, encoding="utf-8") as fh:
            return json.load(fh)["unread_since"]


class TestTheFenceHolds(Looks):
    def test_unanswered_for_the_container_and_answered_for_msa2_is_green(self):
        line = self.look(Msa2())
        self.assertEqual(line, "container-fence: ok")
        self.assertEqual(self.pushed, [(PUSH, "tok", True, "")])
        self.assertIsNone(self.unread_since())

    def test_every_declared_chain_is_asked_for_where_it_hangs(self):
        box = Msa2()
        self.look(box)
        asked = [a for a in box.ran if a[0] in ("iptables", "ip6tables")]
        self.assertEqual(asked, [[f, "-w", "5", "-C", p, "-j", c] for f, p, c in HOOKS])

    def test_a_chain_the_module_adds_is_watched_without_an_edit_here(self):
        box = Msa2(hooks={("iptables", "MANAMESH-MESH"): 2})
        line = self.look(box, hooks=HOOKS + [("iptables", "DOCKER-USER", "MANAMESH-MESH")])
        self.assertEqual(line, "container-fence: red not-hooked-MANAMESH-MESH")


class TestTheKnock(Looks):
    def test_an_answer_is_red_whatever_else_is_true(self):
        # 2026-10-05, the live state this file was written against: the request is answered.
        line = self.look(Msa2(knock_out="knock-rc=0\n", knock_rc=0))
        self.assertEqual(line, "container-fence: red reached-as-host")
        self.assertEqual(self.pushed, [(PUSH, "tok", False, "reached-as-host")])

    def test_an_answer_is_red_even_when_msa2_itself_got_none(self):
        line = self.look(Msa2(knock_out="knock-rc=0\n", knock_rc=0, control_rc=28))
        self.assertEqual(line, "container-fence: red reached-as-host")

    def test_the_seat_is_a_plain_container_that_can_do_one_thing(self):
        argv = cfc.knock_argv(IMAGE, URL)
        joined = " ".join(argv)
        self.assertIn("--network bridge", joined)      # no mesh interface of its own
        self.assertIn("--pull never", joined)          # the image docker already holds
        self.assertIn("--cap-drop ALL", joined)
        self.assertIn("--user 65534:65534", joined)
        self.assertNotIn("--privileged", joined)
        self.assertNotIn("--network host", joined)     # the host is not a container
        self.assertEqual(argv[-1], URL)
        self.assertIn(IMAGE, argv)

    def test_a_leftover_seat_is_removed_before_the_knock(self):
        box = Msa2()
        self.look(box)
        dockers = [a for a in box.ran if a[0] == "docker"]
        self.assertEqual(dockers[0], ["docker", "rm", "-f", cfc.KNOCK_NAME])
        self.assertEqual(dockers[1][:2], ["docker", "run"])

    def test_docker_exiting_1_without_the_seats_own_line_was_not_a_knock(self):
        # ⭐ The trap: the docker CLI exits 1 when it cannot reach its daemon, and so does a
        # request that failed. Read by exit status alone, a dead docker is a holding fence.
        line = self.look(Msa2(knock_out="", knock_rc=1))
        self.assertEqual(line, "container-fence: hold knock-not-run")
        self.assertEqual(self.pushed, [], "an unread look must push nothing, least of all green")

    def test_a_seat_that_could_not_start_is_unread(self):
        for rc in (125, 126, 127, None):
            self.pushed.clear()
            line = self.look(Msa2(knock_out="", knock_rc=rc))
            self.assertEqual(line, "container-fence: hold knock-not-run", rc)
            self.assertEqual(self.pushed, [])

    def test_a_mangled_status_line_is_unread(self):
        line = self.look(Msa2(knock_out="knock-rc=\n"))
        self.assertEqual(line, "container-fence: hold knock-not-run")

    def test_unanswered_for_both_says_nothing_about_the_fence(self):
        line = self.look(Msa2(control_rc=28))
        self.assertEqual(line, "container-fence: hold far-end-unanswered")
        self.assertEqual(self.pushed, [])

    def test_the_control_that_could_not_run_is_no_answer_either(self):
        line = self.look(Msa2(control_rc=None))
        self.assertEqual(line, "container-fence: hold far-end-unanswered")


class TestAFenceSwitchedOff(Looks):
    """`manamesh.containerEgress.enable = false` is the module's rollback lever: it declares
    no chain, so there is no hook to ask for. The knock is what says the fence is gone."""

    def test_no_declared_chain_and_an_answered_knock_is_red(self):
        line = self.look(Msa2(knock_out="knock-rc=0\n", knock_rc=0), hooks=[])
        self.assertEqual(line, "container-fence: red reached-as-host")

    def test_no_declared_chain_is_not_by_itself_a_finding(self):
        self.assertEqual(self.look(Msa2(), hooks=[]), "container-fence: ok")


class TestTheHooks(Looks):
    def test_a_missing_jump_is_red_by_the_chains_name(self):
        line = self.look(Msa2(hooks={("iptables", "MANAMESH-LAN"): 1}))
        self.assertEqual(line, "container-fence: red not-hooked-MANAMESH-LAN")

    def test_a_chain_that_does_not_exist_is_red_too(self):
        # What the fence's own stop leaves: it deletes its chains, and iptables then exits 2.
        line = self.look(Msa2(hooks={("iptables", "MANAMESH-LAN"): 2,
                                     ("iptables", "MANAMESH-VETH"): 2}))
        self.assertEqual(line, "container-fence: red not-hooked-MANAMESH-LAN,not-hooked-MANAMESH-VETH")

    def test_the_family_is_named(self):
        line = self.look(Msa2(hooks={("ip6tables", "MANAMESH-HOST"): 1}))
        self.assertEqual(line, "container-fence: red not-hooked-MANAMESH-HOST-v6")

    def test_iptables_that_could_not_answer_is_unread_not_missing(self):
        for rc in (4, 3, None):
            self.pushed.clear()
            line = self.look(Msa2(hooks={("iptables", "MANAMESH-LAN"): rc}))
            self.assertEqual(line, "container-fence: hold hooks-unread", rc)
            self.assertEqual(self.pushed, [])

    def test_the_knock_is_fired_even_when_a_hook_is_missing(self):
        box = Msa2(hooks={("iptables", "MANAMESH-LAN"): 2}, knock_out="knock-rc=0\n", knock_rc=0)
        line = self.look(box)
        self.assertEqual(line, "container-fence: red not-hooked-MANAMESH-LAN,reached-as-host")


class TestIPv6Forwarding(Looks):
    def test_on_is_red(self):
        self.forwarding("1")
        self.assertEqual(self.look(Msa2()), "container-fence: red ipv6-forwarding-on")

    def test_unreadable_is_unread(self):
        os.remove(self.fwd)
        self.assertEqual(self.look(Msa2()), "container-fence: hold forwarding-unread")

    def test_anything_but_0_or_1_is_unread(self):
        self.forwarding("2")
        self.assertEqual(self.look(Msa2()), "container-fence: hold forwarding-unread")


class TestUnreadIsBounded(Looks):
    def test_held_inside_the_bound_then_red_by_name(self):
        dead = Msa2(knock_out="", knock_rc=1)
        self.assertEqual(self.look(dead, now=1000), "container-fence: hold knock-not-run")
        self.assertEqual(self.unread_since(), 1000)
        self.assertEqual(self.look(dead, now=1000 + cfc.DEFER_S), "container-fence: hold knock-not-run")
        self.assertEqual(self.pushed, [])
        line = self.look(dead, now=1000 + cfc.DEFER_S + 1)
        self.assertEqual(line, "container-fence: red unread-10m-knock-not-run")
        self.assertEqual(self.pushed, [(PUSH, "tok", False, "unread-10m-knock-not-run")])
        self.assertEqual(self.unread_since(), 1000, "the clock keeps its start while unread lasts")

    def test_one_good_look_clears_the_clock(self):
        dead = Msa2(knock_out="", knock_rc=1)
        self.look(dead, now=1000)
        self.assertEqual(self.look(Msa2(), now=1300), "container-fence: ok")
        self.assertIsNone(self.unread_since())
        self.assertEqual(self.look(dead, now=2000), "container-fence: hold knock-not-run")
        self.assertEqual(self.unread_since(), 2000, "a new spell starts a new clock")

    def test_red_is_said_at_once_and_the_unread_clock_runs_beside_it(self):
        box = Msa2(hooks={("iptables", "MANAMESH-LAN"): 1}, knock_out="", knock_rc=125)
        self.assertEqual(self.look(box, now=1000), "container-fence: red not-hooked-MANAMESH-LAN")
        self.assertEqual(self.unread_since(), 1000)

    def test_a_state_file_that_cannot_be_read_starts_the_clock_again(self):
        for junk in ("", "not json", "[]", '{"unread_since": "soon"}', '{"unread_since": true}'):
            with open(self.state, "w", encoding="utf-8") as fh:
                fh.write(junk)
            self.assertEqual(self.look(Msa2(knock_out="", knock_rc=1), now=5000),
                             "container-fence: hold knock-not-run", junk)
            self.assertEqual(self.unread_since(), 5000, junk)

    def test_several_reasons_are_all_named(self):
        os.remove(self.fwd)
        box = Msa2(hooks={("iptables", "MANAMESH-LAN"): 4}, knock_out="", knock_rc=125)
        self.assertEqual(self.look(box, now=1000),
                         "container-fence: hold hooks-unread,forwarding-unread,knock-not-run")


class TestTheCommandLine(unittest.TestCase):
    def test_a_hook_is_three_named_parts(self):
        self.assertEqual(cfc.parse_hook("iptables:DOCKER-USER:MANAMESH-LAN"),
                         ("iptables", "DOCKER-USER", "MANAMESH-LAN"))
        for bad in ("iptables:INPUT", "nft:INPUT:X", "iptables::X", "iptables:INPUT:X:Y", ""):
            with self.assertRaises(Exception, msg=bad):
                cfc.parse_hook(bad)

    def test_an_argument_it_does_not_take_is_refused(self):
        with self.assertRaises(SystemExit) as ctx:
            cfc.main(["--hook", "iptables:INPUT:X", "--frobnicate"])
        self.assertEqual(ctx.exception.code, 2)

    def test_a_missing_argument_is_refused(self):
        with self.assertRaises(SystemExit) as ctx:
            cfc.main(["--hook", "iptables:INPUT:X", "--image", IMAGE, "--url", URL,
                      "--state", "/x", "--push-url", PUSH])
        self.assertEqual(ctx.exception.code, 2)


class TestThePush(unittest.TestCase):
    def test_the_row_gets_success_and_the_error_as_gatus_reads_them(self):
        seen = {}

        class Answer:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(req, timeout):
            seen["url"], seen["method"] = req.full_url, req.get_method()
            seen["auth"], seen["timeout"] = req.get_header("Authorization"), timeout
            return Answer()

        real = cfc.urllib.request.urlopen
        cfc.urllib.request.urlopen = fake_urlopen
        try:
            self.assertTrue(cfc.post(PUSH, "tok", False, "not-hooked-MANAMESH-LAN,reached-as-host"))
        finally:
            cfc.urllib.request.urlopen = real
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["auth"], "Bearer tok")
        self.assertEqual(seen["url"], PUSH + "?success=false&error=not-hooked-MANAMESH-LAN%2Creached-as-host")

    def test_a_push_that_fails_is_swallowed(self):
        def refusing(req, timeout):
            raise OSError("no route")

        real = cfc.urllib.request.urlopen
        cfc.urllib.request.urlopen = refusing
        try:
            self.assertFalse(cfc.post(PUSH, "tok", True, ""))
        finally:
            cfc.urllib.request.urlopen = real


if __name__ == "__main__":
    unittest.main()
