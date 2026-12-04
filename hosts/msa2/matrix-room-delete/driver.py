"""Close obsidianai's ended workspace rooms, and wipe them a day later, inside Synapse's pod as @svc-admin
(../matrix-room-delete.nix).

room_delete.py runs this through `docker exec -i matrix-synapse python3 -`, this file on stdin and its
inputs in the environment, never on a command line:

  MODE      `wipe` for the day-later wipe; unset for a close
  ROOMS     a close's JSON list of room ids, each already held to the id shape by room_delete.py
  CREATOR   the one account whose rooms may go (@obsidianai:matrix.manamesh.org)
  TOKEN     @svc-admin's token from an earlier run, or empty
  PASSWORD  @svc-admin's password, for a login when there is no token or Synapse refuses it
  MIN_AGE   the wipe's: seconds a room must have been closed before it is wiped
  MAX_ROOMS the wipe's: rooms wiped in one run at most; the rest wait for the next
  SYNAPSE   Synapse's client listener — the pod's loopback, unless a test points it elsewhere

It prints one line of JSON, {"token": …, "results": [{"room", "outcome", "why"}, …], "notes": […]}, and
for a wipe that could not read Synapse's room list an "error" as well.

WHY TWO STEPS. Synapse's delete makes each local member leave and, with `purge`, wipes the room in the
same call — the events and memberships a member's devices read their own leave from. A device that did
not fetch in those seconds was never told, and kept the room in its list as one it is in, the bot gone
from it; Element X's next sync failed outright (Daniel's `!end` of 2026-12-03,
[[obsidianai-ended-room-in-client]]). So a close runs the delete without the purge: every member leaves,
in their own name, and the room and its events stay for a day, long enough for every device that
fetches to hear it; the wipe a day later purges it.

A close, each room in order:
  * Synapse does not know it: `gone` — closed and wiped already, or deleted before the two steps.
  * It is not CREATOR's, it is a Space, or it has an alias (a main room): `refused`, untouched.
  * Otherwise Synapse's v2 delete without the purge, its status asked until it ends — `closed`, or
    `failed` with Synapse's error.

The wipe takes the rooms Synapse itself lists as CREATOR's with no member joined — closed, by a close
or any other way — and needs no list of its own. Each:
  * gone since the list: `gone`; a member joined since, a Space, or a local alias (a main room's
    stays in Synapse's alias table after a close, while the room's details lose it): `refused`;
  * its last event — the close's leaves — newer than MIN_AGE: `waiting`; past MAX_ROOMS wiped this
    run: `waiting`, for the next;
  * a last event Synapse could not name, or any other read that failed: `failed` — never wiped unread;
  * otherwise the v2 delete with the purge, asked until it ends — `wiped`, or `failed`.

A room Synapse gave no answer about, or whose delete did not end in time, is `failed`; once Synapse has
given no answer or refused the login, every room left is `failed` with that reason — or, before the
wipe has its list, the run's `error`.

The login. Synapse lets an account, and an address, log in five times at once and then once in about
5.5 minutes (1.166.0's rc_login defaults, which homeserver.yaml does not set) — the budget
matrix-users' own login draws on, and that unit failing rolls a switch back. So a token is kept between
runs (room_delete.py holds it, in /run) and a login happens only without one or when Synapse answers
M_UNKNOWN_TOKEN. Each login names a device of its own and then deletes this helper's older devices:
Synapse keeps a device's older tokens alive when it logs in again (handlers/device.py,
check_device_registered), so each would stay a working admin token.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("SYNAPSE", "http://127.0.0.1:8008")
USER = "svc-admin"
DEVICE_NAME = "msa2 matrix-room-delete"
POLL_EVERY = float(os.environ.get("POLL_EVERY", "1"))
POLL_FOR = float(os.environ.get("POLL_FOR", "60"))
PAGE = 100            # rooms per page of Synapse's room list
MAX_PAGES = 1000      # a list that never ends is an error, not a loop


class Unasked(Exception):
    """Synapse gave no answer, or would not let the helper log in: nothing more can be asked."""


class Unread(Exception):
    """A read the wipe cannot go on without — Synapse's room list — came back without the list."""


def _json(raw):
    try:
        out = json.loads(raw or b"{}")
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def call(method, path, token=None, body=None):
    """(status, decoded JSON) for one request. An HTTP error is an answer; no answer raises Unasked."""
    req = urllib.request.Request(BASE + path, method=method)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data, timeout=30) as resp:
            return resp.status, _json(resp.read())
    except urllib.error.HTTPError as err:
        return err.code, _json(err.read())
    except (urllib.error.URLError, OSError) as err:
        raise Unasked(f"Synapse gave no answer ({type(err).__name__}: {err})") from err


def said(status, data):
    """Synapse's own words for an answer that is not the one asked for."""
    return f"HTTP {status}: {data.get('errcode') or ''} {data.get('error') or ''}".rstrip()


class Session:
    def __init__(self, token, password):
        self.token = token
        self.password = password
        self.notes = []

    def login(self):
        device = "ROOMDELETE" + os.urandom(4).hex().upper()
        status, data = call("POST", "/_matrix/client/v3/login", body={
            "type": "m.login.password",
            "identifier": {"type": "m.id.user", "user": USER},
            "password": self.password,
            "device_id": device,
            "initial_device_display_name": DEVICE_NAME,
        })
        if status != 200 or not data.get("access_token"):
            raise Unasked("Synapse refused @svc-admin's login: " + said(status, data))
        self.token = data["access_token"]
        self.notes.append(f"logged in as {data.get('user_id')} on device {device}")
        self._forget_older_devices(data.get("user_id") or "", device)

    def _forget_older_devices(self, user, current):
        """This helper's other devices go, each a token that still works. A failure costs the run
        nothing but the tidiness, and the note says so."""
        who = urllib.parse.quote(user, safe="")
        status, data = call("GET", f"/_synapse/admin/v2/users/{who}/devices", self.token)
        if status != 200:
            self.notes.append("older devices unread: " + said(status, data))
            return
        old = [d.get("device_id") for d in data.get("devices") or []
               if d.get("display_name") == DEVICE_NAME and d.get("device_id") != current]
        if not old:
            return
        status, data = call("POST", f"/_synapse/admin/v2/users/{who}/delete_devices", self.token,
                            {"devices": old})
        if status == 200:
            self.notes.append(f"deleted {len(old)} older device(s): {', '.join(old)}")
        else:
            self.notes.append(f"older devices {', '.join(old)} not deleted: " + said(status, data))

    def ask(self, method, path, body=None):
        if not self.token:
            self.login()
        status, data = call(method, path, self.token, body)
        if status == 401 and data.get("errcode") == "M_UNKNOWN_TOKEN":
            self.notes.append("the kept token was refused")
            self.login()
            status, data = call(method, path, self.token, body)
        return status, data


def run_delete(session, q, purge):
    """Synapse's v2 delete of the room `q` (its id, quoted), asked until it ends: "" when it completed,
    else why not."""
    status, data = session.ask("DELETE", f"/_synapse/admin/v2/rooms/{q}", {"purge": purge})
    if status != 200 or not data.get("delete_id"):
        return "the delete: " + said(status, data)
    delete_id = urllib.parse.quote(str(data["delete_id"]), safe="")
    deadline = time.monotonic() + POLL_FOR
    while True:
        status, data = session.ask("GET", f"/_synapse/admin/v2/rooms/delete_status/{delete_id}")
        if status != 200:
            return "the delete's status: " + said(status, data)
        state = data.get("status")
        if state == "complete":
            return ""
        if state == "failed":
            return "Synapse's delete failed: " + str(data.get("error") or "no words")
        if time.monotonic() >= deadline:
            return f"the delete was still {state!r} after {POLL_FOR:.0f} s"
        time.sleep(POLL_EVERY)


def close(session, room, creator):
    """(outcome, why) for one room a close was asked for (this file's header)."""
    q = urllib.parse.quote(room, safe="")
    status, info = session.ask("GET", f"/_synapse/admin/v1/rooms/{q}")
    if status == 404:
        return "gone", "Synapse does not know the room"
    if status != 200:
        return "failed", "its details: " + said(status, info)
    if info.get("creator") != creator:
        return "refused", f"made by {info.get('creator')!r}, not by {creator}"
    if info.get("room_type") == "m.space":
        return "refused", "a Space"
    if info.get("canonical_alias"):
        return "refused", f"a room with an alias ({info['canonical_alias']}) — a main room"
    why = run_delete(session, q, purge=False)
    return ("closed", "") if not why else ("failed", why)


def closed_rooms(session, creator):
    """Every room Synapse lists as `creator`'s with no member joined, in its list's order."""
    rooms, start = [], 0
    for _ in range(MAX_PAGES):
        status, data = session.ask("GET", f"/_synapse/admin/v1/rooms?from={start}&limit={PAGE}")
        if status != 200 or not isinstance(data.get("rooms"), list):
            raise Unread("the room list: " + said(status, data))
        for row in data["rooms"]:
            if (isinstance(row, dict) and row.get("creator") == creator and row.get("joined_members") == 0
                    and isinstance(row.get("room_id"), str)):
                rooms.append(row["room_id"])
        nxt = data.get("next_batch")
        if nxt is None:
            return rooms
        if not isinstance(nxt, int) or nxt <= start:
            raise Unread(f"the room list: a next page of {nxt!r} after {start}")
        start = nxt
    raise Unread(f"the room list: still more after {MAX_PAGES} pages")


def wipe(session, room, creator, min_age):
    """(outcome, why) for one closed room (this file's header)."""
    q = urllib.parse.quote(room, safe="")
    status, info = session.ask("GET", f"/_synapse/admin/v1/rooms/{q}")
    if status == 404:
        return "gone", "Synapse does not know the room"
    if status != 200:
        return "failed", "its details: " + said(status, info)
    if info.get("creator") != creator:
        return "refused", f"made by {info.get('creator')!r}, not by {creator}"
    if info.get("joined_members") != 0:
        return "refused", f"{info.get('joined_members')} member(s) joined — not closed"
    if info.get("room_type") == "m.space":
        return "refused", "a Space"
    status, found = session.ask("GET", f"/_matrix/client/v3/rooms/{q}/aliases")
    aliases = found.get("aliases")
    if status != 200 or not isinstance(aliases, list):
        return "failed", "its aliases: " + said(status, found)
    if aliases:
        return "refused", f"a room with an alias ({aliases[0]}) — a main room"
    status, page = session.ask("GET", f"/_synapse/admin/v1/rooms/{q}/messages?dir=b&limit=1")
    if status != 200:
        return "failed", "its last event: " + said(status, page)
    chunk = page.get("chunk")
    last = chunk[0] if isinstance(chunk, list) and chunk and isinstance(chunk[0], dict) else {}
    ts = last.get("origin_server_ts")
    if not isinstance(ts, int) or isinstance(ts, bool):
        return "failed", "its last event: Synapse names none, so when it closed is unread"
    age = time.time() - ts / 1000
    if age < min_age:
        return "waiting", f"closed {age / 3600:.1f} h ago — wiped once {min_age / 3600:.0f} h have passed"
    why = run_delete(session, q, purge=True)
    return ("wiped", "") if not why else ("failed", why)


def wipe_closed(session, creator, min_age, max_rooms):
    """(results, error) of one wipe run (this file's header)."""
    try:
        rooms = closed_rooms(session, creator)
    except (Unasked, Unread) as err:
        return [], str(err)
    results, wiped = [], 0
    try:
        for room in rooms:
            if wiped >= max_rooms:
                results.append({"room": room, "outcome": "waiting",
                                "why": f"this run wiped {max_rooms} already — the next run takes it"})
                continue
            outcome, why = wipe(session, room, creator, min_age)
            wiped += outcome == "wiped"
            results.append({"room": room, "outcome": outcome, "why": why})
    except Unasked as err:
        for room in rooms[len(results):]:
            results.append({"room": room, "outcome": "failed", "why": str(err)})
    return results, ""


def main():
    if os.environ.get("MODE") == "wipe":
        session = Session(os.environ.get("TOKEN", ""), os.environ["PASSWORD"])
        results, error = wipe_closed(session, os.environ["CREATOR"], int(os.environ["MIN_AGE"]),
                                     int(os.environ["MAX_ROOMS"]))
        answer = {"token": session.token, "results": results, "notes": session.notes}
        if error:
            answer["error"] = error
        print(json.dumps(answer))
        return
    rooms = json.loads(os.environ["ROOMS"])
    creator = os.environ["CREATOR"]
    session = Session(os.environ.get("TOKEN", ""), os.environ["PASSWORD"])
    results = []
    try:
        for room in rooms:
            outcome, why = close(session, room, creator)
            results.append({"room": room, "outcome": outcome, "why": why})
    except Unasked as err:
        for room in rooms[len(results):]:
            results.append({"room": room, "outcome": "failed", "why": str(err)})
    print(json.dumps({"token": session.token, "results": results, "notes": session.notes}))


if __name__ == "__main__":
    main()
