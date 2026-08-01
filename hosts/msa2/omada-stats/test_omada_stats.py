"""Unit tests for omada_stats — no controller, no gateway, no network.

Run:  python3 -m unittest discover -s hosts/msa2/omada-stats -v

The behaviours worth pinning down here are the ones that were WRONG at some point
during development and would fail silently in production:
  * a bad-credentials run reporting an empty result instead of erroring
  * a too-short SNMP window reporting 0 bps (idle) when the counters just hadn't
    refreshed yet
  * a gateway reboot resetting counters and producing an absurd negative rate
  * secrets leaking into error messages
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import omada_stats as om  # noqa: E402


class TestPin(unittest.TestCase):
    def test_normalise_strips_colons_and_case(self):
        self.assertEqual(om._normalise_pin("BF:38:B6:95"), "bf38b695")
        self.assertEqual(om._normalise_pin("  bf 38 b6 95 "), "bf38b695")

    def test_missing_pin_refuses_to_connect(self):
        ctrl = om.Controller("h", "id", "cid", "secret", cert_sha256=None)
        with self.assertRaises(om.CertPinError) as cm:
            ctrl._connect()
        self.assertIn("no certificate pin configured", str(cm.exception))

    def test_pin_error_is_an_omada_error(self):
        # main() maps CertPinError to its own exit code, but callers catching the
        # base class must still catch pin failures.
        self.assertTrue(issubclass(om.CertPinError, om.OmadaError))


class TestScrub(unittest.TestCase):
    def test_secret_never_appears_in_error_text(self):
        with mock.patch.dict(os.environ, {"OMADA_CLIENT_SECRET": "SUPERSECRET",
                                          "OMADA_CLIENT_ID": "CLIENTID"}):
            out = om._scrub({"msg": "failed for SUPERSECRET / CLIENTID"})
        self.assertNotIn("SUPERSECRET", out)
        self.assertNotIn("CLIENTID", out)
        self.assertIn("***", out)

    def test_scrub_truncates(self):
        self.assertLessEqual(len(om._scrub("x" * 5000)), 600)


class TestHelpers(unittest.TestCase):
    def test_pick_first_present(self):
        self.assertEqual(om._pick({"b": 2}, "a", "b"), 2)
        self.assertEqual(om._pick({"a": None, "b": 2}, "a", "b"), 2)
        self.assertIsNone(om._pick({}, "a"))

    def test_rows_unwraps_paged_envelope(self):
        self.assertEqual(om._rows({"data": [1, 2]}), [1, 2])
        self.assertEqual(om._rows([1, 2]), [1, 2])
        self.assertEqual(om._rows({"totalRows": 0}), [])


class TestWanRate(unittest.TestCase):
    """wan_rate() is where a wrong answer is most dangerous: it looks plausible."""

    def _run(self, samples, interval=30):
        """Drive wan_rate with a scripted sequence of (in, out) counter reads."""
        reads = list(samples)
        clock = {"t": 0.0}

        def fake_get(host, user, pw, oid):
            # Each sample() does two _snmp_get calls (in, then out).
            if oid.startswith(om.SNMP_OIDS["in"]):
                fake_get.pending = reads.pop(0)
                return fake_get.pending[0]
            return fake_get.pending[1]

        def fake_sleep(sec):
            clock["t"] += sec

        with mock.patch.object(om, "_snmp_get", side_effect=fake_get), \
             mock.patch.object(om.time, "sleep", side_effect=fake_sleep), \
             mock.patch.object(om.time, "monotonic", side_effect=lambda: clock["t"]):
            return om.wan_rate("h", "u", "p", om.WAN_IFINDEX, interval)

    def test_computes_rate_from_counter_delta(self):
        # 30s window, 3,000,000 bytes in -> 100,000 B/s -> 800,000 bps.
        samples = [(0, 0)] + [(3_000_000, 300_000)] * 20
        res = self._run(samples, interval=30)
        self.assertEqual(res["down_bytes_per_s"], round(3_000_000 / res["sample_seconds"]))
        self.assertEqual(res["down_bps"], res["down_bytes_per_s"] * 8)
        self.assertFalse(res["counters_static"])

    def test_keeps_polling_past_interval_until_counters_move(self):
        # Counters frozen for the first several polls (the ~10-17s refresh period),
        # then move. A fixed-window sampler would have reported 0 bps here.
        frozen = [(1000, 500)] * 12
        samples = [(1000, 500)] + frozen + [(2000, 700)] * 10
        res = self._run(samples, interval=5)
        self.assertFalse(res["counters_static"])
        self.assertGreater(res["down_bytes_per_s"], 0)

    def test_static_counters_report_zero_and_say_so(self):
        # Genuinely idle: counters never move, even past the cap.
        res = self._run([(42, 42)] * 60, interval=5)
        self.assertTrue(res["counters_static"])
        self.assertEqual(res["down_bps"], 0)
        self.assertEqual(res["up_bps"], 0)

    def test_counter_reset_reports_zero_not_a_negative_rate(self):
        # Gateway reboot: counters restart at a low value mid-window.
        samples = [(9_000_000_000, 8_000_000_000)] + [(1000, 900)] * 30
        res = self._run(samples, interval=5)
        self.assertEqual(res["down_bps"], 0)
        self.assertEqual(res["up_bps"], 0)
        self.assertGreaterEqual(res["down_bytes_per_s"], 0)

    def test_wan_ifindex_default_is_eth0_not_the_pppoe_interface(self):
        # 1062 (pe-wan1_poe) holds the public IP but is bypassed by flow offload and
        # undercounts ~50x. Guard against a well-meaning "fix" to the wrong index.
        self.assertEqual(om.WAN_IFINDEX, 1026)


class TestSnmpErrors(unittest.TestCase):
    def test_missing_snmpget_is_reported_clearly(self):
        with mock.patch.object(om.shutil, "which", return_value=None):
            with self.assertRaises(om.SnmpError) as cm:
                om._snmp_get("h", "u", "p", "OID")
        self.assertIn("net-snmp", str(cm.exception))

    def test_non_numeric_output_is_an_error_not_a_zero(self):
        completed = mock.Mock(returncode=0, stdout="No Such Instance", stderr="")
        with mock.patch.object(om.shutil, "which", return_value="/usr/bin/snmpget"), \
             mock.patch.object(om.subprocess, "run", return_value=completed):
            with self.assertRaises(om.SnmpError):
                om._snmp_get("h", "u", "p", "OID")

    def test_auth_passphrase_absent_from_error_text(self):
        completed = mock.Mock(returncode=1, stdout="", stderr="authentication failure")
        with mock.patch.object(om.shutil, "which", return_value="/usr/bin/snmpget"), \
             mock.patch.object(om.subprocess, "run", return_value=completed):
            with self.assertRaises(om.SnmpError) as cm:
                om._snmp_get("h", "u", "hunter2-the-passphrase", "OID")
        self.assertNotIn("hunter2", str(cm.exception))


class TestTalkerName(unittest.TestCase):
    def test_hostname_wins(self):
        self.assertEqual(om.talker_name(
            {"hostName": "msa2", "name": "AA-BB-CC-DD-EE-FF", "ip": "192.168.28.3"}), "msa2")

    def test_mac_shaped_name_loses_to_ip(self):
        # The wall showed raw MACs for unnamed wifi clients (Daniel, 2026-08-01):
        # Omada defaults `name` to the MAC when it knows no hostname.
        self.assertEqual(om.talker_name(
            {"hostName": None, "name": "AA-BB-CC-DD-EE-FF", "ip": "192.168.35.7"}),
            "192.168.35.7")
        self.assertEqual(om.talker_name(
            {"name": "aa:bb:cc:dd:ee:ff", "ip": "192.168.35.8"}), "192.168.35.8")

    def test_mac_is_last_resort_not_empty(self):
        self.assertEqual(om.talker_name(
            {"name": "AA-BB-CC-DD-EE-FF", "ip": None}), "AA-BB-CC-DD-EE-FF")

    def test_real_name_passes_through(self):
        self.assertEqual(om.talker_name(
            {"hostName": None, "name": "OC200_7B1746", "ip": "192.168.0.2"}), "OC200_7B1746")


class TestEnvFile(unittest.TestCase):
    def test_values_with_shell_metacharacters_survive(self):
        # The real SNMP passphrase contains '#' and '*'; sourcing the file in a shell
        # mangles it, which is why the tool parses it itself.
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as fh:
            fh.write("# a comment\n\nOMADA_TEST_VAL=abc#9r*tj3\n")
            path = fh.name
        try:
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("OMADA_TEST_VAL", None)
                om.load_env_file(path)
                self.assertEqual(os.environ["OMADA_TEST_VAL"], "abc#9r*tj3")
        finally:
            os.unlink(path)
            os.environ.pop("OMADA_TEST_VAL", None)


if __name__ == "__main__":
    unittest.main()
