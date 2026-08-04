#!/usr/bin/env python3
"""preview — serve site/ locally the way the POD serves it, for eyes and screenshots.

    python3 app/hub/tools/preview.py --fixtures <dir> [--port 8099] [--scenario stress]
    # then: chromium --headless --screenshot=shot.png --window-size=1920,1080 \
    #         --virtual-time-budget=4000 http://127.0.0.1:8099/

This exists because the hub has now shipped visibly broken to the wall TWICE for the
same reason: **the local preview did not behave like the pod.**

  * #767 — a hand-run verification decoded the sops secrets on the way in, reproducing
    working credentials the deployed unit never had.
  * #769 — a preview that sent no CSP hid the fact that `style-src 'self'` DROPS parsed
    inline `style="…"` attributes, so the agenda strip's blocks all collapsed to the
    left edge on the wall while looking perfect locally.

So the rule this file implements: **verify the way production runs it.** The CSP below
is not a copy — it is LIFTED OUT OF `config/nginx.conf` at start-up, so it cannot drift
from what the pod sends. It is also committed rather than rebuilt from memory each
time, which is what happened after #745 and again after #769.

Fixtures are whatever `/api/*` JSON you captured from the live pod. They are read ONCE
at start-up, so editing one mid-session changes nothing until you restart the server:

    for r in host omada estate agenda; do
      curl -fsS https://hub.manamesh.org/api/$r -o fixtures/$r.json; done

Scenarios mutate those fixtures in memory so states that are rare on a healthy estate
can be looked at on demand — a stopped train, a red CI run, a quarantined sha, a
saturated line. `--scenario list` prints them.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "..", "site")
NGINX_CONF = os.path.join(HERE, "..", "config", "nginx.conf")
ROUTES = ("host", "omada", "estate", "agenda")


def production_csp(path: str = NGINX_CONF) -> str:
    """The pod's Content-Security-Policy, read out of the real nginx config.

    Parsed rather than pasted on purpose: a pasted copy is a second source of truth
    and the whole point of this harness is that there is only one.
    """
    with open(path) as fh:
        m = re.search(r'add_header\s+Content-Security-Policy\s+"([^"]+)"', fh.read())
    if not m:
        sys.exit(f"no Content-Security-Policy found in {path} — has the conf moved?")
    # The pod frames games/status from other origins; nothing here serves those, and
    # leaving them in only produces console noise about unreachable hosts.
    return m.group(1)


# ---------------------------------------------------------------- scenarios


def _now() -> int:
    return int(time.time())


def freshen(fx):
    """Re-stamp every payload's `collected_at` to now.

    Not cosmetic: staleness is payload-driven, so a fixture captured ten minutes ago
    greys EVERY card it feeds and a screenshot of that is a screenshot of the offline
    state. Scenarios that want to look at staleness should blank the field explicitly.
    """
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for route in ("host", "omada", "agenda"):
        if isinstance(fx.get(route), dict) and fx[route].get("collected_at"):
            fx[route]["collected_at"] = stamp
    return fx


def scenario_live(fx):
    """Untouched — whatever the estate was actually doing when captured."""
    return fx


def scenario_train(fx):
    """A merge in flight, mid-soak: the delivery card's busiest normal state."""
    host = fx["host"]
    host.setdefault("kestra_jobs", {})["train"] = {
        "stop": False, "draining": True, "last_tick": _now() - 40,
        "inflight": {"pr": 768, "soak_min": 13, "at": _now() - 8 * 60,
                     "title": "chore(deps): update ghcr.io/arabcoders/ytptube "
                              "docker tag to v2.6.4"}}
    gh = host.setdefault("ci", {}).setdefault("github", {})
    gh.update({"unverified": 1, "ok": 9, "failing": [],
               # One run at the gate plus a renovate wave waiting on the serial
               # runner — the queued shelf's demo state.
               "running": [{"name": "flake-check", "branch": "main", "queued": False,
                            "since": _now() - 90},
                           {"name": "flake-check", "branch": "renovate/jellyfin-10.x",
                            "queued": True, "since": _now() - 4 * 60},
                           {"name": "image-ident", "branch": "renovate/jellyfin-10.x",
                            "queued": True, "since": _now() - 4 * 60},
                           {"name": "flake-check", "branch": "renovate/netbird-fleet",
                            "queued": True, "since": _now() - 7 * 60}],
               "main_sha": "a" * 40, "deploy_sha": "b" * 40,
               "gate_typical_s": 540,
               "prs": {"open": 4, "bot": 3, "waiting": 1, "queue": 2,
                       "queue_prs": [
                           {"n": 771, "lane": "t1", "title": "chore(deps): update "
                            "jellyfin/jellyfin docker tag to v10.10.8"},
                           {"n": 774, "lane": "t1", "title": "chore(deps): update "
                            "ghcr.io/gethomepage/homepage docker tag to v1.5.0"}],
                       "waiting_titles": []}})
    host["deploy"] = {"applied": "b" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    return fx


def scenario_stress(fx):
    """Everything wrong at once — the one view that proves colour still reads."""
    host = fx["host"]
    host.setdefault("kestra_jobs", {})["train"] = {
        "stop": True, "draining": False,
        "await_pins": [{"svc": "tts", "since": _now() - 47 * 60}]}
    host.setdefault("ci", {})["github"] = {
        "ok": 3, "unverified": 2,
        "failing": [{"name": "flake-check", "branch": "hub/ci-jobs",
                     "at": _now() - 12 * 60, "conclusion": "failure"},
                    {"name": "image-ident", "branch": "main",
                     "at": _now() - 40 * 60, "conclusion": "failure"}],
        "running": [{"name": "kestra-flows", "branch": "main", "queued": True,
                     "since": _now() - 300}],
        "deploy_sha": "c" * 40, "gate_typical_s": 540,
        # queue_prs present with the train STOPPED: the sched shelf must NOT
        # show them (a stopped train schedules nothing).
        "prs": {"open": 9, "bot": 6, "waiting": 2, "queue": 4,
                "queue_prs": [
                    {"n": 771, "lane": "pin", "title": "chore(pin): whisper-app"},
                    {"n": 772, "lane": "t0", "title": "chore(deps): update alpine "
                     "docker tag to v3.22.2"},
                    {"n": 773, "lane": "t1", "title": "chore(deps): update "
                     "jellyfin/jellyfin docker tag to v10.10.8"}],
                "waiting_titles": []}}
    host["ci"]["gitlab"] = [
        {"project": "manamesh", "running": [{"iid": 198}], "jobs": [
            {"name": "build-whisper", "stage": "build", "ref": "main",
             "since": _now() - 200}],
         "last": {"iid": 197, "ref": "main", "status": "failed", "at": _now() - 900}},
        {"project": "edgewalk", "running": [], "jobs": [], "last": None,
         "degraded": "HTTP 401"}]
    host["deploy"] = {"applied": "d" * 40, "staged": "e" * 40,
                      "staged_since": _now() - 31 * 3600, "quarantined": "f" * 40}
    host["cpu_pct"] = 96.0
    host["temp_c"] = 81.0
    if host.get("mem"):
        host["mem"]["used_pct"] = 93.0
    for e in fx.get("estate", [])[:3]:
        if e.get("results"):
            e["results"][-1]["success"] = False
    return fx


def scenario_idle(fx):
    """The resting state this panel is designed around: nothing wrong, nothing on."""
    host = fx["host"]
    host.setdefault("kestra_jobs", {}).update({"running": [], "train": {
        "stop": False, "draining": False, "last_tick": _now() - 120}})
    host.setdefault("ci", {})["github"] = {
        "ok": 12, "unverified": 0, "failing": [], "running": [],
        "main_sha": "a" * 40, "deploy_sha": "a" * 40,
        "prs": {"open": 1, "bot": 0, "waiting": 0, "queue": 0, "waiting_titles": []}}
    host["ci"]["gitlab"] = [
        {"project": "manamesh", "running": [], "jobs": [],
         "last": {"iid": 197, "ref": "main", "status": "success", "at": _now() - 7200}}]
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["kopia_active"] = []
    return fx


def scenario_dark(fx):
    """Every feed dead — the collectors gone, the page still legible."""
    host = fx["host"]
    host["ci"] = None
    host.setdefault("kestra_jobs", {})["train"] = None
    host["deploy"] = {"applied": None, "staged": None, "staged_since": None,
                      "quarantined": None}
    return fx


def scenario_handmerge(fx):
    """Train STOPPED while a hand-merge soaks anyway — the state the old card
    rendered as a bare 'STOPPED', hiding that the walk was still happening."""
    host = fx["host"]
    kj = host.setdefault("kestra_jobs", {})
    kj["train"] = {"stop": True, "draining": False, "last_tick": _now() - 50,
                   "foreign": {"at": _now() - 4 * 60},
                   "landed": (kj.get("train") or {}).get("landed") or []}
    gh = host.setdefault("ci", {}).setdefault("github", {})
    gh.update({"unverified": 0, "ok": 11, "failing": [], "running": [],
               "main_sha": "e" * 40, "deploy_sha": "e" * 40,
               "prs": {"open": 6, "bot": 4, "waiting": 1, "queue": 3,
                       "queue_prs": [
                           {"n": 781, "lane": "t0", "title": "chore(deps): update "
                            "alpine docker tag to v3.22.2"},
                           {"n": 782, "lane": "t1", "title": "chore(deps): update "
                            "jellyfin/jellyfin docker tag to v10.10.8"},
                           {"n": 783, "lane": "t1", "title": "chore(deps): update "
                            "ghcr.io/gethomepage/homepage docker tag to v1.5.0"}],
                       "waiting_titles": []}})
    host["deploy"] = {"applied": "e" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    return fx


def scenario_waiting(fx):
    """Cargo waiting on a warm estate (Daniel 2026-08-04): a landing 20 min
    verified, nothing walking — the merge wagon refills toward the next tick,
    the shelf names both PRs, and (the monotone law) every cart right of the
    boarding feeder RESTS: the warm full bar around a part-filled merge is the
    'merge is not complete, everything else is' sighting."""
    host = fx["host"]
    host.setdefault("kestra_jobs", {}).update({"running": [], "train": {
        "stop": False, "draining": False, "last_tick": _now() - 9 * 60,
        "landed": [{"pr": 806, "at": _now() - 20 * 60, "min": 13,
                    "title": "chore(deps): update node.js to da42216"}]},
        # The three shelf classes (Daniel 2026-08-04: "everything thats 60min+
        # gets a row"): hourly rides, minute-cadence plumbing stays out, and a
        # daily briefing waits for its window.
        "next": [
            {"flow": "taskmesh-sync", "cron": "0 0-2,5-23 * * *",
             "at": _now() + 25 * 60},
            {"flow": "gmail-sort", "cron": "*/5 0-2,5-23 * * *",
             "at": _now() + 3 * 60},
            {"flow": "updates-briefing", "cron": "37 6 * * *",
             "at": _now() + 14 * 3600}]})
    host.setdefault("ci", {})["github"] = {
        "ok": 12, "unverified": 0, "failing": [], "running": [],
        "main_sha": "a" * 40, "deploy_sha": "a" * 40, "gate_typical_s": 540,
        "prs": {"open": 3, "bot": 2, "waiting": 1, "queue": 2,
                "queue_prs": [
                    {"n": 801, "lane": "t1", "title": "chore(deps): update "
                     "livekit/livekit-server docker tag to v1.13.6"},
                    {"n": 802, "lane": "t1", "title": "chore(deps): update "
                     "ghcr.io/arabcoders/ytptube docker tag to v2.6.6"}],
                "waiting_titles": ["#797 chore(deps): update netbirdio/netbird "
                                   "docker tag to v0.76.1"]}}
    host["ci"]["gitlab"] = [
        {"project": "manamesh", "running": [], "jobs": [],
         "last": {"iid": 197, "ref": "main", "status": "success", "at": _now() - 7200}}]
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["kopia_active"] = []
    return fx


def scenario_landed(fx):
    """A landing six minutes verified — the walk complete, the pipe still warm."""
    host = fx["host"]
    kj = host.setdefault("kestra_jobs", {})
    kj["train"] = {"stop": False, "draining": False, "last_tick": _now() - 40,
                   "landed": ((kj.get("train") or {}).get("landed") or []) + [
                       {"pr": 798, "at": _now() - 6 * 60, "min": 15,
                        "title": "chore(deps): update netbirdio/netbird "
                                 "docker tag to v0.76.1"}]}
    gh = host.setdefault("ci", {}).setdefault("github", {})
    gh.update({"unverified": 0, "ok": 12, "failing": [], "running": [],
               "main_sha": "a" * 40, "deploy_sha": "a" * 40,
               "prs": {"open": 3, "bot": 2, "waiting": 0, "queue": 2,
                       "queue_prs": [
                           {"n": 801, "lane": "t1", "title": "chore(deps): update "
                            "livekit/livekit-server docker tag to v1.13.6"},
                           {"n": 802, "lane": "t1", "title": "chore(deps): update "
                            "ghcr.io/arabcoders/ytptube docker tag to v2.6.6"}],
                       "waiting_titles": []}})
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    return fx


def scenario_carryover(fx):
    """The wallpi minute nobody could fixture before: an old landing's KV stamp
    (14 min stale) meets a NEW applied sha two polls in. The soak must RESTART
    from the settle clock, not arrive reading 14/13 (the 15/13 sighting,
    2026-08-04). Uses the `_host2` flip — session clocks only exist ACROSS
    polls, so a static fixture can never catch this class."""
    host = fx["host"]
    host.setdefault("kestra_jobs", {})["train"] = {
        "stop": False, "draining": True, "last_tick": _now() - 100,
        "foreign": {"at": _now() - 14 * 60}}
    gh = host.setdefault("ci", {}).setdefault("github", {})
    gh.update({"unverified": 0, "ok": 9, "failing": [], "running": [],
               "main_sha": "a" * 40, "deploy_sha": "a" * 40, "gate_typical_s": 63,
               "prs": {"open": 2, "bot": 1, "waiting": 0, "queue": 1,
                       "queue_prs": [{"n": 806, "lane": "t1", "title":
                                      "chore(deps): update node.js to da42216"}],
                       "waiting_titles": []}})
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host2 = copy.deepcopy(host)
    host2["deploy"]["applied"] = "b" * 40
    host2["ci"]["github"]["main_sha"] = "b" * 40
    host2["ci"]["github"]["deploy_sha"] = "b" * 40
    fx["_host2"] = host2
    fx["_flip_after"] = 2
    return fx


SCENARIOS = {"live": scenario_live, "train": scenario_train, "idle": scenario_idle,
             "stress": scenario_stress, "dark": scenario_dark,
             "handmerge": scenario_handmerge, "landed": scenario_landed,
             "waiting": scenario_waiting, "carryover": scenario_carryover}


# ---------------------------------------------------------------- server


def build_handler(fixtures: dict, csp: str):
    hits = {"host": 0}

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=os.path.abspath(SITE), **kw)

        def end_headers(self):
            # Exactly the pod's security posture — this is the whole point.
            self.send_header("Content-Security-Policy", csp)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def do_GET(self):
            route = self.path.split("?")[0].removeprefix("/api/")
            if (self.path.startswith("/api/") and route in fixtures
                    and not route.startswith("_")):
                payload = fixtures[route]
                # Session-clock scenarios: after N host polls the applied sha
                # flips to the `_host2` payload — sessionStorage behaviours
                # (settle clock, soak carryover) only exist ACROSS polls, so
                # a static fixture can never exercise them.
                if route == "host" and "_host2" in fixtures:
                    hits["host"] += 1
                    if hits["host"] > fixtures.get("_flip_after", 2):
                        payload = fixtures["_host2"]
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.startswith("/api/"):
                self.send_error(404, "no fixture for this route")
                return
            super().do_GET()

        def log_message(self, fmt, *args):   # keep the screenshot loop quiet
            pass

    return Handler


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixtures", required=True, metavar="DIR",
                    help="directory of <route>.json captured from the live pod")
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--scenario", default="live",
                    help=f"one of: {', '.join(SCENARIOS)} (or 'list')")
    args = ap.parse_args(argv)

    if args.scenario == "list":
        for name, fn in SCENARIOS.items():
            print(f"{name:8} {(fn.__doc__ or '').splitlines()[0]}")
        return 0
    if args.scenario not in SCENARIOS:
        sys.exit(f"unknown scenario {args.scenario!r} (try --scenario list)")

    fixtures = {}
    for route in ROUTES:
        path = os.path.join(args.fixtures, f"{route}.json")
        if os.path.exists(path):
            with open(path) as fh:
                fixtures[route] = json.load(fh)
        else:
            print(f"note: no fixture for /api/{route} — that route will 404", file=sys.stderr)
    fixtures = SCENARIOS[args.scenario](freshen(copy.deepcopy(fixtures)))

    csp = production_csp()
    print(f"scenario={args.scenario}  routes={sorted(fixtures)}")
    print(f"CSP (lifted from config/nginx.conf): {csp[:96]}…")
    print(f"serving {os.path.abspath(SITE)} on http://127.0.0.1:{args.port}/")
    ThreadingHTTPServer(("127.0.0.1", args.port),
                        build_handler(fixtures, csp)).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
