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
can be looked at on demand — a red CI run, a quarantined sha, a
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
    # hoststats/v4: the heavy lane carries its own clock, and the page greys the
    # storage dial on it — a fixture without a fresh heavy_at screenshots as a
    # dead heavy refresh. Stamped even on a v3-era capture (harmless extra key).
    if isinstance(fx.get("host"), dict):
        fx["host"]["heavy_at"] = stamp
    return fx


def scenario_live(fx):
    """Untouched — whatever the estate was actually doing when captured."""
    return fx


# -- v3 fixture kit: the shapes ci-stats/v3 really emits (hosts/msa2/ci-stats) --

def _stage(name, st, done, total, job=None):
    return {"name": name, "st": st, "done": done, "total": total, "job": job}


GATE_ORDER = [("sops-guard", 5), ("needs-lint", 6), ("tasks-lint", 7),
              ("gatus-config", 7), ("tofu-validate", 11), ("check", 19),
              ("deploy", 5)]


def gate_stages(done=4, elapsed_s=6):
    """The SERIALIZED forge gate mid-walk: one job per stage, cheapest first
    (ci/forge-gate.yml, 2026-08-11) — `done` stages passed, the next running
    against its measured norm, the rest waiting."""
    out = []
    for i, (name, typical) in enumerate(GATE_ORDER):
        if i < done:
            out.append(_stage(name, "done", 1, 1))
        elif i == done:
            job = {"name": "flake-check" if name == "check"
                   else "advance-deploy" if name == "deploy" else name,
                   "since": _now() - elapsed_s, "typical_s": typical}
            out.append(_stage(name, "on", 0, 1, job))
        else:
            out.append(_stage(name, "wait", 0, 1))
    return out


def forge_row(**over):
    """The delivery row as v3 ships it — `delivery` on the wire, `mrs` beside it."""
    row = {"project": "forge", "id": "architecture/manamesh", "delivery": True,
           "running": [], "last": {"iid": 351, "id": 363, "ref": "main",
                                   "sha": "a" * 40, "source": "push",
                                   "status": "success", "url": "https://forge/x",
                                   "at": _now() - 7200},
           "failing": [], "gate_typical_s": 79,
           "main_sha": "a" * 40, "deploy_sha": "a" * 40, "unverified": 0,
           "mrs": {"open": 1}}
    row.update(over)
    return row


def idle_row(project="manamesh"):
    return {"project": project, "id": f"{project}/{project}", "running": [],
            "last": {"iid": 197, "id": 900, "ref": "main", "sha": "b" * 40,
                     "source": "push", "status": "success",
                     "url": "https://g/x", "at": _now() - 7200}}


def _pull_timer(host, mins_ahead=7):
    """A sane next-pull tick: the ledger names it, and the pull wagon's fallback
    fill reads against it. Captured fixtures often carry one already in the past."""
    timers = host.setdefault("timers", [])
    for t in timers:
        if t.get("unit") == "manamesh-deploy-pull.timer":
            t["next"] = _now() + mins_ahead * 60
            return
    timers.append({"unit": "manamesh-deploy-pull.timer", "activates": "",
                   "next": _now() + mins_ahead * 60, "last": _now() - 1380,
                   "running": False})


def scenario_gate(fx):
    """A busy forge: a merge mid-gate (serial cells), a hand-started session
    running, an MR pipeline queued behind nixci's slots — the state that found
    the spawns-at-target and only-one-pipeline bugs on 2026-08-11."""
    host = fx["host"]
    host["ci"] = {"gitlab": [
        idle_row("manamesh"), idle_row("edgewalk"),
        forge_row(
            main_sha="b" * 40, deploy_sha="a" * 40, unverified=1,
            running=[
                {"iid": 352, "id": 365, "ref": "main", "sha": "b" * 40,
                 "source": "push", "status": "running", "url": "https://forge/x",
                 "since": _now() - 30, "stages": gate_stages(done=4, elapsed_s=6)},
                {"iid": 353, "id": 366, "ref": "refs/merge-requests/93/head",
                 "sha": "c" * 40, "source": "merge_request_event",
                 "status": "pending", "url": "https://forge/x",
                 "since": _now() - 3 * 60, "stages": []},
            ],
            mrs={"open": 5})]}
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    _pull_timer(host)
    return fx


def scenario_ci(fx):
    """CI without a walk: an image rebuild mid-build — the zone is all pipe,
    and the wall still answers 'how far did we proceed'."""
    host = fx["host"]
    host["ci"] = {"gitlab": [
        {"project": "manamesh", "id": "manamesh/manamesh",
         "running": [{"iid": 199, "id": 1050, "ref": "main", "sha": "d" * 40,
                      "source": "push", "status": "running", "url": "https://g/x",
                      "since": _now() - 4 * 60, "stages": [
                          _stage("prepare", "done", 1, 1),
                          _stage("build", "on", 0, 2,
                                 {"name": "build-whisper", "since": _now() - 200,
                                  "typical_s": 660}),
                          _stage("push", "wait", 0, 2)]}],
         "last": {"iid": 197, "id": 900, "ref": "main", "sha": "b" * 40,
                  "source": "push", "status": "success", "url": "https://g/x",
                  "at": _now() - 7200}},
        idle_row("edgewalk"),
        forge_row(mrs={"open": 2})]}
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    _pull_timer(host)
    return fx


def scenario_recording(fx):
    """The recording story ([[recording-story-wall]]): three sessions mid-walk —
    one transcribing with real track progress, one settling toward the ingest
    gate, one parked waiting for obsidianai (quiet strip: waiting is a fact,
    not motion) — plus a failed notes leg to prove the alarm channel."""
    host = fx["host"]
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["recordings"] = {"sessions": [
        {"session": "2026-08-11_x9KpQ2vRw4Ts", "channel": "Avernus Voice",
         "repo": "avernus", "acts": [
             {"name": "cook", "st": "done"}, {"name": "ingest", "st": "done"},
             {"name": "transcribe", "st": "on", "since": _now() - 22 * 60,
              "k": 4, "n": 9, "url": "https://g/x"},
             {"name": "notes", "st": "wait"}, {"name": "publish", "st": "wait"}]},
        {"session": "2026-08-11_7a9gUneDEWrT", "channel": "Trace",
         "repo": "meetings", "acts": [
             {"name": "cook", "st": "done"},
             {"name": "ingest", "st": "on", "since": _now() - 240,
              "eta": _now() + 360},
             {"name": "transcribe", "st": "wait"}, {"name": "notes", "st": "wait"},
             {"name": "publish", "st": "wait"}]},
        {"session": "2026-08-11_pastDeadline", "channel": "Trace",
         "repo": "meetings", "acts": [
             {"name": "cook", "st": "done"},
             # deadline elapsed, awaiting the ingest tick: the bar must sit FULL
             # and pulse, never park at 95 (Daniel 2026-08-12) — `eta` is a known
             # deadline, not a norm.
             {"name": "ingest", "st": "on", "since": _now() - 700,
              "eta": _now() - 100},
             {"name": "transcribe", "st": "wait"}, {"name": "notes", "st": "wait"},
             {"name": "publish", "st": "wait"}]},
        {"session": "2026-08-11_WaGlFhbp5xpQ", "channel": "sound",
         "repo": "meetings", "acts": [
             {"name": "cook", "st": "done"}, {"name": "ingest", "st": "done"},
             {"name": "transcribe", "st": "done"},
             {"name": "notes", "st": "wait", "since": _now() - 31 * 60},
             {"name": "publish", "st": "wait"}]},
        {"session": "2026-08-10_oldBadSess1", "channel": "Trace",
         "repo": "meetings", "acts": [
             {"name": "cook", "st": "done"}, {"name": "ingest", "st": "done"},
             {"name": "transcribe", "st": "done"}, {"name": "notes", "st": "bad"},
             {"name": "publish", "st": "wait"}]}]}
    _pull_timer(host)
    return fx


def scenario_bots(fx):
    """obsidianai's bots ([[obsidianai-wall-card]]): differing stage walks —
    a voice message mid-transcription (reply waiting), a voice reply being
    written (transcribe done), a plain text reply, and a queued job parked on
    the usage-gated lane, drawn quiet."""
    host = fx["host"]
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["obsidianai"] = {"queue": {"claude": 1, "transcribe": 0},
        # the worker's own verdict (fresh): the parked briefing below must say
        # "usage-gated · resets 47m", never a bare queued
        "gate": {"gated": True, "tripped": ["five_hour"],
                 "resets_at": _now() + 47 * 60, "override": False,
                 "fail_open": False, "u5h": 88.0, "u7d": 41.0},
        "jobs": [
        {"id": "aa11bb22", "kind": "voice", "vault": "daily", "room": None, "lane": "transcribe", "acts": [
            {"name": "transcribe", "st": "on", "since": _now() - 24},
            {"name": "reply", "st": "wait"}]},
        {"id": "cc33dd44", "kind": "voice", "vault": "avernus", "room": "Avernus session planning", "lane": "claude", "acts": [
            {"name": "transcribe", "st": "done"},
            {"name": "reply", "st": "on", "since": _now() - 3 * 60}]},
        {"id": "ee55ff66", "kind": "chat", "vault": "daily", "room": "Recap D&D sessions", "lane": "claude", "acts": [
            {"name": "reply", "st": "on", "since": _now() - 45}]},
        {"id": "gg77hh88", "kind": "briefing", "vault": "briefing", "room": None, "lane": "claude", "acts": [
            {"name": "briefing", "st": "wait", "since": _now() - 11 * 60}]}]}
    _pull_timer(host)
    return fx


def scenario_stress(fx):
    """Everything wrong at once — the one view that proves colour still reads:
    red gate (re-run mid-lint), quarantined apply, reboot debt,
    a failed image build, an unreadable project, a dead feed note."""
    host = fx["host"]
    host["ci"] = {"gitlab": [
        {"project": "manamesh", "id": "manamesh/manamesh", "running": [],
         "last": {"iid": 198, "id": 1049, "ref": "main", "sha": "b" * 40,
                  "source": "push", "status": "failed", "url": "https://g/x",
                  "at": _now() - 900}},
        {"project": "edgewalk", "id": "edgewalk/edgewalk", "running": [],
         "last": None, "degraded": "HTTP 401"},
        forge_row(
            main_sha="c" * 40, deploy_sha="b" * 40, unverified=2,
            failing=[{"iid": 350, "ref": "main", "sha": "c" * 40,
                      "url": "https://forge/x", "at": _now() - 12 * 60,
                      "status": "failed"}],
            running=[{"iid": 354, "id": 368, "ref": "main", "sha": "c" * 40,
                      "source": "push", "status": "running",
                      "url": "https://forge/x", "since": _now() - 40,
                      "stages": gate_stages(done=1, elapsed_s=3)}],
            mrs={"open": 9})]}
    host["deploy"] = {"applied": "d" * 40, "staged": "e" * 40,
                      "staged_since": _now() - 31 * 3600, "quarantined": "f" * 40}
    host["degraded"] = ["ci: gitlab edgewalk: HTTP 401"]
    host["cpu_pct"] = 96.0
    host["temp_c"] = 81.0
    if host.get("mem"):
        host["mem"]["used_pct"] = 93.0
    for e in fx.get("estate", [])[:3]:
        if e.get("results"):
            e["results"][-1]["success"] = False
    _pull_timer(host)
    return fx


def _redden(fx, n, group=None):
    """Turn N probes red, group by group — the way an outage actually lands (a host
    dies and takes its whole group with it), never scattered at random."""
    eps = [e for e in fx.get("estate", [])
           if group is None or (e.get("group") or "") == group]
    eps.sort(key=lambda e: ((e.get("group") or ""), (e.get("name") or "")))
    for e in eps[:n]:
        for r in e.get("results") or []:
            r["success"] = False
    return fx


def scenario_storm(fx):
    """EVERY probe red (61/61) — a reboot round's shape, and the state that BROKE
    the spine on 2026-08-23: the verdict named all 61 checks in a nowrap span that
    could not shrink, so the teeth were crushed into a third of their row and drawn
    over their own labels while the text ran off the edge of the screen. `stress`
    reddens three probes and never came near it."""
    return _redden(fx, len(fx.get("estate", [])))


def scenario_stormgroup(fx):
    """One group down entirely — a single host dying, and the verdict's `all in
    <group>` branch, which exists so the count is not printed twice."""
    return _redden(fx, 10_000, group="deploy")


def _age_press(fx, days):
    """Move the last update run back N days, green, with no unit active — so the
    tile's ageing is what is under test rather than a verdict or a live run."""
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
    host = fx["host"]
    host["update_press"] = {"started": when, "updated": when, "point": None,
                            "points": (host.get("update_press") or {}).get("points"),
                            "verdict": "green", "detail": "", "mr": None}
    units = host.setdefault("units", {})
    units["update_press"] = "inactive"
    units["update_press_resume"] = "inactive"
    return fx


def scenario_updatestale(fx):
    """The update press eight days old: the shelf tile's YELLOW ageing branch."""
    return _age_press(fx, 8)


def scenario_updateoverdue(fx):
    """The update press fifteen days old: the RED one. Nothing pages on this —
    days behind is the accepted state (ADR-0073) — it is the wall saying how many."""
    return _age_press(fx, 15)


def scenario_idle(fx):
    """The resting state this panel is designed around: nothing wrong, nothing
    on — and since the rebuild, NO ZONE AT ALL. The ledger holds the facts."""
    host = fx["host"]
    host.setdefault("kestra_jobs", {}).update({"running": []})
    host["ci"] = {"gitlab": [idle_row("manamesh"), idle_row("edgewalk"),
                             forge_row(mrs={"open": 2})]}
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["kopia_active"] = []
    _pull_timer(host)
    return fx


def scenario_dark(fx):
    """Every feed dead — the collectors gone, the page still legible."""
    host = fx["host"]
    host["ci"] = None
    host["deploy"] = {"applied": None, "staged": None, "staged_since": None,
                      "quarantined": None}
    return fx


def scenario_waiting(fx):
    """Scheduled flows on an idle estate — the activity column's shelf classes
    (Daniel 2026-08-04: "everything thats 60min+ gets a row"): hourly rides,
    minute-cadence plumbing stays out, a daily briefing waits for its window."""
    host = fx["host"]
    host.setdefault("kestra_jobs", {}).update({"running": [],
        "next": [
            {"flow": "taskmesh-sync", "cron": "0 0-2,5-23 * * *",
             "at": _now() + 25 * 60},
            {"flow": "gmail-sort", "cron": "*/5 0-2,5-23 * * *",
             "at": _now() + 3 * 60},
            {"flow": "morning-briefing", "cron": "37 6 * * *",
             "at": _now() + 14 * 3600}]})
    host["ci"] = {"gitlab": [
        idle_row("manamesh"), idle_row("edgewalk"),
        forge_row(mrs={"open": 3})]}
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["kopia_active"] = []
    _pull_timer(host)
    return fx


def scenario_landed(fx):
    """A landing mid-soak on the wall's own settle clock: two clean polls on
    one applied sha, then the `_host2` flip lands a NEW sha — the landing
    strip appears and its soak fills DEFAULT_SOAK_S from first sighting.
    Session clocks only exist ACROSS polls, so a static fixture can never
    catch this class."""
    host = fx["host"]
    host["ci"] = {"gitlab": [
        idle_row("manamesh"), idle_row("edgewalk"),
        forge_row(mrs={"open": 2})]}
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    _pull_timer(host)
    host2 = copy.deepcopy(host)
    host2["deploy"]["applied"] = "b" * 40
    for row in host2["ci"]["gitlab"]:
        if row.get("delivery"):
            row["main_sha"] = "b" * 40
            row["deploy_sha"] = "b" * 40
    fx["_host2"] = host2
    fx["_flip_after"] = 2
    return fx


def scenario_done(fx):
    """Done laps ([[hub-ci-done-strips]]): poll 1 shows manamesh's image build
    mid-walk; after the flip the same pipeline id arrives in `recent` as
    success — the SAME strip key, so the watched cells must complete in place
    (whispered green, note flips to the verdict) and hold a ~3 min lap.
    edgewalk carries a fresh red lap throughout (no walk seen: one failed
    cell). The gate ref never appears in `recent` — producer-suppressed."""
    host = fx["host"]
    walk = {"iid": 199, "id": 1050, "ref": "main", "sha": "d" * 40,
            "source": "push", "status": "running", "url": "https://g/x",
            "since": _now() - 4 * 60, "stages": [
                _stage("prepare", "done", 1, 1),
                _stage("build", "on", 0, 2,
                       {"name": "build-whisper", "since": _now() - 200,
                        "typical_s": 240}),
                _stage("push", "wait", 0, 2)]}
    fail_lap = {"iid": 84, "id": 2201, "ref": "fix/zigbee2mqtt",
                "sha": "e" * 40, "source": "push", "status": "failed",
                "url": "https://g/x", "at": _now() - 45}
    host["ci"] = {"gitlab": [
        {**idle_row("manamesh"), "running": [walk], "recent": []},
        {**idle_row("edgewalk"), "recent": [fail_lap]},
        forge_row()]}
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    _pull_timer(host)
    host2 = copy.deepcopy(host)
    host2["ci"]["gitlab"][0]["running"] = []
    host2["ci"]["gitlab"][0]["recent"] = [
        {"iid": 199, "id": 1050, "ref": "main", "sha": "d" * 40,
         "source": "push", "status": "success", "url": "https://g/x",
         "at": _now() + 8}]
    fx["_host2"] = host2
    fx["_flip_after"] = 2
    return fx


def scenario_renderfault(fx):
    """The freeze class, fired on purpose ([[hub-wall-render-freeze]]): two
    clean polls draw scenario_gate's live walk, then /api/host flips to a
    payload whose `timers` is an OBJECT — `(d.timers ?? []).find` throws a
    genuine TypeError inside forgeModel. The zone's cards must grey with the
    age chip reading `render error` (stack in the console) instead of
    freezing silently on the last good frame."""
    fx = scenario_gate(fx)
    bad = copy.deepcopy(fx["host"])
    bad["timers"] = {}
    fx["_host2"] = bad
    fx["_flip_after"] = 2
    return fx


def scenario_gc(fx):
    """The cleanup rows (ADR-0079), every state at once: msa2 fresh-ok with a
    first-run-sized reclaim, kopia OVERDUE (12 d old receipt — dead timer red),
    and nas left keyless so its slot renders the day-one "no run yet". A held
    receipt is the msa2 variant one edit away (status: "held"); the point of
    the scenario is that held/overdue must read at three metres and a number
    never renders without its age."""
    iso = lambda ago_s: time.strftime(  # noqa: E731
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago_s))
    fx["host"]["gc"] = {
        "msa2": {"at": iso(2 * 86400), "status": "ok", "dry_run": False,
                 "freed_b": 265_000_000_000, "gens_deleted": 37,
                 "images_deleted": 118, "reason": None},
        "kopia": {"at": iso(12 * 86400), "status": "ok", "dry_run": False,
                  "freed_b": 2_000_000_000, "gens_deleted": 5,
                  "images_deleted": None, "reason": None},
    }
    return fx


SCENARIOS = {"live": scenario_live, "gate": scenario_gate, "ci": scenario_ci,
             "renderfault": scenario_renderfault,
             "idle": scenario_idle, "stress": scenario_stress, "dark": scenario_dark,
             "landed": scenario_landed, "waiting": scenario_waiting,
             "recording": scenario_recording, "gc": scenario_gc,
             "bots": scenario_bots, "done": scenario_done,
             "storm": scenario_storm, "stormgroup": scenario_stormgroup,
             "updatestale": scenario_updatestale,
             "updateoverdue": scenario_updateoverdue}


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
