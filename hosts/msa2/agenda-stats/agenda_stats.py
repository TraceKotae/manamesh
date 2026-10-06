#!/usr/bin/env python3
"""agenda-stats — the day (Google Calendar) + the task counts (Todoist) for the hub.

The hub's second page answers "what is my day", and on this estate that question has
exactly one authoritative source: **Reclaim.ai time-blocks tasks onto Google Calendar**,
so the calendar already carries appointments AND task work. Todoist adds the counts a
calendar cannot express (what is overdue, what is due but unscheduled).

Verified before this was written, because both were assumptions worth killing:
  * Reclaim writes to the PRIMARY calendar as the user — 63 events / 468 "reclaim"
    matches over a 7-day window, and `calendarList` has no separate Reclaim calendar.
    So `calendars/primary` (the calendar-agenda.yaml assumption) is correct.
  * Todoist REST v2 is DEAD (shut down 2026-02-10, ADR-0044); unified v1 is the only
    surface. `GET /api/v1/tasks/filter?query=today | overdue` answers 200 with
    {"results": [...], "next_cursor": ...} — one call, server-side filtering.
  * `GET /api/v1/projects` and `GET /api/v1/tasks` (every open task) answer in the same
    {"results", "next_cursor"} shape, and a task's `id` and `project_id` are the same
    16-character strings the close verb already takes (measured 2026-10-06).

Since v2 the snapshot also carries `projects` — each Todoist project with its open tasks —
because the due list alone hides everything that is not due yet. The due list is still
its own filtered call, so a project's cap can never cut a task that is due.

The omada/kestra-stats file-contract mold: a host timer writes
/var/lib/agenda-stats/latest.json and the hub pod only reads it. Unlike kestra-stats
this does NOT relay through hoststats — /api/host is polled every 10 s by the wall, and
folding a day's schedule into it would ship the whole agenda six times a minute. It
earns its own route and its own cadence.

urllib, not curl (the calendar-agenda.yaml precedent, not the kestra-stats one): these
are PUBLIC endpoints, so there is no mesh-DNS --resolve pin to make, and in-process
headers keep every token out of argv entirely — /proc/<pid>/cmdline is world-readable.

Failure shape is PER SOURCE: calendar down still ships tasks and vice versa, each with a
`degraded` note, because half a day is worth more on a wall than a stale whole one. Only
the collector itself dying leaves a stale file — which the page reports via collected_at.
Todoist's two reads are isolated from each other the same way: the project lists failing
costs the project lists (`projects: null`, unread — never an empty list) and not the due
list, and the other way round.

Deliberately dumb about time: it ships epochs and raw due strings and does NO Berlin-time
reasoning. Curation stays page-side (the kestra-stats `cron` precedent) — the page already
renders in Europe/Berlin because estate hosts run UTC and humans do not.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

SCHEMA = "agenda-stats/v2"

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
CAL_API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
TODOIST_API = "https://api.todoist.com/api/v1"

# The page draws a rolling 12 h strip. Fetch wider than that on purpose: BACK two hours
# so an event already under way still renders (a meeting that started at 16:00 matters at
# 16:30), and FORWARD 36 h so "tomorrow morning" is already in hand when the wall is read
# late at night — which is exactly when a rolling window stops showing today.
WINDOW_BACK_H = 2
WINDOW_FWD_H = 36

# A project ships at most this many of its open tasks, beside the true count: the page
# fetches this file every minute, and the count is what lets it say what was left out.
PROJECT_ROWS = 100
# The two listed reads stop after this many pages of 200. Reaching the bound fails the
# read by name — a list cut there would be a wrong count that looks like a right one.
LIST_PAGES = 5

TIMEOUT = 20


class SourceError(Exception):
    """One source failed; the snapshot still ships whatever the other returned."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _get_json(url: str, headers: dict, data: bytes | None = None) -> dict:
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:200].decode(errors="replace")
        raise SourceError(f"HTTP {exc.code}: {detail}") from None
    except (urllib.error.URLError, ValueError, OSError) as exc:
        raise SourceError(str(exc)[:160]) from None


# ---------------------------------------------------------------- google calendar


def access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    """Refresh-token grant. `invalid_grant` here means a dead token — the same
    failure runbook-mailmesh documents for the briefing lane, since it is the SAME
    refresh token (calendar.readonly; this collector can never write a calendar)."""
    body = urllib.parse.urlencode({
        "client_id": client_id, "client_secret": client_secret,
        "refresh_token": refresh_token, "grant_type": "refresh_token"}).encode()
    payload = _get_json(GOOGLE_TOKEN_URL, {"Content-Type":
                        "application/x-www-form-urlencoded"}, data=body)
    token = payload.get("access_token")
    if not token:
        raise SourceError("token refresh returned no access_token")
    return token


def _epoch(value) -> int | None:
    try:
        return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
    except (ValueError, TypeError):
        return None


def parse_events(payload: dict) -> list[dict]:
    """events.list -> [{start, end, title, all_day}] in epoch seconds, start-sorted.

    All-day events carry `date` (no time) rather than `dateTime`; they are kept but
    flagged, because the page must NOT draw them as blocks on a 12-hour strip — a
    birthday is not eight hours of busy, and treating it as such would show a day
    that looks fully booked when it is empty.

    `cancelled` items still appear in a singleEvents expansion of a recurring series;
    they are not on the calendar and must not reach the wall.
    """
    out = []
    for ev in payload.get("items", []):
        if ev.get("status") == "cancelled":
            continue
        start, end = ev.get("start", {}), ev.get("end", {})
        all_day = "date" in start

        def _stamp(part: dict) -> int | None:
            # An all-day part carries `date` and no time; a malformed one carries
            # neither, and `None + "T00:00:00"` would take the whole poll down.
            if all_day:
                d = part.get("date")
                return _epoch(f"{d}T00:00:00+00:00") if d else None
            return _epoch(part.get("dateTime"))

        s, e = _stamp(start), _stamp(end)
        if s is None:
            continue
        out.append({
            "start": s,
            "end": e if e is not None else s,
            "title": (ev.get("summary") or "Untitled").strip(),
            "all_day": all_day,
        })
    out.sort(key=lambda x: (x["start"], x["end"]))
    return out


def fetch_events(token: str, now: datetime) -> list[dict]:
    """Paged events.list over the rolling window (singleEvents = recurrences expanded)."""
    lo = (now - timedelta(hours=WINDOW_BACK_H)).astimezone(timezone.utc)
    hi = (now + timedelta(hours=WINDOW_FWD_H)).astimezone(timezone.utc)
    items: list[dict] = []
    page = None
    for _ in range(5):
        params = {
            "timeMin": lo.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "timeMax": hi.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "singleEvents": "true", "orderBy": "startTime", "maxResults": "250",
        }
        if page:
            params["pageToken"] = page
        payload = _get_json(CAL_API + "?" + urllib.parse.urlencode(params),
                            {"Authorization": "Bearer " + token})
        items += parse_events(payload)
        page = payload.get("nextPageToken")
        if not page:
            break
    items.sort(key=lambda x: (x["start"], x["end"]))
    return items


# ---------------------------------------------------------------- todoist


def parse_tasks(payload: dict) -> list[dict]:
    """filter results -> [{id, title, due, due_at, priority, recurring}].

    `due` ships VERBATIM (Todoist gives a bare "2026-08-02" for date-only tasks and a
    full datetime for timed ones) and the page decides what "today" and "overdue" mean,
    because only the page knows Berlin. Priority ships raw on Todoist's own scale, where
    4 is urgent — ADR-0044 records that this is inverted against ClickUp AND that the
    Todoist docs contradict themselves about it, so it is not normalized here.

    `checked` items are already closed; they must not reach a wall that exists to show
    what is left.
    """
    return [row for row in map(_task_row, payload.get("results", [])) if row]


def _task_row(t: dict) -> dict | None:
    """One task as the page reads it — the due list and the project lists share the row,
    so a ✓ and a due label mean the same in both. None for a closed or deleted task."""
    if t.get("checked") or t.get("is_deleted"):
        return None
    due = t.get("due") or {}
    raw = due.get("date")
    return {
        "id": t.get("id"),
        "title": (t.get("content") or "").strip(),
        "due": raw,
        "due_at": _epoch(raw) if raw and "T" in str(raw) else None,
        "priority": t.get("priority"),
        "recurring": bool(due.get("is_recurring")),
    }


def fetch_tasks(token: str) -> list[dict]:
    """One filtered call: everything due today or already overdue.

    Cursor-paged, but `limit=200` against a personal task list is one page in practice
    (27 at the time of writing); the loop exists so a bad week degrades into a slower
    poll rather than a silently truncated list.
    """
    out: list[dict] = []
    cursor = None
    for _ in range(5):
        params = {"query": "today | overdue", "limit": "200"}
        if cursor:
            params["cursor"] = cursor
        payload = _get_json(f"{TODOIST_API}/tasks/filter?" + urllib.parse.urlencode(params),
                            {"Authorization": "Bearer " + token})
        out += parse_tasks(payload)
        cursor = payload.get("next_cursor")
        if not cursor:
            break
    return out


def _listed(token: str, path: str) -> list[dict]:
    """Every row of a cursor-paged list (`/projects`, `/tasks`) — or a SourceError.

    Stricter than the due filter above, on purpose: a project's open count is drawn on
    the wall as a number. So an answer without a `results` list fails the read instead of
    reading as "none", and so does a list longer than the page bound.
    """
    rows: list[dict] = []
    cursor = None
    for _ in range(LIST_PAGES):
        params = {"limit": "200"}
        if cursor:
            params["cursor"] = cursor
        payload = _get_json(f"{TODOIST_API}{path}?" + urllib.parse.urlencode(params),
                            {"Authorization": "Bearer " + token})
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise SourceError(f"{path} answered without a results list")
        rows += payload["results"]
        cursor = payload.get("next_cursor")
        if not cursor:
            return rows
    raise SourceError(f"{path} is longer than {LIST_PAGES * 200} rows — not read to its end")


def parse_projects(projects: list[dict], tasks: list[dict]) -> list[dict]:
    """/projects + every open task -> [{id, name, open, tasks}], in Todoist's own order.

    Every project but the archived ones (Daniel, 2026-10-06: it is about the tasks, not
    the project). An EMPTY project ships too, with `open: 0` — whether it earns a button
    is the page's call, like every other piece of curation.

    `open` is the true count and `tasks` at most PROJECT_ROWS of them, so the page can
    say what the cap left out. The cap cuts the far end: rows are ordered by Todoist's
    own `due` string — ISO, so it orders as text and needs no clock — and undated ones
    follow in the project's manual order. That is ordering, not time reasoning: which
    row is overdue stays the page's to decide.
    """
    rows: dict = {}
    for t in tasks:
        row = _task_row(t)
        if row:
            rows.setdefault(t.get("project_id"), []).append(
                (row["due"] is None, str(row["due"] or ""), t.get("child_order") or 0, row))
    out = []
    live = [p for p in projects if not (p.get("is_archived") or p.get("is_deleted"))]
    for p in sorted(live, key=lambda p: (not p.get("inbox_project"), p.get("child_order") or 0)):
        mine = [r[-1] for r in sorted(rows.get(p.get("id"), []), key=lambda r: r[:3])]
        out.append({
            "id": p.get("id"),
            "name": (p.get("name") or "").strip(),
            "open": len(mine),
            "tasks": mine[:PROJECT_ROWS],
        })
    return out


def fetch_projects(token: str) -> list[dict]:
    """Two listed reads: the projects, and every open task to hang under them."""
    return parse_projects(_listed(token, "/projects"), _listed(token, "/tasks"))


# ---------------------------------------------------------------- plumbing


def env_b64(name: str) -> str:
    """Read a BASE64-encoded secret from the environment and decode it.

    ⭐ These four secrets are SHARED WITH KESTRA, and Kestra mandates base64-encoded
    secret values — so the sops keys themselves hold base64, not the raw credential.
    Reusing them (rather than minting duplicates that could drift apart) means decoding
    here. The `_B64` suffix on every variable name keeps that contract visible at both
    ends instead of being a silent property of the value.

    Learned the hard way: v1 of this collector used the values verbatim and both APIs
    answered 401 on the wall. It was only obvious because per-source `degraded` notes
    name which half died — a collector that failed silently would have shown a plausible
    empty day instead.
    """
    raw = os.environ[name]
    try:
        return base64.b64decode(raw, validate=True).decode().strip()
    except (binascii.Error, UnicodeDecodeError) as exc:
        raise SourceError(
            f"{name} is not valid base64 ({exc}); these sops keys are shared with "
            "Kestra and are stored base64-encoded") from None


def load_env_file(path: str) -> None:
    """KEY=VALUE lines -> os.environ (parsed, never `source`d — the omada-stats rule)."""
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


def snapshot(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    snap: dict = {
        "schema": SCHEMA,
        "collected_at": _now(),
        "window": {
            "from": int((now - timedelta(hours=WINDOW_BACK_H)).timestamp()),
            "to": int((now + timedelta(hours=WINDOW_FWD_H)).timestamp()),
        },
        "events": [],
        "tasks": [],
        # Unread until read: null is "could not look", and an empty list would say
        # "Todoist has no projects", which the page would draw as nothing to switch to.
        "projects": None,
        "degraded": [],
    }

    # Per-source isolation: a dead Google token must not cost the task counts.
    try:
        token = access_token(env_b64("AGENDA_GOOGLE_CLIENT_ID_B64"),
                             env_b64("AGENDA_GOOGLE_CLIENT_SECRET_B64"),
                             env_b64("AGENDA_CALENDAR_REFRESH_TOKEN_B64"))
        snap["events"] = fetch_events(token, now)
    except (SourceError, KeyError) as exc:
        snap["degraded"].append(f"calendar: {exc}")

    try:
        todoist = env_b64("AGENDA_TODOIST_TOKEN_B64")
    except (SourceError, KeyError) as exc:
        snap["degraded"].append(f"todoist: {exc}")
        return snap

    # One token, two reads, each failing alone: the project lists are new and the due
    # list is what the wall has always shown — neither may take the other down.
    try:
        snap["tasks"] = fetch_tasks(todoist)
    except SourceError as exc:
        snap["degraded"].append(f"todoist: {exc}")
    try:
        snap["projects"] = fetch_projects(todoist)
    except SourceError as exc:
        snap["degraded"].append(f"todoist-projects: {exc}")

    return snap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", metavar="PATH",
                    help="KEY=VALUE config (AGENDA_*_B64 — base64, see env_b64)")
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    args = ap.parse_args(argv)
    if args.env_file:
        load_env_file(args.env_file)
    emit(snapshot(), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
