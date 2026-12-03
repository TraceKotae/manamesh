"""Unit tests for hoststats — no docker, no systemd, no NFS, no network.

Run:  python3 -m unittest discover -s hosts/msa2/hoststats -v

Pinned behaviours are the ones that would be silently wrong in production:
  * a frozen /tank hanging the collector instead of reporting alive=false
  * docker's human-formatted numbers ('182.35%', '6.1GiB / 62.7GiB') mis-parsed
  * a bad docker row killing the whole board instead of degrading it
  * a half-written latest.json visible to the hub's nginx
"""

import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hoststats as hs  # noqa: E402

PROC_STAT_A = "cpu  100 0 100 800 0 0 0 0 0 0\ncpu0 50 0 50 400 0 0 0 0 0 0\n"
PROC_STAT_B = "cpu  150 0 150 900 0 0 0 0 0 0\ncpu0 75 0 75 450 0 0 0 0 0 0\n"


class TestCpu(unittest.TestCase):
    def test_busy_total_from_aggregate_line_only(self):
        busy, total = hs.parse_proc_stat(PROC_STAT_A)
        self.assertEqual((busy, total), (200, 1000))

    def test_pct_over_window(self):
        a = hs.parse_proc_stat(PROC_STAT_A)
        b = hs.parse_proc_stat(PROC_STAT_B)
        # delta busy 100, delta total 200 -> 50%
        self.assertEqual(hs.cpu_pct(a, b), 50.0)

    def test_zero_window_is_zero_not_crash(self):
        a = hs.parse_proc_stat(PROC_STAT_A)
        self.assertEqual(hs.cpu_pct(a, a), 0.0)


class TestMem(unittest.TestCase):
    def test_meminfo_used_pct(self):
        m = hs.parse_meminfo("MemTotal: 1000 kB\nMemAvailable: 250 kB\n"
                             "SwapTotal: 100 kB\nSwapFree: 90 kB\n")
        self.assertEqual(m["used_pct"], 75.0)
        self.assertEqual(m["swap_free_kb"], 90)


class TestDockerParsers(unittest.TestCase):
    def test_pct_and_junk(self):
        self.assertEqual(hs.parse_pct("182.35%"), 182.35)
        self.assertEqual(hs.parse_pct("--"), 0.0)
        self.assertEqual(hs.parse_pct(None), 0.0)

    def test_mem_used_half_in_mb(self):
        self.assertEqual(hs.parse_mem_mb("6GiB / 62.71GiB"), 6144.0)
        self.assertEqual(hs.parse_mem_mb("512MiB / 8GiB"), 512.0)
        self.assertEqual(hs.parse_mem_mb("garbage"), 0.0)

    def test_health_classification(self):
        self.assertEqual(hs.container_health("Up 2 hours (healthy)"), "healthy")
        self.assertEqual(hs.container_health("Up 1 minute (unhealthy)"), "unhealthy")
        self.assertEqual(hs.container_health("Up 9 seconds (health: starting)"), "starting")
        self.assertEqual(hs.container_health("Up 3 days"), "running")


class TestContainers(unittest.TestCase):
    def test_top_sorted_by_cpu_and_joined_with_health(self):
        ps_rows = [json.dumps({"Names": n, "Status": s}) for n, s in
                   [("mc", "Up (healthy)"), ("idle", "Up"), ("busy", "Up (unhealthy)")]]
        stat_rows = [json.dumps({"Name": n, "CPUPerc": c, "MemUsage": "1GiB / 4GiB"})
                     for n, c in [("idle", "0.1%"), ("busy", "90%"), ("mc", "45%")]]

        def fake_run(cmd, timeout):
            out = "\n".join(ps_rows if cmd[1] == "ps" else stat_rows)
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

        degraded = []
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.collect_containers(degraded)
        self.assertEqual(degraded, [])
        self.assertEqual(got["total"], 3)
        self.assertEqual(got["unhealthy"], 1)
        self.assertEqual([t["name"] for t in got["top"]], ["busy", "mc", "idle"])
        self.assertEqual(got["top"][0]["health"], "unhealthy")

    def test_docker_down_degrades_not_raises(self):
        def fake_run(cmd, timeout):
            raise subprocess.TimeoutExpired(cmd, timeout)
        degraded = []
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.collect_containers(degraded)
        self.assertEqual(got["total"], None)
        self.assertTrue(any("docker ps" in d for d in degraded))

    def test_docker_binary_missing_degrades_not_raises(self):
        def fake_run(cmd, timeout):
            raise FileNotFoundError(2, "No such file or directory", "docker")
        degraded = []
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.collect_containers(degraded)
        self.assertEqual(got["total"], None)
        self.assertTrue(any("docker ps" in d for d in degraded))


class TestTank(unittest.TestCase):
    def test_frozen_mount_reports_dead_not_hang(self):
        def fake_run(cmd, timeout):
            raise subprocess.TimeoutExpired(cmd, timeout)
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.probe_tank()
        self.assertEqual(got, {"alive": False, "latency_ms": None})

    def test_healthy_mount_yields_usage_from_same_call(self):
        out = subprocess.CompletedProcess([], 0, stdout="1000 250 4096\n", stderr="")
        with mock.patch.object(hs, "_run", return_value=out):
            got = hs.probe_tank()
        self.assertTrue(got["alive"])
        self.assertEqual(got["total_b"], 1000 * 4096)
        self.assertEqual(got["used_pct"], 75.0)


def _unit_block(unit, state="inactive", sub="dead", result="success", began=None, ended=None,
                load="loaded"):
    """One unit as `systemctl show … --timestamp=unix` prints it — the property ORDER is
    systemd's, not the order asked for, and a stamp it never set prints as nothing (the
    blocks below are msa2's own, 2026-10-06, cut to the properties hoststats asks for)."""
    stamp = lambda v: "" if v is None else f"@{v}"  # noqa: E731
    return (f"Id={unit}\nLoadState={load}\nActiveState={state}\nSubState={sub}\n"
            f"InactiveExitTimestamp={stamp(began)}\nInactiveEnterTimestamp={stamp(ended)}\n"
            f"Result={result}\n")


class TestUnitRuns(unittest.TestCase):
    """What systemd says about each timer unit's LAST RUN ([[timers-kestra-finished-work]])."""
    T = 1791300000

    def _runs(self, *blocks):
        return hs.parse_unit_runs("\n".join(blocks))

    def test_a_run_that_ended_carries_its_end_its_exit_and_its_length(self):
        got = self._runs(_unit_block("speedtest.service", began=self.T - 100, ended=self.T - 34))
        self.assertEqual(got, {"speedtest.service": {
            "running": False, "ended": self.T - 34, "ok": True, "result": "success",
            "took_s": 66}})

    def test_a_run_that_failed_is_red_in_the_units_own_word(self):
        got = self._runs(_unit_block("estate-gc.service", state="failed", sub="failed",
                                     result="exit-code", began=self.T - 50, ended=self.T - 40))
        run = got["estate-gc.service"]
        self.assertFalse(run["ok"])
        self.assertEqual((run["result"], run["ended"], run["took_s"]),
                         ("exit-code", self.T - 40, 10))

    def test_a_run_in_flight_says_since_when_and_nothing_about_an_end(self):
        # A oneshot is `activating` for the whole of its run. Its InactiveEnter stamp is
        # still the PREVIOUS run's end, and must not become this row's `ended`: one row
        # per key, what is walking is not also ended.
        got = self._runs(_unit_block("fstrim.service", state="activating", sub="start",
                                     began=self.T - 90, ended=self.T - 604800))
        self.assertEqual(got, {"fstrim.service": {"running": True, "since": self.T - 90}})
        for state, sub in (("deactivating", "stop-post"), ("active", "running")):
            with self.subTest(state=state):
                run = self._runs(_unit_block("x.service", state=state, sub=sub,
                                             began=self.T - 5))["x.service"]
                self.assertEqual(run, {"running": True, "since": self.T - 5})

    def test_a_name_systemd_does_not_know_is_not_a_clean_run(self):
        # ⭐ The trap: `not-found` answers Result=success. msa2's own answer for a made-up
        # name, 2026-10-06.
        got = self._runs(_unit_block("no-such-unit-xyz.service", load="not-found"),
                         _unit_block("speedtest.service", began=self.T - 100, ended=self.T - 34))
        self.assertEqual(sorted(got), ["speedtest.service"])

    def test_a_skipped_attempt_is_not_a_run(self):
        # agenda-stats on msa2, turned away by its demand gate three seconds before the
        # read: fresh stamps, Result=exec-condition, no work. It ends nothing and has no
        # length; when it happened is kept, and only as a skip (collector_resting).
        got = self._runs(_unit_block("agenda-stats.service", result="exec-condition",
                                     began=self.T - 3, ended=self.T - 3))
        self.assertEqual(got, {"agenda-stats.service": {"running": False,
                                                        "skipped": self.T - 3}})

    def test_a_unit_that_has_not_run_since_boot_has_no_end(self):
        # nixcache-build on msa2: loaded, Result=success, and no stamp at all.
        got = self._runs(_unit_block("nixcache-build.service"))
        self.assertEqual(got, {"nixcache-build.service": {"running": False}})

    def test_a_unit_at_rest_that_stays_listed_is_neither_running_nor_ended(self):
        got = self._runs(_unit_block("kopia-connect.service", state="active", sub="exited",
                                     began=self.T - 900, ended=self.T - 86400))
        self.assertEqual(got, {"kopia-connect.service": {"running": False}})

    def test_one_call_asks_for_every_unit_once_and_never_for_itself(self):
        seen = []

        def fake_run(cmd, timeout):
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stderr="", stdout=_unit_block(
                "speedtest.service", began=self.T - 100, ended=self.T - 34))

        degraded = []
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.unit_runs(["speedtest.service", "hoststats.service", None,
                                "fstrim.service", "speedtest.service"], degraded)
        self.assertEqual(len(seen), 1, "one snapshot: running and ended are one record")
        cmd = seen[0]
        self.assertEqual(cmd[:2], ["systemctl", "show"])
        self.assertEqual([a for a in cmd if a.endswith(".service")],
                         ["fstrim.service", "speedtest.service"])
        # Without it the stamps are local-time prose and nothing parses.
        self.assertIn("--timestamp=unix", cmd)
        self.assertEqual(sorted(got), ["speedtest.service"])
        self.assertEqual(degraded, [])

    def test_a_read_that_could_not_look_is_unread_and_says_so(self):
        def timeout(cmd, timeout):
            raise subprocess.TimeoutExpired(cmd, timeout)

        def silent(cmd, timeout):
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="unknown option")

        for name, fake in (("timeout", timeout), ("nothing printed", silent)):
            with self.subTest(name):
                degraded = []
                with mock.patch.object(hs, "_run", side_effect=fake):
                    self.assertIsNone(hs.unit_runs(["speedtest.service"], degraded))
                self.assertEqual(degraded, ["timer run records unavailable"])

    def test_no_units_is_nothing_to_ask(self):
        with mock.patch.object(hs, "_run", side_effect=AssertionError("must not be called")):
            self.assertEqual(hs.unit_runs([None, "hoststats.service"], []), {})


class TestFleet(unittest.TestCase):
    # [[hub-fleet-convergence]] — the named relay of nas/kopia deploy positions.
    NAS = {"schema": "tank-hubstats/v1", "collected_at": "2026-08-12T16:00:00Z",
           "deploy": {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None},
           "pool": {"size_b": 1}}

    def test_names_keys_and_carries_producer_stamp(self):
        got = hs.fleet_block(self.NAS, None)
        self.assertEqual(got["nas"]["applied"], "a" * 40)
        self.assertEqual(got["nas"]["at"], "2026-08-12T16:00:00Z")
        self.assertTrue(got["nas"]["live"])
        self.assertNotIn("kopia", got)
        # Only the named keys travel — pool truth stays in nas_pool.
        self.assertNotIn("pool", got["nas"])

    def test_producer_without_deploy_block_stays_absent(self):
        # A pre-upgrade nas.json (no `deploy` key) must not ghost an empty entry.
        old = {k: v for k, v in self.NAS.items() if k != "deploy"}
        self.assertIsNone(hs.fleet_block(old, None))

    def test_kopia_sleep_cache_is_not_live(self):
        kopia = {"live": False, "collected_at": "2026-08-12T03:30:00Z",
                 "deploy": {"applied": "b" * 40, "staged": "c" * 40,
                            "staged_since": 1754980000, "quarantined": None}}
        got = hs.fleet_block(None, kopia)
        self.assertFalse(got["kopia"]["live"])
        self.assertEqual(got["kopia"]["staged"], "c" * 40)
        self.assertEqual(got["kopia"]["staged_since"], 1754980000)

    def test_no_producers_is_none_not_empty(self):
        self.assertIsNone(hs.fleet_block(None, None))


class TestTimers(unittest.TestCase):
    def test_usec_epochs_become_seconds_and_null_survives(self):
        text = json.dumps([
            {"next": 1785616800000000, "left": 1, "last": 1785616500395545,
             "passed": 1, "unit": "manamesh-deploy-pull.timer",
             "activates": "manamesh-deploy-pull.service"},
            {"next": None, "last": 0, "unit": "dead.timer", "activates": "dead.service"},
        ])
        got = hs.parse_timers(text, {})
        self.assertEqual(got[0], {"unit": "manamesh-deploy-pull.timer",
                                  "activates": "manamesh-deploy-pull.service",
                                  "next": 1785616800, "last": 1785616500,
                                  "running": False})
        self.assertEqual(got[1]["next"], None)
        self.assertEqual(got[1]["last"], None)

    T = 1791300000

    def _timers(self, *units):
        return json.dumps([{"next": (self.T + 3600) * 1_000_000, "unit": f"{u}.timer",
                            "activates": f"{u}.service"} for u in units])

    def test_a_row_claims_nothing_about_a_run_systemd_was_not_asked_about(self):
        # `running: False` would be a claim. A read that could not look ships null, and the
        # page draws no row from it — `degraded` carries the note (unit_runs).
        got = hs.parse_timers(self._timers("fstrim"), None, now=self.T)
        self.assertEqual(got[0], {"unit": "fstrim.timer", "activates": "fstrim.service",
                                  "next": self.T + 3600, "last": None, "running": None})

    def test_a_running_unit_lights_its_row_and_says_since_when(self):
        runs = {"kopia-backup-matrix.service": {"running": True, "since": self.T - 17},
                "nginx.service": {"running": True, "since": self.T - 99}}
        got = hs.parse_timers(self._timers("kopia-backup-matrix", "nix-gc"), runs, now=self.T)
        self.assertEqual((got[0]["running"], got[0]["since"]), (True, self.T - 17))
        # One row per key: what is walking is not also ended.
        self.assertFalse({"ended", "ok", "result", "took_s"} & set(got[0]))
        self.assertEqual(got[1]["running"], False)
        self.assertNotIn("since", got[1])

    def test_a_finished_run_rides_its_row_for_the_window_and_its_length_for_good(self):
        """`ended` and the verdict are finished work and leave the feed with the window
        every producer here keeps; `took_s` is what tells load from noise and stays."""
        def row(ago):
            runs = {"fstrim.service": {"running": False, "ended": self.T - ago, "ok": True,
                                       "result": "success", "took_s": 651}}
            return hs.parse_timers(self._timers("fstrim"), runs, now=self.T)[0]

        inside, outside = row(hs.FINISHED_KEEP_S - 30), row(hs.FINISHED_KEEP_S + 30)
        self.assertEqual((inside["ended"], inside["ok"], inside["result"], inside["took_s"]),
                         (self.T - hs.FINISHED_KEEP_S + 30, True, "success", 651))
        self.assertFalse({"ended", "ok", "result"} & set(outside))
        self.assertEqual(outside["took_s"], 651)
        self.assertIs(outside["running"], False)

    def test_a_failed_run_ships_red_with_the_units_own_word(self):
        runs = {"estate-gc.service": {"running": False, "ended": self.T - 40, "ok": False,
                                      "result": "exit-code", "took_s": 10}}
        got = hs.parse_timers(self._timers("estate-gc"), runs, now=self.T)[0]
        self.assertEqual((got["ok"], got["result"]), (False, "exit-code"))

    def test_a_skip_and_a_unit_that_never_ran_add_nothing_to_the_row(self):
        runs = {"agenda-stats.service": {"running": False, "skipped": self.T - 3}}
        got = hs.parse_timers(self._timers("agenda-stats", "gone"), runs, now=self.T)
        for row in got:
            self.assertEqual(set(row), {"unit", "activates", "next", "last", "running"})
            self.assertIs(row["running"], False)

    def test_the_inventory_and_the_records_are_two_calls_and_the_rows_join_them(self):
        """list_timers end to end, over systemd's own two outputs: what a timer row says
        about a run is what the unit's record said, and the collector's own unit is never
        asked about (the wall showed "vitals refresh" pulsing around the clock)."""
        listed = self._timers("speedtest", "fstrim", "hoststats")
        calls = []

        def fake_run(cmd, timeout):
            calls.append(cmd)
            if "list-timers" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=listed, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stderr="", stdout="\n".join((
                _unit_block("fstrim.service", state="activating", sub="start",
                            began=self.T - 90, ended=self.T - 604800),
                _unit_block("speedtest.service", began=self.T - 100, ended=self.T - 34))))

        degraded = []
        with mock.patch.object(hs, "_run", side_effect=fake_run), \
                mock.patch.object(hs.time, "time", return_value=self.T):
            got = {t["unit"]: t for t in hs.list_timers(degraded)}
        self.assertEqual(degraded, [])
        self.assertEqual(len(calls), 2)
        self.assertNotIn("hoststats.service", calls[1])
        self.assertEqual((got["speedtest.timer"]["ended"], got["speedtest.timer"]["ok"],
                          got["speedtest.timer"]["took_s"]), (self.T - 34, True, 66))
        self.assertEqual((got["fstrim.timer"]["running"], got["fstrim.timer"]["since"]),
                         (True, self.T - 90))
        self.assertIs(got["hoststats.timer"]["running"], False)

    def test_an_inventory_without_its_records_keeps_the_schedule_and_claims_no_run(self):
        listed = self._timers("speedtest")

        def fake_run(cmd, timeout):
            if "list-timers" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=listed, stderr="")
            raise subprocess.TimeoutExpired(cmd, timeout)

        degraded = []
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.list_timers(degraded)
        self.assertEqual(degraded, ["timer run records unavailable"])
        self.assertEqual((got[0]["next"], got[0]["running"]), (self.T + 3600, None))

    def test_no_inventory_is_no_rows_and_says_so(self):
        def fake_run(cmd, timeout):
            return subprocess.CompletedProcess(cmd, 0, stdout="not json", stderr="")

        degraded = []
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            self.assertEqual(hs.list_timers(degraded), [])
        self.assertEqual(degraded, ["timer inventory unavailable"])
        # …and the records beside the rows are unread, never "no unit ran".
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            self.assertEqual(hs.timer_records([]), ([], None))

    def test_the_records_come_back_beside_the_rows_with_the_skip_kept(self):
        """What the relays ask (collector_resting): the same one read of each unit's record
        the rows were joined from, a skip in it that the row does not carry."""
        listed = self._timers("kestra-stats")

        def fake_run(cmd, timeout):
            if "list-timers" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=listed, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stderr="", stdout=_unit_block(
                "kestra-stats.service", result="exec-condition",
                began=self.T - 20, ended=self.T - 20))

        with mock.patch.object(hs, "_run", side_effect=fake_run):
            rows, runs = hs.timer_records([])
        self.assertEqual(runs, {"kestra-stats.service": {"running": False,
                                                         "skipped": self.T - 20}})
        self.assertEqual(set(rows[0]), {"unit", "activates", "next", "last", "running"})


class TestKopiaBox(unittest.TestCase):
    def test_live_fetch_marks_live_and_writes_cache(self):
        payload = {"schema": "kopia-hubstats/v1", "root": {"used_b": 1, "avail_b": 9}}

        class FakeResp:
            def read(self):
                return json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with tempfile.TemporaryDirectory() as d:
            cache = os.path.join(d, "kopia-cache.json")
            with mock.patch.object(hs, "KOPIA_CACHE", cache), \
                 mock.patch.object(hs.urllib.request, "urlopen", return_value=FakeResp()):
                degraded = []
                got = hs.kopia_box(degraded)
            self.assertTrue(got["live"])
            self.assertEqual(got["root"]["used_b"], 1)
            self.assertEqual(degraded, [])
            self.assertEqual(json.load(open(cache))["data"], payload)

    def test_unreachable_falls_back_to_cache_marked_stale(self):
        with tempfile.TemporaryDirectory() as d:
            cache = os.path.join(d, "kopia-cache.json")
            json.dump({"fetched_at": "2026-08-01T03:44:00Z",
                       "data": {"root": {"used_b": 5, "avail_b": 5}}}, open(cache, "w"))
            with mock.patch.object(hs, "KOPIA_CACHE", cache), \
                 mock.patch.object(hs.urllib.request, "urlopen",
                                   side_effect=OSError("box asleep")):
                degraded = []
                got = hs.kopia_box(degraded)
            self.assertFalse(got["live"])
            self.assertEqual(got["fetched_at"], "2026-08-01T03:44:00Z")
            self.assertEqual(got["root"]["used_b"], 5)
            self.assertEqual(degraded, [])

    def test_unreachable_without_cache_degrades_not_raises(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(hs, "KOPIA_CACHE", os.path.join(d, "nope.json")), \
                 mock.patch.object(hs.urllib.request, "urlopen",
                                   side_effect=OSError("box asleep")):
                degraded = []
                got = hs.kopia_box(degraded)
            self.assertIsNone(got)
            self.assertTrue(any("kopia box" in x for x in degraded))


class TestPiHealth(unittest.TestCase):
    """The Pi booted-vs-current relay ([[pi-kernel-lag-visibility]]).

    The behaviour worth pinning is the one that separates this from four copies of
    kopia_box: a dark Pi is NOT degraded. wallpi is off by design, and a standing
    "unreachable" warning for a box behaving correctly is the false-alarm class the
    whole chain exists to avoid.
    """

    FACTS = {
        "schema": "pihealth/v1", "host": "wallpi", "collected_at": "2026-08-25T12:00:00Z",
        "rev": "b" * 40, "booted_rev": "a" * 40,
        "current_system": "/nix/store/aaa-nixos-system-wallpi-26.05.20260823.a3b9886",
        "booted_system": "/nix/store/bbb-nixos-system-wallpi-26.05.20260820.5880666",
        "current_version": "26.05.20260823.a3b9886", "booted_version": "26.05.20260820.5880666",
        "current_kernel": "linux-6.12.34", "booted_kernel": "linux-6.12.34",
        "reboot_pending": True, "kernel_pending": False,
        "booted_at": "2026-08-20T09:14:02Z",
    }

    def _resp(self, payload):
        class FakeResp:
            def read(self):
                return json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return FakeResp()

    def _run(self, d, answers, cache_seed=None):
        """answers: {host: payload} — hosts absent from it raise, i.e. are dark."""
        cache = os.path.join(d, "pihealth-cache.json")
        if cache_seed is not None:
            with open(cache, "w") as fh:
                json.dump(cache_seed, fh)
        urls = {h: f"http://pi/{h}" for h in ("wallpi", "watchpi", "forgepi", "buildpi")}

        def fake_urlopen(url, timeout=None):
            host = url.rsplit("/", 1)[1]
            if host not in answers:
                raise OSError("box dark")
            return self._resp(answers[host])

        with mock.patch.object(hs, "PIHEALTH_CACHE", cache), \
             mock.patch.object(hs, "PIHEALTH_URLS", urls), \
             mock.patch.object(hs.urllib.request, "urlopen", fake_urlopen):
            degraded = []
            return hs.pihealth(degraded), degraded, cache

    def test_live_fetch_names_its_keys_and_caches(self):
        with tempfile.TemporaryDirectory() as d:
            got, degraded, cache = self._run(d, {"wallpi": self.FACTS})
            self.assertEqual(list(got), ["wallpi"])
            w = got["wallpi"]
            self.assertTrue(w["live"])
            self.assertTrue(w["reboot_pending"])
            self.assertEqual(w["rev"], "b" * 40)
            self.assertEqual(w["at"], "2026-08-25T12:00:00Z")
            self.assertEqual(degraded, [])
            with open(cache) as fh:
                self.assertEqual(json.load(fh)["wallpi"]["data"], self.FACTS)

    def test_a_dark_box_holds_its_cached_facts_and_never_degrades(self):
        seed = {"wallpi": {"fetched_at": "2026-08-25T11:00:00Z", "data": self.FACTS}}
        with tempfile.TemporaryDirectory() as d:
            got, degraded, _ = self._run(d, {}, cache_seed=seed)
            self.assertFalse(got["wallpi"]["live"])
            self.assertEqual(got["wallpi"]["fetched_at"], "2026-08-25T11:00:00Z")
            self.assertTrue(got["wallpi"]["reboot_pending"])
            self.assertEqual(degraded, [], "a switched-off wallpi is not a fault")

    def test_a_box_that_never_answered_is_absent_not_degraded(self):
        with tempfile.TemporaryDirectory() as d:
            got, degraded, _ = self._run(d, {"wallpi": self.FACTS})
            self.assertNotIn("forgepi", got, "no cache, no answer, no ghost key")
            self.assertEqual(degraded, [])

    def test_nothing_speaking_is_none_not_empty(self):
        with tempfile.TemporaryDirectory() as d:
            got, degraded, _ = self._run(d, {})
            self.assertIsNone(got, "a key the wall could read from no producer at all")
            self.assertEqual(degraded, [])

    def test_a_payload_without_a_current_system_is_absent(self):
        with tempfile.TemporaryDirectory() as d:
            got, _, _ = self._run(d, {"wallpi": {"schema": "pihealth/v1", "host": "wallpi"}})
            self.assertIsNone(got, "a producer emitting nothing usable drops out here")

    def test_booted_age_days_is_derived_from_the_two_version_strings(self):
        with tempfile.TemporaryDirectory() as d:
            got, _, _ = self._run(d, {"wallpi": self.FACTS})
            self.assertEqual(got["wallpi"]["booted_age_days"], 3)

    def test_a_rollback_floors_at_zero_rather_than_going_negative(self):
        facts = dict(self.FACTS, current_version="26.05.20260820.5880666",
                     booted_version="26.05.20260823.a3b9886")
        with tempfile.TemporaryDirectory() as d:
            got, _, _ = self._run(d, {"wallpi": facts})
            self.assertEqual(got["wallpi"]["booted_age_days"], 0)

    def test_tryboot_facts_are_relayed_by_name_and_absent_when_the_box_has_none(self):
        # [[pi-tryboot-fallback]]: a box on the tryboot module says which system the
        # firmware default holds; a box without it emits nothing, and the relay names
        # the keys either way (a missing producer field is null here, never a ghost).
        facts = dict(self.FACTS, committed_system="/nix/store/bbb-nixos-system-wallpi-26.05.20260820.5880666",
                     commit_pending=False, booted_via_tryboot=True)
        with tempfile.TemporaryDirectory() as d:
            got, _, _ = self._run(d, {"wallpi": facts})
            self.assertEqual(got["wallpi"]["committed_system"], facts["committed_system"])
            self.assertIs(got["wallpi"]["commit_pending"], False)
            self.assertIs(got["wallpi"]["booted_via_tryboot"], True)
        with tempfile.TemporaryDirectory() as d:
            got, _, _ = self._run(d, {"wallpi": self.FACTS})
            for k in ("committed_system", "commit_pending", "booted_via_tryboot"):
                self.assertIn(k, got["wallpi"]); self.assertIsNone(got["wallpi"][k])

    def test_self_reboot_facts_are_relayed_by_name(self):
        # [[press-pi-round-reboot-stages]]: `self_reboot` (the box's promise) and
        # `tried_systems` (its one-try marker) ride THIS relay — the press's round 2 read
        # them until it retired ([[pi-consolidation]] #11) — and a box without the module
        # relays null, never a ghost.
        facts = dict(self.FACTS, self_reboot=True,
                     tried_systems=["/nix/store/bbb-nixos-system-wallpi-26.05.20260820.5880666"])
        with tempfile.TemporaryDirectory() as d:
            got, _, _ = self._run(d, {"wallpi": facts})
            self.assertIs(got["wallpi"]["self_reboot"], True)
            self.assertEqual(got["wallpi"]["tried_systems"], facts["tried_systems"])
        with tempfile.TemporaryDirectory() as d:
            got, _, _ = self._run(d, {"wallpi": self.FACTS})
            for k in ("self_reboot", "tried_systems"):
                self.assertIn(k, got["wallpi"]); self.assertIsNone(got["wallpi"][k])

    def test_version_date_is_found_by_shape_never_by_position(self):
        self.assertEqual(hs.version_date("26.05.20260820.5880666").strftime("%Y%m%d"),
                         "20260820")
        self.assertIsNone(hs.version_date("26.05"), "a tagged release carries no date")
        self.assertIsNone(hs.version_date(None))
        self.assertIsNone(hs.version_date("26.05.19990101.abc"), "not a 20xx date")

    def test_an_unparseable_version_leaves_the_age_unknown_not_zero(self):
        facts = dict(self.FACTS, booted_version="26.05")
        with tempfile.TemporaryDirectory() as d:
            got, _, _ = self._run(d, {"wallpi": facts})
            self.assertIsNone(got["wallpi"]["booted_age_days"],
                              "unknown must not render as 'aligned'")


class TestPressFeed(unittest.TestCase):
    """The relay of the rebuilt press's own entry ([[press-on-its-timer]]; ADR-0102's amendment
    of 2026-11-15): whole, as its parts wrote it. An entry that could not be read is None and a
    line in `degraded` — the wall's menu and tools/estate-sync.sh read a missing entry as
    "not read", and a relay that returned None in silence would make that look like a press
    this host does not have."""

    ENTRY = {"schema": "press-feed/v1", "written": "2026-11-15T13:14:00Z", "unread": None,
             "stands": {"prepared": {"run": "20261115T131327Z", "at": "2026-11-15T13:13:53Z"},
                        "staged": None, "live": None, "main": "open", "hold": None},
             "run": {"part": 1, "id": "20261115T131327Z", "started": "2026-11-15T13:13:27Z",
                     "ended": "2026-11-15T13:13:53Z", "outcome": "prepared", "why": []},
             "parts": [{"part": 1, "live": True, "why": None, "does": "builds", "acts_on": "main",
                        "last": {"at": "2026-11-15T13:13:53Z", "outcome": "prepared"}},
                       {"part": 2, "live": False, "why": "not built yet", "does": "stages",
                        "acts_on": None, "last": None}],
             "a_key_a_later_part_adds": {"walk": []}}

    def _relay(self, payload, age_s=0):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "feed.json")
            if payload is not None:
                with open(path, "w") as fh:
                    fh.write(payload if isinstance(payload, str) else json.dumps(payload))
                if age_s:
                    os.utime(path, (time.time() - age_s,) * 2)
            degraded = []
            with mock.patch.object(hs, "PRESS_FEED", path):
                return hs.press_feed(degraded), degraded

    def test_the_entry_rides_the_relay_whole(self):
        # Every key, the ones this relay has never heard of included: the parts write what
        # the wall shows, and a whitelist here would be a copy of their list.
        self.assertEqual(self._relay(self.ENTRY), (self.ENTRY, []))

    def test_an_entry_that_is_not_there_is_none_and_said(self):
        got, degraded = self._relay(None)
        self.assertIsNone(got)
        self.assertEqual(degraded, ["press entry not read (No such file or directory)"])

    def test_half_an_entry_is_none_and_said(self):
        self.assertEqual(self._relay('{"schema": "press-fe'), (None, ["press entry unparseable"]))

    def test_a_file_that_is_no_entry_is_none_and_said(self):
        for payload in ({"schema": "press-status/v1", "newest": None}, ["press-feed/v1"], "7"):
            with self.subTest(payload=payload):
                self.assertEqual(self._relay(payload),
                                 (None, ["press entry is not a press-feed/v1"]))

    def test_a_stale_entry_is_still_relayed_and_said(self):
        # Just inside the reporter's thirty minutes and a half: nothing to say.
        self.assertEqual(self._relay(self.ENTRY, age_s=hs.PRESS_FEED_STALE_S - 60), (self.ENTRY, []))
        got, degraded = self._relay(self.ENTRY, age_s=hs.PRESS_FEED_STALE_S + 60)
        self.assertEqual(got, self.ENTRY)
        self.assertEqual(degraded, ["press entry stale (its reporter dead?)"])

    def test_a_host_with_no_press_has_no_entry_and_nothing_to_say(self):
        degraded = []
        with mock.patch.object(hs, "PRESS_FEED", ""):
            self.assertIsNone(hs.press_feed(degraded))
        self.assertEqual(degraded, [])

    def test_the_entry_is_on_the_snapshot_as_press(self):
        """Drives the REAL snapshot(): the key the hub's page and estate-sync read."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "feed.json")
            with open(path, "w") as fh:
                json.dump(self.ENTRY, fh)
            with mock.patch.object(hs, "PRESS_FEED", path), \
                 mock.patch.object(hs, "OBSIDIANAI_DB", os.path.join(d, "none.db")):
                snap = hs.snapshot(os.path.join(d, "hoststats.json"))
            self.assertEqual(snap["press"], self.ENTRY)
            self.assertNotIn("press entry", " ".join(snap["degraded"]))
            # And one that could not be read is null on the feed with its reason beside it.
            os.remove(path)
            with mock.patch.object(hs, "PRESS_FEED", path), \
                 mock.patch.object(hs, "OBSIDIANAI_DB", os.path.join(d, "none.db")):
                snap = hs.snapshot(os.path.join(d, "hoststats.json"))
            self.assertIsNone(snap["press"])
            self.assertIn("press entry not read (No such file or directory)", snap["degraded"])


class TestKestraJobs(unittest.TestCase):
    """The relay of kestra-stats' lanes ([[timers-kestra-finished-work]]): records into
    `jobs`, the status page's mold — and no section of their own since hoststats/v8."""

    LIVE = {"id": "kestra/G519cQuQgGYZiLjKz9xSk", "host": "msa2",
            "label": "kestra · edgewalk-artifacts",
            "acts": [{"name": "run", "st": "on", "since": 1791316000}]}
    ENDED = {"id": "kestra/2za4bXP3FkeXaMDfbaOisC", "host": "msa2",
             "label": "kestra · exec-heartbeat", "acts": [{"name": "run", "st": "bad"}],
             "ended": 1791316930}

    def _write(self, d, payload, age_s=0):
        path = os.path.join(d, "latest.json")
        with open(path, "w") as fh:
            fh.write(payload if isinstance(payload, str) else json.dumps(payload))
        if age_s:
            t = os.stat(path).st_mtime - age_s
            os.utime(path, (t, t))
        return path

    def relay(self, path):
        degraded = []
        with mock.patch.object(hs, "KESTRA_STATS", path):
            return hs.kestra_jobs(degraded), degraded

    def test_fresh_lanes_pass_through_as_records(self):
        with tempfile.TemporaryDirectory() as d:
            got, degraded = self.relay(self._write(d, {
                "schema": "kestra-stats/v2", "jobs": [self.LIVE, self.ENDED], "degraded": []}))
        self.assertEqual(got, [self.LIVE, self.ENDED])
        self.assertEqual(degraded, [])

    def test_stale_file_degrades_and_drops_ghost_runs(self):
        """A dead collector must not keep a run walking on the wall after it ended."""
        with tempfile.TemporaryDirectory() as d:
            got, degraded = self.relay(self._write(d, {"jobs": [self.LIVE]}, age_s=700))
        self.assertEqual(got, [])
        self.assertEqual(degraded, ["kestra stats stale (collector dead?)"])

    def test_collector_degraded_notes_propagate(self):
        with tempfile.TemporaryDirectory() as d:
            got, degraded = self.relay(self._write(d, {"jobs": [], "degraded": ["curl exit 7"]}))
        self.assertEqual(got, [])
        self.assertEqual(degraded, ["kestra: curl exit 7"])

    def test_absent_is_silent_and_garbage_is_named(self):
        self.assertEqual(self.relay("/nonexistent/x.json"), ([], []))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.relay(self._write(d, "{half")),
                             ([], ["kestra stats unparseable"]))
            got, degraded = self.relay(self._write(d, {"jobs": [self.LIVE, "lane"]}))
        self.assertEqual(got, [self.LIVE])
        self.assertEqual(degraded, ["kestra stats: an entry that is not a record was dropped"])

    def test_the_file_the_older_collector_wrote_is_named_not_drawn(self):
        """kestra-stats/v1 shipped `running` and `next` and no `jobs`. The relay meets one
        such file — the tick between its own landing and the collector's first run — and
        says what it is rather than reading it as a quiet Kestra."""
        with tempfile.TemporaryDirectory() as d:
            got, degraded = self.relay(self._write(d, {
                "schema": "kestra-stats/v1", "running": [{"flow": "taskmesh-sync"}],
                "next": [{"flow": "gmail-sort", "at": 1785645180}], "degraded": []}))
        self.assertEqual(got, [])
        self.assertEqual(degraded, ["kestra stats: no jobs list"])

    def test_snapshot_appends_the_lanes_to_jobs_and_keeps_no_section(self):
        """Drives the REAL snapshot(): the lanes reach `jobs` beside the other producers,
        and `kestra_jobs` is not re-injected as an empty section the wall could read for
        ever from a producer that no longer writes it (the ci_stats github lesson)."""
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"jobs": [self.LIVE, self.ENDED], "degraded": []})
            with mock.patch.object(hs, "KESTRA_STATS", path), \
                 mock.patch.object(hs, "OBSIDIANAI_DB", os.path.join(d, "none.db")):
                snap = hs.snapshot(os.path.join(d, "hoststats.json"))
        self.assertIn(self.LIVE, snap["jobs"])
        self.assertIn(self.ENDED, snap["jobs"])
        self.assertNotIn("kestra_jobs", snap)
        self.assertEqual(snap["schema"], "hoststats/v11")
        # The old press's record left the feed with v10: the rebuilt press's entry is `press`.
        self.assertNotIn("update_press", snap)
        self.assertIn("press", snap)


class TestNasPool(unittest.TestCase):
    def test_frozen_mount_degrades_not_hangs(self):
        def fake_run(cmd, timeout):
            raise subprocess.TimeoutExpired(cmd, timeout)
        degraded = []
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.read_nas_pool(degraded)
        self.assertIsNone(got)
        self.assertTrue(any("frozen" in x for x in degraded))

    def test_valid_file_passes_through(self):
        out = subprocess.CompletedProcess([], 0, stdout=json.dumps(
            {"schema": "tank-hubstats/v1", "root": {"used_b": 3, "avail_b": 7}}), stderr="")
        degraded = []
        with mock.patch.object(hs, "_run", return_value=out):
            got = hs.read_nas_pool(degraded)
        self.assertEqual(got["root"]["used_b"], 3)
        self.assertEqual(degraded, [])


class TestCiStats(unittest.TestCase):
    """The relay half of the delivery card — same contract as the kestra one."""

    def _write(self, d, payload, age_s=0):
        path = os.path.join(d, "latest.json")
        json.dump(payload, open(path, "w"))
        if age_s:
            t = os.stat(path).st_mtime - age_s
            os.utime(path, (t, t))
        return path

    def test_fresh_file_relays_every_project(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"gitlab": [
                {"project": "manamesh", "running": []},
                {"project": "forge", "running": [], "unverified": 2}],
                "degraded": []})
            with mock.patch.object(hs, "CI_STATS", path):
                degraded = []
                got = hs.ci_stats(degraded)
            self.assertEqual([p["project"] for p in got["gitlab"]],
                             ["manamesh", "forge"])
            self.assertEqual(got["gitlab"][1]["unverified"], 2)
            self.assertEqual(degraded, [])

    def test_a_retired_section_is_not_re_injected_as_empty(self):
        """⭐ This relay NAMES its keys, so a section the collector stops emitting has to
        be dropped here too. `github` went that way at ci-stats/v2 (2026-08-09) — passing
        it through as `{}` would have left the wall a section to read forever from a
        producer that no longer exists."""
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"github": {"running": [{"name": "zombie"}]},
                                   "gitlab": [], "degraded": []})
            with mock.patch.object(hs, "CI_STATS", path):
                got = hs.ci_stats([])
            self.assertNotIn("github", got)

    def test_stale_file_drops_ghost_runs(self):
        """A dead collector must not leave a run pulsing on the wall forever."""
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"gitlab": [{"running": [{"iid": 1}]}]}, age_s=700)
            with mock.patch.object(hs, "CI_STATS", path):
                degraded = []
                got = hs.ci_stats(degraded)
            self.assertIsNone(got)
            self.assertTrue(any("stale" in x for x in degraded))

    def test_absent_file_is_silent(self):
        with mock.patch.object(hs, "CI_STATS", "/nonexistent/latest.json"):
            degraded = []
            self.assertIsNone(hs.ci_stats(degraded))
        self.assertEqual(degraded, [])

    def test_collector_notes_are_namespaced(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"github": {}, "gitlab": [],
                                   "degraded": ["github runs: HTTP 401"]})
            with mock.patch.object(hs, "CI_STATS", path):
                degraded = []
                hs.ci_stats(degraded)
            self.assertEqual(degraded, ["ci: github runs: HTTP 401"])



class TestStatuspageStats(unittest.TestCase):
    """The relay of a vendor's status-page lanes ([[netbird-status-on-wall]]) — the kestra
    contract, and records rather than a section."""

    LANE = {"id": "netbird-incident-01M2J1BVS7WZFECJCZ3HBKYPWB", "host": "netbird",
            "label": "Unavailability of Management service",
            "acts": [{"name": "investigating", "st": "on", "since": 1789459296},
                     {"name": "identified", "st": "wait"}, {"name": "monitoring", "st": "wait"},
                     {"name": "resolved", "st": "wait"}]}

    def _write(self, d, payload, age_s=0):
        path = os.path.join(d, "latest.json")
        with open(path, "w") as fh:
            fh.write(payload if isinstance(payload, str) else json.dumps(payload))
        if age_s:
            t = os.stat(path).st_mtime - age_s
            os.utime(path, (t, t))
        return path

    def relay(self, path):
        degraded = []
        with mock.patch.object(hs, "STATUSPAGE_STATS", path):
            return hs.statuspage_jobs(degraded), degraded

    def test_fresh_lanes_pass_through_as_records(self):
        with tempfile.TemporaryDirectory() as d:
            got, degraded = self.relay(self._write(d, {
                "schema": "statuspage-stats/v1", "jobs": [self.LANE],
                "degraded": ["netbird: an unreadable incident entry was skipped"]}))
        self.assertEqual(got, [self.LANE])
        self.assertEqual(degraded, ["statuspage: netbird: an unreadable incident entry was skipped"])

    def test_stale_file_drops_the_incident_and_says_why(self):
        """A dead collector must not keep an incident walking after it resolved."""
        with tempfile.TemporaryDirectory() as d:
            got, degraded = self.relay(self._write(d, {"jobs": [self.LANE]}, age_s=700))
        self.assertEqual(got, [])
        self.assertEqual(degraded, ["statuspage stats stale (collector dead?)"])

    def test_absent_is_silent_and_garbage_is_named(self):
        self.assertEqual(self.relay("/nonexistent/latest.json"), ([], []))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.relay(self._write(d, "{half")),
                             ([], ["statuspage stats unparseable"]))
            self.assertEqual(self.relay(self._write(d, {"jobs": {"a": 1}})),
                             ([], ["statuspage stats: no jobs list"]))
            self.assertEqual(self.relay(self._write(d, [self.LANE])),
                             ([], ["statuspage stats: no jobs list"]))
            got, degraded = self.relay(self._write(d, {"jobs": [self.LANE, "lane"]}))
        self.assertEqual(got, [self.LANE])
        self.assertEqual(degraded, ["statuspage stats: an entry that is not a record was dropped"])

    def test_snapshot_appends_the_lanes_to_jobs(self):
        """Drives the REAL snapshot(): the lanes reach `jobs` beside the other producers."""
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"jobs": [self.LANE], "degraded": []})
            with mock.patch.object(hs, "STATUSPAGE_STATS", path), \
                 mock.patch.object(hs, "OBSIDIANAI_DB", os.path.join(d, "none.db")):
                snap = hs.snapshot(os.path.join(d, "hoststats.json"))
        self.assertIn(self.LANE, snap["jobs"])


class TestBambuStats(unittest.TestCase):
    """The relay of the 3D printers' lanes ([[probepi-wall]]) — statuspage's terms exactly."""

    LANE = {"id": "bambu-a1-1792696400", "host": "A1", "label": "Benchy",
            "acts": [{"name": "print", "st": "on", "p": 0.42, "since": 1792696400}],
            "note": "ends 22:49"}

    def _write(self, d, payload, age_s=0):
        path = os.path.join(d, "latest.json")
        with open(path, "w") as fh:
            fh.write(json.dumps(payload))
        if age_s:
            t = os.stat(path).st_mtime - age_s
            os.utime(path, (t, t))
        return path

    def relay(self, path):
        degraded = []
        with mock.patch.object(hs, "BAMBU_STATS", path):
            return hs.bambu_jobs(degraded), degraded

    def test_fresh_lanes_pass_through_with_the_collectors_notes(self):
        with tempfile.TemporaryDirectory() as d:
            got, degraded = self.relay(self._write(d, {
                "schema": "bambu-stats/v1", "jobs": [self.LANE],
                "degraded": ["probepi's printer report unread (timeout)"]}))
        self.assertEqual(got, [self.LANE])
        self.assertEqual(degraded, ["bambu: probepi's printer report unread (timeout)"])

    def test_a_dead_collector_drops_the_print_and_says_why(self):
        with tempfile.TemporaryDirectory() as d:
            got, degraded = self.relay(self._write(d, {"jobs": [self.LANE]}, age_s=700))
        self.assertEqual((got, degraded), ([], ["bambu stats stale (collector dead?)"]))

    def test_absent_is_silent(self):
        self.assertEqual(self.relay("/nonexistent/latest.json"), ([], []))

    def test_snapshot_appends_the_lanes_to_jobs(self):
        """Drives the REAL snapshot(): the printers' lanes reach `jobs` beside the others."""
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"jobs": [self.LANE], "degraded": []})
            with mock.patch.object(hs, "BAMBU_STATS", path), \
                 mock.patch.object(hs, "OBSIDIANAI_DB", os.path.join(d, "none.db")):
                snap = hs.snapshot(os.path.join(d, "hoststats.json"))
        self.assertIn(self.LANE, snap["jobs"])


class TestIdleIsNotDead(unittest.TestCase):
    """A demand-gated collector's stale file: at rest, or dead
    ([[hoststats-idle-collectors-read-dead]]). After a dark spell the wall's first look named
    the kestra, CI, recording and status-page collectors dead until each had ticked once;
    systemd's own record of the unit tells the two apart."""

    T = 1796073900
    UNIT = "kestra-stats.service"

    def _timer(self, next_in):
        """The collector's timer row as parse_timers ships it; None is a timer that will not
        fire again (stopped, failed)."""
        return [{"unit": "kestra-stats.timer", "activates": self.UNIT, "last": self.T - 20,
                 "next": None if next_in is None else self.T + next_in, "running": False}]

    def _file(self, d, name, payload, age_s):
        path = os.path.join(d, f"{name}.json")
        with open(path, "w") as fh:
            json.dump(payload, fh)
        t = time.time() - age_s
        os.utime(path, (t, t))
        return path

    def test_the_verdict_is_systemds_own_record(self):
        T, unit = self.T, self.UNIT
        cases = [
            # what · the unit's block · seconds to its timer's next firing · at rest
            ("its demand gate turned the last start away",
             _unit_block(unit, result="exec-condition", began=T - 20, ended=T - 20), 35, True),
            ("its first start since boot is still to come", _unit_block(unit), 90, True),
            ("its run is under way, whatever the timer says",
             _unit_block(unit, state="activating", sub="start", began=T - 4, ended=T - 600),
             None, True),
            ("a skip, then its timer stopped",
             _unit_block(unit, result="exec-condition", began=T - 20, ended=T - 20), None, False),
            ("its run failed", _unit_block(unit, state="failed", sub="failed",
                                           result="exit-code", began=T - 30, ended=T - 29),
             26, False),
            ("its run ended well and the file is still old",
             _unit_block(unit, began=T - 30, ended=T - 29), 26, False),
            ("systemd does not know the unit", _unit_block(unit, load="not-found"), 55, False),
        ]
        for what, shown, next_in, want in cases:
            with self.subTest(what):
                got = hs.collector_resting(unit, self._timer(next_in), hs.parse_unit_runs(shown))
                self.assertIs(got, want)

    def test_records_that_could_not_be_read_claim_no_rest(self):
        self.assertIs(hs.collector_resting(self.UNIT, self._timer(35), None), False)
        skipped = hs.parse_unit_runs(_unit_block(self.UNIT, result="exec-condition",
                                                 began=self.T - 20, ended=self.T - 20))
        # …nor does a unit no timer starts: nothing will ask it again.
        self.assertIs(hs.collector_resting(self.UNIT, [], skipped), False)

    def test_every_gated_relay_drops_a_stale_file_and_names_it_unless_at_rest(self):
        relays = [  # the file it reads · the relay · a payload · its age · what it returns
            ("KESTRA_STATS", hs.kestra_jobs, {"jobs": [{"id": "k", "acts": []}]}, 700, []),
            ("STATUSPAGE_STATS", hs.statuspage_jobs, {"jobs": [{"id": "s", "acts": []}]}, 700, []),
            ("CI_STATS", hs.ci_stats, {"gitlab": [{"running": [{"iid": 1}]}]}, 700, None),
            ("RECORDING_STATS", hs.recording_stats, {"sessions": [{"id": "x"}]}, 700, None),
            ("NETLAT", hs.netlat, {"internet": {"rtt_ms": 20}}, 400, None),
        ]
        named = {"KESTRA_STATS": "kestra stats stale (collector dead?)",
                 "STATUSPAGE_STATS": "statuspage stats stale (collector dead?)",
                 "CI_STATS": "ci stats stale (collector dead?)",
                 "RECORDING_STATS": "recording stats stale (collector dead?)",
                 "NETLAT": "netlat stale (collector dead?)"}
        self.assertEqual(sorted(hs.COLLECTOR_UNITS),
                         ["ci", "kestra", "netlat", "recording", "statuspage"])
        with tempfile.TemporaryDirectory() as d:
            for const, relay, payload, age, dropped in relays:
                path = self._file(d, const, payload, age)
                for resting, want in ((False, [named[const]]), (True, [])):
                    with self.subTest(const, resting=resting), \
                            mock.patch.object(hs, const, path):
                        degraded = []
                        self.assertEqual(relay(degraded, resting), dropped)
                        self.assertEqual(degraded, want)

    def test_a_fresh_latency_passes_through_and_its_own_notes_ride_along(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._file(d, "netlat", {"internet": {"rtt_ms": 21}, "lan": {"rtt_ms": 1},
                                            "collected_at": "2026-11-30T21:00:00Z",
                                            "degraded": ["lan probe timeout"]}, 0)
            with mock.patch.object(hs, "NETLAT", path):
                degraded = []
                got = hs.netlat(degraded)
        self.assertEqual(got, {"internet": {"rtt_ms": 21}, "lan": {"rtt_ms": 1},
                               "collected_at": "2026-11-30T21:00:00Z"})
        self.assertEqual(degraded, ["net: lan probe timeout"])

    def test_snapshot_names_the_stopped_collector_and_not_the_resting_one(self):
        """Drives the REAL snapshot(), its records joined from systemd's own two outputs: after
        a dark spell kestra-stats' last start was a skip and its timer will ask again, while
        ci-stats' timer has stopped. Both files are old; one of them is named."""
        T = int(time.time())
        listed = json.dumps([
            {"unit": "kestra-stats.timer", "activates": "kestra-stats.service",
             "next": (T + 40) * 1_000_000, "last": (T - 15) * 1_000_000},
            {"unit": "ci-stats.timer", "activates": "ci-stats.service", "next": None,
             "last": (T - 900) * 1_000_000}])
        runs = hs.parse_unit_runs("\n".join((
            _unit_block("kestra-stats.service", result="exec-condition",
                        began=T - 15, ended=T - 15),
            _unit_block("ci-stats.service", began=T - 905, ended=T - 900))))
        records = (hs.parse_timers(listed, runs, now=T), runs)
        with tempfile.TemporaryDirectory() as d:
            kestra = self._file(d, "kestra", {"jobs": [{"id": "k", "acts": []}]}, 1800)
            ci = self._file(d, "ci", {"gitlab": []}, 900)
            with mock.patch.object(hs, "timer_records", return_value=records), \
                 mock.patch.object(hs, "KESTRA_STATS", kestra), \
                 mock.patch.object(hs, "CI_STATS", ci), \
                 mock.patch.object(hs, "OBSIDIANAI_DB", os.path.join(d, "none.db")):
                snap = hs.snapshot(os.path.join(d, "hoststats.json"))
        self.assertIn("ci stats stale (collector dead?)", snap["degraded"])
        self.assertNotIn("kestra stats stale (collector dead?)", snap["degraded"])
        self.assertIsNone(snap["ci"])
        self.assertEqual([t["unit"] for t in snap["timers"]],
                         ["kestra-stats.timer", "ci-stats.timer"])


class TestDeployState(unittest.TestCase):
    SHA = "0420837ee133d9911fdb77a00c5f0d2e492631c9"

    def test_converged_host_reports_only_applied(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "applied"), "w").write(self.SHA + "\n")
            with mock.patch.object(hs, "DEPLOY_STATE", d):
                got = hs.deploy_state()
        self.assertEqual(got, {"applied": self.SHA, "staged": None,
                               "staged_since": None, "quarantined": None})

    def test_full_sha_is_never_truncated(self):
        """Never hand-expand or shorten a sha in the data — a staged-watcher once
        looped forever on a guessed long form. Shortening is the PAGE's job."""
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "applied"), "w").write(self.SHA)
            with mock.patch.object(hs, "DEPLOY_STATE", d):
                self.assertEqual(hs.deploy_state()["applied"], self.SHA)

    def test_reboot_debt_carries_its_clock(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "staged"), "w").write(self.SHA)
            open(os.path.join(d, "staged_since"), "w").write("1785600000\n")
            with mock.patch.object(hs, "DEPLOY_STATE", d):
                got = hs.deploy_state()
        self.assertEqual(got["staged"], self.SHA)
        self.assertEqual(got["staged_since"], 1785600000)

    def test_garbage_clock_does_not_crash_the_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "staged_since"), "w").write("not-a-number")
            with mock.patch.object(hs, "DEPLOY_STATE", d):
                self.assertIsNone(hs.deploy_state()["staged_since"])

    def test_missing_state_dir_is_all_none(self):
        """A fresh host (or a hand-run before deploy-pull provisioned it)."""
        with mock.patch.object(hs, "DEPLOY_STATE", "/nonexistent/state"):
            self.assertEqual(set(hs.deploy_state().values()), {None})


class TestHeavyLane(unittest.TestCase):
    """v4's two-lane split: the ways it could quietly lie — a fresh carry that
    still runs the expensive probes, a refresh that never comes, a degraded
    note that flaps off the wall between refreshes, a clock step freezing the
    lane forever."""

    FRESH = {"heavy_at": None,  # filled per-test
             "disks": {"root": {"used_pct": 33.0}}, "tank": {"alive": True},
             "nas_pool": {"root": {"used_b": 1, "avail_b": 9}},
             "kopia_box": None, "backups": {"jobs": {"x": 1}},
             "heavy_degraded": ["kopia box unreachable, no cached stats"]}

    def _prev(self, age_s):
        from datetime import datetime, timedelta, timezone
        prev = dict(self.FRESH)
        at = datetime.now(timezone.utc) - timedelta(seconds=age_s)
        prev["heavy_at"] = at.isoformat(timespec="seconds").replace("+00:00", "Z")
        return prev

    def test_fresh_prev_carries_without_touching_probes(self):
        def boom(*a, **k):
            raise AssertionError("heavy probe ran during a carry")
        degraded = []
        with mock.patch.object(hs, "probe_tank", side_effect=boom), \
             mock.patch.object(hs, "kopia_box", side_effect=boom), \
             mock.patch.object(hs, "disk_usage", side_effect=boom):
            got = hs.heavy_lane(self._prev(age_s=10), degraded)
        self.assertEqual(got["disks"]["root"]["used_pct"], 33.0)
        # the refresh's notes must ride every carried tick, not flap off
        self.assertIn("kopia box unreachable, no cached stats", degraded)

    def test_expired_prev_refreshes(self):
        degraded = []
        with mock.patch.object(hs, "probe_tank", return_value={"alive": True}), \
             mock.patch.object(hs, "kopia_box", return_value=None), \
             mock.patch.object(hs, "read_nas_pool", return_value=None), \
             mock.patch.object(hs, "backup_stamps", return_value=None), \
             mock.patch.object(hs, "disk_usage", return_value={"used_pct": 44.0}):
            got = hs.heavy_lane(self._prev(age_s=120), degraded)
        self.assertEqual(got["disks"]["root"]["used_pct"], 44.0)
        self.assertTrue(got["heavy_at"])

    def test_no_prev_and_garbled_stamp_both_refresh(self):
        for prev in (None, {}, {"heavy_at": "not-a-time"}):
            self.assertTrue(hs.heavy_due(prev, 1_000_000.0), prev)

    def test_future_stamp_refreshes_not_freezes(self):
        # A clock stepping backwards must not leave a heavy_at that is forever
        # "fresh": age < 0 is due, same as age > TTL.
        prev = self._prev(age_s=-3600)
        self.assertTrue(hs.heavy_due(prev, __import__("time").time()))


class TestEmit(unittest.TestCase):
    def test_atomic_write_leaves_no_tmp(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "latest.json")
            hs.emit({"k": "v"}, path)
            self.assertEqual(json.load(open(path)), {"k": "v"})
            self.assertEqual(os.listdir(d), ["latest.json"])


if __name__ == "__main__":
    unittest.main()


# An obsidianai job row as the tests give it; `payload` is NOT NULL in the real table and only
# a create_room's is ever read, so it defaults to an empty object.
_OAI_JOB = ("INSERT INTO jobs (id, conversation_id, message_id, type, status, created_at, "
            "picked_up_at, vault_id, payload) VALUES (?,?,?,?,?,?,?,?,'{}')")


def _oai_db(case, tmp, rows, tts=None):
    """The assistant's queue as the pod builds it — obsidianai's OWN migrations
    ($OBSIDIANAI_MIGRATIONS_DIR, failing without them: this reader names columns that tree
    owns, `conversations.tts` among them since [[hub-oai-speak-stage]]) — holding one room,
    `c1`, which reads its answers aloud when `tts` is 1, and the rows given."""
    import sqlite3
    d = os.environ.get("OBSIDIANAI_MIGRATIONS_DIR", "")
    case.assertTrue(d and os.path.isdir(d),
                    "OBSIDIANAI_MIGRATIONS_DIR must point at app/obsidianai/src/db/migrations")
    path = os.path.join(tmp, "assistant.db")
    con = sqlite3.connect(path)
    for name in sorted(f for f in os.listdir(d) if f.endswith(".sql")):
        with open(os.path.join(d, name)) as fh:
            con.executescript(fh.read())
    con.execute("INSERT INTO conversations (id, created_at, updated_at, room_title, vault_id, "
                "tts) VALUES ('c1', '2026-08-12T09:00:00+00:00', '2026-08-12T09:00:00+00:00', "
                "'Recap D&D sessions', 'dnd', ?)", (tts,))
    for r in rows:
        con.execute(_OAI_JOB, r)
    con.commit()
    con.close()
    return path


def _rewrite_record():
    """obsidianai's OWN writer of the speech lane's rewrite record, handed in by the gate as
    $OBSIDIANAI_REWRITE_RECORD_PY ([[hub-oai-listening-stage]]): the `rewrite` station is read
    from what that module writes, so a change to its shape over there must red HERE. Absent, the
    suite FAILS rather than skipping (the $GPUQUEUE_PY rule)."""
    import importlib.util
    path = os.environ.get("OBSIDIANAI_REWRITE_RECORD_PY", "")
    if not path or not os.path.isfile(path):
        raise AssertionError("OBSIDIANAI_REWRITE_RECORD_PY must point at "
                             "app/obsidianai/src/worker/rewrite_record.py — the record's reader "
                             "is tested against its writer, not a copy of it")
    spec = importlib.util.spec_from_file_location("rewrite_record_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rewrites_beside(db_path):
    """A test's rewrite record, beside its queue — /data holds both on msa2."""
    return os.path.join(os.path.dirname(db_path), "speech-rewrites.json")


def _stamp_ago(seconds):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


class TestObsidianaiJobs(unittest.TestCase):
    """[[obsidianai-wall-card]]: the ways the bot rows could lie to the wall —
    a text reply drawn as a voice walk (or vice versa), recording jobs leaking
    in beside their story strip, a pending job miscounted into the wrong lane,
    an absent pod paging instead of staying silent.

    [[hub-oai-pipeline-split]] adds the ways ONE message could draw as two: a row
    identified by the job that happens to be open rather than by the message, a walk
    that loses a station at the handoff, and the gap between the first job
    completing and its reply row existing — held here, but only while the first
    job's own result says a reply is coming, and never past the bound."""

    def _db(self, tmp, rows, tts=None):
        return _oai_db(self, tmp, rows, tts)

    def _add(self, path, row):
        """One more job row, same columns as _db — the backend chaining a reply."""
        import sqlite3
        con = sqlite3.connect(path)
        con.execute(_OAI_JOB, row)
        con.commit()
        con.close()

    def _finish(self, path, jid, result, ago=1):
        """Complete a job `ago` seconds back with `result` — the two columns the
        handoff hold reads, and the two _db() deliberately leaves NULL."""
        import sqlite3
        from datetime import datetime, timedelta, timezone
        at = (datetime.now(timezone.utc) - timedelta(seconds=ago)).isoformat()
        con = sqlite3.connect(path)
        con.execute("UPDATE jobs SET status='done', completed_at=?, result=? "
                    "WHERE id=?", (at, json.dumps(result), jid))
        con.commit()
        con.close()
        return at

    def test_voice_chain_walks_two_stages_text_walks_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "done",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
                ("j2", "c1", "m1", "ask_claude", "processing",
                 "2026-08-12T10:00:30+00:00", "2026-08-12T10:00:31+00:00", "daily"),
                ("j3", "c2", "m9", "ask_claude", "processing",
                 "2026-08-12T10:01:00+00:00", "2026-08-12T10:01:01+00:00", "avernus"),
            ])
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            by = {j["key"]: j for j in out["jobs"]}
            voice = by["c1:m1"]
            self.assertEqual(voice["kind"], "voice")
            self.assertEqual([(a["name"], a["st"]) for a in voice["acts"]],
                             [("transcribe", "done"), ("reply", "on")])
            text = by["c2:m9"]
            self.assertEqual(text["kind"], "chat")
            self.assertEqual([(a["name"], a["st"]) for a in text["acts"]],
                             [("reply", "on")])
            self.assertEqual(text["vault"], "avernus")

    def _whisper_file(self, tmp, job, updated=None):
        path = os.path.join(tmp, "job.json")
        with open(path, "w") as fh:
            json.dump({"schema": "whisper-job/v1",
                       "updated": int(time.time()) if updated is None else updated,
                       "job": job, "last": None}, fh)
        return path

    def test_whisper_engine_block_is_relayed_and_a_card_refusal_is_a_note(self):
        """[[whisper-card-lane]]: the engine block rides along; a LATCHED card refusal
        (whisper on the CPU until its next start) is a degraded note — the loud half of
        ADR-0083 §3 — and an idle engine on the card is silent."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "job.json")
            engine = {"mode": "card", "hold_min": 30, "card_refused": None,
                      "child": {"device": "cuda", "alive": True, "idle_s": 12, "jobs": 3}}
            with open(path, "w") as fh:
                json.dump({"schema": "whisper-job/v1", "updated": int(time.time()),
                           "job": None, "last": None, "engine": engine}, fh)
            deg = []
            with mock.patch.object(hs, "WHISPER_STATE", path):
                w = hs.whisper_job(deg)
            self.assertEqual(w["engine"]["child"]["device"], "cuda")
            self.assertEqual(deg, [])
            engine["card_refused"] = {"reason": "load: KFD says the card is renderD129 this boot", "at": 1788900000}
            engine["child"] = {"device": "cpu", "alive": True, "idle_s": 0, "jobs": 1}
            with open(path, "w") as fh:
                json.dump({"schema": "whisper-job/v1", "updated": int(time.time()),
                           "job": None, "last": None, "engine": engine}, fh)
            deg = []
            with mock.patch.object(hs, "WHISPER_STATE", path):
                w = hs.whisper_job(deg)
            self.assertEqual(len(deg), 1)
            self.assertIn("card refused", deg[0])
            self.assertIn("renderD129", deg[0])
            self.assertEqual(w["engine"]["card_refused"]["at"], 1788900000)

    def test_whisper_job_fills_the_one_running_voice_transcribe(self):
        """[[whisper-progress-any-caller]]: audio.wav + exactly one transcribe on ->
        k/n in seconds on that act, and the job marked claimed."""
        with tempfile.TemporaryDirectory() as tmp:
            db = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
            ])
            wpath = self._whisper_file(tmp, {"file": "audio.wav", "processed_s": 10.5,
                                             "duration_s": 42.0, "started": 1})
            deg = []
            with mock.patch.object(hs, "OBSIDIANAI_DB", db), \
                 mock.patch.object(hs, "WHISPER_STATE", wpath):
                w = hs.whisper_job(deg)
                out = hs.obsidianai_jobs(deg, w)
            act = out["jobs"][0]["acts"][0]
            self.assertEqual((act["name"], act["st"], act["k"], act["n"]),
                             ("transcribe", "on", 10.5, 42.0))
            self.assertEqual(w["job"]["claimed_by"], "obsidianai")
            self.assertEqual(deg, [])

    def test_a_voice_note_whisper_holds_while_WAITING_for_the_card_waits(self):
        """[[gpu-work-on-the-wall]]: whisper has the message and waits its turn on the card. The
        act waits from the wait's own start with the depth, and the job is claimed — without
        the claim, the same job would ALSO draw as an unclaimed whisper lane."""
        with tempfile.TemporaryDirectory() as tmp:
            db = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
            ])
            wpath = self._whisper_file(tmp, {"file": "audio.wav", "processed_s": 0.0,
                                             "duration_s": None, "started": 1,
                                             "waiting_for_card": True, "card_queue_ahead": 1,
                                             "waiting_since": 1_789_000_000})
            deg = []
            with mock.patch.object(hs, "OBSIDIANAI_DB", db), \
                 mock.patch.object(hs, "WHISPER_STATE", wpath):
                w = hs.whisper_job(deg)
                out = hs.obsidianai_jobs(deg, w)
            act = out["jobs"][0]["acts"][0]
            self.assertEqual((act["name"], act["st"], act["since"], act["card_wait"]),
                             ("transcribe", "wait", 1_789_000_000, 1))
            self.assertNotIn("k", act, "a job that has not begun must not claim a fill")
            self.assertEqual(w["job"]["claimed_by"], "obsidianai")

    def test_after_whisper_returns_the_act_reads_full_during_cleanup(self):
        """Whisper done, handler still on its tail: `last` names this message's upload
        and finished inside the act's window -> k == n and post=cleanup; a `last`
        from BEFORE this act (an older message) fills nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            db = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
            ])
            from datetime import datetime, timezone
            since = int(datetime(2026, 8, 12, 10, 0, 1, tzinfo=timezone.utc).timestamp())
            path = os.path.join(tmp, "job.json")
            for fin, want in ((since + 40, True), (since - 5, False)):
                with open(path, "w") as fh:
                    json.dump({"schema": "whisper-job/v1", "updated": int(time.time()),
                               "job": None,
                               "last": {"file": "audio.wav", "duration_s": 106.5,
                                        "processed_s": 106.0, "finished": fin, "ok": True}},
                              fh)
                with mock.patch.object(hs, "OBSIDIANAI_DB", db), \
                     mock.patch.object(hs, "WHISPER_STATE", path):
                    w = hs.whisper_job([])
                    act = hs.obsidianai_jobs([], w)["jobs"][0]["acts"][0]
                if want:
                    self.assertEqual((act["k"], act["n"], act["post"]), (106.5, 106.5, "cleanup"))
                else:
                    self.assertNotIn("k", act)

    def test_whisper_job_not_a_voice_upload_or_ambiguous_is_not_claimed(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
            ])
            # A Craig track name: a recording session's job, never a voice message.
            wpath = self._whisper_file(tmp, {"file": "1-dan_0.flac", "processed_s": 5.0,
                                             "duration_s": 180.0})
            with mock.patch.object(hs, "OBSIDIANAI_DB", db), \
                 mock.patch.object(hs, "WHISPER_STATE", wpath):
                w = hs.whisper_job([])
                out = hs.obsidianai_jobs([], w)
            self.assertNotIn("k", out["jobs"][0]["acts"][0])
            self.assertIsNone(w["job"]["claimed_by"])
            # No duration yet (the moment before `info` arrives): no fraction — and the
            # job is CLAIMED all the same. whisper learns the length only once the model has
            # loaded, four seconds of a six-second voice note (measured 2026-09-30); a claim
            # that waited for it left most of a short note unclaimed, and the wall drew it a
            # second time as `whisper · audio.wav` ([[recording-finished-work]]).
            wpath = self._whisper_file(tmp, {"file": "audio.wav", "processed_s": 0.0,
                                             "duration_s": None})
            with mock.patch.object(hs, "OBSIDIANAI_DB", db), \
                 mock.patch.object(hs, "WHISPER_STATE", wpath):
                w = hs.whisper_job([])
                out = hs.obsidianai_jobs([], w)
            self.assertNotIn("k", out["jobs"][0]["acts"][0])
            self.assertEqual(out["jobs"][0]["acts"][0]["st"], "on")
            self.assertEqual(w["job"]["claimed_by"], "obsidianai")
        # ...but only while exactly one transcribe act is on: with none, an `audio.wav` is
        # somebody else's upload and stays unclaimed.
        with tempfile.TemporaryDirectory() as tmp:
            db = self._db(tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
            ])
            wpath = self._whisper_file(tmp, {"file": "audio.wav", "processed_s": 0.0,
                                             "duration_s": None})
            with mock.patch.object(hs, "OBSIDIANAI_DB", db), \
                 mock.patch.object(hs, "WHISPER_STATE", wpath):
                w = hs.whisper_job([])
                hs.obsidianai_jobs([], w)
            self.assertIsNone(w["job"]["claimed_by"])

    def test_recording_session_claims_its_track_and_leaves_others(self):
        """[[whisper-progress-any-caller]]: the session whose `cur.file` is whisper's
        file claims the job; a voice upload or a different file is left unclaimed."""
        recs = {"sessions": [{"session": "s", "acts": [
            {"name": "cook", "st": "done"},
            {"name": "transcribe", "st": "on", "cur": {"file": "1-dan_0.flac"}}]}]}
        w = {"job": {"file": "1-dan_0.flac", "claimed_by": None}, "last": None}
        hs.claim_by_recordings(w, recs)
        self.assertEqual(w["job"]["claimed_by"], "recordings")
        w = {"job": {"file": "audio.wav", "claimed_by": None}, "last": None}
        hs.claim_by_recordings(w, recs)
        self.assertIsNone(w["job"]["claimed_by"])
        hs.claim_by_recordings(None, recs)                       # idle: no-op
        hs.claim_by_recordings(w, None)                          # no relay: no-op

    def test_a_session_claims_every_track_it_holds_not_only_the_one_it_last_saw(self):
        """[[recording-finished-work]]: recording-stats renews `cur` on its 55 s tick, whisper
        moves to the next track whenever it likes and hoststats looks every five seconds —
        so a claim read from `cur` left each new track unclaimed for up to a tick, drawn a
        second time as `whisper · <file>`. The claim is the session's track list."""
        tracks = [{"name": "dan", "file": "1-dan_0.flac", "st": "done"},
                  {"name": "robin", "file": "2-robin_0.flac", "st": "on"},
                  {"name": "senor", "file": "3-senor_0.flac", "st": "wait"}]
        recs = {"sessions": [{"session": "s", "acts": [
            {"name": "transcribe", "st": "on", "cur": {"file": "2-robin_0.flac"},
             "tracks": tracks}]}]}
        w = {"job": {"file": "3-senor_0.flac", "claimed_by": None}, "last": None}
        hs.claim_by_recordings(w, recs)
        self.assertEqual(w["job"]["claimed_by"], "recordings")
        w = {"job": {"file": "4-stranger_0.flac", "claimed_by": None}, "last": None}
        hs.claim_by_recordings(w, recs)
        self.assertIsNone(w["job"]["claimed_by"])
        # a transcription that has ENDED claims no running job: its tracks are for
        # claim_last, and the same file running again is a new job
        recs["sessions"][0]["acts"][0].update(st="done", ended=1)
        w = {"job": {"file": "3-senor_0.flac", "claimed_by": None}, "last": None}
        hs.claim_by_recordings(w, recs)
        self.assertIsNone(w["job"]["claimed_by"])

    def test_snapshot_survives_a_whisper_job_beside_a_session(self):
        """The regression that shipped 2026-08-26: snapshot() must not die in cpu_pct
        when whisper has a job AND a recording session is on the feed (the inlined
        claim loop's `a` shadowed the CPU sample). Drives the REAL snapshot() with
        the two inputs faked at their file boundaries."""
        with tempfile.TemporaryDirectory() as tmp:
            wpath = self._whisper_file(tmp, {"file": "1-dan_0.flac", "processed_s": 3.0,
                                             "duration_s": 9.0, "started": 1})
            rpath = os.path.join(tmp, "recording-stats.json")
            with open(rpath, "w") as fh:
                json.dump({"schema": "recording-stats/v1", "degraded": [],
                           "sessions": [{"session": "s", "channel": "c", "repo": "r",
                                         "acts": [{"name": "transcribe", "st": "on",
                                                   "cur": {"file": "1-dan_0.flac"}}]}]},
                          fh)
            with mock.patch.object(hs, "WHISPER_STATE", wpath), \
                 mock.patch.object(hs, "RECORDING_STATS", rpath), \
                 mock.patch.object(hs, "OBSIDIANAI_DB", os.path.join(tmp, "none.db")):
                snap = hs.snapshot(os.path.join(tmp, "latest.json"))
            self.assertIsInstance(snap["cpu_pct"], float)
            self.assertEqual(snap["whisper"]["job"]["claimed_by"], "recordings")

    def test_whisper_job_absent_idle_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            deg = []
            with mock.patch.object(hs, "WHISPER_STATE", os.path.join(tmp, "none.json")):
                self.assertIsNone(hs.whisper_job(deg))          # not deployed: silent
            self.assertEqual(deg, [])
            wpath = self._whisper_file(tmp, None)
            with mock.patch.object(hs, "WHISPER_STATE", wpath):
                self.assertEqual(hs.whisper_job(deg), {"job": None, "last": None, "engine": None})
            wpath = self._whisper_file(tmp, {"file": "audio.wav", "processed_s": 1.0,
                                             "duration_s": 2.0},
                                       updated=int(time.time()) - hs.WHISPER_STALE_S - 1)
            with mock.patch.object(hs, "WHISPER_STATE", wpath):
                w = hs.whisper_job(deg)
            self.assertIsNone(w["job"])                         # stale: dropped
            self.assertTrue(any("stale" in n for n in deg))     # ...and said

    def test_running_transcribe_shows_reply_waiting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
            ])
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            self.assertEqual([(a["name"], a["st"]) for a in out["jobs"][0]["acts"]],
                             [("transcribe", "on"), ("reply", "wait")])

    def test_recording_jobs_excluded_and_lanes_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "recording_meeting", "pending",
                 "2026-08-12T10:00:00+00:00", None, "meetings"),
                ("j2", "c2", "m2", "ask_claude", "pending",
                 "2026-08-12T10:00:00+00:00", None, "daily"),
                ("j3", "c3", "m3", "transcribe", "pending",
                 "2026-08-12T10:00:00+00:00", None, "daily"),
            ])
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            self.assertEqual({j["key"] for j in out["jobs"]}, {"c2:m2", "c3:m3"})
            self.assertEqual(out["queue"], {"claude": 1, "transcribe": 1, "speech": 0})

    def test_create_room_voice_walks_two_wagons_and_room_title_labels(self):
        # The live 2026-08-12 sighting: a voice create_room drew ONE cell and the
        # label said nothing — the walk must be transcribe→reply while running,
        # the chained reply must join via the done create_room, and the row must
        # carry the ROOM's title, never an id.
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "create_room", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "dnd"),
            ])
            import sqlite3 as _sq
            con = _sq.connect(path)
            con.execute("UPDATE jobs SET payload='{\"audio_filename\": \"a.ogg\"}' "
                        "WHERE id='j1'")
            con.commit(); con.close()
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            row = out["jobs"][0]
            self.assertEqual([(a["name"], a["st"]) for a in row["acts"]],
                             [("transcribe", "on"), ("reply", "wait")])
            self.assertEqual(row["room"], "Recap D&D sessions")
            # ...and once done, its chained ask_claude reads as voice
            con = _sq.connect(path)
            con.execute("UPDATE jobs SET status='done' WHERE id='j1'")
            con.execute(_OAI_JOB, ("j2", "c1", "m1", "ask_claude", "processing",
                                   "2026-08-12T10:01:00+00:00", "2026-08-12T10:01:01+00:00",
                                   "dnd"))
            con.commit(); con.close()
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            row = out["jobs"][0]
            self.assertEqual(row["kind"], "voice")
            self.assertEqual([(a["name"], a["st"]) for a in row["acts"]],
                             [("transcribe", "done"), ("reply", "on")])

    def test_text_create_room_first_wagon_is_room_not_transcribe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "create_room", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "dnd"),
            ])
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            self.assertEqual(out["jobs"][0]["acts"][0]["name"], "room")

    def test_the_row_is_the_message_so_a_chain_is_ONE_pipeline(self):
        """[[hub-oai-pipeline-split]], the reported bug (Daniel 2026-08-24). A voice
        message is two chained db jobs, so a row keyed on the JOB despawned at the
        handoff and a second spawned beside it with transcribe already full. One
        message, one key, one lane that walks."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
            ])
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                before = hs.obsidianai_jobs([])["jobs"]
            self.assertEqual([j["key"] for j in before], ["c1:m1"])
            self.assertEqual([(a["name"], a["st"]) for a in before[0]["acts"]],
                             [("transcribe", "on"), ("reply", "wait")])
            # the handoff the backend performs: the transcribe completes, and its
            # completion writes the reply with the SAME conversation + message
            self._finish(path, "j1", {"transcription": "what did we decide"})
            self._add(path, ("j2", "c1", "m1", "ask_claude", "processing",
                             "2026-08-12T10:00:31+00:00",
                             "2026-08-12T10:00:32+00:00", "daily"))
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                after = hs.obsidianai_jobs([])["jobs"]
            self.assertEqual([j["key"] for j in after], ["c1:m1"])   # the SAME strip
            self.assertEqual([(a["name"], a["st"]) for a in after[0]["acts"]],
                             [("transcribe", "done"), ("reply", "on")])

    def test_the_handoff_gap_holds_the_row_instead_of_dropping_it(self):
        """Between the first job completing and the reply row existing the message
        has NO open job at all — 0.10-1.07 s measured live on msa2 2026-08-24 — so a
        tick landing in the gap drew nothing and split the strip anyway. Held under
        the message's own key, with the wait dated from the completion."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
            ])
            at = self._finish(path, "j1", {"transcription": "what did we decide"})
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            row = out["jobs"][0]
            self.assertEqual(row["key"], "c1:m1")
            self.assertEqual(row["kind"], "voice")
            self.assertEqual(row["lane"], "claude")
            self.assertEqual(row["room"], "Recap D&D sessions")
            self.assertEqual([(a["name"], a["st"]) for a in row["acts"]],
                             [("transcribe", "done"), ("reply", "wait")])
            from datetime import datetime as _dt
            self.assertEqual(row["acts"][1]["since"],
                             int(_dt.fromisoformat(at).timestamp()))
            # ...and nothing is QUEUED: the reply row does not exist yet
            self.assertEqual(out["queue"], {"claude": 0, "transcribe": 0, "speech": 0})

    def test_the_hold_is_bounded_and_a_chainless_first_link_is_never_held(self):
        """The hold's three exits. Past _OAI_HANDOFF_S the row drops rather than
        becoming a permanent ghost — a reply that was promised and never came is an end
        nobody recorded, so it draws nothing at all. A rejected note and an empty
        transcription chain NOTHING (src/api/router.py returns before create_job): a row
        promising a reply nobody will write is the wall lying, so neither is ever HELD.
        Since [[hoststats-finished-work]] those two are not nothing either — the message
        ENDED there, and TestObsidianaiFinished pins how that draws."""
        for ago, result, drawn in ((hs._OAI_HANDOFF_S + 5, {"transcription": "late"}, 0),
                                   (1, {"rejected": True}, 1),
                                   (1, {"transcription": ""}, 1)):
            with tempfile.TemporaryDirectory() as tmp:
                path = self._db(tmp, [
                    ("j1", "c1", "m1", "transcribe", "processing",
                     "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00",
                     "daily")])
                self._finish(path, "j1", result, ago=ago)
                with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                    out = hs.obsidianai_jobs([])
                self.assertEqual([j for j in out["jobs"] if "ended" not in j], [],
                                 f"held: ago={ago} result={result}")
                self.assertEqual(len(out["jobs"]), drawn, f"ago={ago} result={result}")

    def test_a_typed_new_keeps_its_room_station_through_the_reply(self):
        """The chained reply inherits the station its first link engraved, and the
        message's kind with it. Before this a text `!new` walked room -> reply and
        then SHRANK to a bare reply at the handoff, its note flipping room -> chat
        under the reader — the engraved-stations promise broken in place."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "create_room", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "dnd"),
            ])
            self._finish(path, "j1", {"title": "Planning", "sender": "@d:manamesh"})
            self._add(path, ("j2", "c1", "m1", "ask_claude", "processing",
                             "2026-08-12T10:00:05+00:00",
                             "2026-08-12T10:00:06+00:00", "dnd"))
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            row = out["jobs"][0]
            self.assertEqual(row["key"], "c1:m1")
            self.assertEqual(row["kind"], "room")
            self.assertEqual([(a["name"], a["st"]) for a in row["acts"]],
                             [("room", "done"), ("reply", "on")])

    def test_a_briefing_has_no_message_so_each_one_keys_on_its_job(self):
        """Digests and briefings carry no message_id and share one stable per-vault
        conversation, so the message key would collapse every one of them into a
        single strip. Each IS its own row, so each falls back to its job."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "cbrief", None, "briefing_assemble", "processing",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00",
                 "briefing"),
                ("j2", "cbrief", None, "email_digest", "pending",
                 "2026-08-12T10:00:02+00:00", None, "briefing"),
            ])
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            self.assertEqual([j["key"] for j in out["jobs"]], ["job:j1", "job:j2"])

    def test_a_strip_keeps_its_slot_when_the_walk_moves_to_the_next_job(self):
        """Rows are ordered by the MESSAGE's arrival, not by the open job's. The
        reply is created ~25 s after the voice note lands, so the job's own
        created_at slid the strip down past everything that arrived between."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "done",
                 "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00", "daily"),
                ("j2", "c2", "m2", "ask_claude", "processing",
                 "2026-08-12T10:00:10+00:00", "2026-08-12T10:00:11+00:00", "daily"),
                ("j3", "c1", "m1", "ask_claude", "processing",
                 "2026-08-12T10:00:25+00:00", "2026-08-12T10:00:26+00:00", "daily"),
            ])
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs([])
            self.assertEqual([j["key"] for j in out["jobs"]], ["c1:m1", "c2:m2"])

    def test_absent_db_is_silent_none(self):
        degraded = []
        with mock.patch.object(hs, "OBSIDIANAI_DB", "/nonexistent/assistant.db"):
            self.assertIsNone(hs.obsidianai_jobs(degraded))
        self.assertEqual(degraded, [])

    def test_fresh_gate_verdict_rides_along_stale_is_dropped(self):
        import time as _time
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "ask_claude", "pending",
                 "2026-08-12T10:00:00+00:00", None, "daily"),
            ])
            gate_path = os.path.join(tmp, "usage-gate.json")
            with open(gate_path, "w") as fh:
                json.dump({"gated": True, "tripped": ["five_hour"],
                           "resets_at": 1780000000, "override": False,
                           "fail_open": False, "u5h": 91.0, "u7d": 40.0,
                           "checked_at": int(_time.time())}, fh)
            with mock.patch.object(hs, "OBSIDIANAI_DB", path), \
                 mock.patch.object(hs, "OBSIDIANAI_GATE", gate_path):
                out = hs.obsidianai_jobs([])
            self.assertTrue(out["gate"]["gated"])
            self.assertEqual(out["gate"]["resets_at"], 1780000000)
            self.assertEqual(out["jobs"][0]["lane"], "claude")
            # stale verdict (idle-queue residue) must NOT read as a gate state
            with open(gate_path, "w") as fh:
                json.dump({"gated": True, "checked_at": int(_time.time()) - 3600}, fh)
            with mock.patch.object(hs, "OBSIDIANAI_DB", path), \
                 mock.patch.object(hs, "OBSIDIANAI_GATE", gate_path):
                out = hs.obsidianai_jobs([])
            self.assertNotIn("gate", out)

    # -- a room that reads its answers aloud ([[hub-oai-speak-stage]]) --------------

    T0, T1, T2, T3 = ("2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00",
                      "2026-08-12T10:00:30+00:00", "2026-08-12T10:01:10+00:00")

    def _walks(self, path, renders=None, degraded=None):
        with mock.patch.object(hs, "OBSIDIANAI_DB", path), \
                mock.patch.object(hs, "OBSIDIANAI_REWRITES", _rewrites_beside(path)):
            out = hs.obsidianai_jobs([] if degraded is None else degraded, None, renders)
        return out, {j["key"]: [(a["name"], a["st"]) for a in j["acts"]] for j in out["jobs"]}

    def test_a_room_reading_aloud_ends_every_walk_in_rewrite_and_speak_from_arrival(self):
        """Engraved from ARRIVAL — a voice note still transcribing, a text reply still queued —
        so a strip never grows a station mid-walk; a room that does not read aloud walks as it
        always did."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "processing", self.T0, self.T1, "daily"),
                ("j2", "c1", "m2", "ask_claude", "pending", self.T2, None, "daily"),
                ("j3", "c2", "m3", "ask_claude", "processing", self.T2, self.T3, "daily"),
            ], tts=1)
            _, walks = self._walks(path)
        self.assertEqual(walks, {
            "c1:m1": [("transcribe", "on"), ("reply", "wait"), ("rewrite", "wait"),
                      ("speak", "wait")],
            "c1:m2": [("reply", "wait"), ("rewrite", "wait"), ("speak", "wait")],
            "c2:m3": [("reply", "on")]})

    def test_the_speech_walks_on_as_its_messages_last_station(self):
        """What this closes: the speech job drew as a one-station strip of its own, named by
        its type, beside a message strip that had ended at `reply`. Carrying the message that
        started the chain (src/api/router.py), its two stations are that strip's last — in the
        speech lane, where no usage-gate note belongs — and its walk is handed out, by the name
        its render goes by at the portal, for the render to fill. Nothing on record here: the
        rewrite is drawn from the claim ([[hub-oai-listening-stage]], the record's own tests
        below)."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "done", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "ask_claude", "done", self.T2, self.T2, "daily"),
                ("j3", "c1", "m1", "speak_reply", "processing", self.T3, self.T3, "daily"),
            ], tts=1)
            renders = {}
            out, walks = self._walks(path, renders)
        self.assertEqual(walks, {"c1:m1": [("transcribe", "done"), ("reply", "done"),
                                           ("rewrite", "on"), ("speak", "wait")]})
        (row,) = out["jobs"]
        self.assertEqual((row["kind"], row["lane"], row["room"]),
                         ("voice", "speech", "Recap D&D sessions"))
        self.assertEqual(list(renders), ["speak_reply-j3"])
        from datetime import datetime as _dt
        claimed, walk = renders["speak_reply-j3"]
        self.assertEqual(claimed, int(_dt.fromisoformat(self.T3).timestamp()))
        self.assertIs(walk, row["acts"])

    def test_a_queued_speech_waits_in_its_own_lane_with_nothing_to_render_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "ask_claude", "done", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "speak_reply", "pending", self.T2, None, "daily"),
            ], tts=1)
            renders = {}
            out, walks = self._walks(path, renders)
        self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("rewrite", "wait"), ("speak", "wait")]})
        self.assertEqual(out["jobs"][0]["kind"], "chat")
        # it waits at `rewrite`, from when the router wrote it
        from datetime import datetime as _dt
        self.assertEqual(out["jobs"][0]["acts"][1]["since"], int(_dt.fromisoformat(self.T2).timestamp()))
        self.assertEqual(out["queue"], {"claude": 0, "transcribe": 0, "speech": 1})
        self.assertEqual(renders, {})

    def test_a_speech_job_with_no_chain_keeps_its_own_two_stations(self):
        """One written before speech jobs carried their message (they carried the answer's),
        or by any path with no chain behind it: no strip to join, so it draws alone — `rewrite`
        and `speak`, in the speech lane — and still fills from its render."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j9", "c1", "a7", "speak_reply", "processing", self.T0, self.T1, "daily"),
            ], tts=1)
            renders = {}
            out, walks = self._walks(path, renders)
        self.assertEqual(walks, {"c1:a7": [("rewrite", "on"), ("speak", "wait")]})
        self.assertEqual((out["jobs"][0]["kind"], out["jobs"][0]["lane"]), ("speech", "speech"))
        self.assertEqual(list(renders), ["speak_reply-j9"])

    def test_the_gap_between_the_answer_and_its_speech_is_held(self):
        """The backend marks the reply done, posts the text and only then writes the speech
        job: a tick in between draws the walk still going — reply done, `rewrite` waiting from
        the answer — never a finished strip that the next tick respawns beside itself."""
        from datetime import datetime as _dt
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "done", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "ask_claude", "processing", self.T2, self.T2, "daily"),
            ], tts=1)
            at = self._finish(path, "j2", {"response_text": "Here is the answer."})
            out, walks = self._walks(path)
        self.assertEqual(walks, {"c1:m1": [("transcribe", "done"), ("reply", "done"),
                                           ("rewrite", "wait"), ("speak", "wait")]})
        row = out["jobs"][0]
        self.assertEqual((row["kind"], row["lane"]), ("voice", "speech"))
        self.assertEqual(row["acts"][2]["since"], int(_dt.fromisoformat(at).timestamp()))
        self.assertEqual(out["queue"], {"claude": 0, "transcribe": 0, "speech": 0})

    def test_the_speech_hold_holds_only_what_the_router_will_write(self):
        """Its exits: an answer with no text queues no speech, a room that does not read aloud
        queues none, a speech job that exists IS the walk (a finished one has ended it), a
        result that is not JSON promises nothing, and nothing is held past the bound.

        Not held is not nothing since [[hoststats-finished-work]]: the message ENDED at its
        reply, so it rides the feed as a finished row — the `rewrite` and `speak` stations its
        room engraved left unlit, because no reading ran. Only a chain whose furthest link
        carries no end stamp draws nothing."""
        spoken = [("reply", "done"), ("rewrite", "wait"), ("speak", "wait")]
        cases = (("an empty answer", 1, {"response_text": ""}, 1, None, spoken),
                 ("no answer at all", 1, {"error": "boom"}, 1, None, spoken),
                 ("past the bound", hs._OAI_HANDOFF_S + 5, {"response_text": "late"}, 1, None,
                  spoken),
                 ("a room not reading aloud", 1, {"response_text": "hi"}, None, None,
                  [("reply", "done")]),
                 ("its speech already done", 1, {"response_text": "hi"}, 1, "done", None))
        for label, ago, result, tts, speech, ended in cases:
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path = self._db(tmp, [
                    ("j2", "c1", "m1", "ask_claude", "processing", self.T2, self.T2, "daily"),
                ], tts=tts)
                at = self._finish(path, "j2", result, ago=ago)
                if speech:
                    # The router writes a reply's reading after it closes the reply
                    # (src/api/router.py `complete_job`); only a held turn's first reading is
                    # older than its reply's end.
                    from datetime import datetime, timedelta
                    made = (datetime.fromisoformat(at) + timedelta(milliseconds=100)).isoformat()
                    self._add(path, ("j3", "c1", "m1", "speak_reply", speech, made, made,
                                     "daily"))
                out, walks = self._walks(path)
                self.assertEqual([j for j in out["jobs"] if "ended" not in j], [], "held")
                self.assertEqual(walks, {"c1:m1": ended} if ended else {})
        with tempfile.TemporaryDirectory() as tmp:
            import sqlite3
            path = self._db(tmp, [
                ("j2", "c1", "m1", "ask_claude", "processing", self.T2, self.T2, "daily"),
            ], tts=1)
            self._finish(path, "j2", {"response_text": "hi"})
            con = sqlite3.connect(path)
            con.execute("UPDATE jobs SET result = 'not json' WHERE id = 'j2'")
            con.commit()
            con.close()
            deg = []
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                out = hs.obsidianai_jobs(deg)
            self.assertEqual(([j for j in out["jobs"] if "ended" not in j], deg), ([], []))

    # -- a turn that answers twice ([[hub-oai-two-answers-one-turn]]) -------------------
    # A boxed room's run posts the answer it has while a command it left running holds it open,
    # and the rest at its end (ADR-0095 §7); in a room that reads aloud each gets a speech job.

    @staticmethod
    def _ago(seconds):
        from datetime import datetime, timedelta, timezone
        return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()

    def _turn(self, tmp, links):
        """A held turn's jobs in a room reading aloud: (id, type, status, created, picked,
        closed, result), each stamp in seconds ago and None where the job has none."""
        path = self._db(tmp, [(jid, "c1", "m1", jtype, "processing", self._ago(made),
                               None if picked is None else self._ago(picked), "daily")
                              for jid, jtype, _st, made, picked, _closed, _res in links], tts=1)
        for jid, _jtype, status, _made, picked, closed, result in links:
            if status == "pending":
                self._set_pending(path, jid)
            elif closed is not None:
                self._finish(path, jid, result, ago=closed)
        return path

    def _set_pending(self, path, jid):
        import sqlite3
        con = sqlite3.connect(path)
        con.execute("UPDATE jobs SET status = 'pending', picked_up_at = NULL WHERE id = ?", (jid,))
        con.commit()
        con.close()

    def test_a_turn_held_open_walks_as_one_row_beside_its_first_answers_reading(self):
        """What this closes: the run held open and its first answer's reading each made a row
        under the message's one key — on the live wall every row after them moved on every
        render. One row: the reply lit while the run is open, `speak` as its reading stands,
        each station the very act of its own job — the reading's is the one its render fills,
        and the reply never the one that render ticks done."""
        for label, reading, want in (
                ("its reading queued", "pending",
                 [("reply", "on"), ("rewrite", "wait"), ("speak", "wait")]),
                ("its reading running", "processing",
                 [("reply", "on"), ("rewrite", "on"), ("speak", "wait")])):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path = self._turn(tmp, [("j1", "ask_claude", "processing", 200, 199, None, None),
                                        ("j2", "speak_reply", reading, 60, 59, None, None)])
                renders = {}
                out, walks = self._walks(path, renders)
                self.assertEqual(walks, {"c1:m1": want})
                (row,) = out["jobs"]
                self.assertEqual((row["lane"], row["kind"]), ("claude", "chat"))
                import sqlite3
                from datetime import datetime as _dt
                con = sqlite3.connect(path)
                (picked,) = con.execute("SELECT picked_up_at FROM jobs WHERE id='j1'").fetchone()
                con.close()
                self.assertEqual(row["acts"][0]["since"], int(_dt.fromisoformat(picked).timestamp()),
                                 "the reply station is the reply job's own")
                if reading == "processing":
                    (entry,) = renders.values()
                    walk = entry[1]
                    # owner first: the reading's `speak` waits while its rewrite runs, level
                    # with the reply's engraved one, and the row must hold the reading's own
                    self.assertIs(walk[-1], row["acts"][-1], "the render fills the row's speak")
                    self.assertIs(walk[-2], row["acts"][-2], "the record is the row's rewrite")
                    self.assertIsNot(walk[0], row["acts"][0], "and never ticks its open reply")
                else:
                    self.assertEqual(renders, {})
                self.assertEqual(out["queue"]["speech"], 1 if reading == "pending" else 0)

    def test_both_readings_of_one_turn_walk_as_one_row(self):
        """The run has ended and its second reading queues behind its first: one row, `rewrite`
        and `speak` the reading that runs — the claimed job's, though both wait — in the speech
        lane."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._turn(tmp, [
                ("j1", "ask_claude", "done", 300, 299, 30, {"response_text": "the rest"}),
                ("j2", "speak_reply", "processing", 120, 119, None, None),
                ("j3", "speak_reply", "pending", 30, None, None, None)])
            renders = {}
            out, walks = self._walks(path, renders)
        self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("rewrite", "on"), ("speak", "wait")]})
        (row,) = out["jobs"]
        self.assertEqual(row["lane"], "speech")
        self.assertEqual(list(renders), ["speak_reply-j2"])
        self.assertIs(renders["speak_reply-j2"][1][-1], row["acts"][-1])
        self.assertEqual(out["queue"]["speech"], 1)

    def test_the_gap_after_a_held_turns_end_waits_for_its_second_reading(self):
        """The router closes the reply and only then writes its reading, and a held turn already
        has a reading — its first. In that gap the message still walks, the reply done and
        `speak` waiting from the reply's end: not a lap for a tick while its first reading's end
        is recent, and not nothing — a row leaving and entering again — once it is not. A turn
        whose end has nothing to read is not held: it ends, at the reply's own end."""
        for label, first_read, result, want_walking in (
                ("its first reading ended 100 s ago", 100, {"response_text": "the rest"}, True),
                ("its first reading ended 400 s ago", 400, {"response_text": "the rest"}, True),
                ("nothing left to read at its end", 100, {"response_text": ""}, False)):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path = self._turn(tmp, [
                    ("j1", "ask_claude", "done", 900, 899, 1, result),
                    ("j2", "speak_reply", "done", first_read + 60, first_read + 59, first_read,
                     {"audio_path": "/data/speech-replies/j2.opus", "read": "listening version"})])
                out, walks = self._walks(path)
                (row,) = out["jobs"]
                if want_walking:
                    self.assertNotIn("ended", row)
                    self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("rewrite", "wait"),
                                                       ("speak", "wait")]})
                else:
                    from datetime import datetime as _dt
                    import sqlite3
                    con = sqlite3.connect(path)
                    (closed,) = con.execute("SELECT completed_at FROM jobs WHERE id='j1'").fetchone()
                    con.close()
                    self.assertEqual(row["ended"], int(_dt.fromisoformat(closed).timestamp()))
                    self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("rewrite", "done"),
                                                       ("speak", "done")]})

    def _payload(self, path, jid, payload):
        import sqlite3
        con = sqlite3.connect(path)
        con.execute("UPDATE jobs SET payload = ? WHERE id = ?", (json.dumps(payload), jid))
        con.commit()
        con.close()

    def test_the_morning_briefing_walks_briefing_then_speak(self):
        """[[hub-briefing-speak-stage]]: the report and its reading, in ONE job. Engraved from
        arrival — a queued briefing already shows where it will end — and a running one hands
        its walk out under the render's name, which is the report's DATE from its own payload."""
        from datetime import datetime as _dt
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("b1", "cbrief", None, "briefing_assemble", "processing", self.T0, self.T1,
                 "briefing"),
                ("b2", "cbrief", None, "briefing_assemble", "pending", self.T2, None, "briefing"),
                ("b3", "cbrief", None, "briefing_assemble", "processing", self.T0, self.T1,
                 "briefing"),
            ])
            self._payload(path, "b1", {"date": "2026-09-16", "job_file": "x.json"})
            self._payload(path, "b2", {"date": "2026-09-17", "job_file": "y.json"})
            renders = {}
            out, walks = self._walks(path, renders)
        self.assertEqual(walks, {"job:b1": [("briefing", "on"), ("speak", "wait")],
                                 "job:b2": [("briefing", "wait"), ("speak", "wait")],
                                 "job:b3": [("briefing", "on"), ("speak", "wait")]})
        self.assertEqual({j["key"]: (j["kind"], j["lane"]) for j in out["jobs"]},
                         {k: ("briefing", "claude") for k in ("job:b1", "job:b2", "job:b3")})
        # only a RUNNING briefing whose payload names its date waits on a render
        self.assertEqual(list(renders), ["2026-09-16_morning-briefing"])
        claimed, walk = renders["2026-09-16_morning-briefing"]
        self.assertEqual(claimed, int(_dt.fromisoformat(self.T1).timestamp()))
        self.assertIs(walk, out["jobs"][[j["key"] for j in out["jobs"]].index("job:b1")]["acts"])

    def test_a_first_link_held_in_a_room_reading_aloud_keeps_its_speech_stations(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "create_room", "processing", self.T0, self.T1, "dnd"),
            ], tts=1)
            self._finish(path, "j1", {"title": "Planning", "sender": "@d:manamesh"})
            _, walks = self._walks(path)
        self.assertEqual(walks, {"c1:m1": [("room", "done"), ("reply", "wait"),
                                           ("rewrite", "wait"), ("speak", "wait")]})

    # -- the rewrite for listening, from the worker's own record ([[hub-oai-listening-stage]]) --

    NO_RECORD = ("obsidianai: a speech job has no rewrite on record — its rewrite station is "
                 "drawn from its claim")

    def _speaking(self, tmp, claimed_ago=20):
        """A posted answer and its reading, claimed `claimed_ago` seconds back: the queue's path
        and the claim's epoch."""
        from datetime import datetime as _dt
        claim = _stamp_ago(claimed_ago)
        path = self._db(tmp, [
            ("j1", "c1", "m1", "ask_claude", "done", self.T0, self.T1, "daily"),
            ("j2", "c1", "m1", "speak_reply", "processing", claim, claim, "daily")], tts=1)
        return path, _dt.fromisoformat(claim).timestamp()

    def _rewrite(self, out):
        return out["jobs"][0]["acts"][1], out["jobs"][0]["acts"][2]

    def test_a_rewrite_on_record_is_on_from_when_it_began(self):
        rr = _rewrite_record()
        with tempfile.TemporaryDirectory() as tmp:
            path, claim = self._speaking(tmp)
            rr.began("j2", path=_rewrites_beside(path), now=claim + 0.4)
            deg = []
            out, walks = self._walks(path, {}, deg)
        self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("rewrite", "on"), ("speak", "wait")]})
        self.assertEqual(self._rewrite(out)[0]["since"], int(claim + 0.4))
        self.assertEqual(deg, [])

    def test_a_rewrite_that_ended_is_ticked_and_speak_waits_from_its_end(self):
        rr = _rewrite_record()
        with tempfile.TemporaryDirectory() as tmp:
            path, claim = self._speaking(tmp)
            rr.began("j2", path=_rewrites_beside(path), now=claim + 0.4)
            rr.ended("j2", rr.LISTENING, path=_rewrites_beside(path), now=claim + 12.6)
            deg = []
            out, walks = self._walks(path, {}, deg)
        self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("rewrite", "done"), ("speak", "wait")]})
        rewrite, speak = self._rewrite(out)
        self.assertNotIn("warn", rewrite)
        self.assertEqual(speak["since"], int(claim + 12.6))
        self.assertEqual(deg, [])

    def test_an_answer_read_as_written_is_a_yellow_tick(self):
        """Daniel, 2026-12-01: *"it has happened. perhaps a yellow checkmark"* — four times in
        October the model refused the rewrite and the answer was read as written. The station is
        ticked, since the job went on, and carries `warn`: never red, since nothing failed."""
        rr = _rewrite_record()
        with tempfile.TemporaryDirectory() as tmp:
            path, claim = self._speaking(tmp)
            rr.began("j2", path=_rewrites_beside(path), now=claim + 0.4)
            rr.ended("j2", rr.AS_WRITTEN, path=_rewrites_beside(path), now=claim + 3)
            out, _ = self._walks(path, {})
        self.assertEqual(self._rewrite(out)[0],
                         {"name": "rewrite", "st": "done", "warn": "read as written"})

    def test_an_entry_from_before_the_claim_is_an_earlier_attempts(self):
        """A retried job begins its entry again; until it has, the entry left from the attempt
        before is not this one's, and the station is the claim's."""
        rr = _rewrite_record()
        with tempfile.TemporaryDirectory() as tmp:
            path, claim = self._speaking(tmp)
            rr.began("j2", path=_rewrites_beside(path), now=claim - 100)
            rr.ended("j2", rr.LISTENING, path=_rewrites_beside(path), now=claim - 88)
            out, walks = self._walks(path, {})
        self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("rewrite", "on"), ("speak", "wait")]})
        self.assertEqual(self._rewrite(out)[0]["since"], int(claim))

    def test_nothing_on_record_is_the_claim_and_said_once_it_is_late(self):
        """The handler writes its entry before the model turn, milliseconds after the claim: a
        claim with none is drawn from the claim — and once it is forty seconds old, `degraded`
        says the station is not the work's word (in seconds, never the constant's own value: a
        grace stretched past them would still pass a test that read it)."""
        for ago, said in ((5, []), (40, [self.NO_RECORD])):
            with self.subTest(ago=ago), tempfile.TemporaryDirectory() as tmp:
                path, claim = self._speaking(tmp, claimed_ago=ago)
                deg = []
                out, walks = self._walks(path, {}, deg)
                self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("rewrite", "on"),
                                                   ("speak", "wait")]})
                self.assertEqual(self._rewrite(out)[0]["since"], int(claim))
                self.assertEqual(deg, said)

    def test_a_record_it_cannot_read_is_said(self):
        """Absent is silent — nothing read aloud since the worker began writing it — and a
        record that cannot be read is named, never taken for none."""
        for label, body, said in (
                ("absent", None, []),
                ("not JSON", "{half", ["obsidianai rewrite record unreadable (JSONDecodeError)"]),
                ("no rewrites in it", "[]", ["obsidianai rewrite record unreadable (no rewrites)"])):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path, claim = self._speaking(tmp)
                if body is not None:
                    with open(_rewrites_beside(path), "w") as fh:
                        fh.write(body)
                deg = []
                out, _ = self._walks(path, {}, deg)
                self.assertEqual((self._rewrite(out)[0]["st"], deg), ("on", said))

    def test_the_record_is_read_only_when_a_claimed_speech_job_asks(self):
        """Read once a tick at most, and not at all while no reading is claimed — an unreadable
        record with nothing to draw from it is no note."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                ("j3", "c1", "m3", "speak_reply", "pending", self.T2, None, "daily")], tts=1)
            with open(_rewrites_beside(path), "w") as fh:
                fh.write("{half")
            deg = []
            self._walks(path, {}, deg)
        self.assertEqual(deg, [])
        with tempfile.TemporaryDirectory() as tmp:
            path, _ = self._speaking(tmp)
            self._add(path, ("j9", "c1", "m9", "speak_reply", "processing", self.T2, self.T2,
                             "daily"))
            with open(_rewrites_beside(path), "w") as fh:
                fh.write("{half")
            deg = []
            with mock.patch.object(hs, "_oai_rewrites", wraps=hs._oai_rewrites) as read:
                self._walks(path, {}, deg)
        self.assertEqual(read.call_count, 1)


class TestObsidianaiFinished(unittest.TestCase):
    """[[hoststats-finished-work]]: a message whose chain has ended stays on the feed with
    `ended`, so the wall holds its lane three minutes, green or red (ADR-0081's amendment).

    The ways that could lie: a message still walking shipped as finished (a link open, or a
    handoff in flight); a finished one under another key, or in another slot, so the lane
    respawns instead of completing in place; a failure drawn green; a verdict made up for an
    end nobody recorded; a row that never leaves the feed."""

    T0, T1, T2, T3 = ("2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00",
                      "2026-08-12T10:00:30+00:00", "2026-08-12T10:01:10+00:00")

    def _close(self, path, jid, status="done", result=None, ago=1, whole=False,
               connect=None):
        """Close a job `ago` seconds back, as the backend's complete_job / fail_job do;
        returns the epoch it wrote. `whole` writes the stamp on a whole second, which
        `isoformat()` prints with no fraction at all."""
        import sqlite3
        from datetime import datetime, timedelta, timezone
        at = datetime.now(timezone.utc) - timedelta(seconds=ago)
        if whole:
            at = at.replace(microsecond=0)
        con = (connect or sqlite3.connect)(path)
        con.execute("UPDATE jobs SET status = ?, completed_at = ?, result = ?, error = ? "
                    "WHERE id = ?",
                    (status, at.isoformat(), None if result is None else json.dumps(result),
                     "boom" if status == "failed" else None, jid))
        con.commit()
        con.close()
        return int(at.timestamp())

    def _set(self, path, jid, column, value):
        import sqlite3
        con = sqlite3.connect(path)
        con.execute(f"UPDATE jobs SET {column} = ? WHERE id = ?", (value, jid))
        con.commit()
        con.close()

    def _jobs(self, path, whisper=None, renders=None, degraded=None):
        with mock.patch.object(hs, "OBSIDIANAI_DB", path), \
                mock.patch.object(hs, "OBSIDIANAI_REWRITES", _rewrites_beside(path)):
            return hs.obsidianai_jobs([] if degraded is None else degraded, whisper, renders)

    @staticmethod
    def _walk(row):
        return [(a["name"], a["st"]) for a in row["acts"]]

    def test_a_reply_that_has_ended_keeps_its_row_under_the_same_key_with_when(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily")])
            (before,) = self._jobs(path)["jobs"]
            self.assertNotIn("ended", before)
            at = self._close(path, "j1", result={"response_text": "Here you go."}, ago=20)
            out = self._jobs(path)
        (row,) = out["jobs"]
        self.assertEqual(row["key"], before["key"])          # the SAME lane, completing in place
        self.assertEqual((row["ended"], row["kind"], row["room"], row["lane"]),
                         (at, "chat", "Recap D&D sessions", "claude"))
        self.assertEqual(self._walk(row), [("reply", "done")])
        self.assertEqual(out["queue"], {"claude": 0, "transcribe": 0, "speech": 0})

    def test_a_voice_message_ends_with_the_walk_its_first_link_engraved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "transcribe", "done", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "ask_claude", "processing", self.T2, self.T2, "daily")])
            at = self._close(path, "j2", result={"response_text": "hi"}, ago=10)
            (row,) = self._jobs(path)["jobs"]
        self.assertEqual((row["key"], row["kind"], row["ended"]), ("c1:m1", "voice", at))
        self.assertEqual(self._walk(row), [("transcribe", "done"), ("reply", "done")])

    def test_a_spoken_answer_ends_only_when_its_speech_does(self):
        """In a room that reads aloud the reply is not the end: the walk goes on to `speak`,
        and the message's end is the speech job's — at ITS stamp, not the reply's."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "speak_reply", "processing", self.T2, self.T2, "daily")],
                tts=1)
            self._close(path, "j1", result={"response_text": "hi"}, ago=40)
            # The router writes a reply's reading after it closes the reply (src/api/router.py
            # `complete_job`); only a held turn's first reading is older than its reply's end.
            from datetime import datetime, timedelta, timezone
            made = (datetime.now(timezone.utc) - timedelta(seconds=39)).isoformat()
            self._set(path, "j2", "created_at", made)
            self._set(path, "j2", "picked_up_at", made)
            (walking,) = self._jobs(path)["jobs"]
            self.assertNotIn("ended", walking)
            self.assertEqual(self._walk(walking), [("reply", "done"), ("rewrite", "on"),
                                                   ("speak", "wait")])
            at = self._close(path, "j2", result={"audio_path": "/data/x.opus",
                                                 "read": "listening version"}, ago=5)
            renders = {}
            (row,) = self._jobs(path, renders=renders)["jobs"]
        self.assertEqual((row["key"], row["ended"], row["lane"]), ("c1:m1", at, "speech"))
        self.assertEqual(self._walk(row), [("reply", "done"), ("rewrite", "done"), ("speak", "done")])
        self.assertEqual(renders, {}, "a finished walk waits on no render")

    def test_a_failed_job_reds_its_own_station_and_leaves_the_rest_as_engraved(self):
        cases = (
            # a reply that failed behind a voice note, in a room that reads aloud
            ([("j1", "c1", "m1", "transcribe", "done", self.T0, self.T1, "daily"),
              ("j2", "c1", "m1", "ask_claude", "processing", self.T2, self.T2, "daily")],
             "j2", 1, "voice",
             [("transcribe", "done"), ("reply", "bad"), ("rewrite", "wait"), ("speak", "wait")]),
            # the speech that failed behind a posted answer, nothing on record for its rewrite
            ([("j1", "c1", "m1", "ask_claude", "done", self.T0, self.T1, "daily"),
              ("j2", "c1", "m1", "speak_reply", "processing", self.T2, self.T2, "daily")],
             "j2", 1, "chat", [("reply", "done"), ("rewrite", "wait"), ("speak", "bad")]),
            # a first link that failed outright
            ([("j1", "c1", "m1", "transcribe", "processing", self.T0, self.T1, "daily")],
             "j1", None, "voice", [("transcribe", "bad"), ("reply", "wait")]),
            # a typed `!new` whose room job failed
            ([("j1", "c1", "m1", "create_room", "processing", self.T0, self.T1, "dnd")],
             "j1", None, "room", [("room", "bad"), ("reply", "wait")]),
        )
        for rows, failing, tts, kind, walk in cases:
            with self.subTest(walk=walk), tempfile.TemporaryDirectory() as tmp:
                path = _oai_db(self, tmp, rows, tts=tts)
                at = self._close(path, failing, status="failed", ago=3)
                (row,) = self._jobs(path)["jobs"]
                self.assertEqual((row["key"], row["kind"], row["ended"]), ("c1:m1", kind, at))
                self.assertEqual(self._walk(row), walk)

    def test_a_readings_lap_says_how_its_rewrite_went(self):
        """[[hub-oai-listening-stage]]: a done reading's result is the receipt — the listening
        version ticked, an answer read as written yellow, nothing to say both passed over (the
        router posts nothing), and a result that says none of it leaves `rewrite` unread."""
        for label, result, want in (
                ("the listening version", {"read": "listening version"},
                 [("rewrite", "done", None), ("speak", "done", None)]),
                ("read as written", {"read": "as written", "listening_error": "refused"},
                 [("rewrite", "done", "read as written"), ("speak", "done", None)]),
                ("nothing to say", {"skipped": "no speakable text"},
                 [("rewrite", "skip", None), ("speak", "skip", None)]),
                ("a result that says neither", {"audio_path": "/data/x.opus"},
                 [("rewrite", "wait", None), ("speak", "done", None)])):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path = _oai_db(self, tmp, [
                    ("j1", "c1", "m1", "ask_claude", "done", self.T0, self.T1, "daily"),
                    ("j2", "c1", "m1", "speak_reply", "processing", self.T2, self.T2, "daily")],
                    tts=1)
                at = self._close(path, "j2", result=result, ago=5)
                (row,) = self._jobs(path)["jobs"]
                self.assertEqual(row["ended"], at)
                self.assertEqual([(a["name"], a["st"], a.get("warn")) for a in row["acts"]],
                                 [("reply", "done", None), *want])

    def test_a_failed_reading_is_red_where_its_record_says_it_stopped(self):
        """Failed, a reading has no result, and its record says how far it got. All three speech
        jobs that failed on msa2 failed at the portal with their rewrite done: ticked — yellow
        when it was read as written — and red at `speak`. A rewrite that began and never ended is
        where it stopped; nothing on record for this attempt — none, or an earlier attempt's —
        leaves `rewrite` unlit and the failure `speak`'s."""
        rr = _rewrite_record()
        for label, writes, want in (
                ("its rewrite ended", ((0.4, None), (12.6, "listening version")),
                 [("rewrite", "done", None), ("speak", "bad", None)]),
                ("read as written, then the portal", ((0.4, None), (3, "as written")),
                 [("rewrite", "done", "read as written"), ("speak", "bad", None)]),
                ("its rewrite never ended", ((0.4, None),),
                 [("rewrite", "bad", None), ("speak", "wait", None)]),
                ("nothing on record", (),
                 [("rewrite", "wait", None), ("speak", "bad", None)]),
                ("an earlier attempt's", ((-100, None), (-88, "listening version")),
                 [("rewrite", "wait", None), ("speak", "bad", None)])):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                from datetime import datetime as _dt
                claim = _stamp_ago(60)
                path = _oai_db(self, tmp, [
                    ("j1", "c1", "m1", "ask_claude", "done", self.T0, self.T1, "daily"),
                    ("j2", "c1", "m1", "speak_reply", "processing", claim, claim, "daily")],
                    tts=1)
                at = _dt.fromisoformat(claim).timestamp()
                for after, read in writes:
                    if read is None:
                        rr.began("j2", path=_rewrites_beside(path), now=at + after)
                    else:
                        rr.ended("j2", read, path=_rewrites_beside(path), now=at + after)
                self._close(path, "j2", status="failed", ago=3)
                deg = []
                (row,) = self._jobs(path, degraded=deg)["jobs"]
                self.assertIn("ended", row)
                self.assertEqual([(a["name"], a["st"], a.get("warn")) for a in row["acts"]],
                                 [("reply", "done", None), *want])
                self.assertEqual(deg, [])

    def test_a_held_turn_ends_at_its_reply_after_its_first_reading_ended(self):
        """[[hub-oai-two-answers-one-turn]]: a turn that answered while its run was held open
        (ADR-0095 §7) has a reading that ended before its reply did, so its end — and its verdict
        — is the reply's, `speak` keeping what that reading did. What this closes: a run ended at
        its backstop an hour after its first answer was read drew nothing, never red; and one
        that ended inside five minutes of that reading drew its end at the reading's."""
        for label, reading, ago, reply, result, walk in (
                ("ended at its backstop", "done", 3600, "failed", None,
                 [("reply", "bad"), ("rewrite", "done"), ("speak", "done")]),
                ("its first reading failed, nothing left to read", "failed", 100, "done",
                 {"response_text": ""}, [("reply", "done"), ("rewrite", "wait"), ("speak", "bad")])):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path = _oai_db(self, tmp, [
                    ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                    ("j2", "c1", "m1", "speak_reply", "processing", self.T2, self.T2, "daily")],
                    tts=1)
                self._close(path, "j2", status=reading, ago=ago,
                            result={"read": "listening version"} if reading == "done" else None)
                at = self._close(path, "j1", status=reply, result=result, ago=10)
                (row,) = self._jobs(path)["jobs"]
                self.assertEqual((row["key"], row["ended"], row["lane"]), ("c1:m1", at, "claude"))
                self.assertEqual(self._walk(row), walk)

    def test_a_first_link_that_chains_nothing_ends_red_where_it_stopped(self):
        """Daniel, 2026-10-01: a message that ends without an answer is red, on the wall's
        ordinary three minutes — the room has already been told. The verdict is the worker's
        own result (the backend's branches in src/api/router.py), read here, never guessed."""
        cases = (("transcribe", {"rejected": True}, None, "transcribe", "voice"),
                 ("transcribe", {"transcription": ""}, None, "transcribe", "voice"),
                 ("create_room", {"title": "Planning"}, None, "room", "room"),   # no sender
                 ("create_room", {"rejected": True}, '{"audio_filename": "a.ogg"}',
                  "transcribe", "voice"))
        for jtype, result, payload, head, kind in cases:
            with self.subTest(jtype=jtype, result=result), tempfile.TemporaryDirectory() as tmp:
                path = _oai_db(self, tmp, [
                    ("j1", "c1", "m1", jtype, "processing", self.T0, self.T1, "daily")], tts=1)
                if payload:
                    self._set(path, "j1", "payload", payload)
                at = self._close(path, "j1", result=result, ago=2)
                (row,) = self._jobs(path)["jobs"]
                self.assertEqual((row["key"], row["kind"], row["ended"], row["lane"]),
                                 ("c1:m1", kind, at, "transcribe"))
                self.assertEqual(self._walk(row), [(head, "bad"), ("reply", "wait"),
                                                   ("rewrite", "wait"), ("speak", "wait")])

    def test_an_end_nobody_recorded_draws_nothing(self):
        """A reply that was promised and never came, and a result that cannot be read: how
        the message ended is unread, and a verdict made up here would be the wall lying."""
        for label, result, raw, ago in (
                ("promised, never chained", {"transcription": "late"}, None,
                 hs._OAI_HANDOFF_S + 5),
                ("a result that is not JSON", {"transcription": "x"}, "not json", 2),
                ("a result that is not an object", {"transcription": "x"}, "[1, 2]", 2)):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path = _oai_db(self, tmp, [
                    ("j1", "c1", "m1", "transcribe", "processing", self.T0, self.T1, "daily")])
                self._close(path, "j1", result=result, ago=ago)
                if raw:
                    self._set(path, "j1", "result", raw)
                self.assertEqual(self._jobs(path)["jobs"], [])

    def test_a_message_with_a_link_still_open_has_not_ended(self):
        """The reply closed and its speech is queued: the message walks on, and nothing
        says `ended`. The second case is a state the backend does not write today — its
        reaper requeues only `processing` rows, which carry no end stamp — and it is pinned
        because a pending job is an open job whatever stamp it carries."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "speak_reply", "pending", self.T2, None, "daily")], tts=1)
            self._close(path, "j1", result={"response_text": "hi"}, ago=5)
            (row,) = self._jobs(path)["jobs"]
            self.assertNotIn("ended", row)
            self.assertEqual(self._walk(row), [("reply", "done"), ("rewrite", "wait"),
                                               ("speak", "wait")])
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily")])
            self._close(path, "j1", result={"response_text": "hi"}, ago=5)
            self._set(path, "j1", "status", "pending")        # open again, the stamp left behind
            (row,) = self._jobs(path)["jobs"]
            self.assertNotIn("ended", row)

    def test_a_message_held_mid_handoff_is_one_row_and_has_not_ended(self):
        """The reply is closed and its speech job is not written yet: the hold draws the walk
        still going. The same message as a finished row beside it would be two rows under one
        key — the lane ending and walking at once."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily")],
                tts=1)
            self._close(path, "j1", result={"response_text": "Here is the answer."}, ago=1)
            rows = self._jobs(path)["jobs"]
        self.assertEqual([(r["key"], "ended" in r) for r in rows], [("c1:m1", False)])
        self.assertEqual(self._walk(rows[0]), [("reply", "done"), ("rewrite", "wait"),
                                               ("speak", "wait")])

    def test_a_message_with_any_link_open_has_not_ended_whatever_its_furthest_says(self):
        """Two jobs of one type under one message has never happened on msa2 (read
        2026-10-01) — and if it does, the open one decides: a closed twin written later must
        not end the message while the other still runs."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "ask_claude", "processing", self.T2, self.T2, "daily")])
            self._close(path, "j2", result={"response_text": "hi"}, ago=5)
            rows = self._jobs(path)["jobs"]
        self.assertEqual([(r["key"], "ended" in r) for r in rows], [("c1:m1", False)])

    def test_finished_work_leaves_the_feed_after_the_window(self):
        # Half a minute of room on each side: these stamps are written against the real
        # clock and read back a moment later, on a builder that may be busy.
        for ago, drawn in ((hs.FINISHED_KEEP_S - 30, 1), (hs.FINISHED_KEEP_S + 30, 0)):
            with self.subTest(ago=ago), tempfile.TemporaryDirectory() as tmp:
                path = _oai_db(self, tmp, [
                    ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                    ("b1", "cbrief", None, "email_digest", "processing", self.T0, self.T1,
                     "briefing")])
                self._close(path, "j1", result={"response_text": "hi"}, ago=ago)
                self._close(path, "b1", result={"status": "ok"}, ago=ago)
                self.assertEqual(len(self._jobs(path)["jobs"]), 2 * drawn)

    def test_a_finished_strip_keeps_the_slot_its_walk_had(self):
        """Rows are ordered by the MESSAGE's arrival, finished ones among them: a strip that
        ends between two that are still walking stays between them."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                ("j2", "c1", "m2", "ask_claude", "processing", self.T2, self.T2, "daily"),
                ("j3", "c1", "m3", "ask_claude", "processing", self.T3, self.T3, "daily")])
            self._close(path, "j2", result={"response_text": "hi"}, ago=30)
            rows = self._jobs(path)["jobs"]
        self.assertEqual([(r["key"], "ended" in r) for r in rows],
                         [("c1:m1", False), ("c1:m2", True), ("c1:m3", False)])

    def test_a_briefing_and_a_digest_end_as_their_own_rows(self):
        """Each IS its own row (no message), keyed on its job as it was while it ran. The
        briefing's reading is best-effort inside its one job, and the worker's result says
        whether there was audio: none ends red at `speak`, and a result that says nothing
        about audio — a no-op re-run — leaves the station unlit. A failed briefing failed
        before its reading began (briefing.py raises only above it)."""
        cases = (("briefing_assemble", "done", {"status": "ok", "audio": True},
                  [("briefing", "done"), ("speak", "done")]),
                 ("briefing_assemble", "done", {"status": "ok", "audio": False},
                  [("briefing", "done"), ("speak", "bad")]),
                 ("briefing_assemble", "done", {"status": "already_done"},
                  [("briefing", "done"), ("speak", "wait")]),
                 ("briefing_assemble", "failed", None,
                  [("briefing", "bad"), ("speak", "wait")]),
                 ("email_digest", "done", {"status": "ok"}, [("digest", "done")]),
                 ("email_digest", "failed", None, [("digest", "bad")]))
        for jtype, status, result, walk in cases:
            with self.subTest(jtype=jtype, status=status, result=result), \
                    tempfile.TemporaryDirectory() as tmp:
                path = _oai_db(self, tmp, [
                    ("b1", "cbrief", None, jtype, "processing", self.T0, self.T1, "briefing")])
                (before,) = self._jobs(path)["jobs"]
                at = self._close(path, "b1", status=status, result=result, ago=4)
                renders = {}
                (row,) = self._jobs(path, renders=renders)["jobs"]
                self.assertEqual((row["key"], row["ended"], row["lane"]),
                                 (before["key"], at, "claude"))
                self.assertEqual(row["key"], "job:b1")
                self.assertEqual(self._walk(row), walk)
                self.assertEqual(renders, {})

    def test_a_recording_job_never_ends_here(self):
        """recording_* jobs are the story strip's `notes` act (recording-stats): excluded
        while they run, and excluded when they end — one fact, one instrument."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("r1", "c9", None, "recording_meeting", "processing", self.T0, self.T1,
                 "meetings"),
                ("r2", "c9", "m9", "recording_notes", "processing", self.T0, self.T1,
                 "meetings")])
            self._close(path, "r1", result={"status": "ok"}, ago=3)
            self._close(path, "r2", status="failed", ago=3)
            self.assertEqual(self._jobs(path)["jobs"], [])

    def test_a_job_that_closes_between_two_reads_is_one_row(self):
        """A read opens no transaction, so each SELECT sees its own snapshot of the queue: a
        job the backend closes after the open-rows read and before the chain scan is open in
        one and ended in the other, and shipped both ways it is two rows under one key — the
        lane walking and ending at once (found in review, 2026-10-01). What this tick ships
        as walking is not also shipped as ended; it ends on the next tick."""
        import sqlite3
        real = sqlite3.connect
        case = self
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                ("b1", "cbrief", None, "email_digest", "processing", self.T0, self.T1,
                 "briefing")])

            class Racing:
                """The collector's connection, with the backend closing both jobs between its
                first read and its second."""

                def __init__(self, con):
                    self.con, self.reads = con, 0

                def execute(self, sql, *args):
                    self.reads += 1
                    if self.reads == 2:
                        case._close(path, "j1", result={"response_text": "hi"}, ago=0,
                                    connect=real)
                        case._close(path, "b1", result={"status": "ok"}, ago=0, connect=real)
                    return self.con.execute(sql, *args)

                def close(self):
                    self.con.close()

            with mock.patch.object(hs.sqlite3, "connect",
                                   lambda *a, **k: Racing(real(*a, **k))), \
                    mock.patch.object(hs, "OBSIDIANAI_DB", path):
                racing = hs.obsidianai_jobs([])["jobs"]
            self.assertEqual(sorted((r["key"], "ended" in r) for r in racing),
                             [("c1:m1", False), ("job:b1", False)])
            settled = self._jobs(path)["jobs"]
        self.assertEqual(sorted((r["key"], "ended" in r) for r in settled),
                         [("c1:m1", True), ("job:b1", True)])

    def test_a_typed_command_that_mentions_an_audio_filename_is_not_audio(self):
        """The audio test is the exact one the open rows make. As a LIKE it had `_` matching
        any character and ignored case, so a typed `!new` whose text merely mentions an
        "audio filename" walked `room → reply` and ended as `transcribe` (found in review,
        2026-10-01)."""
        for text in ("what is the audio filename of the last take", "AUDIO_FILENAME?"):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                path = _oai_db(self, tmp, [
                    ("j1", "c1", "m1", "create_room", "processing", self.T0, self.T1, "dnd")])
                self._set(path, "j1", "payload", json.dumps({"text": text}))
                (walking,) = self._jobs(path)["jobs"]
                self.assertEqual(self._walk(walking), [("room", "on"), ("reply", "wait")])
                self._close(path, "j1", status="failed", ago=3)
                (row,) = self._jobs(path)["jobs"]
                self.assertEqual((row["kind"], self._walk(row)),
                                 ("room", [("room", "bad"), ("reply", "wait")]))

    def test_every_job_that_ended_inside_the_window_is_shipped_whatever_its_stamp(self):
        """The read is bounded by time, in SQL, on the stamp's text — and `isoformat()` prints
        a whole second with no fraction at all. Both shapes are inside the window, for a
        message's reply and for a job that is its own row."""
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "ask_claude", "processing", self.T0, self.T1, "daily"),
                ("j2", "c1", "m2", "ask_claude", "processing", self.T2, self.T2, "daily"),
                ("b1", "cbrief", None, "email_digest", "processing", self.T0, self.T1,
                 "briefing"),
                ("b2", "cbrief", None, "email_digest", "processing", self.T2, self.T2,
                 "briefing")])
            for jid, whole in (("j1", True), ("j2", False), ("b1", True), ("b2", False)):
                self._close(path, jid, result={"response_text": "hi"},
                            ago=hs.FINISHED_KEEP_S - 30, whole=whole)
            rows = self._jobs(path)["jobs"]
        self.assertEqual(sorted(r["key"] for r in rows if "ended" in r),
                         ["c1:m1", "c1:m2", "job:b1", "job:b2"])

    def test_the_window_is_cut_on_the_parsed_stamp_not_by_the_reads_slack(self):
        """The read's own time bound is two seconds early on purpose — it only narrows what
        is fetched. A job that ended one second past the window is inside that slack, and
        must still not ship. The clock is pinned: a one-second margin on a real one flakes."""
        from datetime import datetime, timezone
        clock = 1_790_000_000
        with tempfile.TemporaryDirectory() as tmp:
            path = _oai_db(self, tmp, [
                ("b1", "cbrief", None, "email_digest", "processing", self.T0, self.T1,
                 "briefing"),
                ("b2", "cbrief", None, "email_digest", "processing", self.T0, self.T1,
                 "briefing")])
            for jid, ago in (("b1", hs.FINISHED_KEEP_S - 1), ("b2", hs.FINISHED_KEEP_S + 1)):
                self._set(path, jid, "status", "done")
                self._set(path, jid, "completed_at",
                          datetime.fromtimestamp(clock - ago, timezone.utc).isoformat())
            with mock.patch.object(hs.time, "time", return_value=float(clock)):
                rows = self._jobs(path)["jobs"]
        self.assertEqual([r["key"] for r in rows], ["job:b1"])

    def test_past_the_guard_the_feed_says_what_it_left_out(self):
        """Finished work is bounded by time; the count is only a guard against a queue that
        closes jobs by the hundred, and it never binds in silence."""
        with tempfile.TemporaryDirectory() as tmp:
            n = hs.FINISHED_GUARD + 2
            path = _oai_db(self, tmp, [
                (f"b{i}", "cbrief", None, "email_digest", "processing", self.T0, self.T1,
                 "briefing") for i in range(n)])
            for i in range(n):
                self._close(path, f"b{i}", result={"status": "ok"}, ago=10 + i)
            deg = []
            with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                rows = hs.obsidianai_jobs(deg)["jobs"]
        self.assertEqual(len(rows), hs.FINISHED_GUARD)
        self.assertNotIn(f"job:b{n - 1}", [r["key"] for r in rows])      # the oldest end
        self.assertEqual(len(deg), 1)
        self.assertIn(f"over {hs.FINISHED_GUARD} jobs ended", deg[0])


class TestWhoseTheLastJobWas(unittest.TestCase):
    """claim_last ([[recording-finished-work]]): whisper says how its last job ended and not
    whose it was, and the wall draws a finished job as a lane of its own only when it was
    nobody's. Every case is the lane drawn twice — the misfire this lap was once built
    with and taken out for — or a verdict where the collector could not look."""

    T0 = 1_791_000_000          # the job began here and ran ten seconds

    def _last(self, file="clip.wav", **more):
        return {"job": None, "engine": None,
                "last": {"file": file, "started": self.T0, "finished": self.T0 + 10,
                         "ok": True, **more}}

    def _recs(self, acts=(), looked=20, read=True):
        from datetime import datetime, timezone
        at = datetime.fromtimestamp(self.T0 + looked, timezone.utc)
        return {"sessions": [{"session": "s", "acts": list(acts)}] if acts else [],
                "collected_at": at.isoformat(timespec="seconds").replace("+00:00", "Z"),
                "pipelines_read": read}

    def _claim(self, w, recs, db=None, now=None):
        with mock.patch.object(hs, "OBSIDIANAI_DB", db or "/nonexistent/assistant.db"):
            hs.claim_last(w, recs, now=self.T0 + 30 if now is None else now)
        return w["last"]

    def test_nobodys_when_a_snapshot_taken_after_it_began_shows_no_session(self):
        last = self._claim(self._last(), self._recs())
        self.assertIn("claimed_by", last)
        self.assertIsNone(last["claimed_by"])
        self.assertNotIn("unread", last)

    def test_a_sessions_track_is_the_sessions_running_or_just_ended(self):
        tracks = [{"name": "dan", "file": "1-dan_0.flac", "st": "done"}]
        for act in ({"name": "transcribe", "st": "on", "tracks": tracks},
                    {"name": "transcribe", "st": "done", "ended": self.T0 + 12, "tracks": tracks}):
            last = self._claim(self._last("1-dan_0.flac"), self._recs([act]))
            self.assertEqual(last["claimed_by"], "recordings", act["st"])
            self.assertNotIn("unread", last)
        # a transcribe act that is neither running nor inside its lap holds no tracks to ask
        last = self._claim(self._last("1-dan_0.flac"), self._recs([
            {"name": "transcribe", "st": "done"}]))
        self.assertIsNone(last["claimed_by"])
        self.assertNotIn("unread", last)

    def test_unread_when_the_collector_could_not_have_seen_its_session(self):
        """A track's job runs INSIDE its session's pipeline, so only a snapshot collected
        AFTER the job began, with every pipelines page read, can say there was no session.
        Anything less is `unread`: the wall draws nothing, and a tick later it knows."""
        tracks_unknown = [{"name": "transcribe", "st": "on"}]       # the tree read failed
        for why, recs in (
                ("collected before the job began", self._recs(looked=-5)),
                ("collected the second it began", self._recs(looked=0)),
                ("a pipelines page was not read", self._recs(read=False)),
                ("no relay at all", None),
                ("no collection time", dict(self._recs(), collected_at=None)),
                ("a transcription whose tracks nobody listed", self._recs(tracks_unknown))):
            last = self._claim(self._last(), recs)
            self.assertIsNone(last["claimed_by"], why)
            self.assertIs(last.get("unread"), True, why)
        # ...but a positive claim needs none of that: the track list names the file
        tracks = [{"name": "dan", "file": "1-dan_0.flac", "st": "on"}]
        last = self._claim(self._last("1-dan_0.flac"),
                           self._recs([{"name": "transcribe", "st": "on", "tracks": tracks}],
                                      looked=-5, read=False))
        self.assertEqual(last["claimed_by"], "recordings")
        self.assertNotIn("unread", last)

    def test_a_job_with_no_start_is_unread_and_one_outside_the_window_is_not_stamped(self):
        w = self._last()
        del w["last"]["started"]
        self.assertIs(self._claim(w, self._recs())["unread"], True)
        old = self._claim(self._last(), self._recs(), now=self.T0 + 10 + hs.FINISHED_KEEP_S)
        self.assertNotIn("claimed_by", old)         # the page draws only on a key that is there
        hs.claim_last(None, self._recs())           # whisper not deployed: no-op
        hs.claim_last({"job": None, "last": None}, self._recs())    # never ran a job: no-op

    def _queue(self, tmp, picked, done):
        """obsidianai's queue holding one transcribe job claimed at T0+picked and closed at
        T0+done (None: still open) — built from the assistant's own migrations."""
        from datetime import datetime, timezone
        iso = lambda off: datetime.fromtimestamp(self.T0 + off, timezone.utc).isoformat()
        db = _oai_db(self, tmp, [("j1", "c1", "m1", "transcribe",
                                  "processing" if done is None else "done",
                                  iso(picked - 1), iso(picked), "daily")])
        if done is not None:
            import sqlite3
            con = sqlite3.connect(db)
            con.execute("UPDATE jobs SET completed_at=? WHERE id='j1'", (iso(done),))
            con.commit()
            con.close()
        return db

    def test_a_voice_note_is_obsidianais_by_its_queues_own_span(self):
        """`audio.wav`, and obsidianai's queue holds a transcribing job from before the upload
        began until after whisper answered: its job, open or closed by now. The span is
        the WORK's — picked_up_at and completed_at — never what a tick saw."""
        with tempfile.TemporaryDirectory() as tmp:
            for picked, done, whose in ((-3, None, "obsidianai"),       # handler still on its tail
                                        (-3, 14, "obsidianai"),         # closed since
                                        (-3, 4, None),                  # closed BEFORE whisper finished
                                        (5, None, None)):               # claimed after the upload began
                db = self._queue(tmp, picked, done)
                last = self._claim(self._last("audio.wav"), self._recs(), db=db)
                self.assertEqual(last["claimed_by"], whose, (picked, done))
                self.assertNotIn("unread", last)
                os.unlink(db)
            # any other file name is never asked of the queue
            db = self._queue(tmp, -3, None)
            self.assertIsNone(self._claim(self._last("clip.wav"), self._recs(), db=db)["claimed_by"])
            # a queue that cannot be read: unread, never "nobody's"
            with open(db, "w") as fh:
                fh.write("not a database")
            last = self._claim(self._last("audio.wav"), self._recs(), db=db)
            self.assertIsNone(last["claimed_by"])
            self.assertIs(last["unread"], True)

    def test_the_relay_names_when_the_collector_looked_and_whether_it_could(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "recording-stats.json")
            with open(path, "w") as fh:
                json.dump({"schema": "recording-stats/v2", "collected_at": "2026-10-06T10:42:58Z",
                           "degraded": [], "pipelines_read": True, "repos": {"x": {}},
                           "sessions": [{"session": "s", "acts": []}]}, fh)
            with mock.patch.object(hs, "RECORDING_STATS", path):
                out = hs.recording_stats([])
            self.assertEqual(out, {"sessions": [{"session": "s", "acts": []}],
                                   "collected_at": "2026-10-06T10:42:58Z",
                                   "pipelines_read": True})
            # a snapshot from before the key existed could not say: not read
            with open(path, "w") as fh:
                json.dump({"schema": "recording-stats/v1", "degraded": [], "sessions": []}, fh)
            with mock.patch.object(hs, "RECORDING_STATS", path):
                self.assertIs(hs.recording_stats([])["pipelines_read"], False)

    def test_snapshot_stamps_the_last_job(self):
        """The real snapshot() with the two inputs faked at their file boundaries: a job
        that ended seconds ago, a fresh recordings snapshot that shows no session — the
        feed says it was nobody's, which is what the page draws its lap on."""
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as tmp:
            now = int(time.time())
            wpath = os.path.join(tmp, "job.json")
            with open(wpath, "w") as fh:
                json.dump({"schema": "whisper-job/v1", "updated": now, "job": None,
                           "last": {"file": "clip.wav", "started": now - 20,
                                    "finished": now - 8, "ok": False}}, fh)
            rpath = os.path.join(tmp, "recording-stats.json")
            with open(rpath, "w") as fh:
                json.dump({"schema": "recording-stats/v2", "degraded": [], "sessions": [],
                           "pipelines_read": True,
                           "collected_at": datetime.fromtimestamp(now - 2, timezone.utc)
                           .isoformat(timespec="seconds").replace("+00:00", "Z")}, fh)
            with mock.patch.object(hs, "WHISPER_STATE", wpath), \
                 mock.patch.object(hs, "RECORDING_STATS", rpath), \
                 mock.patch.object(hs, "OBSIDIANAI_DB", os.path.join(tmp, "none.db")):
                snap = hs.snapshot(os.path.join(tmp, "latest.json"))
            last = snap["whisper"]["last"]
            self.assertIn("claimed_by", last)
            self.assertIsNone(last["claimed_by"])
            self.assertNotIn("unread", last)


class TestFinishedWork(unittest.TestCase):
    """The one number every producer in this file shares with the wall, checked against the
    wall's own file — the page in the sandbox, failing rather than skipping without it (the
    $GPUQUEUE_PY rule)."""

    def test_finished_work_stays_on_the_wire_longer_than_the_walls_lap(self):
        """ADR-0081's amendment: the wall owns the length (DONE_LAP_S), a producer keeps its
        finished record on the wire at least that long plus a tick. Raised on the page and
        not here, every lap would end early and nothing would red — so the two are compared.
        A minute of room: this collector's tick is ~5 s, and a watched wall polls at 5."""
        import re
        path = os.environ.get("HUB_APP_JS", "")
        self.assertTrue(path and os.path.isfile(path), "HUB_APP_JS must point at app/hub/site/app.js")
        with open(path) as fh:
            m = re.search(r"^const DONE_LAP_S = (\d+) \* (\d+);", fh.read(), re.M)
        self.assertIsNotNone(m, "app.js no longer declares DONE_LAP_S as `a * b`")
        lap = int(m.group(1)) * int(m.group(2))
        self.assertGreaterEqual(hs.FINISHED_KEEP_S, lap + 60)


class TestObsidianaiContracts(unittest.TestCase):
    """What this reader copies from obsidianai's tree, checked against that tree — the
    producer in the sandbox, failing rather than skipping without it (the $GPUQUEUE_PY rule):
    a copy nothing compares is a copy that drifts in silence."""

    def _literal(self, env, name):
        import ast
        path = os.environ.get(env, "")
        self.assertTrue(path and os.path.isfile(path), f"{env} must point at obsidianai's own file")
        with open(path) as fh:
            tree = ast.parse(fh.read())
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name
                                                    for t in node.targets):
                return ast.literal_eval(node.value)
        self.fail(f"{name} is not assigned at the top level of {path}")

    def test_the_lanes_are_the_workers_own(self):
        """A type moved between the worker's lanes must move here too, or its strip carries the
        wrong lane: a usage-gate note on speech, which the gate never holds, or none on a reply
        the gate is holding."""
        self.assertEqual(hs._OAI_TRANSCRIBE_LANE,
                         tuple(self._literal("OBSIDIANAI_LANES_PY", "TRANSCRIBE_LANE_TYPES")))
        self.assertEqual(hs._OAI_SPEECH_LANE,
                         tuple(self._literal("OBSIDIANAI_LANES_PY", "SPEECH_LANE_TYPES")))

    def test_the_render_name_is_the_handlers_own(self):
        """The `speak` station finds its render by this name ([[hub-oai-speak-stage]]); changed
        on one side only, every spoken answer's station would count nothing, and nothing reds."""
        self.assertEqual(hs._OAI_SPEAK_RENDER,
                         self._literal("OBSIDIANAI_SPEAK_REPLY_PY", "RENDER_FILENAME"))

    def test_the_rewrite_record_is_the_workers_own(self):
        """[[hub-oai-listening-stage]]: the `rewrite` station is read from the file the worker's
        own module writes — the same file, /data in the container and the verdict's directory
        here, in the same words — and a record it wrote reads back whole."""
        rr = _rewrite_record()
        self.assertEqual(os.path.basename(hs.OBSIDIANAI_REWRITES), rr.RECORD_FILE.name)
        self.assertEqual(str(rr.RECORD_FILE.parent), "/data")
        self.assertEqual(os.path.dirname(hs.OBSIDIANAI_REWRITES),
                         os.path.dirname(hs.OBSIDIANAI_GATE))
        self.assertEqual((hs._OAI_LISTENING, hs._OAI_AS_WRITTEN), (rr.LISTENING, rr.AS_WRITTEN))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "speech-rewrites.json")
            rr.began("j1", path=path, now=1000.0)
            rr.ended("j1", rr.AS_WRITTEN, path=path, now=1012.0)
            rr.began("j2", path=path, now=1013.0)
            deg = []
            with mock.patch.object(hs, "OBSIDIANAI_REWRITES", path):
                got = hs._oai_rewrites(deg)
        self.assertEqual(deg, [])
        self.assertEqual(hs._oai_rewrite_of(got, "j1", 999), {"began": 1000.0, "ended": 1012.0,
                                                               "read": "as written"})
        self.assertEqual(hs._oai_rewritten(got["j1"]["read"]),
                         {"name": "rewrite", "st": "done", "warn": "read as written"})
        self.assertEqual(hs._oai_rewrite_of(got, "j2", 1013), {"began": 1013.0, "ended": None,
                                                               "read": None})

    def test_the_briefing_render_name_is_the_handlers_own(self):
        """The same contract for the morning report's render ([[hub-briefing-speak-stage]]):
        its name is the date-stamped artifact the library lists, and the briefing strip's
        station finds it by that name."""
        self.assertEqual(hs._OAI_BRIEFING_RENDER,
                         self._literal("OBSIDIANAI_BRIEFING_PY", "RENDER_FILENAME"))


RECEIPT = {
    "schema": "estate-gc/v1", "host": "msa2",
    "finished_at": "2026-08-24T02:41:00Z", "dry_run": False,
    "nix": {"status": "ok", "reasons": [], "generations_deleted": 37,
            "freed_mib": 2048.0},
    "docker": {"status": "ok", "reasons": [], "deleted": 118,
               "freed_b": 265_000_000_000},
}


class TestGcRelay(unittest.TestCase):
    """ADR-0079: the cleanup rows' relay. The ways it could lie: a held phase
    folded into 'ok', freed bytes double-counted or dropped, an absent receipt
    turning into a fault instead of the honest 'no run yet' hole."""

    def test_names_keys_and_folds_freed(self):
        row = hs.gc_host(RECEIPT)
        self.assertEqual(row["status"], "ok")
        self.assertEqual(row["freed_b"], 2048 * 1048576 + 265_000_000_000)
        self.assertEqual(row["gens_deleted"], 37)
        self.assertEqual(row["images_deleted"], 118)
        self.assertIsNone(row["reason"])
        self.assertEqual(row["at"], "2026-08-24T02:41:00Z")

    def test_any_held_phase_reports_held_with_reason(self):
        src = json.loads(json.dumps(RECEIPT))
        src["docker"]["status"] = "held"
        src["docker"]["reasons"] = ["keep-set empty (0 pod units...)"]
        row = hs.gc_host(src)
        self.assertEqual(row["status"], "held")
        self.assertIn("keep-set empty", row["reason"])

    def test_nix_only_host_has_no_image_count(self):
        src = {"finished_at": "x", "nix": {"status": "ok", "reasons": [],
                                           "generations_deleted": 3,
                                           "freed_mib": 100.0},
               "docker": None}
        row = hs.gc_host(src)
        self.assertEqual(row["status"], "ok")
        self.assertIsNone(row["images_deleted"])
        self.assertEqual(row["freed_b"], 100 * 1048576)

    def test_garbage_is_none_not_crash(self):
        self.assertIsNone(hs.gc_host(None))
        self.assertIsNone(hs.gc_host({"nix": "what"}))

    def test_block_absent_receipt_is_silent_hole(self):
        degraded = []
        with mock.patch.object(hs, "GC_RECEIPT", "/nonexistent/receipt.json"):
            out = hs.gc_block(degraded, {"gc": RECEIPT}, None)
        self.assertEqual(degraded, [])
        self.assertNotIn("msa2", out)
        self.assertIn("nas", out)

    def test_block_unparseable_receipt_degrades(self):
        degraded = []
        with tempfile.NamedTemporaryFile("w", suffix=".json") as fh:
            fh.write("{half a rece")
            fh.flush()
            with mock.patch.object(hs, "GC_RECEIPT", fh.name):
                out = hs.gc_block(degraded, None, None)
        self.assertIsNone(out)
        self.assertEqual(degraded, ["estate-gc receipt unparseable"])


class TestGpuFdinfo(unittest.TestCase):
    """The holder walk's parser — /proc only, so it can never wake the card."""

    AMD = ("drm-driver:\tamdgpu\n"
           "drm-pdev:\t0000:06:00.0\n"
           "drm-client-id:\t96\n"
           "drm-total-vram:\t12 KiB\n"
           "drm-shared-vram:\t0\n"
           "drm-resident-vram:\t8 KiB\n")

    def test_kib_suffixed_and_bare_both_parse(self):
        got = hs.parse_fdinfo_vram(self.AMD)
        self.assertEqual(got["drm-resident-vram"], 8 * 1024)
        self.assertEqual(got["drm-total-vram"], 12 * 1024)
        self.assertEqual(got["drm-pdev"], "0000:06:00.0")

    def test_bare_zero_is_zero_not_unknown(self):
        # "drm-shared-vram: 0" has no unit; a parser that only read the suffixed form
        # would call every empty field unknown and the bar would go blank under load.
        got = hs.parse_fdinfo_vram(self.AMD.replace("drm-resident-vram:\t8 KiB",
                                                    "drm-resident-vram:\t0"))
        self.assertEqual(got["drm-resident-vram"], 0)

    def test_non_amdgpu_fd_is_not_a_holder(self):
        self.assertIsNone(hs.parse_fdinfo_vram("drm-driver:\ti915\ndrm-pdev:\t0000:00:02.0\n"))

    def test_a_plain_pipe_fdinfo_is_not_a_holder(self):
        self.assertIsNone(hs.parse_fdinfo_vram("pos:\t0\nflags:\t02\n"))


class TestGpuState(unittest.TestCase):
    """ADR-0083 §5: three states, and the read never touches the driver while it sleeps."""

    def _sysfs(self, status: str, with_driver_files: bool = True) -> str:
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "power"))
        with open(os.path.join(d, "power", "runtime_status"), "w") as fh:
            fh.write(status + "\n")
        for name, val in (("runtime_active_time", "1000"), ("runtime_suspended_time", "9000")):
            with open(os.path.join(d, "power", name), "w") as fh:
                fh.write(val + "\n")
        if with_driver_files:
            for name, val in (("mem_info_vram_total", "34209595392"),
                              ("mem_info_vram_used", "6300000000")):
                with open(os.path.join(d, name), "w") as fh:
                    fh.write(val + "\n")
        return d

    def test_suspended_reads_NOTHING_from_the_driver(self):
        """The wake trap, as machinery.

        gpu_busy_percent / mem_busy_percent / mem_info_* take a runtime-PM reference in
        amdgpu's sysfs handler, so touching one on a 5 s beat holds a suspended card
        awake for ever. Everything under power/ is PM-core state and safe. This records
        every path the collector opens and fails if any of them is a driver attribute.
        """
        d = self._sysfs("suspended")
        opened: list[str] = []
        real_open = open

        def spy(path, *a, **kw):
            opened.append(str(path))
            return real_open(path, *a, **kw)

        with mock.patch.object(hs, "GPU_SYS", d), mock.patch.object(hs, "GPU_PM", d + "/power"), \
             mock.patch("builtins.open", spy):
            deg: list[str] = []
            got = hs.gpu(None, deg)
        self.assertEqual(got["state"], "asleep")
        self.assertEqual(deg, [])
        touched_driver = [p for p in opened if p.startswith(d) and "/power/" not in p]
        self.assertEqual(touched_driver, [],
                         f"a suspended card's driver attributes were read: {touched_driver}")
        self.assertIsNone(got["vram_total_b"])

    def test_unreadable_is_unread_not_asleep(self):
        deg: list[str] = []
        with mock.patch.object(hs, "GPU_PM", "/nonexistent/power"):
            got = hs.gpu(None, deg)
        self.assertEqual(got["state"], "unread")
        self.assertTrue(deg, "an unreadable card must land in degraded, not pass as fine")

    def test_error_state_is_loud(self):
        d = self._sysfs("error")
        deg: list[str] = []
        with mock.patch.object(hs, "GPU_SYS", d), mock.patch.object(hs, "GPU_PM", d + "/power"):
            got = hs.gpu(None, deg)
        self.assertEqual(got["state"], "error")
        self.assertTrue(any("error" in x for x in deg))

    def test_active_reads_vram_and_starts_the_clock(self):
        d = self._sysfs("active")
        with mock.patch.object(hs, "GPU_SYS", d), mock.patch.object(hs, "GPU_PM", d + "/power"), \
             mock.patch.object(hs, "gpu_holders", return_value=[]):
            got = hs.gpu(None, [])
        self.assertEqual(got["state"], "loaded")
        self.assertEqual(got["vram_total_b"], 34209595392)
        self.assertEqual(got["awake_s"], 0)
        self.assertIsNotNone(got["active_since"])

    def test_awake_seconds_are_CONTINUOUS_carried_across_ticks(self):
        # The alarm asks "held for 40 minutes"; the kernel's cumulative
        # runtime_active_time cannot answer that, so the first-seen stamp is carried.
        d = self._sysfs("active")
        prev = {"gpu": {"state": "loaded", "active_since": time.time() - 300}}
        with mock.patch.object(hs, "GPU_SYS", d), mock.patch.object(hs, "GPU_PM", d + "/power"), \
             mock.patch.object(hs, "gpu_holders", return_value=[]):
            got = hs.gpu(prev, [])
        self.assertGreaterEqual(got["awake_s"], 299)

    def test_a_sleep_resets_the_clock(self):
        d = self._sysfs("suspended")
        prev = {"gpu": {"state": "loaded", "active_since": time.time() - 300}}
        with mock.patch.object(hs, "GPU_SYS", d), mock.patch.object(hs, "GPU_PM", d + "/power"):
            got = hs.gpu(prev, [])
        self.assertEqual(got["awake_s"], 0)
        self.assertIsNone(got["active_since"])


class TestGpuVitals(unittest.TestCase):
    """[[gpu-work-on-the-wall]]: temperature and load beside the VRAM bar — read only while a
    consumer holds the card, because a read that succeeds re-arms the card's autosuspend and a
    5 s poll of an awake, unheld card would keep it awake (hoststats.py, the note at GPU_SYS)."""

    def _sysfs(self, status="active", hwmon=True):
        d = TestGpuState._sysfs(self, status)       # the same fake sysfs, plus the load files
        with open(os.path.join(d, "gpu_busy_percent"), "w") as fh:
            fh.write("87\n")
        if hwmon:
            h = os.path.join(d, "hwmon", "hwmon4")
            os.makedirs(h)
            for name, val in (("temp1_input", "52000"), ("temp1_crit", "110000")):
                with open(os.path.join(h, name), "w") as fh:
                    fh.write(val + "\n")
        return d

    def _gpu(self, d, holders):
        opened: list[str] = []
        real_open = open

        def spy(path, *a, **kw):
            opened.append(str(path))
            return real_open(path, *a, **kw)

        with mock.patch.object(hs, "GPU_SYS", d), mock.patch.object(hs, "GPU_PM", d + "/power"), \
             mock.patch.object(hs, "gpu_holders", return_value=holders), \
             mock.patch.object(hs, "_docker_names", return_value={}), \
             mock.patch("builtins.open", spy):
            got = hs.gpu(None, [])
        return got, opened

    def test_a_held_card_reports_its_temperature_load_and_limit(self):
        d = self._sysfs()
        got, _ = self._gpu(d, [{"pid": 7, "who": "tts-higgs", "vram_b": 9_700_000_000}])
        self.assertEqual((got["temp_c"], got["temp_crit_c"], got["busy_pct"]), (52.0, 110.0, 87))

    def test_an_awake_card_NOBODY_holds_is_not_read(self):
        """The alarm's own state — awake, nothing holding it — is exactly when a read would be
        what keeps it awake. Proven by the paths opened, not by the returned shape."""
        d = self._sysfs()
        got, opened = self._gpu(d, [])
        self.assertEqual((got["temp_c"], got["temp_crit_c"], got["busy_pct"]), (None, None, None))
        touched = [p for p in opened if p.endswith("gpu_busy_percent") or "/hwmon/" in p]
        self.assertEqual(touched, [], f"an unheld card's load readings were read: {touched}")

    def test_a_suspended_card_reports_the_readings_as_unread(self):
        d = self._sysfs("suspended")
        got, opened = self._gpu(d, [])
        self.assertEqual((got["temp_c"], got["busy_pct"]), (None, None))
        self.assertEqual([p for p in opened if "/hwmon/" in p or "busy" in p], [])

    def test_a_refused_read_is_unread_never_zero(self):
        """The driver answers EBUSY when the card suspends between the holder walk and the
        read; an absent file is the same outcome from the collector's side."""
        d = self._sysfs(hwmon=False)
        os.remove(os.path.join(d, "gpu_busy_percent"))
        got, _ = self._gpu(d, [{"pid": 7, "who": "whisper-api", "vram_b": 5_000_000_000}])
        self.assertEqual((got["temp_c"], got["temp_crit_c"], got["busy_pct"]), (None, None, None))


def _gpuqueue_module():
    """The REAL queue module, handed in by the gate as $GPUQUEUE_PY — this collector parses
    the tickets another tree writes, so a change to their shape over there must red HERE.
    Absent, the suite FAILS rather than skipping: a contract check that cannot look has not
    passed (the $TTS_MIGRATIONS_DIR rule)."""
    import importlib.util
    path = os.environ.get("GPUQUEUE_PY", "")
    if not path or not os.path.isfile(path):
        raise AssertionError("GPUQUEUE_PY must point at app/whisper/app/gpuqueue.py — the "
                             "queue reader is tested against the writer, not a copy of it")
    spec = importlib.util.spec_from_file_location("gpuqueue_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestGpuQueue(unittest.TestCase):
    """The card queue, read the way the consumers read it — against tickets the real
    `Turn.take()` wrote."""

    def setUp(self):
        self.q = _gpuqueue_module()
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, self.q.QUEUE))
        with open(os.path.join(self.dir, self.q.SEQ), "w") as fh:
            fh.write("0")
        open(os.path.join(self.dir, self.q.TURN_LOCK), "w").close()

    def turn(self, who):
        t = self.q.Turn(self.dir, who, poll_s=0)
        t.take()
        self.addCleanup(t.release)
        return t

    def test_live_tickets_in_arrival_order_with_who_and_when(self):
        before = int(time.time())
        first, second = self.turn("tts-higgs"), self.turn("whisper")
        first.wait()                                  # the head holds the card
        got = hs.gpu_queue(self.dir, [])
        self.assertEqual([(e["ticket"], e["who"]) for e in got],
                         [(first.n, "tts-higgs"), (second.n, "whisper")])
        self.assertTrue(all(isinstance(e["at"], int) and e["at"] >= before for e in got), got)

    def test_a_dead_waiters_ticket_is_stepped_over(self):
        alive = self.turn("whisper")
        dead = self.q.Turn(self.dir, "tts-higgs", poll_s=0)
        dead.take()
        os.close(dead._ticket_fd)                     # its owner "dies": the file stays, unlocked
        dead._ticket_fd = None
        got = hs.gpu_queue(self.dir, [])
        self.assertEqual([e["who"] for e in got], ["whisper"])
        # The probe must leave no lock behind on the corpse, or every consumer would read the
        # dead ticket as a live job ahead of it for as long as the collector held it.
        fd = os.open(dead._path, os.O_RDONLY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)     # raises if the reader kept it
        self.assertEqual(alive.n, got[0]["ticket"])

    def test_a_released_ticket_is_gone(self):
        t = self.turn("whisper")
        t.release()
        self.assertEqual(hs.gpu_queue(self.dir, []), [])

    def test_no_queue_handed_in_is_null_and_silent(self):
        deg: list[str] = []
        self.assertIsNone(hs.gpu_queue("", deg))
        self.assertIsNone(hs.gpu_queue("/nonexistent/gpu-queue", deg))
        self.assertEqual(deg, [])

    def test_an_unreadable_queue_is_loud_and_null_never_empty(self):
        tdir = os.path.join(self.dir, self.q.QUEUE)
        os.chmod(tdir, 0)
        self.addCleanup(os.chmod, tdir, 0o755)
        if os.access(tdir, os.R_OK):                  # pragma: no cover — root reads anyway
            self.skipTest("running as root: a mode-0 directory is still readable")
        deg: list[str] = []
        self.assertIsNone(hs.gpu_queue(self.dir, deg))
        self.assertTrue(any("gpu queue unreadable" in x for x in deg), deg)

    def test_a_ticket_body_that_is_not_ours_does_not_crash(self):
        self.assertEqual(hs.parse_ticket(""), ("?", None))
        self.assertEqual(hs.parse_ticket("whisper pid=12 at=soon"), ("whisper", None))


class TestTtsJobs(unittest.TestCase):
    """The speech portal's lanes ([[gpu-work-on-the-wall]]): Higgs counted in pieces, Kokoro
    honestly orbiting, a queued job waiting — built from the portal's OWN migrations
    ($TTS_MIGRATIONS_DIR, failing without them: this collector names columns another tree owns)."""

    NOW = 1_789_000_000

    def setUp(self):
        import sqlite3
        d = os.environ.get("TTS_MIGRATIONS_DIR", "")
        self.assertTrue(d and os.path.isdir(d), "TTS_MIGRATIONS_DIR must point at app/tts/app/migrations")
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "tts.db")
        self.state = os.path.join(self.tmp, "engine.json")
        con = sqlite3.connect(self.db)
        for name in sorted(f for f in os.listdir(d) if f.endswith(".sql")):
            with open(os.path.join(d, name)) as fh:
                con.executescript(fh.read())
        con.commit()
        con.close()

    def _stamp(self, ago):
        from datetime import datetime, timezone
        return datetime.fromtimestamp(self.NOW - ago, timezone.utc).isoformat()

    def _row(self, jid, status, target="briefing", model=None, engine=None, created_ago=100,
             picked_ago=None, text="Guten Morgen, das ist privat.", filename=None,
             completed_ago=None):
        import sqlite3
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO jobs (id, status, target, payload, created_at, picked_up_at, "
                    "engine, completed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (jid, status, target,
                     json.dumps({"text": text, "model": model, "filename": filename}),
                     self._stamp(created_ago), None if picked_ago is None else self._stamp(picked_ago),
                     engine, None if completed_ago is None else self._stamp(completed_ago)))
        con.commit()
        con.close()

    def _progress(self, job=None, last=None, updated_ago=5):
        with open(self.state, "w") as fh:
            json.dump({"schema": "tts-engine/v1", "updated": self.NOW - updated_ago,
                       "job": job, "last": last, "engine": {}}, fh)

    def _jobs(self, renders=None):
        deg: list[str] = []
        with mock.patch.object(hs, "TTS_DB", self.db), mock.patch.object(hs, "TTS_ENGINE_STATE", self.state):
            out = hs.tts_jobs(deg, now=self.NOW, renders=renders)
        return out, deg

    def test_no_portal_db_is_no_lanes_and_silent(self):
        deg: list[str] = []
        with mock.patch.object(hs, "TTS_DB", "/nonexistent/tts.db"):
            self.assertEqual(hs.tts_jobs(deg, now=self.NOW), [])
        self.assertEqual(deg, [])

    def test_a_render_counts_its_pieces_from_the_works_own_start(self):
        self._row("aaaa1111-x", "processing", engine="higgs", picked_ago=90)
        self._progress(job={"chunk": 3, "chunks": 9, "waiting_for_card": False,
                            "waiting_since": self.NOW - 80, "running_since": self.NOW - 60})
        out, deg = self._jobs()
        self.assertEqual(deg, [])
        (rec,) = out
        self.assertEqual((rec["id"], rec["host"], rec["label"]), ("tts/aaaa1111", "msa2", "tts · briefing · higgs"))
        self.assertEqual([(a["name"], a["st"]) for a in rec["acts"]],
                         [("queue", "done"), ("card", "done"), ("render", "on")])
        self.assertEqual((rec["acts"][2]["k"], rec["acts"][2]["n"], rec["acts"][2]["since"]),
                         (3, 9, self.NOW - 60))

    def test_a_render_waiting_for_the_card_waits_from_the_waits_start(self):
        self._row("aaaa2222-x", "processing", engine="higgs", picked_ago=400)
        self._progress(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                            "card_queue_ahead": 1, "waiting_since": self.NOW - 390})
        (rec,), deg = self._jobs()
        self.assertEqual([(a["name"], a["st"]) for a in rec["acts"]],
                         [("queue", "done"), ("card", "wait"), ("render", "wait")])
        self.assertEqual((rec["acts"][1]["since"], rec["acts"][1]["ahead"]), (self.NOW - 390, 1))

    def test_between_the_engines_answer_and_the_artifact_the_bar_is_full(self):
        self._row("aaaa3333-x", "processing", engine="higgs", picked_ago=200)
        self._progress(job=None, last={"finished": self.NOW - 3, "chunks": 9, "running_since": self.NOW - 190})
        (rec,), _ = self._jobs()
        self.assertEqual((rec["acts"][2]["st"], rec["acts"][2]["k"], rec["acts"][2]["n"]), ("on", 9, 9))

    def test_claimed_before_the_engine_has_it_is_waiting_for_the_card(self):
        self._row("aaaa4444-x", "processing", engine="higgs", picked_ago=2)
        self._progress(job=None, last={"finished": self.NOW - 3600, "chunks": 4})   # an OLDER render
        (rec,), _ = self._jobs()
        self.assertEqual((rec["acts"][1]["st"], rec["acts"][1]["since"]), ("wait", self.NOW - 2))

    def test_a_kokoro_run_orbits_and_never_reads_the_card_engines_file(self):
        self._row("bbbb1111-x", "processing", target="audiobook", model="kokoro", engine="kokoro", picked_ago=45)
        out, deg = self._jobs()                      # no progress file exists at all
        self.assertEqual(deg, [], "Kokoro must not need the card engine's progress file")
        (rec,) = out
        self.assertEqual(rec["label"], "tts · audiobook · kokoro")
        self.assertEqual([(a["name"], a["st"]) for a in rec["acts"]], [("queue", "done"), ("render", "on")])
        self.assertNotIn("k", rec["acts"][1], "no numerator exists for Kokoro — it must orbit")
        self.assertEqual(rec["acts"][1]["since"], self.NOW - 45)

    def test_queued_jobs_wait_in_the_shape_of_their_engine(self):
        self._row("cccc1111-x", "pending", model=None, created_ago=30)
        self._row("cccc2222-x", "pending", model="kokoro", created_ago=10)
        out, _ = self._jobs()
        self.assertEqual([[a["name"] for a in r["acts"]] for r in out],
                         [["queue", "card", "render"], ["queue", "render"]])
        self.assertEqual((out[0]["label"], out[0]["acts"][0]["st"], out[0]["acts"][0]["since"]),
                         ("tts · briefing", "wait", self.NOW - 30))

    def test_a_higgs_render_with_no_readable_progress_is_loud_and_orbits(self):
        self._row("dddd1111-x", "processing", engine="higgs", picked_ago=20)
        (rec,), deg = self._jobs()                   # the progress file is absent
        self.assertTrue(any("tts engine progress unreadable" in x for x in deg), deg)
        self.assertEqual((rec["acts"][2]["st"], "k" in rec["acts"][2]), ("on", False))

    def test_a_quiet_progress_file_mid_render_is_named(self):
        self._row("dddd2222-x", "processing", engine="higgs", picked_ago=900)
        self._progress(job={"chunk": 2, "chunks": 9, "waiting_for_card": False,
                            "running_since": self.NOW - 890}, updated_ago=hs.TTS_STALE_S + 60)
        _, deg = self._jobs()
        self.assertTrue(any("tts engine progress stale" in x for x in deg), deg)

    # -- a render that has just ended ([[hoststats-finished-work]]) -----------------------

    def test_a_render_that_has_ended_keeps_its_lane_with_when_it_ended(self):
        """The same id and label its walk had, so the wall completes the lane in place: every
        station of its engine's walk done, and the portal's own `completed_at` as the end. No
        progress file is read for it — a closed row needs none, and a missing one is no note."""
        self._row("eeee1111-x", "done", engine="higgs", picked_ago=200, completed_ago=60)
        self._row("eeee3333-x", "done", target="audiobook", model="kokoro", engine="kokoro",
                  created_ago=90, picked_ago=80, completed_ago=20)
        out, deg = self._jobs()
        self.assertEqual(deg, [])
        higgs, kokoro = out
        self.assertEqual((higgs["id"], higgs["host"], higgs["label"], higgs["ended"]),
                         ("tts/eeee1111", "msa2", "tts · briefing · higgs", self.NOW - 60))
        self.assertEqual([(a["name"], a["st"]) for a in higgs["acts"]],
                         [("queue", "done"), ("card", "done"), ("render", "done")])
        self.assertEqual((kokoro["label"], kokoro["ended"]),
                         ("tts · audiobook · kokoro", self.NOW - 20))
        self.assertEqual([(a["name"], a["st"]) for a in kokoro["acts"]],
                         [("queue", "done"), ("render", "done")])

    def test_a_render_that_failed_ends_red_at_render(self):
        """The row says whose fault it was, not where in the walk it stopped: `render` is the
        station whose audio never came."""
        self._row("eeee2222-x", "failed", engine="higgs", picked_ago=60, completed_ago=30)
        (rec,), deg = self._jobs()
        self.assertEqual(deg, [])
        self.assertEqual(rec["ended"], self.NOW - 30)
        self.assertEqual([(a["name"], a["st"]) for a in rec["acts"]],
                         [("queue", "done"), ("card", "done"), ("render", "bad")])

    def test_a_closed_row_outside_the_window_or_with_no_end_draws_nothing(self):
        self._row("eeee4444-x", "done", engine="higgs", picked_ago=900,
                  completed_ago=hs.FINISHED_KEEP_S + 1)
        self._row("eeee5555-x", "done", engine="higgs", picked_ago=60)       # no completed_at
        self._row("eeee6666-x", "failed", engine="higgs", picked_ago=60)
        self.assertEqual(self._jobs(), ([], []))
        self._row("eeee7777-x", "done", engine="higgs", picked_ago=400,
                  completed_ago=hs.FINISHED_KEEP_S - 1)
        self.assertEqual([r["id"] for r in self._jobs()[0]], ["tts/eeee7777"])

    def test_a_render_that_ends_keeps_the_slot_it_walked_in(self):
        """Lanes ride in the order their jobs ARRIVED, finished ones among them — the portal is
        one serial lane, so the render that ends is the oldest and must not drop below the
        ones still queued."""
        self._row("aaaa0001-x", "done", engine="higgs", created_ago=300, picked_ago=290,
                  completed_ago=10)
        self._row("aaaa0002-x", "processing", engine="kokoro", model="kokoro", created_ago=200,
                  picked_ago=9)
        self._row("aaaa0003-x", "pending", model="kokoro", created_ago=100)
        out, _ = self._jobs()
        self.assertEqual([(r["id"], "ended" in r) for r in out],
                         [("tts/aaaa0001", True), ("tts/aaaa0002", False), ("tts/aaaa0003", False)])

    def test_an_open_lane_stays_where_the_queue_put_it_whatever_its_stamp(self):
        """Finished lanes are merged in by arrival, and the open ones must not move for it:
        the key is `created_at` as the text the query orders by. Parsed to epochs, a stamp
        that would not parse sorted as zero and the lane jumped to the front — found by
        running random queues against the code before this change, 2026-10-01."""
        import sqlite3
        self._row("aaaa0001-x", "pending", model="kokoro", created_ago=300)
        self._row("aaaa0002-x", "pending", model="kokoro", created_ago=200)
        self._row("aaaa0003-x", "done", engine="kokoro", model="kokoro", created_ago=250,
                  picked_ago=240, completed_ago=10)
        con = sqlite3.connect(self.db)
        con.execute("UPDATE jobs SET created_at = 'not-a-stamp' WHERE id = 'aaaa0001-x'")
        con.commit()
        con.close()
        out, _ = self._jobs()
        # the database's own order: text, so the unparseable stamp sorts after the dates
        self.assertEqual([r["id"] for r in out],
                         ["tts/aaaa0003", "tts/aaaa0002", "tts/aaaa0001"])

    def test_every_render_that_ended_inside_the_window_is_drawn(self):
        """Finished work is bounded by TIME. Bounded by count, a render that failed 100 s ago
        left the feed behind twelve quick ones that finished after it — a red lane dropped
        in silence inside its own three minutes (found in review, 2026-10-01)."""
        self._row("ffff0000-x", "failed", engine="higgs", created_ago=400, picked_ago=390,
                  completed_ago=100)
        for i in range(14):
            self._row(f"{i:04d}aaaa-x", "done", engine="kokoro", model="kokoro",
                      created_ago=200 - i, picked_ago=190 - i, completed_ago=90 - i)
        # ...and one closed on a fraction of a second: `isoformat()` prints a whole second
        # with no fraction, so both shapes must compare inside the window as text
        self._row("eeee9999-x", "done", engine="kokoro", model="kokoro", created_ago=150.5,
                  picked_ago=140.5, completed_ago=120.5)
        out, deg = self._jobs()
        self.assertEqual(deg, [])
        self.assertEqual(len(out), 16)
        red = [r for r in out if r["id"] == "tts/ffff0000"]
        self.assertEqual([a["st"] for a in red[0]["acts"]], ["done", "done", "bad"])
        self.assertIn("tts/eeee9999", [r["id"] for r in out])

    def test_past_the_guard_the_feed_says_what_it_left_out(self):
        for i in range(hs.FINISHED_GUARD + 3):
            self._row(f"{i:04d}aaaa-x", "done", engine="kokoro", model="kokoro",
                      created_ago=280 - i, picked_ago=270 - i, completed_ago=260 - i)
        out, deg = self._jobs()
        self.assertEqual(len(out), hs.FINISHED_GUARD)
        self.assertNotIn("tts/0000aaaa", [r["id"] for r in out])     # the oldest end
        self.assertEqual(len(deg), 1)
        self.assertIn(f"over {hs.FINISHED_GUARD} renders ended", deg[0])

    def test_a_render_that_closes_between_two_reads_is_one_lane(self):
        """The open rows and the closed rows are two reads, each on its own snapshot: a row
        the portal closes in between is in both. It stays the walking lane for this tick."""
        import sqlite3
        real = sqlite3.connect
        self._row("aaaa0001-x", "processing", engine="kokoro", model="kokoro", created_ago=50,
                  picked_ago=40)
        db, done = self.db, self._stamp(0)

        class Racing:
            """The collector's connection; the portal closes the row after the open-rows read
            (the schema probe is the first statement, the open rows the second)."""

            def __init__(self, con):
                self.con, self.reads = con, 0

            def execute(self, sql, *args):
                self.reads += 1
                if self.reads == 3:
                    w = real(db)
                    w.execute("UPDATE jobs SET status = 'done', completed_at = ? "
                              "WHERE id = 'aaaa0001-x'", (done,))
                    w.commit()
                    w.close()
                return self.con.execute(sql, *args)

            def close(self):
                self.con.close()

        with mock.patch.object(hs.sqlite3, "connect", lambda *a, **k: Racing(real(*a, **k))):
            racing, _ = self._jobs()
        self.assertEqual([(r["id"], "ended" in r) for r in racing], [("tts/aaaa0001", False)])
        settled, _ = self._jobs()
        self.assertEqual([(r["id"], "ended" in r) for r in settled], [("tts/aaaa0001", True)])

    def test_the_text_of_a_finished_render_never_reaches_the_wall(self):
        self._row("ffff2222-x", "done", engine="kokoro", model="kokoro", picked_ago=50,
                  completed_ago=5, text="Mein Geheimnis 4711")
        out, _ = self._jobs()
        self.assertEqual(len(out), 1)
        self.assertNotIn("4711", json.dumps(out))

    def test_the_text_a_person_asked_for_never_reaches_the_wall(self):
        self._row("ffff1111-x", "processing", engine="kokoro", picked_ago=5, text="Mein Geheimnis 4711")
        out, _ = self._jobs()
        self.assertNotIn("4711", json.dumps(out))

    def test_a_db_that_refuses_to_be_read_is_loud(self):
        with open(self.db, "wb") as fh:
            fh.write(b"this is not a database")
        out, deg = self._jobs()
        self.assertEqual(out, [])
        self.assertTrue(any("tts queue unreadable" in x for x in deg), deg)

    # -- a spoken answer's `speak` station, filled from its render ([[hub-oai-speak-stage]]) --

    def _speak(self):
        """The station as obsidianai_jobs builds it for a processing speech job."""
        return {"name": "speak", "st": "on", "since": self.NOW - 50}

    def _one(self, act, claimed_ago=1000):
        """A `renders` entry: the claim (well before every render these tests write, unless a
        test says otherwise) and the walk — here the station alone."""
        return (self.NOW - claimed_ago, [act])

    def test_a_speak_station_counts_its_renders_pieces_and_the_card_lane_still_draws(self):
        self._row("aaaa5555-x", "processing", target="ephemeral", engine="higgs", picked_ago=90,
                  filename="speak_reply-j3")
        self._progress(job={"chunk": 3, "chunks": 22, "waiting_for_card": False,
                            "running_since": self.NOW - 60})
        act = self._speak()
        (lane,), deg = self._jobs({"speak_reply-j3": self._one(act)})
        self.assertEqual(deg, [])
        self.assertEqual(act, {"name": "speak", "st": "on", "since": self.NOW - 60, "k": 3, "n": 22})
        self.assertEqual((lane["label"], lane["acts"][2]["k"], lane["acts"][2]["n"]),
                         ("tts · ephemeral · higgs", 3, 22))

    def test_a_speak_station_waits_behind_another_render_at_the_portal(self):
        self._row("aaaa6666-x", "processing", engine="higgs", picked_ago=30)        # the briefing
        self._row("aaaa7777-x", "pending", target="ephemeral", model="higgs", created_ago=20,
                  filename="speak_reply-j4")
        self._progress(job={"chunk": 5, "chunks": 33, "waiting_for_card": False,
                            "running_since": self.NOW - 25})
        act = self._speak()
        self._jobs({"speak_reply-j4": self._one(act)})
        self.assertEqual(act, {"name": "speak", "st": "wait", "since": self.NOW - 20})

    def test_a_speak_station_waiting_for_the_card_says_how_many_are_ahead(self):
        self._row("aaaa8888-x", "processing", target="ephemeral", engine="higgs", picked_ago=400,
                  filename="speak_reply-j5")
        self._progress(job={"chunk": 0, "chunks": None, "waiting_for_card": True,
                            "card_queue_ahead": 1, "waiting_since": self.NOW - 390})
        act = self._speak()
        self._jobs({"speak_reply-j5": self._one(act)})
        self.assertEqual(act, {"name": "speak", "st": "wait", "since": self.NOW - 390,
                               "card_wait": 1})

    def test_a_rendered_answer_is_full_while_its_audio_reaches_the_room(self):
        """Once the engine has answered, the portal shapes the artifact, the worker fetches it
        and the backend posts it: the station is full and `post` names what is left. A row the
        portal has finished draws no lane of its own, and still fills its station."""
        self._row("aaaa9999-x", "processing", target="ephemeral", engine="higgs", picked_ago=200,
                  filename="speak_reply-j6")
        self._row("bbbb9999-x", "done", target="ephemeral", engine="higgs", picked_ago=100,
                  filename="speak_reply-j7")
        self._progress(job=None, last={"finished": self.NOW - 3, "chunks": 22,
                                       "running_since": self.NOW - 190})
        engine_done, portal_done = self._speak(), self._speak()
        out, _ = self._jobs({"speak_reply-j6": self._one(engine_done), "speak_reply-j7": self._one(portal_done)})
        self.assertEqual((engine_done["k"], engine_done["n"], engine_done["post"]), (22, 22, "posting"))
        self.assertEqual((portal_done["st"], portal_done["p"], portal_done["post"]), ("on", 1.0, "posting"))
        self.assertEqual([r["id"] for r in out], ["tts/aaaa9999"])

    def test_the_newest_render_of_a_name_is_the_one_its_station_reads(self):
        """A worker restart mid-render requeues the speech job, and it submits again under the
        SAME name while the first render still holds the card (ADR-0087's consequences): the
        station follows the new submission — queued behind its own ghost — and the card's
        lanes show both."""
        self._row("cccc5555-x", "processing", target="ephemeral", engine="higgs", created_ago=130,
                  picked_ago=120, filename="speak_reply-j8")
        self._row("cccc6666-x", "pending", target="ephemeral", model="higgs", created_ago=10,
                  filename="speak_reply-j8")
        self._progress(job={"chunk": 4, "chunks": 22, "waiting_for_card": False,
                            "running_since": self.NOW - 110})
        act = self._speak()
        out, _ = self._jobs({"speak_reply-j8": self._one(act)})
        self.assertEqual((act["st"], act["since"], "k" in act), ("wait", self.NOW - 10, False))
        self.assertEqual([r["id"] for r in out], ["tts/cccc5555", "tts/cccc6666"])

    def test_no_render_yet_or_a_failed_one_leaves_the_station_as_built(self):
        self._row("dddd5555-x", "failed", target="ephemeral", engine="higgs", picked_ago=30,
                  filename="speak_reply-j9")
        unsent, failed = self._speak(), self._speak()
        out, deg = self._jobs({"speak_reply-nothing": self._one(unsent), "speak_reply-j9": self._one(failed)})
        self.assertEqual((unsent, failed, out, deg), (self._speak(), self._speak(), [], []))

    def test_a_quiet_progress_file_is_named_once_though_two_things_read_it(self):
        self._row("eeee5555-x", "processing", target="ephemeral", engine="higgs", picked_ago=900,
                  filename="speak_reply-ja")
        self._progress(job={"chunk": 2, "chunks": 9, "waiting_for_card": False,
                            "running_since": self.NOW - 890}, updated_ago=hs.TTS_STALE_S + 60)
        act = self._speak()
        _, deg = self._jobs({"speak_reply-ja": self._one(act)})
        self.assertEqual(sum("tts engine progress stale" in x for x in deg), 1, deg)
        self.assertEqual((act["k"], act["n"]), (2, 9))

    def test_a_render_found_by_name_carries_nothing_a_person_said(self):
        self._row("ffff5555-x", "processing", target="ephemeral", engine="higgs", picked_ago=5,
                  text="Mein Geheimnis 4711", filename="speak_reply-jb")
        self._progress(job={"chunk": 1, "chunks": 3, "waiting_for_card": False,
                            "running_since": self.NOW - 4})
        act = self._speak()
        out, _ = self._jobs({"speak_reply-jb": self._one(act)})
        self.assertNotIn("4711", json.dumps([out, act]))

    # -- the morning briefing's reading ([[hub-briefing-speak-stage]]) --

    def _briefing(self, claimed_ago=600):
        """A running briefing's walk as obsidianai_jobs hands it out: the Claude work on, the
        reading waiting — and the claim of THIS attempt."""
        return (self.NOW - claimed_ago,
                [{"name": "briefing", "st": "on", "since": self.NOW - claimed_ago},
                 {"name": "speak", "st": "wait"}])

    def test_a_briefing_hands_its_walk_to_the_card_once_its_render_exists(self):
        self._row("bbbb7777-x", "processing", target="briefing", engine="higgs", created_ago=300,
                  picked_ago=290, filename="2026-09-16_morning-briefing")
        self._progress(job={"chunk": 5, "chunks": 33, "waiting_for_card": False,
                            "running_since": self.NOW - 280})
        entry = self._briefing()
        (lane,), deg = self._jobs({"2026-09-16_morning-briefing": entry})
        self.assertEqual(deg, [])
        self.assertEqual(entry[1], [
            {"name": "briefing", "st": "done", "since": self.NOW - 600},
            {"name": "speak", "st": "on", "since": self.NOW - 280, "k": 5, "n": 33}])
        self.assertEqual((lane["label"], lane["acts"][2]["k"]), ("tts · briefing · higgs", 5))

    def test_a_briefing_retry_never_reads_an_earlier_attempts_render(self):
        """The render is named by the report's DATE, so a re-run after a failure shares the
        name with whatever an earlier attempt left at the portal: a render created before THIS
        attempt was claimed is not its render, and the Claude work is still what is running."""
        self._row("cccc7777-x", "done", target="briefing", engine="higgs", created_ago=4000,
                  picked_ago=3990, filename="2026-09-16_morning-briefing")
        entry = self._briefing(claimed_ago=600)
        out, deg = self._jobs({"2026-09-16_morning-briefing": entry})
        self.assertEqual((out, deg), ([], []))
        self.assertEqual(entry, self._briefing(claimed_ago=600))

    def test_a_briefing_render_queued_at_the_portal_hands_over_still_waiting(self):
        self._row("dddd7777-x", "processing", target="ephemeral", engine="higgs", created_ago=200,
                  picked_ago=190, filename="speak_reply-jz")                   # an answer, reading
        self._row("eeee7777-x", "pending", target="briefing", model=None, created_ago=40,
                  filename="2026-09-16_morning-briefing")
        self._progress(job={"chunk": 2, "chunks": 13, "waiting_for_card": False,
                            "running_since": self.NOW - 180})
        entry = self._briefing()
        self._jobs({"2026-09-16_morning-briefing": entry})
        self.assertEqual(entry[1], [
            {"name": "briefing", "st": "done", "since": self.NOW - 600},
            {"name": "speak", "st": "wait", "since": self.NOW - 40}])

    def test_snapshot_draws_the_briefing_handing_over_to_its_render(self):
        """The briefing's join through the REAL snapshot(): the date comes out of the job's own
        payload, and the claim guard compares the obsidianai stamp with the portal's."""
        import sqlite3
        import time as _time
        from datetime import datetime, timezone
        now = int(_time.time())
        stamp = lambda ago: datetime.fromtimestamp(now - ago, timezone.utc).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            oai = _oai_db(self, tmp, [
                ("b1", "cbrief", None, "briefing_assemble", "processing", stamp(700), stamp(690),
                 "briefing")])
            con = sqlite3.connect(oai)
            con.execute("UPDATE jobs SET payload = ? WHERE id = 'b1'",
                        (json.dumps({"date": "2026-09-16", "job_file": "x.json"}),))
            con.commit()
            con.close()
            con = sqlite3.connect(self.db)
            con.execute("INSERT INTO jobs (id, status, target, payload, created_at, picked_up_at, "
                        "engine) VALUES ('ffff7777-x', 'processing', 'briefing', ?, ?, ?, 'higgs')",
                        (json.dumps({"text": "zqxj-briefing-words", "filename": "2026-09-16_morning-briefing"}),
                         stamp(120), stamp(118)))
            con.commit()
            con.close()
            with open(self.state, "w") as fh:
                json.dump({"schema": "tts-engine/v1", "updated": now, "last": None, "engine": {},
                           "job": {"chunk": 9, "chunks": 33, "waiting_for_card": False,
                                   "running_since": now - 100}}, fh)
            with mock.patch.object(hs, "OBSIDIANAI_DB", oai), \
                 mock.patch.object(hs, "TTS_DB", self.db), \
                 mock.patch.object(hs, "TTS_ENGINE_STATE", self.state):
                snap = hs.snapshot(os.path.join(tmp, "latest.json"))
        (row,) = snap["obsidianai"]["jobs"]
        self.assertEqual((row["key"], [(a["name"], a["st"], a.get("k"), a.get("n"))
                                       for a in row["acts"]]),
                         ("job:b1", [("briefing", "done", None, None), ("speak", "on", 9, 33)]))
        self.assertNotIn("zqxj-briefing-words", json.dumps(snap))

    def test_snapshot_draws_a_spoken_answer_once_and_fills_it_from_the_card(self):
        """Drives the REAL snapshot() with both queues and the engine's file faked at their
        boundaries: the join is snapshot()'s own order, and a crash in this fast lane is
        invisible on the wall — the previous file keeps being served."""
        import time as _time
        now = int(_time.time())
        with tempfile.TemporaryDirectory() as tmp:
            oai = _oai_db(self, tmp, [
                ("j1", "c1", "m1", "transcribe", "done", "2026-08-12T10:00:00+00:00",
                 "2026-08-12T10:00:01+00:00", "daily"),
                ("j2", "c1", "m1", "ask_claude", "done", "2026-08-12T10:00:30+00:00",
                 "2026-08-12T10:00:31+00:00", "daily"),
                ("j3", "c1", "m1", "speak_reply", "processing", "2026-08-12T10:01:10+00:00",
                 "2026-08-12T10:01:11+00:00", "daily"),
            ], tts=1)
            self._rewritten(oai, "j3", "2026-08-12T10:01:11+00:00")
            self._row("abcd1234-x", "processing", target="ephemeral", engine="higgs",
                      picked_ago=90, filename="speak_reply-j3")
            with open(self.state, "w") as fh:
                json.dump({"schema": "tts-engine/v1", "updated": now, "last": None, "engine": {},
                           "job": {"chunk": 7, "chunks": 22, "waiting_for_card": False,
                                   "running_since": now - 60}}, fh)
            with mock.patch.object(hs, "OBSIDIANAI_DB", oai), \
                 mock.patch.object(hs, "OBSIDIANAI_REWRITES", _rewrites_beside(oai)), \
                 mock.patch.object(hs, "TTS_DB", self.db), \
                 mock.patch.object(hs, "TTS_ENGINE_STATE", self.state):
                snap = hs.snapshot(os.path.join(tmp, "latest.json"))
        (row,) = snap["obsidianai"]["jobs"]
        self.assertEqual([(a["name"], a["st"], a.get("k"), a.get("n")) for a in row["acts"]],
                         [("transcribe", "done", None, None), ("reply", "done", None, None),
                          ("rewrite", "done", None, None), ("speak", "on", 7, 22)])
        self.assertEqual([(j["id"], j["acts"][2]["k"]) for j in snap["jobs"]
                          if str(j.get("id", "")).startswith("tts/")], [("tts/abcd1234", 7)])
        self.assertEqual([x for x in snap["degraded"] if "tts" in x or "obsidianai" in x], [])

    @staticmethod
    def _rewritten(oai, jid, claim, read=None, ended=True):
        """The reading's rewrite on record, as the worker's own module writes it: begun a second
        after the claim, ended twelve seconds later (the median on msa2) — or not yet."""
        from datetime import datetime as _dt
        rr = _rewrite_record()
        at = _dt.fromisoformat(claim).timestamp()
        rr.began(jid, path=_rewrites_beside(oai), now=at + 1)
        if ended:
            rr.ended(jid, read or rr.LISTENING, path=_rewrites_beside(oai), now=at + 13)

    def test_once_its_render_runs_a_reading_read_as_written_keeps_its_yellow_rewrite(self):
        """[[hub-oai-listening-stage]], through the REAL snapshot(): once the render exists every
        station before `speak` is ticked, and a rewrite that failed — the answer read as written —
        stays yellow. A rewrite whose record never says it ended is ticked by the render too: the
        handler submits only after the rewrite."""
        import time as _time
        now = int(_time.time())
        for label, ended, want in (
                ("read as written", True, {"name": "rewrite", "st": "done", "warn": "read as written"}),
                ("its end never on record", False, {"name": "rewrite", "st": "done", "since": None})):
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                oai = _oai_db(self, tmp, [
                    ("j2", "c1", "m1", "ask_claude", "done", "2026-08-12T10:00:30+00:00",
                     "2026-08-12T10:00:31+00:00", "daily"),
                    ("j3", "c1", "m1", "speak_reply", "processing", "2026-08-12T10:01:10+00:00",
                     "2026-08-12T10:01:11+00:00", "daily"),
                ], tts=1)
                self._rewritten(oai, "j3", "2026-08-12T10:01:11+00:00", read="as written",
                                ended=ended)
                import sqlite3
                con = sqlite3.connect(self.db)          # one portal per test, not per subtest
                con.execute("DELETE FROM jobs")
                con.commit()
                con.close()
                self._row("abcd1234-x", "processing", target="ephemeral", engine="higgs",
                          picked_ago=90, filename="speak_reply-j3")
                with open(self.state, "w") as fh:
                    json.dump({"schema": "tts-engine/v1", "updated": now, "last": None,
                               "engine": {}, "job": {"chunk": 7, "chunks": 22,
                                                     "waiting_for_card": False,
                                                     "running_since": now - 60}}, fh)
                with mock.patch.object(hs, "OBSIDIANAI_DB", oai), \
                     mock.patch.object(hs, "OBSIDIANAI_REWRITES", _rewrites_beside(oai)), \
                     mock.patch.object(hs, "TTS_DB", self.db), \
                     mock.patch.object(hs, "TTS_ENGINE_STATE", self.state):
                    snap = hs.snapshot(os.path.join(tmp, "latest.json"))
                (row,) = snap["obsidianai"]["jobs"]
                rewrite = dict(row["acts"][1])
                if "since" in want:
                    rewrite["since"] = None          # began a second after a claim in August
                self.assertEqual(rewrite, want)
                self.assertEqual((row["acts"][2]["st"], row["acts"][2].get("k")), ("on", 7))

    def test_snapshot_draws_a_held_turns_reading_beside_its_open_reply(self):
        """[[hub-oai-two-answers-one-turn]], through the REAL snapshot(): a run held open by a
        command it left running while its first answer is read aloud is ONE row — the reply
        still lit, and `speak` filled from the card as the reading's own render goes. The render
        marks the stations before `speak` done in its own job's walk, and that must not reach a
        reply that is still running."""
        import time as _time
        now = int(_time.time())
        with tempfile.TemporaryDirectory() as tmp:
            oai = _oai_db(self, tmp, [
                ("j2", "c1", "m1", "ask_claude", "processing", "2026-08-12T10:00:30+00:00",
                 "2026-08-12T10:00:31+00:00", "daily"),
                ("j3", "c1", "m1", "speak_reply", "processing", "2026-08-12T10:01:10+00:00",
                 "2026-08-12T10:01:11+00:00", "daily"),
            ], tts=1)
            self._rewritten(oai, "j3", "2026-08-12T10:01:11+00:00")
            self._row("abcd1234-x", "processing", target="ephemeral", engine="higgs",
                      picked_ago=90, filename="speak_reply-j3")
            with open(self.state, "w") as fh:
                json.dump({"schema": "tts-engine/v1", "updated": now, "last": None, "engine": {},
                           "job": {"chunk": 7, "chunks": 22, "waiting_for_card": False,
                                   "running_since": now - 60}}, fh)
            with mock.patch.object(hs, "OBSIDIANAI_DB", oai), \
                 mock.patch.object(hs, "OBSIDIANAI_REWRITES", _rewrites_beside(oai)), \
                 mock.patch.object(hs, "TTS_DB", self.db), \
                 mock.patch.object(hs, "TTS_ENGINE_STATE", self.state):
                snap = hs.snapshot(os.path.join(tmp, "latest.json"))
        (row,) = snap["obsidianai"]["jobs"]
        self.assertEqual([(a["name"], a["st"], a.get("k"), a.get("n")) for a in row["acts"]],
                         [("reply", "on", None, None), ("rewrite", "done", None, None),
                          ("speak", "on", 7, 22)])
        self.assertEqual((row["key"], row["lane"]), ("c1:m1", "claude"))
        self.assertEqual([j["id"] for j in snap["jobs"] if str(j.get("id", "")).startswith("tts/")],
                         ["tts/abcd1234"])
        self.assertEqual([x for x in snap["degraded"] if "tts" in x or "obsidianai" in x], [])


class TestGpuHolderAddress(unittest.TestCase):
    def test_the_walk_reads_the_constant_at_CALL_time(self):
        """`bdf: str = GPU_BDF` would freeze the address at import.

        The module constant is the estate's one name for the card. A default argument
        snapshots it, so moving the card (a new slot, a second GPU) would change every
        other read and leave the holder walk matching the old address — with no error,
        just an empty holder list, which reads exactly like "nothing is using it".
        """
        with mock.patch.object(hs, "GPU_BDF", "0000:99:00.0"), \
             mock.patch("os.listdir", return_value=[]):
            hs.gpu_holders()  # must not raise
        import inspect
        default = inspect.signature(hs.gpu_holders).parameters["bdf"].default
        self.assertIsNone(default, "the address must not be bound as a default argument")


class TestBackupProgress(unittest.TestCase):
    """How far a backup is ([[kopia-backup-progress]]): what each job writes through
    kopia-snapshot (estate-lib's kopia-snapshot.sh), read the way the wall gets it. Lines are kopia
    0.23.1's own, taken from a sandbox repository on 2026-12-02; the gate's kopia-progress check
    holds KOPIA_LINE to the line the hosts' kopia really prints, and these pin what is read of it."""

    T = 1796240000          # the unit's `since`, systemd's record of this run's start

    # -- kopia's line
    def test_the_last_whole_line_is_read_whatever_its_spinner_or_tail(self):
        cases = {
            " | 1 hashing, 0 hashed (2 B), 0 cached (0 B), uploaded 0 B, estimating...": 0,
            " * 0 hashing, 41 hashed (90 KB), 2971 cached (5.9 MB), uploaded 202 B, estimating...   ": 3012,
            " \\ 12 hashing, 961 hashed (1.9 MB), 0 cached (0 B), uploaded 202 B, estimating...": 961,
            " / 8 hashing, 120 hashed (1.2 GB), 214091 cached (912.3 GB), uploaded 15.3 MB, "
            "estimated 1.8 TB (51.2%) 1m53s left": 214211,
            " - 0 hashing, 5 hashed (1 KB), 10 cached (2 KB), uploaded 3 KB (2 fatal errors) "
            "(1 errors ignored), estimating...": 15,
        }
        for line, done in cases.items():
            self.assertEqual(hs.kopia_done("\r" + line), done, line)

    def test_a_log_line_glued_to_the_end_changes_nothing(self):
        # kopia's console log shares stderr with no regard for the line, so a warning can follow it
        # on the same terminal line.
        tail = " / 3 hashing, 10 hashed (1 KB), 20 cached (2 KB), uploaded 5 B, estimating...WARN x"
        self.assertEqual(hs.kopia_done(tail), 30)

    def test_the_newest_line_wins_and_a_cut_first_piece_is_no_line(self):
        tail = ("ing, 9 hashed (1 KB), 9 cached (1 KB), uploaded 1 B, estimating..."
                "\r | 0 hashing, 1 hashed (1 KB), 2 cached (1 KB), uploaded 1 B, estimating..."
                "\r / 0 hashing, 4 hashed (1 KB), 5 cached (1 KB), uploaded 1 B, estimating..."
                "\nCreated snapshot with root k1 and ID 2 in 1s\n")
        self.assertEqual(hs.kopia_done(tail), 9)
        self.assertIsNone(hs.kopia_done("ing, 9 hashed (1 KB), 9 cached (1 KB), uploaded 1 B"))
        self.assertIsNone(hs.kopia_done("Snapshotting root@nas:/tank/nextcloud ...\n"))
        # a line kopia might print one day in other words is no line — the gate reds first
        self.assertIsNone(hs.kopia_done(" | 1 hashing, 2 hashed, 3 cached, uploaded 4 B"))

    # -- a job's words
    def _dirs(self):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", d]))
        local, nas = os.path.join(d, "run"), os.path.join(d, "tank")
        os.makedirs(local)
        os.makedirs(nas)
        # forgebee's door, a loopback port nothing listens on unless a test stands one up there
        # (_forgebee): no test reaches the real box.
        for name, value in (("KOPIA_PROGRESS", local), ("NAS_KOPIA_PROGRESS", nas),
                            ("FORGEBEE_KOPIA_PROGRESS", "http://127.0.0.1:9")):
            patcher = mock.patch.object(hs, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return local, nas

    def _state(self, where, job, at, step, **extra):
        state = {"schema": "kopia-progress/v1", "job": job, "host": "msa2", "at": at, "step": step}
        state.update(extra)
        with open(os.path.join(where, f"{job}.json"), "w") as fh:
            json.dump(state, fh)

    def _log(self, where, job, *lines):
        with open(os.path.join(where, f"{job}.log"), "w") as fh:
            fh.write("Snapshotting root@x:/y ...\n" + "".join("\r" + ln for ln in lines))

    LINE = " / 2 hashing, {h} hashed (1 MB), {c} cached (1 GB), uploaded 1 MB, estimating..."

    def test_nothing_said_yet_or_said_by_an_earlier_run_is_nothing(self):
        local, _ = self._dirs()
        degraded = []
        self.assertEqual(hs.backup_reading("gitlab", self.T, degraded, now=self.T + 3), {})
        self._state(local, "gitlab", self.T - 3600, "start")     # last night's last word
        self.assertEqual(hs.backup_reading("gitlab", self.T, degraded, now=self.T + 3), {})
        self.assertEqual(hs.backup_reading("gitlab", None, degraded, now=self.T + 3), {})
        self.assertEqual(degraded, [])

    def test_each_step_says_itself(self):
        local, _ = self._dirs()
        for step in ("ask", "stop", "start"):
            self._state(local, "gitlab", self.T + 1, step)
            self.assertEqual(hs.backup_reading("gitlab", self.T, [], now=self.T + 2), {"step": step})
        self._state(local, "gatus", self.T + 1, "away", box="wallbee")
        self.assertEqual(hs.backup_reading("gatus", self.T, [], now=self.T + 2),
                         {"step": "away", "host": "wallbee"})

    def test_a_snapshot_says_where_it_is_and_how_far(self):
        local, _ = self._dirs()
        self._state(local, "nextcloud", self.T + 4, "snapshot", path="/var/lib/nextcloud",
                    part=1, parts=2, before=30919)
        self._log(local, "nextcloud", self.LINE.format(h=10, c=100), self.LINE.format(h=19, c=15441))
        degraded = []
        got = hs.backup_reading("nextcloud", self.T, degraded, now=self.T + 6)
        self.assertEqual(got, {"step": "snapshot", "host": "msa2", "path": "/var/lib/nextcloud",
                               "part": 1, "parts": 2, "before": 30919, "done": 15460,
                               "p": round(15460 / 30919, 4)})
        self.assertEqual(degraded, [])

    def test_a_tree_that_grew_fills_to_one_and_no_further(self):
        local, _ = self._dirs()
        self._state(local, "craig", self.T + 1, "snapshot", path="/var/lib/craig", part=1,
                    parts=1, before=100)
        self._log(local, "craig", self.LINE.format(h=7, c=100))
        self.assertEqual(hs.backup_reading("craig", self.T, [], now=self.T + 9)["p"], 1.0)

    def test_no_snapshot_before_is_counted_and_measured_against_nothing(self):
        local, _ = self._dirs()
        self._state(local, "craig", self.T + 1, "snapshot", path="/var/lib/craig", part=1,
                    parts=1, before=None)
        self._log(local, "craig", self.LINE.format(h=7, c=0))
        degraded = []
        got = hs.backup_reading("craig", self.T, degraded, now=self.T + 9)
        self.assertEqual(got["done"], 7)
        self.assertNotIn("p", got)
        self.assertNotIn("unread", got)
        self.assertEqual(degraded, [])

    def test_a_count_before_that_could_not_be_had_is_unread_and_named(self):
        local, _ = self._dirs()
        self._state(local, "craig", self.T + 1, "snapshot", path="/var/lib/craig", part=1,
                    parts=1, before=None, unread="the snapshot before could not be listed")
        self._log(local, "craig", self.LINE.format(h=7, c=0))
        degraded = []
        got = hs.backup_reading("craig", self.T, degraded, now=self.T + 9)
        self.assertEqual(got["unread"], "the snapshot before could not be listed")
        self.assertNotIn("p", got)
        self.assertEqual(degraded, ["backup craig: the snapshot before could not be listed"])

    def test_a_snapshot_with_no_line_yet_waits_then_is_unread(self):
        local, _ = self._dirs()
        self._state(local, "gitlab", self.T + 1, "snapshot", path="/var/lib/gitlab", part=1,
                    parts=2, before=10)
        self._log(local, "gitlab")                      # "Snapshotting …" and nothing yet
        degraded = []
        young = hs.backup_reading("gitlab", self.T, degraded, now=self.T + 20)
        self.assertNotIn("unread", young)
        self.assertNotIn("done", young)
        self.assertEqual(degraded, [])
        old = hs.backup_reading("gitlab", self.T, degraded, now=self.T + 1 + hs.KOPIA_SILENT_S + 1)
        self.assertEqual(old["unread"], "kopia's progress line not understood")
        self.assertEqual(degraded, [f"backup gitlab: kopia's progress line not understood in "
                                    f"{hs.KOPIA_SILENT_S} s"])
        os.remove(os.path.join(local, "gitlab.log"))
        degraded = []
        gone = hs.backup_reading("gitlab", self.T, degraded, now=self.T + 1 + hs.KOPIA_SILENT_S + 1)
        self.assertEqual(gone["unread"], "no progress written")

    def test_a_state_that_is_not_one_is_unread_and_named(self):
        local, _ = self._dirs()
        with open(os.path.join(local, "gitlab.json"), "w") as fh:
            fh.write('{"schema": "kopia-progress/v0", "job": "gitlab", "at": 1, "step": "stop"}')
        degraded = []
        self.assertEqual(hs.backup_reading("gitlab", self.T, degraded, now=self.T),
                         {"unread": "step not a state this collector reads"})
        self.assertEqual(degraded, ["backup gitlab: its step is not a state this collector reads"])
        with open(os.path.join(local, "gitlab.json"), "w") as fh:
            fh.write("{half")
        self.assertEqual(hs.backup_reading("gitlab", self.T, [], now=self.T),
                         {"unread": "step not JSON"})

    def test_away_on_nas_reads_through_to_nas_snapshot(self):
        local, nas = self._dirs()
        self._state(local, "nextcloud", self.T + 5, "away", box="nas")
        degraded = []
        # nas has not begun: last night's word is older than msa2's hand-over
        self._state(nas, "nextcloud", self.T - 86000, "snapshot", host="nas", path="/tank/nextcloud",
                    part=2, parts=2, before=326730)
        self.assertEqual(hs.backup_reading("nextcloud", self.T, degraded, now=self.T + 6),
                         {"step": "away", "host": "nas"})
        # nas's own snapshot, begun after the hand-over, read off the mount
        self._state(nas, "nextcloud", self.T + 6, "snapshot", host="nas", path="/tank/nextcloud",
                    part=2, parts=2, before=326730)
        self._log(nas, "nextcloud", self.LINE.format(h=3, c=140209))
        got = hs.backup_reading("nextcloud", self.T, degraded, now=self.T + 60)
        self.assertEqual(got, {"step": "snapshot", "host": "nas", "path": "/tank/nextcloud",
                               "part": 2, "parts": 2, "before": 326730, "done": 140212,
                               "p": round(140212 / 326730, 4)})
        self.assertEqual(degraded, [])

    def test_away_on_nas_with_nothing_there_yet_is_away(self):
        local, _ = self._dirs()
        self._state(local, "tts", self.T + 2, "away", box="nas")
        self.assertEqual(hs.backup_reading("tts", self.T, [], now=self.T + 3),
                         {"step": "away", "host": "nas"})

    def test_a_frozen_tank_is_unread_never_a_number(self):
        local, _ = self._dirs()
        self._state(local, "nextcloud", self.T + 5, "away", box="nas")

        def frozen(cmd, timeout):
            raise subprocess.TimeoutExpired(cmd, timeout)
        degraded = []
        with mock.patch.object(hs, "_run_bytes", side_effect=frozen):
            got = hs.backup_reading("nextcloud", self.T, degraded, now=self.T + 9)
        self.assertEqual(got, {"step": "away", "host": "nas",
                               "unread": "nas's step unreadable (tank frozen?)"})
        self.assertEqual(degraded, ["backup nextcloud: nas's step is unreadable (tank frozen?)"])

    def test_a_nas_log_that_cannot_be_read_is_unread(self):
        local, nas = self._dirs()
        self._state(local, "gitlab", self.T + 5, "away", box="nas")
        self._state(nas, "gitlab", self.T + 6, "snapshot", host="nas", path="/tank/gitlab",
                    part=2, parts=2, before=11124)
        real = hs._run_bytes

        def log_frozen(cmd, timeout):
            if cmd[0] == "tail":
                raise subprocess.TimeoutExpired(cmd, timeout)
            return real(cmd, timeout)
        degraded = []
        with mock.patch.object(hs, "_run_bytes", side_effect=log_frozen):
            got = hs.backup_reading("gitlab", self.T, degraded, now=self.T + 9)
        self.assertEqual(got["unread"], "progress unreadable (tank frozen?)")
        self.assertNotIn("p", got)
        self.assertEqual(degraded, ["backup gitlab: kopia's progress unreadable (tank frozen?)"])

    # -- forgebee's half, over its door
    def _forgebee(self, status=None, whole=False):
        """A stand-in for forgebee's door (forgebee repo modules/kopia-progress-server.py) on this
        box's loopback: a job's state whole, its log's last 4 KiB — or the whole log, `whole` — 404
        for a file not there and 500 for one it cannot read; or `status` for every answer. -> the
        folder it serves, and what it was asked, in order."""
        import http.server
        import threading
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", d]))
        asked = []

        class Door(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                asked.append(self.path)
                if status:
                    self.send_error(status)
                    return
                try:
                    with open(os.path.join(d, self.path.lstrip("/")), "rb") as fh:
                        body = fh.read()
                except FileNotFoundError:
                    self.send_error(404)
                    return
                except OSError:
                    self.send_error(500)
                    return
                if self.path.endswith(".log") and not whole:
                    body = body[-4096:]
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Door)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        patcher = mock.patch.object(hs, "FORGEBEE_KOPIA_PROGRESS",
                                    f"http://127.0.0.1:{httpd.server_address[1]}")
        patcher.start()
        self.addCleanup(patcher.stop)
        return d, asked

    def test_away_on_forgebee_reads_through_to_its_snapshot(self):
        local, _ = self._dirs()
        door, asked = self._forgebee()
        self._state(local, "forge", self.T + 5, "away", box="forgebee")
        self._state(door, "forge", self.T + 6, "snapshot", host="forgebee", path="/var/lib/gitlab",
                    part=2, parts=3, before=77696)
        self._log(door, "forge", self.LINE.format(h=12, c=40000))
        degraded = []
        got = hs.backup_reading("forge", self.T, degraded, now=self.T + 30)
        self.assertEqual(got, {"step": "snapshot", "host": "forgebee", "path": "/var/lib/gitlab",
                               "part": 2, "parts": 3, "before": 77696, "done": 40012,
                               "p": round(40012 / 77696, 4)})
        self.assertEqual(degraded, [])
        self.assertEqual(asked, ["/forge.json", "/forge.log"])

    def test_a_longer_forgebee_log_than_the_door_sends_is_read_for_its_last_line(self):
        # forgebee's door sends a log's last 4 KiB; an answer of more, under the bound, still counts
        # by its last whole line.
        local, _ = self._dirs()
        door, _ = self._forgebee(whole=True)
        self._state(local, "forge", self.T + 5, "away", box="forgebee")
        self._state(door, "forge", self.T + 6, "snapshot", host="forgebee", path="/var/lib/gitlab",
                    part=2, parts=3, before=77696)
        self._log(door, "forge", *[self.LINE.format(h=i, c=i) for i in range(1, 400)])
        self.assertEqual(hs.backup_reading("forge", self.T, [], now=self.T + 90)["done"], 2 * 399)

    def test_an_answer_larger_than_the_door_sends_is_unread_never_its_head(self):
        # Read from its head, a long log's oldest lines would count as how far the snapshot is now.
        local, _ = self._dirs()
        door, _ = self._forgebee(whole=True)
        self._state(local, "forge", self.T + 5, "away", box="forgebee")
        self._state(door, "forge", self.T + 6, "snapshot", host="forgebee", path="/var/lib/gitlab",
                    part=2, parts=3, before=77696)
        self._log(door, "forge", *[self.LINE.format(h=i, c=i) for i in range(1, 2000)])
        self.assertGreater(os.path.getsize(os.path.join(door, "forge.log")), hs.BOX_READ_MAX_B)
        degraded = []
        got = hs.backup_reading("forge", self.T, degraded, now=self.T + 90)
        self.assertEqual(got["unread"], "progress unreadable (an answer larger than any the door sends)")
        self.assertNotIn("done", got)
        self.assertEqual(degraded, ["backup forge: kopia's progress unreadable "
                                    "(an answer larger than any the door sends)"])

    def test_forgebee_says_its_own_stop_and_start(self):
        local, _ = self._dirs()
        door, _ = self._forgebee()
        self._state(local, "forge", self.T + 2, "away", box="forgebee")
        for step in ("stop", "start"):
            self._state(door, "forge", self.T + 9, step, host="forgebee")
            self.assertEqual(hs.backup_reading("forge", self.T, [], now=self.T + 10),
                             {"step": step, "host": "forgebee"})

    def test_forgebee_not_begun_or_an_earlier_run_is_away(self):
        local, _ = self._dirs()
        door, _ = self._forgebee()
        self._state(local, "forge", self.T + 2, "away", box="forgebee")
        degraded = []
        # nothing there yet: 404
        self.assertEqual(hs.backup_reading("forge", self.T, degraded, now=self.T + 3),
                         {"step": "away", "host": "forgebee"})
        # last night's last word, older than msa2's hand-over
        self._state(door, "forge", self.T - 86000, "start", host="forgebee")
        self.assertEqual(hs.backup_reading("forge", self.T, degraded, now=self.T + 3),
                         {"step": "away", "host": "forgebee"})
        self.assertEqual(degraded, [])

    def test_a_forgebee_that_does_not_answer_is_unread_never_a_number(self):
        import socket
        local, _ = self._dirs()
        self._state(local, "forge", self.T + 2, "away", box="forgebee")
        # refused: a port nothing listens on; silent: one that takes the connection and never answers
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        refused = closed.getsockname()[1]
        closed.close()
        silent = socket.socket()
        silent.bind(("127.0.0.1", 0))
        silent.listen(1)
        self.addCleanup(silent.close)
        want = {"step": "away", "host": "forgebee",
                "unread": "forgebee's step unreadable (forgebee did not answer)"}
        for port in (refused, silent.getsockname()[1]):
            degraded = []
            with mock.patch.object(hs, "FORGEBEE_KOPIA_PROGRESS", f"http://127.0.0.1:{port}"), \
                    mock.patch.object(hs, "BOX_READ_TIMEOUT_S", 0.3):
                self.assertEqual(hs.backup_reading("forge", self.T, degraded, now=self.T + 9), want)
            self.assertEqual(degraded,
                             ["backup forge: forgebee's step is unreadable (forgebee did not answer)"])

    def test_a_forgebee_that_answers_an_error_is_unread(self):
        local, _ = self._dirs()
        self._forgebee(status=500)
        self._state(local, "forge", self.T + 2, "away", box="forgebee")
        degraded = []
        self.assertEqual(hs.backup_reading("forge", self.T, degraded, now=self.T + 9),
                         {"step": "away", "host": "forgebee",
                          "unread": "forgebee's step unreadable (HTTP 500)"})
        self.assertEqual(degraded, ["backup forge: forgebee's step is unreadable (HTTP 500)"])

    def test_a_forgebee_state_that_is_not_one_is_unread(self):
        local, _ = self._dirs()
        door, _ = self._forgebee()
        self._state(local, "forge", self.T + 2, "away", box="forgebee")
        with open(os.path.join(door, "forge.json"), "w") as fh:
            fh.write("{half")
        degraded = []
        self.assertEqual(hs.backup_reading("forge", self.T, degraded, now=self.T + 9),
                         {"step": "away", "host": "forgebee", "unread": "forgebee's step not JSON"})
        self.assertEqual(degraded, ["backup forge: forgebee's step is not JSON"])

    def test_a_forgebee_log_that_cannot_be_had_is_unread(self):
        local, _ = self._dirs()
        door, _ = self._forgebee()
        self._state(local, "forge", self.T + 2, "away", box="forgebee")
        self._state(door, "forge", self.T + 6, "snapshot", host="forgebee", path="/var/lib/gitlab",
                    part=2, parts=3, before=77696)
        os.makedirs(os.path.join(door, "forge.log"))     # the stand-in cannot read it: 500
        degraded = []
        got = hs.backup_reading("forge", self.T, degraded, now=self.T + 9)
        self.assertEqual(got["unread"], "progress unreadable (HTTP 500)")
        self.assertNotIn("p", got)
        self.assertEqual(degraded, ["backup forge: kopia's progress unreadable (HTTP 500)"])

    def test_a_box_whose_half_is_not_read_stays_away_and_is_not_asked(self):
        local, _ = self._dirs()
        _, asked = self._forgebee()
        self._state(local, "gatus", self.T + 2, "away", box="wallbee")
        self.assertEqual(hs.backup_reading("gatus", self.T, [], now=self.T + 3),
                         {"step": "away", "host": "wallbee"})
        self.assertEqual(asked, [])

    def test_only_a_running_backup_row_is_handed_its_words(self):
        local, _ = self._dirs()
        self._state(local, "gitlab", self.T + 1, "stop")
        self._state(local, "matrix", self.T + 1, "stop")
        timers = [
            {"unit": "kopia-backup-gitlab.timer", "activates": "kopia-backup-gitlab.service",
             "running": True, "since": self.T},
            {"unit": "kopia-backup-matrix.timer", "activates": "kopia-backup-matrix.service",
             "running": False},
            {"unit": "fstrim.timer", "activates": "fstrim.service", "running": True,
             "since": self.T},
        ]
        hs.backup_progress(timers, [], now=self.T + 2)
        self.assertEqual(timers[0]["backup"], {"step": "stop"})
        self.assertNotIn("backup", timers[1])
        self.assertNotIn("backup", timers[2])


class TestForgebeeDoorPins(unittest.TestCase):
    """forgebee's door, held equal to the files that open it: the address msa2 pins for the box
    (hosts/msa2/backups.nix, forgebeeMeshIp) and the port its netbird policy opens from msa2
    (netbird/policies.tf, srv_acc_forgebee_backup_tcp). Either moved alone, every backup's read of the
    forge's half times out and the row says unread — so they are compared here, failing rather than
    skipping without the files ($MSA2_BACKUPS_NIX, $NETBIRD_POLICIES_TF)."""

    def read(self, env: str, what: str) -> str:
        path = os.environ.get(env, "")
        self.assertTrue(path and os.path.isfile(path), f"{env} must point at {what}")
        with open(path) as fh:
            return fh.read()

    def test_the_door_is_the_address_msa2_pins_and_the_port_the_policy_opens(self):
        import re
        door = re.fullmatch(r"http://([0-9.]+):(\d+)", hs.FORGEBEE_KOPIA_PROGRESS)
        self.assertIsNotNone(door, "FORGEBEE_KOPIA_PROGRESS moved shape")
        pin = re.search(r'forgebeeMeshIp = "([0-9.]+)";',
                        self.read("MSA2_BACKUPS_NIX", "hosts/msa2/backups.nix"))
        self.assertIsNotNone(pin, "hosts/msa2/backups.nix no longer pins forgebeeMeshIp")
        self.assertEqual(door.group(1), pin.group(1))
        policy = re.search(r'resource "netbird_policy" "srv_acc_forgebee_backup_tcp" \{(.*?)\n\}',
                           self.read("NETBIRD_POLICIES_TF", "netbird/policies.tf"), re.S)
        self.assertIsNotNone(policy, "netbird/policies.tf declares no srv_acc_forgebee_backup_tcp")
        rule = policy.group(1)
        self.assertRegex(rule, r'ports\s*=\s*\["' + door.group(2) + r'"\]')
        self.assertRegex(rule, r"sources\s*=\s*\[netbird_group\.host_msa2\.id\]")
        self.assertRegex(rule, r"destinations\s*=\s*\[netbird_group\.host_forgebee\.id\]")
        self.assertRegex(rule, r"bidirectional\s*=\s*false")
