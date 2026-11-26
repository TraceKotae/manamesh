"""Unit tests for stop-pods — no systemd, no docker, no journal.

Run:  python3 -m unittest discover -s modules/stop-pods -v

Every pinned behaviour is a way this unit could be silently wrong at the one moment it
matters — while the estate is going down:

  * a keep-up unit swept into the stop list (the wall and the pager gone for the outage)
  * an ABSENT unit taking the whole one-transaction stop down with it (rc 5)
  * a declared-but-idle pod mis-read as absent, so the receipt undercounts what it looked at
  * a unit that never stopped reported as stopped, because nothing re-asserted per unit
  * a force-killed container reported as a hex id, unmatchable to any service
  * a service unit name spelled in the source, which is how two press runs were lost
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stop_pods as sp  # noqa: E402


def show_output(states, leash="3min"):
    """What `systemctl show -p Id -p ActiveState -p Result -p TimeoutStopUSec` prints.
    Properties deliberately NOT in the order the caller asked, because systemd's are not."""
    blocks = []
    for unit, (active, result) in states.items():
        blocks.append("ActiveState=%s\nResult=%s\nId=%s\nTimeoutStopUSec=%s\n"
                      % (active, result, unit, leash))
    return "\n".join(blocks)


class FakeSctl:
    """A systemctl whose `show` reads a live dict, so the sampler sees units move."""

    def __init__(self, states, absent=(), leash="3min"):
        self.states = states
        self.absent = set(absent)
        self.leash = leash
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        if args[0] == "cat":
            rc = 1 if args[1] in self.absent else 0
            return subprocess.CompletedProcess(args, rc, "", "")
        if args[0] == "show":
            units = [a for a in args[1:] if not a.startswith("-") and a not in sp.SHOW_PROPS]
            sub = {u: self.states.get(u, ("inactive", "success")) for u in units}
            return subprocess.CompletedProcess(args, 0, show_output(sub, self.leash), "")
        return subprocess.CompletedProcess(args, 0, "", "")


class FakeProc:
    """`systemctl stop` as a process: alive for `alive_polls` polls, then done."""

    def __init__(self, alive_polls, on_exit=None):
        self.n, self.limit, self.on_exit = 0, alive_polls, on_exit
        self.terminated = False

    def poll(self):
        self.n += 1
        if self.n > self.limit:
            if self.on_exit:
                self.on_exit()
                self.on_exit = None
            return 0
        return None

    def terminate(self):
        self.terminated = True


class TestParseShow(unittest.TestCase):
    def test_keyed_on_id_not_on_order(self):
        out = show_output({"a.service": ("active", "success"),
                           "b.service": ("inactive", "timeout")})
        got = sp.parse_show(out)
        self.assertEqual(set(got), {"a.service", "b.service"})
        self.assertEqual(got["b.service"]["Result"], "timeout")

    def test_final_block_without_trailing_blank_is_not_dropped(self):
        out = "Id=a.service\nActiveState=active\nResult=success"
        self.assertIn("a.service", sp.parse_show(out))

    def test_value_containing_equals_survives(self):
        out = "Id=a.service\nActiveState=active\nExecStart=/bin/sh -c a=b\n"
        self.assertEqual(sp.parse_show(out)["a.service"]["ExecStart"], "/bin/sh -c a=b")


class TestUsecToS(unittest.TestCase):
    """The survivor line compares elapsed against the unit's OWN leash — a wrong parse
    would either never print the offender signature or print it every time."""

    def test_humanised_forms(self):
        self.assertEqual(sp.usec_to_s("3min"), 180.0)
        self.assertEqual(sp.usec_to_s("1min 30s"), 90.0)
        self.assertEqual(sp.usec_to_s("2min 5s"), 125.0)
        self.assertEqual(sp.usec_to_s("500ms"), 0.5)

    def test_infinity_and_empty_are_unknown_not_zero(self):
        self.assertIsNone(sp.usec_to_s("infinity"))
        self.assertIsNone(sp.usec_to_s(""))
        self.assertIsNone(sp.usec_to_s(None))


class TestPresent(unittest.TestCase):
    def test_absent_unit_filtered_declared_but_idle_kept(self):
        f = FakeSctl({}, absent={"gone.service"})
        with mock.patch.object(sp, "_sctl", f):
            got = sp.present(["live.service", "gone.service", "idle.service"])
        # idle.service has a unit file and is simply inactive (ADR-0045's on-demand
        # pods) — `stop` on it is a rc-0 no-op, so it must NOT be filtered here.
        self.assertEqual(got, ["live.service", "idle.service"])


class TestRefusal(unittest.TestCase):
    def test_keep_up_in_stop_list_refuses_before_touching_anything(self):
        f = FakeSctl({})
        with mock.patch.object(sp, "_sctl", f), \
             mock.patch.object(sp.subprocess, "Popen") as popen:
            rc, d = sp.run(["a.service", "wall.service"], ["wall.service"],
                           "/nonexistent/p.json", 5, 0)
        self.assertEqual(rc, 2)
        self.assertIsNone(d)
        popen.assert_not_called()
        self.assertEqual(f.calls, [])  # not even a read

    def test_empty_list_is_green_not_an_error(self):
        """nas and kopia declare no pods. That is what lets manamesh-safe-stop be ONE
        shape on every host rather than a real one and a 'cheap variant'."""
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.json")
            with mock.patch.object(sp.subprocess, "Popen") as popen:
                rc, got = sp.run([], [], p, 5, 0)
            popen.assert_not_called()
            self.assertEqual(rc, 0)
            self.assertEqual(got["verdict"], "green")
            with open(p) as fh:
                self.assertEqual(json.load(fh)["total"], 0)


class TestRun(unittest.TestCase):
    def _run(self, states, units, keep_up=(), alive=2, on_exit=None,
             absent=(), leash="3min", wait=5):
        f = FakeSctl(states, absent=absent, leash=leash)
        proc = FakeProc(alive, on_exit)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.json")
            with mock.patch.object(sp, "_sctl", f), \
                 mock.patch.object(sp.subprocess, "Popen", return_value=proc), \
                 mock.patch.object(sp, "docker_names", return_value={}), \
                 mock.patch.object(sp, "forced_containers", return_value=[]):
                rc, got = sp.run(list(units), list(keep_up), p, wait, 0)
            with open(p) as fh:
                on_disk = json.load(fh)
        return rc, got, on_disk, f, proc

    def test_happy_path_every_unit_stopped(self):
        states = {"a.service": ("active", "success"), "b.service": ("active", "success"),
                  "wall.service": ("active", "success")}
        rc, got, disk, f, proc = self._run(
            states, ["a.service", "b.service"], keep_up=["wall.service"],
            on_exit=lambda: states.update(
                {"a.service": ("inactive", "success"),
                 "b.service": ("inactive", "success")}))
        self.assertEqual(rc, 0)
        self.assertEqual(got["verdict"], "green")
        self.assertEqual(got["stopped"], 2)
        self.assertEqual(got["survivors"], [])
        self.assertEqual(disk["schema"], sp.SCHEMA)
        self.assertTrue(disk["done"])
        for u in ("a.service", "b.service"):
            self.assertEqual(got["units"][u]["state"], "stopped")
            self.assertIsNotNone(got["units"][u]["elapsed"])

    def test_survivor_is_named_and_reds(self):
        """The failure this unit exists to make loud: one exit code from a single
        `systemctl stop` cannot say WHICH unit did not go."""
        states = {"a.service": ("active", "success"), "stuck.service": ("active", "success")}
        rc, got, disk, f, proc = self._run(
            states, ["a.service", "stuck.service"],
            on_exit=lambda: states.update({"a.service": ("inactive", "success")}))
        self.assertEqual(rc, 1)
        self.assertEqual(got["verdict"], "red")
        self.assertEqual(got["survivors"], ["stuck.service"])
        self.assertEqual(got["units"]["stuck.service"]["leash"], "3min")
        self.assertEqual(disk["survivors"], ["stuck.service"])

    def test_bounded_wait_reports_instead_of_hanging(self):
        """A stop that never returns must not ride into our own TimeoutStartSec: we stop
        WATCHING, name the survivor, and let systemd's jobs continue."""
        states = {"stuck.service": ("active", "success")}
        rc, got, disk, f, proc = self._run(
            states, ["stuck.service"], alive=10 ** 6, wait=0)
        self.assertEqual(rc, 1)
        self.assertTrue(proc.terminated)
        self.assertEqual(got["survivors"], ["stuck.service"])

    def test_failed_stop_is_its_own_bucket_not_a_survivor(self):
        states = {"a.service": ("active", "success")}
        rc, got, _, _, _ = self._run(
            states, ["a.service"],
            on_exit=lambda: states.update({"a.service": ("failed", "timeout")}))
        self.assertEqual(rc, 1)
        self.assertEqual(got["failed"], ["a.service"])
        self.assertEqual(got["survivors"], [])
        self.assertEqual(got["units"]["a.service"]["result"], "timeout")

    def test_already_down_units_are_not_counted_as_stopped_work(self):
        """msa2's on-demand game pods and the second Foundry world are declared, enabled
        and idle. Counting them as stopped would inflate every receipt by three."""
        states = {"a.service": ("active", "success"), "idle.service": ("inactive", "success")}
        rc, got, _, f, _ = self._run(
            states, ["a.service", "idle.service"],
            on_exit=lambda: states.update({"a.service": ("inactive", "success")}))
        self.assertEqual(rc, 0)
        self.assertEqual(got["total"], 1)
        self.assertEqual(got["already_down"], ["idle.service"])
        stopped = [a for a in f.calls if a[0] == "stop"]
        self.assertEqual(stopped, [])  # the transaction is a Popen, not an _sctl

    def test_absent_unit_is_excluded_from_the_transaction(self):
        states = {"a.service": ("active", "success")}
        rc, got, _, _, _ = self._run(
            states, ["a.service", "gone.service"], absent=["gone.service"],
            on_exit=lambda: states.update({"a.service": ("inactive", "success")}))
        self.assertEqual(got["absent"], ["gone.service"])
        self.assertEqual(got["total"], 1)
        self.assertEqual(rc, 0)

    def test_keep_up_down_at_the_end_reds_even_when_every_stop_was_clean(self):
        states = {"a.service": ("active", "success"), "wall.service": ("inactive", "success")}
        rc, got, _, _, _ = self._run(
            states, ["a.service"], keep_up=["wall.service"],
            on_exit=lambda: states.update({"a.service": ("inactive", "success")}))
        self.assertEqual(rc, 1)
        self.assertEqual(got["keep_up_down"], ["wall.service"])
        self.assertEqual(got["verdict"], "red")


class TestSchemaIsStableAcrossEveryPath(unittest.TestCase):
    """[[hub-press-optics]] renders this file. A key that appears only on the busy path is
    undefined on exactly the quiet runs nobody tests against — measured on msa2
    2026-09-05, where the two early returns wrote a short object."""

    KEYS = {"schema", "started", "updated", "total", "stopped", "absent", "already_down",
            "done", "verdict", "units", "survivors", "failed", "unread", "forced",
            "keep_up_down", "wall_s"}

    def _keys_for(self, units, states):
        f = FakeSctl(dict(states))
        proc = FakeProc(1, lambda: states.update(
            {u: ("inactive", "success") for u in states}) or
            f.states.update({u: ("inactive", "success") for u in f.states}))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.json")
            with mock.patch.object(sp, "_sctl", f), \
                 mock.patch.object(sp.subprocess, "Popen", return_value=proc), \
                 mock.patch.object(sp, "docker_names", return_value={}), \
                 mock.patch.object(sp, "forced_containers", return_value=[]):
                sp.run(list(units), [], p, 5, 0)
            with open(p) as fh:
                return set(json.load(fh))

    def test_nothing_declared(self):
        self.assertEqual(self._keys_for([], {}), self.KEYS)

    def test_everything_already_down(self):
        self.assertEqual(self._keys_for(["a.service"],
                                        {"a.service": ("inactive", "success")}), self.KEYS)

    def test_a_real_stop(self):
        self.assertEqual(self._keys_for(["a.service"],
                                        {"a.service": ("active", "success")}), self.KEYS)


class TestSystemctlOutputIsNotPiped(unittest.TestCase):
    """Nothing reads `systemctl stop` until it exits, so a `subprocess.PIPE` nobody drains
    blocks the writer once the kernel buffer fills — presenting as the estate refusing to
    stop, with nothing in the receipt able to name why. And its words must reach the log:
    on the give-up path they are the only place a refusal's reason exists."""

    def test_no_undrained_pipe_and_the_words_are_logged(self):
        states = {"a.service": ("active", "success")}
        f = FakeSctl(states)
        proc = FakeProc(1, lambda: states.update({"a.service": ("inactive", "success")}))
        seen = {}

        def fake_popen(argv, **kw):
            seen.update(kw)
            kw["stdout"].write("Failed to stop b.service: Unit b.service not loaded.\n")
            return proc

        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(sp, "_sctl", f), \
             mock.patch.object(sp.subprocess, "Popen", side_effect=fake_popen), \
             mock.patch.object(sp, "docker_names", return_value={}), \
             mock.patch.object(sp, "forced_containers", return_value=[]), \
             mock.patch.object(sp, "log") as logged:
            sp.run(["a.service"], [], os.path.join(d, "p.json"), 5, 0)

        self.assertIsNot(seen.get("stdout"), subprocess.PIPE)
        self.assertNotEqual(seen.get("stderr"), subprocess.PIPE)
        self.assertTrue(any("not loaded" in str(c) for c in logged.call_args_list),
                        "systemctl's own words never reached the log")


class TestUnreadIsNotSurvivor(unittest.TestCase):
    """A rollup keyed on "is there an answer?" cannot tell a failed SUBJECT from a failed
    CHECK, and the check fails far more often (buildpi's `all_ok`,
    [[pibuilder-rollup-verdicts]]). A unit whose state could not be READ has not been shown
    to survive — say so, in its own words."""

    def test_a_dead_read_yields_unread_not_survivor(self):
        f = FakeSctl({"a.service": ("active", "success")})
        real = f.__call__

        def flaky(*args):
            # `cat` and the PRE read work; every `show` after the stop starts dies.
            if args[0] == "show" and flaky.armed:
                return subprocess.CompletedProcess(args, 124, "", "systemctl timed out")
            return real(*args)
        flaky.armed = False

        proc = FakeProc(1, None)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.json")
            with mock.patch.object(sp, "_sctl", flaky), \
                 mock.patch.object(sp.subprocess, "Popen",
                                   side_effect=lambda a, **k: (setattr(flaky, "armed", True), proc)[1]), \
                 mock.patch.object(sp, "docker_names", return_value={}), \
                 mock.patch.object(sp, "forced_containers", return_value=[]):
                rc, got = sp.run(["a.service"], ["wall.service"], p, 5, 0)
        self.assertEqual(rc, 1)
        self.assertEqual(got["unread"], ["a.service"])
        self.assertEqual(got["survivors"], [])
        self.assertEqual(got["units"]["a.service"]["state"], "unread")
        # …and an unreadable keep-up pair is NOT reported as down.
        self.assertEqual(got["keep_up_down"], [])

    def test_a_timeout_is_a_failed_read_not_an_empty_one(self):
        with mock.patch.object(sp.subprocess, "run", side_effect=subprocess.TimeoutExpired("systemctl", 15)):
            self.assertEqual(sp._sctl("show", "a.service").returncode, 124)
        with mock.patch.object(sp, "_sctl",
                               return_value=subprocess.CompletedProcess([], 124, "", "")):
            self.assertIsNone(sp.unit_states(["a.service"]))


class TestForcedContainers(unittest.TestCase):
    LINE = ('Sep 05 21:50:02 msa2 dockerd[5649]: time="..." level=info '
            'msg="Container failed to exit within 10s of signal 15 - using the force" '
            'container=3bd20d604d4c005ec729d392b63c63384154a4d6c675d04354d36b3e9794f615 '
            'spanID=95333e36eda1e19a')

    def test_id_is_resolved_to_a_name_from_the_pre_stop_snapshot(self):
        """dockerd names the container only by id, and `compose down` has removed it by
        the time we read — so the name exists only in the snapshot taken beforehand."""
        cid = "3bd20d604d4c005ec729d392b63c63384154a4d6c675d04354d36b3e9794f615"
        with mock.patch.object(sp.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, self.LINE, "")):
            got = sp.forced_containers(1, {cid: "nextcloud-cron"})
        self.assertEqual(got[0]["container"], "nextcloud-cron")
        self.assertEqual(got[0]["grace"], "10s")
        self.assertEqual(got[0]["signal"], "15")

    def test_unknown_id_degrades_to_a_short_id_never_an_exception(self):
        with mock.patch.object(sp.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, self.LINE, "")):
            got = sp.forced_containers(1, {})
        self.assertEqual(got[0]["container"], "3bd20d604d4c")

    def test_journal_window_is_epoch_and_tz_pinned(self):
        """journalctl --since reads the BOX's timezone and msa2 runs CEST: a formatted
        stamp lands two hours early and returns an empty window that reads as 'nothing
        was forced'."""
        with mock.patch.object(sp.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, "", "")) as r:
            sp.forced_containers(1757100000, {})
        args, kwargs = r.call_args
        self.assertIn("@1757100000", args[0])
        self.assertEqual(kwargs["env"]["TZ"], "UTC")

    def test_a_container_s_log_quoting_docker_s_words_is_no_force_kill(self):
        """A container's log comes through docker.service too, under the container's id, as
        GitLab's did on 2026-11-01. Asked for docker's own lines, the journal gives only those;
        asked for the unit's, the receipt would list the quote, named by no container."""
        quote = ('Nov 01 18:36:00 msa2 8935b01fd93e[5746]: {"class":"ProcessCommitWorker",'
                 '"args":["a message saying using the force"]}')

        def journal(argv, **_kw):
            own = "-t" in argv and argv[argv.index("-t") + 1] == "dockerd"
            return subprocess.CompletedProcess(
                [], 0, self.LINE if own else self.LINE + "\n" + quote, "")
        with mock.patch.object(sp.subprocess, "run", side_effect=journal):
            got = sp.forced_containers(1, {})
        self.assertEqual([g["id"] for g in got], ["3bd20d604d4c"])


class TestEveryReadIsBoundedAndHonest(unittest.TestCase):
    """This runs while the box is going down. A subprocess with no timeout leaves systemd's
    TimeoutStartSec as the only backstop — which kills the receipt too — and a read that
    could not look must never be reported as a read that found nothing."""

    def test_an_unreadable_pre_state_targets_everything_instead_of_crashing(self):
        calls = {"n": 0}
        base = FakeSctl({"a.service": ("active", "success")})

        def flaky(*args):
            if args[0] == "show":
                calls["n"] += 1
                if calls["n"] == 1:            # the PRE read
                    return subprocess.CompletedProcess(args, 124, "", "timed out")
            return base(*args)

        proc = FakeProc(1, lambda: base.states.update({"a.service": ("inactive", "success")}))
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(sp, "_sctl", flaky), \
             mock.patch.object(sp.subprocess, "Popen", return_value=proc), \
             mock.patch.object(sp, "docker_names", return_value={}), \
             mock.patch.object(sp, "forced_containers", return_value=[]):
            rc, got = sp.run(["a.service"], [], os.path.join(d, "p.json"), 5, 0)
        self.assertEqual(rc, 0)
        self.assertEqual(got["already_down"], [])
        self.assertEqual(got["total"], 1)

    def test_docker_ps_timeout_costs_names_never_the_stop(self):
        with mock.patch.object(sp.shutil, "which", return_value="/bin/docker"), \
             mock.patch.object(sp.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("docker", 15)):
            self.assertEqual(sp.docker_names(), {})

    def test_an_unread_journal_says_unknown_not_zero(self):
        with mock.patch.object(sp.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("journalctl", 15)):
            got = sp.forced_containers(1, {})
        self.assertEqual(len(got), 1)
        self.assertIn("unread", got[0]["container"])

    def test_docker_ps_and_journal_reads_carry_a_timeout(self):
        for fn, patch_which in ((lambda: sp.docker_names(), True),
                                (lambda: sp.forced_containers(1, {}), False)):
            ctx = [mock.patch.object(sp.subprocess, "run",
                                     return_value=subprocess.CompletedProcess([], 0, "", ""))]
            if patch_which:
                ctx.append(mock.patch.object(sp.shutil, "which", return_value="/bin/docker"))
            with ctx[0] as r, (ctx[1] if len(ctx) > 1 else mock.patch.object(sp, "log")):
                fn()
                self.assertIn("timeout", r.call_args.kwargs,
                              "a subprocess on the shutdown path has no timeout")


class TestAHandRunCannotReportAGreenNoOp(unittest.TestCase):
    """The command is on $PATH and its unit list is not. Measured on msa2 2026-09-05:
    `manamesh-stop-pods` at a root prompt printed "nothing declared to stop on this host",
    exited 0, and left all 46 containers running. Read as "the estate is stopped", the
    next step is a nas reboot under a live hard NFS mount — the 2026-08-23 incident."""

    def test_an_unset_list_is_refused_not_reported_green(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("STOP_UNITS", "STOP_UNITS_OVERRIDE")}
        with mock.patch.dict(sp.os.environ, env, clear=True), mock.patch.object(sp, "log"):
            self.assertFalse(sp.configured())
            self.assertEqual(sp.main(), 2)

    def test_an_empty_list_stays_legitimate(self):
        """nas and kopia declare no pods; their green millisecond run is what lets
        manamesh-safe-stop be ONE shape on three boxes rather than two that drift."""
        with mock.patch.dict(sp.os.environ, {"STOP_UNITS": ""}), mock.patch.object(sp, "log"):
            self.assertTrue(sp.configured())

    def test_the_drill_seam_counts_as_configured(self):
        with mock.patch.dict(sp.os.environ, {"STOP_UNITS_OVERRIDE": "scratch.service"}):
            self.assertTrue(sp.configured())


class TestNoSpelledUnitNames(unittest.TestCase):
    def test_source_quotes_no_service_unit_name(self):
        """The press carried three literal `manamesh-pod-hub` / `-ntfy` spellings across
        a dialect move and red-lined two runs with the estate stopped. Both unit lists
        here are eval-baked; this makes re-introducing a literal a BUILD failure."""
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "stop_pods.py")) as fh:
            src = fh.read()
        code = "\n".join(l for l in src.splitlines()
                         if not l.lstrip().startswith("#"))
        for lit in ('"manamesh-pod-', "'manamesh-pod-", '"container@', "'container@"):
            self.assertNotIn(lit, code,
                             "a service unit name is spelled in stop_pods.py: %s" % lit)


if __name__ == "__main__":
    unittest.main()
