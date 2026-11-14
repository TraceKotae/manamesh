#!/usr/bin/env python3
"""kestra-stats — Kestra's long runs as lanes for the wall, and how each one ended.

Kestra owns the estate's cron-like flows (mailmesh, taskmesh, the edgewalk archive). While
the wall is watched this collector asks it, once a minute, which runs are in flight and
which have just ended, and writes the ones that count as load as ADR-0081 contract
records: /var/lib/kestra-stats/latest.json (schema kestra-stats/v2). hoststats relays them
into its own `jobs`, so the hub pod needs no new route and the page no code that knows
what a flow is ([[timers-kestra-finished-work]]). Until v2 it shipped `running` and `next`
— every flow a tick happened to catch, and the schedule — and the page drew the first as
bare rows that vanished when the flow stopped.

WHAT A RECORD IS (Daniel's calls of 2026-10-06, each on the agent's proposal):

  * One lane per RUN: `id` is the execution's, so a run restarted in place walks on under
    its own key. One station, `run`. Which task a run is on, and how long its flow usually
    takes, are not drawn: too few runs pass the bar for either to show, and a flow's median
    is set by the short runs that never do (Daniel, 2026-11-14; [[kestra-progress-lane]],
    dropped — its Log has the measurement).
  * THE BAR. A run counts as load once it has lasted LOAD_MIN_S, the page's own number for
    a timer nobody declared (app.js `LOAD_MIN_S`; the gate holds the two equal). A run in
    flight is written once it is that old AT THIS READ; one that ended is written when it
    took that long. Everything shorter is written nowhere — on msa2 that is almost every
    run there is: 651 hourly syncs in thirty days, median 32 s, seven of them a minute.
  * HOW IT ENDED is Kestra's own word. SUCCESS is green. FAILED is red. WARNING is green
    and says so — it is what a failure the flow itself allows leaves behind (an expired
    artifact in the archive), and no flow's `errors:` fires on it. KILLED, CANCELLED,
    RETRIED and SKIPPED are no verdict: somebody stopped it, an overlapping run was turned
    away, or the work goes on under another id. Such a run leaves the wall and holds no lap.
  * FINISHED WORK stays on the wire FINISHED_KEEP_S with `ended`, Kestra's own end stamp,
    and the wall owns how long it draws (ADR-0081's amendment). The end is never what a
    tick saw, so a run that ended while nobody watched still shows what is left of its lap.
  * A CHILD RIDES ITS PARENT. A run another flow started draws only when its parent is not
    on the wall: the archive's children ride `edgewalk-artifacts`' lane, while a run a
    webhook flow started draws as itself — the doorbell ended in half a second. A parent
    that swallows a child's failure by design (`transmitFailed: false`) is green; the
    child's own `errors:` has told Matrix.
  * THE SCHEDULE is announced nowhere, and is no longer asked for: what a flow's last run
    took predicts nothing here. All seven of those long syncs were followed by a short one.

⭐ WHAT KESTRA'S SEARCH DOES — measured on 1.3.37, 2026-10-06, and every one is silent:

  * A search with no start bound answers for the last EIGHT DAYS of starts and says nothing
    of it: 4,626 runs where the record held 89,081. Both reads below carry their own bound.
  * EVERY time filter bounds a run's START — `timeRange`, `startDate`, `endDate`, in both
    syntaxes. Nothing asks "what ended in the last five minutes", and nothing filters on
    how long a run took. So the ended read asks for the newest ENDS first and stops at the
    window itself.
  * `sort=state.endDate:desc` does order by end. `sort=state.duration` orders by a column
    that drops whole MINUTES: Kestra's Postgres schema generates `state_duration` with
    `EXTRACT(milliseconds …)`, which is the seconds field alone, so a sync of 12 min 16 s
    sorts as 15.9 s — 612th of 852 in that flow's "longest first" (measured 2026-11-14).
    A record's own `state.duration` and its two stamps are right: a length is computed
    from those, never asked of the search. [corrected 2026-11-14: read until then as a
    sort of the text, which 56 runs of 6–10 s, absent from the top, rule out.]
  * The `filters[field][OP]=` syntax and the older `state=`/`flowId=` parameters do not
    mix: the older half is dropped without a word. This file speaks the first only.
  * A record is heavy — about 35 kB a run on average, task outputs and all — so a page is
    small on purpose.
  * A state Kestra does not know is a 422, so a state it REMOVES reds this collector. One
    it ADDS is simply not asked for: the two lists below are the fifteen that 1.3.37 knows.

Shells to curl rather than urllib (the omada snmpget precedent, documented): estate hosts
have NO mesh DNS, so the request pins kestra.manamesh.org to the pod's mesh IP via
--resolve — TLS/SNI stay intact and the in-house-issued LE wildcard verifies against
system CAs. Credentials travel via `curl -K -` (a config doc on stdin), never argv:
/proc/…/cmdline is world-readable and the basicAuth password must not flash there twice a
minute.

Failure shape: kestra down/unreachable -> a FRESH file with no lanes and a degraded note
(the wall shows no ghost runs and hoststats' staleness check never fires for a live
collector). Only the collector itself dying leaves a stale file — which hoststats reports.

(From 2026-08-02 to 2026-08-18 this collector also read the update train's KV state for
the wall's train card; both retired with the update machinery — ADR-0073,
docs/tasks/retire-renovate-and-train.md.)
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from urllib.parse import quote

SCHEMA = "kestra-stats/v2"

# The box doing the work: Kestra's pod runs on msa2, and so does this collector.
HOST = "msa2"

# The bar for load — the PAGE's number (app.js `LOAD_MIN_S`), spelled here because a
# contract record reaches the wall with no page code to judge it. The gate holds the two
# equal ($HUB_APP_JS, test_kestra_stats.TestTheWallsNumbers): moved there and not here, a
# flow and a timer would count as load at different lengths with nothing red.
LOAD_MIN_S = 60

# How long a run that has ended stays ON THE WIRE. The wall owns the lap (DONE_LAP_S, three
# minutes); this is the lap plus room for this collector's own tick (kestra-stats.nix,
# `OnUnitInactiveSec`), held above the page's constant by the same test.
FINISHED_KEEP_S = 300

# Runs per read. Ended work is bounded by TIME — everything that ended inside
# FINISHED_KEEP_S is read — and this is only the guard against a burst (a doorbell rung
# fifty times): past it the oldest are left out and `degraded` says so.
IN_FLIGHT_PAGE = 20
FINISHED_PAGE = 50

# Every search names its own start bound (see the docstring: without one Kestra answers
# for eight days). Far enough back to be "ever": a run wedged for a month is still a lane.
EVER = "2020-01-01T00:00:00Z"

# Kestra's fifteen states (1.3.37), split the way the wall reads them.
IN_FLIGHT = ("CREATED", "QUEUED", "RUNNING", "PAUSED", "RESTARTED", "RETRYING", "KILLING",
             "BREAKPOINT")
# state -> (the station's state, the word that leads the lap's note — None is the wall's own)
VERDICT = {"SUCCESS": ("done", None),
           "WARNING": ("done", "done, with warnings"),
           "FAILED": ("bad", None)}
NO_VERDICT = ("KILLED", "CANCELLED", "RETRIED", "SKIPPED")
TERMINAL = tuple(VERDICT) + NO_VERDICT


class KestraError(Exception):
    pass


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds") \
        .replace("+00:00", "Z")


def iso_to_epoch(s) -> float | None:
    """Kestra's dates ('2026-08-02T06:35:00+02:00', '…04.257174Z') -> epoch seconds, None on
    junk. The fraction is KEPT: the bar is compared on it, and a sync that took 59.6 s did
    not take a minute. A stamp with no zone is junk too — read as local time it would be
    two hours wrong on a box that runs Europe/Berlin, and say nothing."""
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    return dt.timestamp() if dt.tzinfo is not None else None


def parse_run(raw) -> dict | None:
    """One execution as Kestra returns it -> the six facts this collector reads, or None
    for an entry it cannot read: {id, flow, state, start, end, parent}. `parent` is the
    execution that started this one (`trigger.variables.executionId`, set on a Subflow's
    child); a run a schedule, a webhook or a hand started has none."""
    if not isinstance(raw, dict):
        return None
    state = raw.get("state") if isinstance(raw.get("state"), dict) else {}
    rid, flow, current = raw.get("id"), raw.get("flowId"), state.get("current")
    start = iso_to_epoch(state.get("startDate"))
    if not (isinstance(rid, str) and rid and isinstance(flow, str) and flow
            and isinstance(current, str)) or start is None:
        return None
    trigger = raw.get("trigger") if isinstance(raw.get("trigger"), dict) else {}
    variables = trigger.get("variables") if isinstance(trigger.get("variables"), dict) else {}
    parent = variables.get("executionId")
    return {"id": rid, "flow": flow, "state": current, "start": start,
            "end": iso_to_epoch(state.get("endDate")),
            "parent": parent if isinstance(parent, str) and parent else None}


def lane(run: dict) -> dict:
    """One run that counts -> its ADR-0081 record. Durations are the wall's to draw: a live
    lane ships `since` and no prose, a finished one `ended` and Kestra's word."""
    rec = {"id": f"kestra/{run['id']}", "host": HOST, "label": f"kestra · {run['flow']}"}
    if run["live"]:
        rec["acts"] = [{"name": "run", "st": "on", "since": int(run["start"])}]
        return rec
    st, word = VERDICT[run["state"]]
    rec["acts"] = [{"name": "run", "st": st}]
    rec["ended"] = int(run["end"])
    if word:
        rec["note"] = word
    return rec


def records(in_flight: list, finished: list, now: float) -> tuple[list[dict], list[str]]:
    """Two search results -> (the lanes, what could not be read).

    ⭐ ONE ROW PER RUN. The two reads are two snapshots, and a run closes between them: it
    is then in both, and what it reads as ENDED wins — the later read, and the newer fact.
    That is why `snapshot` asks for the runs in flight FIRST: the other order loses such a
    run from both reads, and its lane would vanish for a tick before its lap appeared.
    """
    runs: dict[str, dict] = {}
    unreadable = 0
    for raw in in_flight:
        run = parse_run(raw)
        if run is None:
            unreadable += 1
            continue
        runs[run["id"]] = {**run, "live": True}
    for raw in finished:
        run = parse_run(raw)
        if run is None or run["end"] is None:
            unreadable += 1
            continue
        runs[run["id"]] = {**run, "live": False}

    def past_the_bar(run: dict) -> bool:
        """Would this run be a lane by its own length — whatever its verdict?"""
        if run["live"]:
            return now - run["start"] >= LOAD_MIN_S
        return (run["end"] - run["start"] >= LOAD_MIN_S
                and now - run["end"] < FINISHED_KEEP_S)

    # A child rides its parent: the parent's lane is the work, whether it still runs or
    # holds its lap. Asked of the parent's LENGTH, not its verdict — a killed parent's
    # children must not surface as laps of their own the moment it leaves.
    on_wall = {rid for rid, run in runs.items() if past_the_bar(run)}
    out = []
    for run in sorted(runs.values(), key=lambda r: (r["start"], r["id"])):
        if run["id"] not in on_wall or run["parent"] in on_wall:
            continue
        if run["live"] or run["state"] in VERDICT:
            out.append(lane(run))
    notes = []
    if unreadable:
        notes.append(f"{unreadable} run{'s' if unreadable != 1 else ''} could not be read "
                     "and drew nothing")
    return out, notes


def window_overrun(finished: list, now: float) -> bool:
    """Did the ended read fill its page with runs that are ALL still inside the window?
    Then older ones inside it were left out. The read is newest end first, so the last
    entry is the oldest; one it cannot date counts as inside — unread is not "outside"."""
    if len(finished) < FINISHED_PAGE:
        return False
    last = parse_run(finished[-1])
    return last is None or last["end"] is None or now - last["end"] < FINISHED_KEEP_S


def search_path(states: tuple[str, ...], size: int, sort: str) -> str:
    """The one search this collector makes, in the `filters[...]` syntax ONLY (the older
    parameters beside it are dropped in silence) and with its own start bound (none is
    eight days)."""
    return ("/api/v1/executions/search"
            f"?filters[state][IN]={','.join(states)}"
            f"&filters[startDate][GREATER_THAN_OR_EQUAL_TO]={quote(EVER, safe='')}"
            f"&size={size}&sort={sort}")


def _curl_quote(s: str) -> str:
    """Escape for a double-quoted curl-config string (\\ and \")."""
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _curl(base: str, resolve: str, user: str, password: str, path: str) -> tuple[int, str]:
    """GET {base}{path} with basicAuth via `curl -K -` (config on stdin) -> (code, body).

    No `-f`: the caller decides what a non-200 means. `-g`: the search's `filters[…]`
    brackets are a glob to curl, which would otherwise refuse the URL.
    """
    cfg = f'user = "{_curl_quote(user)}:{_curl_quote(password)}"\n'
    try:
        out = subprocess.run(
            ["curl", "-sS", "-g", "-m", "10", "--resolve", resolve, "-K", "-",
             "-w", "\n%{http_code}", base + path],
            input=cfg, capture_output=True, text=True, timeout=15)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise KestraError(f"curl failed ({exc})") from exc
    if out.returncode != 0:
        raise KestraError(out.stderr.strip()[:120] or f"curl exit {out.returncode}")
    body, _, code = out.stdout.rpartition("\n")
    try:
        return int(code.strip()), body
    except ValueError:
        raise KestraError("curl produced no status code") from None


def fetch(base: str, resolve: str, user: str, password: str, path: str) -> dict:
    """GET expecting 200 + JSON; anything else is this collector's failure to report."""
    code, body = _curl(base, resolve, user, password, path)
    if code != 200:
        raise KestraError(f"HTTP {code} on {path.split('?')[0]}")
    try:
        return json.loads(body)
    except ValueError as exc:
        raise KestraError(f"non-JSON response ({exc})") from exc


def search(base: str, resolve: str, user: str, password: str,
           states: tuple[str, ...], size: int, sort: str) -> tuple[list, int]:
    """-> (the page of runs, how many Kestra says match). An answer without a results list
    is not an empty one: it is a document this collector does not understand."""
    doc = fetch(base, resolve, user, password, search_path(states, size, sort))
    results = doc.get("results") if isinstance(doc, dict) else None
    if not isinstance(results, list):
        raise KestraError("the search answered without a results list")
    total = doc.get("total")
    return results, total if isinstance(total, int) else len(results)


def load_env_file(path: str) -> None:
    """KEY=VALUE lines -> os.environ (values may hold any character but newline;
    parsed here, never `source`d — the omada-stats precedent)."""
    with open(path) as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ[key] = value


def emit(payload: dict, output: str | None) -> None:
    """stdout, or an atomic replace so a reader never sees a half-written file."""
    text = json.dumps(payload, indent=2)
    if not output:
        print(text)
        return
    tmp = f"{output}.tmp"
    with open(tmp, "w") as fh:
        fh.write(text + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, output)


def snapshot(now: float | None = None) -> dict:
    base = os.environ["KESTRA_URL"]
    resolve = os.environ["KESTRA_RESOLVE"]
    user = os.environ["KESTRA_USER"]
    password = os.environ["KESTRA_PASSWORD"]

    now = time.time() if now is None else now
    snap: dict = {"schema": SCHEMA, "collected_at": _iso(now), "jobs": [], "degraded": []}
    try:
        # In flight FIRST, ended second — the order is `records`' one-row-per-run rule.
        # Oldest start first: if the guard ever bites, the long runs are the ones read.
        flying, in_flight_total = search(base, resolve, user, password,
                                         IN_FLIGHT, IN_FLIGHT_PAGE, "state.startDate:asc")
        ended, _ = search(base, resolve, user, password,
                          TERMINAL, FINISHED_PAGE, "state.endDate:desc")
        jobs, notes = records(flying, ended, now)
        if in_flight_total > len(flying):
            notes.append(f"more than {IN_FLIGHT_PAGE} runs in flight — the newest are not read")
        if window_overrun(ended, now):
            notes.append(f"more than {FINISHED_PAGE} runs ended in {FINISHED_KEEP_S // 60} min "
                         "— the oldest are not drawn")
        snap["jobs"], snap["degraded"] = jobs, notes
    except KestraError as exc:
        snap["degraded"].append(str(exc))
    return snap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", metavar="PATH",
                    help="KEY=VALUE config (KESTRA_URL/RESOLVE/USER/PASSWORD)")
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    args = ap.parse_args(argv)
    if args.env_file:
        load_env_file(args.env_file)
    emit(snapshot(), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
