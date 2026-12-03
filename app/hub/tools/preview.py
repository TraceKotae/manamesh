#!/usr/bin/env python3
"""preview — serve site/ locally the way the POD serves it, for eyes and screenshots.

    python3 app/hub/tools/preview.py --fixtures <dir> [--port 8099|0] [--scenario stress]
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
is not a copy — it is LIFTED OUT OF `container.nix` at start-up (the lane-1 home of the
vhost since 2026-08-30), so it cannot drift from what the container sends. It is also committed rather than rebuilt from memory each
time, which is what happened after #745 and again after #769.

Fixtures are whatever `/api/*` JSON you captured from the live pod. They are read ONCE
at start-up, so editing one mid-session changes nothing until you restart the server:

    for r in host omada estate agenda board; do
      curl -fsS https://hub.manamesh.org/api/$r -o fixtures/$r.json; done
    curl -fsS https://hub.manamesh.org/api/board/closed -o fixtures/board-closed.json

Scenarios mutate those fixtures in memory so states that are rare on a healthy estate
can be looked at on demand — a red CI run, a quarantined sha, a
saturated line. `--scenario list` prints them.

A port another server already holds is refused, by its number and the process holding it:
the bind fails, and a browser pointed there would read THAT server's page — another
session's fixtures — and look like it worked (2026-08-23, [[preview-port-collision]]).
`--port 0` takes a free port; the URL is printed once the server holds it.
"""

from __future__ import annotations

import argparse
import copy
import errno
import fcntl
import importlib.util
import json
import math
import os
import re
import struct
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "..", "site")
NGINX_CONF = os.path.join(HERE, "..", "container.nix")
ROUTES = ("host", "omada", "estate", "agenda", "board")
# /api/board/closed is a SECOND route on the board feed (the chronicle the reader
# follows a [[wiki-link]] into). Its fixture lives beside the others as
# board-closed.json and is served under the path the container serves it under.
SUBROUTES = {"board/closed": "board-closed"}


def production_csp(path: str = NGINX_CONF) -> str:
    """The container's Content-Security-Policy, read out of the real vhost config.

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


def _iso(epoch: int) -> str:
    """The estate's wire stamp: UTC, seconds, `Z` — what every producer writes."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def freshen(fx):
    """Re-stamp every payload's `collected_at` to now.

    Not cosmetic: staleness is payload-driven, so a fixture captured ten minutes ago
    greys EVERY card it feeds and a screenshot of that is a screenshot of the offline
    state. Scenarios that want to look at staleness should blank the field explicitly.
    """
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for route in ("host", "omada", "agenda", "board"):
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


# The forge gate since 2026-08-27 (ci/forge-gate.yml): every verdict job at once in
# `gate`, then `deploy` — the MR shape (a main push adds nothing to the gate's list).
# Norms are the medians over the last 40 green pipelines, measured that day.
GATE_JOBS = [("flake-check", 24), ("tasks-lint", 10), ("ref-lint", 7),
             ("estate-graph", 6), ("declared-pin", 5), ("gitlab-preflight", 6),
             ("sops-guard", 5), ("gatus-config", 7), ("needs-lint", 7),
             ("tofu-validate", 11)]
GATE_WAVE = 5                       # nixci's slots: at most five jobs run at once
GATE_STEPS = len(GATE_JOBS) + 1     # the jobs land one by one, then deploy runs


def gate_stages(done=4, elapsed_s=6):
    """The PARALLEL forge gate mid-walk ([[hub-parallel-stage-nodes]]): `done` jobs
    passed, the next wave running against their measured norms, the rest waiting —
    the stage summary beside the job list, exactly as parse_stages ships it. `deploy`
    waits behind the stage, runs at done == len(GATE_JOBS), is done past that."""
    n = len(GATE_JOBS)
    jobs = []
    for i, (name, typical) in enumerate(GATE_JOBS):
        st = "done" if i < done else "on" if i < min(n, done + GATE_WAVE) else "wait"
        jobs.append({"name": name, "st": st, "typical_s": typical,
                     "since": _now() - elapsed_s if st == "on" else None})
    running = [j for j in jobs if j["st"] == "on"]
    k = min(done, n)
    gate = _stage("gate", "done" if k >= n else "on", k, n,
                  {"name": running[0]["name"], "since": running[0]["since"],
                   "typical_s": running[0]["typical_s"]} if running else None)
    gate["jobs"] = jobs
    if done > n:
        deploy = _stage("deploy", "done", 1, 1)
    elif done == n:
        deploy = _stage("deploy", "on", 0, 1, {"name": "advance-deploy",
                                               "since": _now() - elapsed_s,
                                               "typical_s": 6})
    else:
        deploy = _stage("deploy", "wait", 0, 1)
    return [gate, deploy]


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
             # 4 tracks done, the 5th 42 % decoded — whisper's own pointer rides the
             # act as `p`/`cur` ([[whisper-progress-marker]]); the cell fills (k+p)/n.
             {"name": "transcribe", "st": "on", "since": _now() - 22 * 60,
              "k": 4, "n": 9, "p": 0.42, "url": "https://g/x",
              "cur": {"file": "5-player6_0.flac", "processed_s": 1512,
                      "duration_s": 3600, "since": _now() - 6 * 60},
              # ...and the job lane: one station per track, speakers as names.
              "tracks": [
                  {"name": n, "file": f, "st": "done"} for n, f in (
                      ("player1", "1-player1_0.flac"), ("robin", "2-robin_0.flac"),
                      ("player3", "3-player3_0.flac"), ("player4", "4-player4_0.flac"))
              ] + [{"name": "player6", "file": "5-player6_0.flac",
                    "st": "on", "p": 0.42}] + [
                  {"name": n, "file": f, "st": "wait"} for n, f in (
                      ("elly", "6-elly_0.flac"), ("marcus", "7-marcus_0.flac"),
                      ("kai", "8-kai_0.flac"), ("dm", "9-dm_0.flac"))]},
             {"name": "notes", "st": "wait"}, {"name": "publish", "st": "wait"}]},
        {"session": "2026-08-11_7a9gUneDEWrT", "channel": "Trace",
         "repo": "meetings", "acts": [
             {"name": "cook", "st": "done"},
             {"name": "ingest", "st": "on", "since": _now() - 240,
              "settle_at": _now() + 360, "eta": _now() + 480},
             {"name": "transcribe", "st": "wait"}, {"name": "notes", "st": "wait"},
             {"name": "publish", "st": "wait"}]},
        {"session": "2026-08-11_pastDeadline", "channel": "Trace",
         "repo": "meetings", "acts": [
             {"name": "cook", "st": "done"},
             # deadline elapsed, awaiting the ingest tick: the bar must sit FULL
             # and pulse, never park at 95 (Daniel 2026-08-12) — `eta` is a known
             # deadline, not a norm.
             {"name": "ingest", "st": "on", "since": _now() - 700,
              "settle_at": _now() - 100, "eta": _now() - 100},
             {"name": "transcribe", "st": "wait"}, {"name": "notes", "st": "wait"},
             {"name": "publish", "st": "wait"}]},
        {"session": "2026-08-11_WaGlFhbp5xpQ", "channel": "sound",
         "repo": "meetings", "acts": [
             {"name": "cook", "st": "done"}, {"name": "ingest", "st": "done"},
             {"name": "transcribe", "st": "done"},
             {"name": "notes", "st": "wait", "since": _now() - 31 * 60,
              "eta": (_now() // 3600 + 1) * 3600},
             {"name": "publish", "st": "wait"}]},
        {"session": "2026-08-10_oldBadSess1", "channel": "Trace",
         "repo": "meetings", "acts": [
             {"name": "cook", "st": "done"}, {"name": "ingest", "st": "done"},
             {"name": "transcribe", "st": "done"}, {"name": "notes", "st": "bad"},
             {"name": "publish", "st": "wait"}]}]}
    _pull_timer(host)
    return fx


def scenario_jobs(fx):
    """The estate's job contract (ADR-0081), and the ONE thing it has to prove:
    a producer the wall has never heard of draws a full lane with no hub code.

    Nothing in app.js knows what a kopia snapshot, a nix build or a kestra flow is.
    Every record below arrives through `host["jobs"]` and is drawn by the same three
    functions, so this scenario is the standing answer to "did the contract stay
    generic" — the day someone special-cases a producer, one of these stops working.

    One record per fill rule, in the bar law's own order, plus the two shapes that
    must NOT draw a bar:

      kopia    counted work — 3 of 4 services, the numerator the producer owns
      buildpi  a job's own NORM, deliberately OVERRUN (2h against a 30min median):
               it must sit at the 95 cap, because past its median a build is slower,
               not nearly done
      nixci    a known DEADLINE, halfway: the payload supplies the endpoint
      msa2     a running flow with NO numerator — it orbits, and that is honest
      tts      no acts at all — a lane with no track, and the producer's own note
      ?        a record with NO host: the wall says "?" rather than quietly filing
               it under the box that relayed it
    """
    host = fx["host"]
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["jobs"] = [
        {"id": "kopia/nightly", "host": "kopia", "label": "backup · nightly",
         "acts": [{"name": "nextcloud", "st": "done"},
                  {"name": "tank", "st": "on", "k": 3, "n": 4},
                  {"name": "prune", "st": "wait"}]},
        {"id": "buildpi/wallpi", "host": "buildpi", "label": "nix · wallpi",
         "acts": [{"name": "eval", "st": "done"},
                  {"name": "build", "st": "on", "since": _now() - 2 * 3600,
                   "typical_s": 1800}]},
        {"id": "nixci/pin-soak", "host": "nixci", "label": "nixci · pin soak",
         "acts": [{"name": "soak", "st": "on",
                   "since": _now() - 300, "eta": _now() + 300}]},
        {"id": "kestra/dnd-notes", "host": "msa2", "label": "kestra · dnd-notes",
         "acts": [{"name": "fetch", "st": "done"},
                  {"name": "summarise", "st": "on", "since": _now() - 90}]},
        {"id": "tts/briefing", "host": "msa2", "label": "tts · briefing", "acts": [],
         "note": "queued behind the morning run"},
        {"id": "orphan/nohost", "label": "orphan · unattributed",
         "acts": [{"name": "work", "st": "on"}]}]
    _pull_timer(host)
    return fx


def scenario_ttslanes(fx):
    """What the card is doing, as lanes ([[gpu-work-on-the-wall]]): the speech portal's jobs
    through `host.jobs` — the collector's output shape, no hub code — and a whisper job WAITING
    for the card. The portal is one serial lane, so a Higgs render, a Kokoro run and a queued job
    never coexist on the estate; they share this fixture so one page shows every shape:

      higgs     queue ✓ card ✓ render 3/9 — counted in pieces, it fills
      kokoro    queue ✓ render — no numerator exists, so it orbits and shows elapsed time
      queued    queue … card … render … — waiting at the portal, in the Higgs shape
      whisper   a job waiting its turn on the card reads "waiting for the card", not "transcribing"
    """
    host = fx["host"]
    now = _now()
    host["jobs"] = [j for j in (host.get("jobs") or []) if not str(j.get("id", "")).startswith("tts/")] + [
        {"id": "tts/aaaa1111", "host": "msa2", "label": "tts · briefing · higgs",
         "acts": [{"name": "queue", "st": "done"}, {"name": "card", "st": "done"},
                  {"name": "render", "st": "on", "k": 3, "n": 9, "since": now - 60}]},
        {"id": "tts/bbbb2222", "host": "msa2", "label": "tts · audiobook · kokoro",
         "acts": [{"name": "queue", "st": "done"},
                  {"name": "render", "st": "on", "since": now - 45}]},
        {"id": "tts/cccc3333", "host": "msa2", "label": "tts · ephemeral",
         "acts": [{"name": "queue", "st": "wait", "since": now - 30},
                  {"name": "card", "st": "wait"}, {"name": "render", "st": "wait"}]},
    ]
    host["whisper"] = {
        "job": {"file": "card-vitals-probe.wav", "size_b": 640044, "started": now - 50,
                "queued_s": 0.0, "duration_s": None, "processed_s": 0.0, "segments": 0,
                "language": None, "device": None, "compute_type": None, "fallback": None,
                "waiting_for_card": True, "card_queue_ahead": 1, "waiting_since": now - 50,
                "claimed_by": None},
        "last": None, "engine": {"mode": "card", "hold_min": 0, "card_refused": None, "child": None}}
    _pull_timer(host)
    return fx


def scenario_speak(fx):
    """A room that reads its answers aloud ([[hub-oai-speak-stage]]): each message walks on to a
    `speak` station that fills from its render, and the card's own lane still draws beside it.
    The speech lane runs one job at a time, so these four never coexist on the estate; they
    share this fixture so one page shows every shape hoststats emits for the station:

      voice   transcribe ✓ reply ✓ rewrite ✓ speak 3/22 — the render's pieces, as the card's
              lane reads them
      chat    reply ✓ rewrite ✓ speak … waiting for the card, 1 ahead
      chat    reply ✓ rewrite … queued in the speech lane — and never usage-gated, gate closed
              or not
      room    room ✓ reply ✓ rewrite ✓ speak (full) — rendered, the audio on its way into the room

    The rewrite's own moments are `scenario_rewrite`'s ([[hub-oai-listening-stage]]).
      briefing  briefing ✓ speak … — a claude-lane job whose reading queues at the portal, still
                never usage-gated ([[hub-briefing-speak-stage]])
    """
    host = fx["host"]
    now = _now()
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["obsidianai"] = {"queue": {"claude": 0, "transcribe": 0, "speech": 1},
        "gate": {"gated": True, "tripped": ["five_hour"], "resets_at": now + 47 * 60,
                 "override": False, "fail_open": False, "u5h": 88.0, "u7d": 41.0},
        "jobs": [
        {"key": "conv-a:msg-1", "kind": "voice", "vault": "daily", "room": "Guitar practice plan",
         "lane": "speech", "acts": [
            {"name": "transcribe", "st": "done"}, {"name": "reply", "st": "done"},
            {"name": "rewrite", "st": "done"},
            {"name": "speak", "st": "on", "since": now - 62, "k": 3, "n": 22}]},
        {"key": "conv-b:msg-2", "kind": "chat", "vault": "daily", "room": "Weekend trip",
         "lane": "speech", "acts": [
            {"name": "reply", "st": "done"}, {"name": "rewrite", "st": "done"},
            {"name": "speak", "st": "wait", "since": now - 70, "card_wait": 1}]},
        {"key": "conv-c:msg-3", "kind": "chat", "vault": "daily", "room": "Tax return",
         "lane": "speech", "acts": [
            {"name": "reply", "st": "done"},
            {"name": "rewrite", "st": "wait", "since": now - 20}, {"name": "speak", "st": "wait"}]},
        {"key": "conv-d:msg-4", "kind": "room", "vault": "dnd", "room": "Avernus — #5 — Recap",
         "lane": "speech", "acts": [
            {"name": "room", "st": "done"}, {"name": "reply", "st": "done"},
            {"name": "rewrite", "st": "done"},
            {"name": "speak", "st": "on", "since": now - 140, "p": 1.0, "post": "posting"}]},
        # the morning briefing ([[hub-briefing-speak-stage]]): a claude-lane job whose reading
        # queues at the speech portal — the gate is closed above, and must not be named here
        {"key": "job:bb11cc22", "kind": "briefing", "vault": "briefing", "room": None,
         "lane": "claude", "acts": [
            {"name": "briefing", "st": "done", "since": now - 400},
            {"name": "speak", "st": "wait", "since": now - 15}]}]}
    host["jobs"] = [j for j in (host.get("jobs") or []) if not str(j.get("id", "")).startswith("tts/")] + [
        {"id": "tts/aaaa1111", "host": "msa2", "label": "tts · ephemeral · higgs",
         "acts": [{"name": "queue", "st": "done"}, {"name": "card", "st": "done"},
                  {"name": "render", "st": "on", "k": 3, "n": 22, "since": now - 62}]}]
    _pull_timer(host)
    return fx


def scenario_rewrite(fx):
    """The rewrite for listening as a station of its own ([[hub-oai-listening-stage]]): one model
    turn rewrites a spoken answer before its render, and the worker says when it began and ended
    and which text the job read. Every moment is built end to end — obsidianai's own migrations,
    the record written by ITS module (rewrite_record.py), the speech portal's migrations — and read
    by hoststats' own producers, so what the page draws is what they emit:

      oai · Packing list     reply ✓ · rewrite queued · speak — the reading waits in its lane
      oai · Garden plan      reply ✓ · rewrite orbiting — the model turn under way
      oai · Tax return       reply ✓ · rewrite ✓ · speak 3/22 — rendering on the card
      oai · Weekend trip     reply ✓ · rewrite yellow ✓ · speak orbiting on kokoro, the note
                             saying the answer is read as written
      oai · Avernus recap    the lap of one read as written: green, its rewrite yellow
      oai · Wi-Fi notes      the lap of one the portal failed after its rewrite: red at speak

    The speech lane runs one job at a time, so these never coexist on the estate; every other
    source is emptied so nothing else is in the zone.
    """
    import tempfile
    from datetime import datetime, timezone

    hs = _hoststats_collector()
    rr = _rewrite_record_writer()
    host = fx["host"]
    now = _now()
    _load_quiet(host)

    def at(ago):
        return None if ago is None else datetime.fromtimestamp(now - ago, timezone.utc).isoformat()

    with tempfile.TemporaryDirectory() as tmp:
        record = os.path.join(tmp, "speech-rewrites.json")
        con = _queue_db(os.path.join(tmp, "assistant.db"), ("obsidianai", "src", "db", "migrations"))
        rooms = (("c-queued", "Packing list"), ("c-rewriting", "Garden plan"), ("c-card", "Tax return"),
                 ("c-yellow", "Weekend trip"), ("c-lap", "Avernus recap"), ("c-failed", "Wi-Fi notes"))
        for cid, title in rooms:
            con.execute("INSERT INTO conversations (id, created_at, updated_at, room_title, "
                        "vault_id, tts) VALUES (?, ?, ?, ?, 'daily', 1)", (cid, at(900), at(900), title))
        # (id, conversation, type, status, created, picked, completed — seconds ago — result)
        jobs = [(f"a-{cid}", cid, "ask_claude", "done", 200, 199, 100, {"response_text": "…"})
                for cid, _ in rooms]
        jobs += [("s-queued", "c-queued", "speak_reply", "pending", 25, None, None, None),
                 ("s-rewriting", "c-rewriting", "speak_reply", "processing", 12, 12, None, None),
                 ("s-card", "c-card", "speak_reply", "processing", 70, 70, None, None),
                 ("s-yellow", "c-yellow", "speak_reply", "processing", 40, 40, None, None),
                 ("s-lap", "c-lap", "speak_reply", "done", 95, 95, 50,
                  {"read": "as written", "listening_error": "the model refused the rewrite"}),
                 ("s-failed", "c-failed", "speak_reply", "failed", 45, 45, 20, None)]
        for jid, cid, jtype, status, created, picked, done, res in jobs:
            con.execute("INSERT INTO jobs (id, conversation_id, message_id, type, status, created_at, "
                        "picked_up_at, completed_at, vault_id, payload, result) "
                        "VALUES (?, ?, 'm1', ?, ?, ?, ?, ?, 'daily', '{}', ?)",
                        (jid, cid, jtype, status, at(created), at(picked), at(done),
                         None if res is None else json.dumps(res)))
        con.commit()
        con.close()
        # The worker's own word on each rewrite, through its own module.
        rr.began("s-rewriting", path=record, now=now - 11.6)
        for jid, began, ended, read in (("s-card", 69.6, 57, rr.LISTENING),
                                        ("s-yellow", 39.6, 36, rr.AS_WRITTEN),
                                        ("s-failed", 44.6, 32, rr.LISTENING)):
            rr.began(jid, path=record, now=now - began)
            rr.ended(jid, read, path=record, now=now - ended)
        # The two renders: piece 3 of 22 on the card, and a kokoro one, which counts nothing.
        con = _queue_db(os.path.join(tmp, "tts.db"), ("tts", "app", "migrations"))
        for pid, engine, jid, created, picked in (("cccc3333-c", "higgs", "s-card", 56, 50),
                                                  ("dddd4444-y", "kokoro", "s-yellow", 35, 30)):
            con.execute("INSERT INTO jobs (id, status, target, payload, created_at, picked_up_at, "
                        "engine) VALUES (?, 'processing', 'ephemeral', ?, ?, ?, ?)",
                        (pid, json.dumps({"text": "…", "model": engine,
                                          "filename": f"speak_reply-{jid}"}),
                         at(created), at(picked), engine))
        con.commit()
        con.close()
        with open(os.path.join(tmp, "engine.json"), "w") as fh:
            json.dump({"schema": "tts-engine/v1", "updated": now, "last": None, "engine": {},
                       "job": {"chunk": 3, "chunks": 22, "waiting_for_card": False,
                               "running_since": now - 48}}, fh)

        hs.OBSIDIANAI_DB = os.path.join(tmp, "assistant.db")
        hs.OBSIDIANAI_GATE = os.path.join(tmp, "no-usage-gate.json")
        hs.OBSIDIANAI_REWRITES = record
        hs.TTS_DB = os.path.join(tmp, "tts.db")
        hs.TTS_ENGINE_STATE = os.path.join(tmp, "engine.json")
        degraded: list[str] = []
        renders: dict = {}
        host["obsidianai"] = hs.obsidianai_jobs(degraded, None, renders)
        host["jobs"] = hs.tts_jobs(degraded, now=now, renders=renders)
        assert not degraded, degraded

    # ⭐ The scenario's own premise, checked where it is built: one row per spoken answer.
    keys = [j["key"] for j in host["obsidianai"]["jobs"]]
    assert len(keys) == len(set(keys)) == len(rooms), keys
    for t in host.get("timers") or []:
        t["running"] = False
    _pull_timer(host)
    return fx


def scenario_twoanswers(fx):
    """One turn's two answers ([[hub-oai-two-answers-one-turn]]): a boxed room's run posts what it
    has while a command it left running holds it open, and the rest at its end (ADR-0095 §7), each
    read aloud in such a room. The four moments are built from obsidianai's and the speech portal's
    own migrations and read by hoststats' own producers, so what the page draws is what they emit:

      oai · Background command test   the run held open while its first answer is read: the reply
                                      still lit, `speak` filled to its render's pieces (3 of 22)
      oai · Two readings, one turn    the run ended, both readings queued: one row, `speak` waiting
      oai · Second reading next       the second between the run's end and its second reading being
                                      queued, the first read 400 s ago: still walking
      oai · Ended at its backstop     the run failed an hour after its first answer was read: red at
                                      `reply`, `speak` as that reading left it

    ...and, first in the feed, the message as the feed carried it before the change (2026-10-24,
    17:10Z): one key twice, a reading `on` and one waiting. Every row after it moved on every
    render, so the page must draw it once and move nothing. Never together on the estate; every
    other source is emptied so nothing else is in the zone.
    """
    import tempfile
    from datetime import datetime, timezone

    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()
    _load_quiet(host)

    def at(ago):
        return None if ago is None else datetime.fromtimestamp(now - ago, timezone.utc).isoformat()

    with tempfile.TemporaryDirectory() as tmp:
        con = _queue_db(os.path.join(tmp, "assistant.db"), ("obsidianai", "src", "db", "migrations"))
        for cid, title in (("c-held", "Background command test"), ("c-both", "Two readings, one turn"),
                           ("c-gap", "Second reading next"), ("c-stop", "Ended at its backstop")):
            con.execute("INSERT INTO conversations (id, created_at, updated_at, room_title, "
                        "vault_id, tts) VALUES (?, ?, ?, ?, 'research_de', 1)",
                        (cid, at(5000), at(5000), title))
        # (id, conversation, type, status, created, picked, completed — seconds ago — result)
        for jid, cid, jtype, status, created, picked, done, res in (
                ("h1", "c-held", "ask_claude", "processing", 200, 199, None, None),
                ("h2", "c-held", "speak_reply", "processing", 60, 59, None, None),
                ("b1", "c-both", "ask_claude", "done", 300, 299, 30, {"response_text": "…"}),
                ("b2", "c-both", "speak_reply", "pending", 120, None, None, None),
                ("b3", "c-both", "speak_reply", "pending", 30, None, None, None),
                ("g1", "c-gap", "ask_claude", "done", 900, 899, 1, {"response_text": "…"}),
                ("g2", "c-gap", "speak_reply", "done", 460, 459, 400,
                 {"audio_path": "/x.opus", "read": "listening version"}),
                ("s1", "c-stop", "ask_claude", "failed", 4000, 3999, 10, None),
                ("s2", "c-stop", "speak_reply", "done", 3700, 3699, 3600,
                 {"audio_path": "/y.opus", "read": "listening version"})):
            con.execute("INSERT INTO jobs (id, conversation_id, message_id, type, status, created_at, "
                        "picked_up_at, completed_at, vault_id, payload, result) "
                        "VALUES (?, ?, 'm1', ?, ?, ?, ?, ?, 'research_de', '{}', ?)",
                        (jid, cid, jtype, status, at(created), at(picked), at(done),
                         None if res is None else json.dumps(res)))
        con.commit()
        con.close()
        # The held turn's first reading: its rewrite over before its render was asked for
        # ([[hub-oai-listening-stage]]), written by the worker's own module...
        rr = _rewrite_record_writer()
        rr.began("h2", path=os.path.join(tmp, "speech-rewrites.json"), now=now - 58.8)
        rr.ended("h2", rr.LISTENING, path=os.path.join(tmp, "speech-rewrites.json"), now=now - 58.3)
        # ...and its render on the card: piece 3 of 22.
        con = _queue_db(os.path.join(tmp, "tts.db"), ("tts", "app", "migrations"))
        con.execute("INSERT INTO jobs (id, status, target, payload, created_at, picked_up_at, engine) "
                    "VALUES ('dddd4444-h', 'processing', 'ephemeral', ?, ?, ?, 'higgs')",
                    (json.dumps({"text": "…", "model": "higgs", "filename": "speak_reply-h2"}),
                     at(58), at(57)))
        con.commit()
        con.close()
        with open(os.path.join(tmp, "engine.json"), "w") as fh:
            json.dump({"schema": "tts-engine/v1", "updated": now, "last": None, "engine": {},
                       "job": {"chunk": 3, "chunks": 22, "waiting_for_card": False,
                               "running_since": now - 50}}, fh)

        hs.OBSIDIANAI_DB = os.path.join(tmp, "assistant.db")
        hs.OBSIDIANAI_GATE = os.path.join(tmp, "no-usage-gate.json")
        hs.OBSIDIANAI_REWRITES = os.path.join(tmp, "speech-rewrites.json")
        hs.TTS_DB = os.path.join(tmp, "tts.db")
        hs.TTS_ENGINE_STATE = os.path.join(tmp, "engine.json")
        degraded: list[str] = []
        renders: dict = {}
        host["obsidianai"] = hs.obsidianai_jobs(degraded, None, renders)
        host["jobs"] = hs.tts_jobs(degraded, now=now, renders=renders)
        assert not degraded, degraded

    # ⭐ The scenario's own premise, checked where it is built: the collector ships each message
    # once — the page's half is then the feed from before the change, put in front of them.
    keys = [j["key"] for j in host["obsidianai"]["jobs"]]
    assert len(keys) == len(set(keys)) == 4, keys
    host["obsidianai"]["jobs"][:0] = [
        {"key": "c-old:m1", "kind": "chat", "vault": "research_de", "room": "One key twice",
         "lane": "speech", "acts": [{"name": "reply", "st": "done"},
                                    {"name": "speak", "st": st, "since": now - ago}]}
        for st, ago in (("on", 40), ("wait", 20))]
    for t in host.get("timers") or []:
        t["running"] = False
    _pull_timer(host)
    return fx


def _statuspage_collector():
    """The status-page collector itself, loaded from its own file: the lanes drawn below are
    built by ITS record builders, so the page is checked against what the collector emits
    rather than against a copy of it written here."""
    path = os.path.join(HERE, "..", "..", "..", "hosts", "msa2", "statuspage-stats",
                        "statuspage_stats.py")
    spec = importlib.util.spec_from_file_location("statuspage_stats", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def scenario_netbird(fx):
    """NetBird's own status page as lanes ([[netbird-status-on-wall]]) — the shapes the
    statuspage-stats collector emits while Gatus is red, through `host.jobs` and no hub code:

      Unavailability of Management service   investigating · orbiting — 2026-09-15's
                                              incident as it was posted, the walk not begun
      Signal service outage                   investigating ✓ identified ✓ monitoring · orbiting
      Dashboard unavailable                   the resolved LAP — every station lit, note
                                              "resolved"; it skipped two stations, which read passed
      Management Service                      a degraded COMPONENT: no track, the status as note

    Side by side for the eye and the check; on the estate a component lane never stands
    beside an open incident on the same page — the collector's own tests pin that.
    """
    sp = _statuspage_collector()
    host = fx["host"]
    now = _now()

    def incident(iid, name, status, walk):
        return sp.parse_incident({"id": iid, "name": name, "status": status, "incident_updates": [
            {"status": st, "created_at": _iso(now - ago)} for st, ago in walk]})

    degraded = []
    host["jobs"] = [j for j in (host.get("jobs") or []) if j.get("host") != "netbird"] + [
        sp.incident_record("netbird", incident(
            "01M2J1BVS7WZFECJCZ3HBKYPWB", "Unavailability of Management service",
            "investigating", [("investigating", 16 * 60)]), degraded),
        sp.incident_record("netbird", incident(
            "01KZSV9FP16HS1V1HHMW9A8AFJ", "Signal service outage", "monitoring",
            [("investigating", 35 * 60), ("identified", 10 * 60), ("monitoring", 5 * 60)]), degraded),
        sp.incident_record("netbird", incident(
            "01KZE64QKGDE9EGKTN0X4N3439", "Dashboard unavailable", "resolved",
            [("investigating", 8 * 60), ("resolved", 2 * 60)]), degraded),
        sp.component_record("netbird", {"id": "01K6EBK812MSTFNEESV0HEYNH0",
                                        "name": "Management Service", "status": "partial_outage"}),
    ]
    assert not degraded, degraded   # every status above is a station
    _pull_timer(host)
    return fx


def _bambu_collector():
    """bambu-stats itself, loaded from its own file: the prints drawn below are built by ITS
    run() over probepi-shaped reports, so the page is checked against what the collector emits
    rather than against a copy of it written here."""
    path = os.path.join(HERE, "..", "..", "..", "hosts", "msa2", "bambu-stats", "bambu_stats.py")
    spec = importlib.util.spec_from_file_location("bambu_stats", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def scenario_print(fx):
    """The 3D printers' prints with the print face ([[printer-lane-room]], ADR-0081's amendment
    of 2026-10-23), built by bambu-stats' own run() over one probepi report:

      H2D   Bolt_Rifle_-_WH40K_Inspired_Cosplay_Prop   printing — 24 %, 93 min left, layer 13 of
                                                        52: the whole name, the bar at the
                                                        printer's percent, its figures, its end
      A1    Benchy                                      finished a minute ago — the lap, green
      P1S   Gridfinity_Bin_3x2                          paused by the printer with an error —
                                                        red, standing, the layer it stopped on
      X1C   Tool_Holder_Plate_2                         preparing, 0 % of 210 layers — its step
                                                        in Bambu's words where layer 0 would
                                                        stand, and its end ([[printer-progress-
                                                        pace]])
      P1P   Cable_Clip_x12                              printing, 3 %, its camera without a
                                                        still yet
      msa2  a face the wall does not know              the ordinary lane, two stations, as if
                                                        it had named no face

    The camera stills ([[printer-camera-on-wall]]): the A1's finished print, the paused P1S and
    the preparing X1C each draw a still at the row's right — the P1S's older, beside why a newer
    one is missing — and the P1P a camera with none yet; the H2D's camera is not read. Each still
    is app/hub/tools/still.jpg, drawn by hand — never a camera's picture — kept by bambu-stats'
    own Stills and served at /api/still/ from the directory it kept them in.

    P1S, X1C and P1P are no printers of the estate's: more names, so that a paused print, one
    that prepares and a camera with no still stand beside the other two. The last record is
    written here on purpose — it is the contract's fallback, not bambu-stats' output.
    """
    bs = _bambu_collector()
    host = fx["host"]
    now = _now()

    def printer(label, at, since=None, **p):
        return {"label": label, "verdict": "read", "why": None, "verdict_since": now - 7200,
                "last_report_at": at, "state_since": since, "remaining_at": at,
                "unread_messages": 0, "print": p}

    def camera(r, name, taken=None, miss=None):
        """probepi's camera facts on a record: the still taken `taken` seconds ago, and a still
        missed since, for the reason `miss`."""
        at = now - taken if taken is not None else None
        r.update(camera=True,
                 still={"at": at, "file": f"{name}-{at}.jpg", "w": 768, "h": 540, "bytes": 3172}
                 if at else None,
                 still_try={"at": now - 30, "why": miss} if miss else None)
        return r

    report = {"schema": bs.SOURCE_SCHEMA, "at": now, "started_at": now - 86400, "printers": {
        "h2d": printer("H2D", now, gcode_state="RUNNING", mc_percent=24, mc_remaining_time=93,
                       layer_num=13, total_layer_num=52, task_id="2182", print_error=0,
                       subtask_name="Bolt_Rifle_-_WH40K_Inspired_Cosplay_Prop"),
        "a1": camera(printer("A1", now - 60, since=now - 60, gcode_state="FINISH", mc_percent=100,
                             mc_remaining_time=0, layer_num=300, total_layer_num=300,
                             subtask_name="Benchy", gcode_start_time=str(now - 4000),
                             print_error=0), "a1", taken=60),
        "p1s": camera(printer("P1S", now - 120, gcode_state="PAUSE", mc_percent=61,
                              mc_remaining_time=48, layer_num=88, total_layer_num=140,
                              task_id="77", subtask_name="Gridfinity_Bin_3x2",
                              print_error=0x07008011), "p1s", taken=400,
                      miss="no frame within 20 s"),
        "x1c": camera(printer("X1C", now, gcode_state="RUNNING", mc_percent=0,
                              mc_remaining_time=148, layer_num=0, total_layer_num=210,
                              task_id="8915", print_error=0, stg_cur=74,
                              subtask_name="Tool_Holder_Plate_2"), "x1c", taken=100),
        "p1p": camera(printer("P1P", now, gcode_state="RUNNING", mc_percent=3,
                              mc_remaining_time=95, layer_num=2, total_layer_num=80,
                              task_id="31", print_error=0, subtask_name="Cable_Clip_x12"), "p1p"),
    }}
    with open(os.path.join(HERE, "still.jpg"), "rb") as fh:
        still = fh.read()
    fx["_stills_dir"] = tempfile.mkdtemp(prefix="hub-stills-")
    stills = bs.Stills(fx["_stills_dir"], "fixture", fetch=lambda url: still)
    payload, _, _ = bs.run("fixture", {}, now, fetch=lambda url: report, stills=stills)
    assert payload["read"] == {"verdict": "read"} and not payload["degraded"], payload
    host["jobs"] = [j for j in (host.get("jobs") or [])
                    if not str(j.get("id", "")).startswith("bambu-")] + payload["jobs"] + [
        {"id": "face/unknown", "host": "msa2", "label": "a face the wall does not know",
         "face": {"name": "hologram"},
         "acts": [{"name": "fetch", "st": "done"},
                  {"name": "render", "st": "on", "k": 1, "n": 4}]}]
    _pull_timer(host)
    # The cams page behind the stills ([[printer-camera-live-view]]), so that a still opens its camera
    # in the preview as on the wall: each printer whose camera probepi reads, as bambu-cams would
    # list it — the X1C's video, as the H2D's is, and the others' pictures, as the A1's are.
    fx["_cams"] = [{"name": n, "label": n.upper(), "kind": "h264" if n == "x1c" else "jpeg"}
                   for n in ("a1", "p1p", "p1s", "x1c")]
    return fx


def scenario_cams(fx):
    """The cams page ([[printer-camera-live-view]]): three cameras as bambu-cams lists them, in
    probepi's order — by name — the A1's pictures and two video cameras, the H2D's and an X1C's, so
    the page's rule stands them H2D, X1C, A1. Each camera plays a picture drawn by hand
    (app/hub/tools/still.jpg, never a camera's) every 2.5 s, after a line of words saying so: open
    /cams.html, or /cams.html?cam=h2d the way a print's still opens it. The X1C is no camera of the
    estate's: a second video camera, so that both halves of the rule show."""
    fx["_cams"] = [{"name": "a1", "label": "A1", "kind": "jpeg"},
                   {"name": "h2d", "label": "H2D", "kind": "h264"},
                   {"name": "x1c", "label": "X1C", "kind": "h264"}]
    return fx


def cam_record(kind: bytes, data: bytes, clock: int = 0) -> bytes:
    """One record the way bambu-cams hands it on (bambu_cams.RECORD, probepi's framing): its kind,
    its length, the camera's clock, then its bytes."""
    return struct.pack("!cII", kind, len(data), clock) + data

def scenario_bots(fx):
    """obsidianai's bots ([[obsidianai-wall-card]]): differing stage walks —
    a voice message mid-transcription (reply waiting), a voice reply being
    written (transcribe done), a plain text reply, and a queued job parked on
    the usage-gated lane, drawn quiet.

    Rows are keyed by MESSAGE, never by job ([[hub-oai-pipeline-split]]): the two
    voice rows here are the same walk at its two phases, so watching `bots` after
    editing that key should show a lane that ADVANCES rather than a pair of strips
    trading places. The `!new` row is the collector's handoff hold — first station
    done, reply not yet written — which is what a tick landing in the 0.1-1.1 s gap
    between the two db jobs now draws instead of nothing."""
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
        {"key": "conv-a:msg-1", "kind": "voice", "vault": "daily", "room": None, "lane": "transcribe", "acts": [
            # whisper's pointer rides the act as k/n SECONDS ([[whisper-progress-any-caller]])
            {"name": "transcribe", "st": "on", "since": _now() - 24, "k": 12.4, "n": 31.4},
            {"name": "reply", "st": "wait"}]},
        {"key": "conv-b:msg-2", "kind": "voice", "vault": "avernus", "room": "Avernus session planning", "lane": "claude", "acts": [
            {"name": "transcribe", "st": "done"},
            {"name": "reply", "st": "on", "since": _now() - 3 * 60}]},
        # the handoff hold: the room is made, the reply row is not written yet
        {"key": "conv-c:msg-3", "kind": "room", "vault": "dnd", "room": "Avernus — #4 — Session prep", "lane": "claude", "acts": [
            {"name": "room", "st": "done"},
            {"name": "reply", "st": "wait", "since": _now() - 1}]},
        {"key": "conv-d:msg-4", "kind": "chat", "vault": "daily", "room": "Recap D&D sessions", "lane": "claude", "acts": [
            {"name": "reply", "st": "on", "since": _now() - 45}]},
        # a briefing ends in its reading ([[hub-briefing-speak-stage]]) — parked on the gate
        # before either station has begun, so the gate IS named here
        {"key": "job:gg77hh88", "kind": "briefing", "vault": "briefing", "room": None, "lane": "claude", "acts": [
            {"name": "briefing", "st": "wait", "since": _now() - 11 * 60},
            {"name": "speak", "st": "wait"}]}]}
    _pull_timer(host)
    return fx


def scenario_boardunread(fx):
    """The board page with a source it could not read — `unread`, never an empty queue.

    The collector's degraded shape: collected_at null and counts null, which is what a
    first run against an unreadable checkout writes. The page must NAME this state; an
    empty board would say "there is no work", which is a different and false claim.
    """
    b = fx.get("board")
    if isinstance(b, dict):
        b["collected_at"] = None
        b["counts"] = None
        b["history"] = None
        b["plan"] = None
        b["goals"] = []
        b["buckets"] = {"front": [], "next": [], "later": []}
        b["watches"] = []
        b["bodies"] = {}
        b["source"] = {"ref": None, "sha": None, "short": None, "committed_at": None,
                       "error": "/var/lib/manamesh/repo/docs/tasks: No such file or directory"}
    return fx


def scenario_boardstale(fx):
    """A board read hours ago, from a commit days old — the two clocks, disagreeing.

    The legend's age is the COLLECTOR and the source line is the BOARD'S OWN COMMIT.
    Here the first is broken (nothing has read the queue in three hours) and the second
    is fine (nobody has merged in two days, which is not a fault). Conflating them into
    one number would make this scenario unreadable, which is why there are two.
    """
    b = fx.get("board")
    if isinstance(b, dict):
        b["collected_at"] = _iso(_now() - 3 * 3600)
        src = b.setdefault("source", {})
        src["committed_at"] = _iso(_now() - 2 * 86400)
    return fx


def scenario_boardfollow(fx):
    """The fetch that opens the board is answered before the run it wakes on msa2 — with the
    board from the last time anyone looked, two hours old — and the page looks again 2, 4 and
    8 s later ([[board-fresh-on-open]]). Here the run lands between the first look and the
    second: the page shows it, and looks no more."""
    b = fx.get("board")
    if isinstance(b, dict):
        old = copy.deepcopy(b)
        old["collected_at"] = _iso(_now() - 2 * 3600)
        fx["_board_seq"] = [old, old, b]
    return fx


# The reader's specimen ([[check-board-mono-subject]]): a page of the check's own, which
# `boardreader` adds to the captured board as one more row of the later list. The reader's
# assertions need a fenced block, headings, lists, a table, marks and [[wiki-links]] to look at,
# and a task file keeps none of them for long: the pass opened hub-press-optics for its eight
# fenced blocks until a rewrite took them away ([[hub-check-two-reds]]), then the live task with
# the most — and on 2026-11-25 one live file in 238 had a fenced block at all. Its slug starts
# with `_`, which no task file's does; one that did would be refused rather than shadowed.
READER_SPECIMEN = "_reader-specimen"
READER_SPECIMEN_BODY = """\
## What
This is not a task. It is the reader's specimen: a page that `check.py` adds to the board it
captured, so that every question the reader's pass asks has something to look at, whatever
happens to any one task file ([[check-board-mono-subject]]).

Until 2026-11-25 the pass opened the live task with the most fenced blocks. That day one live
file in 238 had a fenced block at all, so its next rewrite would have turned the check red on a
page that was right — the same red [[hub-check-two-reds]] had cleared ten days before.

## What the reader has to draw
- **Headings**, which build the section index beside the prose.
- *Emphasis*, `code spans`, [[wiki-links]] to a live task and to a closed one, and a link to
  [the hub's README](../../app/hub/README.md), which the wall never follows.
- Marks no text font has, drawn as inline SVG: ⭐ a key point, ⚠ a warning, ✅ done, ⬜ not
  done, ❓ an open question, 📌 pinned.
  - A nested bullet, whose continuation line
    belongs to it rather than standing alone.
  - A second nested bullet.

1. An ordered list.
2. Its second item.

### A diagram that only lines up in the mono face
```
┌───────────┐  captured   ┌────────────┐
│ /api/board│ ──────────> │  check.py  │
└───────────┘             └─────┬──────┘
                                │ adds this page
                          ┌─────┴──────┐
                          │ the reader │
                          └────────────┘
```

### A table
| what | where |
| --- | --- |
| the page that draws this | `app/hub/site/board.js` |
| this specimen | `app/hub/tools/preview.py` |
| the assertions it feeds | `app/hub/tools/check.py`, `assert_reader` |

> A quote, which the renderer draws as one block however many lines it is written on in the
> file.

## Why a specimen and not a task file
A check that names its subject goes stale when the estate moves, and a check that picks its
subject from the capture fails when the capture holds none. For most questions the capture is
the right subject, because the question is about what the estate is doing. The reader's are
not: they ask whether the renderer draws a fenced block in the panel's own mono face, whether a
mark becomes an SVG, whether a link becomes a control. Those are questions about the page, and
a page of the check's own answers them every time.

The rest of the board stays the capture — every arc, every row and every body are the live
queue's — so the board's own assertions still look at what the estate is doing.

### What stays live
The closed-task pass still opens a record off the chronicle, which the reader fetches lazily on
the first follow of a [[wiki-link]] into a closed task. That route is the reader's common one:
most of the links in the live queue point at closed tasks.

### What this page must never become
A task. Nothing links to it and the collector never sees it: it exists only in the fixtures
`check.py` and `preview.py` serve, for the length of one run.

## Log
- 2026-11-25 — written for [[check-board-mono-subject]], in session 2 of
  [[board-shows-what-can-start]], at Daniel's call: the check brings its own sample task, so no
  live file can break it again.
  - Long enough to scroll: the reader's pass scrolls it before a fetch and reads that a fetch
    leaves it where it was.
"""


def scenario_boardreader(fx):
    """The captured board with the reader's specimen on it, as one more row of the later list —
    the page every reader assertion opens ([[check-board-mono-subject]]). Everything else on the
    board is the capture's."""
    b = fx.get("board")
    if not isinstance(b, dict) or not isinstance(b.get("buckets"), dict):
        return fx
    bodies = b.setdefault("bodies", {})
    if READER_SPECIMEN in bodies:
        raise ValueError(f"the capture holds a task named {READER_SPECIMEN}: the specimen would "
                         "shadow it — rename one of the two")
    later = b["buckets"].setdefault("later", [])
    later.append({"slug": READER_SPECIMEN, "title": "The reader's specimen — check.py's own page",
                  "desc": "check.py adds this page to the board it captured, so the reader's pass "
                          "always has a fenced block, marks, a table and links to look at",
                  "area": "hub", "type": "check", "status": "queued", "priority": "later",
                  "size": "", "adr": "", "blocked_by": [], "parent": "", "opened": "2026-11-25",
                  "children": []})
    later.sort(key=lambda n: n["slug"].encode())   # where the collector would put it
    bodies[READER_SPECIMEN] = READER_SPECIMEN_BODY
    counts = b.get("counts")
    if isinstance(counts, dict):
        if "waiting" in counts:                     # a board/v2 feed says what every row waits on
            later[[n["slug"] for n in later].index(READER_SPECIMEN)]["waits"] = None
            counts["ready"] += 1
        for k in ("tasks", "later"):
            if isinstance(counts.get(k), int):
                counts[k] += 1
    # The specimen is open today, so the line's last day holds it too ([[board-open-tasks-chart]]).
    h = b.get("history")
    if isinstance(h, dict) and h.get("open"):
        h["open"][-1] += 1
    return fx


def _board_nodes(b):
    """Every row of a board feed, however deep it nests."""
    todo = (list(b.get("goals") or []) + [n for v in (b.get("buckets") or {}).values() for n in v]
            + list(b.get("watches") or []))
    while todo:
        n = todo.pop()
        yield n
        todo.extend(n.get("children") or [])


def scenario_boardwaits(fx):
    """The captured board with the check's own shapes of what waits on it, and no session
    running ([[board-ready-first]]): a goal that waits, with a task that waits through it; a goal
    whose next session has a precondition; a task with an open blocker of its own, one blocked
    with nothing to name, and their blocker, which can start; a goal and a task that wait for a
    date (`until`, board/v5) — and no row the collector says can start carries one, since from its
    day a date is no wait at all ([[board-blocked-until]]); and, on a board/v6 capture, a goal no
    session is planned for that waits on nothing and one that waits, which the arcs group under
    their own legend and with what waits ([[board-goals-without-sessions]]). Whatever the queue
    holds that day,
    every shape the page must draw is here. Each slug starts with `_`, which sorts it first in
    the collector's order, so the page has to move every one that waits — and with nothing
    running, `next up` is drawn and has to pass over both goals.

    A board/v1 capture says nothing of what waits: the scene is left unset, and the check fails
    it by name."""
    b = fx.get("board")
    if (not isinstance(b, dict) or not isinstance(b.get("counts"), dict)
            or "waiting" not in b["counts"]):
        return fx

    def row(slug, what, **kw):
        n = {"slug": slug, "title": slug, "desc": f"the check's own row: {what}", "area": "hub",
             "type": "check", "status": "queued", "priority": "later", "size": "", "adr": "",
             "blocked_by": [], "parent": "", "opened": "2026-11-25", "waits": None, "children": []}
        n.update(kw)
        return n

    def goal(slug, what, title, pre="", **kw):
        s = {"n": 1, "title": title, "status": "planned", "kind": "build", "tasks": [],
             "precondition": pre, "exit": "", "after": [], "record": ""}
        g = row(slug, what, type="goal", **kw)
        g["sessions"] = [s]
        g["walk"] = {"total": 1, "done": 0,
                     "next": {k: s[k] for k in ("n", "title", "status", "kind", "precondition")}}
        return g

    blk = "_wait-blocker"
    dated = {"on": [], "until": "2026-12-02", "blocked": False, "via": None}
    b["goals"][:0] = [
        goal("_wait-dated", "a goal that waits for a date", "a session that waits for its day",
             waits=dict(dated)),
        goal("_wait-once", "a goal whose next session has a precondition",
             "a session once its precondition holds", pre="the check's own precondition"),
        goal("_wait-goal", "a goal that waits on other work", "a session that waits",
             status="blocked", blocked_by=[blk],
             waits={"on": [blk], "blocked": True, "via": None},
             children=[row("_wait-via", "a task in a goal that waits", parent="_wait-goal",
                           waits={"on": [blk], "blocked": True, "via": "_wait-goal"})])]
    bare = _board_v6(b) and isinstance((b.get("plan") or {}).get("unplanned"), list)
    if bare:
        held = {"on": [blk], "until": None, "blocked": False, "via": None}
        for slug, what, w in (("_wait-bare", "a goal no session is planned for", None),
                              ("_wait-bare-held", "a goal no session is planned for that waits",
                               held)):
            g = row(slug, what, type="goal", waits=w)
            g["sessions"], g["walk"] = [], {"total": 0, "done": 0, "next": None}
            b["goals"].insert(0, g)
            b["plan"]["unplanned"].append({"goal": slug, "waits": w, "settled": False, "tasks": 0,
                                           "priority": "later"})
        b["plan"]["unplanned"].sort(key=_bare_order)
    b["buckets"]["front"][:0] = [row(blk, "the blocker, which can start", priority="front")]
    b["buckets"]["later"][:0] = [
        row("_wait-blocked", "a task blocked with nothing to name", status="blocked",
            waits={"on": [], "blocked": True, "via": None}),
        row("_wait-own", "a task with an open blocker of its own", blocked_by=[blk],
            waits={"on": [blk], "blocked": False, "via": None}),
        row("_wait-date", "a task that waits for a date", waits=dict(dated))]
    for g in _board_nodes(b):                       # nothing in flight
        nx = (g.get("walk") or {}).get("next")
        if nx and nx.get("status") == "running":
            nx["status"] = "planned"
            for s in g.get("sessions") or []:
                if s.get("status") == "running":
                    s["status"] = "planned"
    # A board/v4 capture places every goal's sessions (`plan`), and the arcs group by it: the
    # scene's two goals get the lanes the collector would give them ([[board-plan-view]]).
    lanes = (b.get("plan") or {}).get("lanes")
    if isinstance(lanes, list):
        lanes += [{"goal": "_wait-once", "state": "once", "unblocks": [], "sessions": [
                      {"n": 1, "col": 0, "state": "once", "waits": None, "after": []}]},
                  {"goal": "_wait-goal", "state": "waits", "unblocks": [], "sessions": [
                      {"n": 1, "col": 1, "state": "waits",
                       "waits": {"on": [blk], "blocked": True, "via": None}, "after": []}]},
                  {"goal": "_wait-dated", "state": "waits", "unblocks": [], "sessions": [
                      {"n": 1, "col": 1, "state": "waits", "waits": dict(dated), "after": []}]}]
        lanes.sort(key=_plan_order)
    c = b["counts"]
    for k, n in (("tasks", 5), ("ready", 1), ("waiting", 4), ("goals", 5 if bare else 3),
                 ("front", 1), ("later", 3)):
        c[k] += n
    # The scene's five tasks are open today, so the line's last day holds them too: the line ends
    # at the band's count ([[board-open-tasks-chart]]).
    h = b.get("history")
    if isinstance(h, dict) and h.get("open"):
        h["open"][-1] += 5
    return fx


def scenario_boardv1(fx):
    """The feed a board/v1 collector wrote — no row says what it waits on, and the counts say
    `blocked` where they now say `ready` and `waiting`. What the page reads from the old file in
    the minutes between a landing and the collector's first run on the new code: it must draw
    the board it drew before, never one where nothing waits."""
    b = fx.get("board")
    if not isinstance(b, dict) or not isinstance(b.get("counts"), dict):
        return fx
    b["schema"] = "board/v1"
    b.pop("history", None)
    b.pop("plan", None)
    nodes = list(_board_nodes(b))
    live = {n["slug"] for n in nodes}
    for n in nodes:
        n.pop("waits", None)
    c = b["counts"]
    c.pop("ready", None)
    c.pop("waiting", None)
    c["blocked"] = sum(1 for n in nodes if any(s in live for s in n.get("blocked_by") or []))
    return fx


def scenario_boardv2(fx):
    """The feed a board/v2 collector wrote — no `history`. What the page reads in the minutes
    between a landing and the collector's first run on the new code: the plan view says its chart
    is unread and the band's trend reads "–", never a queue with no past
    ([[board-open-tasks-chart]])."""
    b = fx.get("board")
    if not isinstance(b, dict) or not isinstance(b.get("counts"), dict):
        return fx
    b["schema"] = "board/v2"
    b.pop("history", None)
    b.pop("plan", None)
    return fx


def scenario_boardv3(fx):
    """The feed a board/v3 collector wrote — no `plan`. What the page reads in the minutes
    between a landing and the collector's first run on the new code: the plan says it is unread,
    never that nothing is planned, and the arcs group by the rule the page used before the plan —
    the goal's own wait, then its next session's precondition ([[board-plan-view]])."""
    b = fx.get("board")
    if not isinstance(b, dict) or not isinstance(b.get("counts"), dict):
        return fx
    b["schema"] = "board/v3"
    b.pop("plan", None)
    return fx


def scenario_boardv5(fx):
    """The feed a board/v5 collector wrote — the goals no session is planned for named, not rows.
    What the page reads in the minutes between a landing and the collector's first run on the new
    code: the plan names them beneath it and the arcs give each its own wait alone, as the page did
    before board/v6 — never a plan that lost them ([[board-goals-without-sessions]])."""
    b = fx.get("board")
    p = b.get("plan") if isinstance(b, dict) else None
    if not isinstance(p, dict) or not isinstance(p.get("unplanned"), list):
        return fx
    b["schema"] = "board/v5"
    p["unplanned"] = sorted((u["goal"] if isinstance(u, dict) else u for u in p["unplanned"]),
                            key=str.encode)
    return fx


def _plan_order(lane):
    """The collector's order of the plan's lanes (board_stats.py, `plan`): the goals others wait
    on first, with how many, then by name; what waits last."""
    return (lane["state"] == "waits", -len(lane["unblocks"]), lane["goal"].encode())


def _bare_order(row):
    """The collector's order of the goals no session is planned for (board_stats.py,
    `unplanned_rows`): what waits on nothing first, then by priority, then by name."""
    return (row["waits"] is not None, ("front", "next", "later").index(row["priority"]),
            row["goal"].encode())


def _board_v6(b):
    """Whether a board feed is board/v6 or later: its goals with no session planned are rows."""
    m = re.fullmatch(r"board/v(\d+)", str(b.get("schema") or ""))
    return bool(m) and int(m.group(1)) >= 6


def scenario_boardplan(fx):
    """The captured board with the check's own goals on its plan, opened on the plan view
    ([[board-plan-view]]). Whatever the queue holds that day, every shape the plan must draw is
    here: a goal another waits on, and so first with its count; a session that can start now, one
    once its precondition holds, one running ahead of an earlier planned one, and the sessions
    after them; a session mid-lane that waits on work no session holds, in the column its order
    gives; a goal whose first session waits for a date, one step after now, as nothing that waits is
    in now ([[board-blocked-until]]); a
    goal whose own row waits on nothing while its first session's task waits on another goal's
    work — quiet-hours-removed's shape, which the arcs must group as waiting too; a wait between
    goals and a soft `after:`; and the goals no session is planned for, as rows of their own
    ([[board-goals-without-sessions]]) — one with no sessions yet, one whose every session has
    settled, and one that waits, which goes with what waits — or, on a capture from before
    board/v6, named beneath the plan. Each slug starts with `_`, which no task file's does.

    A capture from before the plan cannot carry the scene: it is left unset, and the check fails
    it by name."""
    b = fx.get("board")
    if (not isinstance(b, dict) or not isinstance(b.get("counts"), dict)
            or not isinstance(b.get("plan"), dict)):
        return fx

    def ses(n, title, status="planned", tasks=(), pre="", after=()):
        return {"n": n, "title": title, "status": status, "kind": "build", "tasks": list(tasks),
                "precondition": pre, "exit": "", "after": list(after), "record": ""}

    def goal(slug, what, sessions, status="queued", waits=None):
        nx = next((s for st in ("running", "planned") for s in sessions if s["status"] == st), None)
        return {"slug": slug, "title": slug, "desc": f"the check's own goal: {what}", "area": "hub",
                "type": "goal", "status": status, "priority": "", "size": "", "adr": "",
                "blocked_by": [], "parent": "", "opened": "2026-11-25", "waits": waits,
                "children": [], "sessions": sessions,
                "walk": {"total": len(sessions),
                         "done": sum(1 for s in sessions if s["status"] == "done"),
                         "next": None if nx is None else {k: nx[k] for k in (
                             "n", "title", "status", "kind", "precondition")}}}

    def lane(g, state, sessions, unblocks=()):
        return {"goal": g, "state": state, "unblocks": list(unblocks), "sessions": [
            {"n": n, "col": col, "state": st, "waits": w, "after": list(af)}
            for n, col, st, w, af in sessions]}

    wait_ft = {"on": ["_plan-ft"], "blocked": False, "via": None}
    wait_loose = {"on": ["_plan-loose"], "blocked": False, "via": None}
    wait_date = {"on": [], "until": "2026-12-02", "blocked": False, "via": None}
    b["goals"][:0] = [
        goal("_plan-dated", "a goal whose first session waits for a date",
             [ses(1, "waits for its day", tasks=["_plan-dt"]),
              ses(2, "after the session before it", tasks=["_plan-dt"])]),
        goal("_plan-runs", "a session running ahead of an earlier planned one",
             [ses(1, "planned after another goal's first session", after=["_plan-ft1"]),
              ses(2, "a session that runs", status="running")], status="active"),
        goal("_plan-first", "a goal another waits on",
             [ses(1, "a session that can start now", tasks=["_plan-ft1"]),
              ses(2, "after the session before it", tasks=["_plan-ft2"]),
              ses(3, "the work another goal waits on", tasks=["_plan-ft"])]),
        goal("_plan-once", "a goal whose first session has a precondition",
             [ses(1, "once its precondition holds", pre="the check's own precondition"),
              ses(2, "waits on work no session holds", tasks=["_plan-ot"])]),
        goal("_plan-waits", "a goal that waits through its first session's task",
             [ses(1, "waits on another goal's work", tasks=["_plan-wt"]),
              ses(2, "after the session before it", tasks=["_plan-wt"])]),
        goal("_plan-intent", "a goal no session is planned for", []),
        goal("_plan-settled", "a goal whose every session has settled",
             [ses(1, "a session done", status="done", tasks=["_plan-st"])]),
        goal("_plan-held", "a goal no session is planned for that waits on other work", [],
             waits=dict(wait_ft)),
    ]
    p = b["plan"]
    p["lanes"] += [
        lane("_plan-first", "ready", [(1, 0, "ready", None, ()), (2, 1, "queued", None, ()),
                                      (3, 2, "queued", None, ())], unblocks=["_plan-waits"]),
        lane("_plan-once", "once", [(1, 0, "once", None, ()), (2, 1, "waits", wait_loose, ())]),
        lane("_plan-runs", "running", [(2, 0, "running", None, ()),
                                       (1, 1, "queued", None, ("_plan-ft1",))]),
        lane("_plan-waits", "waits", [(1, 3, "waits", wait_ft, ()), (2, 4, "queued", None, ())]),
        lane("_plan-dated", "waits", [(1, 1, "waits", wait_date, ()), (2, 2, "queued", None, ())]),
    ]
    p["lanes"].sort(key=_plan_order)
    p["edges"] = [{"from": {"goal": "_plan-first", "n": 1}, "to": {"goal": "_plan-runs", "n": 1},
                   "soft": True},
                  {"from": {"goal": "_plan-first", "n": 3}, "to": {"goal": "_plan-waits", "n": 1},
                   "soft": False}] + p["edges"]
    if _board_v6(b):
        p["unplanned"] += [
            {"goal": "_plan-intent", "waits": None, "settled": False, "tasks": 0, "priority": "front"},
            {"goal": "_plan-settled", "waits": None, "settled": True, "tasks": 2, "priority": "next"},
            {"goal": "_plan-held", "waits": dict(wait_ft, until=None), "settled": False, "tasks": 1,
             "priority": "later"}]
        p["unplanned"].sort(key=_bare_order)
    else:
        p["unplanned"] = sorted(p["unplanned"] + ["_plan-held", "_plan-intent", "_plan-settled"],
                                key=str.encode)
    b["counts"]["goals"] += 8
    return fx


def scenario_boardhistory(fx):
    """The captured board with the check's own series of open and finished tasks
    ([[board-open-tasks-chart]]), opened on the plan at 180 days. Whatever the queue's own history
    holds that day, every shape the chart must draw is here: a queue younger than the longest
    window, so 180 days reaches back before it opened; weeks the window and today cut short at
    90 days, which neither starts on a Monday nor ends on a Sunday; days with nothing finished, and
    one far above the rest; and two tasks the line cannot place — one still open, so the line ends
    one below the band's count, and one closed. Fixed dates, so each shape is there every day."""
    b = fx.get("board")
    if not isinstance(b, dict) or not isinstance(b.get("counts"), dict):
        return fx
    to, frm = date(2026, 11, 25), date(2026, 7, 15)      # a Wednesday, and 133 days before it
    n = (to - frm).days + 1
    target = max(0, b["counts"]["tasks"] - 1)             # one open task the line cannot place
    opn = [max(0, target - (n - 1 - i) // 2 + (0 if i == n - 1 else (i * 7) % 11 - 5))
           for i in range(n)]
    fin = [0 if i % 6 == 0 else (i * 5) % 7 for i in range(n)]
    fin[n - 20] = 25
    fin[n - 1] = 3
    b["history"] = {"from": frm.isoformat(), "to": to.isoformat(), "open": opn, "finished": fin,
                    "unplaced": [{"slug": "_hist-undated", "live": True},
                                 {"slug": "_hist-closed-undated", "live": False}]}
    return fx


def scenario_gpu(fx):
    """The GPU meter loaded — the state a healthy estate almost never shows.

    The card is awake a few percent of the time, so on a live fixture this area is correctly
    ABSENT and there is nothing to look at. Since [[gpu-job-queue]] one job holds the card at a
    time, so the loaded shape is ONE holder with its temperature and load beside the bar
    ([[gpu-work-on-the-wall]]) and, behind it, a job WAITING for its turn — the queue line.
    `gpuidle` / `gpuunread` / `gpuhot` carry the other states: a dead read must NOT look like a
    quiet card, an unheld card's readings are unread rather than zero, and a temperature near
    the card's own limit is graded.
    """
    host = fx["host"]
    now = _now()
    host["gpu"] = {
        "state": "loaded", "bdf": "0000:06:00.0",
        "vram_total_b": 34209595392,
        "vram_used_b": 10_100_000_000,
        "holders": [
            {"pid": 5570, "who": "tts-higgs", "vram_b": 9_700_000_000},
        ],
        "awake_s": 95, "active_ms": 2_000_000, "suspended_ms": 40_000_000,
        "active_since": now - 95,
        "temp_c": 71.0, "temp_crit_c": 110.0, "busy_pct": 97,
        "queue": [{"ticket": 17, "who": "tts-higgs", "at": now - 96},
                  {"ticket": 18, "who": "whisper", "at": now - 64}],
    }
    return fx


def scenario_gpuidle(fx):
    """Awake, and nothing is holding it — the state the hold alarm exists for. The collector
    does not read temperature or load here (a read would be what keeps the card awake), so
    they arrive null and must draw as unread, never as 0."""
    host = fx["host"]
    host["gpu"] = {
        "state": "loaded", "bdf": "0000:06:00.0",
        "vram_total_b": 34209595392, "vram_used_b": 21_000_000,
        "holders": [], "awake_s": 2400,
        "active_ms": 2_000_000, "suspended_ms": 40_000_000,
        "active_since": _now() - 2400,
        "temp_c": None, "temp_crit_c": None, "busy_pct": None, "queue": [],
    }
    return fx


def scenario_gpuhot(fx):
    """A held card within 10 % of its own critical limit: the temperature is graded against
    `temp_crit_c`, and the load beside it — 100 %, a card doing its job — is not."""
    fx = scenario_gpu(fx)
    g = fx["host"]["gpu"]
    g.update({"temp_c": 104.0, "busy_pct": 100, "queue": g["queue"][:1]})
    return fx


def scenario_imagegen(fx):
    """imagegen's session holds the card — the one holder the wall offers to end
    ([[imagegen-wall-release]]). hoststats names the engine by its container and the card queue
    names the ticket by its `who`; whisper waits behind it, so the queue line shows the wait the
    button exists to cut short. `gpu` (the speech engine holding) is the same area without it."""
    host = fx["host"]
    now = _now()
    host["gpu"] = {
        "state": "loaded", "bdf": "0000:06:00.0",
        "vram_total_b": 34209595392,
        "vram_used_b": 26_500_000_000,
        "holders": [
            {"pid": 7311, "who": "imagegen-engine", "vram_b": 26_100_000_000},
        ],
        "awake_s": 5400, "active_ms": 2_000_000, "suspended_ms": 40_000_000,
        "active_since": now - 5400,
        "temp_c": 48.0, "temp_crit_c": 110.0, "busy_pct": 0,
        "queue": [{"ticket": 40, "who": "imagegen", "at": now - 5410},
                  {"ticket": 41, "who": "whisper", "at": now - 300}],
    }
    return fx


def scenario_gpuunread(fx):
    """The collector could not look. This must not read as `asleep`."""
    host = fx["host"]
    host["gpu"] = {"state": "unread", "bdf": "0000:06:00.0", "holders": [],
                   "vram_total_b": None, "vram_used_b": None, "awake_s": None,
                   "active_ms": None, "suspended_ms": None, "active_since": None,
                   "temp_c": None, "temp_crit_c": None, "busy_pct": None, "queue": None}
    host["degraded"] = list(host.get("degraded") or []) + ["gpu runtime_status unreadable"]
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


# How many down checks the spine's verdict still names one by one (app.js, `NAME_DOWN_UPTO`).
# Spelled once more here because the two scenes below stand on either side of it: a whole
# group of MORE rows than this reads `all in <group>`, and a whole group of this many or fewer
# is named row by row. A page that moves the number fails one of the two.
NAME_DOWN_UPTO = 4


def _one_group_down(fx, least, most=None):
    """One whole group red and every other probe green: the group of the capture with at
    least `least` rows and at most `most` — the one nearest the number the two scenes stand
    on either side of: the smallest where there is no `most`, the largest where there is (by
    name, where two are as near). The group is CHOSEN from the capture, never named here: the scene named `deploy`
    until the Pis' retirement left it with four rows, when the page — rightly — began to
    name them and the scene's assertion failed on untouched main
    ([[hub-check-two-reds]]). What was chosen is left in `_scene` for the assertion; a
    capture with no such group leaves a reason there instead, and the assertion fails on it:
    a scene that could not be set is not a scene that passed.

    Every OTHER probe is made green first, because "one group down" is the state and a
    capture is whatever the estate was doing: taken while another row was red (`hosts_msa2`
    on 2026-09-15 and again on 2026-10-01) it became one group and a bit, the verdict read
    `6 down · deploy 5 · hosts 1`, and the scenario's own assertion failed on untouched main."""
    sizes = {}
    for e in fx.get("estate", []):
        for r in e.get("results") or []:
            r["success"] = True
        sizes.setdefault(e.get("group") or "", []).append(e.get("name") or "")
    fit = sorted((len(names), group) for group, names in sizes.items()
                 if group and len(names) >= least and (most is None or len(names) <= most))
    if not fit:
        fx["_scene"] = {"group": None, "why": "the capture has no group of %d%s rows: %s" % (
            least, " or more" if most is None else " to %d" % most,
            ", ".join("%s %d" % (g, len(n)) for g, n in sorted(sizes.items())))}
        return fx
    group = fit[0][1] if most is None else sorted(fit, key=lambda f: (-f[0], f[1]))[0][1]
    fx["_scene"] = {"group": group, "names": sorted(sizes[group])}
    return _redden(fx, 10_000, group=group)


def scenario_stormgroup(fx):
    """One group down entirely — a single host dying, and the verdict's `all in <group>`
    branch, which exists so the count is not printed twice. A group of more rows than the
    verdict names one by one."""
    return _one_group_down(fx, NAME_DOWN_UPTO + 1)


def scenario_stormnamed(fx):
    """One group down entirely, and small enough to name: at three metres a red tooth is not
    identifiable, so few enough rows are named — a whole group of them included."""
    return _one_group_down(fx, 2, NAME_DOWN_UPTO)


def scenario_updatestale(fx):
    """The estate last went live on an update eight days ago: the shelf tile's YELLOW
    ageing branch."""
    morning = _press_run(3 * 3600, "prepared")
    return _press_tile(fx, press_entry(morning, prepared=morning, live_days=8))


def scenario_updateoverdue(fx):
    """Fifteen days ago, by an update of the rebuilt press: the RED one. Nothing pages on
    this — not because being behind is wanted (everything autoupdates is the goal, ADR-0075
    2026-08-29) but because it is a slow maintenance signal: the wall says how many."""
    morning = _press_run(3 * 3600, "prepared")
    return _press_tile(fx, press_entry(morning, prepared=morning, live_days=15,
                                       live_run="20261031T064500Z"))


def scenario_updateseed(fx):
    """Fifteen days ago, and the rebuilt press has taken no update live yet — the old press's
    last run is all the tile has. YELLOW, never red: until the press is built no press can run
    (Daniel, 2026-11-10), and a red tile would alarm at that decision (2026-11-15)."""
    morning = _press_run(3 * 3600, "prepared")
    return _press_tile(fx, press_entry(morning, prepared=morning, live_days=15))


def scenario_idle(fx):
    """The resting state this panel is designed around: nothing wrong, nothing
    on — and since the rebuild, NO ZONE AT ALL. The ledger holds the facts."""
    host = fx["host"]
    host["jobs"] = [j for j in (host.get("jobs") or [])
                    if not str(j.get("id", "")).startswith("kestra/")]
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
    cell). A red gate never appears in `recent` — producer-suppressed, the red-gate
    strip's — and a green one is the gate's own lap (`laps`)."""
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


def scenario_laps(fx):
    """Finished work, one way ([[hub-finished-lap]]): every lane that ended holds a lap
    for DONE_LAP_S after its END — green or red, in place — and then draws nothing.

      forge · !77       an MR pipeline green 60 s ago: its lap, "✓ passed"
      gate · bbbbbbb    the gate on main green 60 s ago: its OWN lap, under its walk's name
      edgewalk · fix/…  a red pipeline 45 s ago: a red lap
      forge · !76       green 200 s ago and still on the wire: its lap is OVER. The old
                        clock ran from the wall's first sighting and drew it in full
      lap · passed      a contract record that ended 60 s ago, every act done: green
      lap · failed      ended on a `bad` act: red, the station named
      lap · noted       ended with the producer's own word: "✓ resolved"
      lap · over        ended 200 s ago: nothing
      live · work       one running record, so the header has both counts to keep apart

    …and the landing strip, a pull due on b…, opening at `estate`: the `gate` station
    that the gate's own lap made a duplicate is gone. Every other source is emptied so
    the header's count is exact.
    """
    host = fx["host"]
    now = _now()
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    gate = {"iid": 360, "id": 3601, "ref": "main", "sha": "b" * 40, "source": "push",
            "status": "success", "url": "https://forge/x", "at": now - 60}
    mr = {"iid": 361, "id": 3602, "ref": "refs/merge-requests/77/head", "sha": "c" * 40,
          "source": "merge_request_event", "status": "success", "url": "https://forge/x",
          "at": now - 60}
    old = {"iid": 359, "id": 3599, "ref": "refs/merge-requests/76/head", "sha": "d" * 40,
           "source": "merge_request_event", "status": "success", "url": "https://forge/x",
           "at": now - 200}
    red = {"iid": 84, "id": 2201, "ref": "fix/zigbee2mqtt", "sha": "e" * 40,
           "source": "push", "status": "failed", "url": "https://g/x", "at": now - 45}
    host["ci"] = {"gitlab": [
        {**idle_row("manamesh"), "recent": []},
        {**idle_row("edgewalk"), "recent": [red]},
        forge_row(main_sha="b" * 40, deploy_sha="b" * 40, recent=[gate, mr, old])]}

    def walked(*names):
        return [{"name": n, "st": "done"} for n in names]
    host["jobs"] = [
        {"id": "live/work", "host": "msa2", "label": "live · work",
         "acts": [{"name": "work", "st": "on", "since": now - 30}]},
        {"id": "lap/passed", "host": "msa2", "label": "lap · passed", "ended": now - 60,
         "acts": walked("one", "two")},
        {"id": "lap/failed", "host": "msa2", "label": "lap · failed", "ended": now - 60,
         "acts": [{"name": "one", "st": "done"}, {"name": "two", "st": "bad"}]},
        {"id": "lap/noted", "host": "netbird", "label": "lap · noted", "ended": now - 60,
         "note": "resolved", "acts": walked("investigating", "resolved")},
        {"id": "lap/over", "host": "msa2", "label": "lap · over", "ended": now - 200,
         "acts": walked("one", "two")}]
    host["recordings"] = {"sessions": []}
    host["obsidianai"] = {"jobs": [], "queue": {"claude": 0, "transcribe": 0, "speech": 0}}
    host["whisper"] = {"job": None, "last": None, "engine": None}
    host["kopia_active"] = []
    for t in host.get("timers") or []:
        t["running"] = False
    _pull_timer(host)
    return fx


def scenario_lapshot(fx):
    """A hot box whose board holds nothing but laps ([[hub-finished-lap]]). A finished lane
    is not load, so the hot-and-empty note speaks — "nothing on the board claims it" —
    where counting the laps as running work kept it quiet. `laps` with its running lanes
    taken away: the live record gone, the landing done."""
    fx = scenario_laps(fx)
    host = fx["host"]
    host["jobs"] = [j for j in host["jobs"] if j.get("ended") is not None]
    for row in host["ci"]["gitlab"]:
        if row.get("delivery"):
            row["main_sha"] = row["deploy_sha"] = "a" * 40
    host["cpu_pct"] = 96.0
    return fx


def _hoststats_collector():
    """hoststats itself, loaded from its own file — the statuspage rule
    (`_statuspage_collector`): the finished work `ends` draws is what ITS producers emit
    for queues this harness builds, so the page is checked against the collector's real
    output rather than against a copy of its shape written here."""
    path = os.path.join(HERE, "..", "..", "..", "hosts", "msa2", "hoststats", "hoststats.py")
    spec = importlib.util.spec_from_file_location("hoststats", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rewrite_record_writer():
    """obsidianai's own writer of the speech lane's rewrite record, loaded from its file (the
    `_hoststats_collector` rule): the `rewrite` station is drawn from a record ITS module wrote,
    never one written here by hand ([[hub-oai-listening-stage]])."""
    path = os.path.join(HERE, "..", "..", "obsidianai", "src", "worker", "rewrite_record.py")
    spec = importlib.util.spec_from_file_location("rewrite_record", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _recording_collector():
    """recording-stats itself, loaded from its own file (the `_hoststats_collector` rule):
    how a recording ENDS is what ITS `snapshot()` says for a GitLab and a queue this harness
    builds, relayed by hoststats' own relay — never a session row written here by hand."""
    path = os.path.join(HERE, "..", "..", "..", "hosts", "msa2", "recording-stats",
                        "recording_stats.py")
    spec = importlib.util.spec_from_file_location("recording_stats", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# The five sessions `ends` draws its recordings from — one per repo, because a strip is
# labelled by its repo and the check reads lanes by label.
ENDS_SESSIONS = {"meetings": "2026-10-06_meetWALKS001", "avernus": "2026-10-06_avrnDONE0002",
                 "pirates": "2026-10-06_pratFAIL0003", "one-shots": "2026-10-06_shotPUBF0004",
                 "old-campaign": "2026-10-06_goneOVER0005"}
ENDS_PIRATE_TRACKS = ["1-daniel_0.flac", "2-robin_0.flac", "3-player6_0.flac"]


def _ends_recordings(hs, tmp, now):
    """`recordings` as hoststats relays it, for five sessions that ended five ways.

    GitLab is answered here in the shapes measured on gitlab.manamesh.org on 2026-10-06 —
    the pipelines LIST (no `finished_at`: the end is `updated_at`), a pipeline's jobs, a
    commit's title, a session folder's tree — and obsidianai's closed recording jobs are
    rows in the queue the caller built from its migrations. recording-stats' own
    `snapshot()` reads both and judges; hoststats' own relay names what it forwards.
    """
    import re
    import urllib.parse

    rs = _recording_collector()
    M, A, P, O, X = (ENDS_SESSIONS[k] for k in ("meetings", "avernus", "pirates",
                                                "one-shots", "old-campaign"))
    repos = [
        {"id": "campaigns/meeting-minutes", "label": "meetings", "default": True},
        {"id": "campaigns/descent-into-avernus-recordings", "label": "avernus",
         "match": ["avernus"], "queue": "campaigns/descent-into-avernus"},
        {"id": "campaigns/pirate-campaign-recordings", "label": "pirates",
         "match": ["pirate"], "queue": "campaigns/pirate-campaign"},
        {"id": "campaigns/one-shots", "label": "one-shots"},
        {"id": "campaigns/old-campaign", "label": "old-campaign"},
    ]

    def row(pid, ref, status, ago):
        return {"id": pid, "ref": ref, "status": status, "sha": f"sha{pid}",
                "web_url": f"https://gitlab.manamesh.org/p/{pid}",
                "created_at": _iso(now - ago - 90), "updated_at": _iso(now - ago)}

    pages = {
        # its transcription passed a minute ago and its notes wait in the queue; the
        # checkpoint pushes left their skipped rows above the pipeline, as they do
        "campaigns/meeting-minutes": [row(104, f"session/{M}", "skipped", 61),
                                      row(103, "main", "skipped", 62),
                                      row(102, f"session/{M}", "skipped", 80),
                                      row(101, f"session/{M}", "success", 60)],
        # transcribed long ago; its notes were published 50 s ago — in the CONTENT repo
        "campaigns/descent-into-avernus-recordings": [row(201, f"session/{A}", "success", 1500)],
        "campaigns/descent-into-avernus": [row(211, "main", "success", 50),
                                           row(210, "main", "skipped", 1499)],
        # its transcription failed 45 s ago, on the second of three tracks
        "campaigns/pirate-campaign-recordings": [row(302, f"session/{P}", "skipped", 70),
                                                 row(301, f"session/{P}", "failed", 45)],
        "campaigns/pirate-campaign": [],
        # its publish ran and failed 40 s ago
        "campaigns/one-shots": [row(402, "main", "failed", 40),
                                row(401, f"session/{O}", "success", 900)],
        # published 200 s ago: still on the wire, and its lap is over
        "campaigns/old-campaign": [row(502, "main", "success", 200),
                                   row(501, f"session/{X}", "success", 1200)],
    }
    jobs = {301: [{"name": "transcribe", "status": "failed"},
                  {"name": "land-enqueue", "status": "skipped"}],
            402: [{"name": "publish", "status": "failed"}]}
    titles = {"sha211": f"notes: session {A} (agentic, ADR-0038)",
              "sha402": f"meeting: session {O} (agentic, ADR-0038)",
              "sha502": f"meeting: session {X} (agentic, ADR-0038)"}
    trees = {"sha101": ["raw.dat", "1-daniel_0.flac", "2-robin_0.flac"],
             "sha301": ["raw.dat", *ENDS_PIRATE_TRACKS]}
    tips = {f"session/{P}": f"transcribe({P}): track 1-daniel_0 [1/3]"}
    pending = {"campaigns/meeting-minutes": f"{M}__meeting.json"}

    def gitlab(url, headers, cond=None):
        path, _, query = url.partition("?")
        q = urllib.parse.parse_qs(query)
        project = urllib.parse.unquote(re.search(r"/projects/([^/]+)/", path).group(1))
        if path.endswith("/pipelines"):
            return pages[project]
        m = re.search(r"/pipelines/(\d+)/jobs$", path)
        if m:
            return jobs[int(m.group(1))]
        m = re.search(r"/repository/commits/([^/]+)$", path)
        if m:
            return {"title": titles[m.group(1)]}
        if path.endswith("/repository/commits") and "path" in q:
            return [{"committed_date": _iso(now - 65)}]
        if path.endswith("/repository/commits"):
            return [{"title": tips[q["ref_name"][0]]}]
        if path.endswith("/repository/tree") and q["path"][0].startswith("recordings/"):
            return [{"name": n, "type": "blob"} for n in trees[q["ref"][0]]]
        if path.endswith("/repository/tree") and q["path"][0] == "recording-jobs/pending" \
                and project in pending:
            return [{"name": pending[project], "type": "blob"}]
        raise rs.SourceError("HTTP 404: none")      # an empty queue dir

    share = os.path.join(tmp, "share")
    os.makedirs(share)
    env = {"GITLAB_URL": "https://gitlab.manamesh.org", "GL_TOKEN_CAMPAIGNS": "fixture",
           "RECORDING_REPOS": json.dumps(repos), "SHARE_DIR": share,
           "OBSIDIANAI_DB": os.path.join(tmp, "assistant.db"),
           "WHISPER_STATE": os.path.join(tmp, "no-whisper.json"),
           "SCAN_POKE_STATE": os.path.join(tmp, "no-poke.json")}
    kept, real = dict(os.environ), rs._get_json
    os.environ.update(env)
    rs._get_json = gitlab
    try:
        snap = rs.snapshot()
    finally:
        rs._get_json = real
        os.environ.clear()
        os.environ.update(kept)
    assert not snap["degraded"] and snap["pipelines_read"], snap["degraded"]
    # The scenario's premise, checked where it is built (the rule the queues follow below):
    # the session that ended 200 s ago is STILL ON THE WIRE, so the page drawing nothing
    # for it is the page's doing.
    over = [r["session"] for r in snap["sessions"] if r.get("ended") == now - 200]
    assert over == [X], f"the over-age session is not on the wire: {over}"
    path = os.path.join(tmp, "recording-stats.json")
    with open(path, "w") as fh:
        json.dump(snap, fh)
    hs.RECORDING_STATS = path
    degraded: list[str] = []
    relayed = hs.recording_stats(degraded)
    assert relayed is not None and not degraded, degraded
    return relayed


def _queue_db(path, migrations):
    """An empty queue database as its pod builds it: that service's OWN migrations, so a
    column the collector names is the column the service has."""
    import sqlite3
    con = sqlite3.connect(path)
    d = os.path.join(HERE, "..", "..", *migrations)
    for name in sorted(f for f in os.listdir(d) if f.endswith(".sql")):
        with open(os.path.join(d, name)) as fh:
            con.executescript(fh.read())
    return con


def scenario_ends(fx):
    """How the producers behind hoststats END ([[hoststats-finished-work]]): every lane's
    three minutes after its work stops, green or red — and nothing here is a hand-written
    record. Two queue databases are built from obsidianai's and the speech portal's own
    migrations and read by hoststats' own producers, so what the page draws is what they
    emit.

      oai · Guitar practice plan       a voice note answered and read aloud, ended 60 s
                                       ago: three stations ticked, "✓ done"
      oai · Avernus session planning   a reply still being written — a LIVE lane, between
                                       two finished ones, and it must keep that place
      oai · Weekend trip               a reply that failed 45 s ago: red, "reply failed"
      oai · Tax return                 a voice note the worker could not make out: red at
                                       `transcribe`, `reply` and `speak` never lit
      oai · briefing                   the morning report delivered and its reading failed
                                       (`audio: false`): red at `speak`
      oai · Old chat                   answered 200 s ago and still on the wire: its lap
                                       is OVER — nothing
      tts · ephemeral · higgs          a render done 60 s ago: its lane, stations ticked
      tts · audiobook · kokoro         a render that failed 45 s ago: red at `render`
      tts · briefing · higgs           done 200 s ago: nothing

    ...and how a RECORDING ends ([[recording-finished-work]]), from recording-stats' own
    `snapshot()` over a GitLab this harness answers (`_ends_recordings`):

      rec · meetings                   transcribed a minute ago, its notes job failed once
                                       and waits for its retry: a LIVE strip that names
                                       the failure — the session walks on
      whisper · meetings               ...while its track strip holds its lap: both
                                       speakers ticked, "✓ done"
      rec · avernus                    notes published 50 s ago, by a pipeline in the
                                       CONTENT repo: all five stations ticked
      rec · pirates                    the transcription failed 45 s ago: red at
                                       `transcribe`, nothing lit after it
      whisper · pirates                ...red at the second speaker, the third unlit
      rec · one-shots                  the publish ran and failed 40 s ago: red at `publish`
      rec · old-campaign               published 200 s ago, still on the wire: nothing
      whisper's last job               the track pirates failed on — a SESSION's, by
                                       hoststats' own claim, so no `whisper · <file>` lane

    Never together on the estate; they share one page so one check reads every ending.
    Every other source is emptied so the header's count is exact.
    """
    import tempfile
    from datetime import datetime, timezone

    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()

    def at(ago):
        return None if ago is None else datetime.fromtimestamp(now - ago, timezone.utc).isoformat()

    def result(value):
        return None if value is None else json.dumps(value)

    with tempfile.TemporaryDirectory() as tmp:
        # -- obsidianai: (id, conversation, message, type, status, created, picked,
        #    completed — each in seconds ago — vault, result)
        con = _queue_db(os.path.join(tmp, "assistant.db"),
                        ("obsidianai", "src", "db", "migrations"))
        for cid, title, vault, tts in (("c-guitar", "Guitar practice plan", "daily", 1),
                                       ("c-avernus", "Avernus session planning", "avernus", None),
                                       ("c-trip", "Weekend trip", "daily", None),
                                       ("c-tax", "Tax return", "daily", 1),
                                       ("c-old", "Old chat", "daily", None)):
            con.execute("INSERT INTO conversations (id, created_at, updated_at, room_title, "
                        "vault_id, tts) VALUES (?, ?, ?, ?, ?, ?)",
                        (cid, at(900), at(900), title, vault, tts))
        for row in (
                ("g1", "c-guitar", "m1", "transcribe", "done", 200, 199, 170, "daily",
                 {"transcription": "…"}),
                ("g2", "c-guitar", "m1", "ask_claude", "done", 170, 169, 100, "daily",
                 {"response_text": "…"}),
                ("g3", "c-guitar", "m1", "speak_reply", "done", 100, 99, 60, "daily",
                 {"audio_path": "/data/speech-replies/g3.opus", "read": "listening version"}),
                ("a1", "c-avernus", "m2", "ask_claude", "processing", 150, 149, None, "avernus",
                 None),
                ("t1", "c-trip", "m3", "ask_claude", "failed", 140, 139, 45, "daily", None),
                ("x1", "c-tax", "m4", "transcribe", "done", 120, 119, 30, "daily",
                 {"rejected": True}),
                ("b1", "c-brief", None, "briefing_assemble", "done", 110, 109, 50, "briefing",
                 {"status": "ok", "audio": False}),
                ("o1", "c-old", "m5", "ask_claude", "done", 400, 399, 200, "daily",
                 {"response_text": "…"})):
            jid, conv, msg, jtype, status, created, picked, done, vault, res = row
            con.execute("INSERT INTO jobs (id, conversation_id, message_id, type, status, "
                        "created_at, picked_up_at, completed_at, vault_id, payload, result) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?)",
                        (jid, conv, msg, jtype, status, at(created), at(picked), at(done),
                         vault, result(res)))
        # -- the recording jobs obsidianai has closed: recording-stats reads the same queue
        #    (hoststats leaves `recording_%` to it), and a session's end is the stamp here
        #    — and for the meeting still walking, a notes job that FAILED thirty seconds ago
        #    and waits for its retry: a closed job newer than its transcription, on a
        #    session whose job-file is still pending. It must stay ONE walking row.
        for n, (label, kind, status, done) in enumerate((("avernus", "notes", "done", 58),
                                                         ("one-shots", "meeting", "done", 48),
                                                         ("old-campaign", "meeting", "done", 210),
                                                         ("meetings", "meeting", "failed", 30))):
            name = f"recording-jobs/pending/{ENDS_SESSIONS[label]}__{kind}.json"
            con.execute("INSERT INTO jobs (id, conversation_id, type, status, created_at, "
                        "picked_up_at, completed_at, vault_id, payload, result, error) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (f"r{n}", f"c-rec-{label}", f"recording_{kind}", status, at(done + 400),
                         at(done + 390), at(done), label, json.dumps({"job_file": name}),
                         json.dumps({"status": "ok"}) if status == "done" else None,
                         None if status == "done" else "push rejected: main moved"))
        con.commit()
        con.close()

        # -- the speech portal: (id, status, target, engine, created, picked, completed)
        con = _queue_db(os.path.join(tmp, "tts.db"), ("tts", "app", "migrations"))
        for jid, status, target, engine, created, picked, done in (
                ("aaaa1111-e", "done", "ephemeral", "higgs", 200, 199, 60),
                ("bbbb2222-a", "failed", "audiobook", "kokoro", 120, 119, 45),
                ("cccc3333-b", "done", "briefing", "higgs", 500, 499, 200)):
            con.execute("INSERT INTO jobs (id, status, target, payload, created_at, "
                        "picked_up_at, completed_at, engine) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (jid, status, target, json.dumps({"text": "…", "model": engine}),
                         at(created), at(picked), at(done), engine))
        con.commit()
        con.close()

        hs.OBSIDIANAI_DB = os.path.join(tmp, "assistant.db")
        hs.OBSIDIANAI_GATE = os.path.join(tmp, "no-usage-gate.json")
        hs.TTS_DB = os.path.join(tmp, "tts.db")
        hs.TTS_ENGINE_STATE = os.path.join(tmp, "no-engine.json")
        degraded: list[str] = []
        host["obsidianai"] = hs.obsidianai_jobs(degraded, None, {})
        tts = hs.tts_jobs(degraded, now=now)
        assert not degraded, degraded   # two readable queues, nothing in flight on the card
        host["recordings"] = _ends_recordings(hs, tmp, now)
        # whisper's last job is the track the pirates' transcription failed on. hoststats'
        # own claim says whose it was — the session's — and that is why no lane of its own
        # may draw for it: the lap this lane was once built with drew exactly this twice.
        host["whisper"] = {"job": None, "engine": None,
                           "last": {"file": ENDS_PIRATE_TRACKS[1], "started": now - 70,
                                    "finished": now - 45, "ok": False}}
        hs.claim_last(host["whisper"], host["recordings"], now=now)
        assert host["whisper"]["last"].get("claimed_by") == "recordings", host["whisper"]

    # ⭐ The scenario's own premise, checked where it is built: the work that ended 200 s ago
    # is STILL ON THE WIRE. The page must draw nothing for it, and a fixture that had
    # quietly stopped carrying it would let that assertion pass for the wrong reason.
    over = {j["key"] for j in host["obsidianai"]["jobs"] if j.get("ended") == now - 200}
    assert over == {"c-old:m5"}, f"the over-age message is not on the wire: {over}"
    assert [j["id"] for j in tts if j.get("ended") == now - 200] == ["tts/cccc3333"], tts

    host["jobs"] = tts

    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["ci"] = {"gitlab": [{**idle_row("manamesh"), "recent": []},
                             {**idle_row("edgewalk"), "recent": []},
                             forge_row(recent=[])]}
    host["kopia_active"] = []
    for t in host.get("timers") or []:
        t["running"] = False
    _pull_timer(host)
    return fx


def _show_block(unit, state="inactive", sub="dead", result="success", began=None,
                ended=None, load="loaded"):
    """One unit as `systemctl show … --timestamp=unix` prints it: the blocks hoststats'
    own parser reads (msa2's format, 2026-10-06). A stamp systemd never set prints as
    nothing."""
    stamp = lambda v: "" if v is None else f"@{int(v)}"  # noqa: E731
    return (f"Id={unit}\nLoadState={load}\nActiveState={state}\nSubState={sub}\n"
            f"InactiveExitTimestamp={stamp(began)}\nInactiveEnterTimestamp={stamp(ended)}\n"
            f"Result={result}\n")


def _load_timers(hs, now, units):
    """`timers` as hoststats ships it, from systemd's own two outputs: the timer list and
    each unit's record, joined by hoststats' parsers. `units` is (timer stem, service,
    minutes to its next firing or None, the record's keywords) — never a row written here
    by hand, so what the page draws is what the collector emits."""
    listed = json.dumps([{"unit": f"{stem}.timer", "activates": service,
                          "next": None if mins is None else (now + mins * 60) * 1_000_000,
                          "last": (now - 3600) * 1_000_000}
                         for stem, service, mins, _ in units])
    shown = "\n".join(_show_block(service, **rec) for _, service, _, rec in units
                      if rec is not None)
    return hs.parse_timers(listed, hs.parse_unit_runs(shown), now=now)


def _load_quiet(host):
    """Every other source emptied, so the zone's header counts only what `load` builds."""
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["ci"] = {"gitlab": [{**idle_row("manamesh"), "recent": []},
                             {**idle_row("edgewalk"), "recent": []},
                             forge_row(recent=[])]}
    host["jobs"] = []
    host["recordings"] = {"sessions": []}
    host["obsidianai"] = {"jobs": [], "queue": {"claude": 0, "transcribe": 0, "speech": 0}}
    host["whisper"] = {"job": None, "last": None, "engine": None}
    host.pop("kopia_active", None)


def scenario_load(fx):
    """What counts as LOAD, and how a timer's run ENDS ([[expected-load-shows-load]],
    [[timers-kestra-finished-work]]) — the timer rows are hoststats' own, parsed from the
    two outputs systemd gives it (`_load_timers`).

    Declared in the page's map, so they count whatever they take:
      WAN speed baseline    ended 60 s ago, clean, after 66 s: its lap, "✓ done"
      estate cleanup        FAILED 45 s ago after 10 s: red however short, and still
                            announced for its next run in 28 min
      SSD trim              running for 20 s: drawn from its first second
    Named and measured:
      nixcache builder      a summon that built for 21 min and exited 1, 50 s ago: red.
                            Due again in 15 min and NOT announced (`runningOnly`)
    Nobody declared them — the bar decides, a minute:
      pibuilder-fetch       running for 90 s: it shows itself
      silverbullet-spaces   running for 3 s: nothing
      silverbullet-users-hourly   ended 30 s ago after 1 s, due in 20 min: no lap, and
                            NOT announced — the row that sat in expected load all day
      authentik-declarations-hourly   failed 40 s ago after 6 s, due in 25 min: nothing.
                            A quick unit's failure is the spine's to say
      long-rebuild          ended 70 s ago after 5 min, due in 32 min: its lap, and
                            announced — an unknown unit that showed what it costs
      old-rebuild           the same, ended 200 s ago: still on the wire, lap OVER
    Plumbing by the map or by its name's ending, however long it runs:
      omada-stats           ended 10 s ago after 90 s, due in 5 min: nowhere
      meshcanary-reporter   running for two minutes: nowhere
    What systemd could not vouch for:
      agenda-stats          its last start was skipped by its own gate: no run at all
      ghost                 a timer naming a unit systemd does not know — which answers
                            Result=success for it. Due in 10 min: nothing, nowhere
    The backups, one row:
      backup: forge, gitlab forge ended clean 100 s ago, gitlab FAILED 40 s ago, nothing
                            running: one red lap naming gitlab, forge's station ticked and
                            gitlab's crossed. nextcloud ended 250 s ago — on the wire,
                            outside the three minutes, not named.
                            The nightly window opens in 40 min: one line in the queue
    Kestra's flows are not here: they are contract lanes with a scenario of their own
    (`kestra`), and their schedule is on the feed no more.
    """
    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()
    ran = lambda ago, took, **kw: {"began": now - ago - took, "ended": now - ago, **kw}  # noqa: E731
    going = lambda secs: {"state": "activating", "sub": "start", "began": now - secs,  # noqa: E731
                          "ended": now - 86400}
    failed = {"state": "failed", "sub": "failed", "result": "exit-code"}
    host["timers"] = _load_timers(hs, now, [
        ("speedtest", "speedtest.service", None, ran(60, 66)),
        ("estate-gc", "estate-gc.service", 28, ran(45, 10, **failed)),
        ("fstrim", "fstrim.service", None, going(20)),
        ("nixcache-renovate-summon", "nixcache-summon.service", 15, ran(50, 1260, **failed)),
        ("pibuilder-fetch", "pibuilder-fetch.service", None, going(90)),
        ("silverbullet-spaces", "silverbullet-spaces.service", None, going(3)),
        ("silverbullet-users-hourly", "silverbullet-users-hourly.service", 20, ran(30, 1)),
        ("authentik-declarations-hourly", "authentik-declarations-hourly.service", 25,
         ran(40, 6, **failed)),
        ("long-rebuild", "long-rebuild.service", 32, ran(70, 300)),
        ("old-rebuild", "old-rebuild.service", None, ran(200, 300)),
        ("omada-stats", "omada-stats.service", 5, ran(10, 90)),
        ("meshcanary-reporter", "meshcanary-reporter.service", None, going(120)),
        ("agenda-stats", "agenda-stats.service", 4,
         {"result": "exec-condition", "began": now - 3, "ended": now - 3}),
        ("ghost", "ghost.service", 10, {"load": "not-found"}),
        ("kopia-backup-forge", "kopia-backup-forge.service", 40, ran(100, 210)),
        ("kopia-backup-gitlab", "kopia-backup-gitlab.service", 55, ran(40, 47, **failed)),
        ("kopia-backup-nextcloud", "kopia-backup-nextcloud.service", 42, ran(250, 40)),
    ])
    rows = {t["unit"]: t for t in host["timers"]}
    # ⭐ The scenario's own premises, checked where it is built — each is a row the page
    # must draw NOTHING for, and a fixture that had quietly stopped carrying the fact
    # would let that assertion pass for the wrong reason.
    assert rows["old-rebuild.timer"].get("ended") == now - 200, rows["old-rebuild.timer"]
    assert rows["kopia-backup-nextcloud.timer"].get("ended") == now - 250
    assert rows["silverbullet-users-hourly.timer"].get("took_s") == 1
    assert rows["omada-stats.timer"].get("took_s") == 90
    assert "ended" not in rows["agenda-stats.timer"] and "took_s" not in rows["ghost.timer"]
    _load_quiet(host)
    return fx


def scenario_loadrun(fx):
    """`load`'s other half: while a backup RUNS, the row is that run — gitlab failed 40 s ago,
    but forge is still snapshotting, so one row per key, live, holds no lap: forge's station
    walking and gitlab's crossed beside it ([[kopia-backup-progress]]), `backup: forge, gitlab`
    in the order they began."""
    fx = scenario_load(fx)
    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()
    host["timers"] = _load_timers(hs, now, [
        ("kopia-backup-forge", "kopia-backup-forge.service", None,
         {"state": "activating", "sub": "start", "began": now - 100, "ended": now - 86400}),
        ("kopia-backup-gitlab", "kopia-backup-gitlab.service", None,
         {"state": "failed", "sub": "failed", "result": "exit-code",
          "began": now - 87, "ended": now - 40}),
    ])
    return fx


def _backup_words(hs, host, now, msa2, nas=None, forgebee=None, logs=None):
    """What each backup job says about its run ([[kopia-backup-progress]]), read by hoststats' own
    `backup_progress` onto the timer rows `_load_timers` built. The files are kopia-snapshot's
    (estate-lib's kopia-snapshot.sh), in the shape its header gives and the gate's `kopia-progress`
    check holds to hoststats' reader: `msa2`, `nas` and `forgebee` map a job to its state, `logs` a
    (box, job) to the progress lines in its log. forgebee's are read from a folder here, through
    hoststats' local reader in place of its door's — a preview reaches no box; the door's own
    answers are its suite's (forgebee's gate) and hoststats' against a stand-in. hoststats' own
    `degraded` joins the feed's."""
    with tempfile.TemporaryDirectory() as d:
        dirs = {"msa2": os.path.join(d, "run"), "nas": os.path.join(d, "tank"),
                "forgebee": os.path.join(d, "forgebee")}
        for box, states in (("msa2", msa2), ("nas", nas or {}), ("forgebee", forgebee or {})):
            os.makedirs(dirs[box])
            for job, state in states.items():
                with open(os.path.join(dirs[box], f"{job}.json"), "w") as fh:
                    json.dump({"schema": "kopia-progress/v1", "job": job, "host": box, **state}, fh)
        for (box, job), lines in (logs or {}).items():
            with open(os.path.join(dirs[box], f"{job}.log"), "w") as fh:
                fh.write("Snapshotting root@x:/y ...\n" + "".join("\r" + ln for ln in lines))
        hs.KOPIA_PROGRESS, hs.NAS_KOPIA_PROGRESS = dirs["msa2"], dirs["nas"]
        hs.FORGEBEE_KOPIA_PROGRESS, hs._read_forgebee = dirs["forgebee"], hs._read_local
        degraded = []
        hs.backup_progress(host["timers"], degraded, now=now)
    host["degraded"] = [*(host.get("degraded") or []), *degraded]
    return {t["unit"]: t for t in host["timers"]}


def _kopia_line(hashed, cached):
    """kopia 0.23.1's progress line, as its CLI prints it (cli/cli_progress.go)."""
    return (f" / 2 hashing, {hashed} hashed (1.2 GB), {cached} cached (912.3 GB), "
            f"uploaded 15.3 MB, estimated 1.8 TB (51.2%) 1m53s left")


def scenario_backupfill(fx):
    """How far a backup is, on its one row ([[kopia-backup-progress]]; Daniel, 2026-12-02: "3. a"):
    the timer rows are hoststats' own, and so is each job's word on them (`_backup_words`).

      gitlab      ended clean 60 s ago after 80 s: a ticked station, first — it began first
      nextcloud   running 130 s; msa2 has handed over to nas, and nas's snapshot of
                  /tank/nextcloud, the job's 2nd source of 2, has gone through 140,212 of the
                  326,730 files and links its snapshot before held: its station fills to 43 %,
                  and as the first running backup it writes the note
      forge       running 20 s, handed over to forgebee, which has said nothing of this run yet:
                  nothing to measure, so it orbits

    One live row, the three stations in the order they began, parallel."""
    fx = scenario_load(fx)
    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()
    host["timers"] = _load_timers(hs, now, [
        ("kopia-backup-gitlab", "kopia-backup-gitlab.service", None,
         {"began": now - 140, "ended": now - 60}),
        ("kopia-backup-nextcloud", "kopia-backup-nextcloud.service", None,
         {"state": "activating", "sub": "start", "began": now - 130, "ended": now - 86400}),
        ("kopia-backup-forge", "kopia-backup-forge.service", None,
         {"state": "activating", "sub": "start", "began": now - 20, "ended": now - 86400}),
    ])
    rows = _backup_words(
        hs, host, now,
        msa2={"nextcloud": {"at": now - 126, "step": "away", "box": "nas"},
              "forge": {"at": now - 19, "step": "away", "box": "forgebee"},
              "gitlab": {"at": now - 61, "step": "start"}},
        nas={"nextcloud": {"at": now - 125, "step": "snapshot", "path": "/tank/nextcloud",
                           "part": 2, "parts": 2, "before": 326730}},
        logs={("nas", "nextcloud"): [_kopia_line(0, 52011), _kopia_line(3, 140209)]})
    # ⭐ The scenario's own premises, checked where it is built (the `load` rule).
    assert rows["kopia-backup-nextcloud.timer"]["backup"]["p"] == round(140212 / 326730, 4), rows
    assert rows["kopia-backup-forge.timer"]["backup"] == {"step": "away", "host": "forgebee"}, rows
    assert "backup" not in rows["kopia-backup-gitlab.timer"], rows["kopia-backup-gitlab.timer"]
    return fx


def scenario_backupstep(fx):
    """A backup between snapshots says its step: matrix's job is stopping its service — its
    station orbits, nothing to measure, and the note says what it does."""
    fx = scenario_load(fx)
    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()
    host["timers"] = _load_timers(hs, now, [
        ("kopia-backup-matrix", "kopia-backup-matrix.service", None,
         {"state": "activating", "sub": "start", "began": now - 5, "ended": now - 86400}),
    ])
    rows = _backup_words(hs, host, now, msa2={"matrix": {"at": now - 3, "step": "stop"}})
    assert rows["kopia-backup-matrix.timer"]["backup"] == {"step": "stop"}, rows
    return fx


def scenario_backupunread(fx):
    """A snapshot whose progress cannot be read is said to be so, never measured: craig's has run
    90 s and left no line hoststats knows — kopia in other words, which the gate's
    `kopia-progress` check exists to catch first. Its station orbits, the note says `progress
    unread`, and the attention pane's feeds row names it."""
    fx = scenario_load(fx)
    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()
    host["timers"] = _load_timers(hs, now, [
        ("kopia-backup-craig", "kopia-backup-craig.service", None,
         {"state": "activating", "sub": "start", "began": now - 95, "ended": now - 86400}),
    ])
    rows = _backup_words(
        hs, host, now,
        msa2={"craig": {"at": now - 90, "step": "snapshot", "path": "/var/lib/craig",
                        "part": 1, "parts": 1, "before": 120}},
        logs={("msa2", "craig"): [" | 1 hashing, 2 hashed, 3 cached, uploaded 4 B"]})
    assert rows["kopia-backup-craig.timer"]["backup"]["unread"] == \
        "kopia's progress line not understood", rows
    return fx


def _kestra_collector():
    """kestra-stats itself, loaded from its own file (the `_statuspage_collector` rule):
    the lanes `kestra` draws are what ITS `snapshot()` writes for the two search answers
    this harness gives it, relayed by hoststats' own relay — never a record written here."""
    path = os.path.join(HERE, "..", "..", "..", "hosts", "msa2", "kestra-stats",
                        "kestra_stats.py")
    spec = importlib.util.spec_from_file_location("kestra_stats", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _kestra_run(rid, flow, state, began, took=None, parent=None):
    """One execution as Kestra's executions/search returns it (1.3.37, the keys read on
    msa2 on 2026-10-06): `began` is its start as an epoch, `took` its length — None while
    it is in flight. A run another flow started names that run in its trigger."""
    from datetime import datetime, timezone
    stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")  # noqa: E731
    state_doc = {"current": state, "startDate": stamp(began),
                 "histories": [{"state": "CREATED", "date": stamp(began)}]}
    if took is not None:
        state_doc.update({"endDate": stamp(began + took), "duration": f"PT{took}S"})
    run = {"id": rid, "namespace": "manamesh", "flowId": flow, "flowRevision": 1,
           "state": state_doc, "originalId": rid, "deleted": False, "taskRunList": [],
           "labels": [{"key": "system.correlationId", "value": parent or rid}]}
    run["trigger"] = ({"id": "one", "type": "io.kestra.plugin.core.flow.Subflow",
                       "variables": {"executionId": parent, "taskId": "one"}} if parent else
                      {"id": "tick", "type": "io.kestra.plugin.core.trigger.Schedule",
                       "variables": {"date": stamp(began)}})
    return run


def scenario_kestra(fx):
    """Kestra's flows as lanes, and how a run ENDS ([[timers-kestra-finished-work]]) — and
    nothing here is a hand-written record: two search answers in Kestra's own shape go
    through kestra-stats' own `snapshot()` and hoststats' own relay.

    In flight:
      kestra · edgewalk-artifacts   running for 12 min: a live lane, one station, orbiting
        edgewalk-archive-one        its child, running for 5 min: NOTHING — it rides the
                                    parent's lane
      taskmesh-sync                 running for 20 s: nothing — under the bar, a minute
      kestra · media-rescan         running for 130 s, started by a doorbell that ended in
                                    0.4 s: it draws as itself
    Ended:
      kestra · wall-probe           passed 60 s ago after 75 s: its lap, "✓ done"
      kestra · exec-heartbeat       FAILED 45 s ago after 71 s: red, "run failed"
        matrix-notify               the message its `errors:` sent, 0.5 s: nothing
      kestra · calendar-agenda      ended with WARNINGS 50 s ago after 90 s: green, and
                                    it says so
      gmail-sort                    KILLED 40 s ago after ten minutes: no verdict, nothing
      games-reaper                  CANCELLED 30 s ago (an overlap turned away): nothing
      taskmesh-smoke                passed 20 s ago after 35 s: nothing — under the bar
      old-flow                      passed 200 s ago after 5 min: still on the wire, its
                                    lap is OVER
    Nothing of Kestra's is announced in expected load. Every other source is emptied so
    the header's count is exact.
    """
    import tempfile

    ks = _kestra_collector()
    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()
    going = lambda rid, flow, secs, **kw: _kestra_run(rid, flow, "RUNNING", now - secs, **kw)  # noqa: E731
    gone = lambda rid, flow, state, ago, took, **kw: _kestra_run(  # noqa: E731
        rid, flow, state, now - ago - took, took, **kw)
    in_flight = [going("ARCHIVE", "edgewalk-artifacts", 720),
                 going("ARCHIVE-1", "edgewalk-archive-one", 300, parent="ARCHIVE"),
                 going("SYNC", "taskmesh-sync", 20),
                 going("RESCAN", "media-rescan", 130, parent="BELL")]
    # Newest end first, as the collector asks for them.
    finished = [gone("SMOKE", "taskmesh-smoke", "SUCCESS", 20, 35),
                gone("REAPER", "games-reaper", "CANCELLED", 30, 0.1),
                gone("SORT", "gmail-sort", "KILLED", 40, 600),
                gone("HEART", "exec-heartbeat", "FAILED", 45, 71),
                gone("NOTIFY", "matrix-notify", "SUCCESS", 45.2, 0.5, parent="HEART"),
                gone("AGENDA", "calendar-agenda", "WARNING", 50, 90),
                gone("PROBE", "wall-probe", "SUCCESS", 60, 75),
                gone("BELL", "media-rescan-hook", "SUCCESS", 129.6, 0.4),
                gone("OLD", "old-flow", "SUCCESS", 200, 300)]

    def answer(base, resolve, user, password, states, size, sort):
        return (in_flight, len(in_flight)) if states == ks.IN_FLIGHT else (finished, 89081)

    ks.search = answer
    env = {"KESTRA_URL": "https://kestra.invalid", "KESTRA_RESOLVE": "kestra.invalid:443:192.0.2.1",
           "KESTRA_USER": "nobody", "KESTRA_PASSWORD": "none"}
    kept = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        snap = ks.snapshot(now)
    finally:
        for k, v in kept.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    assert not snap["degraded"], snap["degraded"]
    # ⭐ The scenario's own premise, checked where it is built: the run that ended 200 s
    # ago is STILL ON THE WIRE. The page must draw nothing for it, and a fixture that had
    # quietly stopped carrying it would let that assertion pass for the wrong reason.
    assert [j["id"] for j in snap["jobs"] if j.get("ended") == now - 200] == ["kestra/OLD"], snap

    _load_quiet(host)
    host["timers"] = []
    with tempfile.TemporaryDirectory() as tmp:
        hs.KESTRA_STATS = os.path.join(tmp, "latest.json")
        ks.emit(snap, hs.KESTRA_STATS)
        degraded: list[str] = []
        host["jobs"] = hs.kestra_jobs(degraded)
        assert not degraded, degraded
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


# ── the reel: the one fixture that MOVES ─────────────────────────────────────
#
# ⭐ Every other scenario is a still life, and a still life cannot show motion:
# a static payload animates exactly ONCE, on load, and the page is frozen for as
# long as anyone looks at it. So none of the transition work — a lane leaving, a
# station completing, a pane folding, a number rolling — is judgeable against the
# scenarios above, and neither is any assertion about it. The reel walks the
# estate through a whole lap instead.
#
# The beat is the WALL CLOCK, not a poll counter: routes poll at 5 s / 30 s / 60 s,
# so per-route counters desync immediately and the spine would be telling a
# different part of the story than the press band.
REEL_BEAT_S = 5              # the host poll's own cadence — one beat per poll
_REEL_T0 = time.time()


def _reel_beat() -> int:
    return int((time.time() - _REEL_T0) / REEL_BEAT_S)


REEL_IDLE = 6                # beats with NO press: the band folds away and back


def _reel_host(host, beat):
    """One beat of the estate's day, stamped onto a real /api/host capture."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    # ⭐ Re-stamped EVERY beat, not once at start-up like freshen(). Staleness is
    # payload-driven, so a reel that keeps serving a fixed collected_at greys the
    # whole panel within ~15 s and everything after that is a screenshot of the
    # stale state, not of the motion.
    host["collected_at"] = stamp
    host["heavy_at"] = stamp

    # A part 3 walks its stations, one a beat. The quiet tail of the lap is the same part
    # ended and long past its three minutes: a finished run is not a running one, so the
    # whole band has to go away — which is the fold this exists to exercise.
    stations = [row[0] for row in PART3_TOOK]
    i = beat % (len(stations) + REEL_IDLE)
    host["press"] = (_part3_done(3600) if i >= len(stations)
                     else _part3_scene({"host": {}}, stations[i], here_s=REEL_BEAT_S,
                                       doing="working")["host"]["press"])

    # ── the forge gate, landing its jobs one by one, then deploying, then quiet ──
    #
    # ⭐ A MONOTONIC ELAPSED. The first cut of this jittered each stage's elapsed
    # (`(beat % 4) * 3 + 1`), which is not slow test data — it is test data that
    # cannot be smooth. The renderer derives a node's fill from elapsed/median, so a
    # job that exists for a single poll at a random elapsed appears at a random
    # fraction and is `done` before the next sample: 95%, then 14%, then 57%. That
    # reads as exactly the popping this branch exists to remove, and chasing it in
    # the RENDERER would mean tuning the page to hide a lying fixture.
    #
    # The real gate is ~40 s since 2026-08-27 — ten jobs in one parallel stage, then
    # deploy — eight 5 s beats. One job lands per beat, the wave's elapsed grows from
    # the pipeline's own start, and `since` walks with the run.
    GATE_BEATS = 1
    span = GATE_STEPS * GATE_BEATS + 1        # the jobs, deploy running, deploy done
    for row in (host.get("ci") or {}).get("gitlab") or []:
        if row.get("project") != "forge":
            continue
        t = beat % (span + 3)                      # + a short quiet tail
        if t >= span:
            row["running"] = []
        else:
            k, within = divmod(t, GATE_BEATS)
            row["running"] = [
                {"iid": 1524, "id": 1608, "ref": "refs/merge-requests/380/head",
                 "sha": "c" * 40, "source": "merge_request_event",
                 "status": "running", "url": "https://forge/x",
                 "since": _now() - t * REEL_BEAT_S - 20,
                 "stages": gate_stages(done=k, elapsed_s=t * REEL_BEAT_S + 1)}]
        row["mrs"] = {"open": 1 + (beat % 3)}

    # ── lanes arriving and leaving: one to three sessions, cycling ──
    acts = lambda on: [                                       # noqa: E731
        {"name": "cook", "st": "done"}, {"name": "ingest", "st": "done"},
        {"name": "transcribe", "st": "on", "since": _now() - 60 * on,
         "k": on, "n": 9, "url": "https://g/x"},
        {"name": "notes", "st": "wait"}, {"name": "publish", "st": "wait"}]
    host["recordings"] = {"sessions": [
        {"session": f"2026-08-23_reel{n}", "channel": ["Avernus Voice", "Trace", "sound"][n],
         "repo": "meetings", "acts": acts(2 + n + (beat % 5))}
        for n in range(1 + (beat // 3) % 3)]}

    # ── vitals that actually move, so the rings glide and the numerals roll ──
    host["cpu_pct"] = round(4 + 38 * (0.5 + 0.5 * math.sin(beat / 3.1)), 1)
    host["temp_c"] = round(48 + 22 * (0.5 + 0.5 * math.sin(beat / 5.7)), 1)
    mem = host.get("mem")
    if isinstance(mem, dict) and mem.get("total_kb"):
        pct = 18 + 26 * (0.5 + 0.5 * math.sin(beat / 4.3))
        mem["used_pct"] = round(pct, 1)
        mem["available_kb"] = int(mem["total_kb"] * (1 - pct / 100))
    _pull_timer(host)
    return host


def _reel_estate(estate, beat):
    """The spine, on the estate's own 60 s clock: a check falls, then recovers.

    Coarse on purpose — /api/estate is polled once a minute and the server cannot
    change that, so this is the wave's cadence whether we like it or not. The
    fine-grained spine behaviour is judged in the sketch, not here.
    """
    rows = estate if isinstance(estate, list) else (estate or {}).get("checks") or []
    if not isinstance(rows, list) or not rows:
        return estate
    # A rotating pair, so the group label reddens and clears rather than one tooth
    # blinking in the same place forever.
    if (beat // 12) % 2 == 0:
        for off in (0, 1):
            row = rows[(beat // 12 * 7 + off) % len(rows)]
            if isinstance(row, dict):
                row["ok"] = False
    return estate


def _reel_omada(omada, beat):
    """The line, breathing — and re-stamped, which is the load-bearing half.

    freshen() stamps once at start-up, so a route the reel does not own reads as
    minutes old within minutes and the band greys the whole internet set. Every
    route the reel serves has to keep its own clock.
    """
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    omada["collected_at"] = stamp
    omada["inventory_at"] = stamp
    clients = omada.get("clients")
    if isinstance(clients, dict):
        clients["activity_bps_sum"] = int(
            60e6 + 380e6 * (0.5 + 0.5 * math.sin(beat / 6.7)))
    wan = omada.get("wan")
    if isinstance(wan, dict):
        for k, base in (("rx_bps", 90e6), ("tx_bps", 12e6)):
            if wan.get(k) is not None:
                wan[k] = int(base * (0.15 + 0.85 * (0.5 + 0.5 * math.sin(beat / 4.9))))
    return omada


def scenario_reel(fx):
    """A LAP of the estate, five seconds per beat — the only scenario that moves.

    A part 3 of the press walks its stations, the forge gate fills and empties, lanes
    arrive and leave, the vitals breathe, and once a lap the press band folds away
    entirely. Everything a transition can be judged against.
    """
    fx["_reel"] = {"host": _reel_host, "omada": _reel_omada,
                   "estate": _reel_estate}
    return fx


def scenario_whisperjob(fx):
    """[[whisper-progress-any-caller]]: a transcription NOBODY claims — no recording
    session owns the filename, no voice message is open — draws its own one-station
    lane from whisper's job alone, and a claimed one draws nowhere twice."""
    host = fx["host"]
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["recordings"] = {"sessions": []}
    host["obsidianai"] = {"jobs": [], "queue": {"claude": 0, "transcribe": 0}}
    host["whisper"] = {"job": {"file": "interview-2026-08-26.flac", "size_b": 40_000_000,
                               "started": _now() - 140, "queued_s": 0.0,
                               "duration_s": 1260.0, "processed_s": 410.5, "segments": 61,
                               "language": "de", "claimed_by": None},
                       "last": None}
    _pull_timer(host)
    return fx


WHISPER_LAST_FILE = "interview-2026-10-06.flac"


def _whisper_last(fx, looked):
    """whisper's LAST job with nothing else in flight ([[recording-finished-work]]): a
    hand-run file that ended 40 s ago after 55 s of work. Whose it was is hoststats' own
    answer (`claim_last`), given a recordings relay collected `looked` seconds after the
    job began — or, with `looked` None, no answer at all: the feed as it was before the
    collector stamped one."""
    hs = _hoststats_collector()
    host = fx["host"]
    now = _now()
    host["deploy"] = {"applied": "a" * 40, "staged": None, "staged_since": None,
                      "quarantined": None}
    host["obsidianai"] = {"jobs": [], "queue": {"claude": 0, "transcribe": 0}}
    host["recordings"] = {"sessions": [], "pipelines_read": True,
                          "collected_at": _iso(now - 95 + (looked or 0))}
    host["whisper"] = {"job": None, "engine": None,
                       "last": {"file": WHISPER_LAST_FILE, "size_b": 40_000_000,
                                "started": now - 95, "finished": now - 40, "ok": True,
                                "duration_s": 1260.0, "processed_s": 1260.0}}
    if looked is not None:
        hs.OBSIDIANAI_DB = "/nonexistent/assistant.db"
        hs.claim_last(host["whisper"], host["recordings"], now=now)
    _pull_timer(host)
    return fx


def scenario_whisperlast(fx):
    """Nobody's: the collector looked after the job began and no session holds the file.
    Its lane holds its lap — one station ticked, "✓ done"."""
    fx = _whisper_last(fx, looked=60)
    assert fx["host"]["whisper"]["last"].get("claimed_by", "absent") is None
    assert "unread" not in fx["host"]["whisper"]["last"]
    return fx


def scenario_whisperlastunread(fx):
    """Unread: the only recordings snapshot is older than the job, so the collector cannot
    say no session owned it. Nothing draws."""
    fx = _whisper_last(fx, looked=-30)
    assert fx["host"]["whisper"]["last"].get("unread") is True
    return fx


def scenario_whisperlastbare(fx):
    """A feed from before the collector stamped the last job: no `claimed_by` key at all.
    Nothing draws — a lap drawn on the key's ABSENCE would lap every voice note twice."""
    fx = _whisper_last(fx, looked=None)
    assert "claimed_by" not in fx["host"]["whisper"]["last"]
    return fx


# -- the agenda page: agenda-stats/v2, built whole ------------------------------------
#
# Built rather than captured, unlike the home screen's scenarios: every row's label on
# this page depends on TODAY, so a captured feed asserts something different each day.
# The dates below are offsets from the Berlin day the page itself reckons in. (A run that
# straddles Berlin midnight reads one row a day off — once a day, for the seconds the
# render takes.)

BERLIN = ZoneInfo("Europe/Berlin")


def _agenda_task(tid, title, due=None, at=None, priority=1, recurring=False):
    """One row in the shape hosts/msa2/agenda-stats ships (`_task_row`)."""
    return {"id": tid, "title": title, "due": due, "due_at": at,
            "priority": priority, "recurring": recurring}


def _agenda_feed(fx):
    """The v2 feed: a due list longer than its twelve rows, and three projects — one with
    every kind of date, one the feed capped, one empty."""
    today = datetime.now(BERLIN).date()
    day = lambda n: (today + timedelta(days=n)).isoformat()                    # noqa: E731

    def timed(tid, title, days, hour, minute):
        """A task timed in Berlin, shipped the way Todoist ships it: a UTC string."""
        at = datetime.combine(today + timedelta(days=days), datetime.min.time(),
                              tzinfo=BERLIN) + timedelta(hours=hour, minutes=minute)
        utc = at.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        return _agenda_task(tid, title, utc, at=int(at.timestamp()))

    old = _agenda_task("o1", "Teppiche aus dem Keller holen", day(-400))
    urgent = _agenda_task("o2", "Mahnung beantworten", day(-3), priority=4)
    now = _agenda_task("t1", "Restmüll runterbringen", day(0))
    fill = [_agenda_task(f"f{i:02d}", f"Überfällige Kleinigkeit {i}", day(-20 + i))
            for i in range(1, 13)]
    # In the order the collector ships — by Todoist's string. Two rows sit where a page
    # reckoning in Berlin days must MOVE or RELABEL them: `l0` is timed, so it leads its
    # day although its string sorts after the dateless `l1`; `l2` is 00:30 Berlin, whose
    # UTC string still carries the day before.
    inbox = [
        old, urgent, now,
        _agenda_task("m1", "Paket abholen", day(1)),
        _agenda_task("l1", "Zahnarzt anrufen", day(2)),
        timed("l0", "Handwerker kommt", 2, 12, 0),
        timed("l2", "Wecker: Zug nach Hamburg", 3, 0, 30),
        _agenda_task("l3", "Geschenk besorgen", day(3)),
        _agenda_task("r1", "Pflanzen gießen", day(5), recurring=True),
        _agenda_task("l4", "Steuerunterlagen", day(7)),
        _agenda_task("y1", "TÜV", day(400)),
        _agenda_task("u1", "Irgendwann: Keller aufräumen"),
        _agenda_task("u2", "Irgendwann: Fotos sortieren"),
    ]
    security = [_agenda_task("s1", "YubiKey-Inventur", day(4)),
                _agenda_task("s2", "Passwörter rotieren", day(6)),
                _agenda_task("s3", "Backup-Restore proben", day(8)),
                _agenda_task("bad1", "Ein Close, den Todoist ablehnt", day(9))]
    return {
        "schema": "agenda-stats/v2",
        "collected_at": _iso(_now() - 40),
        "window": (fx.get("agenda") or {}).get("window", {}),
        "events": (fx.get("agenda") or {}).get("events", []),
        "tasks": [old, urgent, *fill, now, _agenda_task("f13", "Heute fällig", day(0))],
        "projects": [
            {"id": "pInbox", "name": "Inbox", "open": len(inbox), "tasks": inbox},
            {"id": "pWork", "name": "Arbeit", "open": 0, "tasks": []},
            # 9 open, 4 shipped: what the collector's cap looks like from the page.
            {"id": "pSec", "name": "manamesh-security", "open": 9, "tasks": security},
        ],
        "degraded": [],
    }


def scenario_agenda(fx):
    """The agenda page's project lists — and a feed that moves on, poll by poll.

    /api/agenda answers a SEQUENCE here, because the two things worth proving only exist
    across polls: a struck row is let go after two newer snapshots (and not after one, and
    not after the same one fetched again), and a project that empties takes its button
    and its list with it. The opening fetch and the page's three looks after it
    ([[agenda-fresh-on-open]]) find one snapshot, which never moves for them; the walk's
    poll 2 finds it again; 3 is newer and still shows the recurring task on its old date;
    4 has it on its next date; 5 has the second project empty.
    """
    a = _agenda_feed(fx)
    b = copy.deepcopy(a)
    b["collected_at"] = _iso(_now() - 30)
    c = copy.deepcopy(b)
    c["collected_at"] = _iso(_now() - 20)
    again = next(t for t in c["projects"][0]["tasks"] if t["id"] == "r1")
    again["due"] = (datetime.now(BERLIN).date() + timedelta(days=12)).isoformat()
    d = copy.deepcopy(c)
    d["collected_at"] = _iso(_now() - 10)
    d["projects"][2].update(open=0, tasks=[])
    fx["agenda"] = a
    fx["_agenda_seq"] = [a, a, a, a, a, b, c, d]
    return fx


def scenario_agendafollow(fx):
    """The fetch that opens the agenda is answered before the run it wakes on msa2 — with the
    snapshot from the last time anyone looked, two hours old — and the page looks again 2, 4
    and 8 s later ([[agenda-fresh-on-open]]). Here the run lands between the first look and the
    second: the page shows it, and looks no more."""
    fresh = _agenda_feed(fx)
    old = copy.deepcopy(fresh)
    old["collected_at"] = _iso(_now() - 2 * 3600)
    fx["agenda"] = fresh
    fx["_agenda_seq"] = [old, old, fresh]
    return fx


def scenario_agendaunread(fx):
    """The project lists could not be read — the due list ships, and the page says which
    half is down instead of drawing "no projects"."""
    feed = _agenda_feed(fx)
    feed["projects"] = None
    feed["degraded"] = ["todoist-projects: HTTP 502: "]
    fx["agenda"] = feed
    return fx


def scenario_agendav1(fx):
    """The feed an agenda-stats/v1 collector wrote — no `projects` key at all. What the
    page reads from the old file in the minutes between a landing and its first run."""
    feed = _agenda_feed(fx)
    del feed["projects"]
    feed["schema"] = "agenda-stats/v1"
    fx["agenda"] = feed
    return fx


# ── the rebuilt press's menu ([[pi-consolidation]] #35) ────────────────────────────────────────
# The menu draws the press's own entry on the host feed, `press`, and judges none of it. So a
# scenario here writes no entry by hand: it leaves a state folder as part 1 leaves one — a
# status, and the press's lock held or free — and has the PRESS'S OWN program compose the entry
# from it (hosts/msa2/press/feed.py; by path, on first use and never at import, because
# `check.py --static` runs in a sandbox that holds app/hub alone). A menu fixture therefore
# cannot drift from what the press writes: a field the press renames breaks the page's checks.
PRESS_FEED_PY = os.path.join(HERE, "..", "..", "..", "hosts", "msa2", "press", "feed.py")
# The press's stations, and the one way a walk moves (hosts/msa2/press/walk.py): every walk a
# scenario draws is made and moved by it, so a fixture cannot draw a station no part has, or
# a state no run could reach.
PRESS_WALK_PY = os.path.join(HERE, "..", "..", "..", "hosts", "msa2", "press", "walk.py")
_press_feed = None
_press_walk = None

# The boxes a scenario's walk is made for: six, in the press's order, as the roster has them
# (hosts/msa2/press/roster.nix), the third the press's own. A SAMPLE — the page keeps no list
# of boxes and draws whichever a walk names. What a reboot takes away is in the stills' words
# (2026-11-15), which part 3 gives since #59 ([[press-boxes-after-msa2]]); wallbee carries the
# wall's kiosk and the watch-tower, so its station takes the wall's own screen and the spine's
# read (walk.py, `wall` and `watch`).
PRESS_BOXES = [{"name": "nas"}, {"name": "kopia"}, {"name": "msa2", "own_store": True},
               {"name": "nixci", "away": "ci away"},
               {"name": "wallbee", "away": "this wall, gatus", "wall": True, "watch": True},
               {"name": "forgebee", "away": "the forge"}]


def _press_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(mod)
    return mod


def press_feed_module():
    global _press_feed
    if _press_feed is None:
        _press_feed = _press_module(PRESS_FEED_PY, "press_feed")
    return _press_feed


def press_walk_module():
    global _press_walk
    if _press_walk is None:
        _press_walk = _press_module(PRESS_WALK_PY, "press_walk")
    return _press_walk


def _press_run(ago_s, outcome, took_s=26, why=(), moves=None, held=None, by_hand=None):
    """A run as part 1's status names it, started `ago_s` seconds ago. `moves` and `held` are
    the two counts a run carries once it has decided what moves — inputs and pins together,
    and the pins a rule held; left out, the run is one from before runs counted them.
    `by_hand` is the reason of a hand that held the run's whole update back, as the press's
    roster says it (hosts/msa2/press/roster.nix, `holds.update`)."""
    started = _now() - ago_s
    run = {"id": time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(started)), "started": _iso(started),
           "ended": None if outcome == "running" else _iso(started + took_s),
           "outcome": outcome, "why": list(why)}
    run.update({key: count for key, count in (("moves", moves), ("held", held)) if count is not None})
    if by_hand is not None:
        run["by_hand"] = by_hand
    return run


def press_entry(newest, finished=None, prepared=None, running=False, walk=None,
                live_days=2, live_run=None, stands=None, later=None, through="gates"):
    """The press's entry for a state folder like this one — composed by the press's own feed.py,
    with the press's lock held here when a part is to be running, by the part that runs: a
    later part whose status says it is running holds it with its own line, as stage.py does,
    else part 1. `newest` None is a state folder with no status in it, which the entry says as
    unread. The prepared update's record is kept in the folder as part 1 keeps it, so part 2's
    answer is what msa2's would be; `through` is the roster's word on how far part 2 walks,
    as the module hands it to the press's programs — `gates`, as msa2's roster says it between
    the part's real runs, or `stage`, where the wall starts the part.

    `walk` is the newest run's stations, as walk.py made and moved them. Where the press stands
    is `stands`, the body of stands.json: left out, it is what msa2 has today — the estate last
    went live `live_days` ago, by the update `live_run`, which is None for the one time the old
    press's last run gave it; False is a state folder with no such file at all.

    `later` is a status per later part, {2: …, 3: …}, each as that part will write its own
    once it is built (`_later`): left out, no later part has ever run."""
    feed = press_feed_module()
    if finished is None and newest is not None and newest["outcome"] != "running":
        finished = newest
    if stands is None:
        stands = {"live": {"at": _iso(_now() - int(live_days * 86400)), "run": live_run,
                           "by": None if live_run else "the old press"}}
    with tempfile.TemporaryDirectory() as state:
        if newest is not None:
            status = {"schema": feed.STATUS_SCHEMA, "written": _iso(_now()), "newest": newest,
                      "finished": finished, "prepared": prepared, "process": None}
            if walk is not None:
                status["walk"] = {"run": newest["id"], "point": press_walk_module().point(walk),
                                  "acts": walk}
            with open(feed.status_path(state), "w") as fh:
                json.dump(status, fh)
        for part, status in (later or {}).items():
            with open(feed.status_path(state, part), "w") as fh:
                json.dump(status, fh)
        if stands is not False:
            with open(feed.stands_path(state), "w") as fh:
                json.dump(dict(stands, schema=feed.STANDS_SCHEMA), fh)
        if prepared is not None and prepared.get("outcome") == "prepared":
            folder = os.path.join(state, "runs", prepared["id"])
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "record.json"), "w") as fh:
                json.dump({"schema": "press-prepared/v8", "id": prepared["id"],
                           "outcome": "prepared", "ended": prepared.get("ended"),
                           "repos": {"manamesh": {"base": "a" * 40, "commit": "b" * 40}},
                           "boxes": {"nas": {"repo": "manamesh",
                                             "system": "/nix/store/x-nixos-system-nas"}}}, fh)
        held = None
        if running:
            held = os.open(feed.lock_path(state), os.O_RDWR | os.O_CREAT, 0o644)
            fcntl.flock(held, fcntl.LOCK_EX)
            flying = [(part, status["newest"]["id"]) for part, status in sorted((later or {}).items())
                      if (status.get("newest") or {}).get("outcome") == "running"]
            line = ("part %d, run %s, pid 4243\n" % flying[0] if flying
                    else "run %s, pid 4242\n" % (newest or {}).get("id", "?"))
            os.pwrite(held, line.encode(), 0)
        try:
            return feed.compose(state, through=through)
        finally:
            if held is not None:
                os.close(held)


def _press_tile(fx, entry):
    """A scene of the rebuilt press: its entry on the host feed, or none at all."""
    if entry is None:
        fx["host"].pop("press", None)
    else:
        fx["host"]["press"] = entry
    return fx


def _press_menu(fx, entry, post=None):
    """The menu's own scene: the entry on the host feed, and — `post`, [status, body] — what
    the hub answers a start with. Without `post` the harness answers as it answers every write
    it has no route for, a 501."""
    fx = _press_tile(fx, entry)
    if post is not None:
        fx["_press_post"] = post
    return fx


def scenario_pressmenu(fx):
    """At rest: this morning's run prepared — twelve subjects move and two pins are held, which
    the line under the title says — part 1 would start, parts 2 and 3 not built. The second
    tap on row 1 is answered as the daemon answers a start."""
    morning = _press_run(3 * 3600, "prepared", moves=12, held=2)
    return _press_menu(fx, press_entry(morning, prepared=morning),
                       post=[202, {"ok": True, "detail": "part 1 started"}])


def scenario_pressmenubyhand(fx):
    """A hand holds the whole update: this morning's run prepared one that moves nothing, and
    the line under the title says that and whose doing it is — never `nothing to move`."""
    morning = _press_run(3 * 3600, "prepared", moves=0, held=0, by_hand=PRESS_HOLD_WHY)
    return _press_menu(fx, press_entry(morning, prepared=morning),
                       post=[202, {"ok": True, "detail": "part 1 started"}])


def scenario_pressmenustage(fx):
    """The part's first real run, as the wall shows it ([[pi-consolidation]] #16): a hand holds
    the whole update, so this morning's run prepared one that moves nothing, and the roster
    lets part 2 walk whole — so its row would start, and names the update it would stage. The
    second tap on row 2 starts part 2 on that very update."""
    morning = _press_run(3 * 3600, "prepared", moves=0, held=0, by_hand=PRESS_HOLD_WHY)
    return _press_menu(fx, press_entry(morning, prepared=morning, through="stage"),
                       post=[202, {"ok": True, "detail": "part 2 started on the update run %s "
                                                          "prepared" % morning["id"]}])


def scenario_pressmenustale(fx):
    """The same menu under a tile that has aged yellow: one tap opens the menu and leaves the
    tile's severity as it was (the two-tap's old regression, kept)."""
    morning = _press_run(3 * 3600, "prepared")
    return _press_menu(fx, press_entry(morning, prepared=morning, live_days=8),
                       post=[202, {"ok": True, "detail": "part 1 started"}])


def scenario_pressmenurun(fx):
    """A run of part 1 in flight: the first row says so in the press's own words and takes no
    tap; yesterday's prepared update still stands."""
    yesterday = _press_run(86400, "prepared")
    return _press_menu(fx, press_entry(_press_run(40, "running"), finished=yesterday,
                                       prepared=yesterday, running=True))


def scenario_pressmenurefused(fx):
    """The row said part 1 would start, and a run began before the second tap: the part's own
    no comes back from the start, and the row shows it. The last run here did not end prepared,
    so the row also says that of when it last ran."""
    yesterday = _press_run(86400, "prepared")
    failed = _press_run(1800, "not prepared", why=["wallbee: its repo was not read — HTTP 401"])
    return _press_menu(fx, press_entry(failed, prepared=yesterday),
                       post=[409, {"error": "part 1 is running"}])


def scenario_pressmenufault(fx):
    """A start that could not be ASKED: the daemon's 500, which is a fault and is said as one."""
    morning = _press_run(3 * 3600, "prepared")
    return _press_menu(fx, press_entry(morning, prepared=morning),
                       post=[500, {"error": "part 1's check did not answer — it exited 1: the "
                                            "press's lock was not read: EIO"}])


def scenario_pressmenuunread(fx):
    """Part 1's status could not be read: the entry says so, and so does the menu. Part 1's
    answer is the lock's and still stands; the start here meets the harness's 501."""
    return _press_menu(fx, press_entry(None))


def scenario_pressmenuabsent(fx):
    """The feed carries no entry at all — a capture from before hoststats/v9, or a relay that
    could not read it: the menu says it was not read and offers nothing to tap."""
    return _press_menu(fx, None)


# ── the chip: where the press stands ([[pi-consolidation]] #37) ────────────────────────────────
# One scene per thing the tile can say. Each entry is composed by the press's own feed.py from a
# state folder the scenario makes, as the menu's are — and what parts 2 and 3 will write there
# (stands.json) is written here in the shape feed.py reads, since no part writes it yet.
PRESS_LIFT = "manamesh-press lift"     # the stills' word, and since 2026-11-18 the command (hosts/msa2/press.nix)
# A hand's reason for holding the whole update back, as a line of the press's roster says one.
PRESS_HOLD_WHY = "the rebuilt press's first run is an empty landing"


def scenario_chiprest(fx):
    """At rest: an update prepared this morning that moves twelve subjects, the estate live on
    one two days ago. The pins it holds are the menu's to say, one tap away."""
    morning = _press_run(3 * 3600, "prepared", moves=12, held=2)
    return _press_tile(fx, press_entry(morning, prepared=morning))


def scenario_chipone(fx):
    """An update that moves one subject: the tile counts in words a person would say."""
    morning = _press_run(3 * 3600, "prepared", moves=1, held=0)
    return _press_tile(fx, press_entry(morning, prepared=morning))


def scenario_chipnothing(fx):
    """A morning with nothing new: an update is prepared and moves nothing. The tile says that,
    which is another thing than no update being prepared."""
    morning = _press_run(3 * 3600, "prepared", moves=0, held=2)
    return _press_tile(fx, press_entry(morning, prepared=morning))


def scenario_chipbyhand(fx):
    """A hand holds the whole update (the press's roster, `holds.update`): the morning's run
    prepared one that moves nothing while everything waits behind it. The tile says whose
    doing that is, in no hue — `nothing to move` would say there is nothing waiting."""
    morning = _press_run(3 * 3600, "prepared", moves=0, held=0, by_hand=PRESS_HOLD_WHY)
    return _press_tile(fx, press_entry(morning, prepared=morning))


def scenario_chipuncounted(fx):
    """An update prepared before runs counted what moves: the entry carries no count, and the
    tile says that an update is prepared — never a number it made up, never "nothing"."""
    morning = _press_run(3 * 3600, "prepared")
    return _press_tile(fx, press_entry(morning, prepared=morning))


def scenario_chipuptodate(fx):
    """What is prepared is what the estate is live on: there is nothing newer to take."""
    morning = _press_run(3 * 3600, "prepared")
    return _press_tile(fx, press_entry(morning, prepared=morning, live_days=0.1,
                                       live_run=morning["id"]))


def scenario_chipnone(fx):
    """Nothing is prepared: the one run there has been did not end so."""
    failed = _press_run(1800, "not prepared", why=["wallbee: its repo was not read — HTTP 401"])
    return _press_tile(fx, press_entry(failed))


def scenario_chipnever(fx):
    """A state folder that says nothing of where the press stands: no update is known to have
    gone live. The tile says never, in the warn hue — not a day count it made up."""
    morning = _press_run(3 * 3600, "prepared")
    return _press_tile(fx, press_entry(morning, prepared=morning, stands=False))


def scenario_chipstaged(fx):
    """Between parts 2 and 3: an update is staged on every box since yesterday evening, and
    `main` is closed until part 3 has ended."""
    yesterday = _press_run(26 * 3600, "prepared")
    stands = {"live": {"at": _iso(_now() - 3 * 86400), "run": "20261112T064500Z"},
              "staged": {"run": yesterday["id"], "at": _iso(_now() - 14 * 3600)}, "main": "closed"}
    return _press_tile(fx, press_entry(yesterday, prepared=yesterday, stands=stands))


def scenario_chipsqueezed(fx):
    """The staged tile beside a neighbour that has turned red: msa2's cleanup is held, its
    tile grows to three tiles' width and every other tile gives way."""
    fx = scenario_chipstaged(fx)
    fx["host"]["gc"] = dict(fx["host"].get("gc") or {})
    fx["host"]["gc"]["msa2"] = {"at": _iso(_now() - 3600), "status": "held", "dry_run": False,
                                "freed_b": 0, "gens_deleted": 0, "images_deleted": 0,
                                "reason": "the collector refused: a generation is still booted"}
    return fx


def scenario_chipheld(fx):
    """The press is held: kopia fell back in part 3, forty-two minutes ago. The tile is red,
    grows in place and says which box, why, and how the hold is lifted."""
    yesterday = _press_run(26 * 3600, "prepared")
    stands = {"live": {"at": _iso(_now() - 3 * 86400), "run": "20261112T064500Z"},
              "staged": {"run": yesterday["id"], "at": _iso(_now() - 14 * 3600)}, "main": "closed",
              "hold": {"box": "kopia", "at": _iso(_now() - 42 * 60), "lift": PRESS_LIFT,
                       "why": "kopia fell back to the system it ran before"}}
    return _press_tile(fx, press_entry(yesterday, prepared=yesterday, stands=stands))


def scenario_chiprun(fx):
    """Part 1 in flight, forty seconds in and building kopia: the tile says which part and
    where it is. (Under a minute, so the band stays shut: part 1 joins it later.)"""
    walk = press_walk_module()
    now = _now()
    acts = walk.stations(1, PRESS_BOXES)
    acts = walk.end(walk.count(walk.begin(acts, "repos", now - 40, doing="reading", n=4), "repos", 4),
                    "repos", now - 38, did="4 of 4")
    acts = walk.end(walk.count(walk.begin(acts, "moves", now - 38, doing="deciding", n=5), "moves", 5),
                    "moves", now - 31, did="12 moves, 2 held")
    acts = walk.end(walk.begin(acts, "build-nas", now - 31, doing="building"), "build-nas", now - 12)
    acts = walk.begin(acts, "build-kopia", now - 12, doing="building")
    yesterday = _press_run(86400, "prepared")
    return _press_tile(fx, press_entry(_press_run(40, "running"), finished=yesterday,
                                       prepared=yesterday, running=True, walk=acts))


def scenario_chipunread(fx):
    """The entry says it could not read what it is made from: the tile says not read, and
    never that nothing is prepared."""
    return _press_tile(fx, press_entry(None))


def scenario_chipabsent(fx):
    """The feed carries no entry of the press at all: not read either, and still a control."""
    return _press_tile(fx, None)


CHIP = {"chiprest": scenario_chiprest, "chipone": scenario_chipone,
        "chipnothing": scenario_chipnothing, "chipbyhand": scenario_chipbyhand,
        "chipuncounted": scenario_chipuncounted,
        "chipuptodate": scenario_chipuptodate,
        "chipnone": scenario_chipnone, "chipnever": scenario_chipnever,
        "chipstaged": scenario_chipstaged, "chipheld": scenario_chipheld,
        "chiprun": scenario_chiprun, "chipunread": scenario_chipunread,
        "chipabsent": scenario_chipabsent, "chipsqueezed": scenario_chipsqueezed,
        "updateseed": scenario_updateseed}


# ── the band: one part's walk ([[pi-consolidation]] #37) ───────────────────────────────────────
# Every scene's walk is made and moved by the press's own walk.py, and its entry composed by the
# press's own feed.py from a state folder the scene leaves — as the chip's and the menu's are.
# Parts 2 and 3 are not built: what each will leave there, a status of part 1's shape and the
# run a hold carries, is written here in the shape feed.py reads. The words in them — what a
# station did, a part's headline and its sentence, `held` for a run that left a hold — are
# the stills' (2026-11-15), and each part's own to choose when it is built.

# What the feeds said at the old press's backup station on 2026-08-30, its own doing
# ([[hub-press-optics]]): thirteen notes, nine for recordings alone.
PRESS_FAULTS = ([f"recordings: {c} {w} unreadable: HTTP 502"
                 for c in ("avernus", "pirates", "party") for w in ("pipelines", "pending", "failed")]
                + ["kestra: unreadable: connection refused"]
                + [f"ci: gitlab {p}: HTTP 502" for p in ("edgewalk", "manamesh-vault", "obsidianbuddy")])


class _Walk:
    """A walk of one part in the making, every move made by walk.py's own movers. The cursor
    is a moment on the run's clock: a station that is done moves it on by what the station
    took, so stations follow one another unless a scene says where one began (`at`)."""

    def __init__(self, part, began_ago):
        self.walk = press_walk_module()
        self.acts = self.walk.stations(part, PRESS_BOXES)
        self.at = _now() - began_ago

    def _moved(self, took, at):
        if at is None:
            self.at += took
        return self

    def done(self, sid, took, did=None, at=None):
        began = self.at if at is None else at
        self.acts = self.walk.end(self.walk.begin(self.acts, sid, began), sid, began + took, did=did)
        return self._moved(took, at)

    def bad(self, sid, took, failed, at=None):
        began = self.at if at is None else at
        self.acts = self.walk.fail(self.walk.begin(self.acts, sid, began), sid, began + took, failed)
        return self._moved(took, at)

    def on(self, sid, doing=None, k=None, n=None, at=None):
        self.acts = self.walk.begin(self.acts, sid, self.at if at is None else at, doing=doing, n=n)
        if k is not None:
            self.acts = self.walk.count(self.acts, sid, k)
        return self

    def skip(self, sid):
        self.acts = self.walk.skip(self.acts, sid)
        return self

    def usual(self, took):
        """Each named station's usual length, the press's own way: the median of three earlier
        walks in which it ended well. A station not named has none."""
        earlier = [dict(act, st="done", took_s=took[act["id"]]) for act in self.acts
                   if act["id"] in took]
        self.acts = self.walk.usual(self.acts, [earlier] * 3)
        return self


def _later_run(ago_s, outcome, took_s=0, prepared=None, staged=None, live=None):
    """A later part's run as its status will name it: the update it carries beside."""
    return dict(_press_run(ago_s, outcome, took_s=took_s),
                update={"prepared": prepared, "staged": staged, "live": live})


def _later(run, acts, headline=None, detail=None):
    """A later part's status, as it will write it once it is built: part 1's shape, its walk
    under the run's own name, and the part's own words beside the stations."""
    walk = {"run": run["id"], "point": press_walk_module().point(acts), "acts": acts}
    walk.update({key: value for key, value in (("headline", headline), ("detail", detail)) if value})
    return {"schema": press_feed_module().STATUS_SCHEMA, "written": _iso(_now()), "newest": run,
            "finished": None if run["outcome"] == "running" else run, "prepared": None,
            "process": None, "walk": walk}


def _live_before(days=3):
    """When the estate last went live, by an update of the rebuilt press."""
    return {"at": _iso(_now() - days * 86400), "run": "20261112T064500Z"}


def scenario_bandpart1(fx):
    """Part 1 in flight and long enough to be load: seven minutes in, building kopia's system,
    which usually takes five. The band draws its walk."""
    walk = (_Walk(1, 428).done("repos", 2, did="4 of 4").done("moves", 7, did="12 moves, 2 held")
            .done("build-nas", 182).on("build-kopia", doing="building").usual({"build-kopia": 300}))
    yesterday = _press_run(86400, "prepared")
    return _press_tile(fx, press_entry(_press_run(428, "running"), finished=yesterday,
                                       prepared=yesterday, running=True, walk=walk.acts))


def _part1_ended(ended_ago, long=False):
    """A run of part 1 that ended prepared: in twenty-five seconds, as one does today, or in
    some eleven minutes, as one will once it downloads and builds."""
    took = ((2, 7, 182, 160, 120, 90, 60, 45, 30) if long else (1, 1, 4, 2, 1, 0, 0, 0, 16))
    total = sum(took)
    walk = (_Walk(1, ended_ago + total).done("repos", took[0], did="4 of 4")
            .done("moves", took[1], did="12 moves, 2 held" if long else "0 moves, 2 held"))
    for box, secs in zip(PRESS_BOXES, took[2:8]):
        walk.done("build-" + box["name"], secs)
    walk.done("views", took[8], did="5 of 5")
    run = _press_run(ended_ago + total, "prepared", took_s=total)
    return press_entry(run, prepared=run, walk=walk.acts)


def scenario_banddone1(fx):
    """Part 1 ended prepared a minute ago after a long run: its three minutes on the band."""
    return _press_tile(fx, _part1_ended(60, long=True))


def scenario_banddone1short(fx):
    """Part 1 ended prepared a minute ago after twenty-five seconds — a run that moved nothing.
    It was never load and the band stays shut: the chip says what is prepared."""
    return _press_tile(fx, _part1_ended(60))


def _part1_failed(ended_ago):
    """A run of part 1 that did not end prepared, twenty-six seconds long: wallbee's repo was
    not read, so its system was passed over and the run made nothing."""
    walk = (_Walk(1, ended_ago + 26).bad("repos", 2, "1 of 4 unread: wallbee")
            .done("moves", 1, did="0 moves, 2 held")
            .done("build-nas", 4).done("build-kopia", 2).done("build-msa2", 1)
            .done("build-nixci", 1).skip("build-wallbee").done("build-forgebee", 1)
            .done("views", 14, did="4 of 4"))
    failed = _press_run(ended_ago + 26, "not prepared",
                        why=["wallbee: its repo was not read — HTTP 401"])
    return press_entry(failed, prepared=_press_run(86400, "prepared"), walk=walk.acts)


def scenario_bandfailed(fx):
    """Part 1 did not end prepared, a minute ago: red on the band for its three minutes,
    however short the run was."""
    return _press_tile(fx, _part1_failed(60))


def scenario_bandfailedover(fx):
    """The same past its three minutes: the band has folded, and the chip and part 1's own
    row say the rest."""
    return _press_tile(fx, _part1_failed(200))


def _part2_walk(began_ago, boxes):
    """Part 2 past its merge, every box staging from the same moment: `boxes` is what became
    of each — (state, seconds or what it is doing)."""
    walk = (_Walk(2, began_ago).done("take", 4, did="main had not moved")
            .done("gates", 372, did="4 of 4").done("merge", 21, did="main closed"))
    together = walk.at
    for name, (state, how) in boxes.items():
        if state == "done":
            walk.done("stage-" + name, how, at=together)
        elif state == "bad":
            walk.bad("stage-" + name, how, "did not stage", at=together)
        else:
            walk.on("stage-" + name, doing=how, at=together)
    return walk.usual({"stage-msa2": 330, "stage-wallbee": 420, "stage-forgebee": 380})


def scenario_bandpart2(fx):
    """Part 2 in flight: merged, main closed, and the six boxes staging side by side — three
    of them done. The headline counts them and each station fills by itself."""
    morning = _press_run(13 * 3600, "prepared")
    walk = _part2_walk(668, {"nas": ("done", 58), "kopia": ("done", 64),
                             "msa2": ("on", "building its glue"), "nixci": ("done", 91),
                             "wallbee": ("on", "downloading"), "forgebee": ("on", "downloading")})
    status = _later(_later_run(668, "running", prepared=morning["ended"]), walk.acts,
                    headline="3 of 6 staged",
                    detail="msa2, wallbee and forgebee are staging — each takes its packages "
                           "from msa2 and builds its own glue")
    return _press_tile(fx, press_entry(morning, prepared=morning, running=True, later={2: status},
                                       stands={"live": _live_before(), "main": "closed"}))


def scenario_bandhalf(fx):
    """Half staged: part 2 stopped forty-two minutes ago with wallbee not staged. The press is
    held, and the walk that stopped is the picture of the hold: it stays, red at wallbee, with
    the command that lifts it."""
    morning = _press_run(13 * 3600, "prepared")
    ended_ago = 42 * 60
    walk = _part2_walk(ended_ago + 700, {"nas": ("done", 58), "kopia": ("done", 64),
                                         "msa2": ("done", 301), "nixci": ("done", 91),
                                         "wallbee": ("bad", 303), "forgebee": ("done", 262)})
    run = _later_run(ended_ago + 700, "held", took_s=700, prepared=morning["ended"])
    status = _later(run, walk.acts,
                    detail="wallbee did not stage the update: nas, kopia, msa2, nixci and "
                           "forgebee have it staged, and main is closed")
    hold = {"box": "wallbee", "at": run["ended"], "lift": PRESS_LIFT,
            "why": "wallbee did not stage the update",
            "run": press_feed_module().run_of(2, status)}
    return _press_tile(fx, press_entry(morning, prepared=morning, later={2: status},
                                       stands={"live": _live_before(), "main": "closed",
                                               "hold": hold}))


# Part 3 as the stills drew it: what each station took, what two of them did, and what each
# usually takes — every number made up, as the stills' were.
PART3_TOOK = (("stop", 38, "26 units"), ("backup", 291, "17 snapshots"), ("reboot-nas", 112, None),
              ("reboot-kopia", 121, None), ("reboot-msa2", 214, None), ("green", 96, None),
              ("reboot-nixci", 88, None), ("reboot-wallbee", 74, None),
              ("reboot-forgebee", 143, None), ("open", 3, None))
PART3_USUAL = {"stop": 40, "backup": 300, "reboot-nas": 110, "reboot-kopia": 115,
               "reboot-msa2": 214, "green": 96, "reboot-nixci": 90, "reboot-wallbee": 75,
               "reboot-forgebee": 140, "open": 3}


def _part3(upto, here_s=48, how="on", ended_ago=0, usual=PART3_USUAL, **said):
    """Part 3 with every station before `upto` done, and `upto` running for `here_s` seconds
    (`how` on), gone bad after them (bad) or done as well (done). An ended run's last move
    was `ended_ago` seconds ago. -> (the walk, how long the run has run or ran)."""
    before = [row for row in PART3_TOOK if row[0] != upto][:[row[0] for row in PART3_TOOK].index(upto)]
    total = sum(took for _, took, _ in before) + here_s
    walk = _Walk(3, ended_ago + total)
    for sid, took, did in before:
        walk.done(sid, took, did=did)
    if how == "on":
        walk.on(upto, **said)
    elif how == "bad":
        walk.bad(upto, here_s, said["failed"])
    else:
        walk.done(upto, here_s)
    return walk.usual(usual), total


def _part3_scene(fx, upto, here_s=48, usual=PART3_USUAL, detail=None, degraded=None, down=0,
                 dark=None, **said):
    """Part 3 in flight at `upto`: the update prepared yesterday morning and staged yesterday
    evening, main closed. `degraded` is what hoststats' own notes say, `down` how many of the
    estate's checks are red, and `dark` — seconds — a hub that answers once, that old already,
    and is then gone."""
    yesterday = _press_run(26 * 3600, "prepared")
    staged_at = _iso(_now() - 14 * 3600)
    walk, total = _part3(upto, here_s, usual=usual, **said)
    status = _later(_later_run(total, "running", prepared=yesterday["ended"], staged=staged_at),
                    walk.acts, detail=detail)
    stands = {"live": _live_before(), "main": "closed",
              "staged": {"run": yesterday["id"], "at": staged_at}}
    fx = _press_tile(fx, press_entry(yesterday, prepared=yesterday, running=True,
                                     later={3: status}, stands=stands))
    if degraded is not None:
        fx["host"]["degraded"] = degraded
    if down:
        _redden(fx, down)
    if dark is not None:
        fx["host"]["collected_at"] = _iso(_now() - dark)
        fx["_dark_after"] = 1
    return fx


def scenario_bandpart3(fx):
    """Part 3 in the span where the services are off: nas is back, kopia is rebooting. Every
    station that keeps them off has a usual length, so the span says when they are expected
    back; a dozen checks are red and thirteen feeds unreadable, and both are the press's own
    doing — the spine's verdict and the attention pane say so."""
    return _part3_scene(fx, "reboot-kopia", doing="rebooting", degraded=PRESS_FAULTS, down=12,
                        detail="kopia rebooting — then read back on the system it staged")


def scenario_bandnoback(fx):
    """The same with no usual length for the estate turning green — a station that has not
    ended well three times yet. Nothing is said of when the services are back."""
    usual = {sid: took for sid, took in PART3_USUAL.items() if sid != "green"}
    return _part3_scene(fx, "reboot-kopia", usual=usual, doing="rebooting")


def scenario_bandlate(fx):
    """The same with kopia's reboot at 200 seconds, where it usually takes 115: nothing is left
    of it, so the time the services are expected back moves with the clock — what is still
    ahead, from now."""
    return _part3_scene(fx, "reboot-kopia", here_s=200, doing="rebooting")


def scenario_bandcount(fx):
    """A station that counts: six of seventeen snapshots taken. Its node fills by the count,
    and its line says the count."""
    usual = {sid: took for sid, took in PART3_USUAL.items() if sid != "backup"}
    return _part3_scene(fx, "backup", here_s=103, usual=usual, doing="snapshotting", k=6, n=17)


def scenario_bandup(fx):
    """Part 3 past the span: msa2 is back, the estate has turned green and nixci is rebooting.
    The same reds and the same unreadable feeds are faults again, row by row."""
    return _part3_scene(fx, "reboot-nixci", doing="rebooting", degraded=PRESS_FAULTS, down=12)


def scenario_bandblind(fx):
    """msa2 rebooting, seen: the station said it would take the hub, the hub is gone, and the
    band keeps the calm line. (check.py runs `bandoverdue` on eleven minutes of virtual time:
    past the bound the same line turns to alarm by itself.)"""
    return _part3_scene(fx, "reboot-msa2", here_s=20, doing="rebooting", dark=25)


def scenario_bandquiet(fx):
    """The hub gone at a station that announced nothing: the band's own age read says so,
    calmly at first. (`bandquietover` is the same past the bound.)"""
    return _part3_scene(fx, "backup", here_s=103, doing="snapshotting", dark=40)


# The beat part 3 waits before it sends the reboot of the box the wall's kiosk runs on, as the
# station says it meanwhile (hosts/msa2/press/live.py; Daniel, 2026-11-25, D2 of
# [[pi-consolidation]] #59): the station runs, and nothing is sent yet. The calm line on the wall
# says the rest; a line under a station holds 25 characters at the wall's 1920 px, measured with
# this check's own `cut` (2026-11-25), and a longer one is cut there.
WALL_BEAT = "goes dark in a moment"
# What wallbee's station says once its reboot went out and the box does not answer.
WALL_AWAY = "away — waiting for its boot"


# When wallbee's station begins in `bandwall`, from the moment the scene is built: after the
# page has loaded, and as the host feed's fourth read hands it over (`_flip_after`).
WALL_BEGINS_IN_S = 15


def scenario_bandwall(fx):
    """wallbee's reboot about to be sent, ON THE WALL: the press waits its beat, and the band
    spends it on a calm line over the dimmed walk — the wall's last frame before its own box
    takes it. The page is up first, at nixci's turn, and wallbee's station begins after it
    loaded, as on the wall: only such a page says it (`bandwallreturned`). check.py loads it as
    the wall (`WALL_SCENES`); `bandwalldesk` is the same on a workstation, whose screen stays lit
    and which keeps the station's own line."""
    before = _part3_scene(copy.deepcopy(fx), "reboot-nixci", here_s=40, doing="safe stop and reboot")
    # A station that begins in WALL_BEGINS_IN_S seconds: `_part3` counts back from now.
    fx = _part3_scene(fx, "reboot-wallbee", here_s=-WALL_BEGINS_IN_S, doing=WALL_BEAT)
    fx["_host2"] = fx["host"]
    fx["host"] = before["host"]
    fx["_flip_after"] = 3
    return fx


def scenario_bandwallreturned(fx):
    """The kiosk that came back, ON THE WALL, before the press read wallbee back — it asks every
    15 s: wallbee's station still runs, away, but it began before this page loaded. No calm line
    says the wall goes dark over a wall that is lit again; the station keeps its own line."""
    return _part3_scene(fx, "reboot-wallbee", here_s=50, doing=WALL_AWAY)


def scenario_bandwallback(fx):
    """The wall that came back, ON THE WALL: wallbee answered from its new boot and forgebee's
    turn runs. No calm line — the walk is drawn as at any other station."""
    return _part3_scene(fx, "reboot-forgebee", here_s=40, doing="safe stop and reboot")


def scenario_bandwallrefused(fx):
    """wallbee's reboot refused, ON THE WALL: its lane said no, nothing went out and the run
    ended `not live` twenty seconds ago. The band is the ended run, red at wallbee, and no calm
    line speaks for a reboot that is not coming."""
    yesterday = _press_run(26 * 3600, "prepared")
    staged_at = _iso(_now() - 14 * 3600)
    walk, total = _part3("reboot-wallbee", 3, how="bad", ended_ago=20, failed="reboot refused")
    run = _later_run(20 + total, "not live", took_s=total, prepared=yesterday["ended"],
                     staged=staged_at)
    status = _later(run, walk.acts, detail="wallbee: its lane refused the reboot, exit 1 — "
                                           "nothing went out, and the run ends here")
    stands = {"live": _live_before(), "main": "closed",
              "staged": {"run": yesterday["id"], "at": staged_at}}
    return _press_tile(fx, press_entry(yesterday, prepared=yesterday, later={3: status},
                                       stands=stands))


def _gatus_gone(fx):
    """The watch-tower gone after the page's first read of it: from the second read on the
    estate's route answers 502, as msa2's nginx does while Gatus's box reboots (check.py waits
    past the estate's 60 s poll, WAIT_MS). The host and network feeds go on being collected —
    each stamp moves on by its poll at every read — unless the scene has made msa2's word
    stale on purpose (`dark`)."""
    fx["_estate_gone_after"] = 1
    if "_dark_after" not in fx:
        fx["_ticks"] = {"host": [_now(), 5], "omada": [_now(), 30]}
    return fx


def scenario_bandwatch(fx):
    """wallbee rebooting, Gatus away with it, on a workstation: the spine is stale and its
    caption says it is the press's doing, in the station's own words, without the alarm."""
    return _gatus_gone(_part3_scene(fx, "reboot-wallbee", here_s=30, doing=WALL_AWAY))


def scenario_bandwatchover(fx):
    """The same with wallbee's station eleven minutes old: past the blind window's bound the
    caption is the alarm again, with the number attached."""
    return _gatus_gone(_part3_scene(fx, "reboot-wallbee", here_s=660, doing=WALL_AWAY))


def scenario_bandwatchturns(fx):
    """The same, with the bound passing between two reads of the estate: Gatus fails the read a
    minute in, while wallbee's station is still inside the bound, and the bound passes seconds
    later — the caption turns to the alarm on the host feed's beat, not at the estate's next poll
    a minute on (check.py measures it at 75 s, WAIT_MS)."""
    return _gatus_gone(_part3_scene(fx, "reboot-wallbee", here_s=530, doing=WALL_AWAY))


def scenario_bandwatchnone(fx):
    """Gatus away at a station that does not take it — forgebee's turn: a fault, said as one."""
    return _gatus_gone(_part3_scene(fx, "reboot-forgebee", here_s=40, doing="safe stop and reboot"))


def scenario_bandwatchquiet(fx):
    """wallbee's station running when msa2's word stopped: an entry that old vouches for no
    station, so an unreadable Gatus is the alarm."""
    return _gatus_gone(_part3_scene(fx, "reboot-wallbee", here_s=30, doing=WALL_AWAY, dark=40))


def _held_at_kopia(part1=None, part1_walk=None):
    """The press held: kopia fell back in part 3, forty-two minutes ago. `part1` is part 1's
    own newest run beside it, with its walk, when a scene has one in flight."""
    yesterday = _press_run(26 * 3600, "prepared")
    staged_at = _iso(_now() - 14 * 3600)
    walk, total = _part3("reboot-kopia", 121, how="bad", ended_ago=42 * 60, failed="fell back")
    run = _later_run(42 * 60 + total, "held", took_s=total, prepared=yesterday["ended"],
                     staged=staged_at)
    status = _later(run, walk.acts,
                    detail="kopia fell back: it booted the system it ran before, not the one it "
                           "staged. nas is live on the update; msa2, nixci, wallbee and forgebee "
                           "wait staged, and msa2's services are up again")
    hold = {"box": "kopia", "at": run["ended"], "lift": PRESS_LIFT,
            "why": "kopia fell back to the system it ran before",
            "run": press_feed_module().run_of(3, status)}
    stands = {"live": _live_before(), "main": "closed", "hold": hold,
              "staged": {"run": yesterday["id"], "at": staged_at}}
    return press_entry(part1 or yesterday, finished=yesterday, prepared=yesterday,
                       running=part1 is not None, walk=part1_walk, later={3: status},
                       stands=stands)


def scenario_bandheld(fx):
    """A hold: the walk that stopped at kopia stays on the band, red, for as long as the hold
    stands — no three minutes — with the command that lifts it."""
    return _press_tile(fx, _held_at_kopia())


def scenario_bandheldrun(fx):
    """The same hold while a part 1 runs, seven minutes in — long enough to be load, and it
    would have the band to itself with no hold. The band is still the picture of the hold."""
    walk = (_Walk(1, 428).done("repos", 2, did="4 of 4").done("moves", 7, did="12 moves, 2 held")
            .done("build-nas", 182).on("build-kopia", doing="building"))
    return _press_tile(fx, _held_at_kopia(part1=_press_run(428, "running"), part1_walk=walk.acts))


def scenario_bandcrashed(fx):
    """Part 1 crashed a minute ago, between two stations: none of them went bad, and the run
    still did not end prepared. The press says so itself (`run.ok`), and the band is red."""
    walk = (_Walk(1, 65).done("repos", 1, did="4 of 4").done("moves", 1, did="0 moves, 2 held")
            .done("build-nas", 3))
    crashed = _press_run(65, "crashed", took_s=5, why=["it crashed: KeyError: 'attr'"])
    return _press_tile(fx, press_entry(crashed, prepared=_press_run(86400, "prepared"),
                                       walk=walk.acts))


def scenario_banddied(fx):
    """Part 1 ended without a word — killed, or msa2 went down under it: its status still
    says running and nothing holds the press's lock, so the entry tells it as died. It names
    no moment it ended at, so there are no three minutes to time and the band stays shut."""
    walk = (_Walk(1, 300).done("repos", 1, did="4 of 4").done("moves", 1, did="0 moves, 2 held")
            .on("build-nas", doing="building"))
    yesterday = _press_run(86400, "prepared")
    return _press_tile(fx, press_entry(_press_run(300, "running"), finished=yesterday,
                                       prepared=yesterday, walk=walk.acts))


def _part3_done(ended_ago):
    """Part 3 ended live: every box booted on the system it staged and main is open."""
    yesterday = _press_run(26 * 3600, "prepared")
    walk, total = _part3("open", 3, how="done", ended_ago=ended_ago)
    run = _later_run(ended_ago + total, "live", took_s=total, prepared=yesterday["ended"],
                     staged=_iso(_now() - 14 * 3600))
    run["update"]["live"] = run["ended"]
    status = _later(run, walk.acts, detail="every box booted on the system it staged, the "
                                           "estate is green and main is open")
    stands = {"live": {"at": run["ended"], "run": yesterday["id"]}, "main": "open"}
    return press_entry(yesterday, prepared=yesterday, later={3: status}, stands=stands)


def scenario_banddone3(fx):
    """Part 3 ended live forty seconds ago: the band's three minutes, all three teeth made."""
    return _press_tile(fx, _part3_done(40))


def scenario_banddone3over(fx):
    """The same past its three minutes: the band has folded like any lane."""
    return _press_tile(fx, _part3_done(200))


def scenario_bandother(fx):
    """Part 2 in flight, and its status carries a walk under ANOTHER run's name: the entry
    takes none of it and the band stays shut ([[hub-press-band-phantom]] — a band is never
    drawn from stations that are not this run's)."""
    morning = _press_run(13 * 3600, "prepared")
    walk = _part2_walk(668, {"nas": ("done", 58), "kopia": ("on", "downloading")})
    status = _later(_later_run(668, "running", prepared=morning["ended"]), walk.acts,
                    headline="1 of 6 staged")
    status["walk"]["run"] = morning["id"]
    return _press_tile(fx, press_entry(morning, prepared=morning, running=True, later={2: status},
                                       stands={"live": _live_before(), "main": "closed"}))


def scenario_pressclose(fx):
    """The press band CLOSING — the transition, not either end of it
    ([[hub-area-despawn-reenqueue]]).

    Watched on the wall 2026-08-28 during a no-op press: *"the window despawned —
    popped back into existence — despawned again."* `setArea` cleared `areaWanted`
    when the gesture STARTED, so for the length of the fold the guard fell back to
    reading `.hidden` — which `areaNow` adds as the LAST beat of a close. It saw
    "still shown, want hidden", disagreed, and re-enqueued the close on every render;
    each re-entry cancels the in-flight exit animations, snapping the content back to
    full opacity before folding again. Opening never showed it, because `.hidden`
    comes off synchronously there.

    ⚠ A still cannot catch this and neither can either endpoint: the busy payload
    draws a healthy band and the ended one draws none. Only the CHANGE is wrong, so
    this rides the `_host2` mechanism the landing scenario uses — poll 1 is a part 2
    in flight, poll 3 onwards is the same run ended and long past its three minutes.
    """
    morning = _press_run(13 * 3600, "prepared")
    stands = {"live": _live_before(), "main": "closed"}
    walk = _Walk(2, 20).done("take", 4, did="main had not moved").on("gates", doing="waiting")
    flying = _later(_later_run(20, "running", prepared=morning["ended"]), walk.acts)
    busy = copy.deepcopy(fx["host"])
    busy["press"] = press_entry(morning, prepared=morning, running=True, later={2: flying},
                                stands=stands)
    ended = _part2_walk(3600 + 700, {box["name"]: ("done", 60) for box in PRESS_BOXES})
    staged = _later(_later_run(3600 + 700, "staged", took_s=700, prepared=morning["ended"]),
                    ended.acts)
    done = copy.deepcopy(fx["host"])
    done["press"] = press_entry(morning, prepared=morning, later={2: staged}, stands=stands)
    fx["host"] = busy
    fx["_host2"] = done
    fx["_flip_after"] = 2
    _pull_timer(fx["host"])
    _pull_timer(fx["_host2"])
    return fx


BAND = {"bandpart1": scenario_bandpart1, "banddone1": scenario_banddone1,
        "banddone1short": scenario_banddone1short, "bandfailed": scenario_bandfailed,
        "bandfailedover": scenario_bandfailedover, "bandpart2": scenario_bandpart2,
        "bandhalf": scenario_bandhalf, "bandpart3": scenario_bandpart3,
        "bandnoback": scenario_bandnoback, "bandlate": scenario_bandlate,
        "bandcount": scenario_bandcount,
        "bandup": scenario_bandup, "bandblind": scenario_bandblind,
        # The same scene on eleven minutes of virtual time (check.py, WAIT_MS).
        "bandoverdue": scenario_bandblind,
        "bandquiet": scenario_bandquiet, "bandquietover": scenario_bandquiet,
        # wallbee's turn: the wall's own screen (on the wall, and the same on a workstation)
        # and the watch-tower away with it.
        "bandwall": scenario_bandwall, "bandwalldesk": scenario_bandwall,
        "bandwallback": scenario_bandwallback, "bandwallrefused": scenario_bandwallrefused,
        "bandwallreturned": scenario_bandwallreturned,
        "bandwatch": scenario_bandwatch, "bandwatchover": scenario_bandwatchover,
        "bandwatchturns": scenario_bandwatchturns,
        "bandwatchnone": scenario_bandwatchnone, "bandwatchquiet": scenario_bandwatchquiet,
        "bandheld": scenario_bandheld, "bandheldrun": scenario_bandheldrun,
        "bandcrashed": scenario_bandcrashed, "banddied": scenario_banddied,
        "banddone3": scenario_banddone3, "banddone3over": scenario_banddone3over,
        "bandother": scenario_bandother,
        # Part 1 under a minute: the chip says it, the band stays shut (the chip's own scene).
        "bandshort": scenario_chiprun}


SCENARIOS = {**CHIP, **BAND, "live": scenario_live, "gate": scenario_gate, "ci": scenario_ci,
             "whisperjob": scenario_whisperjob, "whisperlast": scenario_whisperlast,
             "whisperlastunread": scenario_whisperlastunread,
             "whisperlastbare": scenario_whisperlastbare,
             "reel": scenario_reel,
             "pressmenu": scenario_pressmenu, "pressmenustale": scenario_pressmenustale,
             "pressmenubyhand": scenario_pressmenubyhand,
             "pressmenustage": scenario_pressmenustage,
             "pressmenurun": scenario_pressmenurun,
             "pressmenurefused": scenario_pressmenurefused,
             "pressmenufault": scenario_pressmenufault,
             "pressmenuunread": scenario_pressmenuunread,
             "pressmenuabsent": scenario_pressmenuabsent,
             # The menu's two clocks are read on the scene at rest (check.py, MENU_ASSERT).
             "pressmenulapse": scenario_pressmenu, "pressmenuidle": scenario_pressmenu,
             "renderfault": scenario_renderfault,
             "idle": scenario_idle, "stress": scenario_stress, "dark": scenario_dark,
             "gpu": scenario_gpu, "gpuidle": scenario_gpuidle,
             "gpuunread": scenario_gpuunread, "gpuhot": scenario_gpuhot,
             "imagegen": scenario_imagegen,
             "landed": scenario_landed,
             "recording": scenario_recording, "gc": scenario_gc,
             "bots": scenario_bots, "done": scenario_done, "laps": scenario_laps,
             "lapshot": scenario_lapshot, "ends": scenario_ends,
             "load": scenario_load, "loadrun": scenario_loadrun,
             "backupfill": scenario_backupfill, "backupstep": scenario_backupstep,
             "backupunread": scenario_backupunread,
             "kestra": scenario_kestra,
             "jobs": scenario_jobs,
             "ttslanes": scenario_ttslanes, "speak": scenario_speak,
             "twoanswers": scenario_twoanswers, "rewrite": scenario_rewrite,
             "netbird": scenario_netbird, "print": scenario_print, "cams": scenario_cams,
             "pressclose": scenario_pressclose,
             "storm": scenario_storm, "stormgroup": scenario_stormgroup,
             "stormnamed": scenario_stormnamed,
             "updatestale": scenario_updatestale,
             "updateoverdue": scenario_updateoverdue,
             "boardunread": scenario_boardunread,
             "boardstale": scenario_boardstale,
             "boardreader": scenario_boardreader,
             "boardwaits": scenario_boardwaits, "boardv1": scenario_boardv1,
             "boardv2": scenario_boardv2, "boardhistory": scenario_boardhistory,
             "boardv3": scenario_boardv3, "boardplan": scenario_boardplan,
             "boardv5": scenario_boardv5,
             "agenda": scenario_agenda, "agendaunread": scenario_agendaunread,
             "agendav1": scenario_agendav1, "agendafollow": scenario_agendafollow,
             "boardfollow": scenario_boardfollow}


# ---------------------------------------------------------------- server


def build_handler(fixtures: dict, csp: str):
    hits = {"host": 0, "agenda": 0, "board": 0, "estate": 0}
    ticks = {}    # how many times each ticking feed has been read (`_ticks`)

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
            # The hub gone ([[hub-press-optics]]): after N host polls every feed answers 502, as
            # the box's nginx would not even do; to the page's fetch it is the same failed read.
            if self.path.startswith("/api/") and "_dark_after" in fixtures:
                if route == "host":
                    hits["host"] += 1
                if hits["host"] > fixtures["_dark_after"]:
                    self.send_error(502)
                    return
            # The watch-tower gone ([[press-boxes-after-msa2]]): after N reads of the estate its
            # route answers 502, as msa2's nginx does while Gatus's box reboots; the host feed
            # goes on.
            if route == "estate" and "_estate_gone_after" in fixtures:
                hits["estate"] += 1
                if hits["estate"] > fixtures["_estate_gone_after"]:
                    self.send_error(502)
                    return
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
                # A feed that keeps being collected: its payload's stamp moves on by the page's
                # poll of it at every read, so a scene that waits a minute of the browser's
                # virtual time still hears a fresh word.
                if route in fixtures.get("_ticks", {}) and isinstance(payload, dict):
                    start, every = fixtures["_ticks"][route]
                    ticks[route] = ticks.get(route, -1) + 1
                    payload = dict(payload, collected_at=_iso(start + every * ticks[route]))
                # The agenda and board feeds as a sequence: fetch N answers with the Nth
                # snapshot, and the last one from then on (scenario_agenda and
                # scenario_boardfollow say why).
                if route in ("agenda", "board") and f"_{route}_seq" in fixtures:
                    seq = fixtures[f"_{route}_seq"]
                    payload = seq[min(hits[route], len(seq) - 1)]
                    hits[route] += 1
                # The reel (--scenario reel) rewrites the payload per poll, off a
                # wall clock. Deep-copied first: the reel mutates, and mutating the
                # loaded fixture would make every lap start from the last one.
                reel = fixtures.get("_reel") or {}
                if route in reel:
                    payload = reel[route](copy.deepcopy(payload), _reel_beat())
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            # A print's camera still, from the directory the print scenario's Stills kept it
            # in — the shape container.nix's route takes, and nothing else.
            m = re.fullmatch(r"/api/still/([a-z0-9]{1,16}-[0-9]{9,11}\.jpg)", self.path.split("?")[0])
            if m and fixtures.get("_stills_dir"):
                try:
                    with open(os.path.join(fixtures["_stills_dir"], m.group(1)), "rb") as fh:
                        body = fh.read()
                except OSError:
                    self.send_error(404, "no such still")
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            # The cams page's two reads ([[printer-camera-live-view]]): the list, and each camera
            # the way bambu-cams hands it on — a line of words, then the picture drawn by hand every
            # 2.5 s, the A1's own pace, until the page lets go.
            path = self.path.split("?")[0]
            if path == "/api/cams" and "_cams" in fixtures:
                body = json.dumps({"cameras": fixtures["_cams"]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            m = re.fullmatch(r"/api/cams/([a-z0-9]{1,16})", path)
            if m and "_cams" in fixtures:
                if m.group(1) not in {c["name"] for c in fixtures["_cams"]}:
                    self.send_error(404, f"{m.group(1)}: no such camera")
                    return
                with open(os.path.join(HERE, "still.jpg"), "rb") as fh:
                    picture = fh.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/x-bambu-live")
                self.end_headers()
                try:
                    self.wfile.write(cam_record(b"S", b"the preview: a picture drawn by hand, every 2.5 s"))
                    while True:
                        self.wfile.write(cam_record(b"J", picture))
                        self.wfile.flush()
                        time.sleep(2.5)
                except (BrokenPipeError, ConnectionResetError):
                    return
            if self.path.startswith("/api/"):
                self.send_error(404, "no fixture for this route")
                return
            super().do_GET()

        def log_message(self, fmt, *args):   # keep the screenshot loop quiet
            pass

    return Handler


def port_holder(port: int) -> str:
    """Who listens on a TCP port of this host, as far as this user can see: `pid N (its
    command line)`, from the listening socket's inode in /proc/net/tcp{,6} and the process
    that holds a descriptor on it — or why it cannot say."""
    inodes = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(table) as fh:
                rows = [line.split() for line in fh.readlines()[1:]]
        except OSError:
            continue
        for f in rows:
            if len(f) > 9 and f[3] == "0A" and int(f[1].rsplit(":", 1)[1], 16) == port:
                inodes.add(f[9])
    if not inodes:
        return "a listener /proc does not list"
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            fds = os.listdir(f"/proc/{pid}/fd")
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if target.startswith("socket:[") and target[8:-1] in inodes:
                try:
                    with open(f"/proc/{pid}/cmdline", "rb") as fh:
                        cmd = fh.read().replace(b"\0", b" ").decode(errors="replace").strip()
                except OSError:
                    cmd = "?"
                return f"pid {pid} ({cmd})"
    return "a process this user cannot see"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixtures", required=True, metavar="DIR",
                    help="directory of <route>.json captured from the live pod")
    ap.add_argument("--port", type=int, default=8099,
                    help="a port no other server holds (refused if one does); 0 takes a free one")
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
    for route, stem in SUBROUTES.items():
        path = os.path.join(args.fixtures, f"{stem}.json")
        if os.path.exists(path):
            with open(path) as fh:
                fixtures[route] = json.load(fh)
    fixtures = SCENARIOS[args.scenario](freshen(copy.deepcopy(fixtures)))

    csp = production_csp()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), build_handler(fixtures, csp))
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        sys.exit(f"preview: 127.0.0.1:{args.port} is held by {port_holder(args.port)}, and a "
                 f"browser sent there would read that server's page, not this one — take "
                 f"another --port, or --port 0 for a free one")
    print(f"scenario={args.scenario}  routes={sorted(fixtures)}")
    print(f"CSP (lifted from container.nix): {csp[:96]}…")
    print(f"serving {os.path.abspath(SITE)} on http://127.0.0.1:{server.server_address[1]}/",
          flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
