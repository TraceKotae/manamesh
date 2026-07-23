#!/usr/bin/env python3
"""games-control — the runtime tier's one privileged surface (ADR-0045).

A tiny stdlib-only HTTP daemon on msa2's wt0 mesh IP. It exposes exactly five
verbs over a STATIC allowlist of game-pod units (rendered from nix — the same
list that declares the pods):

    GET  /healthz                     tokenless (the Pi's Gatus probe)
    GET  /v1/servers                  bearer    list w/ status + players + uptime
    POST /v1/servers/<name>/start     bearer    systemctl start --no-block
    POST /v1/servers/<name>/stop      bearer    systemctl stop  --no-block
    POST /v1/reap                     bearer    the idle reaper's evaluation (cycle 3):
                                                stop servers running-EMPTY >= idle_minutes
                                                (body {"idle_minutes":20,"grace_minutes":15};
                                                the Kestra flow is the 10-min scheduler)

Player counts are read HOST-LOCALLY against the pod's docker-bridge IP — over
Source RCON (Factorio and Minecraft speak the same protocol) or, for Foundry
(ADR-0052), plain HTTP against its built-in /api/status. RCON credentials and
ports never appear in any mesh policy (ADR-0045).

Runtime mutual exclusion (ADR-0052): a game may declare `exclusive_with` —
starting it while a listed sibling's unit is active answers 409 (the ONE
Foundry license: two worlds, never two running). The systemd ExecCondition on
the instance units (service-pod.nix `exclusiveInstances`) is the backstop for
starts that bypass this daemon.

    GET  /v1/entities                 bearer    the same rows as ONE JSON OBJECT PER
                                                LINE — the OliveTin entity-file format
                                                (an array parses to ZERO entities,
                                                silently; first-deploy finding). The
                                                dashboard's poller writes this verbatim.

/v1/servers stays a proper JSON array — the Kestra idle reaper's API (cycle 3).
Config: argv[1] = JSON file (listen/port/token_file/games{}); see games-control.nix.
"""
import json
import hmac
import re
import struct
import socket
import subprocess
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------------------
# Source RCON (shared by Factorio and Minecraft — same wire protocol)
# ---------------------------------------------------------------------------
SERVERDATA_AUTH = 3
SERVERDATA_AUTH_RESPONSE = 2
SERVERDATA_EXECCOMMAND = 2
SERVERDATA_RESPONSE_VALUE = 0


def rcon_encode(req_id: int, ptype: int, body: str) -> bytes:
    """One RCON packet: <i32 size><i32 id><i32 type><body\\x00><\\x00>."""
    payload = struct.pack("<ii", req_id, ptype) + body.encode("utf-8") + b"\x00\x00"
    return struct.pack("<i", len(payload)) + payload


def _recv_exact(sock, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("rcon: connection closed mid-packet")
        buf += chunk
    return buf


def rcon_decode(sock) -> tuple[int, int, str]:
    """Read one RCON packet from a socket-like (recv) object -> (id, type, body)."""
    (size,) = struct.unpack("<i", _recv_exact(sock, 4))
    payload = _recv_exact(sock, size)
    req_id, ptype = struct.unpack("<ii", payload[:8])
    body = payload[8:-2].decode("utf-8", errors="replace")
    return req_id, ptype, body


def rcon_command(host: str, port: int, password: str, command: str, timeout: float = 5.0) -> str:
    """Auth + run one command, return the response body. Raises on any failure."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(rcon_encode(1, SERVERDATA_AUTH, password))
        # Some servers send an empty RESPONSE_VALUE before the AUTH_RESPONSE.
        req_id, ptype, _ = rcon_decode(sock)
        if ptype == SERVERDATA_RESPONSE_VALUE:
            req_id, ptype, _ = rcon_decode(sock)
        if req_id == -1:
            raise PermissionError("rcon: authentication rejected")
        sock.sendall(rcon_encode(2, SERVERDATA_EXECCOMMAND, command))
        _, _, body = rcon_decode(sock)
        return body


# ---------------------------------------------------------------------------
# Per-flavor player queries
# ---------------------------------------------------------------------------
def parse_factorio_players(text: str) -> tuple[int, list[str]]:
    """'Online players (2):\\n  alice (online)\\n  bob' -> (2, [alice, bob]).

    We only ever ask for ONLINE players, so factorio's per-line ' (online)'
    annotation is redundant noise on the dashboard — strip it.
    """
    m = re.search(r"Online players \((\d+)\)", text)
    count = int(m.group(1)) if m else 0
    names = [
        re.sub(r"\s*\(online\)$", "", ln.strip())
        for ln in text.splitlines()[1:]
        if ln.strip()
    ]
    return count, names


def parse_minecraft_players(text: str) -> tuple[int, list[str]]:
    """'There are 2 of a max of 20 players online: alice, bob' -> (2, [...])."""
    m = re.search(r"There are (\d+)", text)
    count = int(m.group(1)) if m else 0
    names = []
    if ":" in text:
        tail = text.split(":", 1)[1].strip()
        names = [n.strip() for n in tail.split(",") if n.strip()]
    return count, names


def parse_foundry_status(data: dict) -> tuple[int, list[str]]:
    """Foundry /api/status -> (players, []). No names — the endpoint only counts.

    All three states verified live 2026-07-23 (ADR-0052):
      {"active": false, ...}             -> setup screen: 0 — COUNTS AS IDLE
      {"active": true, "users": N, ...}  -> N connected sessions
    A missing `users` on an active world raises (KeyError) -> the caller's
    unknown-players path (-1 = occupied, the fail-safe).
    """
    if not data.get("active"):
        return 0, []
    return int(data["users"]), []


FLAVORS = {
    "factorio": {"command": "/players online", "parse": parse_factorio_players},
    "minecraft": {"command": "list", "parse": parse_minecraft_players},
}


def query_players(game: dict, deps, rcon_password: str) -> tuple[int, list[str]]:
    """Host-local player probe, dispatched by flavor. Raises on any failure."""
    if game["flavor"] == "foundry":
        body = deps.http_get(
            "http://%s:%d/api/status" % (deps.pod_ip(game["container"]), game["status_port"])
        )
        return parse_foundry_status(json.loads(body))
    flavor = FLAVORS[game["flavor"]]
    body = deps.rcon(deps.pod_ip(game["container"]), game["rcon_port"],
                     rcon_password, flavor["command"])
    return flavor["parse"](body)


# ---------------------------------------------------------------------------
# System adapters (injected into the pure core so tests never touch the host)
# ---------------------------------------------------------------------------
class SystemDeps:
    @staticmethod
    def _run(cmd: list[str]) -> str:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return out.stdout.strip()

    def unit_state(self, unit: str) -> str:
        # is-active exits non-zero for inactive — the OUTPUT is the answer either way.
        out = subprocess.run(
            ["systemctl", "is-active", unit], capture_output=True, text=True, timeout=15
        )
        return out.stdout.strip() or "inactive"

    def unit_uptime_minutes(self, unit: str) -> int:
        usec = self._run(
            ["systemctl", "show", unit, "-p", "ActiveEnterTimestampMonotonic", "--value"]
        )
        if not usec or usec == "0":
            return 0
        now = time.clock_gettime(time.CLOCK_MONOTONIC)
        return max(0, int((now - int(usec) / 1e6) / 60))

    def systemctl(self, verb: str, unit: str) -> None:
        subprocess.run(["systemctl", verb, "--no-block", unit], check=True, timeout=15)

    def pod_ip(self, container: str) -> str:
        # The app shares the SIDECAR's netns (ADR-0003), so the sidecar's bridge IP
        # is where the game's RCON/HTTP listener answers from the host.
        return self._run(
            ["docker", "inspect", "-f",
             "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", container]
        )

    rcon = staticmethod(rcon_command)

    @staticmethod
    def http_get(url: str, timeout: float = 5.0) -> str:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")


STATE_MAP = {"active": "running", "activating": "starting", "deactivating": "stopping"}


def server_status(name: str, game: dict, deps, rcon_password: str) -> dict:
    """One entity-file row: name, status, players (display), count, names, uptime."""
    state = STATE_MAP.get(deps.unit_state(game["unit"]), "stopped")
    row = {
        "name": name,
        "status": state,
        "players": "0",
        "players_count": 0,
        "player_names": [],
        "uptime_minutes": 0,
    }
    if state == "running":
        row["uptime_minutes"] = deps.unit_uptime_minutes(game["unit"])
        try:
            count, names = query_players(game, deps, rcon_password)
            row.update(players=str(count), players_count=count, player_names=names)
        except Exception:
            # Booting (listener not up yet) or transiently unreachable — visible, not fatal.
            row.update(players="?", players_count=-1)
    return row


class NdjsonRows(list):
    """Marker type: _reply serializes these one-JSON-object-per-line (the OliveTin
    entity-file format — NOT an array, which OliveTin parses to zero entities)."""


def render_ndjson(rows) -> str:
    return "".join(json.dumps(row) + "\n" for row in rows)


def do_reap(cfg: dict, deps, secrets: dict, idle_state: dict, now_min: float,
            idle_minutes: float, grace_minutes: float) -> dict:
    """The idle reaper's EVALUATION (ADR-0045 cycle 3, amended cadence): stop every
    allowlisted server that has been observed running-EMPTY for >= idle_minutes.

    The Kestra flow owns the schedule and the thresholds; this owns the mechanism —
    the ADR-0041 sandbox boundary makes worker-side logic Pebble-only, and tested
    python beats YAML expressions (deviation recorded in the ADR amendment).

    idle_state: name -> monotonic-minutes timestamp of the FIRST empty sighting,
    held in daemon memory (a daemon restart resets timers = one extra cycle, fine).
    Fail-safe rules: unknown player counts (RCON unreadable, players_count = -1)
    count as OCCUPIED; a server inside its startup grace never arms the timer
    (friends still downloading the map are not "idle"); the reaper only ever stops.
    """
    stopped, watching = [], []
    for name, game in sorted(cfg["games"].items()):
        row = server_status(name, game, deps, secrets.get(name, ""))
        empty = row["status"] == "running" and row["players_count"] == 0
        if not empty or row["uptime_minutes"] < grace_minutes:
            idle_state.pop(name, None)  # occupied / stopped / unknown / fresh -> disarm
            continue
        # Per-game threshold override (ADR-0052): the allowlist entry wins over the
        # flow's request-body default (foundry idles at 60 — a D&D table takes breaks).
        game_idle = float(game.get("idle_minutes", idle_minutes))
        first_empty = idle_state.setdefault(name, now_min)
        empty_for = now_min - first_empty
        if empty_for >= game_idle:
            deps.systemctl("stop", game["unit"])  # the same graceful whole-stack path as a click
            idle_state.pop(name, None)
            stopped.append({"name": name, "empty_minutes": int(empty_for)})
        else:
            watching.append({"name": name, "empty_minutes": int(empty_for)})
    return {"stopped": stopped, "watching": watching}


def route(method: str, path: str, authed: bool, cfg: dict, deps, secrets: dict,
          body: dict | None = None, reap_state: dict | None = None,
          now_min: float | None = None, action_state: dict | None = None):
    """Pure request router -> (http_status, body). No I/O beyond deps."""
    if method == "GET" and path == "/healthz":
        return 200, {"ok": True, "games": sorted(cfg["games"])}
    if not authed:
        return 403, {"error": "forbidden"}
    if method == "GET" and path in ("/v1/servers", "/v1/entities"):
        rows = [
            server_status(n, g, deps, secrets.get(n, ""))
            for n, g in sorted(cfg["games"].items())
        ]
        return 200, (NdjsonRows(rows) if path == "/v1/entities" else rows)
    if method == "POST" and path == "/v1/reap":
        params = body or {}
        report = do_reap(
            cfg, deps, secrets,
            idle_state=reap_state if reap_state is not None else {},
            now_min=now_min if now_min is not None else time.monotonic() / 60,
            idle_minutes=float(params.get("idle_minutes", 20)),
            grace_minutes=float(params.get("grace_minutes", 15)),
        )
        return 200, report
    m = re.fullmatch(r"/v1/servers/([a-z0-9-]+)/(start|stop)", path)
    if method == "POST" and m:
        name, verb = m.group(1), m.group(2)
        game = cfg["games"].get(name)
        if game is None:
            return 404, {"error": f"unknown server {name!r}"}
        # Runtime license exclusion (ADR-0052): refuse a start while an exclusive sibling
        # runs — refuse-to-start by design, never stop-the-other (a click must not kill a
        # live session). Checked BEFORE the cooldown so a refused click doesn't burn the
        # caller's window for the legitimate retry after they stop the sibling.
        if verb == "start":
            for other in game.get("exclusive_with", []):
                sibling = cfg["games"].get(other)
                if sibling and deps.unit_state(sibling["unit"]) in ("active", "activating"):
                    return 409, {"error": f"{name} refused: {other} is running and the "
                                          f"one license allows one world — stop {other} first"}
        # Per-SERVER action cooldown (spam-click guard, 2026-07-03): the dashboard's UI can't
        # live-render entity changes yet (OliveTin #316), so impatient re-clicks are expected —
        # a second start/stop for the SAME server inside the window gets a 429 the dashboard
        # shows as a red failed action with this message. Per-server, never total (friend B is
        # not friend A); the reaper bypasses (it calls systemctl directly, not this route).
        if action_state is not None:
            now = now_min if now_min is not None else time.monotonic() / 60
            cooldown_min = float(cfg.get("action_cooldown_seconds", 60)) / 60
            last = action_state.get(name)
            if last is not None and (now - last) < cooldown_min:
                retry_s = int((cooldown_min - (now - last)) * 60) + 1
                return 429, {"error": f"cooldown — {name} was actioned moments ago; "
                                      f"retry in ~{retry_s}s (the status tile lags ~30s)"}
            action_state[name] = now
        deps.systemctl(verb, game["unit"])  # --no-block: status shows starting/stopping
        return 202, {"ok": True, "server": name, "action": verb}
    return 404, {"error": "not found"}


def check_token(header: str | None, token: str) -> bool:
    """Constant-time bearer check; an empty configured token fails CLOSED."""
    if not token or not header or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header[len("Bearer "):], token)


# ---------------------------------------------------------------------------
# HTTP plumbing
# ---------------------------------------------------------------------------
def make_handler(cfg: dict, deps, token: str, secrets: dict):
    reap_state: dict = {}    # the reaper's idle timers — daemon-lifetime, per make_handler
    action_state: dict = {}  # per-server last-action timestamps (the spam-click cooldown)

    class Handler(BaseHTTPRequestHandler):
        def _read_body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return None
            try:
                return json.loads(self.rfile.read(n))
            except ValueError:
                return None

        def _reply(self, method):
            authed = check_token(self.headers.get("Authorization"), token)
            try:
                code, body = route(method, self.path, authed, cfg, deps, secrets,
                                   body=self._read_body(), reap_state=reap_state,
                                   action_state=action_state)
            except Exception as exc:  # a failing systemctl/docker call, not a crash
                code, body = 500, {"error": str(exc)}
            if isinstance(body, NdjsonRows):
                data = render_ndjson(body).encode()
                ctype = "application/x-ndjson"
            else:
                data = json.dumps(body).encode()
                ctype = "application/json"
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._reply("GET")

        def do_POST(self):
            self._reply("POST")

        def log_message(self, fmt, *args):  # journald via stdout
            sys.stdout.write("%s %s\n" % (self.address_string(), fmt % args))
            sys.stdout.flush()

    return Handler


def main():
    with open(sys.argv[1]) as f:
        cfg = json.load(f)
    with open(cfg["token_file"]) as f:
        token = f.read().strip()
    secrets = {}
    for name, game in cfg["games"].items():
        # Flavor-dependent: RCON games carry a password file; foundry (HTTP status,
        # ADR-0052) has none — its /api/status is unauthenticated by design.
        if "rcon_password_file" in game:
            with open(game["rcon_password_file"]) as f:
                secrets[name] = f.read().strip()
    handler = make_handler(cfg, SystemDeps(), token, secrets)
    # wt0 must exist to bind — retry until netbird-mesh has it up (also Restart=).
    for _ in range(60):
        try:
            srv = ThreadingHTTPServer((cfg["listen"], cfg["port"]), handler)
            break
        except OSError:
            time.sleep(5)
    else:
        sys.exit("games-control: could not bind %s:%s" % (cfg["listen"], cfg["port"]))
    print("games-control: serving %s:%s games=%s" % (cfg["listen"], cfg["port"], sorted(cfg["games"])))
    srv.serve_forever()


if __name__ == "__main__":
    main()
