"""An ended workspace's room is closed by msa2 — every member leaves at once, the room is wiped a day later —
and the workspace ends only once its room is closed (bot/room_delete.py, bot/commands.py `_close_workspace`,
bot/cleanup.py; [[obsidianai-room-delete-refused]], [[obsidianai-ended-room-in-client]]).

The socket's far side is msa2's handler (hosts/msa2/matrix-room-delete/room_delete.py), whose every branch
checks.matrix-room-delete fires; here a stand-in answers on a real unix socket, in its words.
"""
import asyncio
import json
import logging
import os
import types

import pytest

from bot import cleanup, commands
from bot.room_delete import RoomDeleted, delete_rooms


# --- the socket -------------------------------------------------------------------------------

def _ask(tmp_path, reply, rooms, wait=5.0, seen=None):
    """Run delete_rooms against a stand-in on a socket in tmp_path; `reply(request) -> bytes | None`
    (None: close without a word, "silent": say nothing until the asker gives up)."""
    path = str(tmp_path / "s")

    async def run():
        async def serve(reader, writer):
            line = await reader.readline()
            request = json.loads(line)
            if seen is not None:
                seen.append(request)
            out = reply(request)
            if out == "silent":
                await asyncio.sleep(wait + 1)
            elif out is not None:
                writer.write(out)
                await writer.drain()
            writer.close()

        server = await asyncio.start_unix_server(serve, path=path)
        try:
            return await delete_rooms(rooms, socket_path=path, wait=wait)
        finally:
            server.close()
            await server.wait_closed()

    return asyncio.run(run())


def _answer(*results):
    return (json.dumps({"results": [dict(zip(("room", "outcome", "why"), r)) for r in results]}) + "\n").encode()


def test_each_room_gets_msa2s_outcome(tmp_path):
    seen = []
    got = _ask(tmp_path, lambda req: _answer(("!a", "closed", ""), ("!b", "gone", "Synapse does not know the room"),
                                             ("!c", "refused", "a Space"), ("!d", "failed", "HTTP 500")),
               ["!a", "!b", "!c", "!d", "!a"], seen=seen)
    assert seen == [{"rooms": ["!a", "!b", "!c", "!d"]}]            # each room asked once
    assert [got[r].outcome for r in "!a !b !c !d".split()] == ["closed", "gone", "refused", "failed"]
    assert got["!a"].done and got["!b"].done and not got["!c"].done and not got["!d"].done
    assert got["!d"].why == "HTTP 500"


def test_a_room_the_answer_leaves_out_failed(tmp_path):
    got = _ask(tmp_path, lambda req: _answer(("!a", "closed", ""), ("!z", "closed", ""), ("!b", "maybe", "")),
               ["!a", "!b"])
    assert got["!a"].done
    assert got["!b"].outcome == "failed" and "said nothing of the room" in got["!b"].why
    assert "!z" not in got


def test_the_word_of_the_one_step_delete_is_no_outcome_now(tmp_path):
    got = _ask(tmp_path, lambda req: _answer(("!a", "deleted", "")), ["!a"])
    assert got["!a"].outcome == "failed" and not got["!a"].done


def test_a_refused_request_fails_every_room(tmp_path):
    got = _ask(tmp_path, lambda req: b'{"error": "60 rooms in one request \\u2014 at most 50"}\n', ["!a", "!b"])
    assert {r.outcome for r in got.values()} == {"failed"}
    assert "msa2 refused the request: 60 rooms" in got["!a"].why


@pytest.mark.parametrize("reply, said", [
    (lambda req: None, "closed the socket without an answer"),
    (lambda req: b"not json\n", "was no answer"),
    (lambda req: b"[1, 2]\n", "was no answer"),
])
def test_no_answer_is_a_failure_that_says_so(tmp_path, reply, said):
    got = _ask(tmp_path, reply, ["!a"])
    assert got["!a"].outcome == "failed" and said in got["!a"].why


def test_silence_past_the_wait_is_a_failure(tmp_path):
    got = _ask(tmp_path, lambda req: "silent", ["!a"], wait=0.3)
    assert got["!a"].outcome == "failed" and "no answer in 0 s" in got["!a"].why


def test_no_socket_is_a_failure_that_names_it(tmp_path):
    got = asyncio.run(delete_rooms(["!a"], socket_path=str(tmp_path / "none")))
    assert got["!a"].outcome == "failed" and "could not ask msa2 on" in got["!a"].why


# (that the api unit is handed the socket msa2 makes, binds and opens to its group is
# checks.matrix-room-delete's, by evaluation of msa2's own configuration)


# --- !end and !endall ------------------------------------------------------------------------

class _Db:
    def __init__(self, rooms):
        self.rooms = list(rooms)
        self.deleted = []

    async def get_active_rooms_for_vault(self, vault_id):
        return [types.SimpleNamespace(id=f"c-{r.strip('!')}", matrix_room_id=r, vault_id=vault_id,
                                      claude_session_id=None) for r in self.rooms]

    async def get_all_conversations_for_room(self, room_id):
        return [types.SimpleNamespace(id=f"c-{room_id.strip('!')}", matrix_room_id=room_id, vault_id="daily",
                                      claude_session_id=None)]

    async def delete_conversation_cascade(self, conv_id):
        self.deleted.append(conv_id)


class _Bot:
    def __init__(self, profile, outcomes):
        self.vault_profiles = [profile]
        self._ephemeral_rooms = {r: "daily" for r in outcomes}
        self.outcomes = outcomes
        self.sent, self.asked, self.kicked = [], [], []
        self.client = types.SimpleNamespace(room_kick=self._kick)

    async def _kick(self, room_id, user, reason=""):
        self.kicked.append((room_id, user))
        return types.SimpleNamespace()

    async def send_message(self, text, room_id):
        self.sent.append((room_id, text))

    async def delete_ephemeral_room(self, room_id):
        self.asked.append(room_id)
        outcome, why = self.outcomes[room_id]
        return RoomDeleted(room_id, outcome, why)


def _profile():
    return types.SimpleNamespace(id="daily", display_name="Daily", matrix_room_id="!main")


@pytest.fixture
def ends(tmp_path, monkeypatch):
    import box_ends
    folder = tmp_path / "ends"
    monkeypatch.setattr(box_ends, "ENDS_DIR", str(folder))
    return folder


def _marks(folder):
    return sorted(os.listdir(folder)) if folder.exists() else []


def test_end_closes_the_room_then_the_workspace(ends):
    db, bot = _Db(["!r1"]), _Bot(_profile(), {"!r1": ("closed", "")})
    asyncio.run(commands.handle_end(db, bot, "!r1", "@daniel:x"))
    assert bot.asked == ["!r1"]
    assert db.deleted == ["c-r1"] and _marks(ends) == ["c-r1"]       # its conversation and its storage
    assert "!r1" not in bot._ephemeral_rooms
    assert bot.kicked == []                                          # Synapse's close makes members leave
    assert [t for _, t in bot.sent] == ["Closing workspace. Goodbye."]


def test_a_room_already_gone_ends_its_workspace(ends):
    db, bot = _Db(["!r1"]), _Bot(_profile(), {"!r1": ("gone", "Synapse does not know the room")})
    asyncio.run(commands.handle_end(db, bot, "!r1", "@daniel:x"))
    assert db.deleted == ["c-r1"]


@pytest.mark.parametrize("outcome", ["failed", "refused"])
def test_a_room_that_stands_keeps_its_workspace_open(ends, outcome):
    db, bot = _Db(["!r1"]), _Bot(_profile(), {"!r1": (outcome, "Synapse gave no answer (ConnectionRefusedError)")})
    asyncio.run(commands.handle_end(db, bot, "!r1", "@daniel:x"))
    assert db.deleted == [] and _marks(ends) == []                   # the conversation goes on
    assert bot._ephemeral_rooms == {"!r1": "daily"}
    said = bot.sent[-1]
    assert said[0] == "!r1" and "stays open: Synapse gave no answer (ConnectionRefusedError)" in said[1]
    assert "`!end` again" in said[1]


def test_endall_counts_only_the_workspaces_whose_rooms_went(ends):
    db = _Db(["!r1", "!r2", "!r3"])
    bot = _Bot(_profile(), {"!r1": ("closed", ""), "!r2": ("failed", "HTTP 500"), "!r3": ("closed", "")})
    said = asyncio.run(commands.handle_end_all(db, bot, _profile(), "3", "@daniel:x"))
    assert said.startswith("Closed **2** of 3") and "The rest stay open" in said
    assert db.deleted == ["c-r1", "c-r3"] and _marks(ends) == ["c-r1", "c-r3"]


# --- the 30-day cleanup ----------------------------------------------------------------------

class _StaleDb(_Db):
    def __init__(self, stale):
        super().__init__([])
        self.stale = stale

    async def get_stale_rooms(self, stale_days, warn_days):
        return [], self.stale

    async def mark_cleanup_warned(self, conv_id):
        raise AssertionError("nothing to warn")


def _stale(conv_id, room, title):
    return types.SimpleNamespace(id=conv_id, matrix_room_id=room, vault_id="daily", room_title=title,
                                 claude_session_id=None)


def test_cleanup_closes_a_workspace_once_its_room_is_closed(ends, caplog):
    db = _StaleDb([_stale("c-r1", "!r1", "Old talk"), _stale("c-r1b", "!r1", "Old talk")])
    bot = _Bot(_profile(), {"!r1": ("closed", "")})
    with caplog.at_level(logging.INFO, logger="bot.cleanup"):
        asyncio.run(cleanup.run_cleanup(db, bot, [_profile()]))
    assert bot.asked == ["!r1"]                                      # one room, asked once
    assert db.deleted == ["c-r1"] and _marks(ends) == ["c-r1"]
    assert bot.sent == [("!main", "Workspace **Old talk** was automatically closed after 30 days of inactivity.")]
    assert "Auto-closed room !r1" in caplog.text


def test_cleanup_keeps_a_workspace_whose_room_stands(ends, caplog):
    db = _StaleDb([_stale("c-r1", "!r1", "Old talk")])
    bot = _Bot(_profile(), {"!r1": ("failed", "the delete: HTTP 500")})
    with caplog.at_level(logging.INFO, logger="bot.cleanup"):
        asyncio.run(cleanup.run_cleanup(db, bot, [_profile()]))
    assert db.deleted == [] and _marks(ends) == []                   # tomorrow's run asks again
    assert bot._ephemeral_rooms == {"!r1": "daily"}
    assert bot.sent == [("!main", "Workspace **Old talk** could not be closed: msa2 could not close its room "
                                  "(the delete: HTTP 500). The cleanup tries again tomorrow.")]
    assert "Auto-closed" not in caplog.text and "not closed after 30 days" in caplog.text
