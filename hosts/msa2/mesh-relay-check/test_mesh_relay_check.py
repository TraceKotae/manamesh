"""Every answer of mesh-relay-check, fired against a stand-in for msa2.

A resolver that stops answering, a client handed a relay in Madrid, a docker that does not
answer: each is played here by a fake command runner, and the look is read back through the
same `look()` the reporter calls — the verdict, the state file it leaves, and what it pushed.
The status text is the shape `netbird status --json` printed on msa2 on 2026-11-30 (client
0.83.2), cut to the keys the look reads and a few it does not.
"""

import calendar
import json
import os
import tempfile
import unittest

import mesh_relay_check as mrc

HOST_CLIENT = "/nix/store/x-netbird-wrapper-mesh/bin/netbird-mesh"
PUSH = "http://100.94.182.150:8080/api/v1/endpoints/mesh_relays/external"
NAMES = ["cache.nixos.org", "github.com"]
FRA = "rels://streamline-de-fra1-8.relay.netbird.io:443"
MAD = "rels://streamline-es-mad1-3.relay.netbird.io:443"
CHI = "rels://streamline-us-chi1-2.relay.netbird.io:443"
# A look's clock, and a container that started the day before it.
NOW = float(calendar.timegm((2026, 11, 30, 19, 10, 0, 0, 0, 0)))
LONG_AGO = "2026-11-29T20:12:31.534862482Z"


def status(relay=FRA, extra=None):
    """A client's `netbird status --json`; relay None = no rels entry at all."""
    details = [
        {"uri": "stun:stun.netbird.io:443", "available": True, "error": ""},
        {"uri": "stun:stun.netbird.io:5555", "available": True, "error": ""},
        {"uri": "turns:turn.netbird.io:443?transport=tcp", "available": True, "error": ""},
    ]
    if relay is not None:
        details.append({"uri": relay, "available": True, "error": "", "transport": "ws"})
    doc = {
        "daemonVersion": "0.83.2",
        "daemonStatus": "Connected",
        "management": {"url": "https://api.netbird.io:443", "connected": True, "error": ""},
        "signal": {"url": "https://signal.netbird.io:443", "connected": True, "error": ""},
        "relays": {"total": len(details), "available": len(details), "details": details},
        "peers": {"total": 2, "connected": 2, "details": []},
    }
    doc.update(extra or {})
    return json.dumps(doc)


class Msa2:
    """A stand-in for the box: what each command answers, and a record of what was run.

    `lookup` is a list of exit statuses resolvectl gives, one per call, the last repeated;
    `sidecars` maps a container to (exit status, stdout) of its status; `host` likewise;
    `started` maps a container to its `State.StartedAt`, LONG_AGO where it is not named."""

    def __init__(self, lookup=(0,), host=(0, status()), sidecars=None, ps_rc=0, started=None,
                 inspect_rc=0):
        self.lookup = list(lookup)
        self.host = host
        self.sidecars = {"gitlab-sidecar": (0, status()), "hello-sidecar": (0, status())} \
            if sidecars is None else sidecars
        self.ps_rc = ps_rc
        self.started = started or {}
        self.inspect_rc = inspect_rc
        self.ran = []

    def run(self, argv, timeout):
        self.ran.append(argv)
        if argv[0] == "resolvectl":
            rc = self.lookup.pop(0) if len(self.lookup) > 1 else self.lookup[0]
            return rc, "" if rc else "github.com IN A 140.82.121.4\n"
        if argv[0] == HOST_CLIENT:
            return self.host
        if argv[:2] == ["docker", "ps"]:
            if self.ps_rc != 0:
                return self.ps_rc, ""
            return 0, "".join(name + "\n" for name in self.sidecars)
        if argv[:2] == ["docker", "exec"]:
            return self.sidecars[argv[2]]
        if argv[:2] == ["docker", "inspect"]:
            if self.inspect_rc != 0:
                return self.inspect_rc, ""
            return 0, "".join("/%s %s\n" % (name, self.started.get(name, LONG_AGO))
                              for name in argv[4:])
        raise AssertionError("unexpected command: %r" % (argv,))


class Parsing(unittest.TestCase):
    def test_a_relays_name_gives_its_city(self):
        self.assertEqual(mrc.zone_of("streamline-de-fra1-8.relay.netbird.io"), ("de-fra1", "de-fra"))
        self.assertEqual(mrc.zone_of("streamline-es-mad1-3.relay.netbird.io"), ("es-mad1", "es-mad"))
        self.assertEqual(mrc.zone_of("streamline-us-chi1-2.relay.netbird.io"), ("us-chi1", "us-chi"))

    def test_a_name_with_no_city_says_none(self):
        self.assertEqual(mrc.zone_of("relay.netbird.io"), (None, None))
        self.assertEqual(mrc.zone_of("relay-eu-north.netbird.io"), (None, None))

    def test_the_first_rels_entry_is_the_clients_own_relay(self):
        self.assertEqual(mrc.relay_host(status()), "streamline-de-fra1-8.relay.netbird.io")

    def test_no_rels_entry_is_no_relay_held(self):
        self.assertEqual(mrc.relay_host(status(relay=None)), "")

    def test_the_url_management_hands_out_reads_as_itself(self):
        self.assertEqual(mrc.relay_host(status(relay="rels://relay.netbird.io:443")), mrc.UNDRAWN)

    def test_text_that_is_no_status_is_unread(self):
        self.assertIsNone(mrc.relay_host(""))
        self.assertIsNone(mrc.relay_host("Daemon status: NeedsLogin"))
        self.assertIsNone(mrc.relay_host(json.dumps({"daemonStatus": "Connected"})))
        self.assertIsNone(mrc.relay_host(json.dumps({"relays": {"details": "none"}})))
        self.assertIsNone(mrc.relay_host(json.dumps(["relays"])))


class Lookup(unittest.TestCase):
    def setUp(self):
        self.slept = []

    def ask(self, box):
        return mrc.ask_lookup(NAMES, run=box.run, sleep=self.slept.append)

    def test_one_answer_is_enough(self):
        box = Msa2(lookup=[1, 0])
        self.assertIs(self.ask(box), True)
        self.assertEqual(self.slept, [])
        self.assertEqual(box.ran[0], ["resolvectl", "query", "--cache=no", "--search=no",
                                      "--legend=no", "-t", "A", "cache.nixos.org"])

    def test_a_resolver_back_in_the_second_round_answered(self):
        self.assertIs(self.ask(Msa2(lookup=[1, 1, 0])), True)
        self.assertEqual(self.slept, [mrc.PAUSE_S])

    def test_no_answer_in_any_round_is_silent(self):
        box = Msa2(lookup=[1])
        self.assertIs(self.ask(box), False)
        self.assertEqual(len(box.ran), mrc.ROUNDS * len(NAMES))
        self.assertEqual(self.slept, [mrc.PAUSE_S] * (mrc.ROUNDS - 1))

    def test_resolvectl_that_never_ran_is_unread_not_silent(self):
        self.assertIsNone(self.ask(Msa2(lookup=[None])))

    def test_one_real_refusal_among_runs_that_failed_is_silent(self):
        self.assertIs(self.ask(Msa2(lookup=[None, 1, None])), False)


class Looks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "state.json")
        self.pushed = []
        self.slept = []

    def post(self, url, token, ok, error):
        self.assertEqual((url, token), (PUSH, "s3cret"))
        self.pushed.append((ok, error))
        return True

    def look(self, box, now=NOW):
        return mrc.look("msa2", "de-fra", NAMES, HOST_CLIENT, self.state, PUSH, "s3cret",
                        now=now, run=box.run, post=self.post, sleep=self.slept.append)

    def saved(self):
        with open(self.state, encoding="utf-8") as fh:
            return json.load(fh)

    def test_every_client_near_and_the_lookup_answering_is_green(self):
        line = self.look(Msa2())
        self.assertEqual(self.pushed, [(True, "")])
        self.assertEqual(self.saved(), {})
        self.assertIn("lookup answered; 3 near de-fra, 0 not drawn yet, 0 starting", line)

    def test_a_sidecar_on_madrid_is_red_by_box_client_and_zone(self):
        box = Msa2(sidecars={"gitlab-sidecar": (0, status(MAD)), "hello-sidecar": (0, status())})
        self.look(box)
        self.assertEqual(self.pushed, [(False, "msa2-far-relay-gitlab-es-mad1")])

    def test_the_host_agent_on_chicago_is_red(self):
        self.look(Msa2(host=(0, status(CHI))))
        self.assertEqual(self.pushed, [(False, "msa2-far-relay-host-us-chi1")])

    def test_a_relay_whose_name_says_no_city_is_not_near(self):
        self.look(Msa2(host=(0, status("rels://relay-eu-north.netbird.io:443"))))
        self.assertEqual(self.pushed, [(False, "msa2-far-relay-host-relay-eu-north")])

    def test_a_silent_lookup_is_red_at_once(self):
        self.look(Msa2(lookup=[1]))
        self.assertEqual(self.pushed, [(False, "msa2-resolver-silent")])
        self.assertEqual(self.slept, [mrc.PAUSE_S] * (mrc.ROUNDS - 1))

    def test_both_findings_together(self):
        box = Msa2(lookup=[1], sidecars={"gitlab-sidecar": (0, status(MAD))})
        self.look(box)
        self.assertEqual(self.pushed, [(False, "msa2-resolver-silent,msa2-far-relay-gitlab-es-mad1")])

    def test_a_client_with_no_relay_drawn_yet_is_not_judged(self):
        box = Msa2(sidecars={"meshcanary-sidecar": (0, status(relay=None)),
                             "hello-sidecar": (0, status("rels://relay.netbird.io:443"))})
        line = self.look(box)
        self.assertEqual(self.pushed, [(True, "")])
        self.assertIn("1 near de-fra, 2 not drawn yet", line)

    def test_an_unread_client_is_held_then_red_by_name(self):
        box = Msa2(sidecars={"gitlab-sidecar": (1, ""), "hello-sidecar": (0, status())})
        t0 = NOW
        self.assertIn("hold gitlab", self.look(box, now=t0))
        self.assertEqual(self.pushed, [])
        self.assertEqual(self.saved(), {"gitlab": t0})
        self.look(box, now=t0 + 305)
        self.assertEqual(self.pushed, [])
        self.look(box, now=t0 + 610)
        self.assertEqual(self.pushed, [(False, "unread-10m-msa2-gitlab")])
        self.assertEqual(self.saved(), {"gitlab": t0})  # the clock runs from the first miss

    def test_a_client_read_again_clears_its_clock(self):
        t0 = NOW
        self.look(Msa2(sidecars={"gitlab-sidecar": (1, "")}), now=t0)
        self.look(Msa2(sidecars={"gitlab-sidecar": (0, status())}), now=t0 + 305)
        self.assertEqual(self.pushed, [(True, "")])
        self.assertEqual(self.saved(), {})

    def test_each_subject_keeps_its_own_clock(self):
        t0 = NOW
        self.look(Msa2(sidecars={"gitlab-sidecar": (1, ""), "hello-sidecar": (0, status())}), now=t0)
        self.look(Msa2(sidecars={"gitlab-sidecar": (0, status()), "hello-sidecar": (1, "")}),
                  now=t0 + 600)
        self.assertEqual(self.pushed, [])        # hello is new at +600: held, not red
        self.assertEqual(self.saved(), {"hello": t0 + 600})

    def test_a_finding_is_pushed_while_another_read_is_held(self):
        box = Msa2(sidecars={"gitlab-sidecar": (0, status(MAD)), "hello-sidecar": (1, "")})
        self.look(box)
        self.assertEqual(self.pushed, [(False, "msa2-far-relay-gitlab-es-mad1")])
        self.assertIn("hello", self.saved())

    def test_sidecars_that_cannot_be_listed_are_unread(self):
        t0 = NOW
        self.look(Msa2(ps_rc=1), now=t0)
        self.assertEqual(self.pushed, [])
        self.look(Msa2(ps_rc=1), now=t0 + 600)
        self.assertEqual(self.pushed, [(False, "unread-10m-msa2-sidecars")])

    def test_the_sidecars_are_listed_by_the_seat_label_alone(self):
        box = Msa2()
        self.look(box)
        ps = [argv for argv in box.ran if argv[:2] == ["docker", "ps"]]
        self.assertEqual(ps, [["docker", "ps", "--filter", "label=com.docker.compose.service=sidecar",
                               "--format", "{{.Names}}"]])

    def test_a_docker_that_ran_out_of_time_is_not_asked_again(self):
        box = Msa2(sidecars={"a-sidecar": (None, ""), "b-sidecar": (0, status()),
                             "c-sidecar": (0, status())})
        self.look(box)
        execs = [argv[2] for argv in box.ran if argv[:2] == ["docker", "exec"]]
        self.assertEqual(execs, ["a-sidecar"])
        self.assertEqual(sorted(self.saved()), ["a", "b", "c"])

    def test_a_host_agent_that_does_not_answer_is_unread(self):
        self.look(Msa2(host=(1, "")))
        self.assertEqual(self.pushed, [])
        self.assertEqual(list(self.saved()), ["host"])

    def test_resolvectl_that_cannot_run_is_held_not_red(self):
        self.look(Msa2(lookup=[None]))
        self.assertEqual(self.pushed, [])
        self.assertEqual(list(self.saved()), ["resolver"])

    def test_a_state_file_that_is_no_state_starts_clean(self):
        with open(self.state, "w", encoding="utf-8") as fh:
            fh.write("[1, 2")
        self.look(Msa2())
        self.assertEqual(self.pushed, [(True, "")])
        with open(self.state, "w", encoding="utf-8") as fh:
            json.dump({"gitlab": "yesterday", "hello": True}, fh)
        self.assertEqual(mrc.load_state(self.state), {})

    def test_a_client_that_just_started_and_does_not_answer_is_starting(self):
        box = Msa2(sidecars={"meshcanary-sidecar": (1, ""), "hello-sidecar": (0, status())},
                   started={"meshcanary-sidecar": "2026-11-30T19:09:30.029195837Z"})
        line = self.look(box)
        self.assertEqual(self.pushed, [(True, "")])
        self.assertEqual(self.saved(), {})
        self.assertIn("2 near de-fra, 0 not drawn yet, 1 starting", line)

    def test_one_that_started_three_minutes_ago_and_does_not_answer_is_unread(self):
        box = Msa2(sidecars={"meshcanary-sidecar": (1, "")},
                   started={"meshcanary-sidecar": "2026-11-30T19:07:00Z"})
        self.assertIn("hold meshcanary", self.look(box))
        self.assertEqual(self.pushed, [])
        self.assertEqual(self.saved(), {"meshcanary": NOW})

    def test_a_start_time_docker_cannot_give_leaves_it_unread(self):
        box = Msa2(sidecars={"meshcanary-sidecar": (1, "")}, inspect_rc=1)
        self.look(box)
        self.assertEqual(list(self.saved()), ["meshcanary"])

    def test_a_start_time_ahead_of_the_clock_excuses_nothing(self):
        box = Msa2(sidecars={"meshcanary-sidecar": (1, "")},
                   started={"meshcanary-sidecar": "2026-11-30T19:30:00Z"})
        self.look(box)
        self.assertEqual(list(self.saved()), ["meshcanary"])

    def test_the_start_times_are_read_once_after_the_statuses(self):
        box = Msa2()
        self.look(box)
        kinds = [argv[1] for argv in box.ran if argv[0] == "docker"]
        self.assertEqual(kinds, ["ps", "exec", "exec", "inspect"])
        self.assertEqual(box.ran[-1], ["docker", "inspect", "--format",
                                       "{{.Name}} {{.State.StartedAt}}",
                                       "gitlab-sidecar", "hello-sidecar"])

    def test_no_start_times_are_asked_of_a_docker_that_ran_out_of_time(self):
        box = Msa2(sidecars={"a-sidecar": (None, ""), "b-sidecar": (0, status())})
        self.look(box)
        self.assertNotIn("inspect", [argv[1] for argv in box.ran if argv[0] == "docker"])


class StartedAt(unittest.TestCase):
    def test_dockers_time_with_nanoseconds(self):
        self.assertAlmostEqual(mrc.started_at("2026-11-30T19:02:56.029195837Z"),
                               calendar.timegm((2026, 11, 30, 19, 2, 56, 0, 0, 0)) + 0.029195,
                               places=5)

    def test_a_time_with_no_fraction(self):
        self.assertEqual(mrc.started_at("2026-11-30T19:02:56Z"),
                         calendar.timegm((2026, 11, 30, 19, 2, 56, 0, 0, 0)))

    def test_text_that_is_no_such_time_is_none(self):
        for text in ("", "0001-01-01T00:00:00", "2026-11-30T19:02:56+01:00", "yesterday",
                     "2026-13-45T99:99:99Z"):
            self.assertIsNone(mrc.started_at(text), text)


class Main(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.token = os.path.join(self.tmp.name, "token")
        with open(self.token, "w", encoding="utf-8") as fh:
            fh.write("s3cret\n")

    def argv(self, *extra, near="de-fra", names=("cache.nixos.org",)):
        args = ["--box", "msa2", "--near", near, "--host-client", HOST_CLIENT,
                "--state", os.path.join(self.tmp.name, "state.json"), "--push-url", PUSH,
                "--token-file", self.token]
        for name in names:
            args += ["--probe-name", name]
        return args + list(extra)

    def refused(self, argv):
        with self.assertRaises(SystemExit) as ctx:
            mrc.main(argv)
        self.assertEqual(ctx.exception.code, 2)

    def test_a_near_that_is_no_city_is_refused(self):
        self.refused(self.argv(near="frankfurt"))

    def test_a_probe_that_answers_without_the_boxs_resolver_is_refused(self):
        for name in ("relay.netbird.io", "API.NETBIRD.IO.", "forge.manamesh.org", "msa2.netbird.cloud"):
            self.refused(self.argv(names=(name,)))

    def test_a_probe_is_required(self):
        self.refused(self.argv(names=()))

    def test_a_look_runs_on_the_arguments_it_is_given(self):
        seen = {}

        def fake_look(box, near, names, host_client, state, push_url, token):
            seen.update(box=box, near=near, names=names, token=token, host=host_client)
            return "mesh-relay: ok — stub"

        real, mrc.look = mrc.look, fake_look
        self.addCleanup(setattr, mrc, "look", real)
        self.assertEqual(mrc.main(self.argv(names=("cache.nixos.org", "github.com"))), 0)
        self.assertEqual(seen, {"box": "msa2", "near": "de-fra", "token": "s3cret",
                                "names": ["cache.nixos.org", "github.com"], "host": HOST_CLIENT})


if __name__ == "__main__":
    unittest.main()
