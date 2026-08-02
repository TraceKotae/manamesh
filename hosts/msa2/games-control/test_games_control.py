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

    # Foundry /api/status — the three states verified live 2026-07-23 (ADR-0052).
    def test_foundry_setup_screen_counts_as_idle(self):
        count, names = gc.parse_foundry_status({"active": False, "version": "14.365"})
        self.assertEqual((count, names), (0, []))

    def test_foundry_active_world_with_player(self):
        count, names = gc.parse_foundry_status(
            {"active": True, "world": "pirate-campaign", "system": "dnd5e",
             "users": 1, "uptime": 118652}
        )
        self.assertEqual((count, names), (1, []))

    def test_foundry_active_world_empty(self):
        count, _ = gc.parse_foundry_status({"active": True, "users": 0})
        self.assertEqual(count, 0)

    def test_foundry_missing_users_raises_to_the_unknown_path(self):
        # An active world WITHOUT a count must land in the caller's except (-1 =
        # occupied, the fail-safe) — never a silent 0 that the reaper would kill.
        with self.assertRaises(KeyError):
            gc.parse_foundry_status({"active": True, "version": "15.0"})


class FakeDeps:
    def __init__(self, state="inactive", uptime=0, rcon_body="", rcon_error=None,
                 http_body="", http_error=None, states=None, last_stopped=None,
                 present=(), stats=None, limits=None):
        self.state = state
        self.states = states or {}  # per-unit override (exclusion tests); falls back to state
        self.uptime = uptime
        self.rcon_body = rcon_body
        self.rcon_error = rcon_error
        self.http_body = http_body
        self.http_error = http_error
        self.last_stopped = last_stopped
        self.present = set(present)
        self.stats = stats or {}
        self.limits = limits or {}
        self.calls = []
        self.docker_calls = []

    def unit_state(self, unit):
        return self.states.get(unit, self.state)

    def unit_uptime_minutes(self, unit):
        return self.uptime

    def unit_last_stopped(self, unit):
        return self.last_stopped

    def pod_ip(self, container):
        return "172.20.0.2"

    def running_containers(self):
        self.docker_calls.append("ps")
        return self.present

    def container_stats(self, names):
        self.docker_calls.append(("stats", tuple(names)))
        return {n: self.stats[n] for n in names if n in self.stats}

    def container_limits(self, names):
        self.docker_calls.append(("limits", tuple(names)))
        return {n: self.limits.get(n, {}) for n in names}

    def rcon(self, host, port, password, command, timeout=5.0):
        if self.rcon_error:
            raise self.rcon_error
        return self.rcon_body

    def http_get(self, url, timeout=5.0):
        if self.http_error:
            raise self.http_error
        return self.http_body

    def systemctl(self, verb, unit):
        self.calls.append((verb, unit))


CFG = {
    "games": {
        "factorio": {
            "unit": "manamesh-pod-factorio.service",
            "container": "factorio-sidecar",
            "app_container": "factorio-app",
            "rcon_port": 27015,
            "rcon_password_file": "/dev/null",
            "flavor": "factorio",
        }
    }
}
SECRETS = {"factorio": "hunter2"}

# The ADR-0052 shape: two Foundry worlds, HTTP status (no RCON fields), mutually
# exclusive, per-game idle threshold. Foundry entries carry NO secrets.
PIRATES = {
    "unit": "manamesh-pod-foundryvtt-pirates.service",
    "container": "foundryvtt-pirates-sidecar",
    "status_port": 30000,
    "flavor": "foundry",
    "idle_minutes": 60,
    "exclusive_with": ["avernus"],
}
AVERNUS = {
    "unit": "manamesh-pod-foundryvtt-avernus.service",
    "container": "foundryvtt-avernus-sidecar",
    "status_port": 30000,
    "flavor": "foundry",
    "idle_minutes": 60,
    "exclusive_with": ["pirates"],
}
FOUNDRY_CFG = {"games": {"pirates": PIRATES, "avernus": AVERNUS}}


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

    def test_foundry_running_occupied_no_rcon_no_secret(self):
        deps = FakeDeps(state="active", uptime=42,
                        http_body='{"active": true, "users": 2}')
        row = gc.server_status("pirates", PIRATES, deps, "")  # no secret exists
        self.assertEqual(row["status"], "running")
        self.assertEqual(row["players_count"], 2)
        self.assertEqual(row["player_names"], [])  # foundry reports counts, not names

    def test_foundry_setup_screen_is_zero_players(self):
        deps = FakeDeps(state="active", uptime=42, http_body='{"active": false}')
        row = gc.server_status("pirates", PIRATES, deps, "")
        self.assertEqual(row["players_count"], 0)

    def test_foundry_http_down_marks_unknown_players(self):
        deps = FakeDeps(state="active", uptime=1, http_error=ConnectionRefusedError())
        row = gc.server_status("pirates", PIRATES, deps, "")
        self.assertEqual((row["players"], row["players_count"]), ("?", -1))


class ResourceParsingTests(unittest.TestCase):
    """docker's human-formatted stats -> the numbers the dashboard's dials divide."""

    def test_cpu_perc_is_cores_not_a_quota_fraction(self):
        # cgroup v2: docker reports cpuDelta/systemDelta * onlineCPUs, so 800% is
        # eight cores. Reading it as "80% of something" would understate by 10x.
        self.assertAlmostEqual(gc.parse_cpu_cores("182.35%"), 1.8235)
        self.assertAlmostEqual(gc.parse_cpu_cores("800.00%"), 8.0)
        self.assertAlmostEqual(gc.parse_cpu_cores("0.00%"), 0.0)

    def test_cpu_perc_junk_is_none_not_zero(self):
        # None renders as "measuring…"; a silent 0.0 would draw an empty ring and
        # claim the server is idle.
        self.assertIsNone(gc.parse_cpu_cores("--"))
        self.assertIsNone(gc.parse_cpu_cores(None))

    def test_mem_usage_pair(self):
        used, limit = gc.parse_mem_usage("6.145GiB / 12GiB")
        self.assertEqual(used, int(6.145 * 1024**3))
        self.assertEqual(limit, 12 * 1024**3)

    def test_mem_units_binary_and_decimal(self):
        self.assertEqual(gc.parse_bytes("512MiB"), 512 * 1024**2)
        self.assertEqual(gc.parse_bytes("1.5GB"), int(1.5 * 1000**3))
        self.assertEqual(gc.parse_bytes("904B"), 904)

    def test_mem_usage_junk(self):
        self.assertEqual(gc.parse_mem_usage("--"), (None, None))

    def test_declared_quota_is_the_denominator(self):
        # minecraft: cpus "8.0" + mem_limit 12g -> the ring is a fraction of what
        # the cgroup will actually allow, so a full ring means throttled/OOM-close.
        row = gc.resource_row(
            {"CPUPerc": "186.00%", "MemUsage": "6GiB / 12GiB"},
            {"nano_cpus": 8_000_000_000, "memory": 12 * 1024**3},
            host_cores=32,
        )
        self.assertEqual(row["cpu_capacity_cores"], 8.0)
        self.assertTrue(row["cpu_capped"])
        self.assertEqual(row["cpu_pct"], 23.2)
        self.assertEqual(row["mem_limit_bytes"], 12 * 1024**3)
        self.assertTrue(row["mem_capped"])
        self.assertEqual(row["mem_pct"], 50.0)

    def test_uncapped_falls_back_to_the_box_and_says_so(self):
        # No compose ceiling: the box IS the real ceiling, but the page must be able
        # to tell an honest sliver from a budget the container never had.
        row = gc.resource_row(
            {"CPUPerc": "64.00%", "MemUsage": "1.2GiB / 91.99GiB"},
            {"nano_cpus": 0, "memory": 0},
            host_cores=32,
        )
        self.assertEqual(row["cpu_capacity_cores"], 32.0)
        self.assertFalse(row["cpu_capped"])
        self.assertEqual(row["cpu_pct"], 2.0)
        self.assertFalse(row["mem_capped"])
        self.assertEqual(row["mem_limit_bytes"], gc.parse_bytes("91.99GiB"))


class ResourceSamplingTests(unittest.TestCase):
    STATS = {"factorio-app": {"CPUPerc": "95.00%", "MemUsage": "1GiB / 4GiB"}}
    LIMITS = {"factorio-app": {"nano_cpus": 0, "memory": 4 * 1024**3}}

    def test_samples_only_containers_that_exist(self):
        deps = FakeDeps(present={"factorio-app"}, stats=self.STATS, limits=self.LIMITS)
        out = gc.sample_resources({"factorio": "factorio-app", "minecraft": "minecraft-app"},
                                  deps, host_cores=32)
        self.assertEqual(list(out), ["factorio"])
        self.assertEqual(out["factorio"]["mem_pct"], 25.0)

    def test_nothing_running_never_calls_docker_stats(self):
        # The normal state of this estate (everything on-demand, reaper enforced):
        # it must cost one cheap `docker ps`, not a 2 s stats sample, forever.
        deps = FakeDeps(present=set())
        self.assertEqual(gc.sample_resources({"factorio": "factorio-app"}, deps, 32), {})
        self.assertEqual(deps.docker_calls, ["ps"])

    def test_cache_reports_age_and_misses_cleanly(self):
        cache = gc.ResourceCache()
        self.assertIsNone(cache.get("factorio", now=100.0))
        cache.put({"factorio": {"cpu_pct": 12.0}}, now=100.0)
        self.assertEqual(cache.get("factorio", now=107.0)["age_s"], 7)
        self.assertIsNone(cache.get("minecraft", now=107.0))

    def test_running_row_carries_the_sample_stopped_row_does_not(self):
        deps = FakeDeps(state="active", uptime=30, rcon_body="Online players (0):")
        row = gc.server_status("factorio", CFG["games"]["factorio"], deps, "pw",
                               resources={"cpu_pct": 11.9, "age_s": 3})
        self.assertEqual(row["resources"]["cpu_pct"], 11.9)
        stopped = gc.server_status("factorio", CFG["games"]["factorio"], FakeDeps(), "pw",
                                   resources={"cpu_pct": 11.9})
        self.assertIsNone(stopped["resources"])  # a stopped pod has no load to report

    def test_stopped_row_carries_last_played(self):
        deps = FakeDeps(last_stopped=1785690913)
        row = gc.server_status("factorio", CFG["games"]["factorio"], deps, "pw")
        self.assertEqual(row["last_played_at"], 1785690913)

    def test_last_played_unknown_is_none_not_a_guess(self):
        deps = FakeDeps(last_stopped=None)
        self.assertIsNone(gc.server_status("factorio", CFG["games"]["factorio"], deps, "pw")
                          ["last_played_at"])


class JournalTimestampTests(unittest.TestCase):
    """"last played" comes from the JOURNAL, and this is why.

    `systemctl show -p InactiveEnterTimestamp` returns EMPTY for the game pods:
    they are Type=oneshot + RemainAfterExit=yes on the default
    CollectMode=inactive, so systemd garbage-collects a stopped unit's runtime
    state (InvocationID and every timestamp blank, LoadState still `loaded`).
    Units a .timer references keep theirs — which is why the systemd idiom passed
    every test against hoststats.service and then shipped a permanently empty
    field for the units that actually needed it.
    """

    # Verbatim shape of `journalctl -u <unit> -n 1 -o json --output-fields=_PID`.
    LINE = ('{"__REALTIME_TIMESTAMP":"1785706048830546","_PID":"1975685",'
            '"MESSAGE":"Stopped manamesh pod: factorio."}')

    def test_microseconds_become_seconds(self):
        self.assertEqual(gc.parse_journal_epoch(self.LINE), 1785706048)

    def test_never_run_server_yields_none(self):
        # journalctl prints NOTHING for a unit with no entries in the window.
        self.assertIsNone(gc.parse_journal_epoch(""))
        self.assertIsNone(gc.parse_journal_epoch("\n"))

    def test_only_the_last_line_is_read(self):
        self.assertEqual(gc.parse_journal_epoch("noise\n" + self.LINE), 1785706048)

    def test_garbage_never_becomes_a_date(self):
        # A wrong date on the wall is worse than no date: every bad shape is None.
        for junk in ("-- No entries --", "{}", '{"__REALTIME_TIMESTAMP":"abc"}', "null"):
            self.assertIsNone(gc.parse_journal_epoch(junk), junk)

    def test_reaper_never_pays_for_resources(self):
        # do_reap builds rows too; if it started touching the resource cache (or
        # docker) the 10-min evaluation would inherit the sampler's cost.
        deps = FakeDeps(state="active", uptime=60, rcon_body="Online players (0):")
        gc.do_reap(CFG, deps, SECRETS, {}, now_min=100.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(deps.docker_calls, [])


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
        # Two consumers depend on this being an array of rows keyed by `status`:
        # the dashboard and the update train's offline gate (ADR-0065).
        code, body = gc.route("GET", "/v1/servers", True, CFG, FakeDeps(), SECRETS)
        self.assertEqual(code, 200)
        self.assertIsInstance(body, list)
        self.assertEqual(body[0]["name"], "factorio")
        self.assertEqual(body[0]["status"], "stopped")

    def test_entities_route_is_retired(self):
        # ADR-0058 replaced the OliveTin entity-file poller that was its only
        # consumer; the route left with it (and was never in the nginx allowlist).
        code, _ = gc.route("GET", "/v1/entities", True, CFG, FakeDeps(), SECRETS)
        self.assertEqual(code, 404)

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


class ExclusionTests(unittest.TestCase):
    """ADR-0052: one license — a start while the exclusive sibling runs is a 409."""

    def test_start_refused_while_sibling_active(self):
        deps = FakeDeps(states={"manamesh-pod-foundryvtt-pirates.service": "active"})
        code, body = gc.route("POST", "/v1/servers/avernus/start", True, FOUNDRY_CFG, deps, {})
        self.assertEqual(code, 409)
        self.assertIn("pirates", body["error"])
        self.assertEqual(deps.calls, [])  # refused = nothing actioned

    def test_start_refused_while_sibling_activating(self):
        deps = FakeDeps(states={"manamesh-pod-foundryvtt-pirates.service": "activating"})
        code, _ = gc.route("POST", "/v1/servers/avernus/start", True, FOUNDRY_CFG, deps, {})
        self.assertEqual(code, 409)

    def test_start_allowed_when_sibling_stopped(self):
        deps = FakeDeps()  # everything inactive
        code, _ = gc.route("POST", "/v1/servers/avernus/start", True, FOUNDRY_CFG, deps, {})
        self.assertEqual(code, 202)
        self.assertEqual(deps.calls, [("start", "manamesh-pod-foundryvtt-avernus.service")])

    def test_stop_never_blocked_by_exclusion(self):
        deps = FakeDeps(states={
            "manamesh-pod-foundryvtt-pirates.service": "active",
            "manamesh-pod-foundryvtt-avernus.service": "active",
        })  # even the illegal both-up state must remain stoppable
        code, _ = gc.route("POST", "/v1/servers/avernus/stop", True, FOUNDRY_CFG, deps, {})
        self.assertEqual(code, 202)

    def test_refusal_does_not_burn_the_cooldown(self):
        deps = FakeDeps(states={"manamesh-pod-foundryvtt-pirates.service": "active"})
        action_state = {}
        code, _ = gc.route("POST", "/v1/servers/avernus/start", True, FOUNDRY_CFG, deps, {},
                           action_state=action_state, now_min=100.0)
        self.assertEqual(code, 409)
        self.assertEqual(action_state, {})  # the legitimate retry after a stop is not 429'd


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

    def test_per_game_idle_override_wins_over_the_request_default(self):
        # ADR-0052: foundry idles at 60 (allowlist) while the flow body says 20 —
        # empty for 30 min must NOT stop it; 60 must.
        one = {"games": {"pirates": PIRATES}}
        deps = FakeDeps(state="active", uptime=90, http_body='{"active": true, "users": 0}')
        state = {"pirates": 100.0}
        r = gc.do_reap(one, deps, {}, state, now_min=130.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(r["stopped"], [])
        self.assertEqual(r["watching"], [{"name": "pirates", "empty_minutes": 30}])
        r = gc.do_reap(one, deps, {}, state, now_min=160.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(r["stopped"], [{"name": "pirates", "empty_minutes": 60}])
        self.assertEqual(deps.calls, [("stop", "manamesh-pod-foundryvtt-pirates.service")])

    def test_foundry_setup_screen_arms_the_idle_timer(self):
        # Daniel's rule (ADR-0052): a world parked at /setup is reclaimable.
        one = {"games": {"pirates": PIRATES}}
        deps = FakeDeps(state="active", uptime=90, http_body='{"active": false}')
        state = {}
        r = gc.do_reap(one, deps, {}, state, now_min=100.0, idle_minutes=20, grace_minutes=15)
        self.assertEqual(r["watching"], [{"name": "pirates", "empty_minutes": 0}])
        self.assertIn("pirates", state)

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
