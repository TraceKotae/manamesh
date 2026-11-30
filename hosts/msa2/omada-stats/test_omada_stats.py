"""Unit tests for omada_stats — no controller, no gateway, no network.

Run:  python3 -m unittest discover -s hosts/msa2/omada-stats -v

The behaviours worth pinning down here are the ones that were WRONG at some point
during development and would fail silently in production:
  * a bad-credentials run reporting an empty result instead of erroring
  * a too-short SNMP window reporting 0 bps (idle) when the counters just hadn't
    refreshed yet
  * a gateway reboot resetting counters and producing an absurd negative rate
  * secrets leaking into error messages
  * a snapshot quietly requiring more than the Open API app's Viewer role — the app
    was once elevated for a single call, and that token is the only remote door into
    the network gear (see the guards at the top of omada_stats.py)
"""

import io
import json
import os
import sys
import tempfile
import time
import traceback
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
        # pe-wan1_poe (35 on fw 1.2.1) holds the public IP but is bypassed by flow
        # offload and undercounts ~50-57x (re-measured 2026-08-31 after the firmware
        # renumbered eth0 1026 -> 2). Guard against a well-meaning "fix" to the
        # wrong index; a renumbering is re-derived by load, never re-mapped by eye.
        self.assertEqual(om.WAN_IFINDEX, 2)

    def test_wan_identity_is_the_name_not_the_number(self):
        # The number above is only a seed; resolve_wan_ifindex follows this name.
        self.assertEqual(om.WAN_IFNAME, "eth0")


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

    def test_timeout_traceback_never_carries_the_passphrase(self):
        # TimeoutExpired.cmd is the full argv, passphrase included, and a chained
        # cause prints RAW in a formatted traceback (the obsidianai git_ops lesson,
        # 2026-08-30) — `raise … from None` in _snmp_get is what this pins. The
        # FORMATTED traceback is asserted, not str(exc): the message was already
        # clean when the leak was live.
        # The passphrase rides a VARIABLE, as in production (env) — as a literal
        # argument it would appear in the traceback's own SOURCE line for the call
        # frame and fail the assert for a reason that cannot happen live.
        pw = "hunter2" + "-the-passphrase"
        boom = om.subprocess.TimeoutExpired(
            cmd=["snmpget", "-A", pw, "host", "OID"], timeout=15)
        with mock.patch.object(om.shutil, "which", return_value="/usr/bin/snmpget"), \
             mock.patch.object(om.subprocess, "run", side_effect=boom):
            try:
                om._snmp_get("h", "u", pw, "OID")
                self.fail("expected SnmpError")
            except om.SnmpError:
                tb = "".join(traceback.format_exception(*sys.exc_info()))
        self.assertNotIn("hunter2", tb)


class TestWanResolve(unittest.TestCase):
    """resolve_wan_ifindex: the NAME is the identity, the number only a hint.

    Pins both failure modes of a raw-number pin (2026-08-31 renumbering): the LOUD
    one (the OID vanishes — 12 h of blank wall dials) and the QUIET one (a
    renumbering seats a DIFFERENT interface at the pinned number — plausible
    garbage on the wall, nothing red anywhere).
    """

    def test_match_rule_is_exact_or_last_path_component(self):
        self.assertTrue(om._wan_name_matches("eth0", "eth0"))
        self.assertTrue(om._wan_name_matches("default/eth0", "eth0"))
        self.assertTrue(om._wan_name_matches("default/inf.7", "inf.7"))
        self.assertFalse(om._wan_name_matches("default/eth1", "eth0"))
        self.assertFalse(om._wan_name_matches("xeth0", "eth0"))

    def test_verified_hint_never_walks(self):
        # The steady-state path: one GET, zero walks — the 2-min beat must not
        # pay a table walk for a number that has not moved.
        with mock.patch.object(om, "_snmp_get_str", return_value="default/eth0"), \
             mock.patch.object(om, "_snmp_walk_descr",
                               side_effect=AssertionError("walked on a verified hint")):
            self.assertEqual(om.resolve_wan_ifindex("h", "u", "p", "eth0", 2),
                             (2, "default/eth0", None))

    def test_vanished_index_walks_and_resolves(self):
        # The 2026-08-31 incident, replayed: the pinned OID stopped existing.
        table = {1: "default/lo", 2: "default/eth0", 3: "default/eth1"}
        with mock.patch.object(om, "_snmp_get_str", return_value=None), \
             mock.patch.object(om, "_snmp_walk_descr", return_value=table):
            self.assertEqual(om.resolve_wan_ifindex("h", "u", "p", "eth0", 1026),
                             (2, "default/eth0", 1026))

    def test_reused_index_is_caught_not_trusted(self):
        # The QUIET failure mode: the pinned number now belongs to eth1. Reading it
        # would put eth1's mirror numbers on the WAN dials with nothing red.
        table = {2: "default/eth1", 5: "default/eth0"}
        with mock.patch.object(om, "_snmp_get_str", return_value="default/eth1"), \
             mock.patch.object(om, "_snmp_walk_descr", return_value=table):
            self.assertEqual(om.resolve_wan_ifindex("h", "u", "p", "eth0", 2),
                             (5, "default/eth0", 2))

    def test_absent_name_raises_and_lists_the_table(self):
        # Gateway replaced: no guessing — degrade loudly, and hand the operator the
        # table plus the runbook pointer in the same message.
        table = {2: "default/eth1", 35: "default/pe-wan1_poe"}
        with mock.patch.object(om, "_snmp_get_str", return_value=None), \
             mock.patch.object(om, "_snmp_walk_descr", return_value=table):
            with self.assertRaises(om.SnmpError) as cm:
                om.resolve_wan_ifindex("h", "u", "p", "eth0", 2)
        self.assertIn("pe-wan1_poe", str(cm.exception))
        self.assertIn("re-derive", str(cm.exception))

    def test_ambiguous_name_refuses_to_guess(self):
        table = {2: "default/eth0", 9: "vrf1/eth0"}
        with mock.patch.object(om, "_snmp_get_str", return_value=None), \
             mock.patch.object(om, "_snmp_walk_descr", return_value=table):
            with self.assertRaises(om.SnmpError) as cm:
                om.resolve_wan_ifindex("h", "u", "p", "eth0", 2)
        self.assertIn("ambiguous", str(cm.exception))

    def test_no_such_instance_is_none_not_a_name(self):
        # The gateway reports a missing instance as ordinary output with exit 0 —
        # exactly how the 2026-08-31 fault surfaced.
        completed = mock.Mock(
            returncode=0,
            stdout="No Such Instance currently exists at this OID\n", stderr="")
        with mock.patch.object(om.shutil, "which", return_value="/usr/bin/snmpget"), \
             mock.patch.object(om.subprocess, "run", return_value=completed):
            self.assertIsNone(om._snmp_get_str("h", "u", "p", "IF-MIB::ifDescr.999"))

    def test_hint_prefers_previous_snapshot_then_env_then_seed(self):
        self.assertEqual(om._wan_ifindex_hint({"wan": {"ifindex": 7}}), 7)
        with mock.patch.dict(os.environ, {"OMADA_SNMP_WAN_IFINDEX": "9"}):
            self.assertEqual(om._wan_ifindex_hint(None), 9)
            self.assertEqual(om._wan_ifindex_hint({"wan": None}), 9)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(om._wan_ifindex_hint({}), om.WAN_IFINDEX)


class TestFinishSnapshotWan(unittest.TestCase):
    def test_snapshot_carries_the_resolution_event(self):
        # A self-heal must never be silent: the run that re-resolved says so in the
        # emitted snapshot, and samples the RESOLVED index, not the hint.
        ctrl = om.Controller("h", "id", "cid", "sec", cert_sha256=None)
        env = {"OMADA_SNMP_HOST": "gw", "OMADA_SNMP_USER": "u",
               "OMADA_SNMP_AUTH_PASS": "p"}
        with tempfile.TemporaryDirectory() as td:
            out_path = os.path.join(td, "latest.json")
            with mock.patch.dict(os.environ, env), \
                 mock.patch.object(om, "resolve_wan_ifindex",
                                   return_value=(2, "default/eth0", 1026)) as res, \
                 mock.patch.object(om, "wan_rate",
                                   return_value={"source": "snmp",
                                                 "interface": "default/eth0",
                                                 "ifindex": 2, "down_bps": 1}) as wr:
                rc = om._finish_snapshot(ctrl, {"degraded": []}, out_path,
                                         prev={"wan": {"ifindex": 1026}})
            self.assertEqual(rc, 0)
            with open(out_path) as fh:
                snap = json.load(fh)
        self.assertEqual(snap["wan"]["ifindex_resolved_from"], 1026)
        res.assert_called_once_with("gw", "u", "p", "eth0", 1026)
        self.assertEqual(wr.call_args.args[3], 2)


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


class FakeConn:
    """Stand-in for http.client.HTTPSConnection, with a controllable socket."""

    def __init__(self, status=200, payload=None, fail_with=None):
        self.sock = object()
        self.status = status
        self.payload = payload if payload is not None else {"errorCode": 0, "result": {}}
        self.fail_with = fail_with
        self.requests = []
        self.closed = 0

    def request(self, method, path, body=None, headers=None):
        if self.fail_with:
            exc, self.fail_with = self.fail_with, None
            raise exc
        self.requests.append((method, path))

    def getresponse(self):
        conn = self

        class R:
            status = conn.status

            @staticmethod
            def read():
                import json as _json
                return _json.dumps(conn.payload).encode()
        return R()

    def close(self):
        self.closed += 1
        self.sock = None


def _ctrl(**kw):
    kw.setdefault("cert_sha256", "ab" * 32)
    return om.Controller("h", "oid", "cid", "secret", **kw)


class TestConnectionReuse(unittest.TestCase):
    """One handshake per run, and never an UNPINNED one.

    The first version opened and closed a connection per API call — ~60 ms of OC200
    crypto each (measured 2026-08-02), six times every two minutes.
    """

    def test_one_handshake_serves_many_requests(self):
        ctrl = _ctrl()
        conn = FakeConn()
        with mock.patch.object(ctrl, "_connect", return_value=conn) as connect:
            for _ in range(5):
                ctrl._request("GET", "/x")
        self.assertEqual(connect.call_count, 1)
        self.assertEqual(ctrl.calls, 5)
        self.assertEqual(len(conn.requests), 5)

    def test_closed_socket_forces_a_pinned_reconnect(self):
        # ⭐ The trap this guards: http.client silently re-dials inside request()
        # when the peer closed the socket, and a silent re-dial is an unpinned
        # handshake. _live() must route that through _connect() instead.
        ctrl = _ctrl()
        dead, fresh = FakeConn(), FakeConn()
        dead.sock = None
        ctrl._conn = dead
        with mock.patch.object(ctrl, "_connect", return_value=fresh) as connect:
            ctrl._request("GET", "/x")
        self.assertEqual(connect.call_count, 1)
        self.assertIs(ctrl._conn, fresh)
        self.assertEqual(dead.requests, [])

    def test_dropped_keepalive_is_retried_once(self):
        import http.client as hc
        ctrl = _ctrl()
        broken = FakeConn(fail_with=hc.RemoteDisconnected("peer closed"))
        good = FakeConn()
        with mock.patch.object(ctrl, "_connect", side_effect=[broken, good]):
            status, _ = ctrl._request("GET", "/x")
        self.assertEqual(status, 200)
        self.assertEqual(ctrl.calls, 1)      # the failed attempt is not counted
        self.assertEqual(len(good.requests), 1)

    def test_a_pin_mismatch_is_not_retried(self):
        ctrl = _ctrl()
        with mock.patch.object(ctrl, "_connect",
                               side_effect=om.CertPinError("mismatch")) as connect:
            with self.assertRaises(om.CertPinError):
                ctrl._request("GET", "/x")
        self.assertEqual(connect.call_count, 1)


class TestTokenCache(unittest.TestCase):
    """A token good for two hours was being re-minted 720 times a day (one oneshot
    per run). The cache is credential material — hence the mode and location checks."""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "token.json")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def _minted(self, ctrl, expires_in=7200):
        conn = FakeConn(payload={"errorCode": 0,
                                 "result": {"accessToken": "TOK", "expiresIn": expires_in}})
        with mock.patch.object(ctrl, "_connect", return_value=conn):
            return ctrl.token()

    def test_a_second_run_adopts_the_cached_token(self):
        first = _ctrl(token_cache=self.path)
        self.assertEqual(self._minted(first), "TOK")

        second = _ctrl(token_cache=self.path)
        with mock.patch.object(second, "_connect",
                               side_effect=AssertionError("re-authorized needlessly")):
            self.assertEqual(second.token(), "TOK")

    def test_cache_file_is_owner_read_write_only(self):
        import stat
        self._minted(_ctrl(token_cache=self.path))
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

    def test_cache_carries_no_credential_material(self):
        self._minted(_ctrl(token_cache=self.path))
        with open(self.path) as fh:
            text = fh.read()
        self.assertNotIn("secret", text)
        self.assertNotIn("cid", text)

    def test_a_rotated_client_id_invalidates_the_cache(self):
        self._minted(_ctrl(token_cache=self.path))
        other = om.Controller("h", "oid", "OTHER-CID", "secret",
                              cert_sha256="ab" * 32, token_cache=self.path)
        other._load_cached_token()
        self.assertIsNone(other._token)

    def test_an_expired_cache_is_ignored(self):
        self._minted(_ctrl(token_cache=self.path), expires_in=60)  # stored expiry = now+0
        later = _ctrl(token_cache=self.path)
        with mock.patch.object(om.time, "time", return_value=om.time.time() + 3600):
            later._load_cached_token()
        self.assertIsNone(later._token)

    def test_a_401_drops_the_cached_copy(self):
        # Otherwise every run for the next two hours re-presents the same dead token.
        ctrl = _ctrl(token_cache=self.path)
        self._minted(ctrl)
        self.assertTrue(os.path.exists(self.path))
        ctrl._forget_token()
        self.assertFalse(os.path.exists(self.path))

    def test_missing_cache_directory_is_survivable(self):
        ctrl = _ctrl(token_cache="/nonexistent/dir/token.json")
        self.assertEqual(self._minted(ctrl), "TOK")   # in-process only, no crash


class TestInventoryReuse(unittest.TestCase):
    """Most runs must not touch the controller at all."""

    def _prev(self, age_s, **overrides):
        from datetime import datetime, timedelta, timezone
        stamp = datetime.now(timezone.utc) - timedelta(seconds=age_s)
        prev = {
            "inventory_at": stamp.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "site": {"id": "s1"}, "devices": [{"mac": "x"}],
            "overview": {"clients_total": 9}, "clients": {"total": 9},
        }
        prev.update(overrides)
        return prev

    def test_fresh_inventory_is_carried_over(self):
        carried = om._reusable_inventory(self._prev(60), 300)
        self.assertIsNotNone(carried)
        self.assertEqual(carried["overview"]["clients_total"], 9)

    def test_old_inventory_is_refetched(self):
        self.assertIsNone(om._reusable_inventory(self._prev(600), 300))

    def test_pre_split_file_is_refetched(self):
        # The first run after a deploy: the file on disk has no inventory_at.
        old = self._prev(60)
        del old["inventory_at"]
        self.assertIsNone(om._reusable_inventory(old, 300))

    def test_partial_file_is_refetched_not_half_shipped(self):
        # A snapshot written by a run that died mid-inventory must not be carried
        # forward: the card would show four of its five rows and say nothing.
        partial = {k: v for k, v in self._prev(60).items() if k != "devices"}
        self.assertIsNone(om._reusable_inventory(partial, 300))

    def test_a_stale_gateway_block_is_not_carried_forward(self):
        # Snapshots written before the /gateways/{mac} call was dropped still have a
        # `gateway` key on disk. It must NOT survive a carry-over, or the wall would go
        # on showing a temperature that nothing refreshes any more.
        carried = om._reusable_inventory(self._prev(60, gateway={"temp_c": 41}), 300)
        self.assertIsNotNone(carried)
        self.assertNotIn("gateway", carried)

    def test_zero_max_age_disables_reuse(self):
        self.assertIsNone(om._reusable_inventory(self._prev(1), 0))

    def test_a_reused_run_makes_no_api_call(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "latest.json")
            with open(out, "w") as fh:
                import json as _json
                _json.dump(self._prev(30), fh)

            ctrl = _ctrl()
            with mock.patch.object(ctrl, "get",
                                   side_effect=AssertionError("asked the controller")), \
                 mock.patch.object(ctrl, "_connect",
                                   side_effect=AssertionError("connected to the controller")), \
                 mock.patch.dict(os.environ, {"OMADA_SNMP_HOST": "", "OMADA_SNMP_USER": "",
                                              "OMADA_SNMP_AUTH_PASS": ""}, clear=False):
                self.assertEqual(om.mode_snapshot(ctrl, None, out, 300), 0)

            with open(out) as fh:
                import json as _json
                snap = _json.load(fh)
        self.assertTrue(snap["inventory_reused"])
        self.assertEqual(snap["timing"]["api_calls"], 0)
        self.assertEqual(snap["timing"]["api_handshakes"], 0)
        self.assertEqual(snap["overview"]["clients_total"], 9)
        # collected_at advances even when the controller half does not — the page
        # reads the two clocks separately.
        self.assertNotEqual(snap["collected_at"], snap["inventory_at"])


class TestFreshInventoryRun(unittest.TestCase):
    """The other side of the split: a run that DOES ask the controller."""

    # This fake answers ONLY the four Viewer-readable paths a snapshot is allowed to
    # use. Anything else is an assertion failure rather than a stub — that is the
    # privilege-creep guard, and `/gateways/{mac}` (Viewer: -1005 "Operation
    # forbidden") is the call it exists to catch. Do not add a branch for it.
    def _fake_get(self, path, **params):
        self.asked.append(path)
        if path.endswith("/sites"):
            return {"data": [{"siteId": "s1", "name": "home"}]}
        if path.endswith("/devices"):
            return {"data": [{"name": "gw", "mac": "AA", "type": "gateway",
                              "status": 1, "cpuUtil": 7, "model": "ER7412-M2"}]}
        if path.endswith("/overview-diagram"):
            return {"totalClientNum": 21, "wiredClientNum": 6, "powerConsumption": 8}
        if path.endswith("/clients"):
            return {"totalRows": 21, "data": [{"name": "msa2", "ip": "192.168.28.3",
                                               "activity": 1200, "connectType": 2}]}
        raise AssertionError(f"unexpected call: {path}")

    def setUp(self):
        self.asked: list[str] = []

    def test_a_snapshot_asks_for_nothing_above_viewer(self):
        # The app's role is Viewer BY DECISION (2026-08-03): the controller admin
        # password is held physically, so this token is the only remote door into the
        # router/controller/switch triangle — and the write surface behind that door
        # includes firmware install. A call that 403s at Viewer would argue for
        # re-elevating the app, so the snapshot must never make one.
        import tempfile
        ctrl = _ctrl()
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(ctrl, "get", side_effect=self._fake_get), \
                 mock.patch.dict(os.environ, {"OMADA_SNMP_HOST": ""}, clear=False):
                om.mode_snapshot(ctrl, None, os.path.join(d, "latest.json"), 300)
        self.assertTrue(self.asked)
        for path in self.asked:
            self.assertNotIn("/gateways/", path)   # -1005 at Viewer
            self.assertNotIn("/internet", path)    # ISP PPPoE password in cleartext

    def test_a_fresh_run_stamps_its_own_inventory_clock(self):
        import json as _json
        import tempfile
        ctrl = _ctrl()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "latest.json")
            with mock.patch.object(ctrl, "get", side_effect=self._fake_get), \
                 mock.patch.dict(os.environ, {"OMADA_SNMP_HOST": "", "OMADA_SNMP_USER": "",
                                              "OMADA_SNMP_AUTH_PASS": ""}, clear=False):
                self.assertEqual(om.mode_snapshot(ctrl, None, out, 300), 0)
            with open(out) as fh:
                snap = _json.load(fh)

        self.assertFalse(snap["inventory_reused"])
        self.assertIn("inventory_at", snap)
        self.assertEqual(snap["site"]["name"], "home")
        self.assertEqual(snap["overview"]["clients_total"], 21)
        self.assertNotIn("gateway", snap)
        self.assertEqual(snap["clients"]["top_talkers"][0]["name"], "msa2")

        # …and the very next run carries it over instead of asking again.
        again = _ctrl()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "latest.json")
            with open(out, "w") as fh:
                _json.dump(snap, fh)
            with mock.patch.object(again, "get",
                                   side_effect=AssertionError("asked the controller")), \
                 mock.patch.dict(os.environ, {"OMADA_SNMP_HOST": ""}, clear=False):
                self.assertEqual(om.mode_snapshot(again, None, out, 300), 0)

    def test_wifi_clients_are_counted_by_their_own_wireless_flag(self):
        """On 6.2.14.11 the guest Wi-Fi is connectType 0, the other Wi-Fi networks 1 and a wire 2
        (read 2026-10-18 and again 2026-11-30: 5, 8 and 5 rows, `wireless` true on all 13 Wi-Fi
        ones). Until 2026-11-30 `clients.wireless` counted the 0s — the guest Wi-Fi alone
        ([[omada-stats-wireless-count]])."""
        import json as _json
        import tempfile
        rows = ([{"name": f"guest{i}", "connectType": 0, "wireless": True, "guest": True}
                 for i in range(2)]
                + [{"name": f"wifi{i}", "connectType": 1, "wireless": True} for i in range(3)]
                + [{"name": "msa2", "connectType": 2, "wireless": False}])

        def fake_get(path, **params):
            if path.endswith("/clients"):
                return {"totalRows": len(rows), "data": rows}
            return self._fake_get(path, **params)

        ctrl = _ctrl()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "latest.json")
            with mock.patch.object(ctrl, "get", side_effect=fake_get), \
                 mock.patch.dict(os.environ, {"OMADA_SNMP_HOST": "", "OMADA_SNMP_USER": "",
                                              "OMADA_SNMP_AUTH_PASS": ""}, clear=False):
                self.assertEqual(om.mode_snapshot(ctrl, None, out, 300), 0)
            with open(out) as fh:
                clients = _json.load(fh)["clients"]
        self.assertEqual((clients["total"], clients["wireless"], clients["guest"]), (6, 5, 2))


class TestDeadTokenIsReMinted(unittest.TestCase):
    """A revoked token arrives as HTTP 200 with an errorCode in the body.

    The 2026-08-03 outage in one test: lowering the Open API app's role revoked the
    outstanding token, the controller answered 200 + errorCode -44112, and `get()`
    raised instead of re-minting. Because the CACHED token was the dead one, every
    timer tick failed identically until the cache hit its own expiry — one failed unit,
    hosts_msa2 red, update train parked. A status-only retry cannot catch this.
    """

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "token.json")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def _poison_cache(self, ctrl):
        """Seed the cache with a token the controller will reject — the real setup."""
        ctrl._token = "DEAD"
        ctrl._token_expires_at = time.time() + 7200   # cache thinks it is fine
        ctrl._store_token()
        ctrl._token = None                            # next run starts cold, loads cache

    def test_a_body_level_dead_token_is_dropped_and_re_minted(self):
        ctrl = _ctrl(token_cache=self.path)
        self._poison_cache(ctrl)
        self.assertTrue(os.path.exists(self.path))

        seen = []

        def fake_request(method, path, body=None, headers=None):
            seen.append((method, (headers or {}).get("Authorization")))
            if method == "POST":                      # the re-mint
                return 200, {"errorCode": 0,
                             "result": {"accessToken": "FRESH", "expiresIn": 7200}}
            if (headers or {}).get("Authorization") == "AccessToken=DEAD":
                return 200, {"errorCode": -44112,
                             "msg": "The access token has expired. Please re-initiate..."}
            return 200, {"errorCode": 0, "result": {"ok": True}}

        with mock.patch.object(ctrl, "_request", side_effect=fake_request):
            self.assertEqual(ctrl.get("/whatever"), {"ok": True})

        # It re-minted rather than raising, and the retry carried the NEW token.
        self.assertIn("AccessToken=DEAD", [a for _, a in seen])
        self.assertIn("AccessToken=FRESH", [a for _, a in seen])
        # …and the poisoned cache was replaced, so the next run cannot inherit it.
        with open(self.path) as fh:
            self.assertEqual(json.load(fh)["token"], "FRESH")

    def test_a_dead_token_twice_still_errors_rather_than_looping(self):
        # If re-minting yields a token the controller also rejects, fail loudly —
        # never spin re-authorizing against a controller that keeps saying no.
        ctrl = _ctrl(token_cache=self.path)

        def always_dead(method, path, body=None, headers=None):
            if method == "POST":
                return 200, {"errorCode": 0,
                             "result": {"accessToken": "T", "expiresIn": 7200}}
            return 200, {"errorCode": -44112, "msg": "expired"}

        with mock.patch.object(ctrl, "_request", side_effect=always_dead):
            with self.assertRaises(om.OmadaError):
                ctrl.get("/whatever")

    def test_a_plain_401_still_re_mints(self):
        # The original status-based path must keep working alongside the body check.
        ctrl = _ctrl(token_cache=self.path)
        calls = []

        def fake_request(method, path, body=None, headers=None):
            calls.append(method)
            if method == "POST":
                return 200, {"errorCode": 0,
                             "result": {"accessToken": "T2", "expiresIn": 7200}}
            return (401, {}) if calls.count("GET") == 1 else (200, {"errorCode": 0,
                                                                    "result": {"ok": 1}})

        with mock.patch.object(ctrl, "_request", side_effect=fake_request):
            self.assertEqual(ctrl.get("/whatever"), {"ok": 1})


class TestStrangers(unittest.TestCase):
    """`--strangers` (LAN #15): a device on 36 or 31 that members.nix does not name is paged
    once per appearance, its leaving is a quiet line, and the controller's trouble is a note
    after three checks — never a failed unit. Each test drives mode_strangers end to end
    against a fake controller and a fake ntfy."""

    NOW = 1_792_350_000.0                       # 2026-10-18 ~19:00Z
    NOW_MS = int(NOW * 1000)
    HOUR = 3600
    STRANGER = "AA-BB-CC-00-11-22"
    WIRE = "00-00-5E-00-53-11"                  # probepi's wire on port 4 — no member
    FORGEPI, HUE, PROBEPI = "00-00-5E-00-53-05", "00-00-5E-00-53-16", "00-00-5E-00-53-12"

    # The fake answers ONLY the three paths the check is allowed — all Viewer-readable,
    # measured 2026-10-18 — and fails on anything else: the privilege-creep guard again.
    def _fake_get(self, path, **params):
        self.asked.append(path)
        if self.ctrl_error:
            raise self.ctrl_error
        if path.endswith("/sites"):
            return {"data": [{"siteId": "s1", "name": "home"}]}
        if path.endswith("/insight/clients"):
            return self.known_env if self.known_env is not None else \
                {"totalRows": len(self.known), "data": self.known}
        if path.endswith("/clients"):
            return self.active_env if self.active_env is not None else \
                {"totalRows": len(self.active), "data": self.active}
        raise AssertionError(f"unexpected call: {path}")

    def _publish(self, title, body, priority, tags):
        self.tried.append((title, body, priority, tags))
        if self.ntfy_down:
            return "URLError: down"
        self.sent.append((title, body, priority, tags))
        return None

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.members = os.path.join(self.dir, "members.json")
        self.state = os.path.join(self.dir, "state.json")
        with open(self.members, "w") as fh:
            json.dump({"36": {self.FORGEPI: "forgepi"},
                       "31": {self.HUE: "hue-bridge", self.PROBEPI: "probepi"}}, fh)
        self.asked, self.tried, self.sent = [], [], []
        self.active, self.known = [], []
        self.active_env = self.known_env = None
        self.ctrl_error, self.ntfy_down = None, False

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def _run(self, now=None):
        ctrl = _ctrl()
        with mock.patch.object(ctrl, "get", side_effect=self._fake_get), \
             mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            rc = om.mode_strangers(ctrl, None, self.members, self.state, "http://ntfy.test/t",
                                   publish=self._publish, now=now or self.NOW)
            self.out = out.getvalue()   # what the journal gets; its last line is the verdict
        return rc

    def _live(self, mac, vid, wireless=True, **kw):
        row = {"mac": mac, "vid": vid, "wireless": wireless, "name": kw.pop("name", mac),
               "ip": kw.pop("ip", f"192.168.{vid}.9"), "uptime": kw.pop("uptime", 600),
               "lastSeen": self.NOW_MS, "ssid": None if not wireless else kw.pop("ssid", "TestWiFi")}
        row.update(kw)
        return row

    def _seen(self, mac, vid, last_ms, wireless=True, name=None):
        return {"mac": mac, "vid": vid, "wireless": wireless, "lastSeen": last_ms,
                "name": name or mac, "duration": 600}

    def _home(self):
        """The members, each on its own network, connected and known."""
        self.active = [self._live(self.FORGEPI, 36, ssid="HouseWiFi"),
                       self._live(self.HUE, 31, wireless=False, port=4),
                       self._live(self.PROBEPI, 31, ssid="SmartWiFi")]
        self.known = [self._seen(m, v, self.NOW_MS - 86_400_000)
                      for m, v in ((self.FORGEPI, 36), (self.HUE, 31), (self.PROBEPI, 31))]

    def test_members_at_home_say_nothing(self):
        self._home()
        self.assertEqual(self._run(), 0)
        self.assertEqual(self.tried, [])
        self.assertTrue(self.out.splitlines()[-1].endswith("nobody who does not belong"))
        with open(self.state) as fh:
            self.assertEqual(json.load(fh)["last_ok_ms"], self.NOW_MS)

    def test_the_first_check_pages_a_visit_that_is_already_over(self):
        # probepi's wire on port 4, 18:00-18:10Z on 2026-10-18: gone before any check ran.
        self._home()
        self.known.append(self._seen(self.WIRE, 31, self.NOW_MS - 50 * 60_000, wireless=False,
                                     name="probepi"))
        self._run()
        self.assertEqual(len(self.sent), 1)
        title, body, priority, _ = self.sent[0]
        self.assertEqual(title, "Stranger on 31 (SmartWiFi)")
        self.assertEqual(priority, 4)
        self.assertIn(f"probepi {self.WIRE} was on 31 (wired)", body)
        self.assertIn("gone; not a member", body)
        self._run(now=self.NOW + self.HOUR)
        self.assertEqual(len(self.sent), 1)                 # once, not every hour

    def test_one_page_per_appearance_and_a_quiet_line_when_it_leaves(self):
        self._home()
        self.active.append(self._live(self.STRANGER, 36, ssid="HouseWiFi", name="phone"))
        self._run()
        self.assertEqual([s[2] for s in self.sent], [4])
        self.assertIn(f"phone {self.STRANGER} on 36 — Wi-Fi HouseWiFi", self.sent[0][1])
        self.assertEqual(self.sent[0][0], "Stranger on 36 (HouseWiFi)")
        self._run(now=self.NOW + self.HOUR)                 # still there: nothing new
        self.assertEqual(len(self.sent), 1)
        verdict = self.out.splitlines()[-1]                 # …but the journal says it is there
        self.assertIn(f"1 paged before and still on ({self.STRANGER})", verdict)
        self.assertNotIn("nobody", verdict)
        self.active.pop()                                   # gone, and the controller knows when
        left = self.NOW_MS + int(1.5 * self.HOUR * 1000)
        self.known.append(self._seen(self.STRANGER, 36, left, name="phone"))
        self._run(now=self.NOW + 2 * self.HOUR)
        self.assertEqual([s[2] for s in self.sent], [4, 2])
        self.assertEqual(self.sent[1][0], "Stranger left 36 (HouseWiFi)")
        self.assertIn("last seen", self.sent[1][1])
        self._run(now=self.NOW + 3 * self.HOUR)             # its row lingers: no second page
        self.assertEqual(len(self.sent), 2)

    def test_a_wired_stranger_names_its_switch_port(self):
        self._home()
        self.active.append(self._live(self.STRANGER, 31, wireless=False, port=4))
        self._run()
        self.assertIn(f"unnamed {self.STRANGER} on 31 — wired, switch port 4", self.sent[0][1])

    def test_a_return_is_a_new_appearance(self):
        self._home()
        self.known.append(self._seen(self.STRANGER, 31, self.NOW_MS - 600_000))
        self._run()
        self.assertEqual(len(self.sent), 1)
        self.known[-1] = self._seen(self.STRANGER, 31, self.NOW_MS + 2 * self.HOUR * 1000)
        self._run(now=self.NOW + 3 * self.HOUR)
        self.assertEqual(len(self.sent), 2)
        self.assertIn("was on 31", self.sent[1][1])

    def test_a_member_on_the_other_network_is_a_stranger_there(self):
        self._home()
        self.active[0] = self._live(self.FORGEPI, 31, ssid="SmartWiFi", name="forgepi")
        self._run()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("a member of 36 (forgepi)", self.sent[0][1])

    def test_other_networks_are_not_watched(self):
        self._home()
        self.active += [self._live("AA-00-00-00-00-01", 30), self._live("AA-00-00-00-00-02", 0),
                        self._live("AA-00-00-00-00-03", 22, wireless=False),
                        self._live("AA-00-00-00-00-04", None)]
        self.known += [self._seen("AA-00-00-00-00-05", 30, self.NOW_MS)]
        self._run()
        self.assertEqual(self.tried, [])

    def test_a_visit_from_before_the_last_check_is_not_news(self):
        self._home()
        self._run()                                         # the first check, quiet
        self.known.append(self._seen(self.STRANGER, 31, self.NOW_MS - 2 * self.HOUR * 1000))
        self._run(now=self.NOW + self.HOUR)
        self.assertEqual(self.tried, [])

    def test_the_controller_s_trouble_never_fails_the_unit_and_is_noted_once(self):
        self._home()
        self.ctrl_error = om.OmadaError("GET /sites -> HTTP 503")
        for n in range(4):
            self.assertEqual(self._run(now=self.NOW + n * self.HOUR), 0)
        self.assertEqual([s[2] for s in self.sent], [3])    # the third, and only the third
        self.assertIn("3 checks in a row", self.sent[0][1])
        self.assertIn("HTTP 503", self.sent[0][1])
        self.ctrl_error = None
        self._run(now=self.NOW + 4 * self.HOUR)
        self.assertEqual(self.sent[1][0], "Stranger check reads the controller again")
        with open(self.state) as fh:
            self.assertEqual(json.load(fh)["unread"], {})
        self._run(now=self.NOW + 5 * self.HOUR)
        self.assertEqual(len(self.sent), 2)

    def test_a_short_outage_is_forgotten_in_silence(self):
        self._home()
        self.ctrl_error = OSError("No route to host")
        self._run()
        self._run(now=self.NOW + self.HOUR)
        self.ctrl_error = None
        self._run(now=self.NOW + 2 * self.HOUR)
        self.assertEqual(self.tried, [])
        self.ctrl_error = OSError("No route to host")
        self._run(now=self.NOW + 3 * self.HOUR)             # the count started again
        self.assertEqual(self.tried, [])

    def test_the_note_carries_the_error_s_first_line_whole(self):
        # 2026-10-18's drill on msa2: the whole pin error, cut at 300 characters, ended "…r".
        self.ctrl_error = om.CertPinError(
            "certificate pin MISMATCH — refusing to send credentials.\n  expected " + "0" * 64
            + "\n  actual   " + "ab" * 32 + "\nIf the controller legitimately rotated its cert, re-pin.")
        ctrl = _ctrl()
        with mock.patch.object(ctrl, "get", side_effect=self._fake_get), \
             mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            om.mode_strangers(ctrl, None, self.members, self.state, "http://ntfy.test/t",
                              unread_after=1, publish=self._publish, now=self.NOW)
        body = self.sent[0][1]
        self.assertIn("1 check in a row", body)
        self.assertIn("CertPinError: certificate pin MISMATCH — refusing to send credentials.\n", body)
        self.assertNotIn("expected", body)
        self.assertIn("expected " + "0" * 64, out.getvalue())   # the whole error stays in the journal
        self.setUp()
        self.ctrl_error = om.OmadaError("word " * 80)
        self._run()
        with open(self.state) as fh:
            reason = json.load(fh)["unread"]["reason"]
        self.assertTrue(reason.endswith(" word …") and len(reason) <= 202, reason)

    def test_a_pin_mismatch_is_unread_too(self):
        self.ctrl_error = om.CertPinError("pin mismatch")
        self.assertEqual(self._run(), 0)
        with open(self.state) as fh:
            self.assertIn("CertPinError", json.load(fh)["unread"]["reason"])

    def test_a_shape_it_cannot_read_is_unread_never_fine(self):
        for active_env, known in (({"data": "nope", "totalRows": 1}, []),
                                  ({"data": [{"name": "no mac"}], "totalRows": 1}, []),
                                  (None, [{"mac": self.STRANGER, "vid": 31}])):
            self.setUp()
            self.active_env, self.known = active_env, known
            self.assertEqual(self._run(), 0)
            with open(self.state) as fh:
                state = json.load(fh)
            self.assertEqual(state["unread"]["checks"], 1, active_env)
            self.assertNotIn("last_ok_ms", state)
            self.tearDown()

    def test_a_page_that_did_not_go_out_is_said_by_the_next_check(self):
        self._home()
        self.known.append(self._seen(self.STRANGER, 31, self.NOW_MS - 600_000))
        self.ntfy_down = True
        self.assertEqual(self._run(), 0)
        self.assertEqual((len(self.tried), self.sent), (1, []))
        self.ntfy_down = False
        self._run(now=self.NOW + self.HOUR)
        self._run(now=self.NOW + 2 * self.HOUR)
        self.assertEqual(len(self.sent), 1)

    def test_a_fault_of_its_own_fails_the_unit(self):
        self._home()
        with open(self.members, "w") as fh:
            json.dump({"36": {"00-00-5e-00-53-05": "forgepi"}}, fh)   # not as the controller writes it
        with self.assertRaises(ValueError):
            self._run()
        self.setUp()
        with open(self.state, "w") as fh:
            fh.write("{ torn")
        with self.assertRaises(ValueError):
            self._run()

    def test_it_asks_for_nothing_above_viewer(self):
        self._home()
        self._run()
        self.assertEqual(sorted({p.rsplit("/", 1)[-1] for p in self.asked}),
                         ["clients", "sites"])
        self.assertTrue(any(p.endswith("/insight/clients") for p in self.asked))
        for path in self.asked:
            self.assertNotIn("/gateways/", path)
            self.assertNotIn("/internet", path)

    def test_a_crowd_is_one_bounded_page(self):
        self._home()
        self.active += [self._live(f"AA-BB-CC-00-00-{i:02X}", 31) for i in range(20)]
        self._run()
        self.assertEqual(len(self.sent), 1)
        title, body, _, _ = self.sent[0]
        self.assertEqual(title, "20 strangers on 31 (SmartWiFi)")
        self.assertLessEqual(len(body.splitlines()), om.STRANGER_PAGE_LINES + 2)
        self.assertIn("12 more", body)
        self.assertLess(len(body.encode()), 2000)

    def test_the_mode_refuses_to_run_without_its_three_paths(self):
        with mock.patch.dict(os.environ, {"OMADA_HOST": "h", "OMADA_CERT_SHA256": "ab" * 32}), \
             mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(om.main(["--strangers", "--members", self.members]), 2)


class TestTokenCacheLocation(unittest.TestCase):
    def test_the_unit_keeps_the_token_out_of_the_pods_bind_mount(self):
        # /var/lib/omada-stats is bind-mounted into the hub pod, which holds NO
        # tokens by design (app/hub/compose.yaml). The cache must live on tmpfs.
        here = os.path.dirname(os.path.abspath(__file__))
        # In-tree the module is one level up; under the flake check the suite is
        # assembled in a temp dir with the module copied in beside it. Missing
        # entirely is a FAILURE, not a skip — a check that quietly stops checking
        # is the thing this file exists to prevent.
        for candidate in (os.path.join(here, "..", "omada-stats.nix"),
                          os.path.join(here, "omada-stats.nix")):
            if os.path.exists(candidate):
                nix = candidate
                break
        else:
            self.fail("omada-stats.nix not found next to the suite — wire it into "
                      "the flake check (hub-collector-tests) so this stays enforced")
        with open(nix) as fh:
            text = fh.read()
        self.assertIn("--token-cache /run/omada-stats/", text)
        self.assertNotIn("--token-cache /var/lib", text)
        # A oneshot's RuntimeDirectory is removed the moment the run ends.
        self.assertIn("RuntimeDirectoryPreserve", text)


if __name__ == "__main__":
    unittest.main()
