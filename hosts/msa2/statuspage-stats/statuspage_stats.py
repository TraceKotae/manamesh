#!/usr/bin/env python3
"""statuspage-stats — a vendor's own status page, on the wall while the estate is red.

The mesh is NetBird's hosted control plane (ADR-0002). On 2026-09-15 its management
service went down: Gatus reddened the three `mesh_netbird-*` rows from 07:44:39Z, and
NetBird's own page posted "Unavailability of Management service" at 08:01:36Z. The wall
showed the red and nothing about why. This collector puts the vendor's side of it in the
in-flight zone: an open incident is WORK someone is on, and it walks fixed, known
stations — investigating · identified · monitoring · resolved — which is exactly the job
contract's shape (ADR-0081). It emits contract records, hoststats relays them into
`jobs`, and the wall draws them with no code that knows what they are.

⭐⭐ IT LOOKS ONLY WHILE GATUS IS RED (Daniel, 2026-09-15: "Gatus is red -> start checking
every 2 min. No need to check if everything is green."). Every run — every ~2 min, and
only while someone is looking at the wall (the unit's `hub-demand due host` gate) — first
reads Gatus's statuses from watchpi. Green: nothing is sent to the vendor, and the run
writes `skipped` with no lanes. Red, OR Gatus unreadable: the vendor's `summary.json` is
fetched. Unreadable counts as red on purpose: msa2 reaches watchpi over the mesh, so a
control-plane outage can blind this read at exactly the moment the vendor's page is the
answer.

The gate lives HERE and not in the unit's ExecCondition, because a skipped unit leaves
its payload untouched: a lane would outlive the red by hoststats' whole 10-min relay
bound, and past that bound every green hour would read "collector dead?" on the wall. A
green run writes a fresh, empty, honest payload instead.

Four verdicts per page, in the payload and on the journal line:
  read     summary.json answered this run
  held     it did not, and the last good read is at most HOLD_S old — its lanes stay, so
           one blip cannot close a lane and spawn it again a poll later
  unread   it did not, and nothing recent is held — no lanes, and a `degraded` note that
           lands in the wall's attention zone: a page we could not read is not an all-clear
  skipped  Gatus is green, so nobody asked

What becomes a lane (Daniel, 2026-09-15):
  * every UNRESOLVED incident, whatever its impact — no hue by impact; it is work in flight
  * a RESOLVED incident, FINISHED: every station lit and `ended`, the moment it resolved. The
    wall holds that lane three minutes from the end and then drops it — the ending every lane
    shares (ADR-0081's amendment, [[hoststats-finished-work]]); here the record only stays on
    the wire, KEEP_S. summary.json lists only unresolved incidents, so the resolution is
    read from incidents.json, once, when a lane we were showing disappears
  * a non-operational COMPONENT, trackless, only while no incident is open on its page.
    NetBird's incidents name no components (`components: null` on the 2026-09-15 one), so
    an incident cannot be matched to the component it degrades — and while one is open,
    its lane is the richer statement of the same trouble

An incident status that is not a station is a refusal, never a guess: the lane draws
trackless with the raw status as its note, and `degraded` names it.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

SCHEMA = "statuspage-stats/v1"
# The Statuspage incident walk, in order. A station an incident skipped (NetBird's
# "Dashboard unavailable" went investigating → resolved) still reads `done` once the walk
# is past it: the contract has no skip state (ADR-0081 owes one to the press only), and
# "passed" is what the vendor's own next status asserts.
STATIONS = ("investigating", "identified", "monitoring", "resolved")
# How long a resolved incident's record stays ON THE WIRE. It carries `ended` and the wall owns
# the lap — three minutes from that end, on hoststats' clock — so this only has to outlast the
# lap plus one tick of this collector (2 min, statuspage-stats.nix). Until 2026-10-01 it WAS
# the lap: ten minutes, timed here. The gate holds it above the page's own constant
# ($HUB_APP_JS, test_statuspage_stats.TestLap).
KEEP_S = 600
HOLD_S = 600   # a failed read re-shows the last good one this long, then says unread
FETCH_TIMEOUT_S = 10
MAX_BYTES = 1 << 20   # incidents.json was 48.7 kB on 2026-09-15; a MiB is not a status page
COMPONENT_WORDS = {
    "degraded_performance": "degraded performance",
    "partial_outage": "partial outage",
    "major_outage": "major outage",
    "under_maintenance": "under maintenance",
}


class SourceError(Exception):
    """A read that did not produce the document it was asked for; str() is the reason."""


def _iso(epoch: float | None) -> str | None:
    return None if epoch is None else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def _epoch(stamp: object) -> int | None:
    """An ISO 8601 stamp with a zone, as epoch seconds; None for anything else."""
    if not isinstance(stamp, str):
        return None
    try:
        dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return int(dt.timestamp()) if dt.tzinfo is not None else None


def fetch_json(url: str, timeout: float = FETCH_TIMEOUT_S) -> object:
    """GET a JSON document, or raise SourceError with a reason short enough for the wall.

    No User-Agent of our own: the default names Python and nothing about the estate.
    """
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise SourceError(f"HTTP {e.code}") from e
    # TimeoutError is an OSError; a body cut off mid-read (IncompleteRead) is not, and
    # it must read as an unread page rather than crash the run.
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, TimeoutError):
            raise SourceError("timeout") from e
        raise SourceError(str(reason)[:80] or type(reason).__name__) from e
    if len(body) > MAX_BYTES:
        raise SourceError("response over 1 MiB")
    try:
        return json.loads(body)
    except ValueError as e:
        raise SourceError("unparseable JSON") from e


# ---------------------------------------------------------------- the gate


def gatus_verdict(api: str, fetch=fetch_json) -> dict:
    """Is anything on Gatus red right now? `red`, `green` or `unread`.

    The press's definition, read the same way (the old press's `gatus_red_endpoints`): an
    endpoint is red when its LATEST result did not succeed. `pageSize=1` asks for that one
    result per endpoint (~15 kB for the estate's rows) where the press's `pageSize=100`
    would carry each row's history.

    A Gatus with no result anywhere — restarted, before its first round — has not looked,
    so it is `unread`, and the caller treats that as red.
    """
    try:
        eps = fetch(f"{api}/endpoints/statuses?page=1&pageSize=1")
    except SourceError as e:
        return {"verdict": "unread", "why": str(e)}
    if not isinstance(eps, list):
        return {"verdict": "unread", "why": "unexpected shape"}
    seen, red = 0, []
    for ep in eps:
        results = ep.get("results") if isinstance(ep, dict) else None
        if not isinstance(results, list) or not results:
            continue
        seen += 1
        last = results[-1]
        if not (isinstance(last, dict) and last.get("success") is True):
            red.append(str(ep.get("key") or ep.get("name") or "?"))
    if not seen:
        return {"verdict": "unread", "why": "no endpoint has a result yet"}
    return {"verdict": "red" if red else "green", "red": sorted(red)}


# ---------------------------------------------------------------- the page's shapes


def parse_incident(raw: object) -> dict | None:
    """The fields a lane is made of, or None when the entry is not an incident at all.

    Updates keep only status + time, sorted oldest-first: the vendor lists them newest-
    first, and nothing here trusts an order it did not impose.
    """
    if not isinstance(raw, dict):
        return None
    iid, name, status = raw.get("id"), raw.get("name"), raw.get("status")
    if not (isinstance(iid, str) and iid and isinstance(name, str) and isinstance(status, str)):
        return None
    updates = []
    raw_updates = raw.get("incident_updates")
    for u in raw_updates if isinstance(raw_updates, list) else []:
        at = _epoch(u.get("created_at")) if isinstance(u, dict) else None
        if at is not None and isinstance(u.get("status"), str):
            updates.append({"status": u["status"], "at": at})
    updates.sort(key=lambda u: u["at"])
    return {"id": iid, "name": name, "status": status, "updates": updates}


def parse_component(raw: object) -> dict | None:
    if not isinstance(raw, dict):
        return None
    cid, name, status = raw.get("id"), raw.get("name"), raw.get("status")
    if not (isinstance(cid, str) and cid and isinstance(name, str) and isinstance(status, str)):
        return None
    return {"id": cid, "name": name, "status": status}


def parse_list(doc: object, key: str, parse, page: str, notes: list[str]) -> list[dict]:
    """Every readable entry of `doc[key]`. A document without the list is not the page we
    asked for (SourceError); an entry we cannot read is named in `notes`, never dropped
    in silence."""
    if not isinstance(doc, dict) or not isinstance(doc.get(key), list):
        raise SourceError(f"no {key} list")
    out = []
    for raw in doc[key]:
        item = parse(raw)
        if item is None:
            notes.append(f"{page}: an unreadable {key[:-1]} entry was skipped")
        else:
            out.append(item)
    return out


# ---------------------------------------------------------------- contract records


def _run_start(updates: list[dict], status: str) -> int | None:
    """When the incident ENTERED the status it is in now: the first update of the latest
    unbroken run of it. A walk can go back — monitoring, then identified again — and the
    elapsed the wall draws is how long it has been in THIS stretch. None when the latest
    update is not in that status at all."""
    start = None
    for u in updates:
        if u["status"] == status:
            if start is None:
                start = u["at"]
        else:
            start = None
    return start


def incident_acts(inc: dict) -> list[dict] | None:
    """The walk as contract acts, or None when the status is not a station."""
    status = inc["status"]
    if status not in STATIONS:
        return None
    cur = STATIONS.index(status)
    acts = []
    for i, name in enumerate(STATIONS):
        if i < cur or status == "resolved":
            act = {"name": name, "st": "done"}
            first = next((u["at"] for u in inc["updates"] if u["status"] == name), None)
            if first is not None:
                act["since"] = first
        elif i == cur:
            # No numerator, no deadline, no norm: the act orbits (bar law rule 5), and the
            # wall's own default note ticks the elapsed from `since`.
            act = {"name": name, "st": "on"}
            since = _run_start(inc["updates"], name)
            if since is not None:
                act["since"] = since
        else:
            act = {"name": name, "st": "wait"}
        acts.append(act)
    return acts


def resolved_at(inc: dict) -> int | None:
    """The latest `resolved` update — a walk can resolve, reopen and resolve again."""
    times = [u["at"] for u in inc["updates"] if u["status"] == "resolved"]
    return times[-1] if times else None


def incident_record(page: str, inc: dict, degraded: list[str],
                    ended: float | None = None) -> dict:
    # ⭐ The id is the INCIDENT's, the identity of the work (ADR-0081): every update the
    # vendor posts is the same lane, and a resolution turns that lane into its lap in place.
    rec = {"id": f"{page}-incident-{inc['id']}", "host": page, "label": inc["name"]}
    acts = incident_acts(inc)
    if acts is None:
        degraded.append(f'{page}: incident "{inc["name"]}" is "{inc["status"]}",'
                        f' not one of {"/".join(STATIONS)}')
        return {**rec, "acts": [], "note": f'status "{inc["status"]}"'}
    rec["acts"] = acts
    if inc["status"] == "resolved":
        # FINISHED (ADR-0081's amendment). The wall times the lap from `ended` and leads the
        # verdict with this word: "✓ resolved · 14:02".
        # ⭐ `ended` is the end THIS COLLECTOR recorded for the lap (`lanes` hands it over):
        # the vendor's resolution where its history was read, the run that saw the incident
        # leave the unresolved list where it was not. It is never searched for among the
        # updates of a lap — an incident that resolved, reopened and then left the list
        # with its history unreadable still carries its FIRST resolution there, which put
        # `ended` forty minutes back and the lap never drew (found in review, 2026-10-01).
        # A record built with no lap behind it reads its walk's LAST update, and only when
        # that update is the resolution.
        rec["note"] = "resolved"
        if ended is None:
            last = inc["updates"][-1] if inc["updates"] else None
            ended = last["at"] if last and last["status"] == "resolved" else None
        if ended is not None:
            rec["ended"] = int(ended)
    return rec


def component_record(page: str, comp: dict) -> dict:
    return {"id": f"{page}-component-{comp['id']}", "host": page, "label": comp["name"],
            "acts": [],
            "note": COMPONENT_WORDS.get(comp["status"], comp["status"].replace("_", " "))}


def lanes(page: str, incidents: list[dict], components: list[dict], laps: dict,
          degraded: list[str]) -> list[dict]:
    """Open incidents, then laps, then — only while nothing is open — degraded components."""
    jobs, open_ids = [], set()
    for inc in incidents:
        if inc["status"] == "resolved":
            continue   # a resolved incident draws only as its lap
        open_ids.add(inc["id"])
        jobs.append(incident_record(page, inc, degraded))
    for iid, lap in laps.items():
        if iid not in open_ids:
            # `until` was stamped KEEP_S past the end this collector knew: the resolution,
            # or the run that saw the incident gone when the history could not be read.
            jobs.append(incident_record(page, {**lap["incident"], "status": "resolved"}, degraded,
                                        ended=lap["until"] - KEEP_S))
    if not open_ids:
        jobs += [component_record(page, c) for c in components if c["status"] != "operational"]
    return jobs


# ---------------------------------------------------------------- one page, one run


def _is_num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _stored_incident(v: object) -> bool:
    return (isinstance(v, dict) and all(isinstance(v.get(k), str) for k in ("id", "name", "status"))
            and isinstance(v.get("updates"), list)
            and all(isinstance(u, dict) and isinstance(u.get("status"), str) and _is_num(u.get("at"))
                    for u in v["updates"]))


def _stored_component(v: object) -> bool:
    return isinstance(v, dict) and all(isinstance(v.get(k), str) for k in ("id", "name", "status"))


def prior(state: object) -> tuple[dict | None, dict]:
    """(the last good read, the laps) from our own state — or nothing, for any entry that
    is not the shape this file writes. A state we cannot read is a cache we do not have."""
    state = state if isinstance(state, dict) else {}
    last = state.get("last")
    if not (isinstance(last, dict) and _is_num(last.get("at"))
            and isinstance(last.get("incidents"), list) and isinstance(last.get("components"), list)
            and all(_stored_incident(i) for i in last["incidents"])
            and all(_stored_component(c) for c in last["components"])):
        last = None
    laps = state.get("laps")
    laps = {k: v for k, v in laps.items()
            if isinstance(v, dict) and _is_num(v.get("until")) and _stored_incident(v.get("incident"))
            } if isinstance(laps, dict) else {}
    return last, laps


def none_open(doc: object) -> object:
    """summary.json with its `incidents` list in place when the vendor left it out.

    NetBird's page OMITS the key while nothing is open (read 2026-10-01 under "All Systems
    Operational": the document's keys were `components`, `page`, `status`). The first cut read
    that as a document that was not the page, so every Gatus red with the vendor healthy put
    "status page unreadable (no incidents list)" in the wall's attention zone — and the last
    open incident resolving, which empties the list, could never become its lap. The page is
    still told by what that document carried: its `page` object and its `components` list.
    With both present, an absent or null `incidents` says none is open. Anything else in the
    list's place, and any document without those two, stays a refusal.
    """
    if isinstance(doc, dict) and doc.get("incidents") is None \
            and isinstance(doc.get("page"), dict) and isinstance(doc.get("components"), list):
        return {**doc, "incidents": []}
    return doc


def read_page(page: str, url: str, gate: str, state: object, now: float,
              fetch=fetch_json) -> tuple[list[dict], dict, list[str], dict]:
    """(jobs, verdict, degraded notes, next state) for one page."""
    degraded: list[str] = []
    last, laps = prior(state)
    laps = {k: v for k, v in laps.items() if v["until"] > now}
    fresh = last is not None and 0 <= now - last["at"] <= HOLD_S

    if gate == "green":
        # Nothing is sent to the vendor. A lap stays: it is a resolution already read,
        # true until it expires, and needs no look to remain so.
        return (lanes(page, [], [], laps, degraded), {"verdict": "skipped", "why": "gatus green"},
                degraded, {"last": last, "laps": laps})

    try:
        doc = fetch(f"{url}/api/v2/summary.json")
        notes: list[str] = []
        incidents = parse_list(none_open(doc), "incidents", parse_incident, page, notes)
        components = parse_list(doc, "components", parse_component, page, notes)
    except SourceError as e:
        if fresh:
            return (lanes(page, last["incidents"], last["components"], laps, degraded),
                    {"verdict": "held", "why": str(e), "read_at": _iso(last["at"])},
                    degraded, {"last": last, "laps": laps})
        degraded.append(f"{page} status page unreadable ({e})")
        return (lanes(page, [], [], laps, degraded), {"verdict": "unread", "why": str(e)},
                degraded, {"last": last, "laps": laps})
    degraded.extend(notes)
    verdict: dict = {"verdict": "read"}

    # A lane we were showing is gone from the unresolved list: read how it ended. Only
    # against a RECENT read — after a long green or a long outage of the page itself, a
    # disappearance says nothing about when, and a lap for an old resolution would lie.
    now_ids = {i["id"] for i in incidents}
    gone = [i for i in (last["incidents"] if fresh else []) if i["id"] not in now_ids]
    if gone:
        try:
            history = {i["id"]: i for i in parse_list(
                fetch(f"{url}/api/v2/incidents.json"), "incidents", parse_incident, page, [])}
        except SourceError as e:
            history = None
            verdict["history"] = f"unreadable ({e})"
        for inc in gone:
            if history is None:
                # The summary says it is no longer unresolved; WHEN is unread, so the lap
                # runs from the moment we saw it go.
                laps[inc["id"]] = {"until": now + KEEP_S, "incident": inc}
                continue
            h = history.get(inc["id"])
            if h is None or h["status"] != "resolved":
                continue   # withdrawn, or not resolved after all: nothing true to lap
            at = resolved_at(h)
            until = (at if at is not None else now) + KEEP_S
            if until > now:
                laps[inc["id"]] = {"until": until, "incident": h}
    # A resolved incident the summary still lists laps from its own resolution.
    for inc in incidents:
        at = resolved_at(inc) if inc["status"] == "resolved" else None
        if at is not None and at + KEEP_S > now:
            laps.setdefault(inc["id"], {"until": at + KEEP_S, "incident": inc})
    open_now = [i for i in incidents if i["status"] != "resolved"]
    laps = {k: v for k, v in laps.items() if k not in {i["id"] for i in open_now}}
    return (lanes(page, incidents, components, laps, degraded), verdict, degraded,
            {"last": {"at": now, "incidents": open_now, "components": components}, "laps": laps})


def run(pages: list[tuple[str, str]], gatus_api: str, state: object, now: float,
        fetch=fetch_json) -> tuple[dict, dict]:
    gatus = gatus_verdict(gatus_api, fetch)
    gate = "green" if gatus["verdict"] == "green" else "red"
    prev = state.get("pages") if isinstance(state, dict) else None
    prev = prev if isinstance(prev, dict) else {}
    jobs: list[dict] = []
    degraded: list[str] = []
    verdicts: dict = {}
    next_state: dict = {"pages": {}}
    for name, url in pages:
        pjobs, verdict, pdeg, pstate = read_page(name, url, gate, prev.get(name), now, fetch)
        jobs += pjobs
        degraded += pdeg
        verdicts[name] = verdict
        next_state["pages"][name] = pstate
    return ({"schema": SCHEMA, "collected_at": _iso(now), "gatus": gatus, "pages": verdicts,
             "degraded": degraded, "jobs": jobs}, next_state)


# ---------------------------------------------------------------- io


def write_json(payload: dict, path: str | None) -> None:
    """stdout, or an atomic replace so a reader never sees a half-written file."""
    text = json.dumps(payload, indent=2)
    if not path:
        print(text)
        return
    tmp = f"{path}.tmp"
    with open(tmp, "w") as fh:
        fh.write(text + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def load_state(state_dir: str | None) -> dict:
    if not state_dir:
        return {}
    try:
        with open(os.path.join(state_dir, "state.json")) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def journal_line(payload: dict) -> str:
    """Which exit the run took, in one line: the gate, then each page's verdict."""
    g = payload["gatus"]
    head = f"gatus {g['verdict']}"
    head += f" ({len(g['red'])} red)" if g["verdict"] == "red" else (f" ({g['why']})" if g.get("why") else "")
    parts = [head]
    for name, v in payload["pages"].items():
        n = sum(1 for j in payload["jobs"] if j.get("host") == name)
        why = f" ({v['why']})" if v.get("why") and v["verdict"] != "skipped" else ""
        parts.append(f"{name} {v['verdict']}{why} · {n} lane{'' if n == 1 else 's'}")
    return " · ".join(parts)


def parse_page(spec: str) -> tuple[str, str]:
    name, sep, url = spec.partition("=")
    if not sep or not name or not name.replace("-", "").isalnum() or not url.startswith("https://"):
        raise ValueError(spec)
    return name, url.rstrip("/")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--page", action="append", required=True, metavar="NAME=https://…",
                    help="a Statuspage-compatible page; NAME is the lane's host (repeatable)")
    ap.add_argument("--gatus", required=True, metavar="API",
                    help="Gatus's API base, e.g. http://100.94.182.150:8080/api/v1")
    ap.add_argument("--output", metavar="PATH",
                    help="write the payload to PATH atomically instead of stdout")
    ap.add_argument("--state-dir", metavar="DIR",
                    help="where the last good read and the laps live between runs")
    args = ap.parse_args(argv)
    pages = []
    for spec in args.page:
        try:
            pages.append(parse_page(spec))
        except ValueError:
            ap.error(f"--page wants NAME=https://…, got {spec!r}")   # a refusal, never a skip
    # `fetch` named here, at call time: a default argument is bound when the def runs,
    # so a patched module attribute would never reach it (the hoststats GPU_BDF lesson).
    payload, next_state = run(pages, args.gatus.rstrip("/"), load_state(args.state_dir),
                              time.time(), fetch=fetch_json)
    if args.state_dir:
        write_json(next_state, os.path.join(args.state_dir, "state.json"))
    write_json(payload, args.output)
    print(journal_line(payload), file=sys.stderr if not args.output else sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
