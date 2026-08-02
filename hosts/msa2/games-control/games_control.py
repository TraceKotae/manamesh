#!/usr/bin/env python3
"""games-control — the runtime tier's one privileged surface (ADR-0045).

A tiny stdlib-only HTTP daemon on msa2's wt0 mesh IP. It exposes exactly four
verbs over a STATIC allowlist of game-pod units (rendered from nix — the same
list that declares the pods):

    GET  /healthz                     tokenless (the Pi's Gatus probe)
    GET  /v1/servers                  bearer    list w/ status + players + uptime
                                                + per-pod resources (see below)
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

`resources` (added for the dashboard's per-pod dials) is the game's APP container
measured against its own cgroup ceiling — how close this server is to the limit
that would actually hurt it (OOM kill, CPU throttling), which is what the page's
rings mean. It is sampled by a BACKGROUND THREAD, never in the request path:
`docker stats --no-stream` costs ~2 s per call, and the dashboard polls every 6 s
from every open tab. Requests serve the last sample and say how old it is.

/v1/servers is a plain JSON array with TWO consumers now — the dashboard and the
update train's offline gate (ADR-0065, which reads only `status`), so fields here
are strictly additive. (The OliveTin-era `/v1/entities` NDJSON twin retired with
ADR-0058: its only consumer was the entity-file poller the hand-rolled page replaced.)
Config: argv[1] = JSON file (listen/port/token_file/games{}); see games-control.nix.
"""
import json
import hmac
import os
import re
import struct
import socket
import subprocess
import sys
import threading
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
# Per-pod resources (the dashboard's cpu/memory dials)
# ---------------------------------------------------------------------------
# Measured on the game's APP container, not the pod as a whole: the sidecar and
# (for Foundry) the pod nginx together burn a rounding error of CPU and a few tens
# of MB, while the cgroup ceilings that matter — factorio's mem_limit 4g,
# minecraft's 12g + cpus 8.0 — are declared on the app container alone. Charging
# the pod's noise against the app's limit would make the ring lie in the one
# direction a limit ring must not.
_MEM_UNITS = {"B": 1, "KIB": 1024, "MIB": 1024**2, "GIB": 1024**3, "TIB": 1024**4,
              "KB": 1000, "MB": 1000**2, "GB": 1000**3, "TB": 1000**4}


def parse_cpu_cores(s: str) -> float | None:
    """docker's CPUPerc '182.35%' -> 1.8235 CORES.

    For cgroup v2 docker computes cpuDelta/systemDelta * onlineCPUs, so the
    percentage is "of one core" and 800% is eight of them — it is NOT already a
    fraction of the container's quota, which is exactly what the dial needs.
    """
    try:
        return float(s.strip().rstrip("%")) / 100.0
    except (ValueError, AttributeError):
        return None


def parse_bytes(s: str) -> int | None:
    """'6.145GiB' -> 6598542950. None on anything unexpected."""
    try:
        t = s.strip().upper()
        for unit in sorted(_MEM_UNITS, key=len, reverse=True):
            if t.endswith(unit):
                return int(float(t[: -len(unit)]) * _MEM_UNITS[unit])
        return int(float(t))
    except (ValueError, AttributeError):
        return None


def parse_mem_usage(s: str) -> tuple[int | None, int | None]:
    """docker's MemUsage '6.145GiB / 12GiB' -> (used, limit) in bytes."""
    try:
        used, limit = s.split("/", 1)
    except (ValueError, AttributeError):
        return None, None
    return parse_bytes(used), parse_bytes(limit)


def pct(part, whole) -> float | None:
    return round(100.0 * part / whole, 1) if part is not None and whole else None


def parse_journal_epoch(text: str) -> int | None:
    """One `journalctl -o json` line -> unix SECONDS, or None.

    `__REALTIME_TIMESTAMP` is microseconds, as a decimal STRING. Empty output is the
    normal answer for a server that has never run — None, so the page shows nothing
    rather than an invented date.
    """
    line = text.strip().splitlines()[-1] if text.strip() else ""
    try:
        return int(json.loads(line)["__REALTIME_TIMESTAMP"]) // 1_000_000
    except (ValueError, KeyError, TypeError):
        return None


def resource_row(stat: dict, limits: dict, host_cores: int) -> dict:
    """One `resources` block from a docker stats row + that container's HostConfig.

    The denominators are the honest ones: a declared cgroup quota where the compose
    file sets one, otherwise the whole box (which IS this container's real ceiling —
    it just makes for a modest ring, so `*_capped` lets the page say which it is
    rather than imply an 8-core game is idling at 3% of some budget it never had).
    """
    cores = parse_cpu_cores(stat.get("CPUPerc", ""))
    used, reported_limit = parse_mem_usage(stat.get("MemUsage", ""))

    nano = limits.get("nano_cpus") or 0
    cpu_capped = nano > 0
    cpu_capacity = (nano / 1e9) if cpu_capped else float(host_cores or 1)

    # HostConfig.Memory is exact when set; docker only reports host RAM as the
    # "limit" for an uncapped container, which is true but is not a cap.
    hard = limits.get("memory") or 0
    mem_capped = hard > 0
    mem_limit = hard if mem_capped else reported_limit

    return {
        "cpu_cores": round(cores, 2) if cores is not None else None,
        "cpu_capacity_cores": round(cpu_capacity, 2),
        "cpu_pct": pct(cores, cpu_capacity),
        "cpu_capped": cpu_capped,
        "mem_bytes": used,
        "mem_limit_bytes": mem_limit,
        "mem_pct": pct(used, mem_limit),
        "mem_capped": mem_capped,
    }


def sample_resources(app_containers: dict, deps, host_cores: int) -> dict:
    """{game: app container} -> {game: resources}. Only for containers that exist.

    `docker ps` first (~60 ms) so a box with every game stopped — the normal state,
    the reaper sees to that — costs one cheap call and never pays for `docker stats`.
    """
    present = deps.running_containers()
    targets = {n: c for n, c in app_containers.items() if c in present}
    if not targets:
        return {}
    names = sorted(set(targets.values()))
    stats = deps.container_stats(names)
    limits = deps.container_limits(names)
    out = {}
    for game, container in targets.items():
        stat = stats.get(container)
        if stat:
            out[game] = resource_row(stat, limits.get(container, {}), host_cores)
    return out


class ResourceCache:
    """Last sample + its age, written by the sampler thread and read by requests.

    A plain dict swap under a lock: readers never block on docker, and a wedged
    docker leaves the previous numbers in place with a growing `age_s` — which the
    page renders as "measuring…" instead of freezing a stale ring at a lie.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._rows: dict = {}
        self._at: float | None = None

    def put(self, rows: dict, now: float) -> None:
        with self._lock:
            self._rows, self._at = rows, now

    def get(self, game: str, now: float) -> dict | None:
        with self._lock:
            row = self._rows.get(game)
            at = self._at
        if row is None or at is None:
            return None
        return dict(row, age_s=max(0, int(now - at)))


def resource_sampler(cfg: dict, deps, cache: ResourceCache, host_cores: int,
                     interval: float, stop: threading.Event) -> None:
    """The sampler loop. Never raises out — a docker hiccup must not kill the daemon."""
    app_containers = {n: g["app_container"] for n, g in cfg["games"].items()
                      if g.get("app_container")}
    while not stop.is_set():
        if app_containers:
            try:
                cache.put(sample_resources(app_containers, deps, host_cores), time.monotonic())
            except Exception as exc:
                print("games-control: resource sample failed: %s" % exc, flush=True)
        stop.wait(interval)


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

    def unit_last_stopped(self, unit: str) -> int | None:
        """Unix seconds of the unit's last activity — for a stopped unit, its stop.

        ⭐ Read from the JOURNAL, not from systemd. `systemctl show -p
        InactiveEnterTimestamp` is the obvious source and returns EMPTY for these
        units: the game pods are `Type=oneshot` + `RemainAfterExit=yes` on the
        default `CollectMode=inactive`, so once one goes inactive systemd garbage
        collects its RUNTIME state — `InvocationID` and every timestamp come back
        blank while `LoadState` still says `loaded`. A unit that a `.timer` holds a
        reference to keeps its timestamps, which is exactly why the systemd idiom
        tests fine against everything else on this host and then silently returns
        nothing for the one class of unit that needed it (Daniel found it on the
        wall: minecraft started, stopped, and "last played" stayed empty).

        The last journal line for a stopped pod IS its stop ("Stopped manamesh pod:
        …"). journald is persistent here (/var/log/journal), so this survives a
        reboot too, which the systemd read never could have. ~5 ms; the `--since`
        bound keeps a never-run server from walking 4 GB of journal.
        """
        out = self._run(["journalctl", "-u", unit, "--since", "-90 days",
                         "-n", "1", "-o", "json", "--output-fields=_PID"])
        return parse_journal_epoch(out)

    def systemctl(self, verb: str, unit: str) -> None:
        subprocess.run(["systemctl", verb, "--no-block", unit], check=True, timeout=15)

    # --- docker, for the resource sampler (background thread only) -------------
    def running_containers(self) -> set[str]:
        return {n for n in self._run(["docker", "ps", "--format", "{{.Names}}"]).splitlines() if n}

    def container_stats(self, names: list[str]) -> dict:
        """{name: docker-stats row}. `--no-stream` samples for ~2 s — that IS the
        cpu measurement window, and the reason this only ever runs off-request."""
        out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{json .}}", *names],
                             capture_output=True, text=True, timeout=30)
        rows = {}
        for line in out.stdout.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("Name"):
                rows[row["Name"]] = row
        return rows

    def container_limits(self, names: list[str]) -> dict:
        """{name: {nano_cpus, memory}} from HostConfig — the DECLARED ceilings
        (compose `cpus:` / `mem_limit:`); 0 means the compose file sets none."""
        out = self._run(["docker", "inspect", "-f",
                         "{{.Name}} {{.HostConfig.NanoCpus}} {{.HostConfig.Memory}}", *names])
        limits = {}
        for line in out.splitlines():
            parts = line.split()
            if len(parts) != 3:
                continue
            try:
                limits[parts[0].lstrip("/")] = {"nano_cpus": int(parts[1]), "memory": int(parts[2])}
            except ValueError:
                continue
        return limits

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


def server_status(name: str, game: dict, deps, rcon_password: str,
                  resources: dict | None = None) -> dict:
    """One status row: name, status, players (display), count, names, uptime — plus,
    for the dashboard, this pod's resource sample and when it was last played.

    `resources` is passed in (the sampler thread owns the docker calls); the reaper
    never asks for it, so its evaluation stays exactly as cheap as it was.
    """
    state = STATE_MAP.get(deps.unit_state(game["unit"]), "stopped")
    row = {
        "name": name,
        "status": state,
        "players": "0",
        "players_count": 0,
        "player_names": [],
        "uptime_minutes": 0,
        "resources": None,
        "last_played_at": None,
    }
    if state == "running":
        row["uptime_minutes"] = deps.unit_uptime_minutes(game["unit"])
        row["resources"] = resources
        try:
            count, names = query_players(game, deps, rcon_password)
            row.update(players=str(count), players_count=count, player_names=names)
        except Exception:
            # Booting (listener not up yet) or transiently unreachable — visible, not fatal.
            row.update(players="?", players_count=-1)
    elif state == "stopped":
        # Only when stopped: a running server shows its uptime instead, and this would
        # otherwise cost every poll a journal read for a fact the card never displays.
        try:
            row["last_played_at"] = deps.unit_last_stopped(game["unit"])
        except Exception:
            pass
    return row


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
          now_min: float | None = None, action_state: dict | None = None,
          resources: ResourceCache | None = None):
    """Pure request router -> (http_status, body). No I/O beyond deps."""
    if method == "GET" and path == "/healthz":
        return 200, {"ok": True, "games": sorted(cfg["games"])}
    if not authed:
        return 403, {"error": "forbidden"}
    if method == "GET" and path == "/v1/servers":
        now = time.monotonic()
        return 200, [
            server_status(n, g, deps, secrets.get(n, ""),
                          resources.get(n, now) if resources else None)
            for n, g in sorted(cfg["games"].items())
        ]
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
        # Per-SERVER action cooldown (spam-click guard, 2026-07-03): a second start/stop
        # for the SAME server inside the window gets a 429 the dashboard surfaces with this
        # message. Per-server, never total (friend B is not friend A); the reaper bypasses
        # (it calls systemctl directly, not this route). The page mirrors the window
        # client-side, so a well-behaved tab never sends the doomed request — this remains
        # the authority for tabs that are not well behaved.
        if action_state is not None:
            now = now_min if now_min is not None else time.monotonic() / 60
            cooldown_min = float(cfg.get("action_cooldown_seconds", 60)) / 60
            last = action_state.get(name)
            if last is not None and (now - last) < cooldown_min:
                retry_s = int((cooldown_min - (now - last)) * 60) + 1
                return 429, {"error": f"cooldown — {name} was actioned moments ago; "
                                      f"retry in ~{retry_s}s"}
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
def make_handler(cfg: dict, deps, token: str, secrets: dict,
                 resources: ResourceCache | None = None):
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
                                   action_state=action_state, resources=resources)
            except Exception as exc:  # a failing systemctl/docker call, not a crash
                code, body = 500, {"error": str(exc)}
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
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
    deps = SystemDeps()

    # The per-pod resource sample runs off-request in one daemon thread: `docker stats`
    # costs ~2 s, and every open dashboard tab polls /v1/servers every 6 s. Interval is
    # deliberately slower than that poll — the numbers move slowly, the rows carry
    # `age_s`, and nothing on the page benefits from measuring more often than the box.
    resources = ResourceCache()
    stop = threading.Event()
    threading.Thread(
        target=resource_sampler,
        args=(cfg, deps, resources, os.cpu_count() or 1,
              float(cfg.get("resource_sample_seconds", 10)), stop),
        name="resource-sampler", daemon=True,
    ).start()

    handler = make_handler(cfg, deps, token, secrets, resources)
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
