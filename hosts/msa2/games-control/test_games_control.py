"""games-control unit tests (stdlib unittest; run by the flake check `games-control-tests`).

Everything hostful is behind a FakeDeps — no docker, no systemd, no sockets
(the RCON wire format is tested against hand-built byte strings).
"""
import struct
import unittest

import games_control as gc


class FakeSock:
    """recv()-only stand-in fed from a byte buffer."""

    def __init__(self, data: bytes):
        self.data = data

    def recv(self, n: int) -> bytes:
        chunk, self.data = self.data[:n], self.data[n:]
        return chunk


def packet(req_id, ptype, body=""):
    return gc.rcon_encode(req_id, ptype, body)


class RconWireTests(unittest.TestCase):
    def test_encode_layout(self):
        pkt = gc.rcon_encode(7, gc.SERVERDATA_EXECCOMMAND, "list")
        size = struct.unpack("<i", pkt[:4])[0]
        self.assertEqual(size, len(pkt) - 4)  # size excludes itself
        self.assertEqual(struct.unpack("<ii", pkt[4:12]), (7, 2))
        self.assertEqual(pkt[12:], b"list\x00\x00")

    def test_decode_roundtrip(self):
        rid, ptype, body = gc.rcon_decode(FakeSock(packet(9, 0, "pong")))
        self.assertEqual((rid, ptype, body), (9, 0, "pong"))

    def test_decode_truncated_raises(self):
        with self.assertRaises(ConnectionError):
            gc.rcon_decode(FakeSock(packet(9, 0, "pong")[:6]))


class PlayerParsingTests(unittest.TestCase):
    def test_factorio_two_players_strips_online_annotation(self):
        count, names = gc.parse_factorio_players(
            "Online players (2):\n  alice (online)\n  bob"
        )
        self.assertEqual(count, 2)
        self.assertEqual(names, ["alice", "bob"])

    def test_factorio_empty(self):
        self.assertEqual(gc.parse_factorio_players("Online players (0):"), (0, []))

    def test_minecraft_two_players(self):
        count, names = gc.parse_minecraft_players(
            "There are 2 of a max of 20 players online: alice, bob"
        )
        self.assertEqual((count, names), (2, ["alice", "bob"]))

    def test_minecraft_empty(self):
        count, names = gc.parse_minecraft_players(
            "There are 0 of a max of 20 players online:"
        )
        self.assertEqual((count, names), (0, []))


class FakeDeps:
    def __init__(self, state="inactive", uptime=0, rcon_body="", rcon_error=None):
        self.state = state
        self.uptime = uptime
        self.rcon_body = rcon_body
        self.rcon_error = rcon_error
        self.calls = []

    def unit_state(self, unit):
        return self.state

    def unit_uptime_minutes(self, unit):
        return self.uptime

    def pod_ip(self, container):
        return "172.20.0.2"

    def rcon(self, host, port, password, command, timeout=5.0):
        if self.rcon_error:
            raise self.rcon_error
        return self.rcon_body

    def systemctl(self, verb, unit):
        self.calls.append((verb, unit))


CFG = {
    "games": {
        "factorio": {
            "unit": "manamesh-pod-factorio.service",
            "container": "factorio-sidecar",
            "rcon_port": 27015,
            "rcon_password_file": "/dev/null",
            "flavor": "factorio",
        }
    }
}
SECRETS = {"factorio": "hunter2"}


class ServerStatusTests(unittest.TestCase):
    def test_running_with_players(self):
        deps = FakeDeps(state="active", uptime=42, rcon_body="Online players (1):\n  alice")
        row = gc.server_status("factorio", CFG["games"]["factorio"], deps, "pw")
        self.assertEqual(row["status"], "running")
        self.assertEqual(row["players_count"], 1)
        self.assertEqual(row["player_names"], ["alice"])
        self.assertEqual(row["uptime_minutes"], 42)

    def test_starting_is_visible(self):
        deps = FakeDeps(state="activating")
        row = gc.server_status("factorio", CFG["games"]["factorio"], deps, "pw")
        self.assertEqual(row["status"], "starting")
        self.assertEqual(row["players_count"], 0)

    def test_rcon_down_marks_unknown_players(self):
        deps = FakeDeps(state="active", rcon_error=ConnectionRefusedError())
        row = gc.server_status("factorio", CFG["games"]["factorio"], deps, "pw")
        self.assertEqual(row["status"], "running")
        self.assertEqual(row["players"], "?")
        self.assertEqual(row["players_count"], -1)

    def test_stopped(self):
        row = gc.server_status("factorio", CFG["games"]["factorio"], FakeDeps(), "pw")
        self.assertEqual(row["status"], "stopped")


class RouteTests(unittest.TestCase):
    def test_healthz_is_tokenless(self):
        code, body = gc.route("GET", "/healthz", False, CFG, FakeDeps(), SECRETS)
        self.assertEqual(code, 200)
        self.assertEqual(body["games"], ["factorio"])

    def test_everything_else_needs_auth(self):
        for method, path in [("GET", "/v1/servers"), ("POST", "/v1/servers/factorio/start")]:
            code, _ = gc.route(method, path, False, CFG, FakeDeps(), SECRETS)
            self.assertEqual(code, 403, path)

    def test_servers_is_a_plain_json_array(self):
        code, body = gc.route("GET", "/v1/servers", True, CFG, FakeDeps(), SECRETS)
        self.assertEqual(code, 200)
        self.assertIsInstance(body, list)
        self.assertNotIsInstance(body, gc.NdjsonRows)  # the reaper API stays an array
        self.assertEqual(body[0]["name"], "factorio")

    def test_entities_is_ndjson_marked(self):
        # OliveTin parses a JSON ARRAY to zero entities, silently (first-deploy
        # finding) — the entity endpoint must carry the one-object-per-line marker.
        code, body = gc.route("GET", "/v1/entities", True, CFG, FakeDeps(), SECRETS)
        self.assertEqual(code, 200)
        self.assertIsInstance(body, gc.NdjsonRows)
        self.assertEqual(body[0]["name"], "factorio")

    def test_entities_needs_auth(self):
        code, _ = gc.route("GET", "/v1/entities", False, CFG, FakeDeps(), SECRETS)
        self.assertEqual(code, 403)

    def test_render_ndjson_one_object_per_line(self):
        import json

        text = gc.render_ndjson([{"a": 1}, {"b": 2}])
        lines = text.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(text.endswith("\n"))
        self.assertEqual([json.loads(ln) for ln in lines], [{"a": 1}, {"b": 2}])

    def test_start_hits_the_allowlisted_unit(self):
        deps = FakeDeps()
        code, body = gc.route("POST", "/v1/servers/factorio/start", True, CFG, deps, SECRETS)
        self.assertEqual(code, 202)
        self.assertEqual(deps.calls, [("start", "manamesh-pod-factorio.service")])

    def test_unknown_server_is_404(self):
        deps = FakeDeps()
        code, _ = gc.route("POST", "/v1/servers/minecraft/start", True, CFG, deps, SECRETS)
        self.assertEqual(code, 404)
        self.assertEqual(deps.calls, [])

    def test_unknown_verb_is_404(self):
        code, _ = gc.route("POST", "/v1/servers/factorio/restart", True, CFG, FakeDeps(), SECRETS)
        self.assertEqual(code, 404)

    def test_path_traversal_shapes_rejected(self):
        code, _ = gc.route("POST", "/v1/servers/../evil/start", True, CFG, FakeDeps(), SECRETS)
        self.assertEqual(code, 404)


class ReaperTests(unittest.TestCase):
    """do_reap: arm -> hold -> stop on the amended cadence (10-min polls, >=20 min empty)."""

    def _row(self, deps):
        return CFG["games"]["factorio"]

    def test_arms_then_stops_after_threshold(self):
        deps = FakeDeps(state="active", uptime=60, rcon_body="Online players (0):")
        state = {}
        r1 = gc.do_reap(CFG, deps, SECRETS, state, now_min=100.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(r1["stopped"], [])
        self.assertEqual(r1["watching"], [{"name": "factorio", "empty_minutes": 0}])
        r2 = gc.do_reap(CFG, deps, SECRETS, state, now_min=110.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(r2["watching"], [{"name": "factorio", "empty_minutes": 10}])
        self.assertEqual(deps.calls, [])
        r3 = gc.do_reap(CFG, deps, SECRETS, state, now_min=120.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(r3["stopped"], [{"name": "factorio", "empty_minutes": 20}])
        self.assertEqual(deps.calls, [("stop", "manamesh-pod-factorio.service")])
        self.assertEqual(state, {})  # timer cleared after the stop

    def test_players_returning_disarms(self):
        deps = FakeDeps(state="active", uptime=60, rcon_body="Online players (0):")
        state = {}
        gc.do_reap(CFG, deps, SECRETS, state, now_min=100.0, idle_minutes=20, grace_minutes=15)
        self.assertIn("factorio", state)
        deps.rcon_body = "Online players (1):\n  alice"
        gc.do_reap(CFG, deps, SECRETS, state, now_min=110.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(state, {})
        deps.rcon_body = "Online players (0):"
        r = gc.do_reap(CFG, deps, SECRETS, state, now_min=125.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(r["watching"], [{"name": "factorio", "empty_minutes": 0}])  # re-armed fresh

    def test_unknown_players_counts_as_occupied(self):
        deps = FakeDeps(state="active", uptime=60, rcon_error=ConnectionRefusedError())
        state = {"factorio": 50.0}  # even a pre-armed timer is dropped
        r = gc.do_reap(CFG, deps, SECRETS, state, now_min=100.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual((r["stopped"], r["watching"], state), ([], [], {}))
        self.assertEqual(deps.calls, [])

    def test_startup_grace_never_arms(self):
        deps = FakeDeps(state="active", uptime=5, rcon_body="Online players (0):")
        state = {}
        r = gc.do_reap(CFG, deps, SECRETS, state, now_min=100.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual((r["stopped"], r["watching"], state), ([], [], {}))

    def test_stopped_server_untouched(self):
        deps = FakeDeps(state="inactive")
        r = gc.do_reap(CFG, deps, SECRETS, {}, now_min=100.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual((r["stopped"], r["watching"]), ([], []))
        self.assertEqual(deps.calls, [])

    def test_action_cooldown_per_server(self):
        deps = FakeDeps()
        state = {}
        code, _ = gc.route("POST", "/v1/servers/factorio/start", True, CFG, deps, SECRETS,
                           action_state=state, now_min=100.0)
        self.assertEqual(code, 202)
        code, body = gc.route("POST", "/v1/servers/factorio/stop", True, CFG, deps, SECRETS,
                              action_state=state, now_min=100.5)  # 30s later
        self.assertEqual(code, 429)
        self.assertIn("cooldown", body["error"])
        self.assertEqual(deps.calls, [("start", "manamesh-pod-factorio.service")])
        code, _ = gc.route("POST", "/v1/servers/factorio/stop", True, CFG, deps, SECRETS,
                           action_state=state, now_min=101.1)  # past the 60s window
        self.assertEqual(code, 202)

    def test_cooldown_is_per_server_not_total(self):
        two = {"games": dict(CFG["games"], minecraft={
            "unit": "manamesh-pod-minecraft.service", "container": "minecraft-sidecar",
            "rcon_port": 25575, "rcon_password_file": "/dev/null", "flavor": "minecraft"})}
        deps = FakeDeps()
        state = {}
        code, _ = gc.route("POST", "/v1/servers/factorio/start", True, two, deps, SECRETS,
                           action_state=state, now_min=100.0)
        self.assertEqual(code, 202)
        code, _ = gc.route("POST", "/v1/servers/minecraft/start", True, two, deps, SECRETS,
                           action_state=state, now_min=100.1)  # other server, 6s later
        self.assertEqual(code, 202)

    def test_route_reap_needs_auth_and_honors_body(self):
        deps = FakeDeps(state="active", uptime=60, rcon_body="Online players (0):")
        code, _ = gc.route("POST", "/v1/reap", False, CFG, deps, SECRETS)
        self.assertEqual(code, 403)
        state = {"factorio": 90.0}
        code, report = gc.route("POST", "/v1/reap", True, CFG, deps, SECRETS,
                                body={"idle_minutes": 5}, reap_state=state, now_min=100.0)
        self.assertEqual(code, 200)
        self.assertEqual(report["stopped"], [{"name": "factorio", "empty_minutes": 10}])


class TokenTests(unittest.TestCase):
    def test_good_token(self):
        self.assertTrue(gc.check_token("Bearer sekrit", "sekrit"))

    def test_wrong_token(self):
        self.assertFalse(gc.check_token("Bearer nope", "sekrit"))

    def test_missing_header(self):
        self.assertFalse(gc.check_token(None, "sekrit"))

    def test_empty_configured_token_fails_closed(self):
        self.assertFalse(gc.check_token("Bearer ", ""))


if __name__ == "__main__":
    unittest.main()
