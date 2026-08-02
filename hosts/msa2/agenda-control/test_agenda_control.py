"""Unit tests for agenda-control — no network, no sockets, no tokens.

Run:  python3 -m unittest discover -s hosts/msa2/agenda-control -v
Also gated by `nix flake check` (flake.nix), the games-control precedent.

This is the hub's first WRITE path, so the pinned behaviours are the ways it could
either do the wrong thing or hide having failed:

  * the verb allowlist is static — nothing but /healthz and the close verb answers
  * the close verb requires a bearer; /healthz deliberately does not (Gatus pulls it)
  * a task id that could walk the request onto a different Todoist endpoint is
    REJECTED, never sanitized
  * a failed Todoist close returns non-2xx so the wall can un-strike the row — an
    optimistic UI that silently keeps a failed close is worse than no button
  * a burst of closes coalesces into ONE ring, not one ring per tap
  * ORDERING: the ring is only scheduled AFTER the close succeeded
  * a failing ring never kills the ringer thread and never fails the tap — the close is
    already durable in Todoist and the hourly cycle sweeps up
"""

import json
import os
import sys
import unittest
import unittest.mock
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import agenda_control as ac  # noqa: E402


class FakeDeps:
    def __init__(self, close_error=None, ring_error=None):
        self.closed, self.rings = [], 0
        self.close_error, self.ring_error = close_error, ring_error

    def close_task(self, task_id):
        if self.close_error:
            raise RuntimeError(self.close_error)
        self.closed.append(task_id)

    def ring_taskmesh(self):
        if self.ring_error:
            raise RuntimeError(self.ring_error)
        self.rings += 1


def mk(delay=60, **kw):
    d = FakeDeps(**kw)
    return d, ac.Ringer(d, delay, log=lambda *a: None)


class TestAllowlist(unittest.TestCase):
    def test_healthz_is_tokenless(self):
        d, r = mk()
        code, body = ac.route("GET", "/healthz", False, d, r, 0)
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])

    def test_close_requires_bearer(self):
        d, r = mk()
        code, _ = ac.route("POST", "/v1/tasks/6h8V2CPWX9FXQ6Hq/close", False, d, r, 0)
        self.assertEqual(code, 401)
        self.assertEqual(d.closed, [])

    def test_unknown_routes_are_404(self):
        d, r = mk()
        for method, path in [("POST", "/v1/tasks/abc123/delete"),
                             ("GET", "/v1/tasks"),
                             ("POST", "/v1/reap"),
                             ("GET", "/"),
                             ("POST", "/v1/tasks//close")]:
            code, _ = ac.route(method, path, True, d, r, 0)
            self.assertEqual(code, 404, f"{method} {path} should not exist")

    def test_get_on_the_close_verb_is_not_a_close(self):
        d, r = mk()
        code, _ = ac.route("GET", "/v1/tasks/6h8V2CPWX9FXQ6Hq/close", True, d, r, 0)
        self.assertEqual(code, 404)
        self.assertEqual(d.closed, [])


class TestTaskIdIsRejectedNotSanitized(unittest.TestCase):
    def test_path_walking_ids_are_refused(self):
        d, r = mk()
        # Each of these, if interpolated into the upstream URL, aims the POST at a
        # different Todoist endpoint. None may reach close_task().
        for bad in ["../../projects/123", "abc/../../sync", "abc%2F..%2Fsync",
                    "a" * 200, "", "ab", "abc def", "abc.json"]:
            code, _ = ac.route("POST", f"/v1/tasks/{bad}/close", True, d, r, 0)
            self.assertIn(code, (400, 404), f"{bad!r} must not be accepted")
        self.assertEqual(d.closed, [])

    def test_a_real_todoist_id_is_accepted(self):
        d, r = mk()
        code, body = ac.route("POST", "/v1/tasks/6h8V2CPWX9FXQ6Hq/close", True, d, r, 0)
        self.assertEqual(code, 200)
        self.assertEqual(d.closed, ["6h8V2CPWX9FXQ6Hq"])
        self.assertEqual(body["closed"], "6h8V2CPWX9FXQ6Hq")


class TestFailureIsVisible(unittest.TestCase):
    def test_failed_close_is_reported_so_the_row_can_unstrike(self):
        d, r = mk(close_error="todoist HTTP 403: forbidden")
        code, body = ac.route("POST", "/v1/tasks/6h8V2CPWX9FXQ6Hq/close", True, d, r, 0)
        self.assertEqual(code, 502)
        self.assertIn("403", body["error"])

    def test_a_failed_close_does_NOT_ring(self):
        # Ordering is the safety property: no close, no propagation.
        d, r = mk(close_error="boom")
        ac.route("POST", "/v1/tasks/6h8V2CPWX9FXQ6Hq/close", True, d, r, 100.0)
        self.assertIsNone(r.due_at)
        self.assertFalse(r.tick(10_000.0))
        self.assertEqual(d.rings, 0)


class TestCoalescing(unittest.TestCase):
    def test_a_burst_of_closes_is_one_ring(self):
        d, r = mk(delay=60)
        for i, tid in enumerate(["aaaa1111", "bbbb2222", "cccc3333"]):
            ac.route("POST", f"/v1/tasks/{tid}/close", True, d, r, 100.0 + i * 5)
        # …still inside the window after the LAST tap (trailing debounce)
        self.assertFalse(r.tick(160.0))
        self.assertEqual(d.rings, 0)
        # …and exactly one ring once it lapses
        self.assertTrue(r.tick(171.0))
        self.assertEqual(d.rings, 1)
        # …and it does not fire again on its own
        self.assertFalse(r.tick(9_999.0))
        self.assertEqual(d.rings, 1)

    def test_each_close_pushes_the_ring_out(self):
        d, r = mk(delay=60)
        ac.route("POST", "/v1/tasks/aaaa1111/close", True, d, r, 100.0)
        self.assertEqual(r.due_at, 160.0)
        ac.route("POST", "/v1/tasks/bbbb2222/close", True, d, r, 150.0)
        self.assertEqual(r.due_at, 210.0)

    def test_idle_ringer_never_fires(self):
        d, r = mk()
        self.assertFalse(r.tick(1e9))
        self.assertEqual(d.rings, 0)

    def test_a_failing_ring_is_swallowed_and_counted(self):
        # The tap already succeeded; a dead Kestra must not kill the thread or retry-storm.
        d, r = mk(ring_error="kestra 503")
        ac.route("POST", "/v1/tasks/aaaa1111/close", True, d, r, 100.0)
        self.assertTrue(r.tick(200.0))
        self.assertEqual(r.failures, 1)
        self.assertIsNone(r.due_at)          # cleared, so it does not spin
        code, body = ac.route("GET", "/healthz", False, d, r, 0)
        self.assertEqual(body["ring_failures"], 1)   # …and it is observable


class TestAuth(unittest.TestCase):
    def test_empty_configured_token_fails_closed(self):
        self.assertFalse(ac.check_token("Bearer anything", ""))
        self.assertFalse(ac.check_token("Bearer ", ""))

    def test_missing_or_malformed_header(self):
        self.assertFalse(ac.check_token(None, "tok"))
        self.assertFalse(ac.check_token("tok", "tok"))          # no "Bearer " prefix
        self.assertFalse(ac.check_token("Basic tok", "tok"))
        self.assertFalse(ac.check_token("Bearer wrong", "tok"))

    def test_correct_token(self):
        self.assertTrue(ac.check_token("Bearer tok", "tok"))


class TestNoSecretsLeak(unittest.TestCase):
    """The 502 body is RENDERED ON THE PANEL, readable by every acc_hub viewer. An
    upstream that quotes the offending request back would otherwise publish the token."""

    def _deps(self):
        return ac.Deps({"kestra": {}}, "sekrit-todoist-token", "sekrit-kestra-password")

    def test_http_error_body_is_scrubbed(self):
        import io
        deps = self._deps()
        err = urllib.error.HTTPError(
            "u", 401, "Unauthorized", {},
            io.BytesIO(b'{"error":"bad Bearer sekrit-todoist-token"}'))
        with unittest.mock.patch.object(ac.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(RuntimeError) as cm:
                deps.close_task("aaaa1111")
        self.assertNotIn("sekrit-todoist-token", str(cm.exception))
        self.assertIn("«redacted»", str(cm.exception))

    def test_transport_error_is_scrubbed_too(self):
        deps = self._deps()
        boom = OSError("connect failed while sending sekrit-kestra-password")
        with unittest.mock.patch.object(ac.urllib.request, "urlopen", side_effect=boom):
            with self.assertRaises(RuntimeError) as cm:
                deps.close_task("aaaa1111")
        self.assertNotIn("sekrit-kestra-password", str(cm.exception))

    def test_scrub_is_a_no_op_on_clean_text(self):
        self.assertEqual(self._deps()._scrub("todoist HTTP 404: not found"),
                         "todoist HTTP 404: not found")


if __name__ == "__main__":
    unittest.main()


class TestCredentialRefs(unittest.TestCase):
    """The unit runs as a DynamicUser, so it CANNOT open sops' root-owned 0400 files —
    it reads systemd-provided copies instead. Getting this wrong means a daemon that
    starts and then 500s on every tap."""

    def test_cred_ref_resolves_under_credentials_directory(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "ctl_token"), "w") as fh:
                fh.write("s3cret\n")
            with unittest.mock.patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": d}):
                self.assertEqual(ac.read_secret("cred:ctl_token"), "s3cret")

    def test_cred_ref_without_systemd_fails_loudly(self):
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as cm:
                ac.read_secret("cred:ctl_token")
        self.assertIn("CREDENTIALS_DIRECTORY", str(cm.exception))

    def test_plain_paths_still_work(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
            fh.write("  plain  \n")
            p = fh.name
        try:
            self.assertEqual(ac.read_secret(p), "plain")
        finally:
            os.unlink(p)


class TestBase64Secrets(unittest.TestCase):
    """The Todoist sops key is shared with Kestra (base64); the Kestra basicAuth password
    is consumed verbatim by the pod and is NOT. Stated per secret, never guessed."""

    def test_b64_flag_decodes(self):
        import base64 as b, tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s")
            with open(p, "w") as fh:
                fh.write(b.b64encode(b"raw-todoist-token").decode() + "\n")
            self.assertEqual(ac.read_secret(p, b64=True), "raw-todoist-token")
            # …and without the flag the caller would get the base64 text, which is
            # precisely the bug this pins (a clean 401 from the upstream).
            self.assertNotEqual(ac.read_secret(p), "raw-todoist-token")

    def test_b64_flag_on_non_base64_fails_loudly(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s")
            with open(p, "w") as fh:
                fh.write("not base64!!\n")
            with self.assertRaises(RuntimeError) as cm:
                ac.read_secret(p, b64=True)
        self.assertIn("base64", str(cm.exception))
