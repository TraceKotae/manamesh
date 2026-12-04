"""An ended workspace's room, deleted by msa2 in two steps (hosts/msa2/matrix-room-delete.nix; ADR-0030, amended
2026-12-02 and 2026-12-04).

Synapse's admin API answers on its pod's loopback alone (ADR-0029), so the bot does not call it: it asks
msa2 on a unix socket whose folder is bound read-only into this container and which the api unit's group
alone may open, and msa2 closes the room inside the pod as @svc-admin — a room obsidianai made that is
neither a Space nor a main room, and nothing else: every member leaves at once, in their own name, so each
of Daniel's devices hears it at its next fetch, and msa2 wipes the room a day later, by itself. One line of
JSON each way: {"rooms": [...]} out, and back each room's outcome — `closed`, `gone` (Synapse no longer knows
it), `refused` or `failed`, with msa2's words (the handler's header, hosts/msa2/matrix-room-delete/room_delete.py).

A room whose answer did not come — no socket, a refused connection, silence past the wait, a line that
is no answer — is `failed` with what went wrong. Its caller keeps the workspace open while its room
stands (bot/commands.py `_close_workspace`, bot/cleanup.py).
"""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass

SOCKET = os.environ.get("MATRIX_ROOM_DELETE_SOCKET", "/run/matrix-room-delete-socket/room-delete.sock")
# msa2 serves one run at a time: a request waits behind another's close or the day's wipe, each room's status
# asked for up to 60 s
WAIT = 300
MAX_LINE = 1024 * 1024


@dataclass(frozen=True)
class RoomDeleted:
    room: str
    outcome: str        # closed | gone | refused | failed
    why: str = ""

    @property
    def done(self) -> bool:
        """Nobody is in the room any longer: closed now, or gone from Synapse already."""
        return self.outcome in ("closed", "gone")


async def delete_rooms(rooms: list[str], socket_path: str | None = None,
                       wait: float = WAIT) -> dict[str, RoomDeleted]:
    """Ask msa2 to delete these rooms; every room gets an outcome, `failed` when msa2's answer did not come."""
    rooms = list(dict.fromkeys(rooms))

    def failed(why: str) -> dict[str, RoomDeleted]:
        return {r: RoomDeleted(r, "failed", why) for r in rooms}

    if not rooms:
        return {}
    path = socket_path or SOCKET
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(path, limit=MAX_LINE), timeout=10)
        writer.write((json.dumps({"rooms": rooms}) + "\n").encode())
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), timeout=wait)
    except asyncio.TimeoutError:
        return failed(f"msa2 gave no answer in {wait:.0f} s")
    except (OSError, ValueError) as err:
        return failed(f"could not ask msa2 on {path}: {type(err).__name__}: {err}")
    finally:
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
    try:
        answer = json.loads(line)
    except ValueError:
        return failed("msa2's answer was no answer" if line else "msa2 closed the socket without an answer")
    if not isinstance(answer, dict):
        return failed("msa2's answer was no answer")
    if "error" in answer:
        return failed(f"msa2 refused the request: {answer['error']}")
    out = failed("msa2's answer said nothing of the room")
    for r in answer.get("results") or []:
        if isinstance(r, dict) and r.get("room") in out and r.get("outcome") in ("closed", "gone", "refused", "failed"):
            out[r["room"]] = RoomDeleted(r["room"], r["outcome"], str(r.get("why") or ""))
    return out
