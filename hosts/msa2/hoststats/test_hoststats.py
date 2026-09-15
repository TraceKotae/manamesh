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


class TestKopiaActive(unittest.TestCase):
    def test_service_type_requested_and_connect_filtered(self):
        # The regression this pins: without --type=service the glob matches the
        # nine always-active kopia-backup-*.timer units and the board showed
        # "backup: craig.timer" around the clock.
        seen = {}

        def fake_run(cmd, timeout):
            seen["cmd"] = cmd
            out = ("kopia-connect.service loaded active exited  Connect\n"
                   "kopia-backup-matrix.service loaded activating start Nightly\n")
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.kopia_active()
        self.assertIn("--type=service", seen["cmd"])
        self.assertEqual(got, ["kopia-backup-matrix.service"])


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
        got = hs.parse_timers(text)
        self.assertEqual(got[0], {"unit": "manamesh-deploy-pull.timer",
                                  "activates": "manamesh-deploy-pull.service",
                                  "next": 1785616800, "last": 1785616500,
                                  "running": False})
        self.assertEqual(got[1]["next"], None)
        self.assertEqual(got[1]["last"], None)

    def test_collector_never_observes_itself_as_running(self):
        # hoststats snapshots from INSIDE its own service run — without the
        # exclusion the wall showed "vitals refresh" pulsing forever.
        def fake_run(cmd, timeout):
            out = ("hoststats.service loaded active running Refresh\n"
                   "nix-gc.service loaded active running GC\n")
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        with mock.patch.object(hs, "_run", side_effect=fake_run):
            got = hs.active_services()
        self.assertEqual(got, {"nix-gc.service"})

    def test_running_flag_lights_while_the_service_is_active(self):
        text = json.dumps([
            {"next": 1785616800000000, "unit": "kopia-backup-matrix.timer",
             "activates": "kopia-backup-matrix.service"},
            {"next": 1785616900000000, "unit": "nix-gc.timer",
             "activates": "nix-gc.service"},
        ])
        got = hs.parse_timers(text, {"kopia-backup-matrix.service", "nginx.service"})
        self.assertTrue(got[0]["running"])
        self.assertFalse(got[1]["running"])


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

    def test_self_reboot_facts_are_relayed_by_name_for_round_two(self):
        # [[press-pi-round-reboot-stages]]: the press's round 2 reads `self_reboot`
        # (the box's promise) and `tried_systems` (its one-try marker) from THIS relay
        # — a box without the module (every Pi until sessions 3/5) relays null, never
        # a ghost, and null reads as "not promised" there.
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


class TestUpdatePressState(unittest.TestCase):
    """The press-state relay is a WHITELIST: a field the run writes reaches the wall
    only if it is named here — so the round-2 object ([[press-arch-round-split]])
    must be, and the run's top-level shape must stay exactly what pressBusy() reads
    (a point with no verdict = a press in flight)."""

    def _relay(self, payload):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            json.dump(payload, open(path, "w"))
            with mock.patch.object(hs, "UPDATE_PRESS_STATE", path):
                return hs.update_press_state()

    def test_round_two_rides_the_relay_and_round_one_verdict_stands(self):
        got = self._relay({"point": "6-done", "verdict": "green", "points": {"6-done": "ok"},
                           "pi_round": {"point": "7-pi-lane", "verdict": None,
                                        "boxes": {"wallpi": {"stage": "downloading"}}},
                           "siblings": {"wallpi": {"gate": {"token_file": "/run/secrets/x"}}},
                           "landed": "abc"})
        self.assertEqual((got["point"], got["verdict"]), ("6-done", "green"))
        self.assertEqual(got["pi_round"]["boxes"]["wallpi"]["stage"], "downloading")
        self.assertNotIn("siblings", got)
        self.assertNotIn("landed", got)

    def test_a_run_without_a_round_relays_null_not_absence(self):
        got = self._relay({"point": "2-resolve", "verdict": None})
        self.assertIn("pi_round", got)
        self.assertIsNone(got["pi_round"])

    def test_absent_or_broken_file_is_none(self):
        with mock.patch.object(hs, "UPDATE_PRESS_STATE", "/nonexistent/state.json"):
            self.assertIsNone(hs.update_press_state())


class TestKestraJobs(unittest.TestCase):
    def _write(self, d, payload, age_s=0):
        path = os.path.join(d, "latest.json")
        json.dump(payload, open(path, "w"))
        if age_s:
            t = os.stat(path).st_mtime - age_s
            os.utime(path, (t, t))
        return path

    def test_fresh_file_relays_running_and_next(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"running": [{"flow": "edgewalk-artifacts"}],
                                   "next": [{"flow": "gmail-sort", "at": 1785645180}],
                                   "degraded": []})
            with mock.patch.object(hs, "KESTRA_STATS", path):
                degraded = []
                got = hs.kestra_jobs(degraded)
            self.assertEqual(got["running"][0]["flow"], "edgewalk-artifacts")
            self.assertEqual(degraded, [])

    def test_stale_file_degrades_and_drops_ghost_jobs(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"running": [{"flow": "ghost"}], "next": []}, age_s=700)
            with mock.patch.object(hs, "KESTRA_STATS", path):
                degraded = []
                got = hs.kestra_jobs(degraded)
            self.assertIsNone(got)
            self.assertTrue(any("stale" in x for x in degraded))

    def test_collector_degraded_notes_propagate(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(d, {"running": [], "next": [],
                                   "degraded": ["curl exit 7"]})
            with mock.patch.object(hs, "KESTRA_STATS", path):
                degraded = []
                got = hs.kestra_jobs(degraded)
            self.assertEqual(got, {"running": [], "next": []})
            self.assertTrue(any("kestra: curl exit 7" in x for x in degraded))

    def test_absent_is_silent(self):
        with mock.patch.object(hs, "KESTRA_STATS", "/nonexistent/x.json"):
            degraded = []
            self.assertIsNone(hs.kestra_jobs(degraded))
            self.assertEqual(degraded, [])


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
            # No duration yet (the moment before `info` arrives): no fraction, no claim.
            wpath = self._whisper_file(tmp, {"file": "audio.wav", "processed_s": 0.0,
                                             "duration_s": None})
            with mock.patch.object(hs, "OBSIDIANAI_DB", db), \
                 mock.patch.object(hs, "WHISPER_STATE", wpath):
                w = hs.whisper_job([])
                out = hs.obsidianai_jobs([], w)
            self.assertNotIn("k", out["jobs"][0]["acts"][0])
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

    def test_the_hold_is_bounded_and_a_chainless_first_link_draws_nothing(self):
        """The hold's three exits. Past _OAI_HANDOFF_S the row drops rather than
        becoming a permanent ghost; a rejected note and an empty transcription chain
        NOTHING (src/api/router.py returns before create_job), so both must draw
        nothing at all — a row promising a reply nobody will write is the wall
        lying, and it would outlive the Matrix message that says so."""
        for ago, result in ((hs._OAI_HANDOFF_S + 5, {"transcription": "late"}),
                            (1, {"rejected": True}),
                            (1, {"transcription": ""})):
            with tempfile.TemporaryDirectory() as tmp:
                path = self._db(tmp, [
                    ("j1", "c1", "m1", "transcribe", "processing",
                     "2026-08-12T10:00:00+00:00", "2026-08-12T10:00:01+00:00",
                     "daily")])
                self._finish(path, "j1", result, ago=ago)
                with mock.patch.object(hs, "OBSIDIANAI_DB", path):
                    out = hs.obsidianai_jobs([])
                self.assertEqual(out["jobs"], [], f"ago={ago} result={result}")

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

    def _walks(self, path, renders=None):
        with mock.patch.object(hs, "OBSIDIANAI_DB", path):
            out = hs.obsidianai_jobs([], None, renders)
        return out, {j["key"]: [(a["name"], a["st"]) for a in j["acts"]] for j in out["jobs"]}

    def test_a_room_reading_aloud_ends_every_walk_in_speak_from_arrival(self):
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
            "c1:m1": [("transcribe", "on"), ("reply", "wait"), ("speak", "wait")],
            "c1:m2": [("reply", "wait"), ("speak", "wait")],
            "c2:m3": [("reply", "on")]})

    def test_the_speech_walks_on_as_its_messages_last_station(self):
        """What this closes: the speech job drew as a one-station strip of its own, named by
        its type, beside a message strip that had ended at `reply`. Carrying the message that
        started the chain (src/api/router.py), it is that strip's last station — in the
        speech lane, where no usage-gate note belongs — and its act is handed out, by the name
        its render goes by at the portal, for the render to fill."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "done", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "ask_claude", "done", self.T2, self.T2, "daily"),
                ("j3", "c1", "m1", "speak_reply", "processing", self.T3, self.T3, "daily"),
            ], tts=1)
            renders = {}
            out, walks = self._walks(path, renders)
        self.assertEqual(walks, {"c1:m1": [("transcribe", "done"), ("reply", "done"),
                                           ("speak", "on")]})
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
        self.assertEqual(walks, {"c1:m1": [("reply", "done"), ("speak", "wait")]})
        self.assertEqual(out["jobs"][0]["kind"], "chat")
        self.assertEqual(out["queue"], {"claude": 0, "transcribe": 0, "speech": 1})
        self.assertEqual(renders, {})

    def test_a_speech_job_with_no_chain_keeps_its_one_station(self):
        """One written before speech jobs carried their message (they carried the answer's),
        or by any path with no chain behind it: no strip to join, so it draws alone — named
        `speak`, in the speech lane — and still fills from its render."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j9", "c1", "a7", "speak_reply", "processing", self.T0, self.T1, "daily"),
            ], tts=1)
            renders = {}
            out, walks = self._walks(path, renders)
        self.assertEqual(walks, {"c1:a7": [("speak", "on")]})
        self.assertEqual((out["jobs"][0]["kind"], out["jobs"][0]["lane"]), ("speech", "speech"))
        self.assertEqual(list(renders), ["speak_reply-j9"])

    def test_the_gap_between_the_answer_and_its_speech_is_held(self):
        """The backend marks the reply done, posts the text and only then writes the speech
        job: a tick in between draws the walk still going — reply done, speak waiting from the
        answer — never a finished strip that the next tick respawns beside itself."""
        from datetime import datetime as _dt
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "transcribe", "done", self.T0, self.T1, "daily"),
                ("j2", "c1", "m1", "ask_claude", "processing", self.T2, self.T2, "daily"),
            ], tts=1)
            at = self._finish(path, "j2", {"response_text": "Here is the answer."})
            out, walks = self._walks(path)
        self.assertEqual(walks, {"c1:m1": [("transcribe", "done"), ("reply", "done"),
                                           ("speak", "wait")]})
        row = out["jobs"][0]
        self.assertEqual((row["kind"], row["lane"]), ("voice", "speech"))
        self.assertEqual(row["acts"][2]["since"], int(_dt.fromisoformat(at).timestamp()))
        self.assertEqual(out["queue"], {"claude": 0, "transcribe": 0, "speech": 0})

    def test_the_speech_hold_holds_only_what_the_router_will_write(self):
        """Its exits: an answer with no text queues no speech, a room that does not read aloud
        queues none, a speech job that exists IS the walk (a finished one has ended it), a
        result that is not JSON promises nothing, and nothing is held past the bound."""
        cases = (("an empty answer", 1, {"response_text": ""}, 1, None),
                 ("no answer at all", 1, {"error": "boom"}, 1, None),
                 ("past the bound", hs._OAI_HANDOFF_S + 5, {"response_text": "late"}, 1, None),
                 ("a room not reading aloud", 1, {"response_text": "hi"}, None, None),
                 ("its speech already done", 1, {"response_text": "hi"}, 1, "done"))
        for label, ago, result, tts, speech in cases:
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                path = self._db(tmp, [
                    ("j2", "c1", "m1", "ask_claude", "processing", self.T2, self.T2, "daily"),
                ], tts=tts)
                self._finish(path, "j2", result, ago=ago)
                if speech:
                    self._add(path, ("j3", "c1", "m1", "speak_reply", speech, self.T3, self.T3,
                                     "daily"))
                out, walks = self._walks(path)
                self.assertEqual(walks, {})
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
            self.assertEqual((out["jobs"], deg), ([], []))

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

    def test_a_first_link_held_in_a_room_reading_aloud_keeps_its_speak_station(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._db(tmp, [
                ("j1", "c1", "m1", "create_room", "processing", self.T0, self.T1, "dnd"),
            ], tts=1)
            self._finish(path, "j1", {"title": "Planning", "sender": "@d:manamesh"})
            _, walks = self._walks(path)
        self.assertEqual(walks, {"c1:m1": [("room", "done"), ("reply", "wait"),
                                           ("speak", "wait")]})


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
        wrong lane: a usage-gate note on speech that spends no Claude usage, or none on a reply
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
             picked_ago=None, text="Guten Morgen, das ist privat.", filename=None):
        import sqlite3
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO jobs (id, status, target, payload, created_at, picked_up_at, engine) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (jid, status, target,
                     json.dumps({"text": text, "model": model, "filename": filename}),
                     self._stamp(created_ago), None if picked_ago is None else self._stamp(picked_ago),
                     engine))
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

    def test_finished_jobs_draw_nothing(self):
        self._row("eeee1111-x", "done", engine="higgs", picked_ago=60)
        self._row("eeee2222-x", "failed", engine="higgs", picked_ago=60)
        self.assertEqual(self._jobs(), ([], []))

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
            self._row("abcd1234-x", "processing", target="ephemeral", engine="higgs",
                      picked_ago=90, filename="speak_reply-j3")
            with open(self.state, "w") as fh:
                json.dump({"schema": "tts-engine/v1", "updated": now, "last": None, "engine": {},
                           "job": {"chunk": 7, "chunks": 22, "waiting_for_card": False,
                                   "running_since": now - 60}}, fh)
            with mock.patch.object(hs, "OBSIDIANAI_DB", oai), \
                 mock.patch.object(hs, "TTS_DB", self.db), \
                 mock.patch.object(hs, "TTS_ENGINE_STATE", self.state):
                snap = hs.snapshot(os.path.join(tmp, "latest.json"))
        (row,) = snap["obsidianai"]["jobs"]
        self.assertEqual([(a["name"], a["st"], a.get("k"), a.get("n")) for a in row["acts"]],
                         [("transcribe", "done", None, None), ("reply", "done", None, None),
                          ("speak", "on", 7, 22)])
        self.assertEqual([(j["id"], j["acts"][2]["k"]) for j in snap["jobs"]
                          if str(j.get("id", "")).startswith("tts/")], [("tts/abcd1234", 7)])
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
