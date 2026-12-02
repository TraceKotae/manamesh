"""Delete obsidianai's workspace rooms inside Synapse's pod, as @svc-admin (../matrix-room-delete.nix).

room_delete.py runs this through `docker exec -i matrix-synapse python3 -`, this file on stdin and its
inputs in the environment, never on a command line:

  ROOMS     a JSON list of room ids, each already held to the id shape by room_delete.py
  CREATOR   the one account whose rooms may go (@obsidianai:matrix.manamesh.org)
  TOKEN     @svc-admin's token from an earlier run, or empty
  PASSWORD  @svc-admin's password, for a login when there is no token or Synapse refuses it
  SYNAPSE   Synapse's client listener — the pod's loopback, unless a test points it elsewhere

It prints one line of JSON, {"token": …, "results": [{"room", "outcome", "why"}, …], "notes": […]}.

Each room, in order:
  * Synapse does not know it: `gone` — deleted already, by an earlier run whose answer was lost.
  * It is not CREATOR's, it is a Space, or it has an alias (a main room): `refused`, untouched.
  * Otherwise Synapse's v2 delete with purge: every local member leaves, then the room is purged; the
    run asks the delete's status until it ends — `deleted`, or `failed` with Synapse's error.
A room Synapse gave no answer about, or whose delete did not end in time, is `failed`; once Synapse has
given no answer or refused the login, every room left is `failed` with that reason.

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


class Unasked(Exception):
    """Synapse gave no answer, or would not let the helper log in: nothing more can be asked."""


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


def delete(session, room, creator):
    """(outcome, why) for one room (this file's header)."""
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
    status, data = session.ask("DELETE", f"/_synapse/admin/v2/rooms/{q}", {"purge": True})
    if status != 200 or not data.get("delete_id"):
        return "failed", "the delete: " + said(status, data)
    delete_id = urllib.parse.quote(str(data["delete_id"]), safe="")
    deadline = time.monotonic() + POLL_FOR
    while True:
        status, data = session.ask("GET", f"/_synapse/admin/v2/rooms/delete_status/{delete_id}")
        if status != 200:
            return "failed", "the delete's status: " + said(status, data)
        state = data.get("status")
        if state == "complete":
            return "deleted", ""
        if state == "failed":
            return "failed", "Synapse's delete failed: " + str(data.get("error") or "no words")
        if time.monotonic() >= deadline:
            return "failed", f"the delete was still {state!r} after {POLL_FOR:.0f} s"
        time.sleep(POLL_EVERY)


def main():
    rooms = json.loads(os.environ["ROOMS"])
    creator = os.environ["CREATOR"]
    session = Session(os.environ.get("TOKEN", ""), os.environ["PASSWORD"])
    results = []
    try:
        for room in rooms:
            outcome, why = delete(session, room, creator)
            results.append({"room": room, "outcome": outcome, "why": why})
    except Unasked as err:
        for room in rooms[len(results):]:
            results.append({"room": room, "outcome": "failed", "why": str(err)})
    print(json.dumps({"token": session.token, "results": results, "notes": session.notes}))


if __name__ == "__main__":
    main()
