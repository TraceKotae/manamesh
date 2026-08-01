"""Unit tests for hoststats — no docker, no systemd, no NFS, no network.

Run:  python3 -m unittest discover -s hosts/msa2/hoststats -v

Pinned behaviours are the ones that would be silently wrong in production:
  * a frozen /tank hanging the collector instead of reporting alive=false
  * docker's human-formatted numbers ('182.35%', '6.1GiB / 62.7GiB') mis-parsed
  * a bad docker row killing the whole board instead of degrading it
  * a half-written latest.json visible to the hub's nginx
"""

import json
import os
import subprocess
import sys
import tempfile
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


class TestEmit(unittest.TestCase):
    def test_atomic_write_leaves_no_tmp(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "latest.json")
            hs.emit({"k": "v"}, path)
            self.assertEqual(json.load(open(path)), {"k": "v"})
            self.assertEqual(os.listdir(d), ["latest.json"])


if __name__ == "__main__":
    unittest.main()
