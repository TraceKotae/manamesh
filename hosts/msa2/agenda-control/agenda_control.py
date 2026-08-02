#!/usr/bin/env python3
"""agenda-control — close a task from the wall, then ring taskmesh (ADR-0067).

The hub's FIRST write path. Shape is games-control's (ADR-0045), deliberately: a
stdlib-python HTTP API bound to msa2's wt0 mesh IP, a STATIC verb allowlist, bearer token
on the action verbs, tokenless /healthz for the Pi's Gatus pull probe, and a pure router
that unit-tests without a socket.

    GET  /healthz                  tokenless (Gatus)
    POST /v1/tasks/<id>/close      bearer — close in Todoist, then ring taskmesh-sync

WHY A SPOKE AND NOT THE HUB REPO (Daniel, 2026-08-02). The obvious design was to commit
the close into the taskmesh hub repo, the canonical git-markdown copy. It is the wrong
one. ADR-0044 says "v1 humans edit in the SPOKES", and the hub repo's own
docs/obsidian-integration.md parks hub-file human editing behind two unbuilt rungs — a
`capture/` ingester for new tasks and a hardened YAML parser for edits. Writing to a
spoke needs neither: the wall becomes just another Todoist client, the reconciler stays
the only thing that writes spokes, and there is no two-writer race to reason about.

WHY TODOIST AND NOT CLICKUP, given ClickUp is the Reclaim feed (ADR-0044: Todoist has no
start-date concept, so it CANNOT be the Reclaim feed): the write is far cheaper on the
Todoist side. Todoist close is one call, POST /api/v1/tasks/<id>/close. ClickUp close
means first fetching the list to discover its exact `type:"closed"` status name, and
ClickUp creates additionally carry assignee/Space/ClickApp ceremony. So the wall closes
in Todoist and the reconciler propagates todoist -> hub -> clickup -> Reclaim, which also
exercises the whole sync chain on every tap.

ORDERING IS THE SAFETY PROPERTY. The close is made DURABLE IN TODOIST BEFORE the bell
rings, and taskmesh pulls deltas by sync_token. So a ring that is cancelled, or that
fails outright, costs propagation LATENCY and never the tap. taskmesh-sync is
`concurrency: limit 1, behavior: CANCEL`, meaning an overlapping execution is cancelled
at ADMISSION — it never enters the reconciler, so there is no half-sync to fear; the next
hourly tick sweeps up. The doorbell is best-effort BY DESIGN, not by tolerance.

The ring is COALESCED (Daniel: a minute from the latest interaction; speed is not the
objective). Closing six tasks in a row must be one execution, not six of which five are
cancelled — pointless churn in an executions list that already has the unsorted-search
trap. Trailing debounce: every close pushes the ring out to now + delay.

Config: argv[1] = JSON file (listen/port/token_file/todoist_token_file/kestra{}/ring_delay_s);
see agenda-control.nix. No secret is ever passed on argv — /proc/<pid>/cmdline is world-readable.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TODOIST_API = "https://api.todoist.com/api/v1"

# Todoist unified-v1 ids are short alphanumeric strings ("6h8V2CPWX9FXQ6Hq"). Anchored and
# strict on purpose: this value is interpolated into an upstream URL path, so anything with
# a slash or a dot could walk the request onto a DIFFERENT Todoist endpoint. Reject, never
# sanitize — a rejected id is a 400 the wall can show, a sanitized one is a silent wrong call.
TASK_ID = re.compile(r"^[A-Za-z0-9_-]{4,48}$")


# ---------------------------------------------------------------- outbound


class Deps:
    """Real I/O, injected so the router unit-tests without a socket or a token."""

    def __init__(self, cfg: dict, todoist_token: str, kestra_password: str):
        self.cfg = cfg
        self.todoist_token = todoist_token
        self.kestra_password = kestra_password

    def _scrub(self, text: str) -> str:
        """Never let our own credential ride an error message out to the wall.

        The 502 body is RENDERED ON THE PANEL, which every acc_hub viewer can read. An
        upstream that echoes the request (some APIs quote the offending header back) would
        otherwise publish the Todoist token to the room. Cheap, and the failure it
        prevents is unrecoverable — a leaked token has to be rotated by hand.
        """
        for secret in (self.todoist_token, self.kestra_password):
            if secret and secret in text:
                text = text.replace(secret, "«redacted»")
        return text

    def close_task(self, task_id: str) -> None:
        req = urllib.request.Request(
            f"{TODOIST_API}/tasks/{task_id}/close", data=b"", method="POST",
            headers={"Authorization": "Bearer " + self.todoist_token})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                r.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()[:160].decode(errors="replace")
            raise RuntimeError(self._scrub(f"todoist HTTP {exc.code}: {body}")) from None
        except (urllib.error.URLError, OSError) as exc:
            raise RuntimeError(self._scrub(f"todoist unreachable: {str(exc)[:120]}")) from None

    def ring_taskmesh(self) -> None:
        """POST /api/v1/executions/{ns}/{flow} — the runbook-briefing.md recipe.

        NO inputs are sent: taskmesh-sync declares `mode` with a default, and the flow's
        own comment makes the DEFAULT the approved soak stage ("flipping the soak stage is
        a one-line PR here"). Hardcoding `full` here would quietly route around that.

        Credentials ride `curl -K -` (a config doc on stdin) rather than argv, the
        kestra-stats rule; the mesh has no DNS from estate hosts, so the pod IP is pinned
        with --resolve and TLS/SNI stay intact.
        """
        k = self.cfg["kestra"]
        cfgdoc = f'user = "{_curl_quote(k["user"])}:{_curl_quote(self.kestra_password)}"\n'
        url = f'{k["url"]}/api/v1/executions/{k["namespace"]}/{k["flow"]}'
        out = subprocess.run(
            ["curl", "-fsS", "-m", "20", "-X", "POST", "--resolve", k["resolve"], "-K", "-", url],
            input=cfgdoc, capture_output=True, text=True, timeout=30)
        if out.returncode != 0:
            raise RuntimeError(out.stderr.strip()[:160] or f"curl exit {out.returncode}")


def _curl_quote(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


# ---------------------------------------------------------------- the coalescer


class Ringer:
    """Trailing debounce: a burst of closes becomes ONE taskmesh execution.

    Deliberately fire-and-forget from the request's point of view. The wall must get its
    answer the moment Todoist has the close — the ring is propagation, not confirmation,
    and blocking a tap on a Kestra round-trip would make the panel feel broken.
    """

    def __init__(self, deps, delay_s: float, log=print):
        self.deps, self.delay_s, self.log = deps, delay_s, log
        self.due_at: float | None = None
        self.lock = threading.Lock()
        self.rings = 0
        self.failures = 0

    def schedule(self, now: float) -> None:
        with self.lock:
            self.due_at = now + self.delay_s

    def tick(self, now: float) -> bool:
        """Fire if due. Returns whether it fired — the test seam for the whole class."""
        with self.lock:
            if self.due_at is None or now < self.due_at:
                return False
            self.due_at = None
        try:
            self.deps.ring_taskmesh()
            self.rings += 1
            self.log("rang taskmesh-sync")
        except Exception as exc:                       # noqa: BLE001 — never kill the thread
            # A failed ring is LATENCY, not loss: the close is already durable in Todoist
            # and the next hourly cycle picks it up by sync_token. Log, do not retry-storm.
            self.failures += 1
            self.log(f"ring failed (harmless, hourly cycle will sweep up): {exc}")
        return True

    def run_forever(self, sleep=time.sleep, now=time.time) -> None:
        while True:
            self.tick(now())
            sleep(1)


# ---------------------------------------------------------------- the router


def route(method: str, path: str, authed: bool, deps, ringer, now: float) -> tuple[int, dict]:
    """Pure request router -> (status, body). No I/O beyond `deps`."""
    if method == "GET" and path == "/healthz":
        # Tokenless BY DESIGN (the games-control shape): Gatus pulls this, and a probe
        # that needed the action token would put a credential in the monitoring path.
        return 200, {"ok": True, "rings": ringer.rings, "ring_failures": ringer.failures}

    m = re.fullmatch(r"/v1/tasks/([^/]+)/close", path or "")
    if method == "POST" and m:
        if not authed:
            return 401, {"error": "unauthorized"}
        task_id = m.group(1)
        if not TASK_ID.fullmatch(task_id):
            return 400, {"error": "bad task id"}
        try:
            deps.close_task(task_id)
        except Exception as exc:                       # noqa: BLE001
            # Tell the wall it failed so the row can un-strike itself — an optimistic UI
            # that silently keeps a failed close is worse than no button at all.
            return 502, {"error": str(exc)[:200]}
        ringer.schedule(now)
        return 200, {"closed": task_id, "sync": "coalesced"}

    # Anything else is not part of the allowlist. 404 rather than 405 on a known path
    # with the wrong method would leak the surface; the static allowlist IS the posture.
    return 404, {"error": "no such route"}


def check_token(header: str | None, token: str) -> bool:
    """Constant-time bearer check; an empty configured token fails CLOSED."""
    if not token or not header or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header[len("Bearer "):], token)


def make_handler(deps, ringer, token: str):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _reply(self, method):
            authed = check_token(self.headers.get("Authorization"), token)
            # Drain any request body so keep-alive connections stay in sync.
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                self.rfile.read(n)
            try:
                code, body = route(method, self.path, authed, deps, ringer, time.time())
            except Exception as exc:                   # noqa: BLE001 — a 500 beats a dead daemon
                code, body = 500, {"error": f"internal: {str(exc)[:160]}"}
            blob = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)

        def do_GET(self):
            self._reply("GET")

        def do_POST(self):
            self._reply("POST")

        def log_message(self, fmt, *args):             # journald via stdout
            sys.stdout.write("%s - %s\n" % (self.address_string(), fmt % args))
            sys.stdout.flush()

    return Handler


def read_secret(ref: str, b64: bool = False) -> str:
    """Read a secret by config reference, optionally base64-decoding it.

    ⭐ `b64` is NOT cosmetic. Some sops keys here are shared with Kestra, which mandates
    BASE64-encoded secret values, so the stored key holds base64 rather than the raw
    credential — the Todoist token is one of those, the Kestra basicAuth password (used
    verbatim by the pod itself) is not. Guessing per-value would be fragile, so the
    config states it per secret. The sibling collector shipped these verbatim once and
    got a clean 401 from both APIs.

    `cred:<name>` resolves inside systemd's $CREDENTIALS_DIRECTORY; anything else is a
    plain path. The credential form is what the unit actually uses: sops-nix writes its
    secrets root-owned 0400, so an unprivileged DynamicUser cannot open them directly —
    LoadCredential has systemd read them AS ROOT and hand the unit its own copy. That is
    what lets this daemon hold two live credentials while running with no privilege at
    all, which matters more here than it did for games-control (that one genuinely needs
    root, since its whole job is systemctl + docker).
    """
    if ref.startswith("cred:"):
        base = os.environ.get("CREDENTIALS_DIRECTORY")
        if not base:
            raise RuntimeError(
                f"{ref} requested but CREDENTIALS_DIRECTORY is unset "
                "(running outside systemd, or LoadCredential= missing)")
        ref = os.path.join(base, ref[len("cred:"):])
    with open(ref) as fh:
        raw = fh.read().strip()
    if not b64:
        return raw
    try:
        return base64.b64decode(raw, validate=True).decode().strip()
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise RuntimeError(f"secret {ref} is not valid base64 ({exc})") from None


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print("usage: agenda_control.py <config.json>", file=sys.stderr)
        return 2
    with open(argv[0]) as fh:
        cfg = json.load(fh)

    token = read_secret(cfg["token_file"])
    deps = Deps(cfg,
                # base64: shared with Kestra (see read_secret)
                read_secret(cfg["todoist_token_file"], b64=cfg.get("todoist_token_b64", False)),
                # raw: the pod consumes this one verbatim, so sops stores it raw
                read_secret(cfg["kestra"]["password_file"]))
    ringer = Ringer(deps, float(cfg.get("ring_delay_s", 60)))

    threading.Thread(target=ringer.run_forever, daemon=True).start()

    srv = ThreadingHTTPServer((cfg["listen"], int(cfg["port"])), make_handler(deps, ringer, token))
    print(f"agenda-control listening on {cfg['listen']}:{cfg['port']} "
          f"(ring delay {ringer.delay_s:.0f}s)")
    sys.stdout.flush()
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
